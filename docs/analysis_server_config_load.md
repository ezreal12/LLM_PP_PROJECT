# 서버 설정 로드 메커니즘 분석

## 1. 설정 로드 흐름 다이어그램

```
[서버 시작: main.py]
        |
        v
ConfigManager(CONFIG_DIR)   ← CONFIG_DIR = emotional-chat/config/
        |
        v
config.load()
  ├── _load_json("settings.json",    DEFAULT_SETTINGS)    → self._settings
  ├── _load_json("character.json",   DEFAULT_CHARACTER)   → self._character
  ├── _load_json("persona.json",     DEFAULT_PERSONA)     → self._persona
  └── _load_json("user_profile.json",DEFAULT_USER_PROFILE)→ self._user_profile
        |
        v
ConversationOrchestrator(config, ...)
  ├── LLMEngine(config.get_all_settings())             ← settings.json 전체
  ├── CharacterManager(config._config_dir)             ← character.json 직접 로드
  ├── PersonaManager(config._config_dir)               ← persona.json 직접 로드
  └── UserProfileManager(config._config_dir)           ← user_profile.json 직접 로드
        |
        v
[블루투스 채팅 메시지 수신: _on_chat()]
        |
        v
PromptBuilder.build_system_prompt(
    character=CharacterManager.to_dict(),
    persona=PersonaManager.to_dict(),
    user_profile=UserProfileManager.get_profile(),
    memories=LongTermMemory.get_by_importance()
)
        |
        v
LLMEngine.chat(user_message, system_prompt, history)
        |
        v
[OpenRouter API 호출 → LLM 응답]
```

---

## 2. 각 파일의 역할과 핵심 코드

### 2-1. `main.py` - 서버 진입점

```python
BASE_DIR = os.path.dirname(os.path.abspath(__file__))  # emotional-chat/
CONFIG_DIR = os.path.join(BASE_DIR, "config")           # emotional-chat/config/

config = ConfigManager(CONFIG_DIR)
config.load()  # 4개 JSON 파일 일괄 로드
```

- `ConfigManager`는 `emotional-chat/config/` 디렉토리를 기준으로 JSON 파일을 로드한다.
- **루트의 `/home/ubuntu/first/settings.json`은 Claude Code 도구 설정 파일이며, 서버와 무관하다.**

### 2-2. `src/core/config.py` - ConfigManager

```python
def load(self) -> None:
    self._settings     = self._load_json("settings.json",     DEFAULT_SETTINGS)
    self._character    = self._load_json("character.json",    DEFAULT_CHARACTER)
    self._persona      = self._load_json("persona.json",      DEFAULT_PERSONA)
    self._user_profile = self._load_json("user_profile.json", DEFAULT_USER_PROFILE)
```

- 파일이 없으면 기본값(DEFAULT_*)을 사용한다.
- 파일이 있으면 기본값에 JSON 내용을 **재귀 병합**(`_deep_merge`)하여 로드한다.
- 이 `_settings`는 블루투스용 플랫 딕셔너리 응답에만 사용된다.
- `character.json`, `persona.json`, `user_profile.json`은 `ConfigManager`가 내부적으로 보유하지만, 실제 런타임에서는 **각 전용 Manager가 별도로 직접 파일을 읽는다.**

### 2-3. `src/core/orchestrator.py` - 오케스트레이터 (핵심)

```python
# 초기화 시 각 Manager 생성 (각자 config_dir에서 직접 파일 로드)
self._user_profile = UserProfileManager(config_dir)   # user_profile.json 직접 로드
self._char_mgr     = CharacterManager(config_dir)     # character.json 직접 로드
self._persona_mgr  = PersonaManager(config_dir)       # persona.json 직접 로드

# 채팅 처리 시 시스템 프롬프트 조합
system_prompt = self._prompt_builder.build_system_prompt(
    character=self._char_mgr.to_dict(),
    persona=self._persona_mgr.to_dict(),
    user_profile=self._user_profile.get_profile(),
    memories=memories,
)
```

