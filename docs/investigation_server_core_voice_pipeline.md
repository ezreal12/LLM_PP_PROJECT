# 서버 코어 및 음성 파이프라인 심층 분석 보고서

> 작성일: 2026-03-17
> 목적: 음성 채팅과 텍스트 채팅 통합을 위한 현재 아키텍처 분석

---

## 1. 현재 음성 파이프라인 전체 흐름

### 1.1 파이프라인 시작: 마이크 ON

앱에서 마이크 ON 요청이 들어오면 음성 파이프라인이 시작된다.

```
Android → BT(mic_control) → MessageHandler → Orchestrator._on_mic_control() → _voice_loop()
```

**상세 코드 흐름:**

1. **BT 메시지 수신**: `handler.py:86-91` — `_handle_mic_control(msg)` → `msg.get("enabled")` 추출
2. **마이크 상태 변경**: `orchestrator.py:439-462` — `_on_mic_control(enabled)`
   - `app_state.set_mic(enabled)` 호출 (`app.py:60-65`)
   - `enabled=True`이면 `asyncio.create_task(self._voice_loop())` 생성 (`:452`)
   - `enabled=False`이면 task 취소 + `recorder.stop()` (`:454-458`)
   - 마이크 상태 변경 후 Status 메시지를 BT로 전송 (`:461-462`)

### 1.2 음성 루프: `_voice_loop()` (orchestrator.py:464-498)

마이크 ON 상태에서 무한 반복 실행되는 핵심 루프.

```python
while self._app_state.mic_enabled:
    # 1. 녹음 (VAD 기반)
    wav_bytes = await self._recorder.record_until_silence()
    # 2. STT
    text = await self._stt.transcribe(wav_bytes)
    # 3. voice_transcript 전송 (앱에 전사 결과 표시)
    await self._bt_server.send(MessageProtocol.make_voice_transcript(text))
    # 4. LLM 처리 + TTS + 재생
    await self._on_voice_chat(text)
```

### 1.3 단계별 상세 분석

#### Step 1: Mic → VAD 기반 녹음 (`recorder.py:148-193`)

- **`record_until_silence()`**: 마이크 스트림을 열고 VAD(Voice Activity Detection)로 발화 시작/종료 감지
- `start()` (`:72-88`): `sounddevice.InputStream` 오픈 (16kHz, 1ch, int16, 480 sample blocksize)
- `read_frame()` (`:102-113`): 1프레임(30ms) 읽기, `run_in_executor`로 비동기 래핑 (`:166`)
- `_is_speech(frame)` (`:62-70`): `webrtcvad.Vad.is_speech()` 호출
- **발화 감지 로직** (`:163-180`):
  - `speech_detected=False` 상태에서 음성 프레임 → `speech_detected=True`
  - 음성 감지 후 침묵이 `silence_threshold` 프레임 연속 → 발화 종료
  - `silence_threshold` = `silence_threshold_ms / 1000 * (sample_rate / 480)` (`:143-146`)
  - 기본값: 800ms → 약 26.7프레임
  - 최대 녹음: `max_recording_seconds` (기본 30초) → 약 1000프레임
- `frames_to_wav(frames)` (`:127-136`): 프레임 리스트를 WAV 바이트로 변환
- 반환: WAV bytes 또는 None

#### Step 2: STT — Whisper API (`stt_whisper.py:35-62`)

- **`transcribe(wav_bytes)`**: WAV 바이트를 OpenAI Whisper API로 전사
- `run_in_executor`로 동기 API 호출을 비동기 래핑 (`:51-53`)
- `_transcribe_sync(wav_bytes)` (`:64-76`):
  - `io.BytesIO(wav_bytes)` → `audio_file.name = "recording.wav"` 설정
  - `client.audio.transcriptions.create(model="whisper-1", file=audio_file, language="ko")`
  - 빈 텍스트면 None 반환
- 반환: `str` (전사 텍스트) 또는 None

#### Step 3: voice_transcript 전송 (`orchestrator.py:482-485`)

- `MessageProtocol.make_voice_transcript(text)` (`:158-159`): `{"type": "voice_transcript", "text": text, "source": "user"}`
- 앱에 전사 결과를 먼저 표시 (사용자가 자신이 말한 내용을 확인)

#### Step 4: LLM 처리 (`orchestrator.py:500-581` — `_on_voice_chat()`)

