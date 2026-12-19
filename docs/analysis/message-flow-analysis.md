# 메시지 흐름 심층 분석 보고서
## 분석 날짜: 2026-03-05

---

## 1. Android → RPI 설정 제어 흐름 분석

### 1.1 전체 흐름도 (ASCII 다이어그램)

```
Android                        BluetoothServer                MessageHandler              ConversationOrchestrator         ConfigManager
  |                                |                               |                              |                              |
  |  {"type":"setting",            |                               |                              |                              |
  |   "key":"llm_model",           |                               |                              |                              |
  |   "value":"claude-3-haiku"}    |                               |                              |                              |
  |----------------------------→   |                               |                              |                              |
  |                         _recv_loop()                          |                              |                              |
  |                         json.loads(line)                      |                              |                              |
  |                         await self._on_message(msg)           |                              |                              |
  |                                |---await handle(msg)-------→  |                              |                              |
  |                                |                        msg.get("type") == "setting"         |                              |
  |                                |                        _handle_setting(msg)                 |                              |
  |                                |                        key = msg["key"]                     |                              |
  |                                |                        value = msg["value"]                 |                              |
  |                                |                        await self._on_setting(key, value) --|---→                          |
  |                                |                               |                      _on_setting(key, value)               |
  |                                |                               |                      config.apply_bt_setting(key, value) --|---→
  |                                |                               |                              |                    BT_KEY_MAP 조회
  |                                |                               |                              |                    타입 변환 후 저장
  |                                |                              success=True/False              |◄-----------------------------|
  |                                |                              bt_server.send(setting_ack) ---|----→ send()                  |
  |  {"type":"setting_ack",        |◄--------------------------------------------------------------------|                        |
  |   "key":"llm_model",           |                               |                              |                              |
  |   "success":true}              |                               |                              |                              |
  |◄------------------------       |                               |                              |                              |
  |                                |                               |                         if success:                        |
  |                                |                               |                         _apply_live_setting(key, value)   |
```

### 1.2 각 설정 키 처리 현황

계약서에 정의된 11개 키 vs 실제 구현 분석:

| key (계약서) | BT_KEY_MAP (config.py) | apply_bt_setting | _apply_live_setting (orchestrator.py) | 계약서 일치 |
|-------------|----------------------|-----------------|--------------------------------------|-----------|
| `openrouter_api_key` | ("api_keys", "openrouter") | O (string) | **누락** - 저장만, LLMEngine 미갱신 | **불일치** |
| `whisper_api_key` | ("api_keys", "whisper") | O (string) | **누락** - 저장만, 미갱신 | **불일치** |
| `supertone_api_key` | ("api_keys", "supertone") | O (string) | **누락** - 저장만, 미갱신 | **불일치** |
| `supertone_voice_id` | ("tts", "voice_id") | O (string) | **누락** - 저장만, TTS 엔진 미갱신 | **불일치** |
| `llm_model` | ("llm", "model") | O (string) | O - `self._llm.update_model(str(value))` | 일치 |
| `character_name` | ("character", "name") | O (string) | O - `self._char_mgr._data["name"]` + save() | 일치 |
| `user_nickname` | ("character", "user_nickname") | O (string) | **누락** - 저장만, user_profile 미갱신 | **불일치** |
| `tts_speed` | ("tts", "speed") | O (float 변환) | **누락** - 저장만, TTS 엔진 미갱신 | **불일치** |
| `tts_pitch_shift` | ("tts", "pitch_shift") | O (int 변환) | **누락** - 저장만, TTS 엔진 미갱신 | **불일치** |
| `silence_timeout` | ("conversation", "silence_timeout_seconds") | O (int 변환) | O - `self._proactive._timeout = int(value)` | 일치 |
| `proactive_talk_enabled` | ("conversation", "proactive_talk_enabled") | O (bool 변환) | O - `self._proactive.enabled = enabled` | 일치 |

