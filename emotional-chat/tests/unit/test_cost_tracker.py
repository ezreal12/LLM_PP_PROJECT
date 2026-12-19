"""Unit tests for ``src.billing.cost_tracker.CostTracker``.

These tests exercise the real :class:`CostStore` (sqlite-backed via
``aiosqlite``) and :class:`PricingTable` instances — no mocking — so
we verify the full pipeline from ``record_*`` through aggregation.
Each test gets its own ``tmp_path`` directory for isolation.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict

import pytest

from src.billing import CostRecord, CostStore, CostTracker, PricingTable


# ---------------------------------------------------------------------------
# Fixtures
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
    (cfg / "pricing.json").write_text(json.dumps(PRICING_FIXTURE), encoding="utf-8")
    return cfg


@pytest.fixture
async def tracker(tmp_path: Path):
    """Return a fresh ``CostTracker`` backed by a temp DB + pricing fixture."""

    db_path = tmp_path / "cost.db"
    store = CostStore(db_path)
    pricing = PricingTable(_write_pricing(tmp_path))
    t = CostTracker(store, pricing)
    try:
        yield t
    finally:
        await store.close()


def _utc_iso_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _local_date_to_utc_iso(local_d: date, hour: int = 12) -> str:
    """Build a stored-style UTC timestamp that maps to ``local_d`` locally.

    We construct the local datetime at noon on ``local_d``, attach the
    server's local tzinfo by going through :func:`datetime.astimezone`,
    then convert to UTC and serialise the way :func:`_utc_now_iso` does.
    """

    local_dt = datetime(local_d.year, local_d.month, local_d.day, hour, 0, 0)
    # Attach local tz by round-tripping through astimezone()
    local_with_tz = local_dt.astimezone()
    utc_dt = local_with_tz.astimezone(timezone.utc)
    return utc_dt.isoformat().replace("+00:00", "Z")


async def _insert_raw(
    store: CostStore,
    *,
    service: str,
    model: str,
    cost_usd: float | None,
    timestamp: str | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    duration_sec: float | None = None,
) -> int:
    rec = CostRecord(
        timestamp=timestamp or _utc_iso_now(),
        service=service,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        duration_sec=duration_sec,
        cost_usd=cost_usd,
    )
    return await store.insert(rec)


# ---------------------------------------------------------------------------
# Recording
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_record_llm_stores_provided_cost(tracker: CostTracker):
    await tracker.record_llm(
        model="anthropic/claude-3-haiku",
        input_tokens=120,
        output_tokens=80,
        cost_usd=0.000456,
        request_id="req-llm-1",
        metadata={"finish_reason": "stop"},
    )

    rows = await tracker._store.query_summary()
    assert len(rows) == 1
    row = rows[0]
    assert row["service"] == "llm"
    assert row["model"] == "anthropic/claude-3-haiku"
    assert row["input_tokens"] == 120
    assert row["output_tokens"] == 80
    assert row["cost_usd"] == pytest.approx(0.000456)
    assert row["request_id"] == "req-llm-1"
    assert row["metadata_json"] is not None
    assert json.loads(row["metadata_json"]) == {"finish_reason": "stop"}


@pytest.mark.asyncio
async def test_record_embedding_stores_provided_cost(tracker: CostTracker):
    await tracker.record_embedding(
        model="text-embedding-3-small",
        input_tokens=200,
        cost_usd=0.0000123,
        request_id="req-emb-1",
    )
    rows = await tracker._store.query_summary()
    assert len(rows) == 1
    row = rows[0]
    assert row["service"] == "embedding"
    assert row["model"] == "text-embedding-3-small"
    assert row["input_tokens"] == 200
    assert row["output_tokens"] == 0
    assert row["cost_usd"] == pytest.approx(0.0000123)
    assert row["request_id"] == "req-emb-1"


@pytest.mark.asyncio
async def test_record_stt_uses_pricing_table(tracker: CostTracker):
    # whisper-1 = 0.0001 USD/sec, ceil(4.2) = 5 → 0.0005
    await tracker.record_stt("whisper-1", 4.2)
    rows = await tracker._store.query_summary()
    assert len(rows) == 1
    row = rows[0]
    assert row["service"] == "stt"
    assert row["model"] == "whisper-1"
    assert row["duration_sec"] == pytest.approx(4.2)
    assert row["cost_usd"] == pytest.approx(0.0005)


@pytest.mark.asyncio
async def test_record_tts_uses_pricing_table(tracker: CostTracker):
    # gemini-2.5-flash: in=0.50/M, out=10.00/M
    # in: 1000 * 0.50 / 1e6 = 0.0005
    # out: 5000 * 10.00 / 1e6 = 0.05
    # total = 0.0505
    await tracker.record_tts(
        model="gemini-2.5-flash-preview-tts",
        input_tokens=1000,
        output_tokens=5000,
    )
    rows = await tracker._store.query_summary()
    assert len(rows) == 1
    row = rows[0]
    assert row["service"] == "tts"
    assert row["model"] == "gemini-2.5-flash-preview-tts"
    assert row["input_tokens"] == 1000
    assert row["output_tokens"] == 5000
    assert row["cost_usd"] == pytest.approx(0.0505)


@pytest.mark.asyncio
async def test_record_stt_unknown_model_logs_warning_and_stores_null(
    tracker: CostTracker, caplog: pytest.LogCaptureFixture
):
    with caplog.at_level(logging.WARNING):
        await tracker.record_stt("unknown-stt-model", 3.0)

    rows = await tracker._store.query_summary()
    assert len(rows) == 1
    assert rows[0]["cost_usd"] is None
    # Either pricing.py or cost_tracker.py emits the warning — we accept both
    assert any(
        "unknown-stt-model" in rec.message for rec in caplog.records
    ), [r.message for r in caplog.records]


# ---------------------------------------------------------------------------
# get_summary
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_summary_empty_db(tracker: CostTracker):
    summary = await tracker.get_summary()
    assert summary["today_usd"] == 0.0
    assert summary["month_usd"] == 0.0
    assert summary["total_usd"] == 0.0
    assert len(summary["daily_30d"]) == 30
    assert all(d["cost_usd"] == 0.0 for d in summary["daily_30d"])
    assert summary["by_service_model"] == []

    # daily_30d dates must be strictly increasing day-by-day
    dates = [d["date"] for d in summary["daily_30d"]]
    parsed = [date.fromisoformat(d) for d in dates]
    for prev, nxt in zip(parsed, parsed[1:]):
        assert (nxt - prev).days == 1
    assert parsed[-1] == datetime.now().date()


@pytest.mark.asyncio
async def test_get_summary_tree_and_null_handling(tracker: CostTracker):
    store = tracker._store
    # Two LLM calls (one with cost, one NULL), one embedding, one STT
    await _insert_raw(
        store, service="llm", model="claude-3-haiku", cost_usd=0.001
    )
    await _insert_raw(
        store, service="llm", model="claude-3-haiku", cost_usd=0.002
    )
    await _insert_raw(
        store, service="llm", model="claude-3-haiku", cost_usd=None
    )  # NULL — counted but not summed
    await _insert_raw(
        store,
        service="embedding",
        model="text-embedding-3-small",
        cost_usd=0.0001,
    )
    await _insert_raw(
        store, service="stt", model="whisper-1", cost_usd=0.0005
    )

    summary = await tracker.get_summary()

    # total = 0.001 + 0.002 + 0.0001 + 0.0005 = 0.0036 (NULL excluded)
    assert summary["total_usd"] == pytest.approx(0.0036)

    services = {s["service"]: s for s in summary["by_service_model"]}
    assert set(services.keys()) == {"llm", "embedding", "stt"}

    llm_models = {m["model"]: m for m in services["llm"]["models"]}
    assert llm_models["claude-3-haiku"]["request_count"] == 3  # NULL counted
    assert llm_models["claude-3-haiku"]["cost_usd"] == pytest.approx(0.003)
    assert services["llm"]["subtotal_usd"] == pytest.approx(0.003)

    emb_models = {m["model"]: m for m in services["embedding"]["models"]}
    assert emb_models["text-embedding-3-small"]["request_count"] == 1
    assert emb_models["text-embedding-3-small"]["cost_usd"] == pytest.approx(0.0001)

    stt_models = {m["model"]: m for m in services["stt"]["models"]}
    assert stt_models["whisper-1"]["cost_usd"] == pytest.approx(0.0005)


@pytest.mark.asyncio
async def test_get_summary_today_and_month_boundaries(tracker: CostTracker):
    store = tracker._store
    today = datetime.now().date()
    yesterday = today - timedelta(days=1)

    # last_month_day: a date strictly before this month's first day
    first_of_month = today.replace(day=1)
    last_month_day = first_of_month - timedelta(days=1)

    # Today: counted in today + month + total
    await _insert_raw(
        store,
        service="llm",
        model="claude-3-haiku",
        cost_usd=1.0,
        timestamp=_local_date_to_utc_iso(today),
    )
    # Yesterday: counted in month (if not month boundary edge) + total, but not today
    if yesterday >= first_of_month:
        await _insert_raw(
            store,
            service="llm",
            model="claude-3-haiku",
            cost_usd=2.0,
            timestamp=_local_date_to_utc_iso(yesterday),
        )
        expected_month_extra = 2.0
    else:
        # Today is the 1st of month — yesterday belongs to last month
        expected_month_extra = 0.0
        await _insert_raw(
            store,
            service="llm",
            model="claude-3-haiku",
            cost_usd=2.0,
            timestamp=_local_date_to_utc_iso(yesterday),
        )

    # Last-month entry: counted in total only
    await _insert_raw(
        store,
        service="llm",
        model="claude-3-haiku",
        cost_usd=4.0,
        timestamp=_local_date_to_utc_iso(last_month_day),
    )

    summary = await tracker.get_summary()
    assert summary["today_usd"] == pytest.approx(1.0)
    assert summary["month_usd"] == pytest.approx(1.0 + expected_month_extra)
    assert summary["total_usd"] == pytest.approx(1.0 + 2.0 + 4.0)


# ---------------------------------------------------------------------------
# get_history
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_history_pagination(tracker: CostTracker):
    store = tracker._store
    # Insert 60 LLM rows with monotonically increasing timestamps so the
    # DESC order is unambiguous (latest first)
    base = datetime.now(timezone.utc)
    for i in range(60):
        ts = (base - timedelta(seconds=60 - i)).isoformat().replace("+00:00", "Z")
        await _insert_raw(
            store,
            service="llm",
            model="claude-3-haiku",
            cost_usd=0.001,
            timestamp=ts,
            input_tokens=i,
            output_tokens=i * 2,
        )

    page1 = await tracker.get_history(page=1, page_size=50)
    assert page1["page"] == 1
    assert page1["page_size"] == 50
    assert page1["total_count"] == 60
    assert page1["total_pages"] == 2
    assert len(page1["records"]) == 50
    # DESC order: first record should have input_tokens == 59 (most recent)
    assert page1["records"][0]["input_tokens"] == 59
    assert page1["records"][-1]["input_tokens"] == 10

    page2 = await tracker.get_history(page=2, page_size=50)
    assert page2["page"] == 2
    assert page2["total_count"] == 60
    assert page2["total_pages"] == 2
    assert len(page2["records"]) == 10
    assert page2["records"][0]["input_tokens"] == 9
    assert page2["records"][-1]["input_tokens"] == 0


@pytest.mark.asyncio
async def test_get_history_marks_null_cost_as_unknown(tracker: CostTracker):
    store = tracker._store
    await _insert_raw(
        store, service="llm", model="claude-3-haiku", cost_usd=0.005
    )
    await _insert_raw(
        store, service="llm", model="claude-3-haiku", cost_usd=None
    )

    payload = await tracker.get_history(page=1, page_size=50)
    assert payload["total_count"] == 2
    by_cost = sorted(payload["records"], key=lambda r: (r["cost_usd"] is None))
    # First record (non-NULL cost)
    assert by_cost[0]["cost_unknown"] is False
    assert by_cost[0]["cost_usd"] == pytest.approx(0.005)
    # Second record (NULL cost)
    assert by_cost[1]["cost_unknown"] is True
    assert by_cost[1]["cost_usd"] is None


# ---------------------------------------------------------------------------
# clear_all + concurrency
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_clear_all_removes_every_row(tracker: CostTracker):
    store = tracker._store
    for _ in range(5):
        await _insert_raw(
            store, service="llm", model="claude-3-haiku", cost_usd=0.001
        )
    assert await store.count() == 5

    removed = await tracker.clear_all()
    assert removed == 5
    assert await store.count() == 0


@pytest.mark.asyncio
async def test_record_llm_concurrent_inserts_are_safe(tracker: CostTracker):
    # 100 concurrent LLM records — CostStore's asyncio.Lock must serialise
    # them so we end up with exactly 100 rows.
    await asyncio.gather(
        *(
            tracker.record_llm(
                model="claude-3-haiku",
                input_tokens=i,
                output_tokens=i,
                cost_usd=0.0001,
                request_id=f"req-{i}",
            )
            for i in range(100)
        )
    )
    assert await tracker._store.count() == 100
    rows = await tracker._store.query_summary()
    request_ids = {r["request_id"] for r in rows}
    assert len(request_ids) == 100
