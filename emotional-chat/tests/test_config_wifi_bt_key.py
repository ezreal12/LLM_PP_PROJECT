"""BT_KEY_MAP wifi 키 포함 테스트"""
import os
import json
import pytest
import sys

sys.path.insert(0, "/home/ubuntu/first/emotional-chat")

from src.core.config import ConfigManager


@pytest.fixture
def config_with_wifi(tmp_path):
    """wifi 설정이 있는 ConfigManager"""
    settings = {
        "version": 1,
        "network": {"wifi_ssid": "MyHomeWifi", "wifi_password": "secret123"},
        "api_keys": {"openrouter": "", "whisper": "", "supertone": ""},
        "llm": {"model": "anthropic/claude-3-haiku", "temperature": 0.8, "max_tokens": 500},
        "stt": {"language": "ko", "vad_aggressiveness": 2, "silence_threshold_ms": 800,
                "max_recording_seconds": 30, "model": "whisper-1"},
        "tts": {"voice_id": "", "model": "sona_speech_2", "default_style": "neutral",
                "pitch_shift": 0, "pitch_variance": 1.0, "speed": 1.0},
        "character": {"name": "미유", "user_nickname": "사용자"},
        "conversation": {"context_window_size": 20, "memory_extraction_interval": 5,
                         "evolution_interval": 10, "silence_timeout_seconds": 60,
                         "proactive_talk_min_delay": 30, "proactive_talk_max_delay": 120,
                         "proactive_talk_enabled": True},
        "audio": {"input_device": "default", "output_device": "default",
                  "sample_rate": 16000, "channels": 1},
        "bluetooth": {"device_name": "EmotionalChat", "auto_accept": True},
        "memory_llm": {"temperature": 0.3, "max_tokens": 1500},
    }
    config_dir = str(tmp_path)
    with open(os.path.join(config_dir, "settings.json"), "w") as f:
        json.dump(settings, f)
    cfg = ConfigManager(config_dir)
    cfg.load()
    return cfg


def test_get_settings_for_bt_includes_wifi_ssid(config_with_wifi):
    """settings_response에 wifi_ssid 포함 확인"""
    flat = config_with_wifi.get_settings_for_bt()
    assert "wifi_ssid" in flat
    assert flat["wifi_ssid"] == "MyHomeWifi"


def test_get_settings_for_bt_includes_wifi_password(config_with_wifi):
    """settings_response에 wifi_password 포함 확인"""
    flat = config_with_wifi.get_settings_for_bt()
    assert "wifi_password" in flat
    assert flat["wifi_password"] == "secret123"


def test_apply_bt_setting_wifi_ssid(config_with_wifi):
    """setting 메시지로 wifi_ssid 변경 가능 확인"""
    result = config_with_wifi.apply_bt_setting("wifi_ssid", "NewWifi")
    assert result is True
    flat = config_with_wifi.get_settings_for_bt()
    assert flat["wifi_ssid"] == "NewWifi"


def test_apply_bt_setting_wifi_password(config_with_wifi):
    """setting 메시지로 wifi_password 변경 가능 확인"""
    result = config_with_wifi.apply_bt_setting("wifi_password", "newpass")
    assert result is True
    flat = config_with_wifi.get_settings_for_bt()
    assert flat["wifi_password"] == "newpass"