**추가로 _apply_live_setting에 존재하나 계약서에 없는 키들:**
- `llm_temperature`, `llm_max_tokens` (BT_KEY_MAP에는 있음, 계약서 key 목록에 없음)
- `proactive_talk_min_delay`, `proactive_talk_max_delay`
- `context_window_size`, `evolution_interval`, `memory_extraction_interval`

### 1.3 누락된 처리 또는 불일치 발견

#### 문제 1: API 키 변경 시 LLMEngine 미갱신 (심각도: HIGH)
- **위치**: `orchestrator.py` - `_apply_live_setting()` 메서드
- **현상**: `openrouter_api_key`가 BT로 수신되어 `config.py`에 저장되지만, 실행 중인 `LLMEngine` 인스턴스의 API 키는 갱신되지 않음
- **영향**: 앱 재시작 전까지 새 API 키가 LLM 호출에 반영되지 않음
- **재현**: Android에서 새 openrouter_api_key 전송 → setting_ack success=true 수신 → 설정 화면엔 반영 → 실제 LLM 호출엔 구 API 키 사용

#### 문제 2: user_nickname 변경 시 UserProfileManager 미갱신 (심각도: MEDIUM)
- **위치**: `orchestrator.py` - `_apply_live_setting()` 메서드 (line 385~412)
- **현상**: `user_nickname` 변경 시 `_config.update_setting("character", "user_nickname", value)`는 호출되지만, `self._user_profile`는 갱신되지 않음
- **영향**: 닉네임 변경이 프롬프트 생성에 즉시 반영되지 않음

#### 문제 3: settings_response가 계약서보다 과도한 데이터 반환 (심각도: LOW)
- **위치**: `config.py` - `get_settings_for_bt()` 메서드 (line 224~230)
- **현상**: `BT_KEY_MAP`의 모든 키(24개 이상)를 flat dict로 반환하지만, 계약서의 `settings_response` 예시에는 11개 키만 포함
- **영향**: Android 앱이 계약서에 없는 설정 키(예: `stt_vad_aggressiveness`, `tts_pitch_variance` 등)를 수신할 수 있음

#### 문제 4: apply_bt_setting 타입 변환 실패 시 예외 미처리 (심각도: MEDIUM)
- **위치**: `config.py` - `apply_bt_setting()` (line 232~250)
- **현상**: `int(value)` 또는 `float(value)` 변환 실패 시 `ValueError` 발생 → `_on_setting` 호출부인 `handler.py`의 try/except가 잡지만, `setting_ack`가 전송되지 않음
- **재현**: `{"type":"setting","key":"silence_timeout","value":"abc"}` 전송 → 예외 발생 → ACK 없음

---

## 2. RPI → Android 선제 채팅 흐름 분석

### 2.1 전체 흐름도

```
ProactiveEngine (background task)
  |
  | _monitor_loop() - 1초마다 체크
  |    while self._running:
  |        await asyncio.sleep(1)
  |        if self.should_trigger():     ← enabled=True AND elapsed >= _timeout (기본 60초)
  |            delay = random.uniform(_min_delay, _max_delay)   ← 기본 30~120초 랜덤 지연
  |            remaining = delay - elapsed + _timeout
  |            if remaining > 0:
  |                await asyncio.sleep(remaining)              ← 추가 대기
  |            if self.should_trigger():                       ← 재확인 (지연 중 활동 있을 수 있음)
  |                await self._on_trigger()
  |                self.record_activity()                      ← 타이머 리셋
  |
  ↓ _on_trigger() = ConversationOrchestrator._on_proactive_trigger()
  |
  | 1. 단기 기억에서 최근 5개 메시지 요약
  | 2. build_proactive_prompt() - 선제 대화용 시스템 프롬프트 생성
  | 3. LLM 호출: llm.chat(user_message="자연스럽게 먼저 말을 걸어주세요.", ...)
  | 4. short_mem.add_assistant_message(response.text)
  | 5. bt_server.send(MessageProtocol.make_chat_response(response.text, response.emotion))
  | 6. proactive.record_activity()
  |
  ↓ Android 수신 메시지
  {"type": "chat_response", "text": "...", "emotion": "happy"}
```

