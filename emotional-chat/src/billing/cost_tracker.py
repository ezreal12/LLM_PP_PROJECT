"""Cost tracking core API.

``CostTracker`` is the high-level façade that the orchestrator uses to
record API usage and to fetch summary/history payloads for the BT
``cost_summary_response`` / ``cost_history_response`` messages.

It delegates persistence to :class:`CostStore` and per-call cost
calculation (for STT/TTS) to :class:`PricingTable`. LLM/embedding
providers (OpenRouter) already return a usage cost in the response
body, so the caller passes it through directly.

Aggregation (today/this-month/30-day rolling window/by-service-model)
is performed in Python on top of ``CostStore.query_summary()`` rather
than in SQL so the timezone semantics ("today" = server-local KST)
stay easy to reason about and easy to unit-test.
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from .cost_store import CostRecord, CostStore
from .pricing import PricingTable

logger = logging.getLogger(__name__)


def _utc_now_iso() -> str:
    """Return current UTC time as ``YYYY-MM-DDTHH:MM:SS.ffffffZ``."""

    return (
        datetime.now(timezone.utc)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _parse_timestamp_to_local_date(ts: str) -> Optional[date]:
    """Convert a stored ``timestamp`` string to a server-local ``date``.

    Stored timestamps are produced by :func:`_utc_now_iso` and end with
    ``Z``. We replace the trailing ``Z`` with ``+00:00`` so
    :func:`datetime.fromisoformat` can parse it (Python 3.11+ accepts
    ``Z`` natively but we stay compatible with older minor versions).
    Then we convert to the server's local timezone via
    :meth:`datetime.astimezone` (no argument = local).
    """

    if not ts:
        return None
    raw = ts
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        logger.debug("Could not parse cost-record timestamp %r", ts)
        return None
    if dt.tzinfo is None:
        # Defensive: assume UTC for naive timestamps
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone().date()


class CostTracker:
    """Coordinates cost recording and aggregation.

    The orchestrator owns a single :class:`CostTracker` instance and
    injects it wherever an external API call happens (LLM, embedding,
    STT, TTS). All ``record_*`` methods are async because they delegate
    to :class:`CostStore` which performs SQLite I/O via ``aiosqlite``.

    ``CostStore`` already serialises every operation through an
    :class:`asyncio.Lock`, so ``CostTracker`` does not add another lock.
    """

    def __init__(self, store: CostStore, pricing: PricingTable) -> None:
        self._store = store
        self._pricing = pricing

    # ------------------------------------------------------------------
    # Recording API
    # ------------------------------------------------------------------

    async def record_llm(
        self,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cost_usd: Optional[float],
        request_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Record an LLM call.

        ``cost_usd`` is taken verbatim from the provider response (e.g.
        OpenRouter exposes it in ``usage.cost``). It may legitimately
        be ``None`` (provider didn't return cost or feature disabled)
        in which case the row is stored with ``cost_usd = NULL`` and
        excluded from monetary totals (but counted in request counts).
        """

        if cost_usd is None:
            logger.warning(
                "record_llm: cost_usd is None for model=%s (input=%d output=%d)",
                model,
                input_tokens,
                output_tokens,
            )

        record = CostRecord(
            timestamp=_utc_now_iso(),
            service="llm",
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            duration_sec=None,
            cost_usd=cost_usd,
            request_id=request_id,
            metadata_json=json.dumps(metadata) if metadata else None,
        )
        await self._store.insert(record)

    async def record_embedding(
        self,
        model: str,
        input_tokens: int,
        cost_usd: Optional[float],
        request_id: Optional[str] = None,
    ) -> None:
        """Record an embedding API call (output_tokens is always 0)."""

        if cost_usd is None:
            logger.warning(
                "record_embedding: cost_usd is None for model=%s (input=%d)",
                model,
                input_tokens,
            )

        record = CostRecord(
            timestamp=_utc_now_iso(),
            service="embedding",
            model=model,
            input_tokens=input_tokens,
            output_tokens=0,
            duration_sec=None,
            cost_usd=cost_usd,
            request_id=request_id,
            metadata_json=None,
        )
        await self._store.insert(record)

    async def record_stt(self, model: str, duration_sec: float) -> None:
        """Record an STT call. Cost is computed from the pricing table."""

        cost_usd = self._pricing.get_stt_cost(model, duration_sec)
        if cost_usd is None:
            logger.warning(
                "record_stt: no pricing for model=%s; storing cost_usd=NULL",
                model,
            )

        record = CostRecord(
            timestamp=_utc_now_iso(),
            service="stt",
            model=model,
            input_tokens=None,
            output_tokens=None,
            duration_sec=duration_sec,
            cost_usd=cost_usd,
            request_id=None,
            metadata_json=None,
        )
        await self._store.insert(record)

    async def record_tts(
        self,
        model: str,
        input_tokens: int,
        output_tokens: int,
    ) -> None:
        """Record a TTS call. Cost is computed from the pricing table."""

        cost_usd = self._pricing.get_tts_cost(
            model, input_tokens, output_tokens
        )
        if cost_usd is None:
            logger.warning(
                "record_tts: no pricing for model=%s; storing cost_usd=NULL",
                model,
            )

        record = CostRecord(
            timestamp=_utc_now_iso(),
            service="tts",
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            duration_sec=None,
            cost_usd=cost_usd,
            request_id=None,
            metadata_json=None,
        )
        await self._store.insert(record)

    # ------------------------------------------------------------------
    # Query API
    # ------------------------------------------------------------------

    async def get_summary(self) -> Dict[str, Any]:
        """Aggregate stored records into the BT ``cost_summary_response`` payload.

        See module-level docstring for the timezone semantics. Rows
        with ``cost_usd = NULL`` are excluded from monetary totals but
        still counted toward ``request_count`` so the operator can see
        how many calls were made even if the provider did not return
        cost data.
        """

        rows = await self._store.query_summary()
        today_local = datetime.now().date()
        first_of_month = today_local.replace(day=1)

        # 30-day rolling window (today inclusive, going back 29 days)
        window_start = today_local - timedelta(days=29)

        today_usd = 0.0
        month_usd = 0.0
        total_usd = 0.0

        # date_str -> float
        daily_map: Dict[str, float] = {}
        # service -> model -> {"cost": float, "count": int}
        tree: Dict[str, Dict[str, Dict[str, Any]]] = defaultdict(
            lambda: defaultdict(lambda: {"cost": 0.0, "count": 0})
        )

        for row in rows:
            cost = row.get("cost_usd")
            service = row.get("service") or "unknown"
            model = row.get("model") or "unknown"

            tree[service][model]["count"] += 1
            if cost is not None:
                tree[service][model]["cost"] += float(cost)
                total_usd += float(cost)

                row_date = _parse_timestamp_to_local_date(row.get("timestamp", ""))
                if row_date is not None:
                    if row_date == today_local:
                        today_usd += float(cost)
                    if row_date >= first_of_month:
                        month_usd += float(cost)
                    if row_date >= window_start:
                        ds = row_date.isoformat()
                        daily_map[ds] = daily_map.get(ds, 0.0) + float(cost)

        # Materialise the 30-day window — fill missing days with 0.0
        daily_30d: List[Dict[str, Any]] = []
        for offset in range(30):
            d = window_start + timedelta(days=offset)
            ds = d.isoformat()
            daily_30d.append(
                {"date": ds, "cost_usd": daily_map.get(ds, 0.0)}
            )

        # Materialise the by_service_model tree, sorted for stable output
        by_service_model: List[Dict[str, Any]] = []
        for service in sorted(tree.keys()):
            models_payload: List[Dict[str, Any]] = []
            subtotal = 0.0
            for model in sorted(tree[service].keys()):
                bucket = tree[service][model]
                models_payload.append(
                    {
                        "model": model,
                        "cost_usd": bucket["cost"],
                        "request_count": bucket["count"],
                    }
                )
                subtotal += bucket["cost"]
            by_service_model.append(
                {
                    "service": service,
                    "models": models_payload,
                    "subtotal_usd": subtotal,
                }
            )

        return {
            "today_usd": today_usd,
            "month_usd": month_usd,
            "total_usd": total_usd,
            "daily_30d": daily_30d,
            "by_service_model": by_service_model,
        }

    async def get_history(
        self,
        page: int,
        page_size: int = 50,
    ) -> Dict[str, Any]:
        """Paginated raw history (timestamp DESC).

        Adds a ``cost_unknown`` boolean to each record so the Android
        UI can render ``"-"`` (or similar) for rows where the provider
        didn't report a cost.
        """

        page_payload = await self._store.query_page(page, page_size)
        records: List[Dict[str, Any]] = []
        for row in page_payload["records"]:
            cost = row.get("cost_usd")
            records.append(
                {
                    "id": row.get("id"),
                    "timestamp": row.get("timestamp"),
                    "service": row.get("service"),
                    "model": row.get("model"),
                    "input_tokens": row.get("input_tokens"),
                    "output_tokens": row.get("output_tokens"),
                    "duration_sec": row.get("duration_sec"),
                    "cost_usd": cost,
                    "cost_unknown": cost is None,
                }
            )

        return {
            "page": page_payload["page"],
            "page_size": page_payload["page_size"],
            "total_count": page_payload["total_count"],
            "total_pages": page_payload["total_pages"],
            "records": records,
        }

    async def clear_all(self) -> int:
        """Delete every cost record. Returns the number of rows removed."""

        return await self._store.clear()


__all__ = ["CostTracker"]
