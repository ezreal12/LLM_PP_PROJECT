"""AudioPlayer 출력 디바이스 자동 결정 테스트 (Task W2-B)."""
from __future__ import annotations

import asyncio
import io
import logging
import wave
from typing import Optional

import numpy as np
import pytest

from src.audio import player as player_mod
from src.audio.device_detector import AudioCard, AudioDeviceSelection
from src.audio.player import AudioPlayer


def _make_wav_bytes(sample_rate: int = 16000, n_samples: int = 160) -> bytes:
    """16bit mono WAV 바이트 생성."""
    samples = np.zeros(n_samples, dtype=np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(samples.tobytes())
    return buf.getvalue()


def _jack_card() -> AudioCard:
    return AudioCard(
        index=0,
        card_id="Headphones",
        driver="bcm2835_headpho",
        description="bcm2835 Headphones",
        has_capture=False,
        has_playback=True,
        is_usb=False,
    )


class _PlayCapture:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def play(self, arr, samplerate, device):  # noqa: D401
        self.calls.append({"arr": arr, "samplerate": samplerate, "device": device})

    def wait(self):
        return None

    def stop(self):
        return None


@pytest.fixture
def capture(monkeypatch):
    cap = _PlayCapture()
    monkeypatch.setattr(player_mod.sd, "play", cap.play)
    monkeypatch.setattr(player_mod.sd, "wait", cap.wait)
    monkeypatch.setattr(player_mod.sd, "stop", cap.stop)
    return cap


def _patch_detector(monkeypatch, selection: AudioDeviceSelection):
    calls = {"n": 0}

    def fake_detect(config_input: str = "auto", config_output: str = "auto", proc_root: str = "/proc/asound"):
        calls["n"] += 1
        return selection

    monkeypatch.setattr(player_mod, "detect_audio_devices", fake_detect)
    return calls


def test_auto_picks_jack_index(capture, monkeypatch):
    sel = AudioDeviceSelection(
        input_card=None,
        output_card=_jack_card(),
        input_pa_index=None,
        output_pa_index=0,
        notes=["출력: 잭(Headphones) card0"],
    )
    _patch_detector(monkeypatch, sel)

    p = AudioPlayer({"output_device": "auto", "sample_rate": 16000})
    asyncio.run(p.play_wav(_make_wav_bytes()))

    assert capture.calls, "sd.play 호출 안 됨"
    assert capture.calls[0]["device"] == 0


def test_auto_no_jack_falls_back_to_none_with_warning(capture, monkeypatch, caplog):
    sel = AudioDeviceSelection(
        input_card=None,
        output_card=None,
        input_pa_index=None,
        output_pa_index=None,
        notes=["출력 카드 후보 없음"],
    )
    _patch_detector(monkeypatch, sel)

    with caplog.at_level(logging.WARNING, logger="src.audio.player"):
        p = AudioPlayer({"output_device": "auto", "sample_rate": 16000})
        asyncio.run(p.play_wav(_make_wav_bytes()))

    assert capture.calls[0]["device"] is None
    assert any("USB 스피커 미지원" in rec.message or "잭 폴백 실패" in rec.message
               for rec in caplog.records), \
        f"경고 로그 누락. records={[r.message for r in caplog.records]}"


def test_default_does_not_call_detector(capture, monkeypatch):
    calls = _patch_detector(monkeypatch,
                            AudioDeviceSelection(None, None, None, None, []))

    p = AudioPlayer({"output_device": "default", "sample_rate": 16000})
    asyncio.run(p.play_wav(_make_wav_bytes()))

    assert calls["n"] == 0, "default일 때 detector 호출되면 안 됨"
    assert capture.calls[0]["device"] is None


def test_numeric_string_passthrough(capture, monkeypatch):
    calls = _patch_detector(monkeypatch,
                            AudioDeviceSelection(None, None, None, None, []))

    p = AudioPlayer({"output_device": "0", "sample_rate": 16000})
    asyncio.run(p.play_wav(_make_wav_bytes()))

    assert calls["n"] == 0
    assert capture.calls[0]["device"] == 0


def test_name_string_passthrough_play_raw(capture, monkeypatch):
    calls = _patch_detector(monkeypatch,
                            AudioDeviceSelection(None, None, None, None, []))

    p = AudioPlayer({"output_device": "bcm2835", "sample_rate": 16000})
    raw = np.zeros(160, dtype=np.int16).tobytes()
    asyncio.run(p.play_raw(raw, sample_rate=16000))

    assert calls["n"] == 0
    assert capture.calls[0]["device"] == "bcm2835"
