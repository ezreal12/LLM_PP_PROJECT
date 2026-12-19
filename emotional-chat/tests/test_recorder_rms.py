import struct
import pytest
from src.audio.recorder import compute_audio_metrics, is_above_rms_threshold


class TestComputeAudioMetrics:
    def test_silence_rms_near_zero(self):
        silence = b"\x00\x00" * 1000
        metrics = compute_audio_metrics(silence)
        assert metrics["rms"] < 10
        assert metrics["peak"] == 0
        assert metrics["duration_ms"] > 0

    def test_loud_signal_high_rms(self):
        loud = struct.pack("<" + "h" * 1000, *([10000] * 1000))
        metrics = compute_audio_metrics(loud)
        assert metrics["rms"] > 5000
        assert metrics["peak"] == 10000

    def test_empty_data(self):
        metrics = compute_audio_metrics(b"")
        assert metrics["rms"] == 0.0
        assert metrics["peak"] == 0
        assert metrics["sample_count"] == 0

    def test_duration_calculation(self):
        one_sec = b"\x00\x00" * 16000
        metrics = compute_audio_metrics(one_sec, sample_rate=16000)
        assert abs(metrics["duration_ms"] - 1000) < 10


class TestIsAboveRmsThreshold:
    def test_below_threshold(self):
        assert not is_above_rms_threshold({"rms": 100}, threshold=300)

    def test_above_threshold(self):
        assert is_above_rms_threshold({"rms": 500}, threshold=300)

    def test_at_threshold(self):
        assert is_above_rms_threshold({"rms": 300}, threshold=300)


class TestSpeechRmsThreshold:
    """VAD 프레임 게이트와 STT 사전 필터가 분리되어 있는지 검증"""

    def _make_pcm(self, rms_target: int, n_samples: int = 480) -> bytes:
        import numpy as np
        amplitude = int(rms_target * (2 ** 0.5))
        t = np.arange(n_samples)
        signal = (amplitude * np.sin(2 * np.pi * 440 * t / 16000)).astype(np.int16)
        return signal.tobytes()

    def test_usb_mic_rms_300_passes_vad_gate(self):
        """USB 마이크 일반 발화 RMS(300)가 VAD 프레임 게이트를 통과해야 한다"""
        from src.audio.recorder import AudioRecorder
        stt_config = {
            "vad_rms_threshold": 200, "min_rms_energy": 1200,
            "vad_aggressiveness": 2, "silence_threshold_ms": 800,
            "max_recording_seconds": 30,
        }
        audio_config = {"sample_rate": 16000, "channels": 1, "input_device": "default"}
        recorder = AudioRecorder(audio_config, stt_config)
        recorder._vad = None  # webrtcvad 없는 환경 대비
        frame = self._make_pcm(300)
        assert recorder._is_speech(frame) is True

    def test_silence_rms_50_blocked_by_vad_gate(self):
        """무음(RMS=50)은 VAD 게이트에서 차단되어야 한다"""
        from src.audio.recorder import AudioRecorder
        stt_config = {
            "vad_rms_threshold": 200, "min_rms_energy": 1200,
            "vad_aggressiveness": 2, "silence_threshold_ms": 800,
            "max_recording_seconds": 30,
        }
        audio_config = {"sample_rate": 16000, "channels": 1, "input_device": "default"}
        recorder = AudioRecorder(audio_config, stt_config)
        recorder._vad = None
        frame = self._make_pcm(50)
        assert recorder._is_speech(frame) is False

    def test_threshold_reads_vad_rms_threshold_not_min_rms_energy(self):
        """recorder가 vad_rms_threshold를 min_rms_energy와 독립적으로 읽는지 확인"""
        from src.audio.recorder import AudioRecorder
        stt_config = {
            "vad_rms_threshold": 150, "min_rms_energy": 1200,
            "vad_aggressiveness": 2, "silence_threshold_ms": 800,
            "max_recording_seconds": 30,
        }
        audio_config = {"sample_rate": 16000, "channels": 1, "input_device": "default"}
        recorder = AudioRecorder(audio_config, stt_config)
        assert recorder._speech_rms_threshold == 150  # min_rms_energy(1200) 아님
