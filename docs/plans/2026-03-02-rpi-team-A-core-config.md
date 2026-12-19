# 서브팀 A: Core/Config 구현 계획서

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 설정 파일 관리, 이벤트 시스템, 앱 라이프사이클을 구현한다.

**담당 파일:**
- `emotional-chat/src/core/__init__.py`
- `emotional-chat/src/core/config.py`
- `emotional-chat/src/core/events.py`
- `emotional-chat/src/core/app.py`
- `emotional-chat/src/__init__.py`
- `emotional-chat/main.py`
- `emotional-chat/requirements.txt`
- `emotional-chat/config/*.json` (기본 설정 파일)

**Mock 전략:** 다른 모듈(audio, speech, llm, memory, character, bluetooth)은 전부 Mock. EventBus만 실제 구현.

---

### Task 1: 프로젝트 구조 및 의존성 설정

**Files:**
- Create: `emotional-chat/requirements.txt`
- Create: `emotional-chat/src/__init__.py`
- Create: `emotional-chat/src/core/__init__.py`
- Create: `emotional-chat/tests/__init__.py`
- Create: `emotional-chat/tests/mocks/__init__.py`
- Create: `emotional-chat/pytest.ini`

**Step 1: 프로젝트 디렉토리 생성**

```bash
mkdir -p emotional-chat/{src/{core,audio,speech,llm,memory,character,bluetooth},tests/mocks,config,data,logs}
```

**Step 2: requirements.txt 작성**

Create: `emotional-chat/requirements.txt`
```
# Core
asyncio-mqtt>=2.0

# LLM / AI
langchain>=0.3
langchain-openai>=0.2
langgraph>=0.2
langgraph-checkpoint-sqlite>=0.1
openai>=1.0

# Audio
sounddevice>=0.4
numpy>=1.24
webrtcvad>=2.0.10

# Bluetooth
pybluez>=0.23

# HTTP
httpx>=0.25

# Test
pytest>=8.0
pytest-asyncio>=0.23

# Logging
python-json-logger>=2.0
```

**Step 3: pytest.ini 작성**

Create: `emotional-chat/pytest.ini`
```ini
[pytest]
asyncio_mode = auto
testpaths = tests
python_files = test_*.py
python_functions = test_*
```

**Step 4: __init__.py 파일 생성**

Create: `emotional-chat/src/__init__.py`
```python
```

Create: `emotional-chat/src/core/__init__.py`
```python
from src.core.config import ConfigManager
from src.core.events import EventBus

__all__ = ["ConfigManager", "EventBus"]
```

Create: `emotional-chat/tests/__init__.py`
```python
```

Create: `emotional-chat/tests/mocks/__init__.py`
```python
```

**Step 5: 가상환경 생성 및 의존성 설치**

```bash
cd emotional-chat
python3 -m venv venv
source venv/bin/activate
pip install pytest pytest-asyncio
```

**Step 6: pytest 동작 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest --co -q`
Expected: "no tests ran" (정상)

**Step 7: Commit**

```bash
git add emotional-chat/
git commit -m "chore: 프로젝트 구조 및 의존성 초기 설정 (서브팀 A)"
```

---

### Task 2: EventBus - 이벤트 발행/구독 시스템

**Files:**
- Create: `emotional-chat/src/core/events.py`
- Create: `emotional-chat/tests/test_events.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_events.py`
```python
"""EventBus 테스트 - 이벤트 발행/구독 시스템"""
import asyncio
import pytest
from src.core.events import EventBus