- `_on_voice_chat(text)`: 음성 전용 LLM 처리 함수
- **상세 흐름** (아래 5장에서 텍스트 채팅과의 차이점 분석):
  1. `short_mem.add_user_message(text)` (`:508`)
  2. `long_mem.get_by_importance(limit=5)` (`:512`)
  3. `prompt_builder.build_system_prompt(...)` (`:514-518`)
  4. `llm.chat(user_message=text, system_prompt=..., history=...)` (`:521-525`)
  5. `short_mem.add_assistant_message(response.text)` (`:527`)
  6. BT로 `chat_response` 전송 (`:530-532`)
  7. TTS 재생 (`:541-553`)
  8. 백그라운드 태스크 (진화, 기억 추출) (`:556-566`)

#### Step 5: TTS — Gemini API (`tts_gemini.py:52-109`)

- **`synthesize(text, emotion, voice_settings)`**:
  - `EMOTION_TO_INSTRUCTION` dict로 감정별 프롬프트 접두사 생성 (`:16-23`)
  - 예: `emotion="happy"` → `"밝고 즐거운 톤으로 다음을 말하세요: {text}"`
  - `client.models.generate_content()` 호출 (`:83-96`):
    - `response_modalities=["AUDIO"]`
    - `speech_config` → `voice_name` (기본 "Aoede")
  - 응답에서 `inline_data.data` (raw PCM) 추출 (`:98-99`)
  - `_pcm_to_wav(data, sample_rate=24000)` (`:111-119`): PCM → WAV 변환
- 반환: WAV bytes 또는 None

#### Step 6: Speaker 재생 (`player.py:34-71`)

- **`play_wav(wav_bytes)`**:
  - `wave.open()` → sample_rate, raw_data, sample_width 추출 (`:38-43`)
  - `numpy` 배열로 변환 (`:44-52`)
  - `run_in_executor(None, self._play_blocking, ...)` (`:64-67`)
  - `_play_blocking()` (`:94-99`): `sounddevice.play()` + `sd.wait()`

### 1.4 전체 파이프라인 다이어그램

```
[Mic] ──(sounddevice)──→ [AudioRecorder.record_until_silence()]
                              │  VAD로 발화 감지 (webrtcvad)
                              │  WAV bytes 생성
                              ▼
                         [WhisperSTT.transcribe()]
                              │  OpenAI Whisper API
                              │  text 반환
                              ▼
                    [BT → voice_transcript 전송]  ← 앱에 전사 결과 먼저 표시
                              │
                              ▼
                    [_on_voice_chat(text)]
                              │
                    ┌─────────┴──────────┐
                    │                    │
             [ShortTermMemory]    [LongTermMemory]
             add_user_message     get_by_importance
                    │                    │
                    └─────────┬──────────┘
                              │
                    [PromptBuilder.build_system_prompt()]
                              │
                    [LLMEngine.chat()]  ← OpenRouter API
                              │
                    [ResponseParser.parse()]  → LLMResponse(text, emotion, voice_settings)
                              │
                    ┌─────────┴──────────┐
                    │                    │
             [BT → chat_response]  [GeminiTTS.synthesize()]
             text + emotion              │  감정별 TTS 프롬프트
                                         │  WAV bytes 반환
                                         ▼
                                   [AudioPlayer.play_wav()]
                                         │  sounddevice.play()
                                         ▼
                                      [Speaker]
```

---

## 2. 현재 텍스트 채팅 처리 흐름

### 2.1 메시지 수신 경로

```
Android → BT(chat) → BluetoothServer.on_message → MessageHandler.handle()
→ _handle_chat() → orchestrator._on_chat(text)
```

**상세 코드 흐름:**

1. **BT 데이터 수신**: `protocol.py:100-129` — `MessageProtocol.feed(data)` → JSON 파싱, `{"type": "chat", "text": "..."}` 추출
2. **메시지 라우팅**: `handler.py:62-76` — `handle(msg)` → `msg.get("type")` → `_handlers["chat"]` 호출
3. **채팅 핸들러**: `handler.py:93-98` — `_handle_chat(msg)` → `msg.get("text")` → `on_chat(text)` 콜백
4. **핵심 처리**: `orchestrator.py:324-422` — `_on_chat(text)`

### 2.2 `_on_chat(text)` 상세 흐름 (orchestrator.py:324-422)

