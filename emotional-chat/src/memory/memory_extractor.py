"""LLM 기반 기억 추출기

대화 메시지에서 중요한 정보를 LLM으로 추출하고,
임베딩 기반 중복 검사를 거쳐 장기 기억에 저장한다.
LangMem 의존성을 제거하고 커스텀 구현으로 대체한다.
"""
import json
import logging
import time
from typing import Optional

from src.llm.engine import LLMEngine
from src.memory.embedding import (
    EmbeddingClient,
    cosine_similarity,
    deserialize_f32,
    serialize_f32,
)
from src.memory.long_term import LongTermMemory

logger = logging.getLogger(__name__)

# 기억 추출용 시스템 프롬프트
_EXTRACTION_SYSTEM_PROMPT = (
    "당신은 대화 분석 전문가입니다. "
    "대화에서 기억할 만한 정보를 정확하게 추출합니다. "
    "반드시 JSON으로만 응답하세요."
)

# 유효한 카테고리 목록
_VALID_CATEGORIES = {"fact", "preference", "event", "summary"}


class MemoryExtractor:
    """LLM 기반 기억 추출 + 분류 + 중복 검사 + 저장

    대화 메시지를 분석하여 사용자에 대한 사실, 선호도, 사건, 요약 등
    중요한 정보를 추출하고 장기 기억에 저장한다.

    Args:
        llm_engine: LLM 호출용 엔진
        embedding_client: 임베딩 벡터 생성 클라이언트
        long_term_memory: 장기 기억 저장소
    """

    def __init__(
        self,
        llm_engine: LLMEngine,
        embedding_client: EmbeddingClient,
        long_term_memory: LongTermMemory,
    ) -> None:
        self._llm = llm_engine
        self._embedding = embedding_client
        self._long_mem = long_term_memory
        logger.info("[memory-evo] init 완료")

    async def extract_and_store(self, messages: list[dict]) -> int:
        """대화 메시지에서 기억을 추출하여 저장한다.

        1. assistant 메시지에서 JSON 래핑 제거
        2. LLM에 기억 추출 프롬프트 전송
        3. 응답 JSON 파싱하여 memories 배열 추출
        4. 각 기억에 대해:
           a. 임베딩 생성
           b. 중복 검사 (기존 기억과 코사인 유사도 0.9 이상이면 업데이트)
           c. 신규면 INSERT, 중복이면 UPDATE
        5. 저장된/업데이트된 기억 개수 반환

        Args:
            messages: 대화 메시지 리스트 [{"role": str, "content": str}]

        Returns:
            저장 또는 업데이트된 기억 개수
        """
        if not messages:
            return 0

        start_ms = time.monotonic()
        logger.info(
            "[memory-evo] extract 시작 messages=%d", len(messages)
        )
        try:
            # 1. 메시지 정리
            cleaned = self._clean_messages(messages)

            # 2. LLM에 기억 추출 요청
            prompt = self._build_extraction_prompt(cleaned)
            llm_start = time.monotonic()
            raw_response = await self._llm.raw_chat(
                user_message=prompt,
                system_prompt=_EXTRACTION_SYSTEM_PROMPT,
                history=[],
            )
            llm_latency_ms = int((time.monotonic() - llm_start) * 1000)
            logger.info(
                "[memory-evo] llm raw_chat 완료 latency_ms=%d resp_len=%d",
                llm_latency_ms, len(raw_response or ""),
            )

            # 3. 응답 파싱
            memories = self._parse_extraction_response(raw_response)
            if not memories:
                logger.debug("[memory-evo] extract 결과 없음")
                duration_ms = int((time.monotonic() - start_ms) * 1000)
                logger.info(
                    "[memory-evo] extract 완료 stored=0 duration_ms=%d",
                    duration_ms,
                )
                return 0

            # 4. 각 기억에 대해 임베딩 생성 + 중복 검사 + 저장
            stored_count = 0
            for mem in memories:
                try:
                    count = await self._process_single_memory(mem)
                    stored_count += count
                except Exception as e:
                    logger.warning(
                        "[memory-evo] 개별 처리 실패 (skip): %s preview=%r",
                        e, mem.get("content", "")[:30],
                    )

            duration_ms = int((time.monotonic() - start_ms) * 1000)
            logger.info(
                "[memory-evo] extract 완료 candidates=%d stored=%d duration_ms=%d",
                len(memories), stored_count, duration_ms,
            )

            return stored_count

        except Exception as e:
            duration_ms = int((time.monotonic() - start_ms) * 1000)
            logger.error(
                "[memory-evo] extract 실패: %s duration_ms=%d",
                e, duration_ms, exc_info=True,
            )
            return 0

    async def migrate_overflow(self, messages: list[dict]) -> int:
        """오버플로 메시지를 요약하여 장기 기억으로 이관한다.

        extract_and_store와 동일한 흐름이지만 category 기본값이 "summary"이다.

        Args:
            messages: 오버플로 메시지 리스트 [{"role": str, "content": str}]

        Returns:
            저장 또는 업데이트된 기억 개수
        """
        if not messages:
            return 0

        start_ms = time.monotonic()
        logger.info(
            "[memory-evo] migrate 시작 messages=%d", len(messages)
        )
        try:
            # 1. 메시지 정리
            cleaned = self._clean_messages(messages)

            # 2. LLM에 기억 추출 요청
            prompt = self._build_extraction_prompt(cleaned)
            llm_start = time.monotonic()
            raw_response = await self._llm.raw_chat(
                user_message=prompt,
                system_prompt=_EXTRACTION_SYSTEM_PROMPT,
                history=[],
            )
            llm_latency_ms = int((time.monotonic() - llm_start) * 1000)
            logger.info(
                "[memory-evo] llm raw_chat 완료 op=migrate latency_ms=%d resp_len=%d",
                llm_latency_ms, len(raw_response or ""),
            )

            # 3. 응답 파싱
            memories = self._parse_extraction_response(raw_response)
            if not memories:
                # 오버플로이므로 기억이 없어도 기본 요약 생성
                summary_text = self._build_fallback_summary(cleaned)
                memories = [
                    {"category": "summary", "content": summary_text, "importance": 0.4}
                ]
                logger.debug(
                    "[memory-evo] migrate fallback summary 생성 preview=%r",
                    summary_text[:60],
                )

            # 4. 카테고리 기본값을 summary로 강제
            for mem in memories:
                if mem.get("category") not in _VALID_CATEGORIES:
                    mem["category"] = "summary"

            # 5. 각 기억에 대해 임베딩 생성 + 중복 검사 + 저장
            stored_count = 0
            for mem in memories:
                try:
                    count = await self._process_single_memory(mem)
                    stored_count += count
                except Exception as e:
                    logger.warning(
                        "[memory-evo] migrate 개별 처리 실패 (skip): %s preview=%r",
                        e, mem.get("content", "")[:30],
                    )

            duration_ms = int((time.monotonic() - start_ms) * 1000)
            logger.info(
                "[memory-evo] migrate 완료 candidates=%d stored=%d duration_ms=%d",
                len(memories), stored_count, duration_ms,
            )

            return stored_count

        except Exception as e:
            duration_ms = int((time.monotonic() - start_ms) * 1000)
            logger.error(
                "[memory-evo] migrate 실패: %s duration_ms=%d",
                e, duration_ms, exc_info=True,
            )
            return 0

    def _clean_messages(self, messages: list[dict]) -> list[dict]:
        """assistant 메시지에서 JSON 래핑 제거

        기존 _clean_messages_for_langmem 로직을 이관하여
        **{...}** 마크다운 볼드 래핑 제거 및 JSON text 필드 추출을 수행한다.

        Args:
            messages: 원본 메시지 리스트

        Returns:
            정리된 메시지 리스트
        """
        cleaned = []
        for msg in messages:
            if msg["role"] == "assistant":
                content = msg["content"].strip()
                # **{...}** 마크다운 볼드 래핑 제거
                if content.startswith("**") and content.endswith("**"):
                    content = content[2:-2].strip()
                # JSON에서 text 필드 추출
                try:
                    data = json.loads(content)
                    if isinstance(data, dict) and "text" in data:
                        content = data["text"]
                except (json.JSONDecodeError, TypeError):
                    pass
                cleaned.append({"role": "assistant", "content": content})
            else:
                cleaned.append(msg)
        return cleaned

    def _build_extraction_prompt(self, messages: list[dict]) -> str:
        """기억 추출 프롬프트 생성

        대화 메시지를 텍스트로 변환하고 추출 지시사항과 함께 프롬프트를 구성한다.

        Args:
            messages: 정리된 메시지 리스트

        Returns:
            기억 추출 프롬프트 문자열
        """
        conv_text = "\n".join(
            f"{'사용자' if m['role'] == 'user' else '캐릭터'}: {m['content']}"
            for m in messages
        )
        return f"""아래 대화에서 기억해둘 만한 중요한 정보를 추출해주세요.

대화:
{conv_text}

규칙:
1. 사용자에 대한 사실 정보 (이름, 취미, 직업, 가족 등) → category: "fact"
2. 사용자의 선호도/취향 (좋아하는 것, 싫어하는 것) → category: "preference"
3. 중요한 사건/경험 (오늘 일어난 일, 특별한 경험) → category: "event"
4. 대화의 핵심 요약 → category: "summary"
5. 각 정보의 중요도를 0.0~1.0으로 평가
   - 0.9~1.0: 사용자의 정체성에 관한 핵심 정보 (이름, 직업, 가족)
   - 0.7~0.8: 중요한 사실이나 선호도
   - 0.5~0.6: 일시적 사건이나 일반적 대화 내용
   - 0.3~0.4: 가벼운 대화 요약
6. 이미 알고 있는 정보는 추출하지 않는다
7. 한국어로 간결하게 작성

반드시 아래 JSON 형식으로만 응답:
{{"memories": [{{"category": "fact|preference|event|summary", "content": "내용", "importance": 0.7}}]}}

추출할 정보가 없으면:
{{"memories": []}}"""

    def _parse_extraction_response(self, raw: str) -> list[dict]:
        """LLM 응답에서 memories 배열 파싱

        JSON 파싱을 시도하고, 실패 시 코드 블록 내 JSON도 시도한다.
        각 기억의 필수 필드(category, content, importance)를 검증한다.

        Args:
            raw: LLM의 원시 응답 문자열

        Returns:
            검증된 기억 딕셔너리 리스트. 파싱 실패 시 빈 리스트.
        """
        if not raw or not raw.strip():
            logger.warning("[memory-evo] parse 실패: LLM 응답이 비어 있음")
            return []

        text = raw.strip()

        # 1차: 직접 JSON 파싱
        parsed = self._try_parse_json(text)
        if parsed is not None:
            return self._validate_memories(parsed)

        # 2차: 코드 블록 내 JSON 추출 (```json ... ``` 또는 ``` ... ```)
        if "```" in text:
            code_content = self._extract_code_block(text)
            if code_content:
                parsed = self._try_parse_json(code_content)
                if parsed is not None:
                    return self._validate_memories(parsed)

        # 3차: 텍스트에서 { } 범위 추출
        brace_content = self._extract_brace_content(text)
        if brace_content:
            parsed = self._try_parse_json(brace_content)
            if parsed is not None:
                return self._validate_memories(parsed)

        logger.warning(
            "[memory-evo] parse 실패: JSON 파싱 불가 preview=%r", text[:200]
        )
        return []

    async def _check_duplicate(
        self, embedding: list[float], threshold: float = 0.9
    ) -> Optional[dict]:
        """임베딩 유사도 기반 중복 검사

        기존 장기 기억의 임베딩과 새 기억의 임베딩을 비교하여
        코사인 유사도가 threshold 이상인 기억이 있으면 반환한다.

        Args:
            embedding: 새 기억의 임베딩 벡터
            threshold: 중복 판단 유사도 임계값 (기본값 0.9)

        Returns:
            유사도가 threshold 이상인 기존 기억 딕셔너리, 없으면 None
        """
        existing = self._long_mem.get_all(limit=100)
        if not existing:
            return None

        best_match: Optional[dict] = None
        best_similarity = 0.0

        for mem in existing:
            mem_embedding_blob = mem.get("embedding")
            if mem_embedding_blob is None:
                continue

            try:
                existing_embedding = deserialize_f32(mem_embedding_blob)
                similarity = cosine_similarity(embedding, existing_embedding)

                if similarity >= threshold and similarity > best_similarity:
                    best_similarity = similarity
                    best_match = mem
            except Exception as e:
                logger.debug(
                    "[memory-evo] dedup compare skip id=%d err=%s",
                    mem.get("id", -1), e,
                )

        if best_match:
            logger.debug(
                "[memory-evo] dedup hit id=%d similarity=%.3f",
                best_match["id"], best_similarity,
            )

        return best_match

    # === 내부 헬퍼 메서드 ===

    async def _process_single_memory(self, mem: dict) -> int:
        """단일 기억 항목을 처리 (임베딩 + 중복 검사 + 저장/업데이트)

        Args:
            mem: {"category": str, "content": str, "importance": float}

        Returns:
            저장/업데이트 성공 시 1, 아니면 0
        """
        content = mem["content"]
        category = mem["category"]
        importance = mem["importance"]

        # 임베딩 생성
        embed_start = time.monotonic()
        embedding_vec = await self._embedding.embed(content)
        embed_latency_ms = int((time.monotonic() - embed_start) * 1000)
        logger.debug(
            "[memory-evo] embed 완료 latency_ms=%d dims=%d",
            embed_latency_ms, len(embedding_vec),
        )
        embedding_blob = serialize_f32(embedding_vec)

        # 중복 검사
        duplicate = await self._check_duplicate(embedding_vec, threshold=0.9)

        if duplicate:
            # 기존 기억 업데이트
            self._long_mem.update(
                memory_id=duplicate["id"],
                content=content,
                importance=max(importance, duplicate.get("importance", 0.5)),
                embedding=embedding_blob,
            )
            logger.debug(
                "[memory-evo] dedup update id=%d category=%s preview=%r",
                duplicate["id"], category, content[:30],
            )
        else:
            # 신규 기억 저장
            mem_id = self._long_mem.store(
                category=category,
                content=content,
                importance=importance,
                embedding=embedding_blob,
            )
            logger.debug(
                "[memory-evo] new insert id=%d category=%s preview=%r",
                mem_id, category, content[:30],
            )

        return 1

    @staticmethod
    def _try_parse_json(text: str) -> Optional[dict]:
        """JSON 파싱 시도. 성공하면 파싱 결과, 실패하면 None."""
        try:
            return json.loads(text)
        except (json.JSONDecodeError, TypeError):
            return None

    @staticmethod
    def _extract_code_block(text: str) -> Optional[str]:
        """마크다운 코드 블록에서 내용 추출

        ```json ... ``` 또는 ``` ... ``` 패턴에서 내용을 추출한다.

        Args:
            text: 마크다운 코드 블록이 포함된 문자열

        Returns:
            코드 블록 내용. 찾지 못하면 None.
        """
        lines = text.split("\n")
        inside_block = False
        block_lines = []

        for line in lines:
            stripped = line.strip()
            if stripped.startswith("```") and not inside_block:
                inside_block = True
                # ```json 같은 언어 식별자 제거
                continue
            elif stripped == "```" and inside_block:
                break
            elif inside_block:
                block_lines.append(line)

        if block_lines:
            return "\n".join(block_lines).strip()
        return None

    @staticmethod
    def _extract_brace_content(text: str) -> Optional[str]:
        """텍스트에서 첫 번째 { } 범위를 추출

        중첩된 중괄호를 고려하여 올바른 범위를 찾는다.

        Args:
            text: JSON이 포함될 수 있는 문자열

        Returns:
            { } 범위의 문자열. 찾지 못하면 None.
        """
        start = text.find("{")
        if start == -1:
            return None

        depth = 0
        for i in range(start, len(text)):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    return text[start : i + 1]
        return None

    @staticmethod
    def _validate_memories(parsed: dict) -> list[dict]:
        """파싱된 JSON에서 memories 배열 검증

        필수 필드(category, content, importance)를 확인하고,
        유효하지 않은 카테고리는 기본값("fact")으로 교정한다.

        Args:
            parsed: JSON 파싱 결과 딕셔너리

        Returns:
            검증된 기억 딕셔너리 리스트
        """
        if not isinstance(parsed, dict):
            return []

        memories_raw = parsed.get("memories", [])
        if not isinstance(memories_raw, list):
            return []

        validated = []
        for item in memories_raw:
            if not isinstance(item, dict):
                continue

            content = item.get("content")
            if not content or not isinstance(content, str) or not content.strip():
                continue

            category = item.get("category", "fact")
            if category not in _VALID_CATEGORIES:
                category = "fact"

            try:
                importance = float(item.get("importance", 0.5))
                importance = max(0.0, min(1.0, importance))
            except (TypeError, ValueError):
                importance = 0.5

            validated.append(
                {
                    "category": category,
                    "content": content.strip(),
                    "importance": importance,
                }
            )

        return validated

    def _build_fallback_summary(self, messages: list[dict]) -> str:
        """LLM 추출 실패 시 기본 요약 생성

        오버플로 메시지의 간단한 내용 요약을 반환한다.

        Args:
            messages: 정리된 메시지 리스트

        Returns:
            기본 요약 문자열
        """
        parts = []
        for msg in messages[:5]:  # 최대 5개까지만
            role = "사용자" if msg["role"] == "user" else "캐릭터"
            content = msg["content"][:50]
            parts.append(f"{role}: {content}")
        return "대화 요약: " + " / ".join(parts)
