"""비용 추적 메시지 팩토리/타입 상수 단위 테스트."""
import json

import pytest

from src.bluetooth.protocol import (
    MSG_COST_CLEAR_ACK,
    MSG_COST_CLEAR_REQUEST,
    MSG_COST_HISTORY_REQUEST,
    MSG_COST_HISTORY_RESPONSE,
    MSG_COST_SUMMARY_REQUEST,
    MSG_COST_SUMMARY_RESPONSE,
    MessageProtocol,
    MessageType,
    make_cost_clear_ack,
    make_cost_clear_request,
    make_cost_history_request,
    make_cost_history_response,
    make_cost_summary_request,
    make_cost_summary_response,
)


# ----- 타입 상수 -----


def test_msg_type_constants_match_messagetype():
    """모듈 레벨 MSG_* 상수가 MessageType과 일치하는지."""
    assert MSG_COST_SUMMARY_REQUEST == "cost_summary_request"
    assert MSG_COST_HISTORY_REQUEST == "cost_history_request"
    assert MSG_COST_CLEAR_REQUEST == "cost_clear_request"
    assert MSG_COST_SUMMARY_RESPONSE == "cost_summary_response"
    assert MSG_COST_HISTORY_RESPONSE == "cost_history_response"
    assert MSG_COST_CLEAR_ACK == "cost_clear_ack"

    assert MessageType.COST_SUMMARY_REQUEST == MSG_COST_SUMMARY_REQUEST
    assert MessageType.COST_HISTORY_REQUEST == MSG_COST_HISTORY_REQUEST
    assert MessageType.COST_CLEAR_REQUEST == MSG_COST_CLEAR_REQUEST
    assert MessageType.COST_SUMMARY_RESPONSE == MSG_COST_SUMMARY_RESPONSE
    assert MessageType.COST_HISTORY_RESPONSE == MSG_COST_HISTORY_RESPONSE
    assert MessageType.COST_CLEAR_ACK == MSG_COST_CLEAR_ACK


# ----- 요청 팩토리 (Android → RPi) -----


def test_make_cost_summary_request():
    msg = make_cost_summary_request()
    assert msg == {"type": "cost_summary_request"}


def test_make_cost_history_request_default_page_size():
    msg = make_cost_history_request(3)
    assert msg["type"] == "cost_history_request"
    assert msg["page"] == 3
    assert msg["page_size"] == 50


def test_make_cost_history_request_custom_page_size():
    msg = make_cost_history_request(page=2, page_size=10)
    assert msg == {
        "type": "cost_history_request",
        "page": 2,
        "page_size": 10,
    }


def test_make_cost_clear_request():
    msg = make_cost_clear_request()
    assert msg == {"type": "cost_clear_request"}


# ----- 응답 팩토리 (RPi → Android) -----


def test_make_cost_summary_response_merges_summary_fields():
    summary = {
        "total_cost_usd": 1.234,
        "by_provider": {"openrouter": 1.0, "openai": 0.234},
        "count": 42,
    }
    msg = make_cost_summary_response(summary)
    assert msg["type"] == "cost_summary_response"
    assert msg["total_cost_usd"] == 1.234
    assert msg["by_provider"] == {"openrouter": 1.0, "openai": 0.234}
    assert msg["count"] == 42


def test_make_cost_summary_response_empty_summary():
    msg = make_cost_summary_response({})
    assert msg == {"type": "cost_summary_response"}


def test_make_cost_summary_response_non_dict_safe():
    """summary가 dict가 아니어도 type 만 들어가야 함."""
    msg = make_cost_summary_response(None)  # type: ignore[arg-type]
    assert msg == {"type": "cost_summary_response"}


def test_make_cost_history_response_merges_page_fields():
    page = {
        "items": [{"id": 1, "cost": 0.001}, {"id": 2, "cost": 0.002}],
        "page": 1,
        "page_size": 50,
        "total": 2,
        "total_pages": 1,
    }
    msg = make_cost_history_response(page)
    assert msg["type"] == "cost_history_response"
    assert msg["items"] == page["items"]
    assert msg["page"] == 1
    assert msg["page_size"] == 50
    assert msg["total"] == 2
    assert msg["total_pages"] == 1


def test_make_cost_history_response_empty_page():
    msg = make_cost_history_response({"items": [], "page": 1, "page_size": 50, "total": 0})
    assert msg["type"] == "cost_history_response"
    assert msg["items"] == []
    assert msg["total"] == 0


def test_make_cost_clear_ack_success():
    msg = make_cost_clear_ack(success=True, deleted_count=12)
    assert msg == {
        "type": "cost_clear_ack",
        "success": True,
        "deleted_count": 12,
    }


def test_make_cost_clear_ack_failure():
    msg = make_cost_clear_ack(success=False, deleted_count=0)
    assert msg == {
        "type": "cost_clear_ack",
        "success": False,
        "deleted_count": 0,
    }


# ----- 인코딩 호환성 (MessageProtocol과 함께 사용) -----


def test_factory_messages_are_json_serializable_via_protocol():
    """모든 팩토리 결과가 MessageProtocol.encode를 통해 직렬화 가능해야 함."""
    proto = MessageProtocol()
    factories = [
        make_cost_summary_request(),
        make_cost_history_request(1, 50),
        make_cost_clear_request(),
        make_cost_summary_response({"total_cost_usd": 0.5}),
        make_cost_history_response({"items": [], "page": 1}),
        make_cost_clear_ack(True, 5),
    ]
    for msg in factories:
        encoded = proto.encode(msg)
        assert isinstance(encoded, bytes)
        # 라인 단위 (\n 종료)
        assert encoded.endswith(b"\n")
        # 디코딩하면 원본과 같아야 함
        parsed = json.loads(encoded.decode("utf-8"))
        assert parsed == msg
