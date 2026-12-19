"""ConversationOrchestrator._on_image 단위 테스트 (Wave 4 D1)

검증 범위 (src/core/orchestrator.py):
- 비전 미지원 모델 + 이미지 → LLM 호출 0회, BT 에러 메시지 송신
- 비전 지원 모델 + 이미지 + 빈 텍스트 → 기본 프롬프트로 _process_message 호출
- 비전 지원 모델 + 이미지 + 텍스트 → 텍스트 그대로 _process_message 호출
- 모든 이미지 호출에서 image_data_urls=[1장] 가 _process_message로 전달
- _process_message 시그니처가 image_data_urls 기본값 None을 갖는지 (회귀 안전)
- ConversationStore에는 텍스트만 저장 (이미지 data URL 누적 방지) — 시그니처/구현 검증

설계:
- ConversationOrchestrator.__init__은 무거우므로 __new__로 빈 인스턴스 생성 후
  필요한 속성만 mock으로 주입한다. (test_memory_handlers.py의 MockOrchestrator
  패턴은 Mixin 전용이라 _on_image에 적용 불가 — _on_image는 본 클래스 메서드)
- _process_message는 AsyncMock으로 교체하여 호출 인자만 캡처. _on_image의
  계약(인자 변환·분기·라우팅)이 단위 테스트의 관심사.
- dbus_next는 import 시점에 stub 처리 (test_memory_handlers.py와 동일).

상위 플랜: docs/plans/llm-default-and-image-upload-e2e-verification-plan-2026-04-27.md §7-1
"""
from __future__ import annotations

import base64
import inspect
import sys
import types
from unittest.mock import AsyncMock, MagicMock

import pytest


# ---------------------------------------------------------------------------
# dbus_next stub — orchestrator import 시 dbus_next.aio 등이 필요
# (tests/test_memory_handlers.py 와 동일 패턴)
# ---------------------------------------------------------------------------
_dbus_submodules = (
    "dbus_next",
    "dbus_next.aio",
    "dbus_next.signature",
    "dbus_next.service",
)
for _mod_name in _dbus_submodules:
    if _mod_name not in sys.modules:
        sys.modules[_mod_name] = types.ModuleType(_mod_name)
sys.modules["dbus_next"].BusType = MagicMock()
sys.modules["dbus_next.aio"].MessageBus = MagicMock()
sys.modules["dbus_next.signature"].Variant = MagicMock()
sys.modules["dbus_next.service"].ServiceInterface = MagicMock()
sys.modules["dbus_next.service"].method = MagicMock(
    side_effect=lambda *a, **kw: lambda f: f
)

from src.bluetooth.image_buffer import ImagePayload  # noqa: E402
from src.core.orchestrator import ConversationOrchestrator  # noqa: E402


# ---------------------------------------------------------------------------
# 빈 오케스트레이터 fixture — __init__ 우회
# ---------------------------------------------------------------------------

def _make_orch(model_id: str) -> ConversationOrchestrator:
    """__init__을 거치지 않고 _on_image가 의존하는 속성만 채워 넣은 인스턴스."""
    orch = ConversationOrchestrator.__new__(ConversationOrchestrator)
    # _on_image가 직접 참조하는 속성 3개
    orch._llm = MagicMock()
    orch._llm.model_id = model_id  # property 흉내 (MagicMock 속성으로 충분)
    orch._bt_server = MagicMock()
    orch._bt_server.send = AsyncMock()
    # _on_image는 _process_message를 호출 — AsyncMock으로 교체해 호출 인자 캡처
    orch._process_message = AsyncMock()
    return orch


def _make_payload(*, bytes_: bytes = b"\xff\xd8\xff\xe0FAKEJPEG",
                  mime: str = "image/jpeg",
                  text: str = "",
                  width: int = 320,
                  height: int = 240) -> ImagePayload:
    return ImagePayload(
        bytes_=bytes_, mime=mime, text=text, width=width, height=height,
    )


# ============================================================================
# 케이스 1: 비전 미지원 모델 + 이미지 → BT 에러 송신, LLM/_process_message 미호출
# ============================================================================

class TestOnImageVisionGuardBlocksUnsupportedModels:
    async def test_unsupported_model_sends_error_and_skips_llm(self):
        orch = _make_orch(model_id="google/gemini-2.5-flash-lite")
        payload = _make_payload(text="이미지 봐줘")

        await orch._on_image(payload)

        # _process_message 호출 안 됨 (LLM 호출 0회로 이어짐)
        orch._process_message.assert_not_awaited()

        # BT 에러 메시지가 정확히 1회 송신
        orch._bt_server.send.assert_awaited_once()
        sent_msg = orch._bt_server.send.await_args[0][0]
        assert sent_msg["type"] == "error", \
            f"VISION_NOT_SUPPORTED 메시지 타입은 error여야 함: {sent_msg}"
        assert sent_msg["code"] == "VISION_NOT_SUPPORTED"
        assert "이미지" in sent_msg["message"], \
            f"한국어 안내 문구 누락: {sent_msg['message']!r}"


# ============================================================================
# 케이스 2: 비전 지원 + 이미지 + 빈 텍스트 → 기본 프롬프트로 라우팅
# ============================================================================

