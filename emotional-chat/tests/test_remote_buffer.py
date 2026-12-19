# tests/test_remote_buffer.py
"""RemoteAudioBuffer 테스트"""
import base64
import struct
import wave
import io
import pytest
from src.audio.remote_buffer import RemoteAudioBuffer


class TestRemoteAudioBuffer:
    def test_init(self):
        buf = RemoteAudioBuffer(sample_rate=16000, channels=1)
        assert buf.sample_rate == 16000
        assert buf.channels == 1
        assert buf.get_duration_ms() == 0.0

    def test_add_chunk_base64(self):
        buf = RemoteAudioBuffer(sample_rate=16000, channels=1)
        # 10ms @ 16kHz/16bit/mono = 160 samples = 320 bytes
        pcm = b"\x00\x01" * 160
        b64 = base64.b64encode(pcm).decode("ascii")
        buf.add_chunk_base64(b64)
        assert buf.get_duration_ms() == pytest.approx(10.0, abs=0.1)

    def test_add_multiple_chunks(self):
        buf = RemoteAudioBuffer(sample_rate=16000, channels=1)
        pcm = b"\x00\x01" * 160  # 10ms
        b64 = base64.b64encode(pcm).decode("ascii")
        buf.add_chunk_base64(b64)
        buf.add_chunk_base64(b64)
        buf.add_chunk_base64(b64)
        assert buf.get_duration_ms() == pytest.approx(30.0, abs=0.1)

    def test_to_wav_bytes(self):
        buf = RemoteAudioBuffer(sample_rate=16000, channels=1)
        # 사인파 1초
        import math
        samples = []
        for i in range(16000):
            val = int(16000 * math.sin(2 * math.pi * 440 * i / 16000))
            samples.append(struct.pack("<h", val))
        pcm = b"".join(samples)
        b64 = base64.b64encode(pcm).decode("ascii")
        buf.add_chunk_base64(b64)

        wav_bytes = buf.to_wav_bytes()
        assert wav_bytes is not None
        # WAV 헤더 검증
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            assert wf.getnchannels() == 1
            assert wf.getsampwidth() == 2
            assert wf.getframerate() == 16000
            assert wf.getnframes() == 16000

    def test_clear(self):
        buf = RemoteAudioBuffer(sample_rate=16000, channels=1)
        pcm = b"\x00\x01" * 160
        buf.add_chunk_base64(base64.b64encode(pcm).decode("ascii"))
        buf.clear()
        assert buf.get_duration_ms() == 0.0

    def test_get_metrics(self):
        buf = RemoteAudioBuffer(sample_rate=16000, channels=1)
        # 비침묵 오디오
        pcm = struct.pack("<h", 5000) * 160
        buf.add_chunk_base64(base64.b64encode(pcm).decode("ascii"))
        metrics = buf.get_metrics()
        assert metrics["rms"] > 0
        assert metrics["peak"] > 0
        assert metrics["duration_ms"] > 0

    def test_invalid_base64_returns_false(self):
        buf = RemoteAudioBuffer(sample_rate=16000, channels=1)
        result = buf.add_chunk_base64("NOT_VALID_BASE64!!!")
        assert result is False

    def test_max_duration_exceeded(self):
        """30초 초과 시 추가 거부"""
        buf = RemoteAudioBuffer(sample_rate=16000, channels=1, max_duration_sec=30)
        # 31초 분량
        pcm = b"\x00\x01" * (16000 * 31)
        b64 = base64.b64encode(pcm).decode("ascii")
        result = buf.add_chunk_base64(b64)
        assert result is False