### 2.2 선제 채팅 트리거 조건

```
조건 1: self._enabled == True
         - orchestrator.start()에서 self._proactive.enabled = True 설정
         - proactive_talk_enabled 설정으로 ON/OFF 제어 가능

조건 2: get_elapsed_seconds() >= self._timeout
         - _timeout: 기본값 60초 (conversation.silence_timeout_seconds)
         - 마지막 활동(record_activity()) 이후 경과 시간 기준
         - 활동 기록 시점: 채팅 수신(_on_chat), 선제 대화 완료(_on_proactive_trigger)

랜덤 지연 계산:
  delay = random.uniform(_min_delay, _max_delay)  # 기본 30~120초
  remaining = delay - elapsed + _timeout
  remaining > 0 이면 추가 대기 후 재확인
```

**주의**: 타임아웃이 60초이고 랜덤 지연이 30~120초이면,
최소 대기 = 60초 + 30초 = 90초, 최대 대기 = 60초 + 120초 = 180초가 실제 트리거 시간.

### 2.3 실패 시나리오 분석

#### 시나리오 A: LLM API 호출 실패 (네트워크 오류, API 키 만료)
- **위치**: `orchestrator.py` line 529~562, `engine.py` line 109~114
- **동작**: `LLMEngine.chat()`이 예외 발생 시 fallback response 반환
  ```python
  return LLMResponse(text="잠깐, 생각이 잘 안 나... 다시 말해줄래?", emotion="neutral")
  ```
- **영향**: BT로 fallback 메시지가 전송됨. 사용자 경험은 저하되지만 크래시 없음
- **문제점**: 선제 대화 목적과 다른 "생각이 안 나..." 메시지가 뜬금없이 전송됨 (맥락 불일치)

#### 시나리오 B: _on_proactive_trigger 내 예외 발생
- **위치**: `orchestrator.py` line 529, 561~562
- **동작**: try/except Exception으로 포착 → `logger.error("선제 대화 오류: %s", e)` 후 종료
- **영향**: `record_activity()`가 호출되지 않아 타이머가 리셋되지 않음 → 즉시 재트리거 가능
- **문제점**: 반복 트리거 시 LLM 호출이 계속 실패할 경우 폭주 발생 가능 (단, _monitor_loop에 1초 sleep이 있어 완전한 폭주는 아님)

#### 시나리오 C: _monitor_loop 내부 예외
- **위치**: `proactive.py` line 113~115
- **동작**: `logger.error()` 후 `await asyncio.sleep(5)` - 5초 후 재시도
- **영향**: 일시적 오류 시 자동 회복

### 2.4 연결 없을 때 동작

BT 연결이 없는 상태에서 선제 채팅 트리거:

```
_on_proactive_trigger() 실행
  → LLM 호출 (연결 상태와 무관하게 실행됨)
  → bt_server.send() 호출
      → server.py line 287: if not self._is_connected or not self._rfcomm_client_sock:
          → logger.debug("전송 실패: 연결 없음")
          → return False
  → send()가 False 반환하지만 _on_proactive_trigger에서 반환값 미체크
  → short_mem.add_assistant_message(response.text) 이미 실행됨
  → proactive.record_activity() 호출 → 타이머 리셋
```

**문제점**:
1. BT 연결 없이도 LLM API를 호출하여 비용 낭비 발생 (HIGH)
2. 생성된 응답이 단기 기억에 저장되어 대화 맥락에 추가됨 (전송 실패했음에도)
3. `send()` 반환값이 False여도 오류 로그가 없고 조용히 실패

---

## 3. 전체 채팅 흐름 분석

### 3.1 채팅 메시지 처리 흐름도

