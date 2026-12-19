# BT 통신 안정성 강화 + 프로토콜 준수 + 로깅 개선 플랜

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Android 앱에서 블루투스를 통해 RPI 서버에 안정적으로 설정 수정, 채팅 송/수신하는 것을 보장한다.

**Architecture:** 공통 계약서(v2.0)를 먼저 작성한 후, RPI 서버를 전부 수정하고, Android 앱 코드를 전부 수정한다. 모든 작업은 계약서를 참조하며, 최근 git 커밋 교훈(5개 독립 버그가 전부 수정된 후에야 채팅 동작)을 기억하며 진행한다.

**Tech Stack:** Python 3.11+ (asyncio, PyBluez), Kotlin (Android Compose, Coroutines)

**교훈 (모든 Task에서 참고):**
- asyncio + blocking I/O: 반드시 소켓 `settimeout()` 설정 후 `run_in_executor` 사용 (wait_for 금지)
- 동시성: Lock 내에서 상태 확인 + 참조 획득, Lock 외부에서 I/O
- 재연결: 한쪽만 수정하면 안 됨, 양측 호환 필수
- 동작하는 코드를 불필요하게 건드리지 않기

---

## Phase 0: 공통 계약서

### Task 1: 프로토콜 계약서 v2.0 업데이트

**Files:**
- Modify: `docs/plans/2026-03-02-shared-interface-contract.md`

**Step 1: 계약서 전체 업데이트**

다음 항목을 반영하여 계약서를 v2.0으로 업데이트:

1. **최대 메시지 크기**: `4KB (4096 bytes)` → `32KB (32768 bytes)`
2. **설정 키 전체 목록**: 실제 소스코드(`config.py:BT_KEY_MAP`)의 24개 키로 교체
3. **WiFi 설정**: `wifi_config` 타입만 사용 명시 (개별 setting key 사용 금지)
4. **에러 코드 추가**: `CHAT_ERROR` 제거, `LLM_FAILED` 사용으로 통일
5. **연결 직후 시퀀스**: RPi가 status 자동 전송 + Android가 settings_request 전송
6. **settings_response 필드**: `BT_KEY_MAP`의 24개 키 전체 목록으로 교체
7. **Heartbeat**: ping/pong 메시지 명시 (현재 계약서에 없음)
8. **버전**: v1.0 → v2.0

```markdown
## 1. 통신 프로토콜

- **Bluetooth Classic** (BLE 아님)
- **RFCOMM/SPP** (Serial Port Profile)
- **SPP UUID**: `00001101-0000-1000-8000-00805F9B34FB`
- **메시지 포맷**: JSON 문자열 + `\n` (줄바꿈) 구분자
- **인코딩**: UTF-8
- **최대 메시지 크기**: 32KB (32768 bytes)
```

설정 키 테이블은 `config.py`의 `BT_KEY_MAP` (line 90-122)을 기준으로 작성:

| key | value 타입 | section.key | 설명 |
|-----|-----------|-------------|------|
| `openrouter_api_key` | string | api_keys.openrouter | OpenRouter API 키 |
| `whisper_api_key` | string | api_keys.whisper | Whisper API 키 |
| `supertone_api_key` | string | api_keys.supertone | Supertone API 키 |
| `supertone_voice_id` | string | tts.voice_id | TTS 음성 ID |
| `llm_model` | string | llm.model | LLM 모델명 |
| `llm_temperature` | float | llm.temperature | LLM 창의성 (0~1) |
| `llm_max_tokens` | int | llm.max_tokens | LLM 최대 토큰 |
| `character_name` | string | character.name | 캐릭터 이름 |
| `user_nickname` | string | character.user_nickname | 사용자 닉네임 |
| `tts_model` | string | tts.model | TTS 모델명 |
| `tts_default_style` | string | tts.default_style | TTS 기본 스타일 |
| `tts_speed` | float | tts.speed | TTS 속도 (0.5~2.0) |
| `tts_pitch_shift` | int | tts.pitch_shift | TTS 음높이 (-12~+12) |
| `tts_pitch_variance` | float | tts.pitch_variance | TTS 음정 변화폭 |
| `stt_language` | string | stt.language | STT 언어 |
| `stt_vad_aggressiveness` | int | stt.vad_aggressiveness | VAD 민감도 (0~3) |
| `stt_silence_threshold_ms` | int | stt.silence_threshold_ms | 무음 판단 (ms) |
| `stt_max_recording_seconds` | int | stt.max_recording_seconds | 최대 녹음 (초) |
| `silence_timeout` | int | conversation.silence_timeout_seconds | 침묵 타임아웃 (초) |
| `proactive_talk_enabled` | bool | conversation.proactive_talk_enabled | 선제 대화 ON/OFF |
| `proactive_talk_min_delay` | int | conversation.proactive_talk_min_delay | 선제 대화 최소 지연 |
| `proactive_talk_max_delay` | int | conversation.proactive_talk_max_delay | 선제 대화 최대 지연 |
| `context_window_size` | int | conversation.context_window_size | 단기 기억 크기 |
| `memory_extraction_interval` | int | conversation.memory_extraction_interval | 기억 추출 주기 |
| `evolution_interval` | int | conversation.evolution_interval | 캐릭터 진화 주기 |

