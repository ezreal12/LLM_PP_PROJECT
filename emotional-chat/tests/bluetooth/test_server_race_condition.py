"""
RPI 서버 Race Condition 테스트

asyncio.Lock으로 보호된 공유 상태 변수의 안전성 검증
- _is_connected
- _rfcomm_client_sock
- _heartbeat_miss_count
"""
import asyncio
import pytest
from unittest.mock import Mock, AsyncMock, MagicMock, patch

from src.bluetooth.server import BluetoothServer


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
async def test_concurrent_send_and_disconnect(server):
    """동시에 send()와 _disconnect_client() 호출 시 레이스 컨디션 없음

    시나리오:
    1. 소켓 연결 설정
    2. send()와 _disconnect_client()를 동시에 호출
    3. 데드락 없이 완료되고 최종 상태가 일관성 있어야 함
    """
    # Mock 소켓 설정
    mock_socket = MagicMock()
    mock_socket.send = Mock()
    server._rfcomm_client_sock = mock_socket
    server._is_connected = True

    # 동시 실행
    send_task = asyncio.create_task(
        server.send({"type": "ping", "value": "test"})
    )
    await asyncio.sleep(0.01)  # send()가 Lock 획득하도록 우선 실행
    disconnect_task = asyncio.create_task(server._disconnect_client())

    # 데드락 없이 완료되어야 함
    results = await asyncio.wait_for(
        asyncio.gather(send_task, disconnect_task, return_exceptions=True),
        timeout=5.0
    )

    # 최종 상태 확인
    assert server._is_connected is False
    assert server._rfcomm_client_sock is None
    assert len(results) == 2


@pytest.mark.asyncio
async def test_concurrent_heartbeat_and_pong(server):
    """heartbeat와 pong 수신이 동시에 발생해도 안전

    시나리오:
    1. 초기 상태: _heartbeat_miss_count = 2
    2. 동시에 on_pong_received()와 heartbeat 카운트 증가 호출
    3. 최종 상태가 일관성 있어야 함
    """
    # 초기 상태
    server._heartbeat_miss_count = 2
    server._is_connected = True

    # 동시 실행: pong 수신과 카운트 증가
    pong_task = asyncio.create_task(server.on_pong_received())

    # 짧은 지연 후 카운트 증가 시뮬레이션
    async def increment_miss_count():
        await asyncio.sleep(0.005)
        async with server._state_lock:
            server._heartbeat_miss_count += 1

    increment_task = asyncio.create_task(increment_miss_count())

    # 타임아웃 없이 완료
    await asyncio.wait_for(
        asyncio.gather(pong_task, increment_task),
        timeout=5.0
    )

    # 최종 상태 확인: pong이 0으로 리셋한 후 increment되어 1이어야 함
    assert server._heartbeat_miss_count == 1


@pytest.mark.asyncio
async def test_send_with_disconnection(server):
    """send() 실행 중 연결이 끊길 때의 안전성

    시나리오:
    1. send() 호출 후 Lock 획득
    2. 상태 확인 후 Lock 해제
    3. I/O 시작 전 _disconnect_client() 호출
    4. I/O 작업이 안전하게 처리되어야 함
    """
    # Mock 소켓 설정
    mock_socket = MagicMock()

    # send 중간에 예외 발생 시뮬레이션
    send_called = False

    def mock_send(data):
        nonlocal send_called
        send_called = True
        raise RuntimeError("Socket closed")

    mock_socket.send = mock_send
    server._rfcomm_client_sock = mock_socket
    server._is_connected = True

    # send() 실행
    result = await server.send({"type": "test"})

    # 실패 반환
    assert result is False
    assert send_called is True

    # 연결 상태가 업데이트되어야 함
    assert server._is_connected is False


@pytest.mark.asyncio
async def test_state_consistency_under_concurrent_access(server):
    """여러 태스크가 동시에 상태에 접근할 때 일관성 검증

    시나리오:
    1. 여러 태스크가 동시에 _heartbeat_miss_count 증가
    2. 동시성 문제가 없어서 최종 값이 예상과 일치해야 함
    """
    server._is_connected = True
    server._heartbeat_miss_count = 0

    async def increment_count(n):
        """n번 카운트 증가"""
        for _ in range(n):
            async with server._state_lock:
                server._heartbeat_miss_count += 1

    # 5개 태스크가 각각 10번씩 증가 → 총 50번
    tasks = [increment_count(10) for _ in range(5)]
    await asyncio.gather(*tasks)

    # 최종 값이 정확히 50이어야 함 (Lock 없으면 50 미만)
    assert server._heartbeat_miss_count == 50


