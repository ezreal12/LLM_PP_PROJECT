"""LLM 응답 파서

LLM이 반환한 텍스트를 파싱하여 text, emotion, voice_settings를 추출한다.
JSON 형식이 아닌 경우에도 안전하게 처리한다.
"""
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)

VALID_EMOTIONS = {"neutral", "happy", "sad", "angry", "surprised", "worried"}
DEFAULT_VOICE_SETTINGS = {"pitch_variance": 1.0, "speed": 1.0}


@dataclass
class LLMResponse:
    """LLM 응답 데이터"""

    text: str
    emotion: str = "neutral"
    user_emotion: str = "neutral"
    voice_settings: dict = field(default_factory=lambda: DEFAULT_VOICE_SETTINGS.copy())

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "emotion": self.emotion,
            "user_emotion": self.user_emotion,
            "voice_settings": self.voice_settings,
        }


class ResponseParser:
    """LLM 응답 파서"""

    def parse(self, raw: str) -> LLMResponse:
        """LLM 응답 텍스트를 파싱

        Args:
            raw: LLM이 반환한 원본 텍스트

        Returns:
            LLMResponse 객체
        """
        if not raw:
            return LLMResponse(text="", emotion="neutral")

        # 마크다운 코드 블록 내 JSON 추출 시도
        json_str = self._extract_json(raw)
        if json_str:
            try:
                data = json.loads(json_str)
                return self._from_dict(data)
            except json.JSONDecodeError:
                pass

        # **{...}** 마크다운 볼드 래핑 제거 후 JSON 파싱 시도
        stripped = self._strip_markdown_bold(raw)
        if stripped != raw:
            try:
                data = json.loads(stripped)
                return self._from_dict(data)
            except json.JSONDecodeError:
                pass

        # 직접 JSON 파싱 시도
        try:
            data = json.loads(raw)
            return self._from_dict(data)
        except json.JSONDecodeError:
            pass

        # JSON이 아닌 경우 일반 텍스트로 처리
        logger.debug("JSON 파싱 실패, 일반 텍스트로 처리: %s", raw[:50])
        return LLMResponse(text=raw, emotion="neutral")

    def _strip_markdown_bold(self, text: str) -> str:
        """마크다운 볼드(**...**) 래핑 제거"""
        text = text.strip()
        if text.startswith("**") and text.endswith("**"):
            return text[2:-2].strip()
        return text

    def _extract_json(self, text: str) -> Optional[str]:
        """마크다운 코드 블록에서 JSON 추출"""
        pattern = r"```(?:json)?\s*\n?(.*?)\n?```"
        match = re.search(pattern, text, re.DOTALL)
        if match:
            return match.group(1).strip()
        return None

    def _from_dict(self, data: dict) -> LLMResponse:
        """dict에서 LLMResponse 생성"""
        text = data.get("text", "")
        emotion = data.get("emotion", "neutral")
        if emotion not in VALID_EMOTIONS:
            logger.warning("유효하지 않은 emotion: %s -> neutral", emotion)
            emotion = "neutral"

        # 사용자 감정 파싱 (동일한 VALID_EMOTIONS 검증)
        user_emotion = data.get("user_emotion", "neutral")
        if user_emotion not in VALID_EMOTIONS:
            logger.warning("유효하지 않은 user_emotion: %s -> neutral", user_emotion)
            user_emotion = "neutral"

        voice_settings = data.get("voice_settings", DEFAULT_VOICE_SETTINGS.copy())
        if not isinstance(voice_settings, dict):
            voice_settings = DEFAULT_VOICE_SETTINGS.copy()

        return LLMResponse(
            text=text,
            emotion=emotion,
            user_emotion=user_emotion,
            voice_settings=voice_settings,
        )
