# Android 앱 레벨 설정/채팅 흐름 분석 보고서
## 분석 날짜: 2026-03-05

---

## 분석 범위

이 보고서는 다음 파일들을 직접 읽고 분석한 결과입니다:
- `SettingsViewModel.kt`, `ChatViewModel.kt`
- `SettingsRepository.kt`, `ChatRepository.kt`
- `AppSettings.kt`, `Settings.kt`, `ChatMessage.kt`
- `BluetoothRepository.kt`, `IBluetoothRepository.kt`
- `MainActivity.kt`, `NavGraph.kt`, `MainScreen.kt`, `ChatScreen.kt`, `SettingsScreen.kt`
- 테스트 파일 5개
- 계약서: `2026-03-02-shared-interface-contract.md`
- 기존 분석: `message-flow-analysis.md`

---

## 1. 설정 제어 흐름 분석

### 1.1 전체 흐름도

```
[SettingsScreen.kt]
  onSettingChange(key, value) 호출
    ↓
[SettingsViewModel.updateSetting(key, value)]
  settingsRepo.updateSetting(key, value)  ← 로컬 즉시 반영
  _pendingChanges[key] = value            ← 변경 큐 기록
    ↓
  (저장 버튼 클릭 시) → saveAllSettings()
    ↓
[SettingsViewModel.saveAllSettings()]
  _saveStatus = SAVING
  for (key, value) in pendingChanges:
    settingsRepo.saveSetting(key, value)  ← suspend 함수
      ↓
[SettingsRepository.saveSetting(key, value)]
  updateSetting(key, value)   ← 로컬 AppSettings 재생성
  btRepo.sendSetting(key, value)
      ↓
[BluetoothRepository.sendSetting(key, value)]
  service.prepareMessage(OutgoingMessage.Setting(key, value))
  → MessageProtocol.serialize(): {"type":"setting","key":"...","value":"..."}
  → JSON + "\n" 변환
  withTimeoutOrNull(5000ms) { service.sendData(data) }
  실패 시 addToPendingQueue(OutgoingMessage.Setting) → 재연결 후 재전송

[RPI 서버 처리]
  → setting_ack 응답 전송
    ↓
[BluetoothRepository.processIncomingMessage(SettingAck)]
  _settingAcks.emit(SettingAck(key, success, message))
    ↓
[SettingsViewModel.init 블록 - settingAcks 미구독]
  ★ 주의: SettingsViewModel은 settingAcks를 구독하지 않음!
  (UI에 개별 키별 ACK 결과가 표시되지 않음)

[saveAllSettings 완료]
  pendingChanges.clear()
  _saveStatus = SUCCESS → SnackBar "설정이 저장되었습니다" 표시
```

### 1.2 설정 키 매핑 현황

계약서에 정의된 11개 키 (공식 BT 설정 키):

| 계약서 key | Android 전송 (AppSettings.toSettingPairs) | Android 수신 (AppSettings.fromMap) | RPI 수신처리 (분석 문서 참조) | 불일치 여부 |
|-----------|------------------------------------------|-----------------------------------|------------------------------|------------|
| `openrouter_api_key` | O - `"openrouter_api_key"` | O | RPI BT_KEY_MAP 존재, live 갱신 누락 | **없음** (Android측) |
| `whisper_api_key` | O - `"whisper_api_key"` | O | RPI BT_KEY_MAP 존재, live 갱신 누락 | **없음** (Android측) |
| `supertone_api_key` | O - `"supertone_api_key"` | O | RPI BT_KEY_MAP 존재, live 갱신 누락 | **없음** (Android측) |
| `supertone_voice_id` | O - `"supertone_voice_id"` | O | RPI BT_KEY_MAP 존재, live 갱신 누락 | **없음** (Android측) |
| `llm_model` | O - `"llm_model"` | O | O | **없음** |
| `character_name` | O - `"character_name"` | O | O | **없음** |
| `user_nickname` | O - `"user_nickname"` | O | live 갱신 누락 | **없음** (Android측) |
| `tts_speed` | O - `"tts_speed"` | O (toFloatOrNull) | live 갱신 누락 | **없음** (Android측) |
| `tts_pitch_shift` | O - `"tts_pitch_shift"` | O (toIntOrNull) | live 갱신 누락 | **없음** (Android측) |
| `silence_timeout` | O - `"silence_timeout"` | O (toIntOrNull) | O | **없음** |
| `proactive_talk_enabled` | O - `"proactive_talk_enabled"` | O (toBooleanStrictOrNull) | O | **없음** |

**Android가 추가로 전송하는 키 (계약서에는 없으나 AppSettings.toSettingPairs에 포함):**

| 추가 key | 계약서 정의 | 비고 |
|----------|-----------|------|
| `llm_temperature` | 없음 | Android에서 전송, RPI BT_KEY_MAP에는 있음 |
| `llm_max_tokens` | 없음 | Android에서 전송, RPI BT_KEY_MAP에는 있음 |
| `tts_model` | 없음 | Android에서 전송 |
| `tts_default_style` | 없음 | Android에서 전송 |
| `tts_pitch_variance` | 없음 | Android에서 전송 |
| `stt_language` | 없음 | Android에서 전송 |
| `stt_vad_aggressiveness` | 없음 | Android에서 전송 |
| `stt_silence_threshold_ms` | 없음 | Android에서 전송 |
| `stt_max_recording_seconds` | 없음 | Android에서 전송 |
| `proactive_talk_min_delay` | 없음 | Android에서 전송 |
| `proactive_talk_max_delay` | 없음 | Android에서 전송 |
| `context_window_size` | 없음 | Android에서 전송 |
| `memory_extraction_interval` | 없음 | Android에서 전송 |
| `evolution_interval` | 없음 | Android에서 전송 |

