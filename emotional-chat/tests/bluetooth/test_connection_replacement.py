"""
블루투스 연결 교체 테스트

Connection ID 기반 소유권 패턴의 핵심 동작 검증:
- _replace_connection 호출 시 이전 태스크 취소
- conn_id 불일치 시 공유 상태 미변경
- 빠른 연속 연결 교체 후 일관성
- heartbeat 타임아웃 시 데드락 없음
"""
import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from src.bluetooth.server import BluetoothServer, HEARTBEAT_MAX_MISS


@pytest.fixture
def mock_config():
    return {"device_name": "TestDevice", "auto_accept": True}


@pytest.fixture
async def server(mock_config):
    server = BluetoothServer(
        bt_config=mock_config,
        on_message=AsyncMock(),
        app_state=None,
    )
    yield server
    await server.stop()


@pytest.mark.asyncio
async def test_replace_connection_cancels_previous_tasks(server):
    """_replace_connection 호출 시 이전 태스크가 취소되고 connection_id가 증가

    시나리오:
    1. 첫 번째 mock 소켓으로 _replace_connection 호출
    2. _client_handler_task와 _heartbeat_task가 생성 확인
    3. 두 번째 mock 소켓으로 _replace_connection 호출
    4. connection_id가 2로 증가 확인
    5. 새 태스크가 생성 확인
    """
    mock_sock1 = MagicMock()
    mock_sock1.recv = MagicMock(side_effect=OSError("closed"))
    mock_sock1.close = MagicMock()

    mock_sock2 = MagicMock()
    mock_sock2.recv = MagicMock(side_effect=OSError("closed"))
    mock_sock2.close = MagicMock()

    server._running = True

    # 첫 번째 연결
    await server._replace_connection(mock_sock1, "AA:BB:CC:DD:EE:01")
    await asyncio.sleep(0)  # 태스크 시작 허용

    assert server._connection_id == 1
    assert server._client_handler_task is not None
    assert server._heartbeat_task is not None
    first_handler = server._client_handler_task
    first_heartbeat = server._heartbeat_task

    # 두 번째 연결 (이전 태스크 취소됨)
    await server._replace_connection(mock_sock2, "AA:BB:CC:DD:EE:02")
    await asyncio.sleep(0)  # 태스크 시작 허용

    assert server._connection_id == 2
    assert server._client_handler_task is not None
    assert server._heartbeat_task is not None

    # 이전 태스크는 취소되었어야 함
    assert first_handler.cancelled() or first_handler.done()
    assert first_heartbeat.cancelled() or first_heartbeat.done()

    # 새 태스크는 이전 태스크와 다름
    assert server._client_handler_task is not first_handler
    assert server._heartbeat_task is not first_heartbeat


@pytest.mark.asyncio
async def test_recv_loop_respects_connection_id(server):
    """conn_id 불일치 시 _recv_loop이 즉시 return하고 공유 상태를 변경하지 않음

    시나리오:
    1. server에 소켓과 conn_id=1 설정, _is_connected=True
    2. server._connection_id = 2로 변경 (다른 연결이 교체된 상황)
    3. _recv_loop(mock_sock, "test_addr", 1) 호출
    4. conn_id 불일치이므로 즉시 return
    5. _is_connected가 True로 유지 (변경 안 됨)
    """
    mock_sock = MagicMock()
    mock_sock.recv = MagicMock(return_value=b'')
    mock_sock.close = MagicMock()

    server._running = True
    server._is_connected = True
    server._rfcomm_client_sock = mock_sock
    server._connection_id = 2  # 이미 다른 연결로 교체된 상태

    # conn_id=1로 호출 → 불일치이므로 즉시 return
    await server._recv_loop(mock_sock, "test_addr", 1)

    # conn_id 불일치이므로 _is_connected는 변경되지 않아야 함 (True 유지)
    assert server._is_connected is True

    # recv()가 호출되지 않아야 함 (루프 진입 전 conn_id 체크에서 return)
    mock_sock.recv.assert_not_called()


@pytest.mark.asyncio
async def test_rapid_connection_replacement_consistency(server):
    """3번 연속 _replace_connection 호출 후 최종 상태 일관성

    시나리오:
    1. 3번 연속으로 _replace_connection 호출 (각각 다른 mock 소켓)
    2. 최종 connection_id가 3이어야 함
    3. _is_connected가 True여야 함
    4. _rfcomm_client_sock이 마지막 소켓이어야 함
    """
    sockets = []
    for i in range(3):
        sock = MagicMock(name=f"sock_{i+1}")
        sock.recv = MagicMock(side_effect=OSError("closed"))
        sock.close = MagicMock()
        sockets.append(sock)

    server._running = True

    # 3번 연속 연결 교체
    for i, sock in enumerate(sockets):
        await server._replace_connection(sock, f"AA:BB:CC:DD:EE:0{i+1}")
        await asyncio.sleep(0)  # 태스크 시작 허용

    # 최종 상태 검증
    assert server._connection_id == 3
    assert server._is_connected is True
    assert server._rfcomm_client_sock is sockets[-1]

    # 이전 소켓들은 close가 호출되었어야 함
    for sock in sockets[:-1]:
        sock.close.assert_called()


@pytest.mark.asyncio
async def test_heartbeat_timeout_no_deadlock(server):
    """heartbeat 타임아웃 시 데드락 없이 완료되고 _is_connected가 False

    시나리오:
    1. _heartbeat_miss_count를 HEARTBEAT_MAX_MISS로 설정
    2. asyncio.sleep을 mock하여 즉시 진행
    3. _heartbeat_loop(conn_id=1) 호출
    4. 5초 이내에 완료 (데드락 없음)
    5. _is_connected가 False여야 함
    """
    mock_sock = MagicMock()
    mock_sock.close = MagicMock()

    server._is_connected = True
    server._running = True
    server._heartbeat_miss_count = HEARTBEAT_MAX_MISS
    server._connection_id = 1
    server._rfcomm_client_sock = mock_sock

    # asyncio.sleep을 mock하여 즉시 진행 (HEARTBEAT_INTERVAL 대기 건너뜀)
    # send도 mock하여 실제 소켓 전송 방지
    with patch("src.bluetooth.server.asyncio.sleep", new_callable=AsyncMock):
        with patch.object(server, "send", new_callable=AsyncMock, return_value=False):
            # 5초 이내에 완료되어야 함 (데드락 없음)
            await asyncio.wait_for(
                server._heartbeat_loop(conn_id=1),
                timeout=5.0,
            )

    # heartbeat 타임아웃으로 연결 해제됨
    assert server._is_connected is False
    assert server._rfcomm_client_sock is None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
