"""비용 핸들러 라우팅 + CostHandlersMixin 단위 테스트.

검증 범위:
1. handler.py의 MessageHandler가 cost_*_request 3종을 정확한 콜백으로 라우팅
2. cost_history_request의 page/page_size 정수 인자 추출
3. CostHandlersMixin 메서드:
   - tracker=None 시 안전 동작 (요약/이력은 무응답+로그, clear는 ack(success=False))
   - tracker=AsyncMock 시 정확한 BT 메시지 송신
"""
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.bluetooth.handler import MessageHandler
from src.core.cost_handlers import CostHandlersMixin


# ============================================================================
# 1. MessageHandler 라우팅 테스트
# ============================================================================


def _make_handler(
    on_cost_summary_request=None,
    on_cost_history_request=None,
    on_cost_clear_request=None,
):
    """필수 콜백은 AsyncMock, cost 콜백만 주입받는 헬퍼."""
    return MessageHandler(
        on_setting=AsyncMock(),
        on_mic_control=AsyncMock(),
        on_chat=AsyncMock(),
        on_wifi_config=AsyncMock(),
        on_status_request=AsyncMock(),
        on_settings_request=AsyncMock(),
        on_cost_summary_request=on_cost_summary_request,
        on_cost_history_request=on_cost_history_request,
        on_cost_clear_request=on_cost_clear_request,
    )


@pytest.mark.asyncio
async def test_routing_cost_summary_request_calls_callback():
    cb = AsyncMock()
    handler = _make_handler(on_cost_summary_request=cb)
    await handler.handle({"type": "cost_summary_request"})
    cb.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_routing_cost_history_request_extracts_page_and_size():
    cb = AsyncMock()
    handler = _make_handler(on_cost_history_request=cb)
    await handler.handle(
        {"type": "cost_history_request", "page": 3, "page_size": 25}
    )
    cb.assert_awaited_once_with(3, 25)


@pytest.mark.asyncio
async def test_routing_cost_history_request_defaults_when_missing():
    cb = AsyncMock()
    handler = _make_handler(on_cost_history_request=cb)
    await handler.handle({"type": "cost_history_request"})
    cb.assert_awaited_once_with(1, 50)


@pytest.mark.asyncio
async def test_routing_cost_history_request_default_page_size_only():
    cb = AsyncMock()
    handler = _make_handler(on_cost_history_request=cb)
    await handler.handle({"type": "cost_history_request", "page": 5})
    cb.assert_awaited_once_with(5, 50)


@pytest.mark.asyncio
async def test_routing_cost_history_request_invalid_page_falls_back_to_one():
    cb = AsyncMock()
    handler = _make_handler(on_cost_history_request=cb)
    await handler.handle(
        {"type": "cost_history_request", "page": "abc", "page_size": "xyz"}
    )
    cb.assert_awaited_once_with(1, 50)


@pytest.mark.asyncio
async def test_routing_cost_history_request_negative_page_clamped():
    cb = AsyncMock()
    handler = _make_handler(on_cost_history_request=cb)
    await handler.handle(
        {"type": "cost_history_request", "page": -3, "page_size": 0}
    )
    cb.assert_awaited_once_with(1, 50)


@pytest.mark.asyncio
async def test_routing_cost_clear_request_calls_callback():
    cb = AsyncMock()
    handler = _make_handler(on_cost_clear_request=cb)
    await handler.handle({"type": "cost_clear_request"})
    cb.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_routing_cost_handlers_unregistered_does_not_crash(caplog):
    """콜백 미등록 시 경고만 남기고 통과."""
    handler = _make_handler()  # 모든 cost 콜백 None
    await handler.handle({"type": "cost_summary_request"})
    await handler.handle({"type": "cost_history_request", "page": 1})
    await handler.handle({"type": "cost_clear_request"})
    # 예외 없이 완료되면 통과


# ============================================================================
# 2. CostHandlersMixin 직접 단위 테스트
# ============================================================================


class _StubOrchestrator(CostHandlersMixin):
    """믹스인을 호스팅하기 위한 최소 stub.

    - self._bt_server.send: AsyncMock
    - self._cost_tracker: 테스트별로 주입
    """

    def __init__(self, cost_tracker=None):
        self._bt_server = MagicMock()
        self._bt_server.send = AsyncMock()
        if cost_tracker is not None:
            self._cost_tracker = cost_tracker
        # cost_tracker None 케이스 → 속성 자체를 만들지 않음


# --- tracker=None 안전 가드 ---