**중요**: `toSettingPairs()`와 `toMap()`은 포함하는 키가 서로 다릅니다.
- `toSettingPairs()`: 25개 키 (wifi_ssid, wifi_password 미포함)
- `toMap()`: 27개 키 (wifi_ssid, wifi_password 포함)
- `SettingsRepository.saveSetting()` 내부에서는 `btRepo.sendSetting(key, value)` 호출 (개별 전송)

**SettingsScreen에서 직접 호출하는 키들:**
- `wifi_ssid`, `wifi_password` — `onSettingChange("wifi_ssid", ...)` 형태로 직접 전달

### 1.3 설정 초기 로딩 (settings_request 흐름)

```
[앱 시작: MainActivity.onCreate()]
  BluetoothRepository 생성
  SettingsViewModel 생성
    → init 블록: btRepo.settingsResponse.collect { ... } 시작 (구독 준비)

[사용자가 DeviceSelectionScreen에서 디바이스 선택]
  ChatViewModel.connect(address) 호출
    → BluetoothRepository.connect(address)
      → ConnectionManager.connect() 성공
      → reconnectionManager.onConnected() 호출
        → onReconnected 콜백 실행 (scope.launch):
          1. messageParser.reset()
          2. startReceiveLoop()        ← 수신 루프 시작
          3. startInitialization()     ← 초기화 시작 (핵심!)

[BluetoothRepository.startInitialization()]
  initializationComplete = false
  15초 타임아웃 설정 (initializationTimeout)
  sendStatusRequest()     → {"type":"status_request"}\n
  sendSettingsRequest()   → {"type":"settings_request"}\n

[RPI 응답 수신]
  status 응답 → _deviceStatus 업데이트
               → initializationTimeout.cancel() (초기화 완료)
  settings_response 응답 → _settingsResponse.emit(Settings(values=...))

[SettingsViewModel.init 블록 collect]
  settingsResponse 수신
  settingsRepo.applyRemoteSettings(remoteSettings)
    → AppSettings.fromMap(settings.values)
    → _settings.value = 업데이트된 AppSettings
    → SettingsScreen에 즉시 반영 (StateFlow)
```

**주의사항**: `startInitialization()`은 `onReconnected` 콜백 내에서 `scope.launch { ... }` 비동기로 실행됩니다. 즉, connect() 반환 시점에 아직 status_request/settings_request가 전송되지 않았을 수 있습니다.

### 1.4 setting_ack 처리

**현재 구현 흐름:**
```
RPI → Android: {"type":"setting_ack","key":"llm_model","success":true,"message":""}
  ↓
BluetoothRepository.processIncomingMessage(IncomingMessage.SettingAck)
  → _settingAcks.emit(SettingAck(key, success, message))

IBluetoothRepository.settingAcks: Flow<SettingAck> ← 정의됨
```

**문제**: `SettingsViewModel`이 `settingAcks` Flow를 구독하지 않습니다.

`SettingsViewModel.init` 블록:
```kotlin
init {
    viewModelScope.launch {
        btRepo.settingsResponse.collect { remoteSettings ->  // settingsResponse만 구독
            settingsRepo.applyRemoteSettings(remoteSettings)
        }
    }
}
```

`settingAcks`는 인터페이스에 정의되어 있고 `BluetoothRepository`에서 emit하지만, `SettingsViewModel`이나 `ChatViewModel`에서 **구독하지 않습니다**.

**결과**:
- 설정 변경 성공/실패 여부를 ACK로 확인할 수 없음
- `saveAllSettings()` 완료 시 예외가 없으면 무조건 SUCCESS 처리
- ACK에서 `success=false`가 와도 UI에 반영 안 됨

### 1.5 발견된 문제

**[문제 S1] SettingsViewModel이 setting_ack를 구독하지 않음 (심각도: MEDIUM)**
- 위치: `SettingsViewModel.kt` - init 블록
- 현상: `btRepo.settingAcks`를 collect하는 코드가 없음
- 영향: 설정 변경 후 RPI가 `success=false`를 반환해도 Android UI는 성공으로 표시
- 재현: 유효하지 않은 값(예: `silence_timeout="invalid"`)을 설정 → ACK 미도착 또는 success=false → UI는 "설정 저장됨" 표시

**[문제 S2] saveAllSettings 중 첫 번째 실패 시 나머지 설정 전송 중단 (심각도: MEDIUM)**
- 위치: `SettingsViewModel.saveAllSettings()` - try/catch 구조
```kotlin
for ((key, value) in changesToSend) {
    settingsRepo.saveSetting(key, value)  // 예외 발생 시 루프 중단
}
```
- 현상: 10개 설정 변경 중 3번째 전송 실패 시 4~10번째 설정이 전송되지 않음
- 영향: 부분 설정 적용 상태로 저장됨. pendingChanges.clear()도 실행되어 실패한 설정들이 다음 save 시도에 포함되지 않음

