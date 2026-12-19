"""T-S-01: recv UTF-8 분할 누적 테스트

바이트 경계에서 멀티바이트 UTF-8 문자가 잘릴 때 feed_bytes가
올바르게 누적하여 메시지를 손실 없이 반환하는지 검증.
"""
import pytest
from src.bluetooth.protocol import MessageProtocol


def test_korean_message_split_across_recv():
    """안녕하세요 = 15B. 첫 recv는 7B, 둘째 recv는 8B+\n. 한 글자 중간에서 잘림"""
    proto = MessageProtocol()
    msg = '{"type":"chat","text":"안녕하세요"}\n'
    raw = msg.encode('utf-8')
    # 정확히 한 글자 중간에서 자른다 (안=3B, 녕=3B → 7B 자르면 녕의 첫 1B만 들어감)
    chunk1 = raw[:7]
    chunk2 = raw[7:]

    msgs1 = proto.feed_bytes(chunk1)
    msgs2 = proto.feed_bytes(chunk2)

    assert msgs1 == []
    assert len(msgs2) == 1
    assert msgs2[0]["text"] == "안녕하세요"  # 손실 없음


def test_multiple_messages_in_one_recv():
    """한 번의 recv에 여러 메시지가 포함된 경우"""
    proto = MessageProtocol()
    msgs_raw = (
        b'{"type":"ping"}\n'
        b'{"type":"pong"}\n'
        b'{"type":"chat","text":"hi"}\n'
    )
    results = proto.feed_bytes(msgs_raw)
    assert len(results) == 3
    assert results[0]["type"] == "ping"
    assert results[1]["type"] == "pong"
    assert results[2]["text"] == "hi"


def test_partial_message_buffered():
    """'\n' 없이 오면 버퍼에 남아 있고 빈 리스트 반환"""
    proto = MessageProtocol()
    partial = b'{"type":"chat","text":"hell'
    results = proto.feed_bytes(partial)
    assert results == []


def test_partial_then_complete():
    """나뉘어 도착하는 JSON + 이후 완성 recv"""
    proto = MessageProtocol()
    partial = b'{"type":"chat","text":"hell'
    rest = b'o"}\n'
    msgs1 = proto.feed_bytes(partial)
    msgs2 = proto.feed_bytes(rest)
    assert msgs1 == []
    assert len(msgs2) == 1
    assert msgs2[0]["text"] == "hello"


def test_invalid_utf8_line_discarded_buffer_continues():
    """잘못된 UTF-8 바이트가 포함된 줄은 폐기하고 다음 줄은 정상 처리"""
    proto = MessageProtocol()
    # 잘못된 UTF-8 바이트(\x80\x81은 단독으로 유효하지 않음) + 개행 + 유효 JSON
    bad_line = b'\x80\x81\n'
    good_line = b'{"type":"ping"}\n'
    msgs1 = proto.feed_bytes(bad_line)
    msgs2 = proto.feed_bytes(good_line)
    assert msgs1 == []
    assert len(msgs2) == 1
    assert msgs2[0]["type"] == "ping"


def test_buffer_overflow_clears_buffer():
    """2MB 초과 시 버퍼 초기화 + 빈 리스트 반환"""
    proto = MessageProtocol()
    # 2MB + 1B (개행 없는 데이터로 버퍼 overflow 유발)
    big_data = b'x' * (2 * 1024 * 1024 + 1)
    results = proto.feed_bytes(big_data)
    assert results == []
    # 이후 정상 메시지는 처리 가능해야 함 (버퍼 초기화 확인)
    results2 = proto.feed_bytes(b'{"type":"ping"}\n')
    assert len(results2) == 1


def test_empty_lines_skipped():
    """빈 줄은 무시"""
    proto = MessageProtocol()
    data = b'\n\n{"type":"ping"}\n\n'
    results = proto.feed_bytes(data)
    assert len(results) == 1
    assert results[0]["type"] == "ping"


def test_message_without_type_ignored():
    """type 필드 없는 JSON은 무시"""
    proto = MessageProtocol()
    data = b'{"text":"no type here"}\n'
    results = proto.feed_bytes(data)
    assert results == []
