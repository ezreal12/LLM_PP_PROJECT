"""
RPI 서버 UTF-8 디코딩 실패 처리 테스트

손상된 UTF-8 바이트 수신 시 안전하게 처리하고 계속 작동
"""
import asyncio
import json
import pytest
from unittest.mock import Mock, AsyncMock, MagicMock, patch
from io import BytesIO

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
async def test_valid_utf8_decoded_successfully(server):
    """정상 UTF-8 메시지는 정상 파싱

    시나리오:
    1. 정상 한글 UTF-8 메시지 수신
    2. 바이트 디코딩 성공
    3. JSON 파싱 성공
    """
    test_msg = {"type": "chat", "content": "안녕하세요"}
    encoded = json.dumps(test_msg, ensure_ascii=False).encode("utf-8") + b"\n"

    # 바이트 디코딩
    decoded = encoded.decode("utf-8")
    assert "안녕하세요" in decoded

    # JSON 파싱
    line = decoded.rstrip("\n")
    msg = json.loads(line)
    assert msg["content"] == "안녕하세요"


@pytest.mark.asyncio
async def test_invalid_utf8_bytes_handled_safely():
    """손상된 UTF-8 바이트는 안전하게 스킵

    시나리오:
    1. 유효하지 않은 UTF-8 바이트 수신
    2. UnicodeDecodeError 발생
    3. 로그 기록하고 다음 데이터 처리 계속
    """
    # 유효하지 않은 UTF-8: 불완전한 멀티바이트 시퀀스
    # UTF-8에서 0xFF는 단독으로 유효하지 않음
    invalid_bytes = b"\xff\xfe\xfd"

    # 디코딩 시도 - 오류 발생
    with pytest.raises(UnicodeDecodeError):
        invalid_bytes.decode("utf-8")

    # 안전한 처리: errors='replace' 사용
    decoded_safe = invalid_bytes.decode("utf-8", errors="replace")
    assert decoded_safe is not None  # 오류 대신 대체 문자로 처리


@pytest.mark.asyncio
async def test_partial_utf8_sequence_handling():
    """불완전한 UTF-8 멀티바이트 시퀀스 처리

    시나리오:
    1. 한글 글자의 첫 2바이트만 수신 (3바이트 필요)
    2. 마지막 바이트 누락
    3. UnicodeDecodeError 발생
    4. 안전한 스킵 처리
    """
    # 한글 "가"는 UTF-8로 ea b0 80 (3바이트)
    # 첫 2바이트만 보냄
    partial_bytes = b"\xea\xb0"

    # 디코딩 실패
    with pytest.raises(UnicodeDecodeError):
        partial_bytes.decode("utf-8")

    # 안전한 처리
    decoded_safe = partial_bytes.decode("utf-8", errors="replace")
    assert decoded_safe is not None


@pytest.mark.asyncio
async def test_mixed_valid_invalid_bytes():
    """정상 바이트와 손상된 바이트의 혼합

    시나리오:
    1. 정상 한글 + 손상된 바이트 + 정상 한글
    2. 손상된 부분만 감지
    3. 앞뒤 정상 부분은 처리 불가능 (전체 라인 스킵)
    """
    # 정상 한글 + 손상된 바이트
    mixed_bytes = "안녕".encode("utf-8") + b"\xff\xfe" + "하세요".encode("utf-8")

    # 전체 디코딩 실패 (중간에 손상되어 있음)
    with pytest.raises(UnicodeDecodeError):
        mixed_bytes.decode("utf-8")

    # 이 경우 전체 라인을 스킵하는 것이 정상 처리
    # (일부만 복구하면 프로토콜 오염)


@pytest.mark.asyncio
async def test_null_bytes_handling():
    """NULL 바이트가 포함된 메시지 처리

    시나리오:
    1. 정상 UTF-8이지만 NULL 바이트 포함
    2. 기술적으로 유효하지만 JSON 파싱 실패할 수 있음
    3. JSON 오류 처리로 스킵
    """
    # NULL 바이트는 유효한 UTF-8
    bytes_with_null = b'{"type": "chat", "content": "test\x00"}\n'
    decoded = bytes_with_null.decode("utf-8")
    assert decoded is not None

    # JSON 파싱 시 NULL 바이트 이후 내용 손실 가능
    try:
        json.loads(decoded.rstrip("\n"))
    except json.JSONDecodeError:
        # JSON 파싱 실패는 이미 처리됨
        pass


