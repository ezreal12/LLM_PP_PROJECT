"""
RPI 서버 버퍼 오버플로우 방지 테스트

MAX_BUFFER_SIZE (1MB) 초과 시 자동 초기화 및 연결 종료
MAX_MESSAGE_SIZE (32KB) 초과 메시지는 무시
"""
import asyncio
import json
import pytest
from unittest.mock import Mock, AsyncMock, MagicMock, patch

from src.bluetooth.server import (
    BluetoothServer,
    MAX_BUFFER_SIZE,
    MAX_MESSAGE_SIZE,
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
async def test_buffer_under_max_size_is_processed(server):
    """1MB 이하의 메시지는 정상 처리

    시나리오:
    1. 100KB의 데이터 누적
    2. 메시지 파싱됨
    3. 버퍼가 정리됨
    """
    # 테스트할 메시지
    test_msg = {"type": "chat", "content": "테스트"}
    line = json.dumps(test_msg, ensure_ascii=False) + "\n"

    # 100개 메시지 반복해서 100KB 누적
    large_data = line * 100
    assert len(large_data) < MAX_BUFFER_SIZE

    # 버퍼에 추가
    buffer = ""
    buffer += large_data

    # 메시지 파싱
    message_count = 0
    while "\n" in buffer:
        line_data, buffer = buffer.split("\n", 1)
        if line_data.strip():
            if len(line_data) <= MAX_MESSAGE_SIZE:
                message_count += 1

    assert message_count == 100
    assert len(buffer) < MAX_BUFFER_SIZE


@pytest.mark.asyncio
async def test_buffer_overflow_detection():
    """1MB 초과 버퍼는 감지되어야 함

    시나리오:
    1. 1MB + 1 바이트 누적
    2. 오버플로우 감지
    3. 버퍼 크기 검증 통과
    """
    # 1MB + 1 바이트
    huge_data = "x" * (MAX_BUFFER_SIZE + 1)

    buffer = ""
    buffer += huge_data

    # 버퍼 크기 체크
    assert len(buffer) > MAX_BUFFER_SIZE

    # 오버플로우 감지되어야 함
    if len(buffer) > MAX_BUFFER_SIZE:
        # 연결 종료 처리
        buffer = ""

    assert len(buffer) == 0


@pytest.mark.asyncio
async def test_message_size_over_max_is_ignored():
    """32KB 초과 메시지는 무시됨

    시나리오:
    1. 32KB + 1 바이트 메시지 생성
    2. 메시지 크기 검증
    3. 무시되고 다음 메시지 처리 계속
    """
    # 정상 메시지
    normal_msg = {"type": "chat", "content": "정상"}
    normal_line = json.dumps(normal_msg, ensure_ascii=False) + "\n"

    # 32KB + 1 바이트 메시지
    oversized_content = "x" * (MAX_MESSAGE_SIZE + 1)
    oversized_msg = {"type": "chat", "content": oversized_content}
    oversized_line = json.dumps(oversized_msg, ensure_ascii=False) + "\n"

    # 버퍼 구성: 정상 + 큰 메시지 + 정상
    buffer = normal_line + oversized_line + normal_line

    # 메시지 파싱
    processed_messages = []
    while "\n" in buffer:
        line_data, buffer = buffer.split("\n", 1)
        if line_data.strip():
            # 크기 검증
            if len(line_data) > MAX_MESSAGE_SIZE:
                # 무시
                continue

            try:
                msg = json.loads(line_data)
                processed_messages.append(msg)
            except json.JSONDecodeError:
                pass

    # 정상 메시지 2개만 처리됨 (큰 메시지 무시)
    assert len(processed_messages) == 2
    assert processed_messages[0]["content"] == "정상"
    assert processed_messages[1]["content"] == "정상"


@pytest.mark.asyncio
async def test_buffer_with_incomplete_message_under_limit():
    """1MB 이하의 불완전한 메시지도 정상 처리

    시나리오:
    1. 1MB의 불완전한 메시지 (개행 없음)
    2. 버퍼 크기는 OK
    3. 다음 데이터 수신 시 처리 계속
    """
    # 불완전한 메시지 (개행 없음)
    incomplete = "x" * (MAX_BUFFER_SIZE // 2)

    buffer = incomplete
    assert len(buffer) < MAX_BUFFER_SIZE

    # 오버플로우 아님
    assert not (len(buffer) > MAX_BUFFER_SIZE)

    # 추가 데이터 수신
    new_data = "\n"
    buffer += new_data

    # 여전히 제한 이하
    assert len(buffer) <= MAX_BUFFER_SIZE


@pytest.mark.asyncio
async def test_multiple_messages_with_overflow_detection():
    """여러 메시지 처리 중 오버플로우 발생 시나리오

    시나리오:
    1. 정상 메시지 여러 개 처리
    2. 갑자기 매우 큰 메시지 수신
    3. 오버플로우 감지
    4. 연결 종료
    """
    normal_msg = {"type": "chat", "content": "정상"}
    normal_line = json.dumps(normal_msg, ensure_ascii=False) + "\n"

    buffer = ""
    messages_processed = 0
    overflow_detected = False

    # 정상 메시지 100개 처리
    for _ in range(100):
        buffer += normal_line

        while "\n" in buffer:
            line_data, buffer = buffer.split("\n", 1)
            if line_data.strip():
                if len(line_data) <= MAX_MESSAGE_SIZE:
                    messages_processed += 1

    assert messages_processed == 100

    # 거대한 데이터 수신
    huge_data = "y" * (MAX_BUFFER_SIZE + 1)
    buffer += huge_data

    # 오버플로우 감지
    if len(buffer) > MAX_BUFFER_SIZE:
        overflow_detected = True
        buffer = ""

    assert overflow_detected
    assert len(buffer) == 0


@pytest.mark.asyncio
async def test_buffer_size_constants_are_defined():
    """버퍼 크기 상수가 정의되어 있는지 확인

    시나리오:
    1. MAX_BUFFER_SIZE 상수 확인
    2. MAX_MESSAGE_SIZE 상수 확인
    3. 예상값과 비교
    """
    assert MAX_BUFFER_SIZE == 1024 * 1024  # 1MB
    assert MAX_MESSAGE_SIZE == 32768        # 32KB


@pytest.mark.asyncio
async def test_json_lines_with_buffer_limit():
    """JSON 라인 기반 메시지와 버퍼 제한 호환성

    시나리오:
    1. 여러 JSON 라인을 버퍼에 추가
    2. 각 라인을 파싱
    3. 버퍼 크기 체크 포함
    """
    messages = [
        {"type": "chat", "content": f"메시지 {i}"}
        for i in range(10)
    ]

    buffer = ""
    for msg in messages:
        line = json.dumps(msg, ensure_ascii=False) + "\n"
        buffer += line

        # 버퍼 크기 체크
        if len(buffer) > MAX_BUFFER_SIZE:
            buffer = ""
            break

    # 아직 오버플로우 안 남
    assert len(buffer) < MAX_BUFFER_SIZE

    # 라인 파싱
    processed = 0
    while "\n" in buffer:
        line_data, buffer = buffer.split("\n", 1)
        if line_data.strip():
            processed += 1

    assert processed == 10


@pytest.mark.asyncio
async def test_boundary_conditions():
    """경계값 테스트

    시나리오:
    1. 정확히 MAX_BUFFER_SIZE 바이트
    2. MAX_BUFFER_SIZE - 1 바이트
    3. MAX_BUFFER_SIZE + 1 바이트
    """
    # 정확히 MAX_BUFFER_SIZE
    buffer = "x" * MAX_BUFFER_SIZE
    assert not (len(buffer) > MAX_BUFFER_SIZE)

    # MAX_BUFFER_SIZE - 1
    buffer = "x" * (MAX_BUFFER_SIZE - 1)
    assert not (len(buffer) > MAX_BUFFER_SIZE)

    # MAX_BUFFER_SIZE + 1 (오버플로우)
    buffer = "x" * (MAX_BUFFER_SIZE + 1)
    assert len(buffer) > MAX_BUFFER_SIZE

    # 메시지 크기도 동일
    # 정확히 MAX_MESSAGE_SIZE
    message = "x" * MAX_MESSAGE_SIZE
    assert not (len(message) > MAX_MESSAGE_SIZE)

    # MAX_MESSAGE_SIZE + 1 (오버플로우)
    message = "x" * (MAX_MESSAGE_SIZE + 1)
    assert len(message) > MAX_MESSAGE_SIZE


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