```python
async def _on_chat(self, text: str) -> None:
    # 상태 변경: THINKING
    await self._app_state.set_status(AppStatus.THINKING)            # :327

    # 1. 단기 기억에 사용자 메시지 추가
    self._short_mem.add_user_message(text)                          # :333

    # 2. 장기 기억에서 관련 기억 조회
    memories = self._long_mem.get_by_importance(limit=5)            # :338

    # 3. 시스템 프롬프트 조합
    system_prompt = self._prompt_builder.build_system_prompt(...)   # :341-346

    # 4. LLM 호출
    response = await self._llm.chat(                                # :349-353
        user_message=text,
        system_prompt=system_prompt,
        history=self._short_mem.get_history()[:-1],
    )

    # 5. 단기 기억에 어시스턴트 응답 추가
    self._short_mem.add_assistant_message(response.text)            # :356

    # 6. BT로 응답 전송
    await self._bt_server.send(                                     # :359-363
        MessageProtocol.make_chat_response(response.text, response.emotion)
    )

    # 7. 이벤트 발행: AI_RESPONSE
    await self._event_bus.emit(Events.AI_RESPONSE, {...})           # :368-371

    # (조건부) TTS 재생: 마이크 ON 상태에서 텍스트 채팅 시에도 음성 출력
    if self._tts and self._player and self._app_state.mic_enabled:  # :374
        audio_bytes = await self._tts.synthesize(...)               # :379-381
        if audio_bytes:
            await self._player.play_wav(audio_bytes)                # :383

    # 8. 진화 체크 (N턴마다)
    # 9. 선제 대화 타이머 리셋
    # 10. 기억 추출 (N턴마다)
    # 11. 단기→장기 이관
```

### 2.3 응답 전송 형식

- `MessageProtocol.make_chat_response(text, emotion)` → `{"type": "chat_response", "text": "...", "emotion": "happy"}`
- `protocol.py:142-143`

---

## 3. 메시지 모델 구조

### 3.1 메시지 데이터 형식 (공통)

음성과 텍스트 모두 동일한 형식으로 ShortTermMemory에 저장된다:

```python
{"role": "user", "content": "사용자 메시지 텍스트"}
{"role": "assistant", "content": "어시스턴트 응답 텍스트"}
```

**핵심 문제**: 메시지에 `source` (음성/텍스트) 구분 필드가 없다. 음성 입력이든 텍스트 입력이든 동일한 `{"role": "user", "content": text}` 형태로 저장된다.

### 3.2 ShortTermMemory 구조 (`short_term.py`)

```python
class ShortTermMemory:
    _window_size: int          # 기본 20 (context_window_size)
    _history: deque[dict]      # maxlen=_window_size, 고정 크기 deque
    _turn_count: int           # assistant 메시지 추가 시 증가
```

- **저장 방식**: `deque(maxlen=20)` — 최대 20개 메시지 유지, 초과 시 FIFO 자동 제거
- **턴 카운트**: `_turn_count` — `add_assistant_message()` 호출 시만 증가 (`:38`)
  - 진화 체크, 기억 추출 등의 주기 판단에 사용
- **주요 메서드**:
  - `add_user_message(content)` (`:30-33`): user 메시지 추가
  - `add_assistant_message(content)` (`:35-39`): assistant 메시지 추가 + turn 증가
  - `get_history()` (`:41-43`): 전체 히스토리 반환 (list로 변환)
  - `get_recent(n)` (`:45-48`): 최근 N개
  - `get_overflow_messages()` (`:56-60`): 용량 90% 이상 시 가장 오래된 5개 반환 (장기 이관용)
  - `get_last_user_message()` (`:67-72`): 마지막 user 메시지

### 3.3 LongTermMemory 구조 (`long_term.py`)

SQLite 기반 영구 저장소.

```sql
CREATE TABLE memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,        -- fact, preference, event, summary
    content TEXT NOT NULL,          -- 기억 내용 (텍스트)
    importance REAL DEFAULT 0.5,    -- 중요도 0.0~1.0
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_accessed TIMESTAMP,
    access_count INTEGER DEFAULT 0
);
```

- **카테고리**: `fact` (사실), `preference` (선호), `event` (이벤트), `summary` (요약)
- **저장 시점**:
  - `_extract_and_store_memories()` (orchestrator.py:683-724): N턴마다 LangMem으로 기억 추출 → `category="fact"`, `importance=0.7`
  - `_migrate_to_long_term()` (orchestrator.py:726-750): deque 90% 이상 시 → `category="summary"`, `importance=0.5`