class TestEventBusSubscribeAndEmit:
    """이벤트 구독 및 발행 테스트"""

    @pytest.mark.asyncio
    async def test_subscribe_and_emit(self):
        """이벤트 구독 후 발행하면 핸들러가 호출된다"""
        bus = EventBus()
        received = []

        async def handler(data):
            received.append(data)

        bus.subscribe("test_event", handler)
        await bus.emit("test_event", {"key": "value"})

        assert len(received) == 1
        assert received[0] == {"key": "value"}

    @pytest.mark.asyncio
    async def test_multiple_subscribers(self):
        """같은 이벤트에 여러 핸들러를 등록할 수 있다"""
        bus = EventBus()
        results_a = []
        results_b = []

        async def handler_a(data):
            results_a.append(data)

        async def handler_b(data):
            results_b.append(data)

        bus.subscribe("event", handler_a)
        bus.subscribe("event", handler_b)
        await bus.emit("event", "hello")

        assert len(results_a) == 1
        assert len(results_b) == 1

    @pytest.mark.asyncio
    async def test_emit_no_subscribers(self):
        """구독자가 없는 이벤트를 발행해도 에러가 나지 않는다"""
        bus = EventBus()
        await bus.emit("no_one_listening", {})

    @pytest.mark.asyncio
    async def test_unsubscribe(self):
        """구독 해제 후에는 핸들러가 호출되지 않는다"""
        bus = EventBus()
        received = []

        async def handler(data):
            received.append(data)

        bus.subscribe("event", handler)
        bus.unsubscribe("event", handler)
        await bus.emit("event", "should_not_receive")

        assert len(received) == 0

    @pytest.mark.asyncio
    async def test_different_events_isolated(self):
        """다른 이름의 이벤트는 서로 격리된다"""
        bus = EventBus()
        results = []

        async def handler(data):
            results.append(data)

        bus.subscribe("event_a", handler)
        await bus.emit("event_b", "wrong")

        assert len(results) == 0

    @pytest.mark.asyncio
    async def test_handler_error_does_not_break_others(self):
        """한 핸들러에서 에러가 발생해도 다른 핸들러는 정상 실행된다"""
        bus = EventBus()
        results = []

        async def bad_handler(data):
            raise ValueError("의도적 에러")

        async def good_handler(data):
            results.append(data)

        bus.subscribe("event", bad_handler)
        bus.subscribe("event", good_handler)
        await bus.emit("event", "test")

        assert len(results) == 1
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_events.py -v`
Expected: FAIL (ImportError - events 모듈 없음)

**Step 3: 최소 구현**

Create: `emotional-chat/src/core/events.py`
```python
"""이벤트 발행/구독 시스템 (EventBus)

모듈 간 결합도를 낮추기 위한 비동기 이벤트 버스.
각 모듈은 EventBus를 통해 이벤트를 발행하고 구독한다.
"""
import asyncio
import logging
from collections import defaultdict
from typing import Any, Callable, Coroutine

logger = logging.getLogger(__name__)

# 핸들러 타입: async def handler(data: Any) -> None
AsyncHandler = Callable[[Any], Coroutine[Any, Any, None]]


