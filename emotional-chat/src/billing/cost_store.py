"""Cost tracking persistence layer.

Provides ``CostStore`` — an asyncio-friendly SQLite-backed storage for API
usage cost records. Aggregation logic lives in ``cost_tracker`` (Wave 2);
this module only handles raw persistence and basic querying.

Backed by ``aiosqlite`` (already declared in ``requirements.txt``) which
gives a thin asynchronous wrapper around the standard library ``sqlite3``
driver. A single connection per ``CostStore`` instance is reused and all
write/read operations are serialised through an :class:`asyncio.Lock` to
guarantee thread/coroutine safety because SQLite connections are not
inherently safe for concurrent use across multiple cooperating tasks.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import aiosqlite

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cost_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    service TEXT NOT NULL,
    model TEXT NOT NULL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    duration_sec REAL,
    cost_usd REAL,
    request_id TEXT,
    metadata_json TEXT
);
"""

_INDEX_TIMESTAMP_SQL = (
    "CREATE INDEX IF NOT EXISTS idx_cost_records_timestamp "
    "ON cost_records(timestamp);"
)

_INDEX_SERVICE_MODEL_SQL = (
    "CREATE INDEX IF NOT EXISTS idx_cost_records_service_model "
    "ON cost_records(service, model);"
)


# ---------------------------------------------------------------------------
# Dataclass
# ---------------------------------------------------------------------------


