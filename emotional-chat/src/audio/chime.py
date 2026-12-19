"""음성 인식 성공 알림음 생성.

numpy로 짧은 2음 사인파("띠롱")를 생성하여 WAV 바이트로 반환한다.
"""
import io
import logging
import time
import wave

import numpy as np

logger = logging.getLogger(__name__)

_FREQ1 = 880      # A5
_FREQ2 = 1109     # C#6
_TONE_MS = 120    # 각 음 길이
_GAP_MS = 60      # 음 사이 간격
_SAMPLE_RATE = 24000
_DECAY = 10       # 지수 감쇠 계수


def _generate_tone(freq: float, duration_ms: int, volume: float) -> np.ndarray:
    """단일 사인파 톤 생성 (지수 감쇠 포함)."""
    n_samples = int(_SAMPLE_RATE * duration_ms / 1000)
    t = np.linspace(0, duration_ms / 1000, n_samples, endpoint=False)
    envelope = np.exp(-t * _DECAY)
    tone = np.sin(2 * np.pi * freq * t) * envelope * volume
    return (tone * 32767).astype(np.int16)


def generate_chime(volume: float = 0.2) -> bytes:
    """2음 상승 알림음 WAV 바이트 생성.

    Args:
        volume: 볼륨 계수 (0.0~1.0). 이어폰 기본값 0.2.
    Returns:
        WAV 형식 바이트
    """
    logger.info("[chime] generate start volume=%.2f sample_rate=%d", volume, _SAMPLE_RATE)
    started_at = time.monotonic()
    try:
        tone1 = _generate_tone(_FREQ1, _TONE_MS, volume)
        gap = np.zeros(int(_SAMPLE_RATE * _GAP_MS / 1000), dtype=np.int16)
        tone2 = _generate_tone(_FREQ2, _TONE_MS, volume)
        audio = np.concatenate([tone1, gap, tone2])

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(_SAMPLE_RATE)
            wf.writeframes(audio.tobytes())

        wav_bytes = buf.getvalue()
    except Exception as exc:
        duration_ms = int((time.monotonic() - started_at) * 1000)
        logger.error("[chime] generate failed: %s (duration_ms=%d)", exc, duration_ms)
        raise

    duration_ms = int((time.monotonic() - started_at) * 1000)
    logger.debug("알림음 생성: volume=%.2f, size=%d bytes", volume, len(wav_bytes))
    logger.info("[chime] generate complete duration_ms=%d size_bytes=%d", duration_ms, len(wav_bytes))
    return wav_bytes
