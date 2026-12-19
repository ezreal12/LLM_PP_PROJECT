"""Unit tests for ``src.billing.cost_store``."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.billing import CostRecord, CostStore


def _make_record(
    timestamp: str,
    service: str = "openrouter",
    model: str = "anthropic/claude-3-haiku",
    input_tokens: int = 10,
    output_tokens: int = 20,
    cost_usd: float = 0.000123,
    request_id: str | None = "req-1",
    duration_sec: float | None = 0.42,
    metadata_json: str | None = None,
) -> CostRecord:
    return CostRecord(
        timestamp=timestamp,
        service=service,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        duration_sec=duration_sec,
        cost_usd=cost_usd,
        request_id=request_id,
        metadata_json=metadata_json or json.dumps({"k": "v"}),
    )


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------


async def test_schema_auto_created_on_first_use(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "dir" / "cost.db"
    store = CostStore(db_path)
    try:
        # Trigger lazy init via count()
        assert await store.count() == 0
        assert db_path.exists(), "DB file should be created"
        assert db_path.parent.exists(), "Parent dirs should be auto-created"
    finally:
        await store.close()


async def test_indexes_exist(tmp_path: Path) -> None:
    db_path = tmp_path / "cost.db"
    store = CostStore(db_path)
    try:
        await store.count()  # initialise schema

        # Use a fresh aiosqlite read against the same file via the store's
        # connection to inspect sqlite_master.
        import aiosqlite

        async with aiosqlite.connect(str(db_path)) as conn:
            cursor = await conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='index' AND tbl_name='cost_records'"
            )
            rows = await cursor.fetchall()
            await cursor.close()
            names = {r[0] for r in rows}

            cursor = await conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
            table_rows = await cursor.fetchall()
            await cursor.close()
            table_names = {r[0] for r in table_rows}

        assert "cost_records" in table_names
        assert "idx_cost_records_timestamp" in names
        assert "idx_cost_records_service_model" in names
    finally:
        await store.close()


# ---------------------------------------------------------------------------
# Insert / count
# ---------------------------------------------------------------------------


async def test_insert_then_count_is_one(tmp_path: Path) -> None:
    store = CostStore(tmp_path / "cost.db")
    try:
        rec = _make_record("2026-04-26T00:00:00Z")
        new_id = await store.insert(rec)

        assert new_id is not None and new_id > 0
        assert rec.id == new_id, "insert should set id back on the record"
        assert await store.count() == 1
    finally:
        await store.close()


async def test_insert_multiple_count_matches(tmp_path: Path) -> None:
    store = CostStore(tmp_path / "cost.db")
    try:
        for i in range(5):
            await store.insert(
                _make_record(f"2026-04-26T00:00:0{i}Z", request_id=f"req-{i}")
            )
        assert await store.count() == 5
    finally:
        await store.close()


# ---------------------------------------------------------------------------
# query_page
# ---------------------------------------------------------------------------


async def test_query_page_pagination_and_ordering(tmp_path: Path) -> None:
    store = CostStore(tmp_path / "cost.db")
    try:
        # Insert 12 records with strictly increasing timestamps.
        for i in range(12):
            await store.insert(
                _make_record(
                    f"2026-04-26T00:00:{i:02d}Z",
                    request_id=f"req-{i}",
                    cost_usd=0.001 * i,
                )
            )

        page1 = await store.query_page(1, 10)
        assert page1["page"] == 1
        assert page1["page_size"] == 10
        assert page1["total_count"] == 12
        assert page1["total_pages"] == 2
        assert len(page1["records"]) == 10

        # DESC ordering: newest first
        timestamps = [r["timestamp"] for r in page1["records"]]
        assert timestamps == sorted(timestamps, reverse=True)
        assert page1["records"][0]["request_id"] == "req-11"

        page2 = await store.query_page(2, 10)
        assert len(page2["records"]) == 2
        assert page2["records"][0]["request_id"] == "req-1"
        assert page2["records"][1]["request_id"] == "req-0"
    finally:
        await store.close()


async def test_query_page_invalid_args(tmp_path: Path) -> None:
    store = CostStore(tmp_path / "cost.db")
    try:
        with pytest.raises(ValueError):
            await store.query_page(0, 10)
        with pytest.raises(ValueError):
            await store.query_page(1, 0)
    finally:
        await store.close()


async def test_query_page_empty_returns_zero_pages(tmp_path: Path) -> None:
    store = CostStore(tmp_path / "cost.db")
    try:
        page = await store.query_page(1, 10)
        assert page["total_count"] == 0
        assert page["total_pages"] == 0
        assert page["records"] == []
    finally:
        await store.close()


# ---------------------------------------------------------------------------
# query_summary
# ---------------------------------------------------------------------------


async def test_query_summary_returns_all_rows(tmp_path: Path) -> None:
    store = CostStore(tmp_path / "cost.db")
    try:
        await store.insert(_make_record("2026-04-26T00:00:00Z", service="openrouter"))
        await store.insert(_make_record("2026-04-26T00:00:01Z", service="whisper"))

        summary = await store.query_summary()
        assert isinstance(summary, list)
        assert len(summary) == 2
        # DESC ordered
        assert summary[0]["timestamp"] >= summary[1]["timestamp"]
        # Round-trip sanity
        assert {s["service"] for s in summary} == {"openrouter", "whisper"}
        assert all("cost_usd" in s for s in summary)
    finally:
        await store.close()


# ---------------------------------------------------------------------------
# clear
# ---------------------------------------------------------------------------


async def test_clear_returns_deleted_count_and_empties_store(tmp_path: Path) -> None:
    store = CostStore(tmp_path / "cost.db")
    try:
        for i in range(3):
            await store.insert(_make_record(f"2026-04-26T00:00:0{i}Z"))

        assert await store.count() == 3
        removed = await store.clear()
        assert removed == 3
        assert await store.count() == 0

        # Clearing an empty table returns 0
        removed_again = await store.clear()
        assert removed_again == 0
    finally:
        await store.close()
