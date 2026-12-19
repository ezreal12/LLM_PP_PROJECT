"""설정 파일 관리 (ConfigManager)

JSON 기반 설정 파일들을 로드/저장/업데이트한다.
settings.json, character.json, persona.json, user_profile.json
"""
import json
import logging
import os
from copy import deepcopy
from typing import Any, Optional

logger = logging.getLogger(__name__)

DEFAULT_SETTINGS = {
    "version": 1,
    "network": {"wifi_ssid": "", "wifi_password": ""},
    "api_keys": {"openrouter": "", "openai": "", "gemini": ""},
    "llm": {
        "model": "openai/gpt-5-mini",
        "temperature": 0.8,
        "max_tokens": 65536,
    },
    "stt": {
        "language": "ko",
        "vad_aggressiveness": 2,
        "silence_threshold_ms": 800,
        "max_recording_seconds": 30,
        "model": "whisper-1",
        "min_rms_energy": 1200,
        "no_speech_prob_threshold": 0.6,
        "hallucination_blacklist": [
            "시청해주셔서 감사합니다",
            "구독과 좋아요 부탁드립니다",
            "다음 영상에서 만나요",
            "좋아요와 구독 부탁드립니다",
            "영상이 도움이 되셨다면",
            "채널에 가입해 주세요",
            "감사합니다",
            "MBC 뉴스",
            "KBS 뉴스",
            "SBS 뉴스",
            "자막 제공",
            "한국어 자막",
        ],
        "min_audio_duration_ms": 500,
    },
    "tts": {
        "model": "gemini-2.5-flash-preview-tts",
        "voice_name": "Aoede",
        "default_style": "neutral",
        "speed": 1.0,
    },
    "character": {"name": "", "user_nickname": ""},
    "conversation": {
        "context_window_size": 20,
        "memory_extraction_interval": 5,
        "evolution_interval": 10,
        "silence_timeout_seconds": 60,
        "proactive_talk_min_delay": 30,
        "proactive_talk_max_delay": 120,
        "proactive_talk_enabled": True,
    },
    "audio": {
        "input_device": "auto",
        "output_device": "default",
        "sample_rate": 16000,
        "channels": 1,
        "mic_enabled": False,
        "volume": 80,           # ALSA 시스템 볼륨 (0~100%)
        "chime_volume": 0.2,    # 알림음 상대 볼륨 (0.0~1.0)
    },
    "bluetooth": {"device_name": "EmotionalChat", "auto_accept": True},
    "memory_llm": {
        "temperature": 0.3,
        "max_tokens": 1500,
    },
}

DEFAULT_CHARACTER = {
    "version": 1,
    "name": "",
    "traits": {
        "warmth": 0.5, "energy": 0.5, "humor": 0.5,
        "empathy": 0.5, "curiosity": 0.5, "assertiveness": 0.5,
    },
    "speech_style": {"formality": 0.5, "emotionality": 0.5},
    "interests": [],
    "quirks": [],
    "evolution_log": [],
}

DEFAULT_PERSONA = {
    "version": 1,
    "identity": "",
    "background": "",
    "relationship_with_user": "",
    "emotional_baseline": "neutral",
    "vocabulary_preferences": [],
    "topics_of_interest": [],
    "avoidance_topics": [],
    "catchphrases": [],
    "evolution_log": [],
}

DEFAULT_USER_PROFILE = {
    "version": 1,
    "nickname": "",
    "known_facts": [],
    "preferences": {},
    "last_interaction": None,
}

# BT setting key -> (section, key) 매핑
BT_KEY_MAP = {
    # API 키
    "openrouter_api_key": ("api_keys", "openrouter"),
    "openai_api_key": ("api_keys", "openai"),
    "gemini_api_key": ("api_keys", "gemini"),
    # LLM
    "llm_model": ("llm", "model"),
    "llm_temperature": ("llm", "temperature"),
    "llm_max_tokens": ("llm", "max_tokens"),
    # 캐릭터
    "character_name": ("character", "name"),
    "user_nickname": ("character", "user_nickname"),
    # TTS
    "tts_voice_name": ("tts", "voice_name"),
    "tts_model": ("tts", "model"),
    "tts_default_style": ("tts", "default_style"),
    "tts_speed": ("tts", "speed"),
    # STT
    "stt_language": ("stt", "language"),
    "stt_vad_aggressiveness": ("stt", "vad_aggressiveness"),
    "stt_silence_threshold_ms": ("stt", "silence_threshold_ms"),
    "stt_max_recording_seconds": ("stt", "max_recording_seconds"),
    "whisper_model": ("stt", "model"),
    "stt_min_rms_energy": ("stt", "min_rms_energy"),
    "stt_no_speech_prob_threshold": ("stt", "no_speech_prob_threshold"),
    "stt_min_audio_duration_ms": ("stt", "min_audio_duration_ms"),
    # 오디오
    "mic_enabled": ("audio", "mic_enabled"),
    "volume": ("audio", "volume"),
    "chime_volume": ("audio", "chime_volume"),
    # 대화
    "silence_timeout": ("conversation", "silence_timeout_seconds"),
    "proactive_talk_enabled": ("conversation", "proactive_talk_enabled"),
    "proactive_talk_min_delay": ("conversation", "proactive_talk_min_delay"),
    "proactive_talk_max_delay": ("conversation", "proactive_talk_max_delay"),
    "context_window_size": ("conversation", "context_window_size"),
    "memory_extraction_interval": ("conversation", "memory_extraction_interval"),
    "evolution_interval": ("conversation", "evolution_interval"),
    # 네트워크 (wifi 정보 포함)
    "wifi_ssid": ("network", "wifi_ssid"),
    "wifi_password": ("network", "wifi_password"),
}

