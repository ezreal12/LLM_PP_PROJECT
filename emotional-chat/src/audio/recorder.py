"""오디오 녹음기 (VAD 기반)

USB 마이크에서 음성을 캡처하고, VAD로 발화 시작/종료를 감지한다.
발화 완료 시 WAV 바이트를 반환한다.
"""
import asyncio
import io
import logging
import wave
from collections import deque
from typing import Optional

import numpy as np
import sounddevice as sd

from src.audio.device_detector import detect_audio_devices

logger = logging.getLogger(__name__)

# VAD 프레임 크기 (30ms @ 16kHz = 480 샘플)
VAD_FRAME_SAMPLES = 480
VAD_FRAME_MS = 30


def _resolve_capture_rate(card_or_none, settings_rate: int) -> tuple[int, int]:
    """USB native rate ↔ settings target rate 결정.

    Returns:
        (native_rate_for_stream, target_rate_after_resample)

    정책:
        - card 또는 supported_capture_rates 비어있음 → 폴백 (settings, settings)
        - settings_rate ∈ supported → 그대로 (resample 불필요)
        - 그 외 → ≥ settings 중 최소값 우선 (down-sample 비용 최소).
                  ≥ settings 후보가 없으면 max(supported) 사용.
    """
    supported = getattr(card_or_none, "supported_capture_rates", ()) if card_or_none else ()
    if not supported:
        return (settings_rate, settings_rate)
    if settings_rate in supported:
        return (settings_rate, settings_rate)
    higher = [r for r in supported if r >= settings_rate]
    native = min(higher) if higher else max(supported)
    return (native, settings_rate)


def _resample_int16(data: np.ndarray, src: int, dst: int) -> np.ndarray:
    """numpy 선형 보간 기반 int16 리샘플링.

    외부 의존성(scipy/librosa) 없이 동작. 길이 = int(len(data) * dst/src).
    """
    if src == dst or len(data) == 0:
        return data.astype(np.int16, copy=False)
    factor = dst / src
    out_len = int(len(data) * factor)
    if out_len <= 0:
        return np.empty(0, dtype=np.int16)
    src_idx = np.linspace(0, len(data) - 1, out_len)
    out = np.interp(src_idx, np.arange(len(data)), data.astype(np.float32))
    return out.astype(np.int16)


def compute_audio_metrics(raw_pcm: bytes, sample_rate: int = 16000) -> dict:
    """PCM 16bit 오디오의 메트릭을 계산한다."""
    if not raw_pcm:
        return {"rms": 0.0, "peak": 0, "duration_ms": 0.0, "sample_count": 0}
    samples = np.frombuffer(raw_pcm, dtype=np.int16)
    rms = float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))
    peak = int(np.max(np.abs(samples)))
    duration_ms = len(samples) / sample_rate * 1000
    return {
        "rms": round(rms, 1),
        "peak": peak,
        "duration_ms": round(duration_ms, 1),
        "sample_count": len(samples),
    }


def is_above_rms_threshold(metrics: dict, threshold: float) -> bool:
    """RMS가 임계값 이상인지 판단."""
    return metrics["rms"] >= threshold


