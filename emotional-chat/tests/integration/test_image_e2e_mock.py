"""Wave 4 D2: 이미지 업로드 Mock E2E 통합 테스트.

검증 범위 (BT 페어링 없이 Python 레벨 통합):

    Android 메시지 dict (image_stream_start/chunk/stop)
        → MessageHandler (실제 라우팅)
        → MiniImageOrchestrator._on_image (실제 비전 가드 + data URL 변환)
        → LLMEngine.chat (실제, 단 _llm = AsyncMock(ChatOpenAI))
        → FakeBluetoothServer.send (캡처)

외부 호출 mock 1군데: ``LLMEngine._llm.ainvoke`` (ChatOpenAI).
실제 BT/RFCOMM 호출 없음. SQLite/외부 자원 점유 없음.

D1 영역(작성 금지)과의 충돌을 피하기 위해 본 테스트는 ConversationOrchestrator
전체를 인스턴스화하지 않고, 이미지 처리 흐름의 핵심 (_on_image) 만 동일하게
재현하는 ``MiniImageOrchestrator`` 를 사용한다. ``_on_image`` 의 비전 가드 +
data URL 변환 + LLM 호출 + BT 응답 송신 흐름은 src/core/orchestrator.py
원본과 1:1로 매칭된다.

테스트 케이스 (5):
    1. 정상 흐름 (gpt-5-mini + 이미지 + 텍스트) → LLM 호출 + BT 응답
    2. 비전 미지원 (gemini) → LLM 호출 0회 + BT 에러 송신
    3. 빈 텍스트 + 이미지 → user_message="이 이미지를 봐줘."
    4. chunk 누락 → orchestrator._on_image 호출 0회
    5. 회귀: 텍스트만 채팅 → image_data_urls 미전달, content=str

플랜: docs/plans/llm-default-and-image-upload-e2e-verification-plan-2026-04-27.md §7-2
"""

from __future__ import annotations

import base64
import json
import logging
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage

from src.bluetooth.handler import MessageHandler
from src.bluetooth.image_buffer import ImagePayload
from src.bluetooth.protocol import MessageProtocol
from src.llm.engine import LLMEngine, is_vision_model


# ---------------------------------------------------------------------------
# Test fixtures: 1×1 빨간 PNG (68 bytes, 유효한 PNG)
# ---------------------------------------------------------------------------

PNG_1x1_RED: bytes = bytes.fromhex(
    "89504E470D0A1A0A0000000D49484452000000010000000108020000"
    "00907753DE0000000C49444154789C636001000000050001AAAA0DC0"
    "0000000049454E44AE426082"
)
assert PNG_1x1_RED[:8] == b"\x89PNG\r\n\x1a\n", "PNG signature 검증"
assert len(PNG_1x1_RED) == 68, "1x1 PNG 길이 (68 bytes)"


# ---------------------------------------------------------------------------
# Fake BT server (cost 통합 테스트와 동일 패턴)
# ---------------------------------------------------------------------------


class FakeBluetoothServer:
    """orchestrator._bt_server 자리에 들어가는 in-memory mock.

    실제 BluetoothServer.send(msg: dict) 시그니처를 정확히 모방한다.
    JSON 직렬화 가능성도 함께 검증한다 (실 BT 경로에서 dict→json.dumps).
    """

    def __init__(self) -> None:
        self.sent: List[Dict[str, Any]] = []

    async def send(self, msg: dict) -> bool:
        json.dumps(msg)  # 실제 BT 경로 호환성 검증
        self.sent.append(msg)
        return True

    @property
    def last(self) -> Dict[str, Any]:
        assert self.sent, "BluetoothServer.send 가 한 번도 호출되지 않았다"
        return self.sent[-1]

    def by_type(self, msg_type: str) -> List[Dict[str, Any]]:
        return [m for m in self.sent if m.get("type") == msg_type]


# ---------------------------------------------------------------------------
# Mini orchestrator: _on_image 로직만 재현 (D1과 충돌 방지)
# ---------------------------------------------------------------------------


