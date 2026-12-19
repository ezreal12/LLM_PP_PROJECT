"""Unit tests for AudioRecorder USB 마이크 auto-detect 통합.

5 scenarios per Wave 2 / Task W2-A of
docs/plans/2026-04-28-usb-mic-auto-detect-init.md
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.audio import recorder as recorder_module
from src.audio.device_detector import AudioCard, AudioDeviceSelection
from src.audio.recorder import AudioRecorder


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_recorder(input_device: str) -> AudioRecorder:
    audio_config = {
        "sample_rate": 16000,
        "channels": 1,
        "input_device": input_device,
    }
    stt_config = {
        "vad_aggressiveness": 2,
        "silence_threshold_ms": 800,
        "max_recording_seconds": 30,
        "min_rms_energy": 2000,
    }
    return AudioRecorder(audio_config, stt_config)


def _usb_card() -> AudioCard:
    return AudioCard(
        index=2,
        card_id="Device",
        driver="USB-Audio",
        description="USB Audio Device",
        has_capture=True,
        has_playback=False,
        is_usb=True,
    )


def _selection_with_input(pa_index, card=None) -> AudioDeviceSelection:
    return AudioDeviceSelection(
        input_card=card,
        output_card=None,
        input_pa_index=pa_index,
        output_pa_index=None,
        notes=["[detector] USB capture card 발견 (idx=2)"],
    )


@pytest.fixture
def fake_input_stream(monkeypatch):
    """sd.InputStream을 mock하여 호출 인자를 캡처한다."""
    captured = {}

    class FakeStream:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        def start(self):  # noqa: D401
            pass

        def stop(self):
            pass

        def close(self):
            pass

        def read(self, n):
            import numpy as np
            return np.zeros(n, dtype="int16"), False

    monkeypatch.setattr(recorder_module.sd, "InputStream", FakeStream)
    return captured


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_auto_with_usb_card_resolves_to_int_pa_index(fake_input_stream):
    """input_device='auto' + detector USB 발견 → device=int(pa_index)"""
    sel = _selection_with_input(pa_index=7, card=_usb_card())
    with patch.object(recorder_module, "detect_audio_devices", return_value=sel) as m:
        rec = _make_recorder("auto")
        rec.start()
        rec.stop()
    assert m.called, "detector should be invoked for 'auto'"
    assert fake_input_stream.get("device") == 7


def test_auto_with_no_usb_falls_back_to_none_and_logs_error(fake_input_stream, caplog):
    """input_device='auto' + detector input_pa_index None → device=None + ERROR 로그"""
    sel = AudioDeviceSelection(
        input_card=None,
        output_card=None,
        input_pa_index=None,
        output_pa_index=None,
        notes=["[detector] USB capture card 없음"],
    )
    with patch.object(recorder_module, "detect_audio_devices", return_value=sel):
        with caplog.at_level("ERROR"):
            rec = _make_recorder("auto")
            rec.start()
            rec.stop()
    assert fake_input_stream.get("device") is None
    err_logs = [r for r in caplog.records if r.levelname == "ERROR"]
    assert any("auto" in r.getMessage().lower() or "usb" in r.getMessage().lower() or "감지" in r.getMessage() for r in err_logs), \
        f"expected ERROR log about auto-detect failure, got: {[r.getMessage() for r in err_logs]}"


def test_default_does_not_call_detector(fake_input_stream):
    """input_device='default' → detector 호출 안 됨, device=None"""
    with patch.object(recorder_module, "detect_audio_devices") as m:
        rec = _make_recorder("default")
        rec.start()
        rec.stop()
    assert not m.called, "detector must NOT be called for 'default'"
    assert fake_input_stream.get("device") is None


def test_numeric_string_resolves_to_int(fake_input_stream):
    """input_device='2' (숫자 문자열) → device=2 (int)"""
    with patch.object(recorder_module, "detect_audio_devices") as m:
        rec = _make_recorder("2")
        rec.start()
        rec.stop()
    assert not m.called
    assert fake_input_stream.get("device") == 2
    assert isinstance(fake_input_stream.get("device"), int)


def test_arbitrary_string_passthrough(fake_input_stream):
    """input_device='USB Mic' (문자열) → device='USB Mic' 그대로"""
    with patch.object(recorder_module, "detect_audio_devices") as m:
        rec = _make_recorder("USB Mic")
        rec.start()
        rec.stop()
    assert not m.called
    assert fake_input_stream.get("device") == "USB Mic"