연결 흐름 (3절) 업데이트:
```
1. Android 앱에서 RPi 블루투스 장치 검색/선택
2. RFCOMM 연결 수립
3. RPi → Android: {"type": "status", "state": "idle", "mic": false, "bt": true}  (자동 전송)
4. Android → RPi: {"type": "settings_request"}
5. RPi → Android: {"type": "settings_response", "settings": {...}}  (24개 키 전체)
6. 이후 양방향 메시지 교환
```

Heartbeat 섹션 추가:
```markdown
## 7. Heartbeat (연결 유지 확인)

RPi가 30초마다 ping을 전송하고, Android는 pong으로 응답한다.
3회 연속 미응답 시 RPi가 연결 끊김으로 판단한다.

### RPi → Android
{"type": "ping"}

### Android → RPi
{"type": "pong"}
```

**Step 2: 커밋**

```bash
git add docs/plans/2026-03-02-shared-interface-contract.md
git commit -m "docs: 프로토콜 계약서 v2.0 업데이트 (32KB, 24개 설정 키, heartbeat, WiFi 형식 통일)"
```

---

## Phase 1: RPI 서버 수정

### Task 2: 메시지 크기 32KB 확대

**Files:**
- Modify: `emotional-chat/src/bluetooth/server.py:31`
- Modify: `emotional-chat/src/bluetooth/protocol.py:12`
- Test: `emotional-chat/tests/bluetooth/test_buffer_overflow.py`

**Step 1: server.py 상수 변경**

```python
# server.py:31 변경
MAX_MESSAGE_SIZE = 32768  # 32KB (계약서 v2.0)
```

**Step 2: protocol.py 상수 변경**

```python
# protocol.py:12 변경
MAX_MESSAGE_SIZE = 32768  # 32KB (계약서 v2.0)
```

**Step 3: 테스트 업데이트**

`test_buffer_overflow.py`에서 4KB 기준 테스트를 32KB로 업데이트. 기존 테스트의 `4096` 값을 `32768`로 변경.

**Step 4: 테스트 실행**

```bash
cd /home/ubuntu/first/emotional-chat && python3 -m pytest tests/bluetooth/test_buffer_overflow.py -v
```

**Step 5: 커밋**

```bash
git add emotional-chat/src/bluetooth/server.py emotional-chat/src/bluetooth/protocol.py emotional-chat/tests/bluetooth/test_buffer_overflow.py
git commit -m "feat: 메시지 크기 제한 4KB → 32KB 확대 (계약서 v2.0)"
```

---

### Task 3: send() 소유권 체크 추가

**Files:**
- Modify: `emotional-chat/src/bluetooth/server.py:284-304`

**Step 1: send() 메서드 수정**