**설정 변경 런타임 반영 (`_apply_live_setting`):**

```python
def _apply_live_setting(self, key: str, value) -> None:
    if key == "user_nickname":
        self._user_profile.update_nickname(str(value))
    elif key == "character_name":
        self._char_mgr._data["name"] = str(value)
        self._char_mgr.save()
    elif key == "llm_model":
        self._llm.update_model(str(value))
    # ... (기타 설정)
```

### 2-4. `src/memory/user_profile.py` - UserProfileManager

```python
def __init__(self, config_dir: str) -> None:
    self._file_path = os.path.join(config_dir, "user_profile.json")
    self._profile = self._load()   # 초기화 시 파일 직접 읽음

def get_profile(self) -> dict:
    return deepcopy(self._profile)  # 메모리 내 딕셔너리 반환

def update_nickname(self, nickname: str) -> None:
    self._profile["nickname"] = nickname
    self._save()  # 즉시 파일에도 반영
```

- `user_profile.json`의 `nickname` 필드를 관리한다.
- 현재 `user_profile.json`에서 `"nickname": ""`으로 **빈 값**이다.

### 2-5. `src/llm/prompts.py` - PromptBuilder

```python
def _build_user_section(self, user_profile: dict) -> str:
    nickname = user_profile.get("nickname", "사용자")  # 빈 문자열이면 "사용자" 대신 빈 값
    known_facts = user_profile.get("known_facts", [])

    section = f"# 사용자 정보\n이름: {nickname}"
    if known_facts:
        section += f"\n알려진 정보: {', '.join(known_facts)}"
    return section
```

- `nickname`이 비어 있으면 `"이름: "` 으로 빈 값이 프롬프트에 삽입된다.
- 기본값 `"사용자"`는 `user_profile.get("nickname", "사용자")`로 설정되어 있으나, `nickname` 키 자체가 존재(빈 문자열)하면 기본값이 적용되지 **않는다.**

---

## 3. 사용자 닉네임이 LLM에 전달되는 경로

### 경로 A: 서버 시작 시 초기 로드

```
emotional-chat/config/user_profile.json
        ↓ (UserProfileManager.__init__ → _load())
self._profile = {"nickname": "", "known_facts": [...], ...}
        ↓ (_on_chat 호출 시)
self._user_profile.get_profile()
        ↓
PromptBuilder._build_user_section(user_profile)
        ↓ (nickname = user_profile.get("nickname", "사용자"))
"# 사용자 정보\n이름: {nickname}\n알려진 정보: ..."
        ↓
LLMEngine.chat(system_prompt=...) → OpenRouter API
```

### 경로 B: 런타임 블루투스 설정 변경

```
[Android 앱] → BT 메시지: {"type": "setting", "key": "user_nickname", "value": "홍길동"}
        ↓
MessageHandler._on_setting("user_nickname", "홍길동")
        ↓
orchestrator._on_setting("user_nickname", "홍길동")
        ↓
config.apply_bt_setting("user_nickname", "홍길동")
    → BT_KEY_MAP: "user_nickname" → ("character", "user_nickname")
    → config._settings["character"]["user_nickname"] = "홍길동"
    → settings.json 파일에 저장
        ↓
orchestrator._apply_live_setting("user_nickname", "홍길동")
        ↓
self._user_profile.update_nickname("홍길동")
    → self._profile["nickname"] = "홍길동"
    → user_profile.json 파일에 저장
        ↓ (다음 채팅 요청 시)
self._user_profile.get_profile() → {"nickname": "홍길동", ...}
        ↓
PromptBuilder._build_user_section → "# 사용자 정보\n이름: 홍길동"
        ↓
LLMEngine.chat(system_prompt=...) → OpenRouter API
```

---

## 4. 설정 변경 시 서버 재로드 시점