class EventBus:
    """비동기 이벤트 버스

    사용 예시:
        bus = EventBus()
        bus.subscribe("user_spoke", my_handler)
        await bus.emit("user_spoke", {"text": "안녕"})
    """

    def __init__(self) -> None:
        self._handlers: dict[str, list[AsyncHandler]] = defaultdict(list)

    def subscribe(self, event_name: str, handler: AsyncHandler) -> None:
        """이벤트 구독 등록"""
        self._handlers[event_name].append(handler)
        logger.debug("구독 등록: %s -> %s", event_name, handler.__name__)

    def unsubscribe(self, event_name: str, handler: AsyncHandler) -> None:
        """이벤트 구독 해제"""
        handlers = self._handlers.get(event_name, [])
        if handler in handlers:
            handlers.remove(handler)
            logger.debug("구독 해제: %s -> %s", event_name, handler.__name__)

    async def emit(self, event_name: str, data: Any = None) -> None:
        """이벤트 발행 - 모든 구독 핸들러를 순차 실행"""
        handlers = self._handlers.get(event_name, [])
        if not handlers:
            return

        logger.debug("이벤트 발행: %s (핸들러 %d개)", event_name, len(handlers))
        for handler in handlers:
            try:
                await handler(data)
            except Exception as e:
                logger.error(
                    "이벤트 핸들러 에러: %s.%s - %s",
                    event_name,
                    handler.__name__,
                    e,
                )
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_events.py -v`
Expected: 6 passed

**Step 5: Commit**

```bash
git add emotional-chat/src/core/events.py emotional-chat/tests/test_events.py
git commit -m "feat: EventBus 이벤트 발행/구독 시스템 구현"
```

---

### Task 3: ConfigManager - 설정 파일 로드/저장

**Files:**
- Create: `emotional-chat/src/core/config.py`
- Create: `emotional-chat/tests/test_config.py`
- Create: `emotional-chat/config/settings.json`

**Step 1: 기본 설정 파일 생성**

Create: `emotional-chat/config/settings.json`
```json
{
  "version": 1,
  "network": {"wifi_ssid": "", "wifi_password": ""},
  "api_keys": {"openrouter": "", "whisper": "", "supertone": ""},
  "llm": {"model": "anthropic/claude-3-haiku", "temperature": 0.8, "max_tokens": 500},
  "stt": {"language": "ko", "vad_aggressiveness": 2, "silence_threshold_ms": 800, "max_recording_seconds": 30},
  "tts": {"voice_id": "", "model": "sona_speech_2", "default_style": "neutral", "pitch_shift": 0, "pitch_variance": 1.0, "speed": 1.0},
  "character": {"name": "", "user_nickname": ""},
  "conversation": {"context_window_size": 20, "memory_extraction_interval": 5, "evolution_interval": 10, "silence_timeout_seconds": 60, "proactive_talk_min_delay": 30, "proactive_talk_max_delay": 120},
  "audio": {"input_device": "default", "output_device": "default", "sample_rate": 16000, "channels": 1},
  "bluetooth": {"device_name": "EmotionalChat", "auto_accept": true}
}
```

Create: `emotional-chat/config/character.json`
```json
{
  "version": 1,
  "name": "",
  "traits": {"warmth": 0.5, "energy": 0.5, "humor": 0.5, "empathy": 0.5, "curiosity": 0.5, "assertiveness": 0.5},
  "speech_style": {"formality": 0.5, "verbosity": 0.5, "emotionality": 0.5},
  "interests": [],
  "quirks": [],
  "evolution_log": []
}
```

Create: `emotional-chat/config/persona.json`
```json
{
  "version": 1,
  "identity": "",
  "background": "",
  "relationship_with_user": "",
  "emotional_baseline": "neutral",
  "vocabulary_preferences": [],
  "topics_of_interest": [],
  "avoidance_topics": [],
  "catchphrases": [],
  "evolution_log": []
}
```

Create: `emotional-chat/config/user_profile.json`
```json
{
  "version": 1,
  "nickname": "",
  "known_facts": [],
  "preferences": {},
  "last_interaction": null
}
```

**Step 2: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_config.py`
```python
"""ConfigManager 테스트 - 설정 파일 로드/저장/업데이트"""
import json
import os
import tempfile
import pytest
from src.core.config import ConfigManager


@pytest.fixture
def temp_config_dir():
    """임시 설정 디렉토리 생성"""
    with tempfile.TemporaryDirectory() as tmpdir:
        settings = {
            "version": 1,
            "api_keys": {"openrouter": "test-key", "whisper": "", "supertone": ""},
            "llm": {"model": "anthropic/claude-3-haiku", "temperature": 0.8, "max_tokens": 500},
            "character": {"name": "미유", "user_nickname": "철수"},
        }
        with open(os.path.join(tmpdir, "settings.json"), "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False)

        character = {
            "version": 1,
            "name": "미유",
            "traits": {"warmth": 0.5, "energy": 0.5},
            "interests": [],
            "evolution_log": [],
        }
        with open(os.path.join(tmpdir, "character.json"), "w", encoding="utf-8") as f:
            json.dump(character, f, ensure_ascii=False)

        persona = {
            "version": 1,
            "identity": "",
            "background": "",
            "evolution_log": [],
        }
        with open(os.path.join(tmpdir, "persona.json"), "w", encoding="utf-8") as f:
            json.dump(persona, f, ensure_ascii=False)

        user_profile = {
            "version": 1,
            "nickname": "철수",
            "known_facts": [],
        }
        with open(os.path.join(tmpdir, "user_profile.json"), "w", encoding="utf-8") as f:
            json.dump(user_profile, f, ensure_ascii=False)

        yield tmpdir


class TestConfigManagerLoad:
    """설정 파일 로드 테스트"""

    def test_load_settings(self, temp_config_dir):
        """settings.json을 정상적으로 로드한다"""
        cm = ConfigManager(temp_config_dir)
        cm.load()
        assert cm.get("api_keys", "openrouter") == "test-key"

    def test_load_character(self, temp_config_dir):
        """character.json을 정상적으로 로드한다"""
        cm = ConfigManager(temp_config_dir)
        cm.load()
        assert cm.get_character()["name"] == "미유"

    def test_load_persona(self, temp_config_dir):
        """persona.json을 정상적으로 로드한다"""
        cm = ConfigManager(temp_config_dir)
        cm.load()
        assert cm.get_persona()["version"] == 1

    def test_load_user_profile(self, temp_config_dir):
        """user_profile.json을 정상적으로 로드한다"""
        cm = ConfigManager(temp_config_dir)
        cm.load()
        assert cm.get_user_profile()["nickname"] == "철수"

    def test_load_missing_file_uses_defaults(self):
        """설정 파일이 없으면 기본값을 사용한다"""
        with tempfile.TemporaryDirectory() as tmpdir:
            cm = ConfigManager(tmpdir)
            cm.load()
            settings = cm.get_all_settings()
            assert settings["version"] == 1


class TestConfigManagerUpdate:
    """설정 업데이트 테스트"""

    def test_update_setting(self, temp_config_dir):
        """설정값을 업데이트하고 파일에 저장한다"""
        cm = ConfigManager(temp_config_dir)
        cm.load()
        cm.update_setting("character", "name", "하나")
        assert cm.get("character", "name") == "하나"

        # 파일에도 저장되었는지 확인
        cm2 = ConfigManager(temp_config_dir)
        cm2.load()
        assert cm2.get("character", "name") == "하나"

    def test_update_api_key(self, temp_config_dir):
        """API 키를 업데이트한다"""
        cm = ConfigManager(temp_config_dir)
        cm.load()
        cm.update_setting("api_keys", "whisper", "sk-new-key")
        assert cm.get("api_keys", "whisper") == "sk-new-key"

    def test_update_character(self, temp_config_dir):
        """character.json을 업데이트하고 저장한다"""
        cm = ConfigManager(temp_config_dir)
        cm.load()
        char = cm.get_character()
        char["traits"]["warmth"] = 0.7
        cm.save_character(char)

        cm2 = ConfigManager(temp_config_dir)
        cm2.load()
        assert cm2.get_character()["traits"]["warmth"] == 0.7

    def test_update_persona(self, temp_config_dir):
        """persona.json을 업데이트하고 저장한다"""
        cm = ConfigManager(temp_config_dir)
        cm.load()
        persona = cm.get_persona()
        persona["identity"] = "밝은 성격의 소녀"
        cm.save_persona(persona)

        cm2 = ConfigManager(temp_config_dir)
        cm2.load()
        assert cm2.get_persona()["identity"] == "밝은 성격의 소녀"


class TestConfigManagerGetFlat:
    """BT 설정 응답용 flat 딕셔너리 변환 테스트"""

    def test_get_settings_for_bt(self, temp_config_dir):
        """블루투스 settings_response용 flat dict를 반환한다"""
        cm = ConfigManager(temp_config_dir)
        cm.load()
        flat = cm.get_settings_for_bt()
        assert "openrouter_api_key" in flat
        assert "llm_model" in flat
        assert "character_name" in flat

    def test_apply_bt_setting(self, temp_config_dir):
        """블루투스 setting 메시지의 key/value를 적용한다"""
        cm = ConfigManager(temp_config_dir)
        cm.load()
        cm.apply_bt_setting("character_name", "하나")
        assert cm.get("character", "name") == "하나"
```

