# 서버 코어/LLM/캐릭터 시스템 - 메모리 통합 분석

## 1. 전체 아키텍처 개요

### 1.1 시스템 구성

emotional-chat 서버는 다음과 같은 계층 구조를 가진다:

```
main.py
  └── ConversationOrchestrator (src/core/orchestrator.py)
        ├── 메모리 계층
        │   ├── ShortTermMemory       — 인메모리 deque 기반 대화 히스토리
        │   ├── LongTermMemory        — SQLite + sqlite-vec + FTS5 기반 영구 기억
        │   ├── ConversationStore     — SQLite 기반 영구 대화 로그
        │   ├── UserProfileManager    — JSON 파일 기반 사용자 프로필
        │   ├── EmbeddingClient       — OpenRouter Embedding API 클라이언트
        │   ├── MemorySearchEngine    — FTS5+벡터 하이브리드 검색 엔진
        │   └── MemoryExtractor       — LLM 기반 기억 추출/분류/저장
        │
        ├── LLM 계층
        │   ├── LLMEngine            — OpenRouter API 대화 엔진
        │   ├── PromptBuilder        — 시스템 프롬프트 빌더
        │   └── ResponseParser       — LLM 응답 JSON 파서
        │
        ├── 캐릭터 계층
        │   ├── CharacterManager     — 성격 특성 관리 (character.json)
        │   ├── PersonaManager       — 페르소나 관리 (persona.json)
        │   ├── EvolutionEngine      — 대화 기반 캐릭터 진화
        │   └── ProactiveEngine      — 선제 대화 타이머
        │
        └── 인프라 계층
            ├── EventBus             — 비동기 이벤트 발행/구독
            ├── AppState             — 앱 상태 관리
            ├── ConfigManager        — JSON 설정 파일 관리
            └── BluetoothServer      — RFCOMM 블루투스 서버
```

### 1.2 메모리 유형 분류

| 메모리 유형 | 클래스 | 저장소 | 수명 | 용도 |
|------------|--------|--------|------|------|
| **단기 기억** | `ShortTermMemory` | 인메모리 `deque` | 세션 중 (서버 재시작 시 소멸) | LLM 대화 컨텍스트 윈도우 |
| **장기 기억** | `LongTermMemory` | SQLite `memory.db` | 영구 | 추출된 핵심 정보 (fact, preference, event, summary) |
| **대화 저장소** | `ConversationStore` | SQLite `conversations.db` | 영구 | 전체 대화 로그 (user/assistant 모든 메시지) |
| **사용자 프로필** | `UserProfileManager` | JSON `user_profile.json` | 영구 | 사용자 닉네임, 핵심 사실, 선호도 |
| **캐릭터 데이터** | `CharacterManager` | JSON `character.json` | 영구 | 성격 특성, 관심사, 진화 로그 |
| **페르소나 데이터** | `PersonaManager` | JSON `persona.json` | 영구 | 정체성, 배경, 관계, 캐치프레이즈 |
| **감정 이력** | `deque[str]` | 인메모리 | 세션 중 | 최근 5턴 사용자 감정 변화 |
| **벡터 인덱스** | `vec_memories` | SQLite (sqlite-vec) | 영구 | 임베딩 기반 유사도 검색 |
| **전문 검색 인덱스** | `fts_memories` | SQLite (FTS5) | 영구 | 키워드 기반 전문 검색 |

### 1.3 데이터 흐름 요약

```
사용자 입력 (텍스트/음성)
    │
    ▼
[1] ConversationStore에 user 메시지 저장  ← 영구 대화 로그
    │
    ▼
[2] ShortTermMemory에 user 메시지 추가   ← 인메모리 컨텍스트
    │
    ▼
[3] MemorySearchEngine.search()          ← 장기 기억에서 관련 기억 검색
    │  (FTS5 + sqlite-vec 하이브리드)
    ▼
[4] PromptBuilder.build_system_prompt()  ← 프롬프트에 기억 주입
    │  (캐릭터 + 페르소나 + 사용자 프로필 + 기억 + 감정이력)
    ▼
[5] LLMEngine.chat()                     ← LLM 호출
    │
    ▼
[6] ConversationStore에 assistant 메시지 저장
    │
    ▼
[7] ShortTermMemory에 assistant 메시지 추가
    │
    ▼
[8] 후처리 (비동기 백그라운드)
    ├── 감정 이력 업데이트 (emotion_history.append)
    ├── 캐릭터 진화 (매 evolution_interval 턴)
    ├── 기억 추출 (매 memory_extraction_interval 턴)
    └── 오버플로 이관 (단기 기억 90% 초과 시)
```

---

## 2. 오케스트레이터 분석

### 2.1 대화 처리 파이프라인

`ConversationOrchestrator._process_message()` (orchestrator.py:294-434)가 모든 텍스트/음성 메시지의 핵심 처리 경로이다.

#### 단계별 메모리 접근 상세

**단계 1: ConversationStore 저장 (line 308-313)**
```python
if source != "proactive":
    user_entry = self._conv_store.add("user", source, text)
```
- `ConversationStore.add()`가 SQLite에 user 메시지를 영구 저장
- `source`가 "proactive"인 경우 user 메시지를 저장하지 않음 (선제 대화는 별도 경로)
- 반환된 `user_entry`를 블루투스로 앱에 전송