| 설정 항목 | 반영 시점 | 방식 |
|---------|---------|-----|
| `user_nickname` | 즉시 (다음 채팅부터) | `UserProfileManager.update_nickname()` 호출 |
| `character_name` | 즉시 | `CharacterManager._data["name"]` 직접 수정 + 파일 저장 |
| `llm_model` | 즉시 | `LLMEngine.update_model()` → 새 `ChatOpenAI` 인스턴스 생성 |
| `llm_temperature` / `llm_max_tokens` | 즉시 | `LLMEngine._llm` 재생성 |
| `openrouter_api_key` | 즉시 | `LLMEngine.update_api_key()` → 새 인스턴스 생성 |
| `proactive_talk_enabled` | 즉시 | `ProactiveEngine.enabled` 속성 변경 |
| `context_window_size` | 즉시 | `ShortTermMemory._max_size` 변경 |
| 기타 TTS/STT 설정 | 파일 저장만 됨 | 런타임 반영 코드 없음 (서버 재시작 필요) |

**서버는 재시작 없이 대부분의 핵심 설정을 즉시 반영할 수 있다.**

---

## 5. 발견된 문제점

### 문제 1: settings.json의 `user_nickname`과 user_profile.json의 `nickname`이 분리되어 있음

**구조적 이중화:**
- `settings.json` → `character.user_nickname`: 블루투스 설정 응답용
- `user_profile.json` → `nickname`: LLM 프롬프트에 실제 사용되는 값

**초기 동기화 누락:**
서버 시작 시 `settings.json["character"]["user_nickname"]`의 값이 `user_profile.json["nickname"]`으로 **자동 복사되지 않는다.**

- `settings.json` 현재 값: `"user_nickname": "사용자"`
- `user_profile.json` 현재 값: `"nickname": ""`(빈 값)

결과적으로 서버 첫 시작 시, `settings.json`에 닉네임이 설정되어 있어도 LLM 프롬프트에는 빈 문자열(`""`)이 전달된다.

**런타임 블루투스 설정 변경 후에만** 두 파일이 동기화된다.

### 문제 2: `_build_user_section`의 기본값 처리 버그

```python
nickname = user_profile.get("nickname", "사용자")
```

- `user_profile.json`에 `"nickname": ""`이 존재하는 경우, `dict.get()`은 키가 존재하므로 기본값 `"사용자"`를 반환하지 않고 빈 문자열 `""`을 반환한다.
- 결과적으로 LLM 프롬프트에 `"# 사용자 정보\n이름: "` (이름 없음)으로 전달된다.
- 의도한 동작이라면 문제없지만, 실제로는 `"사용자"` 기본값이 적용되도록 의도했을 가능성이 높다.

**수정이 필요하다면:**
```python
nickname = user_profile.get("nickname") or "사용자"
```

### 문제 3: CharacterManager와 ConfigManager의 이중 로드

- `ConfigManager.load()`에서 `character.json`을 `self._character`로 로드한다.
- `ConversationOrchestrator`에서 `CharacterManager(config_dir)`도 별도로 `character.json`을 로드한다.
- 두 곳에서 각각 다른 인스턴스를 유지하므로, `ConfigManager`의 `_character`는 런타임 진화 후 변경된 내용을 반영하지 못한다. (ConfigManager의 `_character`는 블루투스 응답에 사용되지 않으므로 실제 문제는 없음)

---

## 6. 설정 파일 위치 요약

| 파일 | 경로 | 용도 |
|-----|-----|-----|
| `settings.json` | `emotional-chat/config/settings.json` | LLM 모델, API 키, TTS, 닉네임 등 전체 설정 |
| `character.json` | `emotional-chat/config/character.json` | 캐릭터 이름, 성격 특성, 진화 로그 |
| `persona.json` | `emotional-chat/config/persona.json` | 정체성, 배경, 관계, 캐치프레이즈 |
| `user_profile.json` | `emotional-chat/config/user_profile.json` | **LLM에 실제 전달되는** 닉네임 및 알려진 사실 |
