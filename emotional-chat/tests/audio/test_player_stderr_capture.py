"""W1-B: ALSA stderr 캡처 + _resolve_device 분기 로그 + check_output_settings 검증."""
from __future__ import annotations

import logging
import os

import numpy as np
import pytest
import sounddevice as sd

from src.audio import player as player_mod
from src.audio._alsa_stderr import AlsaStderrCapture
from src.audio.device_detector import AudioCard, AudioDeviceSelection
from src.audio.player import AudioPlayer


# ---------- AlsaStderrCapture 격리 테스트 ----------


def test_alsa_stderr_capture_emits_via_logger(caplog):
    """fd 2에 직접 write한 내용이 logger.warning('[alsa-stderr] ...')으로 흘러야 함."""
    with caplog.at_level(logging.WARNING, logger="src.audio._alsa_stderr"):
        with AlsaStderrCapture() as cap:
            os.write(2, b"ALSA lib pcm.c:test something failed\n")
            # 캡처/처리 시간 확보를 위해 명시적 flush 동등 효과: 컨텍스트 종료 시 join

    # __exit__ 이후 캡처 라인 확인
    assert any("ALSA lib pcm.c:test something failed" in line for line in cap.lines), (
        f"캡처된 라인이 없음: {cap.lines}"
    )
    # logger.warning에도 [alsa-stderr] prefix로 라우팅됐는지
    assert any(
        "[alsa-stderr]" in rec.getMessage() and "pcm.c:test" in rec.getMessage()
        for rec in caplog.records
    ), f"caplog에 [alsa-stderr] 라인 없음: {[r.getMessage() for r in caplog.records]}"


def test_alsa_stderr_capture_restores_fd():
    """블록 종료 후 fd 2가 원본 stderr로 복원돼야 함 (이후 write가 정상 동작)."""
    with AlsaStderrCapture():
        os.write(2, b"during\n")
    # 복원 후 정상 stderr write가 OSError 없이 가능해야 함
    os.write(2, b"")  # 빈 write — fd가 살아있으면 0 반환, 죽었으면 OSError


# ---------- _resolve_device 분기 로그 테스트 ----------


def _jack_sel() -> AudioDeviceSelection:
    jack = AudioCard(
        index=0, card_id="Headphones", driver="bcm2835_headpho",
        description="jack", has_capture=False, has_playback=True, is_usb=False,
    )
    return AudioDeviceSelection(
        input_card=None, output_card=jack,
        input_pa_index=None, output_pa_index=2, notes=["auto-selected jack"],
    )


def test_resolve_device_logs_for_each_source(caplog, monkeypatch):
    """default/auto/numeric/name 4분기 모두 [audio] resolved output: 라인 발생."""
    cases = [
        ({"output_device": "default"}, "source=default", "device=None"),
        ({"output_device": "auto"}, "source=auto", "device=2"),
        ({"output_device": "3"}, "source=numeric", "device=3"),
        ({"output_device": "USB Audio"}, "source=name", "device=USB Audio"),
    ]

    monkeypatch.setattr(
        player_mod, "detect_audio_devices", lambda config_output="auto": _jack_sel()
    )

    for cfg, expect_source, expect_device in cases:
        caplog.clear()
        with caplog.at_level(logging.INFO, logger="src.audio.player"):
            p = AudioPlayer({**cfg, "sample_rate": 16000})
            p._resolve_device()
        msgs = [r.getMessage() for r in caplog.records]
        resolved_lines = [m for m in msgs if "[audio] resolved output:" in m]
        assert resolved_lines, f"{cfg}: resolved 로그 없음. msgs={msgs}"
        line = resolved_lines[-1]
        assert expect_source in line, f"{cfg}: source 누락. line={line}"
        assert expect_device in line, f"{cfg}: device 누락. line={line}"


# ---------- check_output_settings 호출 검증 ----------


def test_player_check_output_settings_called_before_play(monkeypatch):
    """_play_blocking이 sd.play 전에 sd.check_output_settings를 호출해야 함."""
    calls = []

    def fake_check(*, device, samplerate, channels):
        calls.append(("check", device, samplerate, channels))

    def fake_play(arr, samplerate, device):
        calls.append(("play", device, samplerate, len(arr)))

    def fake_wait():
        calls.append(("wait",))

    monkeypatch.setattr(sd, "check_output_settings", fake_check)
    monkeypatch.setattr(sd, "play", fake_play)
    monkeypatch.setattr(sd, "wait", fake_wait)

    p = AudioPlayer({"output_device": "default", "sample_rate": 16000})
    arr = np.zeros(160, dtype=np.int16)
    p._play_blocking(arr, 16000, None)

    assert calls[0][0] == "check", f"check가 첫 호출이 아님: {calls}"
    assert calls[0] == ("check", None, 16000, 1)
    assert any(c[0] == "play" for c in calls)
    assert any(c[0] == "wait" for c in calls)


def test_player_alsa_error_propagates(monkeypatch, caplog):
    """sd.check_output_settings가 PortAudioError 던지면 ERROR 로그 + 예외 전파."""

    def boom(*, device, samplerate, channels):
        raise sd.PortAudioError("Invalid device")

    monkeypatch.setattr(sd, "check_output_settings", boom)
    monkeypatch.setattr(sd, "play", lambda *a, **k: pytest.fail("play가 호출됨"))
    monkeypatch.setattr(sd, "wait", lambda: None)

    p = AudioPlayer({"output_device": "99", "sample_rate": 16000})
    arr = np.zeros(160, dtype=np.int16)

    with caplog.at_level(logging.ERROR, logger="src.audio.player"):
        with pytest.raises(sd.PortAudioError):
            p._play_blocking(arr, 16000, 99)

    assert any(
        "check_output_settings 실패" in r.getMessage() for r in caplog.records
    ), f"ERROR 로그 없음: {[r.getMessage() for r in caplog.records]}"