@dataclass
class CostRecord:
    """A single API usage cost record.

    All numeric fields are optional because different providers expose
    different bits of usage data (e.g. STT may only report duration, LLMs
    report token counts, embeddings may not return usage at all).
    """

    timestamp: str
    service: str
    model: str
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    duration_sec: Optional[float] = None
    cost_usd: Optional[float] = None
    request_id: Optional[str] = None
    metadata_json: Optional[str] = None
    id: Optional[int] = None

    def to_row(self) -> tuple:
        """Return a tuple matching the ``cost_records`` insert column order."""

        return (
            self.timestamp,
            self.service,
            self.model,
            self.input_tokens,
            self.output_tokens,
            self.duration_sec,
            self.cost_usd,
            self.request_id,
            self.metadata_json,
        )

    @classmethod
    def from_row(cls, row: Union[aiosqlite.Row, tuple, Dict[str, Any]]) -> "CostRecord":
        """Build a ``CostRecord`` from a DB row (Row/tuple/dict)."""

        if isinstance(row, dict):
            data = row
        else:
            # aiosqlite.Row supports mapping access when row_factory is set,
            # but we always set row_factory=Row so just normalise to dict.
            data = {k: row[k] for k in row.keys()} if hasattr(row, "keys") else None
            if data is None:
                # Tuple in canonical column order
                keys = (
                    "id",
                    "timestamp",
                    "service",
                    "model",
                    "input_tokens",
                    "output_tokens",
                    "duration_sec",
                    "cost_usd",
                    "request_id",
                    "metadata_json",
                )
                data = dict(zip(keys, row))

        return cls(
            id=data.get("id"),
            timestamp=data["timestamp"],
            service=data["service"],
            model=data["model"],
            input_tokens=data.get("input_tokens"),
            output_tokens=data.get("output_tokens"),
            duration_sec=data.get("duration_sec"),
            cost_usd=data.get("cost_usd"),
            request_id=data.get("request_id"),
            metadata_json=data.get("metadata_json"),
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# Store
# ---------------------------------------------------------------------------


class CostStore:
    """Asyncio-friendly SQLite store for ``CostRecord`` rows.

    Usage::

        store = CostStore("data/cost.db")
        await store.insert(CostRecord(...))
        page = await store.query_page(1, 50)
    """

    _INSERT_SQL = (
        "INSERT INTO cost_records "
        "(timestamp, service, model, input_tokens, output_tokens, "
        "duration_sec, cost_usd, request_id, metadata_json) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
    )

    _SELECT_ALL_SQL = (
        "SELECT id, timestamp, service, model, input_tokens, output_tokens, "
        "duration_sec, cost_usd, request_id, metadata_json "
        "FROM cost_records ORDER BY timestamp DESC"
    )

    _SELECT_PAGE_SQL = _SELECT_ALL_SQL + " LIMIT ? OFFSET ?"

    def __init__(self, db_path: Union[str, Path]):
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)

        self._lock = asyncio.Lock()
        self._conn: Optional[aiosqlite.Connection] = None
        self._initialised = False

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def _ensure_connection(self) -> aiosqlite.Connection:
        """Lazily open the connection and create the schema on first use."""

        if self._conn is not None and self._initialised:
            return self._conn

        if self._conn is None:
            self._conn = await aiosqlite.connect(str(self._db_path))
            self._conn.row_factory = aiosqlite.Row

        if not self._initialised:
            await self._conn.execute(_SCHEMA_SQL)
            await self._conn.execute(_INDEX_TIMESTAMP_SQL)
            await self._conn.execute(_INDEX_SERVICE_MODEL_SQL)
            await self._conn.commit()
            self._initialised = True
            logger.debug("CostStore schema initialised at %s", self._db_path)

        return self._conn

    async def close(self) -> None:
        """Close the underlying connection."""

        async with self._lock:
            if self._conn is not None:
                await self._conn.close()
                self._conn = None
                self._initialised = False

    # ------------------------------------------------------------------
    # Writes
    # ------------------------------------------------------------------

    async def insert(self, record: CostRecord) -> int:
        """Insert a single record and return its newly-allocated ``id``."""

        async with self._lock:
            conn = await self._ensure_connection()
            cursor = await conn.execute(self._INSERT_SQL, record.to_row())
            await conn.commit()
            new_id = cursor.lastrowid
            await cursor.close()
            record.id = new_id
            return new_id

    async def clear(self) -> int:
        """Delete every record. Returns the number of rows removed."""

        async with self._lock:
            conn = await self._ensure_connection()
            cursor = await conn.execute("DELETE FROM cost_records")
            removed = cursor.rowcount
            await conn.commit()
            await cursor.close()
            return int(removed if removed is not None and removed >= 0 else 0)

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------

    async def count(self) -> int:
        """Return the total number of stored records."""

        async with self._lock:
            conn = await self._ensure_connection()
            cursor = await conn.execute("SELECT COUNT(*) FROM cost_records")
            row = await cursor.fetchone()
            await cursor.close()
            return int(row[0]) if row is not None else 0

    async def query_summary(self) -> List[Dict[str, Any]]:
        """Return all records as a list of dicts (raw, ``timestamp DESC``).

        Aggregation/grouping/cost-rollups belong in ``cost_tracker`` —
        keeping this method dumb makes it trivial to test and lets the
        higher layer decide on grouping windows (per service/model/day…).
        """

        async with self._lock:
            conn = await self._ensure_connection()
            cursor = await conn.execute(self._SELECT_ALL_SQL)
            rows = await cursor.fetchall()
            await cursor.close()
            return [CostRecord.from_row(r).to_dict() for r in rows]

    async def query_page(
        self, page: int, page_size: int
    ) -> Dict[str, Any]:
        """Return a paginated slice ordered by ``timestamp DESC``.

        Args:
            page: 1-based page number.
            page_size: Number of records per page.

        Returns:
            ``{"page": int, "page_size": int, "total_count": int,
               "total_pages": int, "records": [dict, ...]}``
        """

        if page < 1:
            raise ValueError(f"page must be >= 1, got {page}")
        if page_size < 1:
            raise ValueError(f"page_size must be >= 1, got {page_size}")

        offset = (page - 1) * page_size

        async with self._lock:
            conn = await self._ensure_connection()

            count_cursor = await conn.execute(
                "SELECT COUNT(*) FROM cost_records"
            )
            count_row = await count_cursor.fetchone()
            await count_cursor.close()
            total_count = int(count_row[0]) if count_row is not None else 0

            page_cursor = await conn.execute(
                self._SELECT_PAGE_SQL, (page_size, offset)
            )
            rows = await page_cursor.fetchall()
            await page_cursor.close()

        total_pages = (total_count + page_size - 1) // page_size if total_count else 0

        return {
            "page": page,
            "page_size": page_size,
            "total_count": total_count,
            "total_pages": total_pages,
            "records": [CostRecord.from_row(r).to_dict() for r in rows],
        }


__all__ = ["CostRecord", "CostStore"]