**[문제 S3] applyRemoteSettings가 기존 로컬 설정을 완전히 덮어씀 (심각도: LOW)**
- 위치: `SettingsRepository.applyRemoteSettings()`
```kotlin
fun applyRemoteSettings(settings: Settings) {
    _settings.value = AppSettings.fromMap(settings.values)  // 기존 값 무시
}
```
- 현상: RPI가 계약서 11개 키만 반환하면, Android의 로컬에서 변경한 `llm_temperature` 등 추가 설정이 기본값으로 리셋됨
- 재현: 로컬에서 llm_temperature=0.9로 변경 → 저장 전에 "디바이스에서 로드" 클릭 → llm_temperature가 기본값(0.8)으로 리셋

**[문제 S4] WiFi 설정이 setting 메시지가 아닌 별도 처리 경로 없음 (심각도: LOW)**
- `SettingsScreen`에서 `wifi_ssid`, `wifi_password`는 `onSettingChange`로 처리됨
- 이는 `setting` 메시지(`{"type":"setting","key":"wifi_ssid","value":"..."}`)로 전송됨
- 계약서는 `wifi_config` 메시지(`{"type":"wifi_config","ssid":"...","password":"..."}`)를 별도로 정의
- 현재 Android 구현은 wifi를 개별 `setting` 키로 전송하지, `wifi_config` 메시지로 전송하지 않음
- RPI `handler.py`에서는 `wifi_config` 타입을 별도 핸들러로 처리

---

## 2. 채팅 흐름 분석

### 2.1 메시지 전송 흐름도

```
[ChatScreen.kt]
  사용자가 OutlinedTextField에 입력 (최대 4000자 제한 - UI 레벨)
  전송 버튼 클릭 → onSend() 호출

[ChatViewModel.sendMessage()]
  text = _inputText.value.trim()
  if (text.isEmpty()) → 무시 (Log.d)
  if (text.length > 4000) → 무시 (Log.w)

  userMessage = ChatMessage.fromUser(text)
  _messages.value = _messages.value + userMessage  ← 즉시 UI에 사용자 메시지 추가
  _inputText.value = ""                             ← 입력창 초기화

  viewModelScope.launch:
    result = btRepo.sendChat(text)
    if (result.isSuccess) → Log.i("채팅 전송 성공")
    else → Log.e("채팅 전송 실패: ...")

[BluetoothRepository.sendChat(text)]
  data = service.prepareMessage(OutgoingMessage.Chat(text))
    → MessageProtocol.serialize(): {"type":"chat","text":"<text>"}
    → JSON + "\n"
  withTimeoutOrNull(5000ms):
    service.sendData(data)
      → UTF-8 변환, 크기 검증(4096 bytes), outputStream.write + flush
  실패 시: addToPendingQueue(OutgoingMessage.Chat(text))
           → 재연결 후 자동 재전송됨
```

**주의**: ChatViewModel.MAX_MESSAGE_LENGTH = 4000, ChatScreen의 `MAX_MESSAGE_LENGTH` = 4000 (둘 다 4000).
ViewModel에서 4000자까지 허용, 서비스 레벨(BluetoothService)에서 4096 바이트까지 허용.
한글 1자 = 3 UTF-8 바이트이므로, 4000자 한글 = 12000 바이트 → 4096 바이트 초과 가능!

### 2.2 메시지 수신 흐름도

```
[BluetoothRepository.startReceiveLoop()]
  IO 디스패처에서 실행
  withTimeoutOrNull(120000ms):
    inputStream.read(buffer: ByteArray(4096))
    → bytesRead == -1: EOF 감지 → break (onConnectionLost 호출)
    → 타임아웃: onConnectionLost() 호출
    → 정상: UTF-8 변환 (손상된 바이트 → '?' 대체, 16진수 로깅)

  messageParser.feed(data)
    → StringBuilder 버퍼에 데이터 추가 (Mutex로 동기화됨)
    → "\n" 기준으로 완성된 JSON 줄 분리
    → MessageProtocol.deserialize(line): IncomingMessage 타입으로 파싱
    → 완성된 메시지 리스트 반환

  processIncomingMessage(msg):
    Status → _deviceStatus.value 업데이트 + 초기화 완료 처리
    ChatResponse → ChatMessage.fromCharacter(text, emotion) → _incomingMessages.emit
    SettingAck → _settingAcks.emit
    Error → _errors.emit
    SettingsResponse → Settings(values=...) → _settingsResponse.emit
    VoiceTranscript → ChatMessage.fromVoiceTranscript(text, source) → _incomingMessages.emit
    Ping → sendPong() 자동 응답 (결과 확인하고 실패 시 Log.e)

[ChatViewModel.collectIncomingMessages()]
  viewModelScope.launch:
    btRepo.incomingMessages.collect { message ->
      _messages.value = _messages.value + message
    }

[ChatViewModel.collectErrors()]
  viewModelScope.launch:
    btRepo.errors.collect { error ->
      errorMessage = ChatMessage.fromCharacter("[오류] ${error.message}", "neutral")
      _messages.value = _messages.value + errorMessage
    }
```

### 2.3 emotion 처리

