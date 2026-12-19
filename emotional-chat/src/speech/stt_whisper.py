"""OpenAI Whisper STT (Speech-to-Text)

음성 WAV 데이터를 OpenAI Whisper API로 전송하여 텍스트로 변환한다.
"""
import asyncio
import io
import logging
import time
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from src.billing import CostTracker

logger = logging.getLogger(__name__)


def is_hallucination(text: str, blacklist: list[str]) -> bool:
    """텍스트가 할루시네이션인지 판별. 빈 텍스트이거나 블랙리스트 패턴 포함 시 True."""
    if not text or not text.strip():
        return True
    for pattern in blacklist:
        if pattern in text:
            return True
    return False


def is_no_speech(no_speech_prob: float, threshold: float) -> bool:
    """no_speech_prob이 임계값을 초과하면 True."""
    return no_speech_prob > threshold


class WhisperSTT:
    """OpenAI Whisper API 기반 STT

    Args:
        api_config: {"whisper": "API_KEY"}
        stt_config: {"language": "ko"}
    """

    def __init__(
        self,
        api_config: dict,
        stt_config: dict,
        cost_tracker: Optional["CostTracker"] = None,
    ) -> None:
        api_key = api_config.get("openai", "")
        if not api_key:
            raise ValueError("OpenAI API 키가 설정되지 않았습니다")

        self.language = stt_config.get("language", "ko")
        self.model = stt_config.get("model", "whisper-1")
        self._api_key = api_key
        self._no_speech_prob_threshold = stt_config.get("no_speech_prob_threshold", 0.6)
        self._hallucination_blacklist = stt_config.get("hallucination_blacklist", [])
        self._min_rms_energy = stt_config.get("min_rms_energy", 300)
        self._min_audio_duration_ms = stt_config.get("min_audio_duration_ms", 500)
        self._cost_tracker = cost_tracker

        import openai

        self._client = openai.OpenAI(api_key=api_key)
        logger.info(
            "[stt] init 완료 language=%s model=%s no_speech_threshold=%.2f "
            "min_rms=%d blacklist_patterns=%d",
            self.language, self.model,
            self._no_speech_prob_threshold, self._min_rms_energy,
            len(self._hallucination_blacklist),
        )

    async def transcribe(self, wav_bytes: bytes, audio_metrics: dict = None) -> Optional[str]:
        """WAV 바이트를 텍스트로 변환

        Args:
            wav_bytes: WAV 형식의 오디오 바이트
            audio_metrics: 오디오 메트릭 {"rms": float, "duration_ms": float} (선택)

        Returns:
            변환된 텍스트 또는 None (실패 시)
        """
        wav_size = len(wav_bytes) if wav_bytes else 0
        if not wav_bytes:
            logger.warning("[stt] transcribe 스킵: 빈 오디오 데이터 wav_size=0")
            return None

        # 사전 필터: RMS 에너지 + 최소 녹음 시간
        if audio_metrics:
            if audio_metrics.get("rms", 0) < self._min_rms_energy:
                logger.info(
                    "[stt] transcribe 스킵: rms 에너지 부족 wav_size=%d rms=%.1f min_rms=%d",
                    wav_size, audio_metrics["rms"], self._min_rms_energy,
                )
                return None
            if audio_metrics.get("duration_ms", 0) < self._min_audio_duration_ms:
                logger.info(
                    "[stt] transcribe 스킵: 녹음 시간 부족 wav_size=%d duration_ms=%.1f min_duration_ms=%d",
                    wav_size, audio_metrics["duration_ms"], self._min_audio_duration_ms,
                )
                return None

        rms_val = audio_metrics.get("rms") if audio_metrics else None
        duration_ms_val = audio_metrics.get("duration_ms") if audio_metrics else None
        logger.info(
            "[stt] transcribe 시작 wav_size=%d lang=%s model=%s rms=%s duration_ms=%s",
            wav_size, self.language, self.model,
            f"{rms_val:.1f}" if isinstance(rms_val, (int, float)) else "unknown",
            f"{duration_ms_val:.1f}" if isinstance(duration_ms_val, (int, float)) else "unknown",
        )

        t0 = time.time()
        try:
            loop = asyncio.get_running_loop()
            result_tuple = await loop.run_in_executor(
                None, self._transcribe_sync, wav_bytes
            )
            # result_tuple = (text or None, duration_sec or None)
            text_result, duration_sec = result_tuple
            duration_ms = int((time.time() - t0) * 1000)
            # 비용 기록 — API 호출이 실제 일어났으면 항상 (필터로 None 반환돼도) 기록
            if duration_sec is not None:
                await self._record_cost(duration_sec)
            text_length = len(text_result) if text_result else 0
            logger.info(
                "[stt] transcribe 완료 wav_size=%d text_length=%d duration_ms=%d",
                wav_size, text_length, duration_ms,
            )
            return text_result
        except Exception as e:
            duration_ms = int((time.time() - t0) * 1000)
            logger.error(
                "[stt] transcribe 실패: %s: %s wav_size=%d duration_ms=%d",
                type(e).__name__, e, wav_size, duration_ms,
            )
            return None

    async def _record_cost(self, duration_sec: float) -> None:
        """Whisper STT 호출 비용 기록 — API 호출당 듀레이션을 가격표에 통과.

        cost_tracker 미주입 시 즉시 반환. 모든 예외 흡수.
        """
        if self._cost_tracker is None:
            return
        try:
            await self._cost_tracker.record_stt(
                model=self.model, duration_sec=float(duration_sec)
            )
        except Exception as e:
            logger.warning("[stt] 비용 기록 실패 (무시): %s: %s", type(e).__name__, e)

    def _transcribe_sync(
        self, wav_bytes: bytes
    ) -> tuple[Optional[str], Optional[float]]:
        """동기 방식 Whisper API 호출 (스레드에서 실행).

        Returns:
            (text, duration_sec)
              - text: 정상 추출된 텍스트 또는 None (필터 통과 못 함)
              - duration_sec: API가 반환한 오디오 길이 (초). 응답에 없으면 None.
            duration은 API 호출이 실제 일어났을 때만 not-None — 비용 기록 트리거.
        """
        wav_size = len(wav_bytes)
        logger.info(
            "[stt] api 호출 시작 wav_size=%d model=%s lang=%s",
            wav_size, self.model, self.language,
        )
        audio_file = io.BytesIO(wav_bytes)
        audio_file.name = "recording.wav"

        t0 = time.time()
        response = self._client.audio.transcriptions.create(
            model=self.model,
            file=audio_file,
            language=self.language,
            response_format="verbose_json",
        )

        # 듀레이션 추출 — verbose_json 응답에 .duration 필드 있음.
        # 없으면 segments[-1].end로 폴백.
        duration_sec: Optional[float] = None
        try:
            duration_attr = getattr(response, "duration", None)
            if duration_attr is not None:
                duration_sec = float(duration_attr)
        except (TypeError, ValueError):
            duration_sec = None

        # 필터 1: no_speech_prob
        segments = getattr(response, "segments", []) or []
        latency_ms = int((time.time() - t0) * 1000)
        logger.info(
            "[stt] api 응답 latency_ms=%d segments=%d wav_size=%d",
            latency_ms, len(segments), wav_size,
        )

        if duration_sec is None and segments:
            try:
                last_seg = segments[-1]
                end_val = (
                    last_seg.get("end")
                    if isinstance(last_seg, dict)
                    else getattr(last_seg, "end", None)
                )
                if end_val is not None:
                    duration_sec = float(end_val)
            except (TypeError, ValueError, AttributeError):
                duration_sec = None
        if segments:
            avg_no_speech = sum(
                s.get("no_speech_prob", 0) if isinstance(s, dict) else getattr(s, "no_speech_prob", 0)
                for s in segments
            ) / len(segments)
            if is_no_speech(avg_no_speech, self._no_speech_prob_threshold):
                logger.info(
                    "[stt] transcribe 스킵: no_speech_prob 초과 avg=%.3f threshold=%.2f segments=%d",
                    avg_no_speech, self._no_speech_prob_threshold, len(segments),
                )
                return (None, duration_sec)
            logger.debug("[stt] no_speech_prob ok avg=%.3f segments=%d", avg_no_speech, len(segments))

        # 텍스트 추출
        text = getattr(response, "text", "").strip()
        if not text:
            logger.info("[stt] transcribe 스킵: 빈 텍스트 결과")
            return (None, duration_sec)

        # 필터 2: 블랙리스트
        if is_hallucination(text, self._hallucination_blacklist):
            logger.warning(
                "[stt] transcribe 스킵: 할루시네이션 감지 text_length=%d preview='%s'",
                len(text), text[:80],
            )
            return (None, duration_sec)

        logger.info(
            "[stt] api 결과 text_length=%d preview='%s'",
            len(text), text[:80],
        )
        return (text, duration_sec)
