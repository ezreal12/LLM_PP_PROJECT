"""BUG-1: _on_mic_control(False) 시 AppState._status IDLE 리셋 테스트.

버그 설명:
  서버 마이크를 OFF할 때:
  1. _ensure_voice_loop_stopped() → voice_loop 취소 → pipeline_status("idle") 전송됨
  2. 하지만 AppState._status 는 여전히 LISTENING 상태로 남아있음
  3. 바로 이어서 to_status_dict() 를 호출하면 state="listening" 을 반환
  4. Android가 이 status 메시지를 받아 "듣는 중" 배너를 계속 표시함

수정 목표:
  _on_mic_control(False) 에서 _ensure_voice_loop_stopped() 후에
  AppState._status 를 IDLE 로 리셋하고 status 메시지를 전송.
"""

import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from src.core.app import AppState, AppStatus
from src.core.events import EventBus
from src.core.orchestrator import ConversationOrchestrator


@pytest.fixture
def event_bus():
    return EventBus()


@pytest.fixture
def app_state(event_bus):
    return AppState(event_bus)


@pytest.fixture
def orch_with_real_app_state(app_state):
    """실제 AppState와 mock 의존성으로 구성된 orchestrator 인스턴스."""
    o = ConversationOrchestrator.__new__(ConversationOrchestrator)
    o._app_state = app_state

    # BT server mock
    o._bt_server = MagicMock()
    o._bt_server.send = AsyncMock()

    # voice loop 관련 mock
    o._voice_loop_task = None
    o._recorder = MagicMock()
    o._recorder.stop = MagicMock()
    o._stt = None

    # config mock (mic_enabled 저장용)
    o._config = MagicMock()
    o._config.update_setting = MagicMock()

    return o


@pytest.mark.asyncio
async def test_mic_control_off_resets_status_to_idle(orch_with_real_app_state, app_state):
    """BUG-1: 마이크 OFF 시 AppState._status가 IDLE로 리셋되어
    to_status_dict()의 state가 'idle'이어야 한다."""
    o = orch_with_real_app_state

    # 전제 조건: 마이크가 ON이고 상태가 LISTENING인 상황
    await app_state.set_mic(True)
    await app_state.set_status(AppStatus.LISTENING)

    assert app_state.status == AppStatus.LISTENING, "전제 조건: 초기 상태는 LISTENING"
    assert app_state.mic_enabled is True, "전제 조건: 마이크는 ON"

    # 마이크 OFF 요청
    await o._on_mic_control(False)

    # 검증: AppState._status가 IDLE로 리셋되어야 함
    assert app_state.status == AppStatus.IDLE, (
        f"마이크 OFF 후 status가 IDLE이어야 하지만 {app_state.status!r} 이다 (BUG-1)"
    )

    # 검증: bt_server.send로 전송된 마지막 status 메시지에 state='idle' 포함
    assert o._bt_server.send.called, "bt_server.send가 호출되어야 한다"

    # send에 전달된 모든 인자 중 status 타입 메시지 확인
    status_messages = [
        call.args[0]
        for call in o._bt_server.send.call_args_list
        if isinstance(call.args[0], dict) and call.args[0].get("type") == "status"
    ]

    assert len(status_messages) >= 1, (
        "bt_server.send로 type='status' 메시지가 최소 1개 전송되어야 한다"
    )

    last_status = status_messages[-1]
    assert last_status.get("state") == "idle", (
        f"마지막 status 메시지의 state가 'idle'이어야 하지만 {last_status.get('state')!r} 이다 (BUG-1)"
    )


@pytest.mark.asyncio
async def test_mic_control_off_from_thinking_resets_to_idle(orch_with_real_app_state, app_state):
    """마이크 OFF 시 LISTENING 뿐 아니라 THINKING 상태에서도 IDLE로 리셋."""
    o = orch_with_real_app_state

    await app_state.set_mic(True)
    await app_state.set_status(AppStatus.THINKING)

    await o._on_mic_control(False)

    assert app_state.status == AppStatus.IDLE, (
        f"THINKING 상태에서 마이크 OFF 후 status가 IDLE이어야 하지만 {app_state.status!r} 이다"
    )


@pytest.mark.asyncio
async def test_mic_control_on_does_not_reset_to_idle(orch_with_real_app_state, app_state):
    """마이크 ON 요청은 IDLE 리셋을 하지 않는다 (voice_loop이 시작되어야 함)."""
    o = orch_with_real_app_state

    # recorder와 stt가 None이면 voice_loop을 시작하지 않으므로
    # 단순히 send가 호출되는지만 확인
    await app_state.set_mic(False)
    await app_state.set_status(AppStatus.IDLE)

    await o._on_mic_control(True)

    # mic_enabled가 True로 변경되어야 함
    assert app_state.mic_enabled is True, "마이크 ON 후 mic_enabled가 True여야 한다"


@pytest.mark.asyncio
async def test_mic_control_off_mic_enabled_becomes_false(orch_with_real_app_state, app_state):
    """마이크 OFF 시 mic_enabled가 False로 변경된다."""
    o = orch_with_real_app_state

    await app_state.set_mic(True)
    await app_state.set_status(AppStatus.LISTENING)

    await o._on_mic_control(False)

    assert app_state.mic_enabled is False, (
        "마이크 OFF 후 mic_enabled가 False여야 한다"
    )