**Android 수신 측 (ChatMessage 모델):**
```kotlin
data class ChatMessage(
    val emotion: String = "neutral",  // 기본값 "neutral"
    ...
)

fun fromCharacter(text: String, emotion: String = "neutral"): ChatMessage
```

**BluetoothRepository에서 ChatResponse 처리:**
```kotlin
is IncomingMessage.ChatResponse -> {
    val chatMsg = ChatMessage.fromCharacter(
        text = message.text,
        emotion = message.emotion   // RPI가 보낸 emotion 그대로 사용
    )
    _incomingMessages.emit(chatMsg)
}
```

**ChatScreen UI에서 emotion 표시:**
- ChatScreen.kt는 `ChatBubble(message = message)` 컴포넌트로 메시지 표시
- ChatBubble 컴포넌트는 별도 파일에 구현되어 있음 (분석 파일 목록에 없음)
- ChatMessage.emotion 필드가 ChatBubble에서 어떻게 사용되는지는 ChatBubble 구현에 의존

**계약서 emotion 값**: `neutral` | `happy` | `sad` | `angry` | `surprised` | `worried`

**문제 없음**: Android는 emotion 값을 그대로 전달하므로, 표시는 ChatBubble 구현에 달림.

### 2.4 voice_transcript 처리

**BluetoothRepository:**
```kotlin
is IncomingMessage.VoiceTranscript -> {
    _incomingMessages.emit(
        ChatMessage.fromVoiceTranscript(
            text = message.text,
            source = message.source
        )
    )
}
```

**ChatMessage.fromVoiceTranscript:**
```kotlin
fun fromVoiceTranscript(text: String, source: String): ChatMessage = ChatMessage(
    text = text,
    isFromUser = (source == "user")   // source=="user"이면 사용자 메시지로 표시
)
```

**결론**: `voice_transcript` 수신 시 `incomingMessages` Flow로 emit되어 ChatViewModel이 자동으로 수신하고 채팅 목록에 추가됩니다. `source == "user"`이면 사용자 메시지 버블로, 그 외는 캐릭터 버블로 표시됩니다.

**주의**: `voice_transcript`에는 `emotion` 필드가 없습니다. `fromVoiceTranscript`는 emotion을 기본값 `"neutral"`로 설정합니다.

### 2.5 발견된 문제

**[문제 C1] 한글 메시지 4000자 전송 시 4096 바이트 초과 가능 (심각도: HIGH)**
- 위치: `ChatViewModel.sendMessage()`, `BluetoothService.sendData()`
- 현상:
  - ChatViewModel은 문자(char) 단위로 4000자 제한 체크
  - BluetoothService는 바이트 단위로 4096 바이트 제한 체크
  - 한글 1자 = UTF-8 3바이트 → 4000자 한글 = 최대 12000 바이트 → 4096 바이트 크게 초과
- 영향: `BluetoothService.sendData()` 내에서 `IllegalArgumentException` 발생, 전송 실패 후 pendingQueue에 저장됨 → 재연결 후 재전송 시도하지만 동일하게 실패 (무한 큐)
- 테스트: `ChatViewModelTest`에서 "한글 4000자 메시지는 정상 전송된다" 테스트가 존재하지만, 이는 Mock을 사용하므로 실제 바이트 크기 검증이 되지 않음

**[문제 C2] 채팅 전송 실패 시 UI에 에러 표시 없음 (심각도: MEDIUM)**
- 위치: `ChatViewModel.sendMessage()`
```kotlin
val result = btRepo.sendChat(text)
if (result.isSuccess) {
    Log.i(TAG, "채팅 전송 성공")
} else {
    Log.e(TAG, "채팅 전송 실패: ...")  // 로그만, UI 업데이트 없음
}
```
- 현상: 전송 실패해도 사용자 메시지는 이미 채팅 목록에 추가되어 있고, 실패 표시가 없음
- 영향: 사용자는 메시지가 전송됐다고 착각할 수 있음 (실제로는 큐에 대기 중)
- pendingMessageCount로 대기 중인 메시지 개수는 알 수 있으나, 어떤 메시지가 실패했는지 UI에서 불분명

**[문제 C3] ChatRepository가 ChatViewModel과 연결되지 않음 (심각도: INFO)**
- 위치: `ChatRepository.kt`, `ChatViewModel.kt`
- 현상: `ChatRepository`가 독립적으로 구현되어 있으나 `ChatViewModel`에서 사용하지 않음
- `ChatViewModel`은 `btRepo.incomingMessages`를 직접 구독하여 `_messages` StateFlow를 관리
- `ChatRepository`는 테스트 목적의 독립 컴포넌트로 보임

---

## 3. 앱 초기화 시퀀스 분석

### 3.1 실제 구현된 초기화 시퀀스

