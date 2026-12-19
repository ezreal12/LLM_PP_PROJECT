"""conversation_history_request 핸들러 및 기존 핸들러 라우팅 테스트"""
import pytest
from unittest.mock import AsyncMock
from src.bluetooth.handler import MessageHandler


def _make_handler(**overrides):
    """필수 콜백을 AsyncMock으로 채워 MessageHandler를 생성하는 헬퍼"""
    defaults = dict(
        on_setting=AsyncMock(),
        on_mic_control=AsyncMock(),
        on_chat=AsyncMock(),
        on_wifi_config=AsyncMock(),
        on_status_request=AsyncMock(),
        on_settings_request=AsyncMock(),
    )
    defaults.update(overrides)
    return MessageHandler(**defaults)


class TestConversationHistoryRequestHandler:
    @pytest.mark.asyncio
    async def test_routes_history_request(self):
        callback = AsyncMock()
        handler = _make_handler(on_conversation_history_request=callback)
        await handler.handle({
            "type": "conversation_history_request",
            "before_id": "msg_10",
            "limit": 50,
        })
        callback.assert_awaited_once_with("msg_10", 50)

    @pytest.mark.asyncio
    async def test_routes_history_request_null_before_id(self):
        callback = AsyncMock()
        handler = _make_handler(on_conversation_history_request=callback)
        await handler.handle({
            "type": "conversation_history_request",
            "before_id": None,
            "limit": 30,
        })
        callback.assert_awaited_once_with(None, 30)

    @pytest.mark.asyncio
    async def test_default_limit_is_50(self):
        callback = AsyncMock()
        handler = _make_handler(on_conversation_history_request=callback)
        await handler.handle({
            "type": "conversation_history_request",
        })
        callback.assert_awaited_once_with(None, 50)

    @pytest.mark.asyncio
    async def test_no_callback_does_not_raise(self):
        handler = _make_handler()  # on_conversation_history_request 미설정
        # 콜백 없어도 에러 없이 무시되어야 함
        await handler.handle({
            "type": "conversation_history_request",
            "before_id": "msg_5",
            "limit": 20,
        })

    @pytest.mark.asyncio
    async def test_chat_still_routes(self):
        chat_cb = AsyncMock()
        handler = _make_handler(on_chat=chat_cb)
        await handler.handle({"type": "chat", "text": "hello"})
        chat_cb.assert_awaited_once_with("hello", client_msg_id=None)


class TestResetPairingRequestHandler:
    """비대칭 페어링 비상 회복용 reset_pairing_request 라우팅 테스트"""

    @pytest.mark.asyncio
    async def test_routes_reset_pairing_request(self):
        callback = AsyncMock()
        handler = _make_handler(on_reset_pairing_request=callback)
        await handler.handle({"type": "reset_pairing_request"})
        callback.assert_awaited_once_with()

    @pytest.mark.asyncio
    async def test_no_callback_does_not_raise(self):
        handler = _make_handler()
        await handler.handle({"type": "reset_pairing_request"})

    @pytest.mark.asyncio
    async def test_does_not_affect_other_handlers(self):
        reset_cb = AsyncMock()
        chat_cb = AsyncMock()
        handler = _make_handler(
            on_reset_pairing_request=reset_cb,
            on_chat=chat_cb,
        )
        await handler.handle({"type": "chat", "text": "hi"})
        chat_cb.assert_awaited_once()
        reset_cb.assert_not_awaited()