- **조회**: `get_by_importance(limit=5)` → 중요도 순 상위 5개, 조회 시 `access_count` 증가

### 3.4 메시지 흐름 요약

```
                  음성 입력                        텍스트 입력
                     │                                │
            [STT → text]                       [BT → text]
                     │                                │
                     └──────────┬─────────────────────┘
                                │
                     [ShortTermMemory]  ← 동일 형식: {"role": "user", "content": text}
                                │
                     [LLM 호출 → response]
                                │
                     [ShortTermMemory]  ← {"role": "assistant", "content": response.text}
                                │
                     ┌──────────┴──────────┐
                     │                     │
              [N턴마다 추출]         [90% 초과 시 이관]
                     │                     │
                     └──────────┬──────────┘
                                │
                     [LongTermMemory (SQLite)]
```

---

## 4. 이벤트 시스템 구조

### 4.1 EventBus (`events.py:50-91`)

비동기 pub/sub 패턴의 이벤트 버스.

```python
class EventBus:
    _handlers: dict[str, list[AsyncHandler]]  # defaultdict(list)

    def subscribe(event_name, handler)     # 구독 등록
    def unsubscribe(event_name, handler)   # 구독 해제
    async def emit(event_name, data=None)  # 이벤트 발행 (순차 실행)
```

- **핸들러 실행 방식**: `emit()` 시 해당 이벤트의 모든 핸들러를 **순차적**으로 `await` (`:81-83`)
- **에러 처리**: 개별 핸들러 에러가 다른 핸들러에 전파되지 않음 (`:84-90`)

### 4.2 이벤트 타입 정의 (`events.py:17-47`)

| 이벤트 | 데이터 | 발행 위치 | 용도 |
|--------|--------|-----------|------|
| `MIC_ON` | `{"enabled": True}` | `app.py:63` | 마이크 ON |
| `MIC_OFF` | `{"enabled": False}` | `app.py:63` | 마이크 OFF |
| `USER_SPOKE` | `{"text": str}` | (미사용) | 사용자 발화 |
| `AI_RESPONSE` | `{"text": str, "emotion": str}` | `orchestrator.py:368-371, 536-538` | AI 응답 생성 |
| `CHAT_MESSAGE` | `{"text": str, "source": "bt"}` | (미사용) | 채팅 메시지 |
| `TTS_START` | `{"text": str, "emotion": str}` | `orchestrator.py:376-378, 543-545` | TTS 시작 |
| `TTS_DONE` | `None` | `orchestrator.py:384, 553` | TTS 완료 |
| `STATE_CHANGED` | `{"state": str}` | `app.py:56-58` | 상태 변경 |
| `SETTING_CHANGED` | `{"key": str, "value": Any}` | (미사용) | 설정 변경 |
| `ERROR` | `{"code": str, "message": str}` | (미사용) | 에러 |
| `BT_CONNECTED` | `{"address": str}` / `{"connected": bool}` | `app.py:71-72` | BT 연결 |
| `BT_DISCONNECTED` | `None` / `{"connected": bool}` | `app.py:71-72` | BT 연결 해제 |
| `BT_MESSAGE` | `dict` | (미사용) | BT 메시지 |
| `PROACTIVE_TALK` | `None` | (미사용) | 선제 대화 |

**주목할 점**: `USER_SPOKE`, `CHAT_MESSAGE`, `SETTING_CHANGED`, `ERROR`, `BT_MESSAGE`, `PROACTIVE_TALK` 이벤트는 **정의만 되어 있고 실제로 사용되지 않는다**.

### 4.3 이벤트 구독 현황 (orchestrator.py)

```python
# start() 메서드에서 구독 등록
self._event_bus.subscribe(Events.BT_CONNECTED, self._on_bt_event_connected)      # :201
self._event_bus.subscribe(Events.BT_DISCONNECTED, self._on_bt_event_disconnected) # :202
```

- `BT_CONNECTED` → 대시보드 상태 "connected" 업데이트 (`:641-643`)
- `BT_DISCONNECTED` → 대시보드 상태 "waiting" 업데이트 (`:645-647`)

**이벤트 발행 현황**:
- `AI_RESPONSE`: `_on_chat()` (`:368`), `_on_voice_chat()` (`:536`)
- `TTS_START` / `TTS_DONE`: `_on_chat()` (`:376, 384`), `_on_voice_chat()` (`:543, 553`)
- `STATE_CHANGED`: `AppState.set_status()` 호출 시 자동 발행 (`:56-58`)
- `MIC_ON` / `MIC_OFF`: `AppState.set_mic()` 호출 시 자동 발행 (`:63-65`)
- `BT_CONNECTED` / `BT_DISCONNECTED`: `AppState.set_bt_connected()` 호출 시 (`:71-72`)