class TestOnImageEmptyTextUsesDefaultPrompt:
    async def test_empty_text_falls_back_to_default_prompt(self):
        orch = _make_orch(model_id="openai/gpt-5-mini")
        payload = _make_payload(text="")

        await orch._on_image(payload)

        orch._process_message.assert_awaited_once()
        kwargs = orch._process_message.await_args.kwargs
        # 기본 프롬프트 검증 — 코드의 정확한 한국어 문자열과 일치해야 함
        assert kwargs.get("text") == "이 이미지를 봐줘.", \
            f"빈 텍스트 시 기본 프롬프트 누락: {kwargs}"
        assert kwargs.get("source") == "image"
        # data URL 1장 전달
        urls = kwargs.get("image_data_urls")
        assert isinstance(urls, list) and len(urls) == 1
        assert urls[0].startswith("data:image/jpeg;base64,"), \
            f"data URL prefix 불일치: {urls[0][:50]}"

        # BT 에러는 송신되지 않아야 함 (정상 흐름)
        orch._bt_server.send.assert_not_called()

    async def test_whitespace_only_text_also_uses_default_prompt(self):
        """공백만 있는 텍스트도 기본 프롬프트로 fallback (코드: text.strip()) ."""
        orch = _make_orch(model_id="openai/gpt-5-mini")
        payload = _make_payload(text="   \n\t ")

        await orch._on_image(payload)

        kwargs = orch._process_message.await_args.kwargs
        assert kwargs["text"] == "이 이미지를 봐줘."


# ============================================================================
# 케이스 3: 비전 지원 + 이미지 + 텍스트 → 텍스트 그대로 라우팅
# ============================================================================

class TestOnImageWithTextPreservesUserText:
    async def test_user_text_is_passed_through(self):
        orch = _make_orch(model_id="openai/gpt-5-mini")
        payload = _make_payload(
            bytes_=b"PNGFAKE",
            mime="image/png",
            text="이 사진 분위기 어때?",
        )

        await orch._on_image(payload)

        orch._process_message.assert_awaited_once()
        kwargs = orch._process_message.await_args.kwargs
        assert kwargs["text"] == "이 사진 분위기 어때?", \
            f"사용자 텍스트가 변경됨: {kwargs['text']!r}"
        assert kwargs["source"] == "image"

        urls = kwargs["image_data_urls"]
        assert len(urls) == 1
        # data URL 인코딩 검증 — base64로 다시 디코딩하면 원본 바이트와 일치
        prefix = "data:image/png;base64,"
        assert urls[0].startswith(prefix)
        decoded = base64.b64decode(urls[0][len(prefix):])
        assert decoded == b"PNGFAKE"


# ============================================================================
# 케이스 4: ConversationStore에는 텍스트만 저장 (image_data_urls는 transient)
# ============================================================================

class TestOnImageDoesNotPersistImageDataUrls:
    """이미지 data URL은 1턴짜리이며 ConversationStore/단기 기억에 누적되면 안 됨.

    _on_image 본인은 ConversationStore에 직접 쓰지 않는다 — 저장 책임은
    _process_message 내부의 conv_store.add 가 맡는다. 그 호출은 `text` 만
    인자로 사용하며 image_data_urls를 전달하지 않는다 (코드 414줄:
    `self._conv_store.add("user", source, text)` ).

    본 테스트는 _on_image가 _process_message에 image_data_urls를 keyword로만
    전달하고, ConversationStore 저장 책임을 자기 자신이 흉내내지 않는지 검증.
    실제 store 미저장 동작은 추후 통합 테스트에서 별도 검증.
    """

    async def test_on_image_does_not_touch_conversation_store_directly(self):
        orch = _make_orch(model_id="openai/gpt-5-mini")
        # _on_image가 만약 _conv_store를 직접 만지면 AttributeError가 나야 함
        orch._conv_store = MagicMock()  # 만지면 spy 기록됨

        payload = _make_payload(text="hi")
        await orch._on_image(payload)

        # _on_image는 ConversationStore를 직접 호출하지 않아야 한다
        orch._conv_store.add.assert_not_called()
        # _process_message에 위임만 한다
        orch._process_message.assert_awaited_once()


# ============================================================================
# 케이스 5: _process_message 시그니처 회귀 안전 — image_data_urls 기본값 None
# ============================================================================

class TestProcessMessageSignatureBackCompat:
    """`_process_message(text, source)` 같은 기존 호출 (음성/텍스트 흐름)이
    image_data_urls 파라미터 추가로 깨지지 않는지 시그니처 검증.

    실제 음성 호출 자리: `_process_message(text, source="voice")` 등
    """

    def test_image_data_urls_has_default_none(self):
        sig = inspect.signature(ConversationOrchestrator._process_message)
        params = sig.parameters
        assert "image_data_urls" in params, \
            "_process_message에 image_data_urls 파라미터 누락"
        param = params["image_data_urls"]
        assert param.default is None, \
            f"image_data_urls 기본값이 None이 아님: {param.default!r}"

    def test_existing_callers_signature_unchanged(self):
        """기존 호출 위치(`_process_message(text, source="voice")` 등)가
        그대로 동작 가능하도록 text/source 파라미터 위치 보존."""
        sig = inspect.signature(ConversationOrchestrator._process_message)
        names = list(sig.parameters)
        # self, text, source, image_data_urls 순서
        assert names[0] == "self"
        assert names[1] == "text"
        assert names[2] == "source"
        # image_data_urls는 마지막이며 keyword-only로 호출되어도 무방
        assert "image_data_urls" in names[3:]