```
Android
  |
  | {"type":"chat","text":"안녕"}
  |
BluetoothServer._recv_loop() [line 365~455, server.py]
  | json.loads(line)
  | await self._on_message(msg)
  |
MessageHandler.handle(msg) [line 53~67, handler.py]
  | msg_type = msg.get("type")  → "chat"
  | handler = self._handlers["chat"]  → _handle_chat
  | await handler(msg)
  |
MessageHandler._handle_chat(msg) [line 84~89, handler.py]
  | text = msg.get("text")
  | if not text: return (경고 로그)
  | await self._on_chat(text)
  |
ConversationOrchestrator._on_chat(text) [line 260~343, orchestrator.py]
  | 1. app_state.set_status(THINKING)
  | 2. short_mem.add_user_message(text)
  | 3. long_mem.get_by_importance(limit=5)
  | 4. prompt_builder.build_system_prompt(...)
  | 5. await llm.chat(user_message, system_prompt, history)
  | 6. short_mem.add_assistant_message(response.text)
  | 7. await bt_server.send(make_chat_response(text, emotion))
  | 8. await event_bus.emit(Events.AI_RESPONSE, {...})
  | 9. [N턴마다] asyncio.create_task(_run_evolution())
  | 10. proactive.record_activity()
  | 11. [N턴마다] asyncio.create_task(_extract_and_store_memories())
  | 12. [overflow 시] asyncio.create_task(_migrate_to_long_term(overflow))
  |
Android
  | {"type":"chat_response","text":"안녕! 반가워~","emotion":"happy"}
```

### 3.2 동시 채팅 처리 (Concurrency 분석)

**현재 구조**: `_on_chat`은 `await` 기반 단일 코루틴으로 실행됨

**두 번째 채팅이 동시에 도착하는 경우**:

```
recv_loop() → await _on_message(msg1) → await handle(msg1) → await _on_chat(text1)
                                                                    | (await llm.chat - 최대 수초)
recv_loop() → await _on_message(msg2) ...
```

`recv_loop`는 `await self._on_message(msg)`로 **순차적으로 처리**함. 두 번째 메시지는 첫 번째 처리가 끝날 때까지 대기됨.

**문제점**: LLM 응답이 오래 걸리는 경우 (수~수십 초) 두 번째 채팅이 큐에 대기하지만, 소켓 수신 자체는 블로킹이므로 버퍼에 데이터가 쌓임. 실제로는 타임아웃(2초) 기반 폴링 루프이므로 두 번째 recv는 타임아웃마다 재시도.

**핵심 문제**: `_on_chat`이 실행 중에 두 번째 채팅이 도착해도, recv_loop는 `await _on_message`에서 블록되어 있으므로 두 번째 메시지의 recv 자체가 지연됨. 단, 소켓 타임아웃(2초)으로 주기적으로 recv를 재시도하므로 데이터 손실은 없고 처리 지연이 발생함.

**경쟁 조건**: `app_state.set_status(THINKING)` → LLM 응답 → `set_status(IDLE)` 사이에 선제 대화가 트리거되면 두 개의 chat_response가 동시 전송될 수 있음. (별도 태스크인 proactive_trigger와의 경쟁)

### 3.3 에러 핸들링 완성도

```python
# orchestrator.py line 332~343
except Exception as e:
    logger.error("채팅 처리 오류: %s", e)
    await self._bt_server.send(
        MessageProtocol.make_error("CHAT_ERROR", str(e))
    )
finally:
    await self._app_state.set_status(AppStatus.IDLE)
```

| 단계 | 에러 처리 | 평가 |
|-----|---------|-----|
| JSON 파싱 실패 | server.py에서 `json.JSONDecodeError` 포착, 무시 | 양호 |
| type 필드 없음 | handler.py에서 경고 로그 후 반환 | 양호 |
| text 필드 없음 | handler.py에서 경고 로그 후 반환 | 양호 |
| LLM 호출 실패 | engine.py에서 fallback 반환 (예외 삼킴) | 우려: 예외가 오케스트레이터에 전달되지 않음 |
| BT 전송 실패 | server.py에서 로그 + False 반환 | 오케스트레이터에서 반환값 미체크 |
| 전체 _on_chat 실패 | `make_error("CHAT_ERROR", ...)` 전송 | 양호 |
| app_state 복구 | finally로 IDLE 복구 | 양호 |

