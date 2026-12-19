"""Unit tests for src.billing.pricing.PricingTable."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from src.billing.pricing import PricingTable


PRICING_FIXTURE = {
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
        },
        "gemini-2.5-pro-preview-tts": {
            "unit": "per_token",
            "input_usd_per_million": 1.00,
            "output_usd_per_million": 20.00,
            "audio_tokens_per_second": 25,
        },
    },
}


def _write_pricing(config_dir: Path, data: dict) -> Path:
    config_dir.mkdir(parents=True, exist_ok=True)
    path = config_dir / "pricing.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.fixture
def pricing_table(tmp_path: Path) -> PricingTable:
    _write_pricing(tmp_path, PRICING_FIXTURE)
    return PricingTable(tmp_path)


def test_load_pricing_json(pricing_table: PricingTable) -> None:
    assert pricing_table.version == 1
    assert pricing_table.last_updated == "2026-04-24"


def test_missing_pricing_json_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        PricingTable(tmp_path / "does-not-exist")


def test_whisper_one_second(pricing_table: PricingTable) -> None:
    cost = pricing_table.get_stt_cost("whisper-1", 1.0)
    assert cost == pytest.approx(0.0001)


def test_whisper_ceil_rounding(pricing_table: PricingTable) -> None:
    # 4.2 sec -> ceil 5 -> 5 * 0.0001 = 0.0005
    cost = pricing_table.get_stt_cost("whisper-1", 4.2)
    assert cost == pytest.approx(0.0005)
    assert math.ceil(4.2) == 5


def test_tts_input_only_million(pricing_table: PricingTable) -> None:
    cost = pricing_table.get_tts_cost(
        "gemini-2.5-flash-preview-tts",
        input_tokens=1_000_000,
        output_tokens=0,
    )
    assert cost == pytest.approx(0.50)


def test_tts_output_only_million(pricing_table: PricingTable) -> None:
    cost = pricing_table.get_tts_cost(
        "gemini-2.5-flash-preview-tts",
        input_tokens=0,
        output_tokens=1_000_000,
    )
    assert cost == pytest.approx(10.00)


def test_unknown_stt_model_returns_none(
    pricing_table: PricingTable, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("WARNING")
    cost = pricing_table.get_stt_cost("nonexistent-stt", 1.0)
    assert cost is None
    assert any("Unknown STT model" in rec.message for rec in caplog.records)


def test_unknown_tts_model_returns_none(
    pricing_table: PricingTable, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("WARNING")
    cost = pricing_table.get_tts_cost("nonexistent-tts", 100, 100)
    assert cost is None
    assert any("Unknown TTS model" in rec.message for rec in caplog.records)


def test_reload_picks_up_disk_changes(tmp_path: Path) -> None:
    _write_pricing(tmp_path, PRICING_FIXTURE)
    table = PricingTable(tmp_path)

    # Sanity check before mutation
    assert table.get_stt_cost("whisper-1", 1.0) == pytest.approx(0.0001)

    # Mutate pricing.json on disk: bump whisper rate 10x
    mutated = json.loads(json.dumps(PRICING_FIXTURE))
    mutated["stt"]["whisper-1"]["input_usd_per_second"] = 0.001
    _write_pricing(tmp_path, mutated)

    # Without reload, value is stale
    assert table.get_stt_cost("whisper-1", 1.0) == pytest.approx(0.0001)

    table.reload()
    assert table.get_stt_cost("whisper-1", 1.0) == pytest.approx(0.001)