# 타입 변환 매핑
_FLOAT_KEYS = {"tts_speed", "llm_temperature", "stt_no_speech_prob_threshold", "chime_volume"}
_INT_KEYS = {
    "volume", "silence_timeout", "llm_max_tokens",
    "stt_vad_aggressiveness", "stt_silence_threshold_ms",
    "stt_max_recording_seconds", "proactive_talk_min_delay",
    "proactive_talk_max_delay", "context_window_size",
    "memory_extraction_interval", "evolution_interval",
    "stt_min_rms_energy", "stt_min_audio_duration_ms",
}
_BOOL_KEYS = {"proactive_talk_enabled", "mic_enabled"}


def _deep_merge(base: dict, override: dict) -> dict:
    """base에 override를 재귀 병합. override의 값이 우선."""
    result = deepcopy(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


class ConfigManager:
    """JSON 기반 설정 파일 관리자"""

    def __init__(self, config_dir: str) -> None:
        self._config_dir = config_dir
        self._settings: dict = {}
        self._character: dict = {}
        self._persona: dict = {}
        self._user_profile: dict = {}

    def load(self) -> None:
        """모든 설정 파일 로드 (없으면 기본값 사용)"""
        self._settings = self._load_json("settings.json", DEFAULT_SETTINGS)
        self._character = self._load_json("character.json", DEFAULT_CHARACTER)
        self._persona = self._load_json("persona.json", DEFAULT_PERSONA)
        self._user_profile = self._load_json(
            "user_profile.json", DEFAULT_USER_PROFILE
        )
        logger.info("설정 파일 로드 완료: %s", self._config_dir)

    def _load_json(self, filename: str, defaults: dict) -> dict:
        """JSON 파일 로드. 없으면 기본값 반환"""
        path = os.path.join(self._config_dir, filename)
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            logger.debug("파일 로드: %s", path)
            return _deep_merge(defaults, data)
        logger.debug("파일 없음, 기본값 사용: %s", path)
        return deepcopy(defaults)

    def _save_json(self, filename: str, data: dict) -> None:
        """JSON 파일 저장"""
        path = os.path.join(self._config_dir, filename)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        logger.debug("파일 저장: %s", path)

    # --- settings.json ---

    def get(self, section: str, key: str) -> Any:
        """settings.json에서 값 조회"""
        return self._settings.get(section, {}).get(key)

    def get_section(self, section: str) -> dict:
        """settings.json의 섹션 전체 반환"""
        return deepcopy(self._settings.get(section, {}))

    def get_all_settings(self) -> dict:
        """settings.json 전체 반환"""
        return deepcopy(self._settings)

    def update_setting(self, section: str, key: str, value: Any) -> None:
        """settings.json 값 업데이트 후 저장"""
        if section not in self._settings:
            self._settings[section] = {}
        self._settings[section][key] = value
        self._save_json("settings.json", self._settings)

    # --- character.json ---

    def get_character(self) -> dict:
        return deepcopy(self._character)

    def save_character(self, data: dict) -> None:
        self._character = data
        self._save_json("character.json", data)

    # --- persona.json ---

    def get_persona(self) -> dict:
        return deepcopy(self._persona)

    def save_persona(self, data: dict) -> None:
        self._persona = data
        self._save_json("persona.json", data)

    # --- user_profile.json ---

    def get_user_profile(self) -> dict:
        return deepcopy(self._user_profile)

    def save_user_profile(self, data: dict) -> None:
        self._user_profile = data
        self._save_json("user_profile.json", data)

    # --- BT 연동 ---

    def get_settings_for_bt(self) -> dict:
        """블루투스 settings_response용 flat dict 반환"""
        flat = {}
        for bt_key, (section, key) in BT_KEY_MAP.items():
            value = self.get(section, key)
            flat[bt_key] = str(value) if value is not None else ""
        return flat

    def apply_bt_setting(self, bt_key: str, value: str) -> bool:
        """블루투스 setting 메시지 적용. 성공 여부 반환"""
        if bt_key not in BT_KEY_MAP:
            logger.warning("알 수 없는 BT 설정 키: %s", bt_key)
            return False

        section, key = BT_KEY_MAP[bt_key]

        # 타입 변환
        if bt_key in _FLOAT_KEYS:
            value = float(value)
        elif bt_key in _INT_KEYS:
            value = int(value)
        elif bt_key in _BOOL_KEYS:
            if isinstance(value, str):
                value = value.lower() in ("true", "1", "yes")

        self.update_setting(section, key, value)
        return True