```python
async def send(self, msg: dict) -> bool:
    """연결된 클라이언트에 메시지 전송 (성공 여부 반환)"""
    async with self._state_lock:
        if not self._is_connected or not self._rfcomm_client_sock:
            logger.debug("전송 실패: 연결 없음")
            return False
        sock_ref = self._rfcomm_client_sock
        conn_id_at_send = self._connection_id  # 소유권 캡처

    try:
        data = json.dumps(msg, ensure_ascii=False) + "\n"
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(
            None, sock_ref.send, data.encode("utf-8")
        )
        logger.debug("메시지 전송 (RFCOMM): %s", msg.get("type", "unknown"))
        return True
    except Exception as e:
        logger.error("RFCOMM 메시지 전송 오류: %s", e)
        async with self._state_lock:
            if self._connection_id == conn_id_at_send:  # 소유권 확인
                self._is_connected = False
        return False
```

**Step 2: 테스트 실행**

```bash
cd /home/ubuntu/first/emotional-chat && python3 -m pytest tests/bluetooth/ -v
```

**Step 3: 커밋**

```bash
git add emotional-chat/src/bluetooth/server.py
git commit -m "fix: send() 소유권 체크 추가 - 새 연결 상태 오염 방지"
```

---

### Task 4: stop() 시 accept 블로킹 스레드 해제

**Files:**
- Modify: `emotional-chat/src/bluetooth/server.py:249-282`

**Step 1: stop() 메서드에서 소켓을 먼저 닫기**

현재 `stop()`은 `_accept_task`를 await한 **후**에 `_bt_socket.close()`를 호출하여, `accept()` 블로킹 스레드가 해제되지 않음. 소켓을 먼저 닫아야 `accept()`가 예외로 반환됨.

```python
async def stop(self) -> None:
    """서버 중지"""
    self._running = False
    self._is_connected = False

    self._stop_pairing_agent()
    subprocess.run(
        ["busctl", "set-property", "org.bluez", "/org/bluez/hci0",
         "org.bluez.Adapter1", "Discoverable", "b", "false"],
        capture_output=True, text=True,
    )

    await self._cancel_heartbeat()

    # 소켓을 먼저 닫아서 블로킹 accept()/recv() 해제
    for attr in ("_rfcomm_client_sock", "_bt_socket"):
        sock = getattr(self, attr, None)
        if sock:
            try:
                sock.close()
            except Exception:
                pass
            setattr(self, attr, None)

    # 태스크 cancel 후 await (소켓이 닫혀서 블로킹이 해제됨)
    for attr in ("_client_handler_task", "_accept_task"):
        task = getattr(self, attr, None)
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            setattr(self, attr, None)

    logger.info("서버 중지됨")
```

**Step 2: 테스트 실행**

```bash
cd /home/ubuntu/first/emotional-chat && python3 -m pytest tests/bluetooth/ -v
```

**Step 3: 커밋**

```bash
git add emotional-chat/src/bluetooth/server.py
git commit -m "fix: stop() 시 소켓 먼저 닫아 accept 블로킹 스레드 해제"
```

---

### Task 5: 연결 직후 status 자동 전송

**Files:**
- Modify: `emotional-chat/src/bluetooth/server.py:322-363`

**Step 1: _replace_connection()에 status 자동 전송 추가**

계약서 v2.0 3절: 연결 수립 후 RPi가 즉시 status를 전송해야 함.

```python
async def _replace_connection(self, new_sock, addr) -> None:
    """원자적 연결 교체 - 이전 연결 정리 후 새 연결 설정"""
    async with self._state_lock:
        # 1~6 기존 코드 그대로 유지
        # ... (생략)

    # Lock 밖에서 앱 상태 업데이트
    if self._app_state:
        await self._app_state.set_bt_connected(True)
    logger.info("RFCOMM 클라이언트 연결: %s (conn_id=%d)", addr, conn_id)

    # 계약서 v2.0 3절: 연결 직후 status 자동 전송
    if self._app_state:
        status_msg = self._app_state.to_status_dict()
        await self.send(status_msg)
        logger.info("연결 직후 status 자동 전송: %s", status_msg.get("state"))
```

**Step 2: 테스트 실행**

```bash
cd /home/ubuntu/first/emotional-chat && python3 -m pytest tests/bluetooth/ -v
```

**Step 3: 커밋**

```bash
git add emotional-chat/src/bluetooth/server.py
git commit -m "feat: 연결 직후 status 자동 전송 (계약서 v2.0 3절)"
```

---

### Task 6: 설정 6개 키 runtime 반영

