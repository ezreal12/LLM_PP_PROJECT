"""Profile1 등록 멱등성(idempotent) + retry 결론 로그 테스트 (W1-E)

회귀 사고: BT 서버 재기동 시 이전 등록이 dbus에 남아있으면
RegisterProfile이 'UUID already registered' 로 실패하고
재시도 결론(SUCCESS/GAVE_UP) 로그 없이 종료되는 문제.

본 테스트는 BluetoothServer.start()가:
1. RegisterProfile 첫 시도 직전에 best-effort UnregisterProfile 호출
2. 5회 retry 후 명시적 결론 로그 (SUCCESS / GAVE_UP) 출력
을 보장하는지 검증한다.
"""
import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def _make_server():
    """BluetoothServer 인스턴스를 dbus 의존 없이 생성"""
    from src.bluetooth.server import BluetoothServer

    return BluetoothServer(
        bt_config={"device_name": "EmotionalChat", "auto_accept": True},
        on_message=AsyncMock(),
        app_state=None,
        on_wifi_device_info=None,
    )


class _FakeProfile:
    """register 호출 결과를 시나리오별로 제어하는 가짜 Profile1Service"""

    def __init__(self, register_results):
        # register_results: list of None (success) or Exception (raise)
        self._results = list(register_results)
        self.register_call_count = 0
        self.unregister_call_count = 0

    async def register(self, bus):
        self.register_call_count += 1
        result = self._results.pop(0) if self._results else None
        if isinstance(result, Exception):
            raise result

    async def unregister(self, bus):
        self.unregister_call_count += 1
        # best-effort: 절대 raise 하지 않음 (실제 Profile1Service.unregister와 동일)


def _patch_register_profile_phase(server, fake_profile):
    """server.start() 내 [4/5] RegisterProfile 단계만 격리 실행하도록 헬퍼.

    실제 start()는 dbus + agent + discoverable 등 광범위한 자원을 건드리므로,
    register-retry 로직 전용 entrypoint(_register_profile_with_retry)를 직접 호출한다.
    """
    server._profile = fake_profile
    server._bus = MagicMock()  # register/unregister 둘 다 mock bus 받음
    return server


@pytest.mark.asyncio
async def test_register_succeeds_first_attempt_logs_conclusion(caplog):
    """첫 시도부터 성공 시 'SUCCESS after 1 attempts' 결론 로그 출력"""
    server = _make_server()
    fake_profile = _FakeProfile(register_results=[None])
    _patch_register_profile_phase(server, fake_profile)

    caplog.set_level(logging.INFO, logger="src.bluetooth.server")

    await server._register_profile_with_retry()

    assert fake_profile.register_call_count == 1
    # best-effort unregister는 첫 시도 전에 1회 호출됨
    assert fake_profile.unregister_call_count == 1

    msgs = [r.getMessage() for r in caplog.records]
    assert any(
        "[bt-profile] register: SUCCESS after 1 attempts" in m for m in msgs
    ), f"성공 결론 로그 누락: {msgs}"


@pytest.mark.asyncio
async def test_register_succeeds_after_unregister_recovery(caplog):
    """첫 시도가 'UUID already registered'로 실패하고, 두 번째 시도는 성공하는 시나리오

    실 환경 회귀 evidence: 이전 등록이 dbus에 남아있을 때.
    """
    import dbus_next.errors as dbus_errors

    err = dbus_errors.DBusError(
        "org.bluez.Error.AlreadyExists",
        "UUID already registered",
        None,
    )
    server = _make_server()
    fake_profile = _FakeProfile(register_results=[err, None])
    _patch_register_profile_phase(server, fake_profile)

    caplog.set_level(logging.INFO, logger="src.bluetooth.server")

    await server._register_profile_with_retry()

    # 시도 2회 + 첫 시도 전 best-effort unregister 1회 + 시도 사이 unregister 1회 (idempotent 회복)
    assert fake_profile.register_call_count == 2
    assert fake_profile.unregister_call_count >= 1

    msgs = [r.getMessage() for r in caplog.records]
    assert any(
        "[bt-profile] register: SUCCESS after 2 attempts" in m for m in msgs
    ), f"성공 결론 로그 누락: {msgs}"


@pytest.mark.asyncio
async def test_register_gives_up_after_5_attempts(caplog):
    """모든 5회 시도 실패 시 'GAVE_UP after 5 attempts' 결론 로그 + 예외 raise"""
    import dbus_next.errors as dbus_errors

    err = dbus_errors.DBusError(
        "org.bluez.Error.AlreadyExists",
        "UUID already registered",
        None,
    )
    server = _make_server()
    fake_profile = _FakeProfile(register_results=[err] * 10)  # 충분히 많이
    _patch_register_profile_phase(server, fake_profile)

    caplog.set_level(logging.INFO, logger="src.bluetooth.server")

    with pytest.raises(Exception):
        await server._register_profile_with_retry()

    assert fake_profile.register_call_count == 5

    msgs = [r.getMessage() for r in caplog.records]
    assert any(
        "[bt-profile] register: GAVE_UP after 5 attempts" in m for m in msgs
    ), f"포기 결론 로그 누락: {msgs}"


@pytest.mark.asyncio
async def test_unregister_silent_swallows_exception(caplog):
    """_try_unregister_profile_silently()는 예외를 swallow하고 DEBUG 로그만 남김"""
    server = _make_server()

    class _RaisingProfile:
        async def unregister(self, bus):
            raise RuntimeError("dbus down")

    server._profile = _RaisingProfile()
    server._bus = MagicMock()

    caplog.set_level(logging.DEBUG, logger="src.bluetooth.server")

    # raise 되지 않아야 함
    await server._try_unregister_profile_silently()

    # DEBUG 로그에 unregister(silent) 흔적
    msgs = [r.getMessage() for r in caplog.records]
    assert any(
        "[bt-profile] unregister(silent)" in m for m in msgs
    ), f"silent unregister 디버그 로그 누락: {msgs}"