**누락된 에러 코드**: 계약서에 정의된 에러 코드(`LLM_FAILED`, `NETWORK_ERROR` 등)가 실제로 사용되지 않음. `CHAT_ERROR`는 계약서에 없는 코드.

---

## 4. 프로토콜 계약서 준수 검증

### 4.1 Android → RPI 메시지 타입 구현 현황

| 메시지 타입 | 계약서 정의 | handler.py 구현 | 비고 |
|------------|-----------|----------------|------|
| `setting` | O | O | _handle_setting → _on_setting |
| `mic_control` | O | O | _handle_mic_control → _on_mic_control |
| `chat` | O | O | _handle_chat → _on_chat |
| `wifi_config` | O | O | _handle_wifi_config → _on_wifi_config |
| `status_request` | O | O | _handle_status_request → _on_status_request |
| `settings_request` | O | O | _handle_settings_request → _on_settings_request |
| `pong` | (Heartbeat) | O | _handle_pong → _on_pong (계약서에 명시 없음) |

**모든 계약서 메시지 타입이 구현됨** - 추가로 `pong` Heartbeat도 구현됨.

### 4.2 RPI → Android 메시지 타입 구현 현황

| 메시지 타입 | 계약서 정의 | protocol.py 구현 | 실제 사용 위치 | 비고 |
|------------|-----------|----------------|------------|------|
| `status` | O | make_status() | app_state.to_status_dict() | **불일치**: to_status_dict()는 make_status() 미사용 |
| `chat_response` | O | make_chat_response() | _on_chat, _on_proactive_trigger | 일치 |
| `setting_ack` | O | make_setting_ack() | _on_setting | 일치 |
| `error` | O | make_error() | _on_chat (예외 시) | 일치, 단 에러 코드는 불일치 |
| `settings_response` | O | make_settings_response() | _on_settings_request | 일치 |
| `voice_transcript` | O | make_voice_transcript() | **미사용** | STT 미구현으로 사용 안 됨 |
| `ping` | (Heartbeat) | make_ping() | _heartbeat_loop | 계약서에 없음 |

### 4.3 누락 또는 불일치

#### 불일치 1: status 메시지 형식 불일치
- **계약서**: `{"type":"status","state":"idle","mic":true,"bt":true}`
- **실제 구현** (`app.py` line 73~80): 동일 구조이나 `make_status()` 미사용
  - `to_status_dict()`가 직접 dict 반환: `{"type":"status","state":...,"mic":...,"bt":...}`
  - 구조는 동일하지만 `_on_status_request`에서 `MessageProtocol.make_status()` 미사용 (line 375~376)
  - `await self._bt_server.send(status)` - status는 `app_state.to_status_dict()` 결과

#### 불일치 2: 연결 직후 status 전송 없음
- **계약서 3절**: "연결 수립 → RPi → Android: status(idle)" 명시
- **실제 구현**: `_replace_connection()` 후 status 메시지 자동 전송 없음
- 단, Android에서 `settings_request`/`status_request`를 보내야만 수신 가능

#### 불일치 3: error 코드가 계약서와 다름
- **계약서**: `LLM_FAILED`, `NETWORK_ERROR`, `API_KEY_INVALID` 등
- **실제 구현** (`orchestrator.py` line 334): `"CHAT_ERROR"` 사용 (계약서에 없는 코드)

---

## 5. 발견된 문제점 목록

### 문제 1: API 키 변경 시 LLMEngine 미갱신
- **심각도**: HIGH
- **위치**: `orchestrator.py` - `_apply_live_setting()` 메서드 (line 385~412)
- **재현 조건**: Android에서 `openrouter_api_key` 설정 변경 전송
- **영향**: 새 API 키가 파일에는 저장되지만 실행 중 LLMEngine에는 미반영. 앱 재시작 전까지 구 키로 LLM 호출 지속.
- **권장 수정**: `elif key == "openrouter_api_key": self._llm._api_key = str(value); self._llm._llm = self._llm._create_llm()` 추가