```
1. [MainActivity.onCreate()]
   - BluetoothAdapter 획득
   - 의존성 체인 생성: MessageProtocol → BluetoothConnectionManager → BluetoothService
                      → BluetoothRepository → SettingsRepository
   - ChatViewModel, SettingsViewModel 생성
   - Bluetooth 활성화 상태 설정
   - setContent(): MainScreen → NavGraph 호출
   - 블루투스 권한 요청: requestBluetoothPermissions()

2. [권한 부여 후: onPermissionsGranted()]
   - chatViewModel.loadPairedDevices()
   → btRepo.getPairedDevices() → connectionManager.getPairedDevices()

3. [NavGraph 시작 화면: DeviceSelectionScreen (startDestination)]
   - 페어링된 디바이스 목록 표시
   - 사용자가 디바이스 선택

4. [사용자 디바이스 선택: onDeviceSelected(address)]
   - chatViewModel.connect(address) 호출
   → BluetoothRepository.connect(address)
     a) service.updateConnectionState(CONNECTING)
     b) connectionManager.connect(address) → RFCOMM 소켓 연결 시도
     c) 성공: service.updateConnectionState(CONNECTED)
     d) reconnectionManager.onConnected()
        → onReconnected 콜백 (비동기 scope.launch):
           1. messageParser.reset()
           2. startReceiveLoop()
           3. startInitialization()
              - sendStatusRequest() → {"type":"status_request"}\n
              - sendSettingsRequest() → {"type":"settings_request"}\n
              - 15초 타임아웃 설정

5. [연결 완료 후 자동 화면 전환]
   - DeviceSelectionScreen의 onConnected() 콜백: navigate("chat")
   - ChatScreen 표시

6. [RPI 응답 수신]
   - status_response → deviceStatus 업데이트 + 초기화 완료 표시
   - settings_response → SettingsViewModel의 settingsResponse collect → UI 반영
```

### 3.2 계약서와의 차이

**계약서 3절 정의된 연결 흐름:**
```
1. Android에서 RPi 블루투스 장치 검색/선택
2. RFCOMM 연결 수립
3. RPi → Android: {"type":"status","state":"idle","mic":false,"bt":true}  ← RPI 자동 전송
4. Android → RPi: {"type":"settings_request"}
5. RPi → Android: {"type":"settings_response","settings":{...}}
6. 이후 양방향 메시지 교환 시작
```

**실제 Android 구현과의 차이:**

| 항목 | 계약서 | 실제 Android 구현 | 차이 |
|------|--------|------------------|------|
| 3번 단계: RPi 자동 status 전송 | RPi가 연결 직후 자동 전송 | Android는 수동으로 status_request 전송 | **계약서 위반 (RPi 측 미구현 보완 처리)** |
| 4번 단계: settings_request | Android가 4번째로 전송 | Android가 status_request와 함께 3번째로 전송 | **순서 차이 (영향 없음)** |
| status_request 자동 전송 | 계약서 미명시 | startInitialization()에서 자동 전송 | **추가 구현 (호환) |

**Android의 대응 전략 (계약서 3번 단계 보완):**
- RPI가 연결 직후 status를 자동 전송하지 않는 것을 Android가 `status_request`를 먼저 보내는 방식으로 보완
- `startInitialization()`에서 `sendStatusRequest()` + `sendSettingsRequest()` 연속 전송
- 15초 타임아웃으로 응답이 없으면 `INIT_TIMEOUT` 에러 emit (연결 끊기지 않음)

**[차이 I1] status_request를 settings_request와 동시에 전송 (심각도: INFO)**
- 계약서 4번 단계(settings_request)에 앞서 status_request도 함께 전송
- RPI가 두 요청을 순서대로 처리하면 문제없지만, RPI의 응답 순서에 따라 settings_response가 status보다 먼저 올 수 있음
- Android 수신 측은 메시지 타입별로 독립 처리하므로 순서 무관하게 정상 동작

---

## 4. 에러 처리 분석

### 4.1 BT 에러 코드 처리 현황

**Android가 수신하는 error 메시지:**
```kotlin
is IncomingMessage.Error -> {
    _errors.emit(BluetoothError(code = message.code, message = message.message))
}
```

**ChatViewModel에서 error 처리:**
```kotlin
btRepo.errors.collect { error ->
    Log.e(TAG, "에러 수신: code=${error.code}, message=${error.message}")
    val errorMessage = ChatMessage.fromCharacter(
        text = "[오류] ${error.message}",
        emotion = "neutral"
    )
    _messages.value = _messages.value + errorMessage
}
```

**에러 코드별 처리 현황:**

| 계약서 에러 코드 | Android 처리 | 비고 |
|----------------|-------------|------|
| `API_KEY_INVALID` | 채팅 목록에 `[오류] <message>` 표시 | 코드별 차별화 없음 |
| `NETWORK_ERROR` | 채팅 목록에 `[오류] <message>` 표시 | 코드별 차별화 없음 |
| `STT_FAILED` | 채팅 목록에 `[오류] <message>` 표시 | 코드별 차별화 없음 |
| `TTS_FAILED` | 채팅 목록에 `[오류] <message>` 표시 | 코드별 차별화 없음 |
| `LLM_FAILED` | 채팅 목록에 `[오류] <message>` 표시 | 코드별 차별화 없음 |
| `AUDIO_DEVICE_ERROR` | 채팅 목록에 `[오류] <message>` 표시 | 코드별 차별화 없음 |
| `UNKNOWN_ERROR` | 채팅 목록에 `[오류] <message>` 표시 | 코드별 차별화 없음 |
| `CHAT_ERROR` (계약서 외) | 채팅 목록에 `[오류] <message>` 표시 | RPI가 실제로 사용하는 코드 |
| `INIT_TIMEOUT` (내부 발생) | 에러 emit됨, ChatViewModel에서 채팅 목록에 표시 | Android 내부 생성 코드 |