@pytest.mark.asyncio
async def test_summary_request_with_no_tracker_is_silent():
    orch = _StubOrchestrator(cost_tracker=None)
    await orch._on_cost_summary_request()
    orch._bt_server.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_history_request_with_no_tracker_is_silent():
    orch = _StubOrchestrator(cost_tracker=None)
    await orch._on_cost_history_request(page=1, page_size=50)
    orch._bt_server.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_clear_request_with_no_tracker_sends_failure_ack():
    orch = _StubOrchestrator(cost_tracker=None)
    await orch._on_cost_clear_request()
    orch._bt_server.send.assert_awaited_once()
    sent = orch._bt_server.send.await_args.args[0]
    assert sent == {
        "type": "cost_clear_ack",
        "success": False,
        "deleted_count": 0,
    }


# --- tracker 정상 동작 ---


@pytest.mark.asyncio
async def test_summary_request_sends_summary_response():
    tracker = MagicMock()
    tracker.get_summary = AsyncMock(
        return_value={"total_cost_usd": 1.5, "count": 3}
    )
    orch = _StubOrchestrator(cost_tracker=tracker)

    await orch._on_cost_summary_request()

    tracker.get_summary.assert_awaited_once_with()
    orch._bt_server.send.assert_awaited_once()
    sent = orch._bt_server.send.await_args.args[0]
    assert sent["type"] == "cost_summary_response"
    assert sent["total_cost_usd"] == 1.5
    assert sent["count"] == 3


@pytest.mark.asyncio
async def test_history_request_sends_history_response_with_correct_page():
    tracker = MagicMock()
    tracker.get_history = AsyncMock(
        return_value={
            "items": [{"id": 1}, {"id": 2}],
            "page": 2,
            "page_size": 25,
            "total": 50,
        }
    )
    orch = _StubOrchestrator(cost_tracker=tracker)

    await orch._on_cost_history_request(page=2, page_size=25)

    tracker.get_history.assert_awaited_once_with(page=2, page_size=25)
    orch._bt_server.send.assert_awaited_once()
    sent = orch._bt_server.send.await_args.args[0]
    assert sent["type"] == "cost_history_response"
    assert sent["page"] == 2
    assert sent["page_size"] == 25
    assert sent["total"] == 50
    assert sent["items"] == [{"id": 1}, {"id": 2}]


@pytest.mark.asyncio
async def test_history_request_default_args():
    tracker = MagicMock()
    tracker.get_history = AsyncMock(
        return_value={"items": [], "page": 1, "page_size": 50, "total": 0}
    )
    orch = _StubOrchestrator(cost_tracker=tracker)

    await orch._on_cost_history_request()

    tracker.get_history.assert_awaited_once_with(page=1, page_size=50)


@pytest.mark.asyncio
async def test_clear_request_sends_success_ack_with_count():
    tracker = MagicMock()
    tracker.clear_all = AsyncMock(return_value=7)
    orch = _StubOrchestrator(cost_tracker=tracker)

    await orch._on_cost_clear_request()

    tracker.clear_all.assert_awaited_once_with()
    orch._bt_server.send.assert_awaited_once()
    sent = orch._bt_server.send.await_args.args[0]
    assert sent == {
        "type": "cost_clear_ack",
        "success": True,
        "deleted_count": 7,
    }


@pytest.mark.asyncio
async def test_clear_request_handles_non_int_return_safely():
    """clear_all이 정수가 아닌 값을 반환해도 ack는 보내야 함."""
    tracker = MagicMock()
    tracker.clear_all = AsyncMock(return_value=None)
    orch = _StubOrchestrator(cost_tracker=tracker)

    await orch._on_cost_clear_request()

    orch._bt_server.send.assert_awaited_once()
    sent = orch._bt_server.send.await_args.args[0]
    assert sent["type"] == "cost_clear_ack"
    assert sent["success"] is True
    assert sent["deleted_count"] == 0


# --- tracker 예외 처리 ---


@pytest.mark.asyncio
async def test_summary_request_swallows_tracker_exception():
    tracker = MagicMock()
    tracker.get_summary = AsyncMock(side_effect=RuntimeError("DB fail"))
    orch = _StubOrchestrator(cost_tracker=tracker)

    # 예외가 호출자로 전파되면 안 됨 (BT 메시지 핸들러는 격리 필요)
    await orch._on_cost_summary_request()
    orch._bt_server.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_history_request_swallows_tracker_exception():
    tracker = MagicMock()
    tracker.get_history = AsyncMock(side_effect=RuntimeError("DB fail"))
    orch = _StubOrchestrator(cost_tracker=tracker)

    await orch._on_cost_history_request(page=1, page_size=50)
    orch._bt_server.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_clear_request_sends_failure_ack_on_tracker_exception():
    tracker = MagicMock()
    tracker.clear_all = AsyncMock(side_effect=RuntimeError("DB fail"))
    orch = _StubOrchestrator(cost_tracker=tracker)

    await orch._on_cost_clear_request()
    orch._bt_server.send.assert_awaited_once()
    sent = orch._bt_server.send.await_args.args[0]
    assert sent == {
        "type": "cost_clear_ack",
        "success": False,
        "deleted_count": 0,
    }