**Files:**
- Modify: `emotional-chat/src/core/orchestrator.py:385-412`
- Modify: `emotional-chat/src/llm/engine.py` (API 키 업데이트 메서드 추가)

**Step 1: LLMEngine에 API 키 업데이트 메서드 추가**

```python
# engine.py에 추가 (update_model 아래)
def update_api_key(self, api_key: str) -> None:
    """API 키 동적 변경"""
    self._api_key = api_key
    self._llm = self._create_llm()
    logger.info("LLM API 키 변경됨")
```

**Step 2: orchestrator.py _apply_live_setting 확장**

```python
def _apply_live_setting(self, key: str, value) -> None:
    """설정 변경을 실행 중인 모듈에 즉시 반영"""
    if key == "openrouter_api_key":
        self._llm.update_api_key(str(value))
    elif key == "llm_model":
        self._llm.update_model(str(value))
    elif key in ("llm_temperature", "llm_max_tokens"):
        if key == "llm_temperature":
            self._llm._temperature = float(value)
        else:
            self._llm._max_tokens = int(value)
        self._llm._llm = self._llm._create_llm()
    elif key == "character_name":
        self._char_mgr._data["name"] = str(value)
        self._char_mgr.save()
    elif key == "user_nickname":
        self._user_profile.update_nickname(str(value))
    elif key == "silence_timeout":
        self._proactive._timeout = int(value)
    elif key == "proactive_talk_enabled":
        enabled = value if isinstance(value, bool) else str(value).lower() in ("true", "1")
        self._proactive.enabled = enabled
    elif key == "proactive_talk_min_delay":
        self._proactive._min_delay = int(value)
    elif key == "proactive_talk_max_delay":
        self._proactive._max_delay = int(value)
    elif key == "context_window_size":
        self._short_mem._max_size = int(value)
    elif key == "evolution_interval":
        self._evolution_interval = int(value)
    elif key == "memory_extraction_interval":
        self._memory_extraction_interval = int(value)
    # whisper_api_key, supertone_api_key, supertone_voice_id,
    # tts_speed, tts_pitch_shift 등은 config에 저장만 됨
    # (해당 모듈이 config에서 직접 읽으므로 별도 반영 불필요)
```

주의: `user_nickname`은 `UserProfileManager`에 `update_nickname` 메서드가 있는지 확인 필요. 없으면 `self._user_profile._data["nickname"] = str(value)` 직접 설정.

**Step 3: 테스트 실행**

```bash
cd /home/ubuntu/first/emotional-chat && python3 -m pytest tests/ -v
```

**Step 4: 커밋**

```bash
git add emotional-chat/src/core/orchestrator.py emotional-chat/src/llm/engine.py
git commit -m "feat: 설정 키 runtime 반영 확대 (openrouter_api_key, user_nickname)"
```

---

### Task 7: API 키 로그 마스킹

**Files:**
- Modify: `emotional-chat/src/core/orchestrator.py:347-357`

**Step 1: _on_setting에서 민감 키 마스킹**

```python
# orchestrator.py 상단에 상수 추가
_SENSITIVE_KEYS = {"openrouter_api_key", "whisper_api_key", "supertone_api_key"}

async def _on_setting(self, key: str, value) -> None:
    """설정 변경 처리"""
    success = self._config.apply_bt_setting(key, value)
    await self._bt_server.send(
        MessageProtocol.make_setting_ack(key, success)
    )
    if success:
        log_value = "***" if key in _SENSITIVE_KEYS else value
        logger.info("설정 변경: %s = %s", key, log_value)
        self._apply_live_setting(key, value)
        if self._dashboard:
            self._dashboard.update_setting(key, value)
```

**Step 2: 테스트 실행**

```bash
cd /home/ubuntu/first/emotional-chat && python3 -m pytest tests/ -v
```

**Step 3: 커밋**

```bash
git add emotional-chat/src/core/orchestrator.py
git commit -m "fix: API 키 로그 마스킹 (보안)"
```

---

### Task 8: LLM 응답 시간 로깅

**Files:**
- Modify: `emotional-chat/src/llm/engine.py:91-114`

**Step 1: chat() 메서드에 시간 측정 추가**