**Step 3: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_config.py -v`
Expected: FAIL (ImportError)

**Step 4: 최소 구현**

Create: `emotional-chat/src/core/config.py`
```python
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
    "api_keys": {"openrouter": "", "whisper": "", "supertone": ""},
    "llm": {
        "model": "anthropic/claude-3-haiku",
        "temperature": 0.8,
        "max_tokens": 500,
    },
    "stt": {
        "language": "ko",
        "vad_aggressiveness": 2,
        "silence_threshold_ms": 800,
        "max_recording_seconds": 30,
    },
    "tts": {
        "voice_id": "",
        "model": "sona_speech_2",
        "default_style": "neutral",
        "pitch_shift": 0,
        "pitch_variance": 1.0,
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
    },
    "audio": {
        "input_device": "default",
        "output_device": "default",
        "sample_rate": 16000,
        "channels": 1,
    },
    "bluetooth": {"device_name": "EmotionalChat", "auto_accept": True},
}

DEFAULT_CHARACTER = {
    "version": 1,
    "name": "",
    "traits": {
        "warmth": 0.5, "energy": 0.5, "humor": 0.5,
        "empathy": 0.5, "curiosity": 0.5, "assertiveness": 0.5,
    },
    "speech_style": {"formality": 0.5, "verbosity": 0.5, "emotionality": 0.5},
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
    "openrouter_api_key": ("api_keys", "openrouter"),
    "whisper_api_key": ("api_keys", "whisper"),
    "supertone_api_key": ("api_keys", "supertone"),
    "supertone_voice_id": ("tts", "voice_id"),
    "llm_model": ("llm", "model"),
    "character_name": ("character", "name"),
    "user_nickname": ("character", "user_nickname"),
    "tts_speed": ("tts", "speed"),
    "tts_pitch_shift": ("tts", "pitch_shift"),
    "silence_timeout": ("conversation", "silence_timeout_seconds"),
    "proactive_talk_enabled": ("conversation", "proactive_talk_enabled"),
}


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
            return data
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
        if bt_key in ("tts_speed",):
            value = float(value)
        elif bt_key in ("tts_pitch_shift", "silence_timeout"):
            value = int(value)

        self.update_setting(section, key, value)
        return True