**주요 관찰:**
- Android는 모든 에러 코드를 동일하게 처리 (코드별 차별화 없음)
- 에러 메시지가 채팅 목록에 삽입되는 방식이므로, 설정 화면에서 발생한 에러(예: API 키 무효)도 채팅 화면에 표시됨
- `SettingsViewModel`은 `errors` Flow를 구독하지 않음 (설정 화면 전용 에러 표시 없음)
- RPI가 실제 전송하는 `CHAT_ERROR` 코드는 계약서에 없는 코드이나 Android는 동일하게 처리

### 4.2 UI 에러 표시 방식

```
에러 종류별 UI 표시:

1. BT 연결 끊김 / 재연결 중:
   - connectionState = DISCONNECTED → ConnectionStatus 컴포넌트에 표시
   - ChatScreen TopAppBar의 ConnectionStatus로 표시됨

2. 수신 에러 메시지 (error 타입):
   - ChatViewModel.collectErrors() → "[오류] {message}" 형태로 채팅 목록에 추가

3. 설정 저장 실패 (BT 연결 없음, 예외 발생):
   - SettingsViewModel.saveAllSettings() catch → saveStatus = ERROR
   - SettingsScreen에서 Snackbar "설정 저장에 실패했습니다" 표시

4. 초기화 타임아웃 (INIT_TIMEOUT):
   - BluetoothRepository.startInitialization() → _errors.emit(BluetoothError("INIT_TIMEOUT", "서버 초기화 응답 대기 중..."))
   - ChatViewModel → "[오류] 서버 초기화 응답 대기 중..." 채팅 목록에 표시

5. 재연결 최대 횟수 초과:
   - connectionState = ERROR → UI에 표시 (ConnectionStatus 컴포넌트)
```

---

## 5. 상태 동기화 분석

### 5.1 status 메시지 수신 후 UI 상태 업데이트

**BluetoothRepository:**
```kotlin
is IncomingMessage.Status -> {
    _deviceStatus.value = DeviceStatus.fromStatusMessage(
        state = message.state,
        mic = message.mic,
        bt = message.bt
    )
}
```

**ChatViewModel:**
```kotlin
val deviceStatus: StateFlow<DeviceStatus> = btRepo.deviceStatus  // 위임
```

**ChatScreen:**
```kotlin
val devStatus by deviceStatus.collectAsState()
// TopAppBar ConnectionStatus에 표시
// ChatInputBar에서 micEnabled 사용
```

**state 값 매핑:**
- 계약서: `idle`, `listening`, `processing`, `thinking`, `speaking`, `error`
- `DeviceStatus.fromStatusMessage()` 함수가 state 문자열을 `DeviceState` enum으로 변환

### 5.2 BT 연결/해제 상태 UI 표시

```kotlin
// ChatViewModel.kt
val connectionState: StateFlow<ConnectionState> = btRepo.connectionState  // 위임

// ChatScreen.kt - TopAppBar
ConnectionStatus(
    connectionState = connState,
    deviceStatus = devStatus
)
```

`ConnectionState` enum: `DISCONNECTED`, `CONNECTING`, `CONNECTED`, `ERROR`

### 5.3 앱 백그라운드 전환 시 BT 연결 유지

`BluetoothRepository`의 수신 루프는 `CoroutineScope(Dispatchers.IO + SupervisorJob())`에서 실행됩니다. 이 스코프는 `lifecycleScope`와 연결되어 있습니다.

**MainActivity.kt:**
```kotlin
val btRepo = BluetoothRepository(btService, lifecycleScope, connectionManager)
```

`lifecycleScope`를 사용하므로 Activity가 onDestroy될 때 코루틴이 취소됩니다. 백그라운드(onPause/onStop) 상태에서는 연결이 유지됩니다.

**단, 주의사항:**
- Android의 절전 모드 또는 도즈 모드(Doze Mode) 활성화 시 블루투스 작업이 제한될 수 있음
- 시스템이 Activity를 종료시키면 연결도 끊어짐 (Foreground Service로 실행하지 않음)

---

## 6. 잠재적 문제 식별

### 6.1 UI 스레드에서 BT 작업 수행 여부

`ChatViewModel.sendMessage()` 분석:
```kotlin
fun sendMessage() {
    val text = _inputText.value.trim()  // OK - 단순 접근
    val userMessage = ChatMessage.fromUser(text)
    _messages.value = _messages.value + userMessage  // OK - StateFlow 업데이트 (Main 안전)
    _inputText.value = ""

    viewModelScope.launch {  // OK - 코루틴으로 비동기 처리
        val result = btRepo.sendChat(text)
        ...
    }
}
```

`BluetoothRepository.sendChat()`:
```kotlin
withContext(Dispatchers.IO) {
    service.sendData(data)  // IO 디스패처에서 실행
}
```

**결론**: BT 작업은 올바르게 IO 디스패처에서 실행됩니다. UI 스레드 블로킹 없음.

### 6.2 Coroutine/Flow 사용 패턴

**긍정적 패턴:**
- `StateFlow`로 UI 상태 관리 (Hot, 즉시 최신값 제공)
- `SharedFlow`로 단발성 이벤트 처리 (incomingMessages, settingAcks 등)
- `withContext(Dispatchers.IO)` 사용으로 BT I/O 올바르게 처리
- `withTimeoutOrNull()` 사용으로 타임아웃 처리

