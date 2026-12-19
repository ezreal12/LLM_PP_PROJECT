"""LLM 대화 엔진 (OpenRouter 연동)

OpenRouter API를 통해 LLM과 대화를 생성한다.
LangChain ChatOpenAI를 사용하여 OpenRouter의 OpenAI 호환 API에 연결한다.
"""
import asyncio
import logging
import re
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, AsyncIterator, Optional

from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

from src.llm.response_parser import ResponseParser, LLMResponse, VALID_EMOTIONS, DEFAULT_VOICE_SETTINGS


# === Phase 3: LLM 스트리밍 이벤트 ===

@dataclass
class LlmStreamEvent:
    """LLM astream 토큰 이벤트.

    type:
      - "text_delta": text 필드의 부분 문자열이 새로 추출됨 (text_delta != "")
      - "meta": JSON 파싱 완료 후 emotion/voice_settings 도착 (text_delta=None)
      - "done": 스트림 종료. raw_full에 누적된 LLM 원본 텍스트(JSON 문자열)
    """
    type: str
    text_delta: Optional[str] = None
    emotion: Optional[str] = None
    voice_settings: Optional[dict] = None
    raw_full: Optional[str] = None
    response: object = None  # langchain final response (cost/usage 추출용)


class _PartialJsonTextExtractor:
    """LLM이 생성하는 ``{"text":"...","emotion":"...","voice_settings":{...}}`` 형식 응답을
    토큰 단위로 받으면서 ``text`` 필드 값만 incremental하게 뽑아내는 미니 파서.

    동작:
      - 누적 buffer에 매 chunk를 append
      - "text" 필드의 시작(`"text":"`)을 한 번 찾으면 그 직후부터 ``text_open=True``
      - text_open 상태에서 escape를 고려한 unescape 로직으로 새로 추가된 문자 추출
      - 닫는 따옴표(`"`)를 만나면 text_open=False (이후는 emotion 등 메타)
      - 메타는 final 시점 1회 정식 ResponseParser로 파싱 (이미 검증된 fallback 보유)

    가정: LLM이 정상적으로 JSON 응답하는 경우 — 비정상이면 final에서 raw_full 통째로
    ResponseParser에 넘기면 된다 (response_parser.py가 마크다운/raw 텍스트 모두 처리).
    """

    # "text" 필드 시작 패턴 — 공백 허용
    _TEXT_KEY_PATTERN = re.compile(r'"text"\s*:\s*"')

    def __init__(self) -> None:
        self.buffer: str = ""
        # text 값 시작 인덱스 (open quote 직후) — 발견 전 -1
        self._text_value_start: int = -1
        # 마지막으로 emit한 text 값 처리 위치 (buffer 내 absolute index)
        self._text_emit_cursor: int = -1
        # text 값이 닫혔는지
        self._text_closed: bool = False

    def feed(self, chunk: str) -> str:
        """chunk를 buffer에 추가하고 새로 추출된 text delta를 반환.

        반환값은 unescape된 사용자 표시용 문자열 (빈 문자열 가능).
        """
        if not chunk:
            return ""
        self.buffer += chunk

        # 1) text 키를 아직 못 찾았으면 탐색
        if self._text_value_start < 0:
            m = self._TEXT_KEY_PATTERN.search(self.buffer)
            if not m:
                return ""
            self._text_value_start = m.end()
            self._text_emit_cursor = m.end()

        if self._text_closed:
            return ""

        # 2) emit cursor부터 unescape하며 닫는 따옴표 또는 다음 chunk를 기다리는
        #    중간 escape sequence(\\, \", \uXXXX 일부 등) 직전까지 진행.
        out_chars: list[str] = []
        i = self._text_emit_cursor
        n = len(self.buffer)
        safe_until = i  # 끝까지 무사히 처리한 인덱스
        while i < n:
            c = self.buffer[i]
            if c == '"':
                # text 값 종료
                self._text_closed = True
                self._text_emit_cursor = i + 1
                return "".join(out_chars)
            if c == "\\":
                # escape sequence — 다음 1자(또는 \uXXXX의 5자) 필요
                if i + 1 >= n:
                    # 다음 chunk를 기다림. 여기까지 emit.
                    break
                esc = self.buffer[i + 1]
                if esc == "u":
                    if i + 6 > n:
                        break  # \uXXXX 4자가 아직 안 옴
                    try:
                        cp = int(self.buffer[i + 2:i + 6], 16)
                        out_chars.append(chr(cp))
                    except ValueError:
                        out_chars.append(self.buffer[i:i + 6])
                    i += 6
                    safe_until = i
                    continue
                # 단순 escape
                mapping = {
                    '"': '"', "\\": "\\", "/": "/", "n": "\n",
                    "t": "\t", "r": "\r", "b": "\b", "f": "\f",
                }
                out_chars.append(mapping.get(esc, esc))
                i += 2
                safe_until = i
                continue
            # 일반 문자 — 단, UTF-16 surrogate pair 중간일 가능성은 chr(cp) 측에서만 발생.
            # python str 단계에서는 1 char = 1 codepoint이므로 안전하다.
            out_chars.append(c)
            i += 1
            safe_until = i

        self._text_emit_cursor = safe_until
        return "".join(out_chars)

    @property
    def text_closed(self) -> bool:
        return self._text_closed

