"""AudioPlayer sample_width 분기 단위 테스트.

8/16/32bit WAV 입력이 올바른 numpy dtype으로 디코딩되어
sounddevice.play 에 전달되는지 검증한다. (Task W1-B)
"""
from __future__ import annotations

import asyncio
import io
import wave
from unittest.mock import patch

import numpy as np
import pytest

from src.audio.player import AudioPlayer


def _make_wav_bytes(sample_width: int, sample_rate: int = 16000, n_frames: int = 64) -> bytes:
    """주어진 sample_width로 단일 채널 WAV 바이트를 생성.

    int8/int16/int32 범위 내의 결정적 패턴 데이터를 채워 넣는다.
    """
    if sample_width == 1:
        # wave 모듈은 8bit를 unsigned로 저장하지만, 본 코드는 int8로 디코딩한다.
        # raw byte 값 0..n_frames-1을 그대로 기록.
        raw = bytes(i % 256 for i in range(n_frames))
    elif sample_width == 2:
        arr = np.arange(n_frames, dtype=np.int16) * 100
        raw = arr.tobytes()
    elif sample_width == 4:
        arr = np.arange(n_frames, dtype=np.int32) * 10000
        raw = arr.tobytes()
    else:
        raise ValueError(f"unsupported width {sample_width}")

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(sample_width)
        wf.setframerate(sample_rate)
        wf.writeframes(raw)
    return buf.getvalue()


@pytest.mark.parametrize(
    "sample_width,expected_dtype",
    [(1, np.int8), (2, np.int16), (4, np.int32)],
)
def test_play_wav_decodes_with_correct_dtype(sample_width, expected_dtype):
    """sample_width 1/2/4 → int8/int16/int32 dtype으로 디코딩."""
    player = AudioPlayer({"output_device": "default", "sample_rate": 16000})
    wav_bytes = _make_wav_bytes(sample_width)

    captured = {}

    def fake_play_blocking(audio_array, sample_rate, device):
        captured["dtype"] = audio_array.dtype
        captured["len"] = len(audio_array)
        captured["sample_rate"] = sample_rate
        captured["device"] = device

    with patch.object(AudioPlayer, "_play_blocking", side_effect=fake_play_blocking, autospec=False):
        asyncio.run(player.play_wav_async(wav_bytes))

    assert captured.get("dtype") == np.dtype(expected_dtype), (
        f"sample_width={sample_width}: expected dtype={expected_dtype}, got {captured.get('dtype')}"
    )
    assert captured["sample_rate"] == 16000
    assert captured["device"] is None
    assert captured["len"] == 64


def test_play_wav_unsupported_width_returns_without_play(caplog):
    """지원하지 않는 sample_width(예: 3byte/24bit)는 에러 로그 후 조기 반환."""
    # wave 모듈로는 24bit WAV를 직접 만들 수 있으므로 그것을 활용한다.
    raw = b"\x00\x00\x00" * 16  # 16 frames, 3 bytes each
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(3)
        wf.setframerate(16000)
        wf.writeframes(raw)
    wav_bytes = buf.getvalue()

    player = AudioPlayer({"output_device": "default", "sample_rate": 16000})

    called = {"flag": False}

    def fake_play_blocking(*args, **kwargs):
        called["flag"] = True

    with caplog.at_level("ERROR", logger="src.audio.player"):
        with patch.object(AudioPlayer, "_play_blocking", side_effect=fake_play_blocking, autospec=False):
            asyncio.run(player.play_wav_async(wav_bytes))

    assert called["flag"] is False, "지원하지 않는 width는 재생되면 안 됨"
    assert any("지원하지 않는 sample_width" in r.message for r in caplog.records)