```

**Step 5: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_config.py -v`
Expected: 11 passed

**Step 6: Commit**

```bash
git add emotional-chat/src/core/config.py emotional-chat/tests/test_config.py emotional-chat/config/
git commit -m "feat: ConfigManager 설정 파일 로드/저장/업데이트 구현"
```

---

### Task 4: EventBus 이벤트 이름 상수 정의

**Files:**
- Modify: `emotional-chat/src/core/events.py`
- Modify: `emotional-chat/tests/test_events.py`

**Step 1: 실패하는 테스트 추가**

Append to: `emotional-chat/tests/test_events.py`
```python
class TestEventNames:
    """이벤트 이름 상수 테스트"""

    def test_event_names_defined(self):
        """주요 이벤트 이름 상수가 정의되어 있다"""
        from src.core.events import Events

        assert Events.MIC_ON == "mic_on"
        assert Events.MIC_OFF == "mic_off"
        assert Events.USER_SPOKE == "user_spoke"
        assert Events.AI_RESPONSE == "ai_response"
        assert Events.TTS_START == "tts_start"
        assert Events.TTS_DONE == "tts_done"
        assert Events.SETTING_CHANGED == "setting_changed"
        assert Events.STATE_CHANGED == "state_changed"
        assert Events.BT_CONNECTED == "bt_connected"
        assert Events.BT_DISCONNECTED == "bt_disconnected"
        assert Events.BT_MESSAGE == "bt_message"
        assert Events.ERROR == "error"
        assert Events.CHAT_MESSAGE == "chat_message"
        assert Events.PROACTIVE_TALK == "proactive_talk"
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_events.py::TestEventNames -v`
Expected: FAIL (ImportError - Events 없음)

**Step 3: 최소 구현 - Events 클래스 추가**

Append to top of: `emotional-chat/src/core/events.py` (class EventBus 위에)
```python
class Events:
    """이벤트 이름 상수

    모든 모듈이 동일한 이벤트 이름을 사용하도록 상수로 정의한다.
    """

    # 마이크 제어
    MIC_ON = "mic_on"
    MIC_OFF = "mic_off"

    # 대화 흐름
    USER_SPOKE = "user_spoke"        # data: {"text": str}
    AI_RESPONSE = "ai_response"      # data: {"text": str, "emotion": str}
    CHAT_MESSAGE = "chat_message"    # data: {"text": str, "source": "bt"}

    # TTS
    TTS_START = "tts_start"          # data: {"text": str, "emotion": str}
    TTS_DONE = "tts_done"            # data: None

    # 상태
    STATE_CHANGED = "state_changed"  # data: {"state": str}
    SETTING_CHANGED = "setting_changed"  # data: {"key": str, "value": Any}
    ERROR = "error"                  # data: {"code": str, "message": str}

    # 블루투스
    BT_CONNECTED = "bt_connected"    # data: {"address": str}
    BT_DISCONNECTED = "bt_disconnected"  # data: None
    BT_MESSAGE = "bt_message"        # data: dict (raw message)

    # 선제 대화
    PROACTIVE_TALK = "proactive_talk"  # data: None
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_events.py -v`
Expected: 7 passed (기존 6 + 새 1)

**Step 5: Commit**

```bash
git add emotional-chat/src/core/events.py emotional-chat/tests/test_events.py
git commit -m "feat: Events 이벤트 이름 상수 정의"
```

---

### Task 5: AppState - 앱 상태 관리