```python
import time  # 파일 상단에 추가

async def chat(self, user_message, system_prompt, history) -> LLMResponse:
    try:
        messages = [SystemMessage(content=system_prompt)]
        for msg in history:
            if msg["role"] == "user":
                messages.append(HumanMessage(content=msg["content"]))
            elif msg["role"] == "assistant":
                messages.append(AIMessage(content=msg["content"]))
        messages.append(HumanMessage(content=user_message))

        logger.info("LLM 요청: '%s' (히스토리 %d개)", user_message[:30], len(history))
        start = time.monotonic()
        response = await self._llm.ainvoke(messages)
        elapsed = time.monotonic() - start
        raw = response.content

        logger.info("LLM 응답 완료: %.1f초 소요, %d자", elapsed, len(raw))
        logger.debug("LLM 응답 원본: %s", raw[:100])
        return self._parser.parse(raw)

    except Exception as e:
        logger.error("LLM 대화 오류: %s", e, exc_info=True)
        return LLMResponse(
            text="잠깐, 생각이 잘 안 나... 다시 말해줄래?",
            emotion="neutral",
        )
```

**Step 2: 커밋**

```bash
git add emotional-chat/src/llm/engine.py
git commit -m "feat: LLM 응답 시간 로깅 추가"
```

---

### Task 9: BT 연결 상태 로깅 (app.py)

**Files:**
- Modify: `emotional-chat/src/core/app.py:67-71`

**Step 1: set_bt_connected에 로그 추가**

```python
async def set_bt_connected(self, connected: bool) -> None:
    """블루투스 연결 상태 변경"""
    self._bt_connected = connected
    logger.info("블루투스 연결: %s", "연결됨" if connected else "끊김")
    event = Events.BT_CONNECTED if connected else Events.BT_DISCONNECTED
    await self._bus.emit(event, {"connected": connected})
```

**Step 2: 커밋**

```bash
git add emotional-chat/src/core/app.py
git commit -m "feat: BT 연결 상태 변경 로깅 추가"
```

---

### Task 10: 에러 코드 계약서 준수

**Files:**
- Modify: `emotional-chat/src/core/orchestrator.py:332-336`

**Step 1: CHAT_ERROR → LLM_FAILED 변경**

```python
# orchestrator.py _on_chat 메서드의 except 블록 (line 332-336)
except Exception as e:
    logger.error("채팅 처리 오류: %s", e)
    await self._bt_server.send(
        MessageProtocol.make_error("LLM_FAILED", str(e))
    )
```

**Step 2: 커밋**

```bash
git add emotional-chat/src/core/orchestrator.py
git commit -m "fix: 에러 코드 CHAT_ERROR → LLM_FAILED (계약서 v2.0 준수)"
```

---

### Task 11: RPI 전체 테스트 통과 확인

**Step 1: 전체 테스트 실행**

```bash
cd /home/ubuntu/first/emotional-chat && python3 -m pytest tests/ -v
```

Expected: ALL PASS

**Step 2: 실패 시 수정 후 재실행**

실패한 테스트가 있으면 원인 분석 후 수정. 특히 `MAX_MESSAGE_SIZE` 변경으로 인한 테스트 값 업데이트에 주의.

---

## Phase 2: Android 앱 수정

### Task 12: Android 메시지 크기 32KB 확대

**Files:**
- Modify: `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothService.kt`
- Modify: `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt:333`
- Modify: `android/app/src/main/java/com/emotionalchat/viewmodel/ChatViewModel.kt:28`

**Step 1: BluetoothService MAX_MESSAGE_SIZE 변경**

`BluetoothService.kt`에서 `MAX_MESSAGE_SIZE` 또는 이와 동등한 바이트 제한 상수를 `32768`로 변경.

**Step 2: BluetoothRepository recv 버퍼 확대**

```kotlin
// BluetoothRepository.kt:333 변경
val buffer = ByteArray(32768)  // 기존 4096 → 32768
```

**Step 3: ChatViewModel 문자 수 제한 유지 (4000자)**

ChatViewModel의 `MAX_MESSAGE_LENGTH = 4000`은 유지. 한글 4000자 = 최대 12KB로 32KB 제한 안에 충분히 수용됨.