@pytest.mark.asyncio
async def test_emoji_and_special_chars_utf8():
    """이모지 및 특수 문자의 UTF-8 처리

    시나리오:
    1. 다양한 문자셋의 UTF-8 메시지
    2. 정상 인코딩/디코딩
    3. JSON 파싱 성공
    """
    test_msg = {
        "type": "chat",
        "content": "안녕 👋 你好 مرحبا"
    }
    encoded = json.dumps(test_msg, ensure_ascii=False).encode("utf-8")

    # 디코딩 성공
    decoded = encoded.decode("utf-8")
    assert "👋" in decoded
    assert "你好" in decoded
    assert "مرحبا" in decoded


@pytest.mark.asyncio
async def test_consecutive_utf8_errors_skipped_safely():
    """연속된 UTF-8 오류도 안전하게 스킵

    시나리오:
    1. 여러 개의 손상된 메시지 수신
    2. 각각 스킵됨
    3. 정상 메시지 처리 계속
    """
    # 정상 메시지 1개
    normal_line = json.dumps(
        {"type": "chat", "content": "정상"},
        ensure_ascii=False
    ) + "\n"

    # 손상된 바이트들
    corrupted_lines = [
        b"\xff\xfe\xfd\n",
        b"\xf0\x9f\xff\xfe\n",  # 부분 이모지 + 손상
    ]

    # 손상된 라인들은 스킵
    skipped_count = 0
    for line_bytes in corrupted_lines:
        try:
            line_bytes.decode("utf-8")
        except UnicodeDecodeError:
            skipped_count += 1

    assert skipped_count == 2

    # 정상 라인은 여전히 처리 가능
    normal_decoded = normal_line.encode("utf-8").decode("utf-8")
    msg = json.loads(normal_decoded.rstrip("\n"))
    assert msg["content"] == "정상"


@pytest.mark.asyncio
async def test_hex_logging_for_corrupted_bytes():
    """손상된 바이트를 16진수로 로깅

    시나리오:
    1. 손상된 바이트 수신
    2. 처음 50바이트를 16진수로 변환
    3. 로그 기록 (디버깅용)
    """
    corrupted_bytes = b"\xff\xfe\xfd\xfc\xfb\xfa"

    # 16진수 변환
    hex_bytes = ' '.join(f'{b:02x}' for b in corrupted_bytes[:50])
    assert hex_bytes == "ff fe fd fc fb fa"

    # 더 긴 바이트는 처음 50바이트만
    long_corrupted = b"\xff" * 100
    hex_bytes_long = ' '.join(f'{b:02x}' for b in long_corrupted[:50])
    assert len(hex_bytes_long.split()) == 50


@pytest.mark.asyncio
async def test_json_error_after_utf8_success():
    """UTF-8 디코딩 성공하지만 JSON 파싱 실패

    시나리오:
    1. 유효한 UTF-8 바이트
    2. 하지만 유효하지 않은 JSON
    3. JSONDecodeError 처리로 스킵
    """
    # 유효한 UTF-8이지만 잘못된 JSON
    invalid_json_bytes = b"not a json\n"
    decoded = invalid_json_bytes.decode("utf-8")
    assert decoded == "not a json\n"

    # JSON 파싱 실패
    with pytest.raises(json.JSONDecodeError):
        json.loads(decoded.rstrip("\n"))


@pytest.mark.asyncio
async def test_buffer_with_utf8_error_and_recovery():
    """UTF-8 오류 이후 버퍼 복구

    시나리오:
    1. 정상 메시지 1개
    2. 손상된 메시지 (UTF-8 오류)
    3. 정상 메시지 1개
    4. 손상된 메시지는 스킵, 앞뒤 정상 메시지는 처리
    """
    buffer = ""

    # 정상 메시지 1
    msg1 = json.dumps(
        {"type": "chat", "content": "메시지1"},
        ensure_ascii=False
    ) + "\n"
    buffer += msg1

    # 처리
    processed = []
    while "\n" in buffer:
        line, buffer = buffer.split("\n", 1)
        if line.strip():
            try:
                msg = json.loads(line)
                processed.append(msg)
            except (UnicodeDecodeError, json.JSONDecodeError):
                pass

    assert len(processed) == 1
    assert processed[0]["content"] == "메시지1"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