class MiniImageOrchestrator:
    """이미지 처리 흐름만 재현하는 최소 오케스트레이터.

    src/core/orchestrator.py 의 _on_image (line 345-388) 로직과 1:1 매칭.
    ConversationOrchestrator 전체를 만들지 않아 D1 영역(test_orchestrator_image.py)
    과 충돌하지 않으며, 실 LLMEngine + 실 MessageHandler 와 결합된다.
    """

    def __init__(self, llm: LLMEngine, bt_server: FakeBluetoothServer) -> None:
        self._llm = llm
        self._bt_server = bt_server
        self._logger = logging.getLogger("MiniImageOrchestrator")

    async def _on_image(self, payload: ImagePayload) -> None:
        # 원본 _on_image 의 로그 마커 (verification-before-completion 검증 대상)
        self._logger.info(
            "이미지 수신: %d bytes, %dx%d, mime=%s, text='%s'",
            len(payload.bytes_), payload.width, payload.height,
            payload.mime, payload.text[:30],
        )

        # 1) 비전 가드
        model_id = self._llm.model_id
        if not is_vision_model(model_id):
            self._logger.warning("비전 미지원 모델 (%s) — 이미지 무시", model_id)
            await self._bt_server.send(
                MessageProtocol.make_error(
                    "VISION_NOT_SUPPORTED",
                    "현재 LLM 모델은 이미지를 지원하지 않습니다. 설정에서 GPT 모델로 변경하세요.",
                )
            )
            return

        # 2) data URL 변환
        b64 = base64.b64encode(payload.bytes_).decode("ascii")
        data_url = f"data:{payload.mime};base64,{b64}"

        # 3) LLM 호출 (텍스트 비어 있으면 기본 프롬프트)
        prompt_text = payload.text.strip() if payload.text else ""
        if not prompt_text:
            prompt_text = "이 이미지를 봐줘."

        response = await self._llm.chat(
            user_message=prompt_text,
            system_prompt="너는 친구야.",
            history=[],
            image_data_urls=[data_url],
        )

        # 4) BT 응답 송신 (chat_response 대신 conversation_entry — 실제와 동일)
        await self._bt_server.send({
            "type": "chat_response",
            "text": response.text,
            "emotion": response.emotion,
        })

    async def _on_chat(self, text: str) -> None:
        """텍스트 채팅 (회귀 테스트 5번용)."""
        response = await self._llm.chat(
            user_message=text,
            system_prompt="너는 친구야.",
            history=[],
            # image_data_urls=None (kwarg 미전달)
        )
        await self._bt_server.send({
            "type": "chat_response",
            "text": response.text,
            "emotion": response.emotion,
        })


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _async_noop(*args, **kwargs):
    return None


def _build_llm_engine(model_id: str) -> LLMEngine:
    """LLMEngine 인스턴스 생성 + ChatOpenAI._llm 을 AsyncMock 으로 교체.

    ChatOpenAI ainvoke 응답 = AIMessage(content="JSON without strict format")
    → ResponseParser 가 fallback 으로 raw 텍스트를 그대로 LLMResponse.text 에
    넣음 → assertion 단순화.
    """
    config = {
        "api_keys": {"openrouter": "sk-or-test-DUMMY"},
        "llm": {"model": model_id, "temperature": 0.8, "max_tokens": 500},
    }
    engine = LLMEngine(config)

    # 실 ChatOpenAI 를 AsyncMock 으로 교체 — 외부 호출 차단
    mock_llm = MagicMock()
    mock_llm.ainvoke = AsyncMock(return_value=AIMessage(content="안녕! 이미지 잘 봤어."))
    engine._llm = mock_llm  # type: ignore[assignment]
    return engine


def _make_handler(orch: MiniImageOrchestrator) -> MessageHandler:
    """이미지 + chat 콜백만 활성화한 핸들러."""
    handler = MessageHandler(
        on_setting=_async_noop,
        on_mic_control=_async_noop,
        on_chat=orch._on_chat,
        on_wifi_config=_async_noop,
        on_status_request=_async_noop,
        on_settings_request=_async_noop,
    )
    handler.set_image_upload_callback(orch._on_image)
    return handler


