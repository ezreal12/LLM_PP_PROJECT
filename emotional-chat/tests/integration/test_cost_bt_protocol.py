"""비용 추적 BT 프로토콜 통합 테스트.

검증 범위 (단위 테스트가 다루지 못하는 풀 파이프라인):

    Android JSON
        → MessageHandler (실제 라우팅)
        → CostHandlersMixin (실제 mixin)
        → CostTracker (실제 인스턴스)
        → CostStore (실제 SQLite via aiosqlite, tmp_path)
        → PricingTable (실제, fixture pricing.json)
        → make_cost_*_response (실제 factory)
        → BluetoothServer.send (FakeBluetoothServer 캡처)

각 시나리오는 실제 record_* 호출로 DB에 데이터를 기록하고, BT
``cost_*_request`` 메시지를 handler에 주입한 뒤, 응답 페이로드를
검증한다. 모킹은 BT 송신 계층(send) 단 하나뿐이다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import pytest

from src.billing import CostStore, CostTracker, PricingTable
from src.bluetooth.handler import MessageHandler
from src.core.cost_handlers import CostHandlersMixin


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


PRICING_FIXTURE: Dict[str, Any] = {
    "version": 1,
    "last_updated": "2026-04-24",
    "stt": {
        "whisper-1": {
            "unit": "per_second",
            "input_usd_per_second": 0.0001,
        }
    },
    "tts": {
        "gemini-2.5-flash-preview-tts": {
            "unit": "per_token",
            "input_usd_per_million": 0.50,
            "output_usd_per_million": 10.00,
            "audio_tokens_per_second": 25,
        }
    },
}


def _write_pricing(tmp_path: Path) -> Path:
    cfg = tmp_path / "config"
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / "pricing.json").write_text(
        json.dumps(PRICING_FIXTURE), encoding="utf-8"
    )
    return cfg


class FakeBluetoothServer:
    """orchestrator._bt_server 자리에 들어가는 in-memory mock.

    ``send(msg: dict) -> bool`` 시그니처를 정확히 모방한다. 메인
    구현(``BluetoothServer.send``)이 dict를 받아 내부에서 JSON으로
    직렬화해 송신하므로, 우리는 dict를 그대로 캡처하되 동시에
    JSON 직렬화 가능성도 검증해 둔다.
    """

    def __init__(self) -> None:
        self.sent: List[Dict[str, Any]] = []

    async def send(self, msg: dict) -> bool:
        # 실제 BT 경로에서는 json.dumps 로 직렬화되므로 직렬화 가능성 보장
        json.dumps(msg)
        self.sent.append(msg)
        return True

    @property
    def last(self) -> Dict[str, Any]:
        assert self.sent, "BluetoothServer.send 가 한 번도 호출되지 않았다"
        return self.sent[-1]


class IntegrationOrchestrator(CostHandlersMixin):
    """실제 BT/오케스트레이터 의존성을 최소화한 mixin 호스트.

    - ``self._bt_server``: FakeBluetoothServer (응답 캡처)
    - ``self._cost_tracker``: 실제 CostTracker
    """

    def __init__(self, bt_server: FakeBluetoothServer, tracker: CostTracker):
        self._bt_server = bt_server
        self._cost_tracker = tracker


@pytest.fixture
async def integration_stack(tmp_path: Path):
    """실제 CostStore/CostTracker + FakeBluetoothServer + 실제 MessageHandler.

    handler.py가 ``cost_*_request`` 메시지를 정확히 mixin 콜백으로
    라우팅하는지까지 함께 검증하기 위해, handler 도 통합 스택의
    일부로 만들어 둔다.
    """

    db_path = tmp_path / "cost_log.db"
    store = CostStore(db_path)
    pricing = PricingTable(_write_pricing(tmp_path))
    tracker = CostTracker(store, pricing)
    bt = FakeBluetoothServer()
    orch = IntegrationOrchestrator(bt, tracker)

    # 실제 handler — 빌어 콜백을 모두 mixin 메서드에 연결
    handler = MessageHandler(
        on_setting=_async_noop,
        on_mic_control=_async_noop,
        on_chat=_async_noop,
        on_wifi_config=_async_noop,
        on_status_request=_async_noop,
        on_settings_request=_async_noop,
        on_cost_summary_request=orch._on_cost_summary_request,
        on_cost_history_request=orch._on_cost_history_request,
        on_cost_clear_request=orch._on_cost_clear_request,
    )

    try:
        yield {
            "store": store,
            "tracker": tracker,
            "bt": bt,
            "orch": orch,
            "handler": handler,
        }
    finally:
        await store.close()


async def _async_noop(*args, **kwargs):
    """필수 콜백을 채우기 위한 더미 (이번 테스트에서는 호출되지 않음)."""
    return None


# ---------------------------------------------------------------------------
# 1. summary 왕복
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cost_summary_request_roundtrip(integration_stack):
    """LLM/embedding/STT/TTS 4건 기록 → cost_summary_request →
    cost_summary_response 페이로드의 today_usd/total_usd/by_service_model
    을 검증."""

    stack = integration_stack
    tracker: CostTracker = stack["tracker"]
    bt: FakeBluetoothServer = stack["bt"]
    handler: MessageHandler = stack["handler"]

    # 4종 비용 기록 (실 record_* 메서드 사용 — 실제 DB I/O)
    await tracker.record_llm(
        model="openai/gpt-5-mini",
        input_tokens=1000,
        output_tokens=500,
        cost_usd=0.012,
        request_id="req-1",
    )
    await tracker.record_embedding(
        model="openai/text-embedding-3-small",
        input_tokens=2000,
        cost_usd=0.0004,
        request_id="req-2",
    )
    # whisper-1: 1초당 0.0001 USD, 30초 → 0.003 USD
    await tracker.record_stt(model="whisper-1", duration_sec=30.0)
    # gemini TTS: input 100 * 0.5/1e6 + output 4000 * 10/1e6
    #   = 0.00005 + 0.04 = 0.04005 USD
    await tracker.record_tts(
        model="gemini-2.5-flash-preview-tts",
        input_tokens=100,
        output_tokens=4000,
    )

    # cost_summary_request 주입 (handler 라우팅 통과)
    await handler.handle({"type": "cost_summary_request"})

    # 응답 검증
    assert len(bt.sent) == 1, "정확히 1건의 응답이 전송되어야 한다"
    resp = bt.last
    assert resp["type"] == "cost_summary_response"

    expected_total = 0.012 + 0.0004 + 0.003 + 0.04005
    assert resp["total_usd"] == pytest.approx(expected_total, rel=1e-9)
    # 모든 기록은 "지금" 시점이므로 today_usd == total_usd 여야 한다
    assert resp["today_usd"] == pytest.approx(resp["total_usd"], rel=1e-9)

    # by_service_model 트리 검증
    by_sm = {entry["service"]: entry for entry in resp["by_service_model"]}
    assert set(by_sm.keys()) == {"llm", "embedding", "stt", "tts"}

    llm_models = {m["model"]: m for m in by_sm["llm"]["models"]}
    assert "openai/gpt-5-mini" in llm_models
    assert llm_models["openai/gpt-5-mini"]["request_count"] == 1
    assert llm_models["openai/gpt-5-mini"]["cost_usd"] == pytest.approx(0.012)

    stt_models = {m["model"]: m for m in by_sm["stt"]["models"]}
    assert stt_models["whisper-1"]["cost_usd"] == pytest.approx(0.003, rel=1e-9)

    tts_models = {m["model"]: m for m in by_sm["tts"]["models"]}
    assert tts_models["gemini-2.5-flash-preview-tts"]["cost_usd"] == pytest.approx(
        0.04005, rel=1e-9
    )

    # daily_30d 는 정확히 30일치 슬롯
    assert isinstance(resp["daily_30d"], list)
    assert len(resp["daily_30d"]) == 30


# ---------------------------------------------------------------------------
# 2. history 페이지네이션
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cost_history_pagination_roundtrip(integration_stack):
    """100건 기록 → page=1/2/3 별 응답을 검증."""

    stack = integration_stack
    tracker: CostTracker = stack["tracker"]
    bt: FakeBluetoothServer = stack["bt"]
    handler: MessageHandler = stack["handler"]

    # 100건 LLM 기록
    for i in range(100):
        await tracker.record_llm(
            model="openai/gpt-5-mini",
            input_tokens=10 + i,
            output_tokens=5,
            cost_usd=0.0001 * (i + 1),
            request_id=f"req-{i}",
        )

    # page=1 (page_size=50)
    await handler.handle(
        {"type": "cost_history_request", "page": 1, "page_size": 50}
    )
    resp1 = bt.last
    assert resp1["type"] == "cost_history_response"
    assert resp1["page"] == 1
    assert resp1["page_size"] == 50
    assert resp1["total_count"] == 100
    assert resp1["total_pages"] == 2
    assert len(resp1["records"]) == 50
    # 정렬: timestamp DESC → request_id 가장 최근(req-99)이 첫 번째
    assert resp1["records"][0]["service"] == "llm"

    # page=2
    await handler.handle(
        {"type": "cost_history_request", "page": 2, "page_size": 50}
    )
    resp2 = bt.last
    assert resp2["page"] == 2
    assert resp2["total_count"] == 100
    assert resp2["total_pages"] == 2
    assert len(resp2["records"]) == 50

    # page=1 + page=2 합쳐 100건이고 id 가 겹치지 않아야 한다
    ids = [r["id"] for r in resp1["records"]] + [r["id"] for r in resp2["records"]]
    assert len(ids) == 100
    assert len(set(ids)) == 100

    # page=3 → 데이터 없음(빈 records). total_pages=2 그대로.
    await handler.handle(
        {"type": "cost_history_request", "page": 3, "page_size": 50}
    )
    resp3 = bt.last
    assert resp3["type"] == "cost_history_response"
    assert resp3["records"] == []
    assert resp3["total_count"] == 100
    assert resp3["total_pages"] == 2


# ---------------------------------------------------------------------------
# 3. clear 왕복
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cost_clear_request_clears_db_and_acks(integration_stack):
    """5건 기록 → clear 요청 → ack(success=True, deleted_count=5) →
    후속 summary 요청에서 모든 합계가 0 이어야 한다."""

    stack = integration_stack
    tracker: CostTracker = stack["tracker"]
    bt: FakeBluetoothServer = stack["bt"]
    handler: MessageHandler = stack["handler"]

    for i in range(5):
        await tracker.record_llm(
            model="openai/gpt-5-mini",
            input_tokens=100,
            output_tokens=50,
            cost_usd=0.001,
            request_id=f"req-{i}",
        )

    # clear 요청
    await handler.handle({"type": "cost_clear_request"})
    ack = bt.last
    assert ack == {
        "type": "cost_clear_ack",
        "success": True,
        "deleted_count": 5,
    }

    # 후속 summary 요청 → 모든 합계 0, by_service_model 빈 리스트
    bt.sent.clear()
    await handler.handle({"type": "cost_summary_request"})
    resp = bt.last
    assert resp["type"] == "cost_summary_response"
    assert resp["today_usd"] == 0.0
    assert resp["month_usd"] == 0.0
    assert resp["total_usd"] == 0.0
    assert resp["by_service_model"] == []
    # daily_30d 슬롯 30개는 모두 cost 0
    assert all(d["cost_usd"] == 0.0 for d in resp["daily_30d"])


# ---------------------------------------------------------------------------
# 4. 비정상 page 입력에 대한 안정성 (handler clamping → mixin 정상 처리)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cost_history_request_with_invalid_pages_does_not_crash(
    integration_stack,
):
    """page=0/-1/문자열 → handler 가 1, 50 으로 클램프 → 정상 응답."""

    stack = integration_stack
    tracker: CostTracker = stack["tracker"]
    bt: FakeBluetoothServer = stack["bt"]
    handler: MessageHandler = stack["handler"]

    # 데이터 일부 기록 (응답이 비어있어도 되지만, 좀 더 현실적인 시나리오)
    for i in range(3):
        await tracker.record_llm(
            model="openai/gpt-5-mini",
            input_tokens=1,
            output_tokens=1,
            cost_usd=0.0001,
            request_id=f"req-{i}",
        )

    invalid_payloads = [
        {"type": "cost_history_request", "page": 0, "page_size": 50},
        {"type": "cost_history_request", "page": -1, "page_size": 50},
        {"type": "cost_history_request", "page": "abc", "page_size": "xyz"},
    ]

    for payload in invalid_payloads:
        bt.sent.clear()
        # 예외 없이 통과하고
        await handler.handle(payload)
        # 정확히 한 건의 응답이 와야 하며
        assert len(bt.sent) == 1, f"payload={payload} 응답 수 불일치"
        resp = bt.last
        # handler 가 page=1, page_size=50 으로 클램프했음을 확인
        assert resp["type"] == "cost_history_response"
        assert resp["page"] == 1
        assert resp["page_size"] == 50
        assert resp["total_count"] == 3
        assert len(resp["records"]) == 3
