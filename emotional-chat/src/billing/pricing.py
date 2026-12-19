"""Pricing table loader and cost calculation for STT/TTS APIs.

Loads `pricing.json` from a config directory and exposes helpers to
compute USD cost for Whisper STT (per-second, ceil) and Gemini TTS
(per-token, separate input/output rates).
"""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any, Dict, Optional, Union

logger = logging.getLogger(__name__)


class PricingTable:
    """Loads and queries the STT/TTS pricing table."""

    def __init__(self, config_dir: Union[str, Path]) -> None:
        self._config_dir = Path(config_dir)
        self._pricing_path = self._config_dir / "pricing.json"
        self._data: Dict[str, Any] = {}
        self._load()

    def _load(self) -> None:
        if not self._pricing_path.is_file():
            raise FileNotFoundError(
                f"pricing.json not found at {self._pricing_path}"
            )
        with self._pricing_path.open("r", encoding="utf-8") as fp:
            self._data = json.load(fp)

    def reload(self) -> None:
        """Re-read pricing.json from disk."""
        self._load()

    @property
    def version(self) -> Optional[int]:
        return self._data.get("version")

    @property
    def last_updated(self) -> Optional[str]:
        return self._data.get("last_updated")

    def get_stt_cost(self, model: str, duration_sec: float) -> Optional[float]:
        """Return USD cost for an STT call, or None if model is unknown.

        Whisper-1 bills per second with ceiling rounding.
        """
        stt_models = self._data.get("stt", {})
        entry = stt_models.get(model)
        if entry is None:
            logger.warning("Unknown STT model in pricing table: %s", model)
            return None

        rate = entry.get("input_usd_per_second")
        if rate is None:
            logger.warning(
                "STT model %s missing 'input_usd_per_second'", model
            )
            return None

        billable_seconds = math.ceil(duration_sec)
        return billable_seconds * rate

    def get_tts_cost(
        self,
        model: str,
        input_tokens: int,
        output_tokens: int,
    ) -> Optional[float]:
        """Return USD cost for a TTS call, or None if model is unknown."""
        tts_models = self._data.get("tts", {})
        entry = tts_models.get(model)
        if entry is None:
            logger.warning("Unknown TTS model in pricing table: %s", model)
            return None

        in_rate = entry.get("input_usd_per_million")
        out_rate = entry.get("output_usd_per_million")
        if in_rate is None or out_rate is None:
            logger.warning(
                "TTS model %s missing per-million rate fields", model
            )
            return None

        input_cost = (input_tokens * in_rate) / 1_000_000
        output_cost = (output_tokens * out_rate) / 1_000_000
        return input_cost + output_cost