**Files:**
- Create: `emotional-chat/src/core/app.py`
- Create: `emotional-chat/tests/test_app.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_app.py`
```python
"""AppState 테스트 - 앱 상태 관리"""
import pytest
from src.core.app import AppState, AppStatus
from src.core.events import EventBus, Events


class TestAppStatus:
    """앱 상태 enum 테스트"""

    def test_status_values(self):
        assert AppStatus.IDLE == "idle"
        assert AppStatus.LISTENING == "listening"
        assert AppStatus.PROCESSING == "processing"
        assert AppStatus.THINKING == "thinking"
        assert AppStatus.SPEAKING == "speaking"
        assert AppStatus.ERROR == "error"


class TestAppState:
    """앱 상태 관리 테스트"""

    @pytest.mark.asyncio
    async def test_initial_state(self):
        """초기 상태는 idle이다"""
        bus = EventBus()
        state = AppState(bus)
        assert state.status == AppStatus.IDLE
        assert state.mic_enabled is False
        assert state.bt_connected is False

    @pytest.mark.asyncio
    async def test_set_status(self):
        """상태를 변경하고 이벤트를 발행한다"""
        bus = EventBus()
        state = AppState(bus)
        events_received = []

        async def on_state_changed(data):
            events_received.append(data)

        bus.subscribe(Events.STATE_CHANGED, on_state_changed)
        await state.set_status(AppStatus.LISTENING)

        assert state.status == AppStatus.LISTENING
        assert len(events_received) == 1
        assert events_received[0]["state"] == "listening"

    @pytest.mark.asyncio
    async def test_set_mic(self):
        """마이크 상태를 변경한다"""
        bus = EventBus()
        state = AppState(bus)
        events_received = []

        async def on_mic(data):
            events_received.append(data)

        bus.subscribe(Events.MIC_ON, on_mic)
        await state.set_mic(True)

        assert state.mic_enabled is True
        assert len(events_received) == 1

    @pytest.mark.asyncio
    async def test_set_mic_off(self):
        """마이크를 끌 때 MIC_OFF 이벤트를 발행한다"""
        bus = EventBus()
        state = AppState(bus)
        state._mic_enabled = True
        events_received = []

        async def on_mic_off(data):
            events_received.append(data)

        bus.subscribe(Events.MIC_OFF, on_mic_off)
        await state.set_mic(False)

        assert state.mic_enabled is False
        assert len(events_received) == 1

    @pytest.mark.asyncio
    async def test_to_status_dict(self):
        """BT status 메시지용 dict를 반환한다"""
        bus = EventBus()
        state = AppState(bus)
        state._mic_enabled = True
        state._bt_connected = True

        d = state.to_status_dict()
        assert d == {
            "type": "status",
            "state": "idle",
            "mic": True,
            "bt": True,
        }

    @pytest.mark.asyncio
    async def test_same_status_no_event(self):
        """같은 상태로 변경하면 이벤트를 발행하지 않는다"""
        bus = EventBus()
        state = AppState(bus)
        events_received = []

        async def on_state(data):
            events_received.append(data)

        bus.subscribe(Events.STATE_CHANGED, on_state)
        await state.set_status(AppStatus.IDLE)  # 이미 IDLE

        assert len(events_received) == 0
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_app.py -v`
Expected: FAIL (ImportError)

**Step 3: 최소 구현**

Create: `emotional-chat/src/core/app.py`
```python
"""앱 상태 관리 (AppState)

앱의 현재 상태(idle, listening, thinking 등)와
마이크/블루투스 연결 상태를 관리한다.
"""
import logging
from enum import StrEnum

from src.core.events import EventBus, Events

logger = logging.getLogger(__name__)


class AppStatus(StrEnum):
    """앱 상태"""

    IDLE = "idle"
    LISTENING = "listening"
    PROCESSING = "processing"
    THINKING = "thinking"
    SPEAKING = "speaking"
    ERROR = "error"


class AppState:
    """앱 전체 상태 관리

    상태 변경 시 EventBus를 통해 이벤트를 발행한다.
    """

    def __init__(self, event_bus: EventBus) -> None:
        self._bus = event_bus
        self._status = AppStatus.IDLE
        self._mic_enabled = False
        self._bt_connected = False

    @property
    def status(self) -> AppStatus:
        return self._status

    @property
    def mic_enabled(self) -> bool:
        return self._mic_enabled

    @property
    def bt_connected(self) -> bool:
        return self._bt_connected

    async def set_status(self, new_status: AppStatus) -> None:
        """상태 변경 + STATE_CHANGED 이벤트 발행"""
        if self._status == new_status:
            return
        old = self._status
        self._status = new_status
        logger.info("상태 변경: %s -> %s", old, new_status)
        await self._bus.emit(
            Events.STATE_CHANGED, {"state": new_status.value}
        )

    async def set_mic(self, enabled: bool) -> None:
        """마이크 상태 변경 + MIC_ON/MIC_OFF 이벤트 발행"""
        self._mic_enabled = enabled
        event = Events.MIC_ON if enabled else Events.MIC_OFF
        logger.info("마이크: %s", "ON" if enabled else "OFF")
        await self._bus.emit(event, {"enabled": enabled})

    async def set_bt_connected(self, connected: bool) -> None:
        """블루투스 연결 상태 변경"""
        self._bt_connected = connected
        event = Events.BT_CONNECTED if connected else Events.BT_DISCONNECTED
        await self._bus.emit(event, {"connected": connected})

    def to_status_dict(self) -> dict:
        """BT status 메시지용 dict 반환"""
        return {
            "type": "status",
            "state": self._status.value,
            "mic": self._mic_enabled,
            "bt": self._bt_connected,
        }
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_app.py -v`
Expected: 6 passed