### 문제 2: BT 연결 없을 때 선제 채팅 LLM 호출 낭비
- **심각도**: HIGH
- **위치**: `orchestrator.py` - `_on_proactive_trigger()` (line 529~562)
- **재현 조건**: BT 미연결 상태에서 silence_timeout 경과
- **영향**: LLM API 호출 비용 낭비 + 단기 기억에 전송 실패한 응답 저장 + 연결 후 맥락 오염
- **권장 수정**: `_on_proactive_trigger()` 시작 부분에 `if not self._bt_server.is_connected: return` 추가

### 문제 3: 선제 대화 LLM 실패 시 fallback 메시지 전송
- **심각도**: MEDIUM
- **위치**: `engine.py` line 109~114, `orchestrator.py` line 529
- **재현 조건**: LLM API 호출 실패 (네트워크 오류, API 키 만료) 중 선제 대화 트리거
- **영향**: "잠깐, 생각이 잘 안 나..." 메시지가 선제 대화로 전송됨 (맥락 불일치)
- **권장 수정**: 선제 대화 경로에서 LLM 실패 시 fallback 전송 생략 또는 별도 처리

### 문제 4: apply_bt_setting 타입 변환 실패 시 ACK 미전송
- **심각도**: MEDIUM
- **위치**: `config.py` line 241~248 → 예외 발생 시 `handler.py` line 64~65에서 포착
- **재현 조건**: `{"type":"setting","key":"silence_timeout","value":"invalid"}` 전송
- **영향**: Android에서 ACK를 받지 못해 타임아웃 처리 필요. UX 저하.
- **권장 수정**: `apply_bt_setting`에서 예외를 포착하여 False 반환하도록 try/except 추가

### 문제 5: 연결 직후 status 메시지 자동 전송 없음
- **심각도**: MEDIUM
- **위치**: `server.py` - `_replace_connection()` (line 322~363)
- **재현 조건**: Android가 BT 연결 수립 시
- **영향**: 계약서 3절 위반. Android가 연결 후 즉시 RPi 상태를 모르므로 별도로 `status_request`를 전송해야 함.
- **권장 수정**: `_replace_connection()` 완료 후 `await self.send(MessageProtocol.make_status(...))` 추가

### 문제 6: error 코드가 계약서와 불일치
- **심각도**: LOW
- **위치**: `orchestrator.py` line 334
- **재현 조건**: `_on_chat` 처리 중 예외 발생
- **영향**: Android가 `CHAT_ERROR` 코드를 처리하는 로직이 없으면 unknown 에러로 처리됨
- **권장 수정**: `"CHAT_ERROR"` → `"LLM_FAILED"` 또는 `"UNKNOWN_ERROR"` (계약서 정의 코드 사용)

### 문제 7: settings_response가 계약서보다 많은 키 반환
- **심각도**: LOW
- **위치**: `config.py` - `get_settings_for_bt()` (line 224~230)
- **재현 조건**: Android에서 `settings_request` 전송
- **영향**: Android 앱이 예상치 못한 키를 수신하면 파싱 오류 가능성
- **권장 수정**: BT_KEY_MAP 전체 대신 계약서 정의 11개 키만 필터링하여 반환

### 문제 8: BT 이벤트의 data 형식 불일치
- **심각도**: LOW
- **위치**: `app.py` line 70~71, `orchestrator.py` line 418~424
- **현상**: `set_bt_connected(True)` 호출 시 `{"connected": True}` 발행 (line 71)
- **orchestrator.py** line 420: `data.get("address", "")` 로 address 참조하지만, server.py에서 발행한 이벤트엔 `connected` 키만 있음 → address는 항상 빈 문자열 표시

---

## 6. EventBus 분석

### BT_CONNECTED / BT_DISCONNECTED 이벤트 발행 경로

#### BT_CONNECTED 발행:
1. `server.py` `_replace_connection()` → `app_state.set_bt_connected(True)` (line 362)
2. `app.py` `set_bt_connected(True)` → `event_bus.emit(Events.BT_CONNECTED, {"connected": True})` (line 70)