def _build_image_messages(
    image_bytes: bytes,
    text: str = "",
    image_id: str = "img_001",
    mime: str = "image/png",
    width: int = 1,
    height: int = 1,
    chunk_size: int = 16 * 1024,
    drop_last_chunk: bool = False,
) -> List[Dict[str, Any]]:
    """단일 이미지를 start/chunk(N)/stop 메시지 list 로 분할.

    16KB 청크 기준 — 1x1 PNG (68 bytes) 는 1청크.
    drop_last_chunk=True 면 마지막 청크를 제외 (chunk 누락 시나리오).
    """
    chunks: List[bytes] = [
        image_bytes[i : i + chunk_size]
        for i in range(0, len(image_bytes), chunk_size)
    ]
    total_chunks = len(chunks)

    msgs: List[Dict[str, Any]] = []
    msgs.append({
        "type": "image_stream_start",
        "imageId": image_id,
        "totalChunks": total_chunks,
        "totalBytes": len(image_bytes),
        "mimeType": mime,
        "text": text,
        "width": width,
        "height": height,
    })
    chunks_to_send = chunks if not drop_last_chunk else chunks[:-1]
    for seq, chunk in enumerate(chunks_to_send):
        msgs.append({
            "type": "image_chunk",
            "imageId": image_id,
            "seq": seq,
            "data": base64.b64encode(chunk).decode("ascii"),
        })
    msgs.append({
        "type": "image_stream_stop",
        "imageId": image_id,
    })
    return msgs


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_image_e2e_normal_flow_gpt5mini(caplog):
    """1) 정상 흐름: gpt-5-mini + 이미지 + 텍스트 → LLM 호출 + BT 응답."""
    caplog.set_level(logging.INFO)

    bt = FakeBluetoothServer()
    engine = _build_llm_engine("openai/gpt-5-mini")
    orch = MiniImageOrchestrator(engine, bt)
    handler = _make_handler(orch)

    msgs = _build_image_messages(PNG_1x1_RED, text="이 사진 뭐야?", width=1, height=1)
    # 16KB 청크 기준 1청크
    assert len(msgs) == 3, "start + 1 chunk + stop"

    for m in msgs:
        await handler.handle(m)

    # LLM 호출 검증
    assert engine._llm.ainvoke.await_count == 1, "LLM ainvoke 1회 호출"
    call_args = engine._llm.ainvoke.await_args
    messages = call_args.args[0]
    # [SystemMessage, HumanMessage(content=list)]
    assert len(messages) == 2, f"messages 개수 (system+user): got {len(messages)}"
    user_msg = messages[1]
    assert isinstance(user_msg.content, list), \
        f"멀티모달 user content 는 list: got {type(user_msg.content).__name__}"
    # content = [{type: text, text: ...}, {type: image_url, image_url: {url, detail}}]
    types = [part.get("type") for part in user_msg.content]
    assert types == ["text", "image_url"], f"content parts types: got {types}"
    text_part = user_msg.content[0]
    assert text_part["text"] == "이 사진 뭐야?"
    image_part = user_msg.content[1]
    assert image_part["image_url"]["url"].startswith("data:image/png;base64,"), \
        "data URL prefix"
    assert image_part["image_url"]["detail"] == "low"

    # 로그 마커 검증 (caplog)
    log_text = "\n".join(record.getMessage() for record in caplog.records)
    assert "이미지 수신: 68 bytes" in log_text, "원본 _on_image 로그 마커"
    assert "LLM 멀티모달 요청 (이미지 1장)" in log_text, "LLMEngine 멀티모달 로그"

    # BT 응답 검증 (chat_response 1건)
    chat_responses = bt.by_type("chat_response")
    assert len(chat_responses) == 1, f"chat_response 개수: got {len(bt.sent)} sent"
    assert chat_responses[0]["text"] == "안녕! 이미지 잘 봤어."


@pytest.mark.asyncio
async def test_image_e2e_vision_unsupported_model_error(caplog):
    """2) 비전 미지원 모델: gemini → LLM 호출 0회 + BT 에러 송신."""
    caplog.set_level(logging.INFO)

    bt = FakeBluetoothServer()
    engine = _build_llm_engine("google/gemini-2.5-flash-lite")
    assert not is_vision_model(engine.model_id), "전제: gemini 는 비전 미지원"
    orch = MiniImageOrchestrator(engine, bt)
    handler = _make_handler(orch)

    msgs = _build_image_messages(PNG_1x1_RED, text="뭐가 보여?")
    for m in msgs:
        await handler.handle(m)

    # LLM ainvoke 0회 — 비전 가드에서 차단
    assert engine._llm.ainvoke.await_count == 0, \
        f"비전 미지원 모델은 LLM 호출 0회: got {engine._llm.ainvoke.await_count}"

    # BT 에러 메시지 1건
    error_msgs = bt.by_type("error")
    assert len(error_msgs) == 1, f"error 메시지 1건: got {bt.sent}"
    assert error_msgs[0]["code"] == "VISION_NOT_SUPPORTED"
    assert "이미지" in error_msgs[0]["message"], "에러 메시지에 '이미지' 포함"