**Step 5: Commit**

```bash
git add emotional-chat/src/core/app.py emotional-chat/tests/test_app.py
git commit -m "feat: AppState 앱 상태 관리 구현"
```

---

### Task 6: main.py - 앱 진입점 및 라이프사이클

**Files:**
- Create: `emotional-chat/main.py`
- Create: `emotional-chat/tests/test_main.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_main.py`
```python
"""main.py 테스트 - 앱 진입점 및 라이프사이클"""
import asyncio
import os
import tempfile
import json
import pytest
from unittest.mock import AsyncMock, patch, MagicMock


class TestAppLifecycle:
    """앱 라이프사이클 테스트"""

    @pytest.mark.asyncio
    async def test_create_app_returns_components(self):
        """create_app()이 핵심 컴포넌트를 반환한다"""
        from main import create_app

        with tempfile.TemporaryDirectory() as tmpdir:
            # 기본 settings.json 생성
            settings = {"version": 1, "character": {"name": "", "user_nickname": ""}}
            with open(os.path.join(tmpdir, "settings.json"), "w") as f:
                json.dump(settings, f)

            components = create_app(config_dir=tmpdir)

            assert "config" in components
            assert "event_bus" in components
            assert "app_state" in components

    @pytest.mark.asyncio
    async def test_setup_logging(self):
        """로깅이 올바르게 설정된다"""
        from main import setup_logging

        with tempfile.TemporaryDirectory() as log_dir:
            setup_logging(log_dir=log_dir)
            import logging
            logger = logging.getLogger("emotional-chat")
            assert logger.level <= logging.INFO
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_main.py -v`
Expected: FAIL (ImportError)

**Step 3: 최소 구현**

Create: `emotional-chat/main.py`
```python
"""감성형 캐릭터 채팅 서비스 - 메인 진입점

Raspberry Pi 4에서 실행되는 메인 프로그램.
각 모듈을 초기화하고 이벤트 기반으로 연결한다.
"""
import asyncio
import logging
import os
import signal
import sys
from logging.handlers import RotatingFileHandler

from src.core.config import ConfigManager
from src.core.events import EventBus
from src.core.app import AppState

logger = logging.getLogger("emotional-chat")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.path.join(BASE_DIR, "config")
LOG_DIR = os.path.join(BASE_DIR, "logs")
DATA_DIR = os.path.join(BASE_DIR, "data")


def setup_logging(log_dir: str = LOG_DIR) -> None:
    """로깅 설정 (RotatingFileHandler + 콘솔)"""
    os.makedirs(log_dir, exist_ok=True)
    log_file = os.path.join(log_dir, "app.log")

    file_handler = RotatingFileHandler(
        log_file, maxBytes=10 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    file_handler.setLevel(logging.DEBUG)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    file_handler.setFormatter(formatter)
    console_handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.DEBUG)
    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)

    # emotional-chat 로거
    app_logger = logging.getLogger("emotional-chat")
    app_logger.setLevel(logging.INFO)


def create_app(config_dir: str = CONFIG_DIR) -> dict:
    """앱 핵심 컴포넌트 생성 및 초기화"""
    event_bus = EventBus()
    config = ConfigManager(config_dir)
    config.load()
    app_state = AppState(event_bus)

    return {
        "config": config,
        "event_bus": event_bus,
        "app_state": app_state,
    }


async def run(components: dict) -> None:
    """메인 이벤트 루프 실행"""
    logger.info("감성형 캐릭터 채팅 서비스 시작")
    config = components["config"]
    char_name = config.get("character", "name") or "(미설정)"
    logger.info("캐릭터: %s", char_name)

    # 종료 시그널 처리
    stop_event = asyncio.Event()

    def handle_signal():
        logger.info("종료 시그널 수신")
        stop_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, handle_signal)

    logger.info("메인 루프 대기 중... (Ctrl+C로 종료)")
    await stop_event.wait()
    logger.info("감성형 캐릭터 채팅 서비스 종료")


def main() -> None:
    """프로그램 진입점"""
    setup_logging()
    os.makedirs(DATA_DIR, exist_ok=True)
    components = create_app()
    asyncio.run(run(components))


if __name__ == "__main__":
    main()
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_main.py -v`
Expected: 2 passed