if TYPE_CHECKING:
    from src.billing import CostTracker

logger = logging.getLogger(__name__)

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


class LLMEngine:
    """OpenRouter 기반 LLM 대화 엔진

    Args:
        config: {"api_keys": {"openrouter": str}, "llm": {"model": str, "temperature": float, "max_tokens": int}}
    """

    def __init__(
        self,
        config: dict,
        cost_tracker: Optional["CostTracker"] = None,
    ) -> None:
        api_key = config.get("api_keys", {}).get("openrouter", "")
        if not api_key:
            raise ValueError("OpenRouter API 키가 설정되지 않았습니다")

        self._api_key = api_key
        llm_config = config.get("llm", {})
        self._model = llm_config.get("model", "anthropic/claude-3-haiku")
        self._temperature = llm_config.get("temperature", 0.8)
        self._max_tokens = llm_config.get("max_tokens", 500)

        self._cost_tracker = cost_tracker
        self._llm = self._create_llm()
        self._parser = ResponseParser()
        logger.info(
            "LLMEngine 초기화 완료 (model=%s, cost_tracking=%s)",
            self._model,
            "on" if cost_tracker is not None else "off",
        )

    def _create_llm(self) -> ChatOpenAI:
        """ChatOpenAI 인스턴스 생성

        OpenRouter Usage Accounting을 활성화해서 응답 ``usage.cost`` 필드를
        자동 수신하도록 ``extra_body={"usage": {"include": True}}`` 를
        ``model_kwargs`` 로 주입한다 (LangChain ChatOpenAI는 OpenAI 정식
        파라미터가 아닌 옵션을 ``model_kwargs`` 로 그대로 전달함).
        """
        return ChatOpenAI(
            model=self._model,
            openai_api_key=self._api_key,
            openai_api_base=OPENROUTER_BASE_URL,
            temperature=self._temperature,
            max_tokens=self._max_tokens,
            extra_body={"usage": {"include": True}},
        )

    def set_cost_tracker(self, cost_tracker: Optional["CostTracker"]) -> None:
        """CostTracker를 사후 주입한다 (오케스트레이터 초기화 시퀀스 유연성용)."""
        self._cost_tracker = cost_tracker

    def update_model(self, model_name: str) -> None:
        """모델 동적 변경"""
        self._model = model_name
        self._llm = self._create_llm()
        logger.info("LLM 모델 변경: %s", model_name)

    @property
    def model_id(self) -> str:
        """현재 LLM 모델 ID 노출 (예: 'openai/gpt-5-mini').

        오케스트레이터에서 비전 지원 여부를 판단할 때 사용.
        """
        return self._model

    def update_api_key(self, api_key: str) -> None:
        """API 키 동적 변경"""
        self._api_key = api_key
        self._llm = self._create_llm()
        logger.info("LLM API 키 변경됨")

    async def raw_chat(
        self,
        user_message: str,
        system_prompt: str,
        history: list[dict],
    ) -> str:
        """LLM 호출 후 원본 텍스트 반환 (파싱 없이)"""
        messages = [SystemMessage(content=system_prompt)]
        for msg in history:
            if msg["role"] == "user":
                messages.append(HumanMessage(content=msg["content"]))
            elif msg["role"] == "assistant":
                messages.append(AIMessage(content=msg["content"]))
        messages.append(HumanMessage(content=user_message))
        response = await self._llm.ainvoke(messages)
        return response.content

    async def chat(
        self,
        user_message: str,
        system_prompt: str,
        history: list[dict],
        image_data_urls: list[str] | None = None,
    ) -> LLMResponse:
        """대화 생성

        Args:
            user_message: 사용자 메시지
            system_prompt: 시스템 프롬프트
            history: 대화 히스토리 [{"role": "user"|"assistant", "content": str}]
            image_data_urls: 멀티모달 입력용 이미지 data URL 리스트 (예:
                ``["data:image/jpeg;base64,..."]``). None 또는 빈 리스트면 기존
                텍스트 전용 동작과 완전히 동일하다. 이미지가 들어오면 이번 1턴
                user message에만 포함되고, history는 텍스트만 유지하여 이미지가
                누적되지 않는다 (토큰 폭주 방지).

        Returns:
            LLMResponse 객체
        """
        try:
            logger.info("=== LLM 요청 시작 (model=%s) ===", self._model)
            messages = [SystemMessage(content=system_prompt)]

            for msg in history:
                if msg["role"] == "user":
                    messages.append(HumanMessage(content=msg["content"]))
                elif msg["role"] == "assistant":
                    messages.append(AIMessage(content=msg["content"]))

            # 멀티모달 user message — 이미지가 있으면 content를 list-of-parts로
            # 구성한다. OpenAI 호환 vision API 포맷을 따른다.
            if image_data_urls:
                content_parts: list[dict] = [{"type": "text", "text": user_message}]
                for url in image_data_urls:
                    content_parts.append({
                        "type": "image_url",
                        "image_url": {"url": url, "detail": "low"},
                    })
                messages.append(HumanMessage(content=content_parts))
                logger.info("LLM 멀티모달 요청 (이미지 %d장)", len(image_data_urls))
            else:
                messages.append(HumanMessage(content=user_message))

            logger.info("LLM 메시지 빌드 완료 (system=%d자, user=%d자, history=%d턴)", len(system_prompt), len(user_message), len(history))
            logger.info("LLM 요청: '%s' (히스토리 %d개)", user_message[:30], len(history))
            logger.info("LLM ainvoke 호출 중...")
            start = time.monotonic()
            response = await self._llm.ainvoke(messages)
            elapsed = time.monotonic() - start
            raw = response.content

            logger.info("LLM 응답 완료: %.1f초 소요, %d자", elapsed, len(raw))
            logger.debug("LLM 응답 원본: %s", raw[:100])

            # finish_reason 및 토큰 사용량 로깅
            if hasattr(response, 'response_metadata') and response.response_metadata:
                meta = response.response_metadata
                logger.info(
                    "LLM 메타: finish_reason=%s, model=%s",
                    meta.get('finish_reason', 'unknown'),
                    meta.get('model_name', meta.get('model', 'unknown')),
                )
                if meta.get('finish_reason') == 'length':
                    logger.warning("LLM 응답이 max_tokens에 의해 잘렸을 수 있음")
            if hasattr(response, 'usage_metadata') and response.usage_metadata:
                usage = response.usage_metadata
                logger.info(
                    "LLM 토큰: input=%s, output=%s, total=%s",
                    usage.get('input_tokens', 'N/A'),
                    usage.get('output_tokens', 'N/A'),
                    usage.get('total_tokens', 'N/A'),
                )

            # 비용 추적 — OpenRouter usage.cost 필드 추출 후 기록
            await self._record_cost(response)

            parsed = self._parser.parse(raw)
            logger.info("LLM 응답 파싱: emotion=%s, text_length=%d, voice_settings=%s", parsed.emotion, len(parsed.text), parsed.voice_settings is not None)
            return parsed

        except Exception as e:
            logger.error("LLM 대화 오류: %s", e, exc_info=True)
            logger.warning("LLM 폴백 응답 반환")
            return LLMResponse(
                text="잠깐, 생각이 잘 안 나... 다시 말해줄래?",
                emotion="neutral",
            )

    async def stream(
        self,
        user_message: str,
        system_prompt: str,
        history: list[dict],
        image_data_urls: list[str] | None = None,
    ) -> AsyncIterator[LlmStreamEvent]:
        """대화 생성 (스트리밍 모드).

        ``ainvoke`` 대신 langchain ChatOpenAI ``astream``으로 토큰 단위 chunk를 받고,
        ``_PartialJsonTextExtractor``로 응답 JSON에서 ``text`` 필드만 incremental하게
        추출하여 ``LlmStreamEvent(type="text_delta", text_delta=...)`` 로 yield한다.

        스트림 종료 시:
          - 누적된 raw 응답을 ``ResponseParser.parse`` 로 1회 정식 파싱하여
            ``meta`` 이벤트(emotion/voice_settings) 발행
          - ``done`` 이벤트로 종료 시그널 + raw_full + final response (cost 기록용)

        예외 발생 시 done 이벤트를 raw_full=fallback 텍스트로 yield하고 종료.
        """
        try:
            logger.info("=== LLM 스트리밍 요청 시작 (model=%s) ===", self._model)
            messages = [SystemMessage(content=system_prompt)]
            for msg in history:
                if msg["role"] == "user":
                    messages.append(HumanMessage(content=msg["content"]))
                elif msg["role"] == "assistant":
                    messages.append(AIMessage(content=msg["content"]))

            if image_data_urls:
                content_parts: list[dict] = [{"type": "text", "text": user_message}]
                for url in image_data_urls:
                    content_parts.append({
                        "type": "image_url",
                        "image_url": {"url": url, "detail": "low"},
                    })
                messages.append(HumanMessage(content=content_parts))
                logger.info("LLM 멀티모달 스트림 요청 (이미지 %d장)", len(image_data_urls))
            else:
                messages.append(HumanMessage(content=user_message))

            extractor = _PartialJsonTextExtractor()
            start = time.monotonic()
            first_token_logged = False
            chunk_count = 0
            final_chunk = None  # langchain은 chunk += chunk 누적으로 final 합성

            async for chunk in self._llm.astream(messages):
                chunk_count += 1
                # langchain AIMessageChunk: .content 가 누적 텍스트 토큰
                token = ""
                content = getattr(chunk, "content", None)
                if isinstance(content, str):
                    token = content
                elif isinstance(content, list):
                    # multimodal chunk — text 부분만 합치기
                    parts = []
                    for part in content:
                        if isinstance(part, dict) and part.get("type") == "text":
                            parts.append(part.get("text", ""))
                        elif isinstance(part, str):
                            parts.append(part)
                    token = "".join(parts)

                if not first_token_logged and token:
                    elapsed_ms = (time.monotonic() - start) * 1000.0
                    logger.info(
                        "[llm] first_token sinceRequestMs=%.0f", elapsed_ms
                    )
                    first_token_logged = True

                # langchain chunk 누적 — final response 합성 (response_metadata, usage)
                if final_chunk is None:
                    final_chunk = chunk
                else:
                    try:
                        final_chunk = final_chunk + chunk
                    except Exception:
                        # 일부 버전에서 + 미지원 — 마지막 chunk를 final로 사용
                        final_chunk = chunk

                if token:
                    delta = extractor.feed(token)
                    if delta:
                        yield LlmStreamEvent(type="text_delta", text_delta=delta)

            elapsed = time.monotonic() - start
            raw_full = extractor.buffer
            logger.info(
                "[llm] streaming_complete totalChunks=%d totalChars=%d elapsedSec=%.2f",
                chunk_count, len(raw_full), elapsed,
            )

            # 최종 파싱 — 자체 추출이 실패했거나 text가 비어 있을 수 있으므로
            # 정식 ResponseParser로 한 번 더 정리한다.
            parsed = self._parser.parse(raw_full)
            yield LlmStreamEvent(
                type="meta",
                emotion=parsed.emotion,
                voice_settings=parsed.voice_settings,
            )

            # 비용 기록 (final_chunk에서 usage 추출 가능)
            if final_chunk is not None:
                try:
                    await self._record_cost(final_chunk)
                except Exception as e:
                    logger.warning("스트리밍 비용 기록 실패 (무시): %s", e)

            yield LlmStreamEvent(
                type="done",
                raw_full=raw_full,
                emotion=parsed.emotion,
                voice_settings=parsed.voice_settings,
                response=final_chunk,
            )
        except Exception as e:
            logger.error("LLM 스트리밍 오류: %s", e, exc_info=True)
            # graceful fallback — done with empty raw, caller가 폴백 텍스트 사용
            yield LlmStreamEvent(
                type="done",
                raw_full="",
                emotion="neutral",
                voice_settings=DEFAULT_VOICE_SETTINGS.copy(),
                response=None,
            )

    async def _record_cost(self, response) -> None:
        """OpenRouter ``usage.cost``/토큰 사용량을 CostTracker에 기록.

        외부 API 흐름을 절대 깨뜨리지 않도록 모든 예외를 흡수한다.
        cost_tracker 미주입 시 즉시 반환.

        OpenRouter 응답에서 cost 추출 우선순위:
          1) ``response.response_metadata['token_usage']['cost']``
             (LangChain이 OpenAI 응답을 그대로 노출)
          2) ``response.response_metadata['model_extra']`` 등 기타 위치
          cost 필드가 없으면 None으로 기록 → 토큰만 보존됨.
        """
        if self._cost_tracker is None:
            return
        try:
            input_tokens = 0
            output_tokens = 0
            cost_usd: Optional[float] = None
            request_id: Optional[str] = None
            model_name = self._model

            usage_meta = getattr(response, "usage_metadata", None)
            if usage_meta:
                input_tokens = int(usage_meta.get("input_tokens") or 0)
                output_tokens = int(usage_meta.get("output_tokens") or 0)

            response_meta = getattr(response, "response_metadata", None) or {}
            token_usage = response_meta.get("token_usage") or {}
            # OpenRouter가 token_usage 안에 cost 포함시키는 케이스
            if isinstance(token_usage, dict):
                if input_tokens == 0:
                    input_tokens = int(token_usage.get("prompt_tokens") or 0)
                if output_tokens == 0:
                    output_tokens = int(token_usage.get("completion_tokens") or 0)
                if "cost" in token_usage and token_usage["cost"] is not None:
                    try:
                        cost_usd = float(token_usage["cost"])
                    except (TypeError, ValueError):
                        cost_usd = None
            # response_metadata 직접에 cost가 들어가는 케이스 (LangChain 버전 의존)
            if cost_usd is None and "cost" in response_meta:
                try:
                    cost_usd = float(response_meta["cost"])
                except (TypeError, ValueError):
                    cost_usd = None

            actual_model = response_meta.get("model_name") or response_meta.get("model")
            if actual_model:
                model_name = str(actual_model)
            request_id = response_meta.get("id") or response_meta.get("request_id")

            await self._cost_tracker.record_llm(
                model=model_name,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=cost_usd,
                request_id=str(request_id) if request_id else None,
            )
        except Exception as e:
            logger.warning("LLM 비용 기록 실패 (무시): %s", e)


# === Wave 3 C2: 비전 지원 모델 판정 ===

def is_vision_model(model_id: str) -> bool:
    """OpenAI 비전 지원 모델 ID 판정.

    안드 ``LlmModelOptions.supportsImage=True`` 와 짝을 이룬다. 이미지 첨부
    플로우에서 현재 ``LLMEngine.model_id`` 로 비전 가능 여부를 사전 검증할 때
    사용한다. 매칭은 prefix 기반:

    - True:  ``openai/gpt-5``, ``openai/gpt-5-mini``, ``openai/gpt-5-nano``,
             ``openai/gpt-4.1``, ``openai/gpt-4.1-mini``, ``openai/gpt-4.1-nano``
    - False: ``google/gemini-2.5-flash-lite`` 등 그 외 전부

    빈 문자열/None은 False.
    """
    if not model_id:
        return False
    return model_id.startswith("openai/gpt-5") or model_id.startswith("openai/gpt-4.1")
