"""Google Gemini TTS (Text-to-Speech)

텍스트를 Gemini 2.5 Flash TTS API로 전송하여 음성 오디오로 변환한다.
자연어 프롬프트 기반 감정 제어를 지원한다.
"""
import io
import logging
import time
import wave
from typing import TYPE_CHECKING, Optional

from google import genai
from google.genai import types

if TYPE_CHECKING:
    from src.billing import CostTracker

logger = logging.getLogger(__name__)

EMOTION_TO_INSTRUCTION = {
    "neutral": "",
    "happy": "밝고 즐거운 톤으로",
    "sad": "슬프고 차분한 톤으로",
    "angry": "단호하고 강한 톤으로",
    "surprised": "놀란 듯 높은 톤으로",
    "worried": "걱정스럽고 조심스러운 톤으로",
}


class GeminiTTS:
    """Google Gemini API 기반 TTS

    Args:
        api_config: {"gemini": "API_KEY"}
        tts_config: {"model": str, "voice_name": str, "default_style": str, "speed": float}
        language: TTS 언어 코드 (기본값 "ko")
    """

    def __init__(
        self,
        api_config: dict,
        tts_config: dict,
        language: str = "ko",
        cost_tracker: Optional["CostTracker"] = None,
    ) -> None:
        api_key = api_config.get("gemini", "")
        if not api_key:
            raise ValueError("Gemini API 키가 설정되지 않았습니다")

        self._client = genai.Client(api_key=api_key)
        self._model = tts_config.get("model", "gemini-2.5-flash-preview-tts")
        self._voice_name = tts_config.get("voice_name", "Aoede")
        self._default_style = tts_config.get("default_style", "neutral")
        self._speed = tts_config.get("speed", 1.0)
        self._language = language or "ko"
        self._cost_tracker = cost_tracker

        logger.info(
            "[tts-gemini] init 완료 model=%s voice=%s language=%s",
            self._model, self._voice_name, self._language,
        )

    async def synthesize(
        self,
        text: str,
        emotion: str = "neutral",
        voice_settings: Optional[dict] = None,
    ) -> Optional[bytes]:
        """텍스트를 음성 오디오로 변환

        Args:
            text: 변환할 텍스트
            emotion: 감정 스타일
            voice_settings: 음성 설정 오버라이드 (호환성 유지)

        Returns:
            WAV 형식 오디오 바이트 또는 None (실패 시)
        """
        if not text or not text.strip():
            return None

        text_length = len(text)
        logger.info(
            "[tts-gemini] synthesize 시작 text_length=%d emotion=%s voice=%s model=%s",
            text_length, emotion, self._voice_name, self._model,
        )

        instruction = EMOTION_TO_INSTRUCTION.get(emotion, "")
        if instruction:
            prompt = f"{instruction} 다음을 말하세요: {text}"
            logger.debug("[tts-gemini] 감정 명령어 적용 instruction='%s'", instruction[:50])
        else:
            prompt = text

        t_synth = time.time()
        try:
            logger.info(
                "[tts-gemini] api 호출 시작 text_length=%d emotion=%s voice=%s",
                text_length, emotion, self._voice_name,
            )

            t_api = time.time()
            response = self._client.models.generate_content(
                model=self._model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=types.SpeechConfig(
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(
                                voice_name=self._voice_name,
                            )
                        )
                    ),
                ),
            )
            api_latency_ms = int((time.time() - t_api) * 1000)

            data = response.candidates[0].content.parts[0].inline_data
            if not data or not data.data:
                duration_ms = int((time.time() - t_synth) * 1000)
                logger.error(
                    "[tts-gemini] synthesize 실패: 응답에 오디오 데이터 없음 "
                    "text_length=%d duration_ms=%d",
                    text_length, duration_ms,
                )
                return None

            pcm_size = len(data.data)
            logger.info(
                "[tts-gemini] api 응답 latency_ms=%d pcm_size=%d",
                api_latency_ms, pcm_size,
            )
            wav_bytes = self._pcm_to_wav(data.data, sample_rate=24000)
            duration_ms = int((time.time() - t_synth) * 1000)
            logger.info(
                "[tts-gemini] synthesize 완료 text_length=%d wav_size=%d duration_ms=%d",
                text_length, len(wav_bytes), duration_ms,
            )

            # 비용 기록 — usage_metadata 추출 후 가격표 곱셈은 CostTracker가 담당
            await self._record_cost(response)

            return wav_bytes

        except Exception as e:
            duration_ms = int((time.time() - t_synth) * 1000)
            logger.error(
                "[tts-gemini] synthesize 실패: %s: %s text_length=%d duration_ms=%d",
                type(e).__name__, e, text_length, duration_ms,
            )
            return None

    async def _record_cost(self, response) -> None:
        """Gemini TTS 응답 ``usage_metadata`` 에서 input/output 토큰 추출 후 기록.

        cost_tracker 미주입 또는 임의 예외 → 무음 무시 (로그만).
        Gemini 응답 객체 구조:
          response.usage_metadata.prompt_token_count    -> 텍스트 입력 토큰
          response.usage_metadata.candidates_token_count -> 오디오 출력 토큰
        """
        if self._cost_tracker is None:
            return
        try:
            meta = getattr(response, "usage_metadata", None)
            input_tokens = 0
            output_tokens = 0
            if meta is not None:
                input_tokens = int(getattr(meta, "prompt_token_count", 0) or 0)
                output_tokens = int(
                    getattr(meta, "candidates_token_count", 0) or 0
                )
            await self._cost_tracker.record_tts(
                model=self._model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )
        except Exception as e:
            logger.warning("[tts-gemini] 비용 기록 실패 (무시): %s: %s", type(e).__name__, e)

    def _pcm_to_wav(self, pcm_data: bytes, sample_rate: int = 24000) -> bytes:
        """raw PCM 데이터를 WAV 형식으로 변환"""
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm_data)
        return buf.getvalue()

    def split_text(self, text: str, max_chars: int = 300) -> list[str]:
        """긴 텍스트를 문장 단위로 분할"""
        if len(text) <= max_chars:
            return [text]

        sentences = []
        current = ""
        for char in text:
            current += char
            if char in (".", "!", "?", "~") and len(current) > 0:
                sentences.append(current.strip())
                current = ""
        if current.strip():
            sentences.append(current.strip())

        chunks = []
        current_chunk = ""
        for sentence in sentences:
            if len(current_chunk) + len(sentence) + 1 <= max_chars:
                current_chunk += (" " if current_chunk else "") + sentence
            else:
                if current_chunk:
                    chunks.append(current_chunk)
                current_chunk = sentence
        if current_chunk:
            chunks.append(current_chunk)

        return chunks if chunks else [text[:max_chars]]