---

## 5. LLM 호출 구조: 음성 vs 텍스트 차이점

### 5.1 공통점

두 경로 모두 **동일한 LLM 호출 패턴**을 사용한다:

```python
# 1. 단기 기억에 user 메시지 추가
self._short_mem.add_user_message(text)

# 2. 장기 기억 조회
memories = self._long_mem.get_by_importance(limit=5)

# 3. 시스템 프롬프트 생성
system_prompt = self._prompt_builder.build_system_prompt(
    character=..., persona=..., user_profile=..., memories=...
)

# 4. LLM 호출
response = await self._llm.chat(
    user_message=text,
    system_prompt=system_prompt,
    history=self._short_mem.get_history()[:-1],
)

# 5. 응답 저장
self._short_mem.add_assistant_message(response.text)

# 6. BT 전송
await self._bt_server.send(MessageProtocol.make_chat_response(...))
```

### 5.2 차이점 (코드 중복!)

| 항목 | `_on_chat()` (텍스트) | `_on_voice_chat()` (음성) |
|------|----------------------|--------------------------|
| **위치** | orchestrator.py:324-422 | orchestrator.py:500-581 |
| **TTS 재생 조건** | `self._tts and self._player and self._app_state.mic_enabled` (`:374`) | `self._tts and self._player` (`:541`) — 무조건 |
| **TTS 전 상태** | 상태 변경 없음 | `AppStatus.SPEAKING` 설정 (`:542`) |
| **에러 코드** | `"LLM_FAILED"` (`:414`) | `"VOICE_CHAT_FAILED"` (`:573`) |
| **코드 라인** | 약 98줄 | 약 81줄 |

**핵심 차이**: `_on_chat()`에서 TTS는 `mic_enabled` 조건부이고, `_on_voice_chat()`에서 TTS는 무조건 실행. 나머지 LLM 호출 로직은 **완전히 동일한 코드가 복제**되어 있다.

### 5.3 LLM 호출 세부 (`engine.py:82-124`)

```python
async def chat(user_message, system_prompt, history) -> LLMResponse:
    messages = [SystemMessage(content=system_prompt)]
    for msg in history:
        if msg["role"] == "user":
            messages.append(HumanMessage(content=msg["content"]))
        elif msg["role"] == "assistant":
            messages.append(AIMessage(content=msg["content"]))
    messages.append(HumanMessage(content=user_message))
    response = await self._llm.ainvoke(messages)
    return self._parser.parse(response.content)
```

- **히스토리 전달**: `self._short_mem.get_history()[:-1]` — 방금 추가한 user 메시지 제외 (이미 `user_message`로 별도 전달)
- **응답 파싱**: `ResponseParser.parse()` (`:45-84`) — JSON 추출 → `LLMResponse(text, emotion, voice_settings)`

### 5.4 프롬프트 구조 (`prompts.py:15-41`)

```
# 캐릭터 정보        ← character.json
# 페르소나            ← persona.json
# 사용자 정보         ← user_profile.json
# 관련 기억           ← LongTermMemory (중요도 상위 5개)
# 대화 규칙 + 응답 형식 (JSON 강제)
```

응답 형식 (`:106-115`):
```json
{"text": "대화 내용", "emotion": "neutral|happy|sad|angry|surprised|worried", "voice_settings": {"pitch_variance": 1.0, "speed": 1.0}}
```

---

## 6. TTS 출력 구조

### 6.1 TTS 호출 시점

#### 음성 채팅 (`_on_voice_chat`, orchestrator.py:541-553)

```python
if self._tts and self._player:                    # TTS/Player 초기화 여부만 확인
    await self._app_state.set_status(AppStatus.SPEAKING)
    await self._event_bus.emit(Events.TTS_START, {...})
    audio_bytes = await self._tts.synthesize(
        response.text, response.emotion, response.voice_settings
    )
    if audio_bytes:
        await self._player.play_wav(audio_bytes)
    await self._event_bus.emit(Events.TTS_DONE)
```

#### 텍스트 채팅 (`_on_chat`, orchestrator.py:374-386)

