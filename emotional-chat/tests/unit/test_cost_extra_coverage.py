"""누락된 분기를 커버하는 추가 단위 테스트 (커버리지 보강).

다음 라인을 타겟으로 합니다:

* ``src/billing/cost_store.py``  : ``CostRecord.from_row`` 의 dict / 튜플 분기
* ``src/billing/cost_tracker.py``: 빈/잘못된 timestamp, naive datetime,
                                    record_llm/embedding/tts 의 None 경로
* ``src/billing/pricing.py``    : STT 의 ``input_usd_per_second`` 누락,
                                    TTS 의 per-million rate 필드 누락
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

import pytest

from src.billing import CostRecord, CostStore, CostTracker, PricingTable
from src.billing.cost_tracker import _parse_timestamp_to_local_date


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _write_pricing(tmp_path: Path, data: Dict[str, Any]) -> Path:
    cfg = tmp_path / "config"
    cfg.mkdir(parents=True, exist_ok=True)
    p = cfg / "pricing.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    return cfg


@pytest.fixture
def store(tmp_path: Path) -> CostStore:
    return CostStore(tmp_path / "cost.db")


@pytest.fixture
def pricing_full(tmp_path: Path) -> PricingTable:
    cfg = _write_pricing(
        tmp_path,
        {
            "version": 1,
            "last_updated": "2026-04-24",
            "stt": {
                "whisper-1": {
                    "unit": "per_second",
                    "input_usd_per_second": 0.0001,
                },
                "stt-no-rate": {
                    # rate 필드 일부러 누락
                    "unit": "per_second",
                },
            },
            "tts": {
                "gemini-2.5-flash-preview-tts": {
                    "unit": "per_token",
                    "input_usd_per_million": 0.50,
                    "output_usd_per_million": 10.00,
                },
                "tts-no-input-rate": {
                    "unit": "per_token",
                    # input_usd_per_million 누락
                    "output_usd_per_million": 10.00,
                },
                "tts-no-output-rate": {
                    "unit": "per_token",
                    "input_usd_per_million": 0.50,
                    # output_usd_per_million 누락
                },
            },
        },
    )
    return PricingTable(cfg)


# ---------------------------------------------------------------------------
# CostRecord.from_row 분기
# ---------------------------------------------------------------------------


def test_from_row_accepts_dict_input() -> None:
    """from_row의 ``isinstance(row, dict)`` 분기."""
    data = {
        "id": 7,
        "timestamp": "2026-04-26T00:00:00Z",
        "service": "llm",
        "model": "test-model",
        "input_tokens": 5,
        "output_tokens": 9,
        "duration_sec": None,
        "cost_usd": 0.0012,
        "request_id": "req-7",
        "metadata_json": None,
    }
    rec = CostRecord.from_row(data)
    assert rec.id == 7
    assert rec.service == "llm"
    assert rec.cost_usd == pytest.approx(0.0012)


def test_from_row_accepts_plain_tuple() -> None:
    """from_row의 keys() 미보유 → 튜플 fallback 분기 (라인 110-122)."""
    row = (
        42,                       # id
        "2026-04-26T00:00:00Z",  # timestamp
        "stt",                   # service
        "whisper-1",             # model
        None,                    # input_tokens
        None,                    # output_tokens
        3.5,                     # duration_sec
        0.0004,                  # cost_usd
        None,                    # request_id
        None,                    # metadata_json
    )
    rec = CostRecord.from_row(row)
    assert rec.id == 42
    assert rec.service == "stt"
    assert rec.duration_sec == pytest.approx(3.5)
    assert rec.cost_usd == pytest.approx(0.0004)


# ---------------------------------------------------------------------------
# _parse_timestamp_to_local_date 분기
# ---------------------------------------------------------------------------


def test_parse_timestamp_empty_returns_none() -> None:
    """빈 문자열 → None (라인 54)."""
    assert _parse_timestamp_to_local_date("") is None


def test_parse_timestamp_invalid_format_returns_none(caplog) -> None:
    """잘못된 형식 → ValueError → None (라인 60-62)."""
    caplog.set_level("DEBUG")
    assert _parse_timestamp_to_local_date("not-a-timestamp") is None


def test_parse_timestamp_naive_treats_as_utc() -> None:
    """tzinfo가 None인 timestamp → UTC로 가정 (라인 65)."""
    # ``Z``가 없고 오프셋도 없는 naive ISO 문자열
    result = _parse_timestamp_to_local_date("2026-04-26T12:00:00")
    assert result is not None
    # 단순 검증: date 객체가 정상 반환되는지
    from datetime import date as _date
    assert isinstance(result, _date)


# ---------------------------------------------------------------------------
# record_* 의 cost_usd=None / unknown model 경로
# ---------------------------------------------------------------------------


@pytest.fixture
def tracker(store: CostStore, pricing_full: PricingTable) -> CostTracker:
    return CostTracker(store, pricing_full)


@pytest.mark.asyncio
async def test_record_llm_cost_none_logs_warning(
    tracker: CostTracker, caplog
) -> None:
    """record_llm의 cost_usd=None warning 분기 (라인 108)."""
    caplog.set_level("WARNING")
    await tracker.record_llm(
        model="some-model",
        input_tokens=10,
        output_tokens=5,
        cost_usd=None,
    )
    assert any("cost_usd is None" in r.message for r in caplog.records)


@pytest.mark.asyncio
async def test_record_embedding_cost_none_logs_warning(
    tracker: CostTracker, caplog
) -> None:
    """record_embedding의 cost_usd=None warning 분기 (라인 138)."""
    caplog.set_level("WARNING")
    await tracker.record_embedding(
        model="emb-model",
        input_tokens=42,
        cost_usd=None,
    )
    assert any("cost_usd is None" in r.message for r in caplog.records)


@pytest.mark.asyncio
async def test_record_tts_unknown_model_logs_warning(
    tracker: CostTracker, caplog
) -> None:
    """record_tts의 알 수 없는 모델 → warning 분기 (라인 192)."""
    caplog.set_level("WARNING")
    await tracker.record_tts(
        model="unknown-tts-model",
        input_tokens=100,
        output_tokens=200,
    )
    assert any("no pricing for model" in r.message for r in caplog.records)
    # NULL cost로 저장됐는지 확인
    rows = await tracker._store.query_summary()
    assert len(rows) == 1
    assert rows[0]["cost_usd"] is None


# ---------------------------------------------------------------------------
# PricingTable - 누락 필드 분기
# ---------------------------------------------------------------------------


def test_stt_missing_rate_field_returns_none(
    pricing_full: PricingTable, caplog
) -> None:
    """STT 모델에 ``input_usd_per_second`` 필드 없음 (라인 61-64)."""
    caplog.set_level("WARNING")
    cost = pricing_full.get_stt_cost("stt-no-rate", 5.0)
    assert cost is None
    assert any(
        "missing 'input_usd_per_second'" in r.message for r in caplog.records
    )


def test_tts_missing_input_rate_returns_none(
    pricing_full: PricingTable, caplog
) -> None:
    """TTS 모델에 ``input_usd_per_million`` 누락 (라인 85-88)."""
    caplog.set_level("WARNING")
    cost = pricing_full.get_tts_cost("tts-no-input-rate", 100, 100)
    assert cost is None
    assert any("missing per-million rate" in r.message for r in caplog.records)


def test_tts_missing_output_rate_returns_none(
    pricing_full: PricingTable, caplog
) -> None:
    """TTS 모델에 ``output_usd_per_million`` 누락 (라인 85-88)."""
    caplog.set_level("WARNING")
    cost = pricing_full.get_tts_cost("tts-no-output-rate", 100, 100)
    assert cost is None
    assert any("missing per-million rate" in r.message for r in caplog.records)


# ---------------------------------------------------------------------------
# CostStore 경계값
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_query_page_past_last_page_returns_empty_records(
    store: CostStore,
) -> None:
    """존재하지 않는 페이지 번호 요청 시 빈 records, total_pages 정확."""
    # 3개 삽입
    for i in range(3):
        rec = CostRecord(
            timestamp=f"2026-04-2{i+1}T00:00:00Z",
            service="llm",
            model="m",
            input_tokens=1,
            output_tokens=1,
            duration_sec=None,
            cost_usd=0.001,
        )
        await store.insert(rec)

    # page_size=2, page=5 (존재하지 않음)
    result = await store.query_page(5, 2)
    assert result["records"] == []
    assert result["total_count"] == 3
    assert result["total_pages"] == 2
    assert result["page"] == 5


@pytest.mark.asyncio
async def test_clear_then_insert_resumes_correctly(store: CostStore) -> None:
    """clear 후 다시 insert가 정상 동작하는지."""
    rec1 = CostRecord(
        timestamp="2026-04-01T00:00:00Z",
        service="llm",
        model="m",
        input_tokens=1,
        output_tokens=1,
        duration_sec=None,
        cost_usd=0.001,
    )
    await store.insert(rec1)
    removed = await store.clear()
    assert removed == 1
    assert await store.count() == 0

    # clear 후 새로 insert
    rec2 = CostRecord(
        timestamp="2026-04-02T00:00:00Z",
        service="stt",
        model="whisper-1",
        input_tokens=None,
        output_tokens=None,
        duration_sec=2.0,
        cost_usd=0.0002,
    )
    new_id = await store.insert(rec2)
    assert new_id is not None
    assert await store.count() == 1


# ---------------------------------------------------------------------------
# get_history page_size 인자 처리
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_history_invalid_page_raises(
    tracker: CostTracker,
) -> None:
    """page < 1 인 경우 store.query_page 단계에서 ValueError가 전파."""
    with pytest.raises(ValueError):
        await tracker.get_history(page=0, page_size=10)


@pytest.mark.asyncio
async def test_get_history_invalid_page_size_raises(
    tracker: CostTracker,
) -> None:
    """page_size < 1 인 경우 ValueError 전파."""
    with pytest.raises(ValueError):
        await tracker.get_history(page=1, page_size=0)