**Step 4: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothService.kt \
        android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt \
        android/app/src/main/java/com/emotionalchat/viewmodel/ChatViewModel.kt
git commit -m "feat: Android 메시지 크기 제한 4KB → 32KB 확대 (계약서 v2.0)"
```

---

### Task 13: Android WiFi 설정 wifi_config 타입으로 전송

**Files:**
- Modify: `android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt:106-118`
- Modify: `android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt`
- Modify: `android/app/src/main/java/com/emotionalchat/data/repository/SettingsRepository.kt`

**Step 1: SettingsScreen에서 WiFi를 별도 저장 버튼으로 분리**

현재 WiFi SSID/Password가 `onSettingChange("wifi_ssid", it)`로 개별 setting 메시지를 보냄.
이를 `saveAllSettings()`에서 `wifi_config` 타입 메시지로 묶어서 전송하도록 변경.

SettingsScreen의 WiFi 섹션은 UI만 유지하고, `onSettingChange`는 로컬 상태만 업데이트:
```kotlin
// SettingsScreen.kt:106-118 - 기존 코드 유지 (onSettingChange는 로컬만)
SettingsTextField(
    label = "Wi-Fi SSID",
    value = currentSettings.wifiSsid,
    onValueChange = { onSettingChange("wifi_ssid", it) }
)
SettingsTextField(
    label = "Wi-Fi 비밀번호",
    value = currentSettings.wifiPassword,
    onValueChange = { onSettingChange("wifi_password", it) },
    isPassword = true
)
```

**Step 2: SettingsViewModel.saveAllSettings()에서 WiFi 분리 처리**

```kotlin
fun saveAllSettings() {
    viewModelScope.launch {
        _saveStatus.value = SaveStatus.SAVING
        try {
            val changesToSend = _pendingChanges.toMap()

            // WiFi는 wifi_config 타입으로 별도 전송
            val wifiSsid = changesToSend["wifi_ssid"]
            val wifiPassword = changesToSend["wifi_password"]
            if (wifiSsid != null || wifiPassword != null) {
                val currentSettings = settingsRepo.getCurrentSettings()
                btRepo.sendWifiConfig(
                    ssid = wifiSsid ?: currentSettings.wifiSsid,
                    password = wifiPassword ?: currentSettings.wifiPassword
                )
            }

            // 나머지 설정은 개별 setting 메시지로 전송
            val nonWifiChanges = changesToSend.filterKeys {
                it != "wifi_ssid" && it != "wifi_password"
            }
            for ((key, value) in nonWifiChanges) {
                settingsRepo.saveSetting(key, value)
            }

            _pendingChanges.clear()
            _saveStatus.value = SaveStatus.SUCCESS
        } catch (e: Exception) {
            _saveStatus.value = SaveStatus.ERROR
        }
    }
}
```

**Step 3: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt
git commit -m "fix: WiFi 설정을 wifi_config 타입으로 전송 (계약서 v2.0)"
```

---

### Task 14: Android setting_ack 구독 + saveAllSettings 실패 처리

**Files:**
- Modify: `android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt`

**Step 1: init 블록에 settingAcks collect 추가**

```kotlin
init {
    // 기존 settingsResponse collect 유지
    viewModelScope.launch {
        btRepo.settingsResponse.collect { remoteSettings ->
            settingsRepo.applyRemoteSettings(remoteSettings)
        }
    }

    // setting_ack 수신 시 실패 알림
    viewModelScope.launch {
        btRepo.settingAcks.collect { ack ->
            if (!ack.success) {
                Log.w("SettingsViewModel", "설정 적용 실패: key=${ack.key}, msg=${ack.message}")
                _saveStatus.value = SaveStatus.ERROR
            }
        }
    }
}
```

**Step 2: saveAllSettings 실패 시 나머지 계속 전송**