**우려 사항:**

**[문제 P1] onReconnected 콜백이 비동기로 실행됨 (심각도: LOW)**
- `reconnectionManager.onReconnected = { scope.launch { ... } }` 구조
- 콜백이 시작되지만 완료를 기다리지 않음
- connect() 메서드가 반환된 후에 초기화(startInitialization)가 비동기로 실행됨
- 실제 영향: 낮음 (타이밍 이슈이지만 15초 타임아웃으로 보완)

**[문제 P2] SharedFlow 구독자 없을 때 이벤트 손실 (심각도: MEDIUM)**
- `_incomingMessages`, `_settingAcks`, `_settingsResponse`, `_errors`는 모두 `MutableSharedFlow()`
- 기본 replay = 0 이므로 구독자가 없으면 이벤트 손실
- `SettingsViewModel.init`에서 `settingsResponse.collect`가 시작되기 전에 응답이 오면 손실 가능
- 재현: 앱 시작 후 ViewModel init 전에 settings_response 수신 시

### 6.3 메모리 누수 위험

`BluetoothRepository`가 `lifecycleScope`를 사용하므로 Activity 생명주기와 연결됩니다. Activity 재생성(화면 회전 등) 시 새로운 `BluetoothRepository`가 생성될 수 있습니다.

**분석:**
- `MainActivity`에서 `BluetoothRepository`를 직접 생성하고 ViewModel에 전달
- `ChatViewModel`, `SettingsViewModel`은 `ViewModel`을 상속하므로 Activity 재생성에도 유지됨
- 하지만 `btRepo`는 Activity 재생성 시 새로 생성됨 → 이전 btRepo의 coroutine scope가 정리됨

**[문제 M1] Activity 재생성 시 BT 연결 끊어짐 (심각도: MEDIUM)**
- 화면 회전 등 Activity 재생성 시 새 `BluetoothRepository` 생성
- 이전 연결이 끊어지고 새 연결 필요
- `ChatViewModel`은 이전 `btRepo` 참조를 계속 가지고 있을 수 있음
- 권장: `BluetoothRepository`를 `Application` 수준 Singleton으로 관리 또는 `ViewModel`에서 생성

### 6.4 Android 권한 처리 완전성

**현재 구현:**
```kotlin
// MainActivity.kt
private fun requestBluetoothPermissions() {
    if (BluetoothPermissionHelper.hasAllPermissions(this)) {
        onPermissionsGranted()
    } else {
        permissionLauncher.launch(BluetoothPermissionHelper.getRequiredPermissions())
    }
}

private fun onPermissionsGranted() {
    chatViewModel.loadPairedDevices()
}
```

**권한 부여 거부 시 처리:**
- `permissionLauncher` 콜백에서 `allGranted == false`이면 `onPermissionsGranted()` 미호출
- 즉, 페어링된 디바이스 목록이 로드되지 않음
- **문제**: 권한 거부 시 사용자에게 "권한이 필요합니다" 메시지가 표시되지 않음
- UI는 빈 디바이스 목록만 표시됨

---

## 7. RPI-Android 설정/채팅 불일치 항목

### 7.1 불일치 목록

| 번호 | 항목 | 심각도 | 현상 | 영향 | 권장 수정 |
|------|------|--------|------|------|---------|
| U1 | WiFi 설정 전송 방식 | HIGH | Android: `setting` 메시지로 wifi_ssid/wifi_password 개별 전송. RPI: `wifi_config` 메시지로 일괄 수신 처리 | WiFi 설정이 RPI에 반영되지 않음. handler.py의 _handle_wifi_config가 호출되지 않음 | SettingsScreen에서 WiFi 변경 시 `sendWifiConfig(ssid, password)` 호출하도록 변경 |
| U2 | error 코드 불일치 | MEDIUM | RPI: `CHAT_ERROR` 전송. 계약서: `LLM_FAILED` 정의 | Android에서 에러 코드별 처리 없으므로 실용적 영향 없음. 단, 추후 코드별 처리 구현 시 혼란 | RPI에서 `LLM_FAILED` 등 계약서 코드 사용, 또는 계약서에 `CHAT_ERROR` 추가 |
| U3 | settings_response 키 범위 | MEDIUM | RPI: BT_KEY_MAP 24개+ 키 반환. 계약서: 11개 키 정의. Android: fromMap에서 알려진 키만 매핑, 미지 키 무시 | Android는 알 수 없는 키를 무시하므로 파싱 오류 없음. 단, RPI가 반환한 추가 설정이 Android UI에 반영됨 | Android fromMap이 알려진 키만 처리하므로 현재 동작 양호 |
| U4 | setting_ack 미구독 | MEDIUM | Android SettingsViewModel이 settingAcks Flow 미구독 | 설정 저장 실패(success=false) 시 UI에 미반영 | SettingsViewModel에서 settingAcks.collect 추가 |
| U5 | 연결 직후 status 자동 전송 없음 | MEDIUM | 계약서: RPi가 연결 직후 status 자동 전송. RPI: 미구현 | Android가 status_request를 직접 전송하여 보완 중. 현재 기능적 영향 없음 | RPI에서 _replace_connection() 후 status 자동 전송 추가 |
| U6 | 한글 4000자 → 4096 바이트 초과 | HIGH | ChatViewModel: 4000자(char) 제한. BluetoothService: 4096 바이트 제한. 한글 3바이트/자 | 한글 4000자 = 12000바이트 → 전송 실패, pendingQueue에 저장, 영구 재시도 실패 | ChatViewModel에서 바이트 단위 검증 추가 (예: text.toByteArray(UTF_8).size > 3500) |
| U7 | settings_request/status_request 전송 타임아웃 없음 | LOW | sendStatusRequest(), sendSettingsRequest()에 타임아웃 없음 | 소켓 문제 시 전송 블로킹 가능 | 5초 타임아웃 추가 (다른 전송 메서드와 통일) |
| U8 | applyRemoteSettings가 로컬 확장 설정을 덮어씀 | LOW | RPI settings_response가 11개 키만 반환 시 나머지 로컬 설정 기본값으로 리셋 | 로컬에서 llm_temperature 등을 변경 후 "디바이스에서 로드" 시 손실 | fromMap에서 미포함 키는 현재 값 유지 |