```python
if self._tts and self._player and self._app_state.mic_enabled:  # 마이크 ON 조건 추가
    await self._event_bus.emit(Events.TTS_START, {...})
    audio_bytes = await self._tts.synthesize(
        response.text, response.emotion, response.voice_settings
    )
    if audio_bytes:
        await self._player.play_wav(audio_bytes)
    await self._event_bus.emit(Events.TTS_DONE)
```

### 6.2 TTS 엔진 구조

현재 2개의 TTS 엔진이 존재하지만, **실제 사용은 GeminiTTS만**:

| 엔진 | 파일 | 사용 여부 |
|------|------|----------|
| **GeminiTTS** | `tts_gemini.py` | 사용 중 (orchestrator.py:139) |
| **SupertoneTTS** | `tts_supertone.py` | 미사용 (import만 존재, 실 인스턴스화 없음) |

### 6.3 GeminiTTS 감정 제어 메커니즘

`tts_gemini.py:16-23`:
```python
EMOTION_TO_INSTRUCTION = {
    "neutral": "",
    "happy": "밝고 즐거운 톤으로",
    "sad": "슬프고 차분한 톤으로",
    "angry": "단호하고 강한 톤으로",
    "surprised": "놀란 듯 높은 톤으로",
    "worried": "걱정스럽고 조심스러운 톤으로",
}
```

- 감정에 따라 프롬프트 접두사를 붙여 `generate_content()` 호출
- `voice_settings` 파라미터는 **GeminiTTS에서 사용되지 않음** (SupertoneTTS용 호환 인터페이스)
- LLM이 생성한 `voice_settings.pitch_variance`, `voice_settings.speed`는 현재 **무시됨**

### 6.4 오디오 재생 흐름

```
GeminiTTS.synthesize()
    │  Gemini API → raw PCM (24kHz)
    │  _pcm_to_wav() → WAV bytes
    ▼
AudioPlayer.play_wav(wav_bytes)
    │  wave.open() → numpy array
    │  run_in_executor → _play_blocking()
    ▼
sounddevice.play(audio_array, samplerate=24000)
sounddevice.wait()  ← blocking until done
```

---

## 7. 현재 구조의 문제점: 음성과 텍스트가 통합되지 않은 지점들

### 7.1 코드 중복: `_on_chat()` vs `_on_voice_chat()`

**가장 심각한 문제.** 두 함수는 95% 동일한 로직을 복제하고 있다.

| 중복 로직 | `_on_chat()` 위치 | `_on_voice_chat()` 위치 |
|-----------|-------------------|------------------------|
| 상태 → THINKING | `:327` | `:503` |
| short_mem.add_user_message | `:333` | `:508` |
| long_mem.get_by_importance | `:338` | `:512` |
| prompt_builder.build_system_prompt | `:341-346` | `:514-518` |
| llm.chat() | `:349-353` | `:521-525` |
| short_mem.add_assistant_message | `:356` | `:527` |
| bt_server.send(chat_response) | `:359-363` | `:530-532` |
| event_bus.emit(AI_RESPONSE) | `:368-371` | `:536-538` |
| 진화 체크 | `:389-391` | `:557-558` |
| proactive.record_activity | `:394` | `:559` |
| 기억 추출 | `:397-398` | `:560-561` |
| overflow 이관 | `:401-403` | `:564-566` |
| 상태 → IDLE (finally) | `:417` | `:576` |

### 7.2 입력 소스 구분 불가

- ShortTermMemory에 저장되는 메시지에 **음성/텍스트 구분이 없다** (`short_term.py:32`)
- `{"role": "user", "content": text}` 형태만 존재
- 나중에 대화 로그를 분석하거나, 음성/텍스트 별로 다른 처리를 하려면 소스 정보가 필요

### 7.3 TTS 조건부 재생 로직 불일치

- `_on_chat()` (`:374`): `mic_enabled` 조건 — 마이크 켜져 있을 때만 TTS
- `_on_voice_chat()` (`:541`): 무조건 TTS
- **의미**: 텍스트 채팅은 마이크 OFF 시 무음, 음성 채팅은 항상 음성 출력
- 이 조건은 하나의 통합 함수에서 `source` 파라미터로 제어해야 함

### 7.4 이벤트 발행 불일치

- `_on_voice_chat()`에는 `AppStatus.SPEAKING` 설정 있음 (`:542`)
- `_on_chat()`에는 SPEAKING 상태 설정 없음 (마이크 ON이라도 TTS 시 SPEAKING 미설정)

