import wave
import io
import numpy as np
import pytest
from src.audio.chime import generate_chime


class TestGenerateChime:
    def test_returns_valid_wav(self):
        wav = generate_chime()
        assert len(wav) > 0
        buf = io.BytesIO(wav)
        with wave.open(buf, "rb") as wf:
            assert wf.getnchannels() == 1
            assert wf.getsampwidth() == 2
            assert wf.getframerate() == 24000

    def test_default_volume_low(self):
        wav = generate_chime()
        buf = io.BytesIO(wav)
        with wave.open(buf, "rb") as wf:
            data = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
        peak = np.max(np.abs(data))
        assert peak < 10000

    def test_custom_volume(self):
        wav_low = generate_chime(volume=0.1)
        wav_high = generate_chime(volume=0.5)
        def get_peak(wb):
            buf = io.BytesIO(wb)
            with wave.open(buf, "rb") as wf:
                d = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
            return np.max(np.abs(d))
        assert get_peak(wav_low) < get_peak(wav_high)

    def test_duration_short(self):
        wav = generate_chime()
        buf = io.BytesIO(wav)
        with wave.open(buf, "rb") as wf:
            duration = wf.getnframes() / wf.getframerate()
        assert duration < 0.5