---

## 8. 종합 권장사항

### 8.1 즉시 수정 (Critical)

**[권장 1] 한글/멀티바이트 문자 메시지 바이트 크기 검증 (문제 C1, U6)**

`ChatViewModel.sendMessage()` 또는 `BluetoothService.prepareMessage()`에서 바이트 크기를 사전에 검증해야 합니다:
```kotlin
// 4096 바이트 제한이 있으므로 안전 마진 고려 (JSON 오버헤드 약 20바이트)
val MAX_BYTE_SIZE = 3500  // 안전 마진 포함
val textBytes = text.toByteArray(Charsets.UTF_8)
if (textBytes.size > MAX_BYTE_SIZE) {
    Log.w(TAG, "메시지 바이트 크기 초과 무시 (${textBytes.size}/${MAX_BYTE_SIZE})")
    return
}
```

### 8.2 높은 우선순위 수정

**[권장 2] WiFi 설정 전송 방식 수정 (문제 U1)**

`SettingsScreen.kt`에서 WiFi SSID/비밀번호 변경 시 `wifi_config` 메시지로 전송하도록 수정 필요. 현재 `onSettingChange("wifi_ssid", it)` 방식은 `setting` 메시지로 전송되어 RPI의 `wifi_config` 핸들러를 호출하지 않습니다.

**[권장 3] SettingsViewModel에서 setting_ack 구독 추가 (문제 S2, U4)**

```kotlin
// SettingsViewModel.init에 추가
viewModelScope.launch {
    btRepo.settingAcks.collect { ack ->
        if (!ack.success) {
            // 실패한 설정 키를 pendingChanges에 다시 추가하거나 에러 표시
            _saveStatus.value = SaveStatus.ERROR
        }
    }
}
```

**[권장 4] saveAllSettings에서 개별 실패 처리 (문제 S2)**

현재 구조는 첫 번째 예외 발생 시 전체 루프가 중단됩니다. 각 설정 전송을 독립적으로 처리하여 일부 실패해도 나머지가 전송되도록 개선이 필요합니다.

### 8.3 중간 우선순위

**[권장 5] 채팅 전송 실패 UI 표시 (문제 C2)**

`ChatViewModel.sendMessage()`에서 전송 실패 시 pendingMessageCount > 0을 활용하거나 메시지 전송 상태를 ChatMessage에 추가하여 사용자에게 표시합니다.

**[권장 6] BluetoothRepository를 Application 수준으로 이동 (문제 M1)**

Activity 재생성에도 BT 연결을 유지하려면 `BluetoothRepository`를 `Application` 클래스나 Hilt/Koin 등 DI 프레임워크를 사용해 싱글턴으로 관리해야 합니다.

**[권장 7] 권한 거부 처리 (6.4 항목)**

권한 거부 시 사용자에게 안내 메시지 표시 및 설정 화면 이동 버튼 제공이 필요합니다.

### 8.4 낮은 우선순위

**[권장 8] applyRemoteSettings 병합 전략 변경 (문제 S3, U8)**

RPI가 모르는 키(Android 전용 확장 설정)는 기존 로컬 값을 유지하도록 fromMap 로직 개선합니다.

**[권장 9] 에러 코드별 처리 추가**

향후 계약서 에러 코드를 기반으로 코드별 다른 UI 표시 또는 자동 복구 로직 추가를 권장합니다.

---

## 부록: 핵심 파일 위치 참조

| 파일 | 경로 |
|------|------|
| ChatViewModel | `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/viewmodel/ChatViewModel.kt` |
| SettingsViewModel | `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt` |
| BluetoothRepository | `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt` |
| IBluetoothRepository | `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/bluetooth/IBluetoothRepository.kt` |
| AppSettings | `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/data/model/AppSettings.kt` |
| ChatMessage | `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/data/model/ChatMessage.kt` |
| SettingsRepository | `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/data/repository/SettingsRepository.kt` |
| ChatScreen | `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/ui/screens/ChatScreen.kt` |
| SettingsScreen | `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt` |
| MainActivity | `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/MainActivity.kt` |
| 계약서 | `/home/ubuntu/first/docs/plans/2026-03-02-shared-interface-contract.md` |
| 기존 분석 | `/home/ubuntu/first/docs/analysis/message-flow-analysis.md` |