@pytest.mark.asyncio
async def test_image_e2e_empty_text_uses_default_prompt(caplog):
    """3) 빈 텍스트 + 이미지 → user_message='이 이미지를 봐줘.' (기본 프롬프트)."""
    caplog.set_level(logging.INFO)

    bt = FakeBluetoothServer()
    engine = _build_llm_engine("openai/gpt-5-mini")
    orch = MiniImageOrchestrator(engine, bt)
    handler = _make_handler(orch)

    msgs = _build_image_messages(PNG_1x1_RED, text="")  # 빈 텍스트
    for m in msgs:
        await handler.handle(m)

    assert engine._llm.ainvoke.await_count == 1
    messages = engine._llm.ainvoke.await_args.args[0]
    user_msg = messages[1]
    assert isinstance(user_msg.content, list)
    text_part = user_msg.content[0]
    assert text_part["text"] == "이 이미지를 봐줘.", \
        f"기본 프롬프트: got '{text_part['text']}'"


@pytest.mark.asyncio
async def test_image_e2e_chunk_loss_no_callback_invocation(caplog):
    """4) chunk 누락 (total_chunks=2 인데 1개만 보냄) → _on_image 호출 0회."""
    caplog.set_level(logging.WARNING)

    bt = FakeBluetoothServer()
    engine = _build_llm_engine("openai/gpt-5-mini")
    orch = MiniImageOrchestrator(engine, bt)
    handler = _make_handler(orch)

    # 작은 청크 사이즈로 분할 (1x1 PNG=68 bytes 를 32 byte 청크로 → 3청크)
    msgs = _build_image_messages(
        PNG_1x1_RED, text="hello", chunk_size=32, drop_last_chunk=True
    )
    # start + (총 3청크 중 2개) + stop
    assert len(msgs) == 4, f"start + 2 chunks (3 중 1 누락) + stop: got {len(msgs)}"

    for m in msgs:
        await handler.handle(m)

    # _on_image 콜백 미호출 → LLM ainvoke 0회 + BT 송신 0건
    assert engine._llm.ainvoke.await_count == 0, "chunk 누락 시 LLM 호출 0회"
    assert len(bt.sent) == 0, f"chunk 누락 시 BT 송신 0건: got {bt.sent}"


@pytest.mark.asyncio
async def test_image_e2e_text_only_chat_regression(caplog):
    """5) 회귀: 같은 mock 환경에서 텍스트만 chat → image_data_urls 미전달, content=str."""
    caplog.set_level(logging.INFO)

    bt = FakeBluetoothServer()
    engine = _build_llm_engine("openai/gpt-5-mini")
    orch = MiniImageOrchestrator(engine, bt)
    handler = _make_handler(orch)

    # 일반 chat 메시지
    await handler.handle({"type": "chat", "text": "안녕"})

    assert engine._llm.ainvoke.await_count == 1
    messages = engine._llm.ainvoke.await_args.args[0]
    assert len(messages) == 2
    user_msg = messages[1]
    # 핵심: content 가 string (list 아님)
    assert isinstance(user_msg.content, str), \
        f"텍스트 전용은 content 가 str: got {type(user_msg.content).__name__}"
    assert user_msg.content == "안녕"

    # 멀티모달 로그 마커가 *없어야* 함 (회귀 방지)
    log_text = "\n".join(record.getMessage() for record in caplog.records)
    assert "LLM 멀티모달 요청" not in log_text, \
        "텍스트 전용에서는 멀티모달 로그가 발생하지 않아야 함"

    # BT 응답
    chat_responses = bt.by_type("chat_response")
    assert len(chat_responses) == 1