class AudioRecorder:
    """VAD 기반 오디오 녹음기

    Args:
        audio_config: {"sample_rate": int, "channels": int, "input_device": str}
        stt_config: {"vad_aggressiveness": int, "silence_threshold_ms": int,
                     "max_recording_seconds": int}
    """

    def __init__(self, audio_config: dict, stt_config: dict) -> None:
        self.sample_rate = audio_config.get("sample_rate", 16000)
        self.channels = audio_config.get("channels", 1)
        self._input_device = audio_config.get("input_device", "default")

        self._vad_aggressiveness = stt_config.get("vad_aggressiveness", 2)
        self._silence_threshold_ms = stt_config.get("silence_threshold_ms", 800)
        self._max_recording_sec = stt_config.get("max_recording_seconds", 30)
        self._speech_rms_threshold = stt_config.get("vad_rms_threshold", 200)

        self._is_recording = False
        self._stream: Optional[sd.InputStream] = None
        self._frames: list[bytes] = []
        self._vad = None
        # Native↔target rate adaptation 상태 (start()에서 결정)
        self._input_card = None  # AudioCard | None
        self._native_rate: int = self.sample_rate
        self._native_frame: int = VAD_FRAME_SAMPLES

        self._init_vad()
        logger.info(
            "AudioRecorder 설정: speech_rms_threshold=%d, vad_aggressiveness=%d, "
            "silence_threshold=%dms, max_recording=%ds",
            self._speech_rms_threshold, self._vad_aggressiveness,
            self._silence_threshold_ms, self._max_recording_sec,
        )

    def _init_vad(self) -> None:
        """VAD 초기화"""
        try:
            import webrtcvad

            self._vad = webrtcvad.Vad(self._vad_aggressiveness)
            logger.info("VAD 초기화 완료 (공격성: %d)", self._vad_aggressiveness)
        except ImportError:
            logger.warning("webrtcvad 미설치. VAD 없이 동작합니다.")
            self._vad = None

    @property
    def is_recording(self) -> bool:
        return self._is_recording

    def _frame_rms(self, frame: bytes) -> float:
        """프레임의 RMS 에너지를 계산한다."""
        samples = np.frombuffer(frame, dtype=np.int16)
        return float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))

    def _is_speech(self, frame: bytes) -> bool:
        """RMS + VAD 하이브리드 음성 판정.

        1차: 프레임 RMS가 임계값(_speech_rms_threshold) 미만이면 즉시 False.
        2차: RMS 통과 후 VAD로 최종 판정.
        이를 통해 배경 노이즈가 높은 마이크에서도 정확한 음성 감지가 가능하다.
        """
        frame_rms = self._frame_rms(frame)

        # 1차: RMS 에너지 필터
        if frame_rms < self._speech_rms_threshold:
            return False

        # 2차: VAD 판정 (VAD 없으면 RMS만으로 판정)
        if self._vad is None:
            return True
        try:
            return self._vad.is_speech(frame, self.sample_rate)
        except Exception as e:
            logger.error("VAD 판정 오류: %s", e)
            return frame_rms >= self._speech_rms_threshold

    def _resolve_input_device(self):
        """settings.json input_device 값을 sd.InputStream(device=...) 인자로 변환.

        | 값            | 결과                                            |
        |--------------|------------------------------------------------|
        | "default"    | None (ALSA default)                            |
        | "auto"       | detect_audio_devices().input_pa_index (int)    |
        |              |   없으면 None + ERROR 로그                       |
        | "2" 등 숫자   | int(2)                                         |
        | 그 외 문자열  | 그대로 (PortAudio 이름 매칭)                     |
        """
        v = self._input_device
        self._input_card = None  # 매 호출마다 초기화
        if v == "default":
            return None
        if v == "auto":
            try:
                sel = detect_audio_devices(config_input="auto", config_output="auto")
            except Exception as e:
                logger.error("USB 마이크 자동 감지 실패 (detector 예외): %s", e)
                return None
            for note in sel.notes:
                logger.info("%s", note)
            if sel.input_pa_index is None:
                logger.error(
                    "USB 마이크 auto-detect 실패 — 폴백 device=None (ALSA default 사용)."
                )
                return None
            self._input_card = sel.input_card
            logger.info(
                "USB 마이크 auto-detect 성공: PortAudio index=%d (card=%s)",
                sel.input_pa_index,
                sel.input_card.card_id if sel.input_card else "?",
            )
            return sel.input_pa_index
        if isinstance(v, str) and v.lstrip("-").isdigit():
            return int(v)
        return v

    def start(self) -> None:
        """녹음 시작 (마이크 스트림 오픈).

        USB native rate(예: 48000)와 settings target rate(16000) 불일치 시
        native rate로 InputStream을 열고 read_frame에서 target으로 리샘플한다.
        이는 PaErrorCode -9997 (Invalid sample rate) 회귀 방지를 위함.
        """
        if self._is_recording:
            return

        device = self._resolve_input_device()
        # capture rate 적응: detector가 알려준 supported_capture_rates 활용
        native, target = _resolve_capture_rate(self._input_card, self.sample_rate)
        self._native_rate = native
        # native frame = target_frame_samples * (native/target) (반올림)
        self._native_frame = (
            VAD_FRAME_SAMPLES if native == target
            else round(VAD_FRAME_SAMPLES * native / target)
        )
        logger.info(
            "[audio] capture rate: requested=%d native=%d resample=%s (factor=%.3f) blocksize=%d",
            target,
            native,
            "yes" if native != target else "no",
            (native / target) if target else 1.0,
            self._native_frame,
        )

        self._stream = sd.InputStream(
            samplerate=native,
            channels=self.channels,
            dtype="int16",
            device=device,
            blocksize=self._native_frame,
            latency=0.2,
        )
        self._stream.start()
        self._is_recording = True
        self._frames = []
        logger.info("녹음 시작 (sample_rate=%d, channels=%d, device=%s)", self.sample_rate, self.channels, self._input_device)

    def stop(self) -> None:
        """녹음 중지"""
        self._is_recording = False
        if self._stream is not None:
            try:
                self._stream.abort()
                self._stream.close()
            except Exception as e:
                logger.error("스트림 종료 오류: %s", e)
            self._stream = None
        logger.info("녹음 중지 (프레임 수: %d)", len(self._frames))

    def read_frame(self) -> Optional[bytes]:
        """마이크에서 1프레임 읽기 (blocking).

        native rate로 native_frame 만큼 읽고, 필요 시 target rate(=480 samples)로
        선형 보간 리샘플하여 항상 VAD_FRAME_SAMPLES * 2 bytes를 반환.
        """
        if self._stream is None:
            return None
        try:
            data, overflowed = self._stream.read(self._native_frame)
            if overflowed:
                logger.warning("오디오 버퍼 오버플로우")
            # InputStream 반환은 (frames, channels) 2D일 수 있음 → 1D mono로
            if hasattr(data, "ndim") and data.ndim > 1:
                data = data[:, 0]
            if self._native_rate != self.sample_rate:
                data = _resample_int16(data, self._native_rate, self.sample_rate)
                # 길이 보정: VAD_FRAME_SAMPLES 정확히 맞추기
                if len(data) < VAD_FRAME_SAMPLES:
                    pad = np.zeros(VAD_FRAME_SAMPLES - len(data), dtype=np.int16)
                    data = np.concatenate([data, pad])
                elif len(data) > VAD_FRAME_SAMPLES:
                    data = data[:VAD_FRAME_SAMPLES]
            return data.tobytes()
        except Exception as e:
            logger.error("프레임 읽기 오류: %s", e)
            return None

    def read_frame_and_detect(self) -> Optional[tuple[bytes, bool]]:
        """read_frame + _is_speech를 executor 스레드에서 한 번에 수행.

        이벤트 루프 지연으로 인한 오디오 버퍼 오버플로우를 줄이기 위해
        read와 VAD 판정을 동일한 blocking call 안에 묶는다.

        Returns:
            (frame_bytes, is_speech) 튜플, 또는 스트림 없으면 None
        """
        frame = self.read_frame()
        if frame is None:
            return None
        return frame, self._is_speech(frame)

    def add_frame(self, frame: bytes) -> None:
        """프레임을 녹음 버퍼에 추가"""
        self._frames.append(frame)

    def get_frames(self) -> list[bytes]:
        """현재까지 녹음된 프레임 반환"""
        return list(self._frames)

    def clear_frames(self) -> None:
        """녹음 버퍼 초기화"""
        self._frames = []

    def frames_to_wav(self, frames: list[bytes]) -> bytes:
        """프레임 리스트를 WAV 바이트로 변환"""
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(self.channels)
            wf.setsampwidth(2)  # 16bit = 2bytes
            wf.setframerate(self.sample_rate)
            for frame in frames:
                wf.writeframes(frame)
        return buf.getvalue()

    def get_max_frames(self) -> int:
        """최대 녹음 프레임 수 계산"""
        frames_per_sec = self.sample_rate / VAD_FRAME_SAMPLES
        return int(self._max_recording_sec * frames_per_sec)

    def get_silence_frames_threshold(self) -> int:
        """침묵 판정 프레임 수 계산"""
        frames_per_sec = self.sample_rate / VAD_FRAME_SAMPLES
        return int(self._silence_threshold_ms / 1000.0 * frames_per_sec)

    async def record_until_silence(self) -> Optional[bytes]:
        """VAD 기반으로 발화가 끝날 때까지 녹음하여 WAV bytes 반환

        Returns:
            WAV 형식 오디오 바이트, 발화 감지 실패 시 None
        """
        self.start()
        self.clear_frames()
        logger.info("=== record_until_silence 시작 (sample_rate=%d, max_sec=%d, silence_threshold=%dms) ===", self.sample_rate, self._max_recording_sec, self._silence_threshold_ms)

        silence_count = 0
        speech_detected = False
        speech_frame_count = 0
        silence_threshold = self.get_silence_frames_threshold()
        max_frames = self.get_max_frames()
        total_frames = 0

        try:
            loop = asyncio.get_running_loop()
            while total_frames < max_frames:
                result = await loop.run_in_executor(None, self.read_frame_and_detect)
                if result is None:
                    break
                frame, is_speech = result
                if is_speech:
                    if not speech_detected:
                        logger.info("음성 감지 시작 (frame=%d)", total_frames)
                    speech_detected = True
                    speech_frame_count += 1
                    silence_count = 0
                    self.add_frame(frame)
                elif speech_detected:
                    silence_count += 1
                    self.add_frame(frame)
                    if silence_count >= silence_threshold:
                        logger.info("침묵 감지 — 녹음 종료 (silence_frames=%d/%d)", silence_count, silence_threshold)
                        break
                total_frames += 1

            if total_frames >= max_frames:
                logger.warning("최대 녹음 시간 초과 (%ds)", self._max_recording_sec)

            frames = self.get_frames()
            if not frames or not speech_detected:
                logger.info("발화 감지 실패 (total_frames=%d, speech_detected=%s)", total_frames, speech_detected)
                return None

            raw_pcm = b"".join(frames)
            metrics = compute_audio_metrics(raw_pcm, self.sample_rate)
            vad_ratio = speech_frame_count / max(len(frames), 1) * 100
            self._last_metrics = metrics
            self._last_vad_ratio = vad_ratio

            logger.info(
                "녹음 완료: frames=%d, duration=%.1fms, RMS=%.1f, peak=%d, VAD_speech_ratio=%.1f%%",
                len(frames),
                metrics["duration_ms"],
                metrics["rms"],
                metrics["peak"],
                vad_ratio,
            )

            wav_bytes = self.frames_to_wav(frames)
            return wav_bytes

        finally:
            self.stop()