### 7.5 미사용 이벤트 대량 존재

`events.py`에서 정의된 14개 이벤트 중 6개가 미사용:
- `USER_SPOKE` (`:28`): 음성/텍스트 입력 시 발행되어야 하지만 발행 코드 없음
- `CHAT_MESSAGE` (`:30`): 채팅 메시지 이벤트인데 실제 채팅 흐름에서 사용 안 됨
- `SETTING_CHANGED` (`:38`): 설정 변경 시 발행되어야 하지만 미사용
- `ERROR` (`:39`): 에러 이벤트 미사용
- `BT_MESSAGE` (`:44`): BT 메시지 이벤트 미사용
- `PROACTIVE_TALK` (`:47`): 선제 대화 이벤트 미사용

### 7.6 voice_settings 미활용

- LLM이 `voice_settings` (pitch_variance, speed)를 생성 (`prompts.py:107-115`)
- `LLMResponse.voice_settings`에 저장 (`response_parser.py:24`)
- `_on_voice_chat()`에서 `self._tts.synthesize(text, emotion, response.voice_settings)` 전달 (`:547-549`)
- **그러나** GeminiTTS는 `voice_settings` 파라미터를 **완전히 무시** (`tts_gemini.py:56` — 파라미터로만 받고 사용 안 함)
- 오직 `emotion` 문자열만 사용 (`:71`)

### 7.7 선제 대화에 TTS 없음

- `_on_proactive_trigger()` (`orchestrator.py:752-785`)에서 LLM 응답을 생성하여 BT로 전송
- **TTS 재생 코드가 없음** — 선제 대화 시 텍스트만 전송되고 음성 출력 안 됨
- 마이크 ON 상태에서 선제 대화가 트리거되면 음성으로 말해야 자연스러움

---

## 8. 통합을 위해 변경이 필요한 핵심 포인트

### 8.1 핵심 변경: `_on_chat()` + `_on_voice_chat()` → `_process_message()` 통합

**대상 파일**: `orchestrator.py`
**대상 함수**: `_on_chat()` (`:324-422`) + `_on_voice_chat()` (`:500-581`)

```python
# 통합 메서드 설계 (안)
async def _process_message(self, text: str, source: str = "text") -> None:
    """통합 메시지 처리 (음성/텍스트 공통)

    Args:
        text: 입력 텍스트 (STT 결과 또는 BT 채팅)
        source: "voice" | "text"
    """
    # 1. 단기 기억 저장 (source 포함)
    # 2. 장기 기억 조회
    # 3. 프롬프트 생성
    # 4. LLM 호출
    # 5. 응답 저장
    # 6. BT 전송
    # 7. TTS 재생 (source에 따라 조건 분기)
    #    - source="voice": 무조건 TTS
    #    - source="text": mic_enabled일 때만 TTS
    # 8. 후처리 (진화, 기억, 이관)
```

### 8.2 메시지 모델 확장

**대상 파일**: `short_term.py`
**변경 위치**: `add_user_message()` (`:30-33`)

```python
# 현재
def add_user_message(self, content: str) -> None:
    self._history.append({"role": "user", "content": content})

# 변경안
def add_user_message(self, content: str, source: str = "text") -> None:
    self._history.append({"role": "user", "content": content, "source": source})
```

### 8.3 이벤트 시스템 활용 확대

**대상 파일**: `events.py` + `orchestrator.py`

미사용 이벤트 활용:
- `USER_SPOKE`: 통합 `_process_message()` 시작 시 발행, `source` 포함
- `CHAT_MESSAGE`: BT 채팅 수신 시 발행 (현재 handler에서 직접 콜백)

### 8.4 voice_loop 수정

**대상 파일**: `orchestrator.py`
**대상 함수**: `_voice_loop()` (`:464-498`)

```python
# 현재
await self._on_voice_chat(text)

# 변경안
await self._process_message(text, source="voice")
```

### 8.5 _on_chat 수정

**대상 파일**: `orchestrator.py`
**대상 함수**: `_on_chat()` (`:324-422`)

```python
# 현재: 98줄의 전체 로직

# 변경안: 위임만
async def _on_chat(self, text: str) -> None:
    await self._process_message(text, source="text")
```

### 8.6 TTS 조건 통일

**대상 파일**: `orchestrator.py`
**통합 함수 내 TTS 분기 로직**:

