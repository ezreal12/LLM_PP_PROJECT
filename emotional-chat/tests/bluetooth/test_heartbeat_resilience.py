"""
RPI 서버 Heartbeat 복구력 강화 테스트

ping 전송 실패 시에도 루프가 계속 진행되는지 확인
타임아웃 조건에서만 연결을 끊는지 확인
"""
import asyncio
import pytest
from unittest.mock import AsyncMock, patch

from src.bluetooth.server import (
    BluetoothServer,
    HEARTBEAT_INTERVAL,
    HEARTBEAT_MAX_MISS,
)


@pytest.fixture
def mock_config():
    """테스트용 블루투스 설정"""
    return {
        "device_name": "TestDevice",
        "auto_accept": True,
    }


@pytest.fixture
async def server(mock_config):
    """테스트용 BluetoothServer 인스턴스"""
    async_mock = AsyncMock()
    server = BluetoothServer(
        bt_config=mock_config,
        on_message=async_mock,
        app_state=None,
    )
    yield server
    # 정리
    await server.stop()


@pytest.mark.asyncio
async def test_heartbeat_resilience():
    """Heartbeat ping 전송 실패 시에도 루프 계속 진행

    시나리오:
    1. send() 메서드가 처음 2번은 실패
    2. heartbeat 루프를 짧은 시간 실행
    3. 루프가 실패에도 불구하고 계속 진행했는지 확인

    검증:
    - send()가 2회 이상 호출되어야 함 (실패 후에도 다음 루프 진행)
    """
    async_mock = AsyncMock()
    server = BluetoothServer(
        bt_config={"device_name": "test", "auto_accept": True},
        on_message=async_mock,
        app_state=None,
    )

    # 초기 상태
    server._is_connected = True
    server._running = True
    server._heartbeat_miss_count = 0

    # send() 메서드가 실패하도록 mock
    call_count = 0
    loop_iterations = 0

    async def mock_send(msg):
        nonlocal call_count
        call_count += 1
        if call_count <= 2:
            return False  # 처음 2번은 실패
        return True  # 그 다음은 성공

    # asyncio.sleep 모킹으로 HEARTBEAT_INTERVAL을 짧게 함
    original_sleep = asyncio.sleep
    async def mock_sleep(interval):
        nonlocal loop_iterations
        if interval == HEARTBEAT_INTERVAL:
            loop_iterations += 1
            # 3회 이상 루프 실행 후 테스트 종료
            if loop_iterations >= 3:
                raise asyncio.CancelledError()
            await original_sleep(0.01)  # 짧은 대기
        else:
            await original_sleep(interval)

    server.send = mock_send

    # heartbeat 루프를 asyncio.sleep mock과 함께 실행
    with patch('asyncio.sleep', side_effect=mock_sleep):
        task = asyncio.create_task(server._heartbeat_loop(server._connection_id))

        try:
            await task
        except asyncio.CancelledError:
            pass

    # 루프가 실패에도 불구하고 계속 진행했는지 확인
    assert call_count >= 2, f"Expected at least 2 calls, got {call_count}"
    assert loop_iterations >= 2, f"Expected at least 2 loop iterations, got {loop_iterations}"

    await server.stop()


@pytest.mark.asyncio
async def test_heartbeat_timeout_disconnects_client():
    """Heartbeat 타임아웃 시 클라이언트 연결 해제

    시나리오:
    1. heartbeat_miss_count를 HEARTBEAT_MAX_MISS 이상으로 설정
    2. heartbeat 루프 실행
    3. 루프가 타임아웃을 감지하고 연결을 직접 끊음

    검증:
    - 루프가 정상 종료되어야 함 (타임아웃 조건 충족)
    - _is_connected가 False로 변경되어야 함
    """
    async_mock = AsyncMock()
    server = BluetoothServer(
        bt_config={"device_name": "test", "auto_accept": True},
        on_message=async_mock,
        app_state=None,
    )

    # 초기 상태 - 타임아웃 조건 설정
    server._is_connected = True
    server._running = True
    server._heartbeat_miss_count = HEARTBEAT_MAX_MISS  # 타임아웃 조건

    # send() mock
    send_called = False

    async def mock_send(msg):
        nonlocal send_called
        send_called = True
        return True

    server.send = mock_send

    # asyncio.sleep 모킹으로 루프를 한 번만 실행하도록 함
    original_sleep = asyncio.sleep
    sleep_count = 0

    async def mock_sleep(interval):
        nonlocal sleep_count
        if interval == HEARTBEAT_INTERVAL:
            sleep_count += 1
            await original_sleep(0.01)  # 짧은 대기
        else:
            await original_sleep(interval)

    # heartbeat 루프 실행
    with patch('asyncio.sleep', side_effect=mock_sleep):
        task = asyncio.create_task(server._heartbeat_loop(server._connection_id))

        # 루프가 실행되고 타임아웃 처리될 때까지 대기
        await asyncio.sleep(0.1)

        if not task.done():
            task.cancel()

        try:
            await task
        except asyncio.CancelledError:
            pass

    # 타임아웃 조건이므로 _is_connected가 False로 변경되어야 함
    assert server._is_connected is False, "Expected _is_connected to be False after heartbeat timeout"

    await server.stop()


@pytest.mark.asyncio
async def test_heartbeat_exception_handling():
    """Heartbeat ping 전송 중 예외 발생 시에도 루프 계속 진행

    시나리오:
    1. send() 메서드가 예외를 발생
    2. heartbeat 루프를 짧은 시간 실행
    3. 루프가 예외에도 불구하고 계속 진행했는지 확인

    검증:
    - send()가 2회 이상 호출되어야 함 (예외 후에도 다음 루프 진행)
    """
    async_mock = AsyncMock()
    server = BluetoothServer(
        bt_config={"device_name": "test", "auto_accept": True},
        on_message=async_mock,
        app_state=None,
    )

    # 초기 상태
    server._is_connected = True
    server._running = True
    server._heartbeat_miss_count = 0

    # send() 메서드가 예외를 발생하도록 mock
    call_count = 0
    loop_iterations = 0

    async def mock_send(msg):
        nonlocal call_count
        call_count += 1
        if call_count <= 2:
            raise Exception("Network error")  # 처음 2번은 예외 발생
        return True

    # asyncio.sleep 모킹으로 HEARTBEAT_INTERVAL을 짧게 함
    original_sleep = asyncio.sleep
    async def mock_sleep(interval):
        nonlocal loop_iterations
        if interval == HEARTBEAT_INTERVAL:
            loop_iterations += 1
            # 3회 이상 루프 실행 후 테스트 종료
            if loop_iterations >= 3:
                raise asyncio.CancelledError()
            await original_sleep(0.01)  # 짧은 대기
        else:
            await original_sleep(interval)

    server.send = mock_send

    # heartbeat 루프를 asyncio.sleep mock과 함께 실행
    with patch('asyncio.sleep', side_effect=mock_sleep):
        task = asyncio.create_task(server._heartbeat_loop(server._connection_id))

        try:
            await task
        except asyncio.CancelledError:
            pass

    # 루프가 예외에도 불구하고 계속 진행했는지 확인
    assert call_count >= 2, f"Expected at least 2 calls despite exceptions, got {call_count}"
    assert loop_iterations >= 2, f"Expected at least 2 loop iterations, got {loop_iterations}"

    await server.stop()
