"""Unit tests for AudioRecorder native sample-rate adaptation + resampling.

Wave 1 / Task W1-C of
docs/plans/2026-04-28-audio-pipeline-resilience-and-logging-hardening.md

USB native rate(48000/44100) ↔ settings target rate(16000) 불일치를 detector의
supported_capture_rates로 해결한다. native rate로 InputStream을 열고
read_frame에서 numpy 선형 보간으로 target rate(=480 samples)으로 변환.
"""
from __future__ import annotations

from unittest.mock import patch

import numpy as np
import pytest

from src.audio import recorder as recorder_module
from src.audio.device_detector import AudioCard, AudioDeviceSelection
from src.audio.recorder import (
    VAD_FRAME_SAMPLES,
    AudioRecorder,
    _resample_int16,
    _resolve_capture_rate,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_recorder(input_device: str = "auto", sample_rate: int = 16000) -> AudioRecorder:
    audio_config = {
        "sample_rate": sample_rate,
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


def _usb_card(rates: tuple[int, ...] = ()) -> AudioCard:
    return AudioCard(
        index=2,
        card_id="Device",
        driver="USB-Audio",
        description="USB Audio Device",
        has_capture=True,
        has_playback=False,
        is_usb=True,
        supported_capture_rates=rates,
    )


def _selection(card: AudioCard | None, pa_index: int | None = 7) -> AudioDeviceSelection:
    return AudioDeviceSelection(
        input_card=card,
        output_card=None,
        input_pa_index=pa_index,
        output_pa_index=None,
        notes=["[detector] capture rates probed"],
    )


@pytest.fixture
def fake_input_stream(monkeypatch):
    """sd.InputStream을 mock — kwargs/blocksize를 캡처."""
    captured = {}

    class FakeStream:
        def __init__(self, **kwargs):
            captured.update(kwargs)
            self._blocksize = kwargs.get("blocksize", VAD_FRAME_SAMPLES)

        def start(self):  # noqa: D401
            pass

        def stop(self):
            pass

        def close(self):
            pass

        def read(self, n):
            return np.zeros(n, dtype="int16"), False

    monkeypatch.setattr(recorder_module.sd, "InputStream", FakeStream)
    return captured


# ---------------------------------------------------------------------------
# Pure-function tests for _resolve_capture_rate
# ---------------------------------------------------------------------------


def test_native_rate_used_when_supported():
    """settings_rate가 supported에 있으면 그대로(=resample 안 함)."""
    card = _usb_card(rates=(8000, 16000, 44100, 48000))
    native, target = _resolve_capture_rate(card, 16000)
    assert native == 16000
    assert target == 16000


def test_nearest_higher_rate_picked_when_unsupported():
    """settings_rate가 없으면 ≥ settings 중 최소값(=가장 가까운 큰 값) 우선.

    USB native가 보통 (44100, 48000)만 지원 → 16000은 unsupported
    → 44100과 48000 중 작은 44100 선택 (down-sample이 가장 적은 비용)
    """
    card = _usb_card(rates=(44100, 48000))
    native, target = _resolve_capture_rate(card, 16000)
    assert native == 44100
    assert target == 16000


def test_resample_int16_length_correct():
    """1000 samples 48k → 16k → ~333 samples (factor=1/3)."""
    src = np.zeros(1000, dtype=np.int16)
    out = _resample_int16(src, src=48000, dst=16000)
    # int(1000 * 16000/48000) = int(333.33) = 333
    assert out.dtype == np.int16
    assert len(out) == 333


def test_resample_passthrough_when_same_rate():
    """src == dst면 동일 데이터 반환 (factor=1.0)."""
    src = np.array([100, 200, 300, 400], dtype=np.int16)
    out = _resample_int16(src, src=16000, dst=16000)
    assert out.dtype == np.int16
    assert np.array_equal(out, src)


def test_unknown_supported_rates_falls_back_to_settings():
    """card.supported_capture_rates가 ()이면 (settings, settings)로 폴백."""
    card = _usb_card(rates=())
    native, target = _resolve_capture_rate(card, 16000)
    assert native == 16000
    assert target == 16000

    # card 자체가 None인 경우도 폴백
    native2, target2 = _resolve_capture_rate(None, 16000)
    assert native2 == 16000
    assert target2 == 16000


def test_no_higher_rate_picks_max_supported():
    """모든 supported가 settings보다 작으면 max(supported)로 폴백 (드문 케이스)."""
    card = _usb_card(rates=(8000, 11025))
    native, target = _resolve_capture_rate(card, 16000)
    assert native == 11025
    assert target == 16000


# ---------------------------------------------------------------------------
# Integration test: AudioRecorder.start / read_frame with adaptation
# ---------------------------------------------------------------------------


def test_rate_adapt_warning_logged(fake_input_stream, caplog):
    """16000 unsupported, native=48000 채택 → INFO 로그에 capture rate 적응 라인."""
    card = _usb_card(rates=(44100, 48000))
    sel = _selection(card=card, pa_index=7)
    with patch.object(recorder_module, "detect_audio_devices", return_value=sel):
        with caplog.at_level("INFO"):
            rec = _make_recorder("auto", sample_rate=16000)
            rec.start()
            rec.stop()

    # InputStream이 native rate로 열렸어야 함
    assert fake_input_stream.get("samplerate") == 44100
    # blocksize도 native_frame = round(480 * 44100/16000) = 1323
    assert fake_input_stream.get("blocksize") == round(480 * 44100 / 16000)

    # INFO 로그 검증
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "capture rate" in text
    assert "native=44100" in text
    assert "requested=16000" in text


def test_read_frame_returns_target_size_after_resample(fake_input_stream):
    """native=48000으로 열렸어도 read_frame은 target(16000) 480샘플 = 960 bytes 반환."""
    card = _usb_card(rates=(48000,))
    sel = _selection(card=card, pa_index=7)
    with patch.object(recorder_module, "detect_audio_devices", return_value=sel):
        rec = _make_recorder("auto", sample_rate=16000)
        rec.start()
        frame = rec.read_frame()
        rec.stop()

    assert frame is not None
    # 480 samples * 2 bytes (int16) = 960 bytes
    assert len(frame) == VAD_FRAME_SAMPLES * 2


def test_read_frame_no_resample_when_supported(fake_input_stream):
    """16000이 supported면 native==target=16000, blocksize=480, 그대로 반환."""
    card = _usb_card(rates=(16000, 44100, 48000))
    sel = _selection(card=card, pa_index=7)
    with patch.object(recorder_module, "detect_audio_devices", return_value=sel):
        rec = _make_recorder("auto", sample_rate=16000)
        rec.start()
        frame = rec.read_frame()
        rec.stop()

    assert fake_input_stream.get("samplerate") == 16000
    assert fake_input_stream.get("blocksize") == VAD_FRAME_SAMPLES
    assert frame is not None
    assert len(frame) == VAD_FRAME_SAMPLES * 2