#### BT_DISCONNECTED 발행:
1. `server.py` `_recv_loop()` finally → `app_state.set_bt_connected(False)` (line 449)
2. `server.py` `_heartbeat_loop()` 타임아웃 → `app_state.set_bt_connected(False)` (line 518)
3. `server.py` `_disconnect_client()` → `app_state.set_bt_connected(False)` (line 546)
4. `app.py` → `event_bus.emit(Events.BT_DISCONNECTED, {"connected": False})`

#### 구독자:
- `orchestrator.py` `start()` (line 146~147):
  - `BT_CONNECTED` → `_on_bt_event_connected` (대시보드 업데이트만)
  - `BT_DISCONNECTED` → `_on_bt_event_disconnected` (대시보드 업데이트만)

**평가**: EventBus 구독이 대시보드 업데이트에만 사용됨. 비즈니스 로직(예: 재연결 후 상태 재전송)은 EventBus 미활용.

**문제점**: `BT_CONNECTED` 이벤트의 data에 `address`가 없음 ({"connected": True}만 포함). orchestrator의 `_on_bt_event_connected`에서 `data.get("address", "")`로 참조하므로 항상 빈 문자열.

---

## 7. 권장사항

### 즉시 수정 권장 (HIGH 우선순위)

1. **API 키 라이브 갱신 구현**: `_apply_live_setting`에 `openrouter_api_key`, `whisper_api_key`, `supertone_api_key`에 대한 LLMEngine/TTS 갱신 로직 추가

2. **BT 미연결 시 선제 대화 조기 종료**: `_on_proactive_trigger()` 진입 시 `bt_server.is_connected` 체크하여 LLM 호출 전 탈출

### 중간 우선순위 수정

3. **타입 변환 실패 ACK 처리**: `apply_bt_setting`에서 타입 변환 예외를 포착하여 False 반환, setting_ack(success=false) 전송 보장

4. **연결 직후 status 자동 전송**: `_replace_connection()` 완료 후 status 메시지 자동 전송하여 계약서 준수

5. **에러 코드 계약서 정렬**: `CHAT_ERROR` → `LLM_FAILED` 등 계약서 정의 코드로 통일

### 낮은 우선순위

6. **settings_response 필터링**: BT_KEY_MAP 전체가 아닌 계약서 11개 키만 반환

7. **BT_CONNECTED 이벤트 data 수정**: `{"connected": True}` → `{"address": addr, "connected": True}` 형식으로 변경하여 대시보드 주소 표시 정상화

8. **선제 대화 실패 시 fallback 분기**: 선제 대화 경로에서 LLM fallback 메시지는 전송하지 않도록 LLM 실패 감지 로직 추가

---

## 부록: 핵심 파일 위치 참조

| 파일 | 경로 |
|------|------|
| 메시지 핸들러 | `/home/ubuntu/first/emotional-chat/src/bluetooth/handler.py` |
| 오케스트레이터 | `/home/ubuntu/first/emotional-chat/src/core/orchestrator.py` |
| 설정 관리자 | `/home/ubuntu/first/emotional-chat/src/core/config.py` |
| 선제 대화 엔진 | `/home/ubuntu/first/emotional-chat/src/character/proactive.py` |
| LLM 엔진 | `/home/ubuntu/first/emotional-chat/src/llm/engine.py` |
| 이벤트 버스 | `/home/ubuntu/first/emotional-chat/src/core/events.py` |
| 앱 상태 관리 | `/home/ubuntu/first/emotional-chat/src/core/app.py` |
| BT 서버 | `/home/ubuntu/first/emotional-chat/src/bluetooth/server.py` |
| 메시지 프로토콜 | `/home/ubuntu/first/emotional-chat/src/bluetooth/protocol.py` |
| 프로토콜 계약서 | `/home/ubuntu/first/docs/plans/2026-03-02-shared-interface-contract.md` |