```python
# _process_message() 내
should_speak = (
    self._tts is not None
    and self._player is not None
    and (source == "voice" or self._app_state.mic_enabled)
)
if should_speak:
    await self._app_state.set_status(AppStatus.SPEAKING)  # 항상 SPEAKING 설정
    await self._event_bus.emit(Events.TTS_START, {...})
    audio_bytes = await self._tts.synthesize(text, emotion, voice_settings)
    if audio_bytes:
        await self._player.play_wav(audio_bytes)
    await self._event_bus.emit(Events.TTS_DONE)
```

### 8.7 선제 대화 TTS 추가

**대상 파일**: `orchestrator.py`
**대상 함수**: `_on_proactive_trigger()` (`:752-785`)

선제 대화 응답도 `_process_message()`를 통해 TTS까지 재생되도록 수정. 또는 선제 대화에 대해서도 `should_speak` 로직 적용.

### 8.8 SupertoneTTS 정리

**대상 파일**: `tts_supertone.py`, `orchestrator.py`

- SupertoneTTS는 현재 미사용 (`orchestrator.py`에서 import조차 없음)
- GeminiTTS가 `voice_settings`를 무시하고 있으므로, TTS 통합 시 인터페이스 재설계 필요
- TTS 추상 클래스를 도입하거나, GeminiTTS에서 `voice_settings`를 활용하도록 개선

### 8.9 변경 필요 파일 전체 목록

| 파일 | 변경 내용 | 중요도 |
|------|----------|--------|
| `orchestrator.py` | `_on_chat()` + `_on_voice_chat()` 통합 → `_process_message()` | **최고** |
| `orchestrator.py` | `_voice_loop()`에서 `_process_message(text, "voice")` 호출 | **최고** |
| `orchestrator.py` | `_on_proactive_trigger()`에 TTS 추가 | 높음 |
| `short_term.py` | 메시지 모델에 `source` 필드 추가 | 높음 |
| `events.py` | 미사용 이벤트 활용 또는 정리 | 중간 |
| `tts_gemini.py` | `voice_settings` 활용 또는 인터페이스 정리 | 중간 |
| `tts_supertone.py` | 사용 여부 결정 (삭제 또는 통합) | 낮음 |
| `response_parser.py` | `voice_settings` 불필요 시 제거 | 낮음 |

---

## 부록: 코드 위치 요약

### 파일별 핵심 함수 맵

```
main.py
  └── run()                           :57-132   # 메인 실행

orchestrator.py
  ├── __init__()                      :53-174   # 모든 모듈 초기화
  ├── start()                         :190-213  # 서비스 시작
  ├── stop()                          :215-238  # 서비스 중지
  ├── _on_chat()                      :324-422  # 텍스트 채팅 (핵심)
  ├── _on_mic_control()               :439-462  # 마이크 ON/OFF
  ├── _voice_loop()                   :464-498  # 음성 파이프라인 루프
  ├── _on_voice_chat()                :500-581  # 음성 채팅 (핵심)
  ├── _on_proactive_trigger()         :752-785  # 선제 대화
  ├── _extract_and_store_memories()   :683-724  # 기억 추출
  └── _migrate_to_long_term()         :726-750  # 장기 이관

events.py
  ├── Events (상수)                    :17-47    # 이벤트 이름
  └── EventBus                        :50-91    # pub/sub 버스

app.py
  ├── AppStatus (enum)                :14-22    # IDLE, LISTENING, THINKING, SPEAKING, ...
  └── AppState                        :25-81    # 상태 관리 + 이벤트 발행

recorder.py
  ├── record_until_silence()          :148-193  # VAD 기반 녹음
  └── frames_to_wav()                 :127-136  # WAV 변환

stt_whisper.py
  └── transcribe()                    :35-62    # Whisper STT

tts_gemini.py
  └── synthesize()                    :52-109   # Gemini TTS

player.py
  └── play_wav()                      :34-71    # WAV 재생

engine.py
  └── chat()                          :82-124   # LLM 대화

prompts.py
  ├── build_system_prompt()           :15-41    # 시스템 프롬프트
  └── _build_rules_section()          :98-115   # 응답 형식 규칙

response_parser.py
  ├── LLMResponse (dataclass)         :18-39    # text, emotion, voice_settings
  └── parse()                         :45-84    # JSON 파싱

short_term.py
  └── ShortTermMemory                 :13-72    # deque 기반 히스토리

long_term.py
  └── LongTermMemory                  :14-119   # SQLite 기반 저장소
```