```kotlin
fun saveAllSettings() {
    viewModelScope.launch {
        _saveStatus.value = SaveStatus.SAVING
        var hasError = false

        val changesToSend = _pendingChanges.toMap()

        // WiFi는 wifi_config 타입으로 별도 전송
        val wifiSsid = changesToSend["wifi_ssid"]
        val wifiPassword = changesToSend["wifi_password"]
        if (wifiSsid != null || wifiPassword != null) {
            try {
                val currentSettings = settingsRepo.getCurrentSettings()
                btRepo.sendWifiConfig(
                    ssid = wifiSsid ?: currentSettings.wifiSsid,
                    password = wifiPassword ?: currentSettings.wifiPassword
                )
            } catch (e: Exception) {
                hasError = true
            }
        }

        // 나머지 설정은 개별 전송 (하나 실패해도 나머지 계속)
        val nonWifiChanges = changesToSend.filterKeys {
            it != "wifi_ssid" && it != "wifi_password"
        }
        for ((key, value) in nonWifiChanges) {
            try {
                settingsRepo.saveSetting(key, value)
            } catch (e: Exception) {
                hasError = true
            }
        }

        _pendingChanges.clear()
        _saveStatus.value = if (hasError) SaveStatus.ERROR else SaveStatus.SUCCESS
    }
}
```

**Step 3: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt
git commit -m "fix: setting_ack 구독 + saveAllSettings 부분 실패 처리"
```

---

### Task 15: Android 전체 테스트 확인

**Step 1: Android 테스트 실행**

```bash
cd /home/ubuntu/first/android && ./gradlew test 2>&1 | tail -20
```

Expected: ALL PASS. 실패 시 수정. 특히 SettingsViewModel 테스트에서 새 init 블록의 settingAcks collect 관련 mock 업데이트 필요할 수 있음.

**Step 2: 실패 테스트 수정 후 커밋**

```bash
git add android/
git commit -m "test: Android 테스트 업데이트 (계약서 v2.0 반영)"
```

---

## Phase 3: 통합 검증

### Task 16: 전체 통합 검증

**Step 1: RPI 전체 테스트**

```bash
cd /home/ubuntu/first/emotional-chat && python3 -m pytest tests/ -v
```

**Step 2: Android 전체 테스트**

```bash
cd /home/ubuntu/first/android && ./gradlew test 2>&1 | tail -30
```

**Step 3: RPI 서버 시작 확인**

```bash
cd /home/ubuntu/first/emotional-chat && sudo python3 main.py
```

서버 로그에서 확인:
- `RFCOMM 서버 시작: port=N` 메시지
- `블루투스 검색 모드 활성화` 메시지
- 에러 없음

**Step 4: Android 앱 연결 테스트 (수동)**

1. Android 앱에서 RPI 블루투스 장치 선택
2. 연결 수립 → RPI 로그에 `RFCOMM 클라이언트 연결` + `연결 직후 status 자동 전송` 확인
3. 채팅 전송 → RPI 로그에 `채팅 수신`, `LLM 응답 완료: X.X초 소요` 확인
4. 설정 변경 → RPI 로그에 `설정 변경: key = ***` (API 키 마스킹) 확인
5. WiFi 설정 → RPI 로그에 `Wi-Fi 설정 저장` 확인

---

## 작업 요약

| Phase | Task | 대상 | 내용 |
|-------|------|------|------|
| 0 | 1 | 계약서 | v2.0 업데이트 (32KB, 24키, heartbeat) |
| 1 | 2 | RPI | 메시지 크기 32KB |
| 1 | 3 | RPI | send() 소유권 체크 |
| 1 | 4 | RPI | stop() accept 블로킹 해제 |
| 1 | 5 | RPI | 연결 직후 status 자동 전송 |
| 1 | 6 | RPI | 설정 키 runtime 반영 확대 |
| 1 | 7 | RPI | API 키 로그 마스킹 |
| 1 | 8 | RPI | LLM 응답 시간 로깅 |
| 1 | 9 | RPI | BT 연결 상태 로깅 |
| 1 | 10 | RPI | 에러 코드 계약서 준수 |
| 1 | 11 | RPI | 전체 테스트 통과 확인 |
| 2 | 12 | Android | 메시지 크기 32KB |
| 2 | 13 | Android | WiFi wifi_config 타입 전송 |
| 2 | 14 | Android | setting_ack 구독 + 실패 처리 |
| 2 | 15 | Android | 전체 테스트 확인 |
| 3 | 16 | 통합 | 전체 통합 검증 |
