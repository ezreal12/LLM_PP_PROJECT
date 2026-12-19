"""원격 오디오 버퍼

안드로이드 앱에서 블루투스로 수신한 Base64 PCM 청크를
축적하여 WAV 바이트로 변환한다.
"""
import base64
import io
import logging
import wave

import numpy as np

logger = logging.getLogger(__name__)


class RemoteAudioBuffer:
    """원격 오디오 PCM 버퍼

    Args:
        sample_rate: 샘플레이트 (기본 16000)
        channels: 채널 수 (기본 1)
        max_duration_sec: 최대 버퍼 길이 (기본 30초)
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        channels: int = 1,
        max_duration_sec: int = 30,
    ) -> None:
        self.sample_rate = sample_rate
        self.channels = channels
        self._max_bytes = sample_rate * channels * 2 * max_duration_sec  # 16bit=2bytes
        self._buffer = bytearray()
        self._chunk_count = 0

    def add_chunk_base64(self, b64_data: str) -> bool:
        """Base64 인코딩된 PCM 청크를 버퍼에 추가

        Args:
            b64_data: Base64 인코딩된 PCM 16bit 데이터

        Returns:
            True: 성공, False: 실패 (디코딩 오류 또는 최대 길이 초과)
        """
        try:
            pcm = base64.b64decode(b64_data)
        except Exception as e:
            logger.warning("Base64 디코딩 실패: %s", e)
            return False

        if len(self._buffer) + len(pcm) > self._max_bytes:
            logger.warning(
                "원격 오디오 버퍼 최대 길이 초과: %d + %d > %d",
                len(self._buffer), len(pcm), self._max_bytes,
            )
            return False

        self._buffer.extend(pcm)
        self._chunk_count += 1
        return True

    def to_wav_bytes(self) -> bytes | None:
        """축적된 PCM을 WAV 바이트로 변환

        Returns:
            WAV 형식 바이트, 버퍼가 비어있으면 None
        """
        if not self._buffer:
            return None

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(self.channels)
            wf.setsampwidth(2)  # 16bit
            wf.setframerate(self.sample_rate)
            wf.writeframes(bytes(self._buffer))
        return buf.getvalue()

    def get_duration_ms(self) -> float:
        """현재 버퍼의 오디오 길이 (밀리초)"""
        sample_count = len(self._buffer) // (2 * self.channels)  # 16bit=2bytes
        return sample_count / self.sample_rate * 1000

    def get_metrics(self) -> dict:
        """현재 버퍼의 오디오 메트릭 계산"""
        if not self._buffer:
            return {"rms": 0.0, "peak": 0, "duration_ms": 0.0, "chunk_count": 0}
        samples = np.frombuffer(bytes(self._buffer), dtype=np.int16)
        rms = float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))
        peak = int(np.max(np.abs(samples)))
        return {
            "rms": round(rms, 1),
            "peak": peak,
            "duration_ms": round(self.get_duration_ms(), 1),
            "chunk_count": self._chunk_count,
        }

    def clear(self) -> None:
        """버퍼 초기화"""
        self._buffer.clear()
        self._chunk_count = 0