@pytest.mark.asyncio
async def test_on_pong_received_is_atomic(server):
    """on_pong_received()가 원자적(atomic)으로 동작

    시나리오:
    1. _heartbeat_miss_count = 5
    2. 동시에 여러 on_pong_received() 호출
    3. 최종값이 0이어야 함 (중간값 변경 안 됨)
    """
    server._heartbeat_miss_count = 5

    # 동시에 3번 on_pong_received() 호출
    tasks = [
        asyncio.create_task(server.on_pong_received())
        for _ in range(3)
    ]

    await asyncio.gather(*tasks)

    # 최종값은 0 (모든 호출이 0으로 리셋)
    assert server._heartbeat_miss_count == 0


@pytest.mark.asyncio
async def test_disconnect_client_idempotent(server):
    """_disconnect_client()를 여러 번 호출해도 안전

    시나리오:
    1. 연결 상태 설정
    2. _disconnect_client()를 동시에 3번 호출
    3. 모두 완료되고 최종 상태가 일관성 있어야 함
    """
    # Mock 소켓 설정
    mock_socket = MagicMock()
    server._rfcomm_client_sock = mock_socket
    server._is_connected = True

    # 동시에 3번 호출
    tasks = [
        asyncio.create_task(server._disconnect_client())
        for _ in range(3)
    ]

    results = await asyncio.wait_for(
        asyncio.gather(*tasks, return_exceptions=True),
        timeout=5.0
    )

    # 모두 완료 (예외 없음)
    assert len(results) == 3
    assert all(r is None for r in results)

    # 최종 상태: 연결 해제
    assert server._is_connected is False
    assert server._rfcomm_client_sock is None


@pytest.mark.asyncio
async def test_send_returns_false_when_not_connected(server):
    """연결이 없을 때 send()는 False 반환

    시나리오:
    1. _is_connected = False
    2. send() 호출
    3. 즉시 False 반환 (Lock 획득 후 확인)
    """
    server._is_connected = False

    result = await server.send({"type": "test"})

    assert result is False


@pytest.mark.asyncio
async def test_send_returns_false_when_socket_is_none(server):
    """소켓이 None일 때 send()는 False 반환

    시나리오:
    1. _is_connected = True, _rfcomm_client_sock = None
    2. send() 호출
    3. False 반환
    """
    server._is_connected = True
    server._rfcomm_client_sock = None

    result = await server.send({"type": "test"})

    assert result is False


@pytest.mark.asyncio
async def test_lock_prevents_race_between_heartbeat_and_disconnect():
    """Lock이 heartbeat와 disconnect 사이의 경쟁 조건 방지

    이는 더 복잡한 상황 재현:
    1. _heartbeat_loop()가 HEARTBEAT_MAX_MISS 체크 중
    2. 동시에 _disconnect_client() 호출
    3. 상태 불일치 없음
    """
    async_mock = AsyncMock()
    server = BluetoothServer(
        bt_config={"device_name": "test"},
        on_message=async_mock,
    )

    server._is_connected = True
    server._running = True
    server._heartbeat_miss_count = 2

    # 체크 중간에 disconnect 호출
    check_task = asyncio.create_task(_check_heartbeat_timeout(server))
    await asyncio.sleep(0.001)
    disconnect_task = asyncio.create_task(server._disconnect_client())

    await asyncio.gather(check_task, disconnect_task, return_exceptions=True)

    assert server._is_connected is False

    await server.stop()


async def _check_heartbeat_timeout(server):
    """heartbeat 타임아웃 체크 시뮬레이션"""
    async with server._state_lock:
        if server._heartbeat_miss_count >= 2:
            # 이 시점에서 _disconnect_client()가 호출될 수 있음
            await asyncio.sleep(0.01)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