**Step 5: Commit**

```bash
git add emotional-chat/main.py emotional-chat/tests/test_main.py
git commit -m "feat: main.py 앱 진입점 및 라이프사이클 구현"
```

---

### Task 7: ConfigManager - 설정 키 매핑 및 유효성 검증

**Files:**
- Modify: `emotional-chat/src/core/config.py`
- Modify: `emotional-chat/tests/test_config.py`

**Step 1: 실패하는 테스트 추가**

Append to: `emotional-chat/tests/test_config.py`
```python
class TestConfigValidation:
    """설정값 유효성 검증 테스트"""

    def test_reject_unknown_bt_key(self, temp_config_dir):
        """알 수 없는 BT 설정 키는 거부한다"""
        cm = ConfigManager(temp_config_dir)
        cm.load()
        result = cm.apply_bt_setting("unknown_key", "value")
        assert result is False

    def test_tts_speed_type_conversion(self, temp_config_dir):
        """tts_speed 값은 float로 변환된다"""
        cm = ConfigManager(temp_config_dir)
        cm.load()
        cm.apply_bt_setting("tts_speed", "1.5")
        assert cm.get("tts", "speed") == 1.5
        assert isinstance(cm.get("tts", "speed"), float)

    def test_tts_pitch_shift_type_conversion(self, temp_config_dir):
        """tts_pitch_shift 값은 int로 변환된다"""
        cm = ConfigManager(temp_config_dir)
        cm.load()
        cm.apply_bt_setting("tts_pitch_shift", "3")
        assert cm.get("tts", "pitch_shift") == 3
        assert isinstance(cm.get("tts", "pitch_shift"), int)

    def test_silence_timeout_type_conversion(self, temp_config_dir):
        """silence_timeout 값은 int로 변환된다"""
        cm = ConfigManager(temp_config_dir)
        cm.load()
        cm.apply_bt_setting("silence_timeout", "90")
        val = cm.get("conversation", "silence_timeout_seconds")
        assert val == 90
        assert isinstance(val, int)

    def test_all_bt_keys_have_mapping(self):
        """모든 BT 키가 매핑되어 있다"""
        expected_keys = [
            "openrouter_api_key", "whisper_api_key", "supertone_api_key",
            "supertone_voice_id", "llm_model", "character_name",
            "user_nickname", "tts_speed", "tts_pitch_shift",
            "silence_timeout", "proactive_talk_enabled",
        ]
        from src.core.config import BT_KEY_MAP
        for key in expected_keys:
            assert key in BT_KEY_MAP, f"BT_KEY_MAP에 {key}가 없음"
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_config.py::TestConfigValidation -v`
Expected: 모두 PASS (이미 구현됨) 또는 일부 FAIL

**Step 3: 필요시 config.py 수정 (이미 구현된 부분이므로 Skip 가능)**

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_config.py -v`
Expected: 16 passed

**Step 5: Commit**

```bash
git add emotional-chat/tests/test_config.py emotional-chat/src/core/config.py
git commit -m "test: ConfigManager 유효성 검증 테스트 추가"
```

---

### Task 8: core/__init__.py 모듈 export 정리

**Files:**
- Modify: `emotional-chat/src/core/__init__.py`

**Step 1: __init__.py 업데이트**

Update: `emotional-chat/src/core/__init__.py`
```python
from src.core.config import ConfigManager
from src.core.events import EventBus, Events
from src.core.app import AppState, AppStatus

__all__ = [
    "ConfigManager",
    "EventBus",
    "Events",
    "AppState",
    "AppStatus",
]
```

**Step 2: 전체 테스트 실행**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest -v`
Expected: 모든 테스트 PASS

**Step 3: Commit**

```bash
git add emotional-chat/src/core/__init__.py
git commit -m "refactor: core 모듈 export 정리"
```
