"""Supertone Play TTS (Text-to-Speech)

텍스트를 Supertone Play API로 전송하여 음성 오디오로 변환한다.
감정 스타일 및 음성 설정을 지원한다.
"""
import logging
import time
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

SUPERTONE_API_URL = "https://api.supertone.ai/v1/text-to-speech"

# emotion -> Supertone style 매핑
EMOTION_TO_STYLE = {
    "neutral": "neutral",
    "happy": "happy",
    "sad": "sad",
    "angry": "angry",
    "surprised": "surprised",
    "worried": "sad",  # worried는 sad에 가까운 스타일 사용
}


class SupertoneTTS:
    """Supertone Play API 기반 TTS

    Args:
        api_config: {"supertone": "API_KEY"}
        tts_config: {"voice_id": str, "model": str, "default_style": str,
                     "pitch_shift": int, "pitch_variance": float, "speed": float}
        language: TTS 언어 코드 (기본값 "ko"). STT config의 language 설정을 사용한다.
    """

    def __init__(self, api_config: dict, tts_config: dict, language: str = "ko") -> None:
        api_key = api_config.get("supertone", "")
        if not api_key:
            raise ValueError("Supertone API 키가 설정되지 않았습니다")

        self._api_key = api_key
        self.voice_id = tts_config.get("voice_id", "")
        self._model = tts_config.get("model", "sona_speech_2")
        self._default_style = tts_config.get("default_style", "neutral")
        self._pitch_shift = tts_config.get("pitch_shift", 0)
        self._pitch_variance = tts_config.get("pitch_variance", 1.0)
        self._speed = tts_config.get("speed", 1.0)
        self._language = language or "ko"

        logger.info(
            "[tts-supertone] init 완료 voice_id=%s model=%s language=%s",
            self.voice_id,
            self._model,
            self._language,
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
            emotion: 감정 스타일 (neutral, happy, sad, angry, surprised, worried)
            voice_settings: 음성 설정 오버라이드 {"pitch_variance": float, "speed": float}

        Returns:
            오디오 바이트 또는 None (실패 시)
        """
        if not text or not text.strip():
            return None

        style = EMOTION_TO_STYLE.get(emotion, self._default_style)
        pitch_variance = self._pitch_variance
        speed = self._speed

        if voice_settings:
            pitch_variance = voice_settings.get("pitch_variance", pitch_variance)
            speed = voice_settings.get("speed", speed)

        url = f"{SUPERTONE_API_URL}/{self.voice_id}"
        headers = {
            "x-sup-api-key": self._api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "text": text,
            "language": self._language,
            "style": style,
            "model": self._model,
            "voice_settings": {
                "pitch_shift": self._pitch_shift,
                "pitch_variance": pitch_variance,
                "speed": speed,
            },
        }

        text_length = len(text)
        logger.info(
            "[tts-supertone] synthesize 시작 text_length=%d emotion=%s style=%s "
            "voice_id=%s model=%s speed=%.2f",
            text_length, emotion, style, self.voice_id, self._model, speed,
        )

        t_synth = time.time()
        try:
            logger.info(
                "[tts-supertone] api 호출 시작 text_length=%d style=%s voice_id=%s",
                text_length, style, self.voice_id,
            )
            t_api = time.time()
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(url, json=payload, headers=headers)
            api_latency_ms = int((time.time() - t_api) * 1000)

            if response.status_code == 200:
                wav_size = len(response.content)
                duration_ms = int((time.time() - t_synth) * 1000)
                logger.info(
                    "[tts-supertone] api 응답 status=%d latency_ms=%d wav_size=%d",
                    response.status_code, api_latency_ms, wav_size,
                )
                logger.info(
                    "[tts-supertone] synthesize 완료 text_length=%d wav_size=%d duration_ms=%d",
                    text_length, wav_size, duration_ms,
                )
                return response.content
            else:
                duration_ms = int((time.time() - t_synth) * 1000)
                logger.error(
                    "[tts-supertone] synthesize 실패: api status=%d body='%s' "
                    "text_length=%d latency_ms=%d duration_ms=%d",
                    response.status_code, response.text[:200],
                    text_length, api_latency_ms, duration_ms,
                )
                return None

        except Exception as e:
            duration_ms = int((time.time() - t_synth) * 1000)
            logger.error(
                "[tts-supertone] synthesize 실패: %s: %s text_length=%d duration_ms=%d",
                type(e).__name__, e, text_length, duration_ms,
            )
            return None

    def split_text(self, text: str, max_chars: int = 300) -> list[str]:
        """긴 텍스트를 문장 단위로 분할

        Args:
            text: 분할할 텍스트
            max_chars: 최대 문자 수 (기본 300)

        Returns:
            분할된 텍스트 리스트
        """
        if len(text) <= max_chars:
            return [text]

        # 문장 구분자로 분할
        sentences = []
        current = ""
        for char in text:
            current += char
            if char in (".", "!", "?", "~") and len(current) > 0:
                sentences.append(current.strip())
                current = ""
        if current.strip():
            sentences.append(current.strip())

        # max_chars 이하로 청크 결합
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