**단계 2: 단기 기억 추가 (line 316-317)**
```python
self._short_mem.add_user_message(text, source=source)
```
- 인메모리 `deque`에 `{"role": "user", "content": text, "source": source}` 추가
- `deque(maxlen=context_window_size)`이므로 자동으로 오래된 메시지 제거

**단계 3: 장기 기억 검색 (line 322)**
```python
memories = await self._memory_search.search(text, limit=5)
```
- `MemorySearchEngine.search()`가 사용자 입력 텍스트를 기반으로 하이브리드 검색 수행
- FTS5 키워드 검색 + sqlite-vec 벡터 KNN 검색 → RRF 합산
- 최대 5건의 관련 기억 반환

**단계 4: 시스템 프롬프트 빌드 (line 326-332)**
```python
system_prompt = self._prompt_builder.build_system_prompt(
    character=self._char_mgr.to_dict(),
    persona=self._persona_mgr.to_dict(),
    user_profile=self._user_profile.get_profile(),
    memories=memories,
    emotion_history=list(self._emotion_history),
)
```
- 5가지 메모리 소스를 결합하여 시스템 프롬프트 구성
- 각 소스의 상세 내용은 [3.1절 참조](#31-프롬프트-구성과-메모리)

**단계 5: LLM 호출 (line 338-342)**
```python
response = await self._llm.chat(
    user_message=text,
    system_prompt=system_prompt,
    history=self._short_mem.get_history()[:-1],
)
```
- `history=self._short_mem.get_history()[:-1]`: 방금 추가한 user 메시지를 제외한 단기 기억 히스토리 전달
  - 이유: `user_message` 파라미터로 이미 현재 메시지를 전달하므로 중복 방지
- LLM에는 시스템 프롬프트 + 단기 기억 히스토리 + 현재 메시지가 전달됨

**단계 6-7: 응답 저장 (line 347-354)**
```python
assistant_entry = self._conv_store.add("assistant", source, response.text, emotion=response.emotion)
self._short_mem.add_assistant_message(response.text)
```
- ConversationStore에 assistant 응답 영구 저장 (감정 포함)
- ShortTermMemory에 assistant 응답 추가 + 턴 카운트 증가

**단계 8: 후처리 (line 402-417)**
```python
# 감정 이력 업데이트
self._emotion_history.append(response.user_emotion)

# 캐릭터 진화 (매 evolution_interval 턴)
if turn > 0 and turn % self._evolution_interval == 0:
    asyncio.create_task(self._run_evolution())

# 기억 추출 (매 memory_extraction_interval 턴)
if turn > 0 and turn % self._memory_extraction_interval == 0:
    asyncio.create_task(self._run_memory_extraction())

# 오버플로 이관
overflow = self._short_mem.get_overflow_messages()
if overflow:
    asyncio.create_task(self._run_overflow_migration(overflow))
```

### 2.2 메모리 접근 패턴

#### 2.2.1 초기화 시 메모리 설정 (orchestrator.py:69-91)

```python
# Memory
self._short_mem = ShortTermMemory(config.get_section("conversation"))
self._long_mem = LongTermMemory(os.path.join(data_dir, "memory.db"))
self._conv_store = ConversationStore(db_path=os.path.join(data_dir, "conversations.db"))
self._user_profile = UserProfileManager(config_dir)

# Embedding & 하이브리드 검색
self._embedding = EmbeddingClient(settings)
self._memory_search = MemorySearchEngine(self._long_mem, self._embedding)

# Memory Extractor (LangMem 대체)
self._memory_extractor = MemoryExtractor(self._llm, self._embedding, self._long_mem)
self._memory_extraction_interval = config.get("conversation", "memory_extraction_interval") or 5
```

- `ShortTermMemory`: conversation 설정의 `context_window_size`로 초기화 (기본값 20)
- `LongTermMemory`: `data/memory.db` SQLite 파일
- `ConversationStore`: `data/conversations.db` SQLite 파일
- `UserProfileManager`: `config/user_profile.json` 파일
- `MemorySearchEngine`: LongTermMemory + EmbeddingClient 조합
- `MemoryExtractor`: LLMEngine + EmbeddingClient + LongTermMemory 조합

#### 2.2.2 읽기 패턴

| 접근 시점 | 메모리 소스 | 메서드 | 호출 위치 |
|-----------|-----------|--------|---------|
| 메시지 처리 시 | ShortTermMemory | `get_history()`, `get_recent()` | orchestrator.py:341, 681 |
| 메시지 처리 시 | MemorySearchEngine | `search(text, limit=5)` | orchestrator.py:322 |
| 프롬프트 빌드 시 | CharacterManager | `to_dict()` | orchestrator.py:327 |
| 프롬프트 빌드 시 | PersonaManager | `to_dict()` | orchestrator.py:328 |
| 프롬프트 빌드 시 | UserProfileManager | `get_profile()` | orchestrator.py:329 |
| 프롬프트 빌드 시 | emotion_history | `list(self._emotion_history)` | orchestrator.py:331 |
| 선제 대화 시 | ShortTermMemory | `get_recent(5)`, `get_last_user_message()` | proactive_handlers.py:56, 69 |
| 선제 대화 시 | MemorySearchEngine | `search(last_user_msg, limit=3)` | proactive_handlers.py:71 |
| 대화 히스토리 요청 시 | ConversationStore | `get_before()`, `count()`, `has_more()` | orchestrator.py:661-663 |
| 진화 분석 시 | ShortTermMemory | `get_recent(20)` | orchestrator.py:681 |
| 기억 추출 시 | ShortTermMemory | `get_recent(10)` | orchestrator.py:690 |

#### 2.2.3 쓰기 패턴

| 접근 시점 | 메모리 대상 | 메서드 | 호출 위치 |
|-----------|-----------|--------|---------|
| 메시지 수신 시 | ConversationStore | `add("user", ...)` | orchestrator.py:309 |
| 메시지 수신 시 | ShortTermMemory | `add_user_message()` | orchestrator.py:316 |
| LLM 응답 후 | ConversationStore | `add("assistant", ...)` | orchestrator.py:347 |
| LLM 응답 후 | ShortTermMemory | `add_assistant_message()` | orchestrator.py:353 |
| LLM 응답 후 | emotion_history | `append(response.user_emotion)` | orchestrator.py:403 |
| 기억 추출 시 | LongTermMemory | `store()` / `update()` | memory_extractor.py:378/364 |
| 오버플로 이관 시 | LongTermMemory | `store()` / `update()` | memory_extractor.py:378/364 |
| 진화 시 | CharacterManager | `apply_trait_changes()`, `add_interest()`, `add_quirk()` | evolution.py:116-120 |
| 진화 시 | PersonaManager | `apply_updates()` | evolution.py:129 |
| 선제 대화 시 | ConversationStore | `add("assistant", "proactive", ...)` | proactive_handlers.py:93 |
| 선제 대화 시 | ShortTermMemory | `add_assistant_message()` | proactive_handlers.py:98 |

#### 2.2.4 종료 시 메모리 정리 (orchestrator.py:227-230)

```python
self._long_mem.close()
if hasattr(self, '_conv_store'):
    self._conv_store.close()
```

- LongTermMemory와 ConversationStore의 SQLite 연결만 명시적으로 종료
- ShortTermMemory는 인메모리이므로 별도 정리 불필요
- EmbeddingClient의 httpx 클라이언트는 종료하지 않음 (잠재적 리소스 누수)

---

## 3. LLM 엔진 분석

### 3.1 프롬프트 구성과 메모리

`PromptBuilder.build_system_prompt()` (prompts.py:60-99)가 5가지 메모리 소스를 시스템 프롬프트로 조합한다.

#### 프롬프트 구조 (순서대로)

```
# 캐릭터 정보                    ← CharacterManager.to_dict()
이름: 미유
성격 행동 지침:
- warmth(0.71): 친근하고 따뜻한 태도로 대한다
- energy(0.61): 밝고 에너지 넘치게 대화한다
  ... (6개 특성)
말투 스타일: formality: 0.3, verbosity: 0.5, emotionality: 0.7
관심사: 반려동물 관련 행사, AI 윤리
특이 습관: 가끔씩 반려동물 관련 이모티콘 사용

# 페르소나                       ← PersonaManager.to_dict()
정체성: 친근하고 다정한 AI 어시스턴트
배경: 다양한 정보를 학습하고 사용자와의 상호작용을 통해 성장하는 AI
사용자와의 관계: 친한 친구처럼 편안하고 긍정적인 관계
자주 쓰는 표현: 만나서 반가워요!, 궁금하네요!, ...
기본 감정 상태: neutral
선호하는 어휘: 긍정적이고 격려하는 단어, ...
관심 주제: 사용자의 취미 및 관심사, 반려동물, ...

# 사용자 정보                    ← UserProfileManager.get_profile()
이름: {nickname}
알려진 정보: {identity_facts + preference_facts 합산}

# 관련 기억                      ← MemorySearchEngine.search() 결과
- [0.8] 사용자의 반려견 이름은 초코이다
- [0.7] 사용자는 주말에 산책을 좋아한다
  ... (최대 10개)

# 사용자 감정 흐름                ← emotion_history deque
최근 감정 변화: neutral → worried → sad
사용자의 감정 변화를 고려하여 적절하게 반응하라.

# 대화 규칙                      ← 하드코딩
- 한국어로만 대화한다
- 감정을 풍부하게 표현한다
  ...

# 응답 형식 (반드시 JSON)
{"text": "...", "emotion": "...", "user_emotion": "...", "voice_settings": {...}}
```

#### 각 섹션의 메모리 데이터 매핑

| 프롬프트 섹션 | 메모리 소스 | 데이터 필드 |
|-------------|-----------|-----------|
| 캐릭터 정보 | `CharacterManager.to_dict()` | name, traits(6개 수치→행동지침), speech_style, interests, quirks |
| 페르소나 | `PersonaManager.to_dict()` | identity, background, relationship_with_user, catchphrases, emotional_baseline, vocabulary_preferences, topics_of_interest, avoidance_topics |
| 사용자 정보 | `UserProfileManager.get_profile()` | nickname, known_facts (identity_facts + preference_facts 합산) |
| 관련 기억 | `MemorySearchEngine.search()` 결과 | content, importance (최대 10개, `[importance] content` 형식) |
| 감정 흐름 | `emotion_history` (deque, maxlen=5) | 감정 문자열 리스트 (예: "neutral", "happy", "sad") |

#### 메모리가 프롬프트에 포함되는 조건

- **캐릭터 정보**: 항상 포함
- **페르소나**: 항상 포함 (빈 필드는 출력하지 않음)
- **사용자 정보**: 항상 포함 (닉네임 없으면 "사용자" 기본값)
- **관련 기억**: `memories` 리스트가 비어있지 않을 때만 포함 (prompts.py:89-90)
- **감정 흐름**: `emotion_history` 리스트가 비어있지 않을 때만 포함 (prompts.py:93-94)

#### 성격 수치 → 행동 지침 변환 (prompts.py:101-123)

`PromptBuilder._describe_trait()`가 0.0~1.0 수치를 5단계 행동 지침으로 변환한다:

| 수치 범위 | 레벨 |
|----------|------|
| 0.8 이상 | 매우 높음 |
| 0.6~0.8 | 높음 |
| 0.4~0.6 | 보통 |
| 0.2~0.4 | 낮음 |
| 0.2 미만 | 매우 낮음 |

6개 특성(warmth, energy, humor, empathy, curiosity, assertiveness) 각각에 대해 레벨별 구체적 행동 지침이 `_TRAIT_DESCRIPTIONS` 딕셔너리에 정의되어 있다.

### 3.2 응답 파싱과 메모리 추출

#### ResponseParser (response_parser.py)

`ResponseParser.parse()` → `LLMResponse` 데이터클래스:

```python
@dataclass
class LLMResponse:
    text: str                    # 대화 응답 텍스트
    emotion: str = "neutral"     # 캐릭터 감정
    user_emotion: str = "neutral" # 사용자 감정 분석 결과
    voice_settings: dict         # TTS 음성 설정 (pitch_variance, speed)
```

**메모리에 저장되는 필드:**
- `response.text` → ConversationStore에 assistant 메시지로 저장
- `response.text` → ShortTermMemory에 assistant 메시지로 저장
- `response.emotion` → ConversationStore에 emotion 필드로 저장
- `response.user_emotion` → emotion_history deque에 추가

**메모리에 저장되지 않는 필드:**
- `response.voice_settings` → TTS 엔진으로만 전달, 메모리에 미저장

#### MemoryExtractor (memory_extractor.py)

LLM을 사용하여 대화에서 기억할 정보를 추출하고 장기 기억에 저장한다.

**추출 프로세스:**

1. **메시지 정리** (`_clean_messages`): assistant 메시지에서 JSON 래핑 제거 (`**{...}**` 볼드, `{"text": "..."}` JSON)
2. **LLM 추출 요청** (`_build_extraction_prompt`): 대화 텍스트 + 추출 규칙 프롬프트 전송
3. **응답 파싱** (`_parse_extraction_response`): LLM 응답에서 `{"memories": [...]}` 배열 추출
4. **개별 기억 처리** (`_process_single_memory`):
   - 임베딩 벡터 생성 (`EmbeddingClient.embed()`)
   - 중복 검사 (`_check_duplicate()`: 기존 기억과 코사인 유사도 >= 0.9이면 중복)
   - 중복이면 UPDATE (importance는 기존과 새 값 중 큰 값 사용)
   - 신규이면 INSERT

**추출되는 카테고리:**
- `fact`: 사용자에 대한 사실 정보 (이름, 취미, 직업, 가족)
- `preference`: 사용자의 선호도/취향 (좋아하는 것, 싫어하는 것)
- `event`: 중요한 사건/경험 (오늘 일어난 일, 특별한 경험)
- `summary`: 대화의 핵심 요약

**중요도 기준 (importance):**
- 0.9~1.0: 사용자 정체성 핵심 정보
- 0.7~0.8: 중요한 사실/선호도
- 0.5~0.6: 일시적 사건, 일반 대화
- 0.3~0.4: 가벼운 대화 요약

---

## 4. 캐릭터/페르소나 시스템

### 4.1 캐릭터 진화와 메모리

#### EvolutionEngine (evolution.py)

`EvolutionEngine.evolve()` 메서드가 대화 분석을 통해 캐릭터를 점진적으로 변화시킨다.

**트리거 조건** (orchestrator.py:407-408):
```python
if turn > 0 and turn % self._evolution_interval == 0:
    asyncio.create_task(self._run_evolution())
```
- `evolution_interval` 설정값(기본 10턴)마다 비동기로 실행

**진화 프로세스:**

1. **대화 수집**: `ShortTermMemory.get_recent(20)`으로 최근 20개 메시지 가져옴
2. **진화 분석 프롬프트 생성** (`_build_evolution_prompt`):
   - 현재 캐릭터 traits(JSON) + 현재 페르소나(JSON) + 최근 대화 텍스트
   - LLM에 성격 변화 제안 요청
3. **LLM 호출**: `raw_chat()`으로 JSON 응답 수신
4. **변화 적용** (`_apply_changes`):
   - `trait_changes`: 각 특성의 delta 값 (최대 +-0.05 클램핑, 프롬프트에서는 +-0.03 요청)
   - `new_interests`: 새 관심사 추가 → `CharacterManager.add_interest()`
   - `new_quirks`: 새 특이 습관 추가 → `CharacterManager.add_quirk()`
   - `persona_updates`: 페르소나 필드 업데이트 → `PersonaManager.apply_updates()`
   - 진화 로그 기록 → `CharacterManager.add_evolution_log()` (최대 100개 유지)

**메모리와의 관계:**
- 진화의 **입력**은 ShortTermMemory(단기 기억)의 최근 대화
- 진화의 **출력**은 CharacterManager와 PersonaManager에 저장
- 저장된 변화는 다음 프롬프트 빌드 시 반영됨 (간접적으로 LLM 응답에 영향)
- 장기 기억(LongTermMemory)은 진화 프로세스에서 직접 사용하지 않음

#### CharacterManager (character.py)

- `character.json` 파일에 영구 저장
- `to_dict()`: 프롬프트용 데이터 반환 (evolution_log 제외)
- `add_evolution_log()`: 진화 로그 추가 (최대 100개, 초과 시 오래된 것 제거)
- 실제 character.json 예시에서 traits는 이미 기본값(0.5)에서 진화한 상태:
  - warmth: 0.71, empathy: 0.82, curiosity: 0.71 등

#### PersonaManager (persona.py)

- `persona.json` 파일에 영구 저장
- `to_dict()`: 프롬프트용 데이터 반환 (evolution_log 제외)
- `apply_updates()`: 여러 필드를 한 번에 업데이트 (evolution_log 제외)
- 진화 엔진을 통해 identity, background, catchphrases 등이 변경될 수 있음

### 4.2 선제적 대화와 메모리

#### ProactiveEngine (proactive.py)

선제 대화 엔진 자체는 메모리에 접근하지 않는다. 타이머 기반으로 트리거 콜백만 호출한다.

**트리거 조건:**
- `silence_timeout_seconds`(기본 60초) 동안 침묵 + 랜덤 지연(30~120초)
- `proactive_talk_enabled` 설정이 true일 때만 동작

#### ProactiveHandlersMixin (proactive_handlers.py)

실제 선제 대화 처리는 이 믹스인에서 수행되며, 메모리를 적극 활용한다.

**메모리 접근 패턴:**

1. **최근 대화 요약 (읽기)** (line 56-58):
   ```python
   recent = self._short_mem.get_recent(5)
   summary = " / ".join(m["content"][:20] for m in recent) if recent else ""
   ```

2. **장기 기억 검색 (읽기)** (line 69-72):
   ```python
   last_user_msg = self._short_mem.get_last_user_message() or ""
   memories = await self._memory_search.search(last_user_msg, limit=3) if last_user_msg else []
   ```
   - 마지막 사용자 메시지를 기반으로 관련 기억 3건 검색
   - 사용자 메시지가 없으면 빈 리스트

3. **프롬프트 빌드 (읽기)** (line 76-83):
   - `build_system_prompt()`와 동일한 5가지 메모리 소스 사용
   - 추가로 선제 대화 컨텍스트 문자열 append

4. **응답 저장 (쓰기)** (line 93-98):
   - ConversationStore에 assistant 메시지 저장 (source="proactive")
   - ShortTermMemory에 assistant 메시지만 추가 (**user 메시지 저장 안 함** - 히스토리 오염 방지)

5. **감정 이력 업데이트 (쓰기)** (line 128):
   ```python
   self._emotion_history.append(response.user_emotion)
   ```

**히스토리 오염 방지 설계:**
- `_process_message()`는 user 메시지도 ShortTermMemory에 저장하지만
- `_process_proactive_message()`는 assistant 응답만 저장하고 "(먼저 말 걸기)"라는 트리거 텍스트를 히스토리에 남기지 않음

---

## 5. 이벤트 시스템과 메모리

### 5.1 Events 클래스 (events.py)

이벤트 시스템에는 메모리 전용 이벤트가 **없다**. 메모리 관련 작업은 모두 직접 메서드 호출로 처리된다.

**메모리와 간접적으로 관련된 이벤트:**

| 이벤트 | 메모리 관련성 | 설명 |
|--------|------------|------|
| `AI_RESPONSE` | 간접 | 응답 후 발행됨. 감정 이력 업데이트, 기억 추출 등은 이 이벤트 이후 수행 |
| `BT_CONNECTED` | 간접 | 연결 시 `_send_conversation_history()` 호출 → ConversationStore 읽기 |
| `STATE_CHANGED` | 없음 | 앱 상태 변경만 알림 |
| `PROACTIVE_TALK` | 정의만 존재 | 실제로 발행되지 않음 (ProactiveEngine은 콜백 방식) |

### 5.2 이벤트와 메모리의 관계

현재 아키텍처에서 메모리 작업은 이벤트 버스를 통하지 않고 오케스트레이터 내부에서 직접 호출된다. 이는 다음을 의미한다:

1. **메모리 변경을 외부 모듈이 감지할 방법이 없다** - 예를 들어 기억이 추출/저장되었을 때 이벤트가 발행되지 않음
2. **메모리 관련 이벤트를 추가하면** 기억 추출 완료, 진화 완료 등을 외부에서 구독 가능
3. **잠재적 이벤트 후보**: `MEMORY_EXTRACTED`, `MEMORY_STORED`, `MEMORY_DELETED`, `EVOLUTION_COMPLETED`

---

## 6. 메모리 의존성 관계도

### 6.1 모듈별 메모리 의존성 맵

```
ConversationOrchestrator (orchestrator.py)
  ├── ShortTermMemory (읽기/쓰기)
  │     ├── add_user_message()        — 메시지 수신 시
  │     ├── add_assistant_message()   — LLM 응답 후
  │     ├── get_history()             — LLM 호출 시 히스토리 전달
  │     ├── get_recent(20)            — 진화 분석 입력
  │     ├── get_recent(10)            — 기억 추출 입력
  │     ├── get_overflow_messages()   — 오버플로 감지
  │     └── turn_count                — 진화/기억추출 주기 판단
  │
  ├── LongTermMemory (간접: MemorySearchEngine, MemoryExtractor 경유)
  │     └── close()                   — 종료 시 직접 호출
  │
  ├── ConversationStore (읽기/쓰기)
  │     ├── add("user", ...)          — 메시지 수신 시
  │     ├── add("assistant", ...)     — LLM 응답 후
  │     ├── get_before(), count(), has_more() — 히스토리 요청 시
  │     └── close()                   — 종료 시
  │
  ├── UserProfileManager (읽기)
  │     └── get_profile()             — 프롬프트 빌드 시
  │
  ├── CharacterManager (읽기)
  │     └── to_dict()                 — 프롬프트 빌드 시
  │
  ├── PersonaManager (읽기)
  │     └── to_dict()                 — 프롬프트 빌드 시
  │
  ├── MemorySearchEngine (읽기)
  │     └── search(text, limit)       — 메시지 처리 시, 선제 대화 시
  │
  ├── MemoryExtractor (쓰기)
  │     ├── extract_and_store()       — 기억 추출 시
  │     └── migrate_overflow()        — 오버플로 이관 시
  │
  └── emotion_history (읽기/쓰기)
        ├── append(user_emotion)      — LLM 응답 후
        └── list(self._emotion_history) — 프롬프트 빌드 시

ProactiveHandlersMixin (proactive_handlers.py)
  ├── ShortTermMemory (읽기)
  │     ├── get_recent(5)             — 선제 대화 컨텍스트
  │     ├── get_last_user_message()   — 기억 검색 쿼리
  │     ├── get_history()             — LLM 호출 시 히스토리 전달
  │     └── add_assistant_message()   — 선제 대화 응답 저장 (쓰기)
  │
  ├── MemorySearchEngine (읽기)
  │     └── search(last_user_msg, limit=3)
  │
  ├── ConversationStore (쓰기)
  │     └── add("assistant", "proactive", ...)
  │
  └── emotion_history (쓰기)
        └── append(user_emotion)

MemorySearchEngine (memory_search.py)
  ├── LongTermMemory (읽기)
  │     ├── _conn (직접 SQLite 접근: FTS5 쿼리, vec_memories 쿼리)
  │     └── get_by_importance()       — 폴백 시
  │
  └── EmbeddingClient (읽기)
        └── embed(query_text)         — 벡터 검색용 임베딩 생성

MemoryExtractor (memory_extractor.py)
  ├── LLMEngine (읽기)
  │     └── raw_chat()                — 기억 추출 LLM 호출
  │
  ├── EmbeddingClient (읽기)
  │     └── embed(content)            — 기억별 임베딩 생성
  │
  └── LongTermMemory (읽기/쓰기)
        ├── store()                   — 신규 기억 저장
        ├── update()                  — 중복 기억 업데이트
        └── get_all(limit=100)        — 중복 검사용 기존 기억 조회

EvolutionEngine (evolution.py)
  ├── CharacterManager (읽기/쓰기)
  │     ├── to_dict()                 — 진화 프롬프트 입력
  │     ├── apply_trait_changes()     — 성격 변화 적용
  │     ├── add_interest()            — 관심사 추가
  │     ├── add_quirk()               — 습관 추가
  │     └── add_evolution_log()       — 진화 로그 기록
  │
  ├── PersonaManager (읽기/쓰기)
  │     ├── to_dict()                 — 진화 프롬프트 입력
  │     └── apply_updates()           — 페르소나 업데이트
  │
  └── LLMEngine (읽기)
        └── raw_chat()                — 진화 분석 LLM 호출

PromptBuilder (prompts.py) — 순수 함수, 자체 상태 없음
  입력 파라미터를 통해 모든 메모리 데이터를 수신:
  ├── character (dict)              ← CharacterManager.to_dict()
  ├── persona (dict)                ← PersonaManager.to_dict()
  ├── user_profile (dict)           ← UserProfileManager.get_profile()
  ├── memories (list[dict])         ← MemorySearchEngine.search()
  └── emotion_history (list[str])   ← emotion_history deque
```

### 6.2 데이터 흐름 방향 요약

```
[쓰기 방향]
사용자 입력 ──→ ShortTermMemory ──(overflow)──→ MemoryExtractor ──→ LongTermMemory
           ──→ ConversationStore
LLM 응답   ──→ ShortTermMemory
           ──→ ConversationStore
           ──→ emotion_history
주기적     ──→ MemoryExtractor ──→ LongTermMemory
           ──→ EvolutionEngine ──→ CharacterManager, PersonaManager

[읽기 방향]
LLM 호출   ←── ShortTermMemory (히스토리)
           ←── MemorySearchEngine ←── LongTermMemory (관련 기억)
           ←── CharacterManager (성격)
           ←── PersonaManager (페르소나)
           ←── UserProfileManager (사용자 정보)
           ←── emotion_history (감정 흐름)
```

---

## 7. 설정(Config) 분석

### 7.1 메모리 관련 설정값

#### settings.json의 conversation 섹션

| 설정 키 | 기본값 | 현재값 | 영향 범위 |
|---------|-------|--------|---------|
| `context_window_size` | 20 | 20 | `ShortTermMemory._history` deque의 maxlen. 이 값이 작으면 LLM에 전달되는 대화 컨텍스트가 줄어들고, 오버플로 이관이 더 자주 발생함 |
| `memory_extraction_interval` | 5 | 5 | 매 N턴마다 기억 추출 실행. 값이 작으면 API 호출 빈도 증가 |
| `evolution_interval` | 10 | 10 | 매 N턴마다 캐릭터 진화 실행. 값이 작으면 성격이 빠르게 변함 |
| `silence_timeout_seconds` | 60 | 60 | 선제 대화 트리거까지 침묵 시간 |
| `proactive_talk_min_delay` | 30 | 30 | 선제 대화 최소 랜덤 지연 |
| `proactive_talk_max_delay` | 120 | 120 | 선제 대화 최대 랜덤 지연 |
| `proactive_talk_enabled` | true | false | 선제 대화 활성화 여부 |

#### settings.json의 memory_llm 섹션

| 설정 키 | 기본값 | 현재값 | 영향 범위 |
|---------|-------|--------|---------|
| `temperature` | 0.3 | 0.3 | 기억 추출/진화 분석용 LLM 호출 시 사용 (현재 코드에서는 미사용 - LLMEngine은 llm 섹션의 설정만 사용) |
| `max_tokens` | 1500 | 1500 | 동일 (현재 코드에서 미사용) |

**주의**: `memory_llm` 설정은 ConfigManager의 DEFAULT_SETTINGS에 정의되어 있으나, 실제로 `MemoryExtractor`와 `EvolutionEngine`은 동일한 `LLMEngine` 인스턴스를 공유하므로 `llm` 섹션의 설정(temperature=0.8, max_tokens=500)이 적용된다. `memory_llm` 설정은 **사실상 사문화된 설정**이다.

#### settings.json의 embedding 섹션

| 설정 키 | 기본값 | 현재값 | 영향 범위 |
|---------|-------|--------|---------|
| `model` | `openai/text-embedding-3-large` | `openai/text-embedding-3-large` | 임베딩 모델. 벡터 차원과 품질에 직접 영향 |
| `dimensions` | 3072 | 3072 | 임베딩 벡터 차원 수. LongTermMemory의 vec_memories 테이블 차원과 일치해야 함 |
| `batch_size` | 20 | 20 | 배치 임베딩 요청 시 한 번에 처리할 텍스트 수 |

### 7.2 런타임 설정 변경과 메모리 영향

`_apply_live_setting()` (orchestrator.py:600-639)에서 메모리 관련 설정 변경 시 즉시 반영되는 항목:

| BT 설정 키 | 런타임 반영 동작 |
|-----------|---------------|
| `context_window_size` | `self._short_mem._max_size = int(value)` — deque maxlen 직접 변경 (**주의: deque의 maxlen은 생성 후 변경 불가하므로 _max_size만 변경되고 실제 deque 크기는 변하지 않음**) |
| `evolution_interval` | `self._evolution_interval = int(value)` — 다음 턴부터 적용 |
| `memory_extraction_interval` | `self._memory_extraction_interval = int(value)` — 다음 턴부터 적용 |
| `user_nickname` | `self._user_profile.update_nickname(str(value))` — 프로필 파일 즉시 저장 |

### 7.3 데이터 파일 경로

| 파일 | 경로 | 역할 |
|------|------|------|
| `memory.db` | `data/memory.db` | LongTermMemory (memories + vec_memories + fts_memories) |
| `conversations.db` | `data/conversations.db` | ConversationStore (conversation_entries) |
| `settings.json` | `config/settings.json` | 전체 설정 |
| `character.json` | `config/character.json` | 캐릭터 성격/관심사/진화로그 |
| `persona.json` | `config/persona.json` | 페르소나 정체성/배경/캐치프레이즈 |
| `user_profile.json` | `config/user_profile.json` | 사용자 닉네임/핵심사실/선호도 |

---

## 8. 메모리 관리 기능 추가 시 영향 범위 분석

### 8.1 기억 삭제 시 영향 범위

LongTermMemory에서 기억을 삭제할 경우:

| 영향 모듈 | 영향 수준 | 상세 |
|----------|---------|------|
| `LongTermMemory.delete()` | **직접** | memories + vec_memories + fts_memories 3개 테이블에서 모두 삭제 필요. 이미 구현됨. |
| `MemorySearchEngine.search()` | **간접 - 자동 반영** | 삭제된 기억은 FTS5/벡터 검색 결과에서 자동으로 제외됨 |
| `MemoryExtractor._check_duplicate()` | **간접 - 자동 반영** | `get_all(limit=100)` 결과에서 삭제된 기억이 빠지므로 동일 내용이 재추출될 수 있음 |
| `PromptBuilder._build_memories_section()` | **간접 - 자동 반영** | 검색 결과에 포함되지 않으므로 프롬프트에 포함되지 않음 |
| `ShortTermMemory` | **영향 없음** | 장기 기억과 독립된 인메모리 저장소 |
| `ConversationStore` | **영향 없음** | 대화 로그는 장기 기억과 별개 |

**잠재적 부작용:**
- 삭제된 기억과 유사한 내용이 다음 `extract_and_store()` 시 중복 검사를 통과하여 재저장될 수 있음
- 사용자가 의도적으로 삭제한 기억이 다시 추출되는 문제 → "삭제 마커" 또는 "블랙리스트" 메커니즘 필요

### 8.2 기억 수정 시 영향 범위

LongTermMemory에서 기억을 수정할 경우:

| 영향 모듈 | 영향 수준 | 상세 |
|----------|---------|------|
| `LongTermMemory.update()` | **직접** | memories 테이블 UPDATE + vec_memories 재생성 + fts_memories 재생성. 이미 구현됨. |
| `MemorySearchEngine.search()` | **간접 - 자동 반영** | 수정된 content/embedding으로 검색 결과가 달라짐 |
| `PromptBuilder` | **간접 - 자동 반영** | 수정된 content가 프롬프트에 반영됨 |

**수정 시 임베딩 재생성 필요:**
- content를 수정하면 기존 임베딩이 새 content와 일치하지 않음
- `LongTermMemory.update()`에 새 embedding을 함께 전달해야 함
- 외부에서 `EmbeddingClient.embed(new_content)` → `serialize_f32()` → `update(embedding=...)` 호출 필요

### 8.3 ConversationStore 삭제 시 영향 범위

| 영향 모듈 | 영향 수준 | 상세 |
|----------|---------|------|
| `ConversationStore` | **직접** | SQLite에서 엔트리 삭제. 현재 delete 메서드 미구현 |
| `_send_conversation_history()` | **간접 - 자동 반영** | 삭제된 엔트리는 히스토리 전송에서 제외됨 |
| `ShortTermMemory` | **영향 없음** | 인메모리 히스토리와 독립 |
| `LongTermMemory` | **영향 없음** | 이미 추출된 기억은 별개 저장소 |

### 8.4 사용자 프로필 수정 시 영향 범위

| 영향 모듈 | 영향 수준 | 상세 |
|----------|---------|------|
| `UserProfileManager` | **직접** | `user_profile.json` 파일 업데이트 |
| `PromptBuilder._build_user_section()` | **간접 - 즉시 반영** | 다음 LLM 호출 시 수정된 프로필이 프롬프트에 포함 |
| `MemoryExtractor` | **영향 없음** | 현재 UserProfile을 직접 참조하지 않음 |

### 8.5 메모리 관리 API 설계 시 고려사항

#### 필요한 API 목록

1. **기억 목록 조회**: `LongTermMemory.get_all()` 또는 `get_by_category()` — 이미 구현됨
2. **기억 검색**: `MemorySearchEngine.search()` — 이미 구현됨
3. **기억 삭제**: `LongTermMemory.delete()` — 이미 구현됨
4. **기억 수정**: `LongTermMemory.update()` — 이미 구현됨, 단 외부에서 임베딩 재생성 필요
5. **전체 기억 삭제**: `LongTermMemory.clear_all()` — 이미 구현됨
6. **대화 로그 조회**: `ConversationStore.get_recent()`, `get_before()` — 이미 구현됨
7. **대화 로그 삭제**: 미구현 — 추가 필요
8. **사용자 프로필 조회/수정**: `UserProfileManager` — 이미 구현됨
9. **캐릭터 상태 조회/리셋**: `CharacterManager` — 조회는 구현됨, 리셋은 미구현

#### 블루투스 프로토콜 연동

현재 블루투스 프로토콜에는 메모리 관리 메시지 타입이 없다. 앱에서 메모리를 관리하려면:
1. 새로운 BT 메시지 타입 정의 (예: `memory_list`, `memory_delete`, `memory_update`)
2. `MessageHandler`에 콜백 추가
3. `ConversationOrchestrator`에 핸들러 메서드 추가
4. `MessageProtocol`에 응답 메시지 포맷 추가

#### 영향 범위 요약 다이어그램

```
[메모리 삭제 API]
  └── LongTermMemory.delete(id)
        ├── memories 테이블 DELETE
        ├── vec_memories 테이블 DELETE
        ├── fts_memories 테이블 DELETE
        └── 부작용: MemoryExtractor가 동일 내용 재추출 가능
              └── 해결: 삭제 블랙리스트 or 삭제 마커 필요

[기억 수정 API]
  └── LongTermMemory.update(id, content, importance, embedding)
        ├── memories 테이블 UPDATE
        ├── vec_memories 테이블 재생성
        ├── fts_memories 테이블 재생성
        └── 전제: EmbeddingClient.embed(new_content) 호출 필요
              └── 비동기 처리 필요 (API 호출)

[대화 로그 삭제 API] (미구현)
  └── ConversationStore.delete(id) — 추가 구현 필요
        ├── conversation_entries 테이블 DELETE
        └── 부작용 없음 (다른 모듈은 ConversationStore를 참조하지 않음)

[전체 초기화 API]
  └── 다음 모듈들을 동시에 초기화해야 완전한 리셋:
        ├── LongTermMemory.clear_all()
        ├── ConversationStore — clear_all 미구현, 추가 필요
        ├── ShortTermMemory.clear()
        ├── UserProfileManager — 리셋 미구현, 추가 필요
        ├── CharacterManager — 리셋 미구현, 추가 필요
        ├── PersonaManager — 리셋 미구현, 추가 필요
        └── emotion_history.clear()
```

### 8.6 현재 LongTermMemory API 완성도

| 메서드 | 상태 | 용도 |
|--------|------|------|
| `store()` | 구현됨 | 기억 생성 (memories + vec_memories + fts_memories 동시 저장) |
| `get_by_importance()` | 구현됨 | 중요도순 조회 (access_count 업데이트 포함) |
| `get_by_category()` | 구현됨 | 카테고리별 조회 |
| `get_all()` | 구현됨 | 전체 조회 (limit 지원) |
| `update()` | 구현됨 | 기존 기억 수정 (embedding 재생성 포함) |
| `delete()` | 구현됨 | 기억 삭제 (3개 테이블 동시 삭제) |
| `clear_all()` | 구현됨 | 전체 삭제 |
| `close()` | 구현됨 | DB 연결 종료 |

모든 기본 CRUD 연산이 이미 구현되어 있으므로, 메모리 관리 API를 오케스트레이터 레벨에서 노출하는 것은 상대적으로 용이하다. 단, 임베딩 재생성(수정 시)과 재추출 방지(삭제 시)에 대한 추가 로직이 필요하다.
