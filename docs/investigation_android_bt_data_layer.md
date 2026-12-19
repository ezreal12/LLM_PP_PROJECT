# Android BT 통신 및 데이터 레이어 심층 분석 보고서

> **목적**: 음성 채팅과 텍스트 채팅을 단일 실시간 동기화 채팅 시스템으로 통합하기 위한 Android 측 BT 통신 및 데이터 관리 코드 분석
> **작성일**: 2026-03-17
> **분석 범위**: `bluetooth/` 패키지 10개 파일, `data/model/` 5개 파일, `data/repository/` 2개 파일, 테스트 12개 파일

---

## 1. BT 메시지 수신/파싱 구조

### 1.1 수신 데이터 흐름 개요

```
BluetoothSocket (InputStream)
    │
    ▼
BluetoothRepository.startReceiveLoop()   ← 바이트 읽기 + UTF-8 디코딩
    │
    ▼
MessageParser.feed(data: String)         ← \n 기준 라인 분리 + 버퍼링
    │
    ▼
IMessageProtocol.deserialize(line)       ← JSON → IncomingMessage 변환
    │
    ▼
BluetoothRepository.processIncomingMessage()  ← 타입별 Flow 라우팅
```

### 1.2 MessageParser (`MessageParser.kt`)

- **파일**: `bluetooth/MessageParser.kt`
- **핵심 함수**: `feed(data: String): List<IncomingMessage>` (라인 38~67)
- **역할**: RFCOMM 소켓에서 수신된 데이터를 `\n` 기준으로 분리하여 완성된 메시지만 반환
- **버퍼링 메커니즘**: `StringBuilder` 기반 내부 버퍼에 수신 데이터를 축적하고, `\n`이 발견되면 해당 라인을 추출하여 `protocol.deserialize(line)` 호출
- **동시성 보호**: `Mutex`를 사용하여 `feed()`와 `reset()` 간의 경쟁 조건(race condition) 방지 (라인 26, 38, 76)
- **reset()**: 라인 76~80, 재연결 시 버퍼 초기화 (불완전한 이전 데이터 제거)

```
동작 예시:
feed("{'type':'pi")     → [] (버퍼에 보관)
feed("ng'}\n")          → [IncomingMessage.Ping] (완성된 메시지 반환)
feed("a\nb\n")          → [msg_a, msg_b] (다중 메시지 한 번에 처리)
```

### 1.3 MessageProtocol (`MessageProtocol.kt`)

- **파일**: `bluetooth/MessageProtocol.kt`
- **인터페이스**: `IMessageProtocol` (`IMessageProtocol.kt`, 라인 10~16)
  - `serialize(message: OutgoingMessage): String` - 발신 직렬화
  - `deserialize(json: String): IncomingMessage` - 수신 역직렬화
- **역직렬화 함수**: `deserialize(jsonStr: String): IncomingMessage` (라인 92~181)
- **파싱 방식**: `kotlinx.serialization.json.Json.parseToJsonElement()` → `jsonObject["type"]` 추출 → `when(type)` 분기
- **지원 수신 타입** (라인 104~177):

| type 값 | IncomingMessage 서브타입 | 라인 |
|---------|------------------------|------|
| `"status"` | `Status(state, mic, bt)` | 105~109 |
| `"chat_response"` | `ChatResponse(text, emotion)` | 110~113 |
| `"setting_ack"` | `SettingAck(key, success, message)` | 114~118 |
| `"error"` | `Error(code, message)` | 119~122 |
| `"settings_response"` | `SettingsResponse(settings: Map)` | 123~127 |
| `"voice_transcript"` | `VoiceTranscript(text, source)` | 128~131 |
| `"ping"` | `Ping` (object) | 132 |
| `"wifi_device_info"` | `WifiDeviceInfo(...)` | 134~143 |
| `"wifi_scan_result"` | `WifiScanResult(networks)` | 145~159 |
| `"wifi_connect_ack"` | `WifiConnectAck(ssid, accepted)` | 161~164 |
| `"wifi_status"` | `WifiStatus(ssid, phase, ...)` | 166~173 |
| 그 외 | `Unknown(rawJson)` | 174~177 |

### 1.4 BluetoothService의 파싱 보조 (`BluetoothService.kt`)

- **parseReceivedLine()**: 라인 67~81, 빈 라인 필터링 + `protocol.deserialize()` 호출 + 예외 안전 처리 (null 반환)
- **prepareMessage()**: 라인 51~55, `OutgoingMessage` → JSON + `"\n"` 변환 (RFCOMM 라인 프로토콜)

---

## 2. ChatMessage 모델 구조

### 2.1 데이터 클래스 정의 (`data/model/ChatMessage.kt`)

```kotlin
data class ChatMessage(
    val id: String = UUID.randomUUID().toString(),   // 고유 ID (자동 생성)
    val text: String,                                 // 메시지 텍스트
    val isFromUser: Boolean,                          // true=사용자, false=AI/캐릭터
    val emotion: String = "neutral",                  // 감정 상태 (캐릭터 메시지용)
    val timestamp: Long = System.currentTimeMillis()  // 밀리초 타임스탬프
)
```

### 2.2 팩토리 메서드 (companion object, 라인 15~31)

| 메서드 | 용도 | isFromUser | emotion |
|--------|------|-----------|---------|
| `fromUser(text)` | 사용자 텍스트 입력 | `true` | 기본값 `"neutral"` |
| `fromCharacter(text, emotion)` | 서버의 `chat_response` 응답 | `false` | 서버 지정값 |
| `fromVoiceTranscript(text, source)` | 서버의 `voice_transcript` | `source == "user"` | 기본값 `"neutral"` |

### 2.3 메시지 타입 구분 방법

- **사용자 vs AI 구분**: `isFromUser` 필드 (Boolean)
- **텍스트 vs 음성 구분**: **현재 구분 불가** - `fromUser()`와 `fromVoiceTranscript(source="user")`가 동일한 구조의 `ChatMessage`를 생성하며, 메시지의 원본 소스(텍스트/음성)를 식별할 필드가 없음
- **감정 정보**: `emotion` 필드는 `fromCharacter()`에서만 서버 값을 설정, `fromUser()`와 `fromVoiceTranscript()`는 항상 `"neutral"`

### 2.4 핵심 한계점

1. **메시지 소스 타입 부재**: 텍스트 채팅인지 음성 채팅인지 구분하는 필드(`MessageSource` enum 등)가 없음
2. **서버 메시지 ID 부재**: 서버 측 메시지 ID를 저장하지 않아 동기화/중복 제거 불가
3. **감정 정보 비대칭**: `fromVoiceTranscript()`는 감정 정보를 전달받지 않음 (서버의 `voice_transcript`에 `emotion` 필드가 없기 때문)

---

## 3. ChatRepository 구조

### 3.1 클래스 정의 (`data/repository/ChatRepository.kt`)

```kotlin
class ChatRepository {
    private val _messages = MutableStateFlow<List<ChatMessage>>(emptyList())
    val messages: StateFlow<List<ChatMessage>> = _messages.asStateFlow()
}
```

### 3.2 메시지 저장 방식

- **저장소**: **메모리 기반** (`MutableStateFlow<List<ChatMessage>>`)
- **영속성**: **없음** - 앱 프로세스 종료 시 모든 메시지 유실
- **동시성**: `StateFlow`의 원자적 업데이트 보장 (Kotlin coroutine thread-safety)

### 3.3 제공 메서드

| 메서드 | 라인 | 동작 |
|--------|------|------|
| `addUserMessage(text)` | 28~31 | `ChatMessage.fromUser(text)` 생성 → 리스트 추가 |
| `addCharacterMessage(text, emotion)` | 39~42 | `ChatMessage.fromCharacter(text, emotion)` 생성 → 리스트 추가 |
| `addVoiceTranscript(text, source)` | 51~54 | `ChatMessage.fromVoiceTranscript(text, source)` 생성 → 리스트 추가 |
| `clearMessages()` | 60~62 | 전체 리스트 초기화 |

### 3.4 리스트 관리 방식

- **추가**: `_messages.value = _messages.value + message` (불변 리스트 복사 + 새 요소 추가)
- **삭제**: `_messages.value = emptyList()` (전체 초기화만 지원, 개별 삭제 불가)
- **제한**: 메시지 개수 제한 없음 (메모리 누적 위험)

---

## 4. BT 메시지 -> ChatMessage 변환 로직

### 4.1 수신 메시지 라우팅 (`BluetoothRepository.processIncomingMessage()`, 라인 520~618)

```
IncomingMessage.ChatResponse
    ↓ (라인 536~544)
    ChatMessage.fromCharacter(text=message.text, emotion=message.emotion)
    ↓
    _incomingMessages.emit(chatMsg)     ← SharedFlow로 외부에 전달

IncomingMessage.VoiceTranscript
    ↓ (라인 575~583)
    ChatMessage.fromVoiceTranscript(text=message.text, source=message.source)
    ↓
    _incomingMessages.emit(...)         ← 동일한 SharedFlow로 전달
```

### 4.2 변환 경로 상세

**텍스트 채팅 응답** (`chat_response`):
```
서버 JSON: {"type":"chat_response","text":"안녕!","emotion":"happy"}
    → MessageProtocol.deserialize() → IncomingMessage.ChatResponse(text="안녕!", emotion="happy")
    → processIncomingMessage() → ChatMessage.fromCharacter(text="안녕!", emotion="happy")
    → _incomingMessages.emit() → ViewModel에서 수집 → ChatRepository.addCharacterMessage()
```

**음성 인식 결과** (`voice_transcript`):
```
서버 JSON: {"type":"voice_transcript","text":"오늘 날씨 어때?","source":"user"}
    → MessageProtocol.deserialize() → IncomingMessage.VoiceTranscript(text="오늘 날씨 어때?", source="user")
    → processIncomingMessage() → ChatMessage.fromVoiceTranscript(text="오늘 날씨 어때?", source="user")
    → _incomingMessages.emit() → ViewModel에서 수집 → ChatRepository.addVoiceTranscript()
```

### 4.3 핵심 관찰

- `ChatResponse`와 `VoiceTranscript`가 **동일한 `_incomingMessages` SharedFlow**로 emit됨 (라인 154~155)
- ViewModel이 이 Flow를 구독하여 `ChatRepository`에 저장하는 구조
- **BluetoothRepository 자체에는 ChatRepository 의존성이 없음** - 메시지를 Flow로 emit할 뿐, 저장은 ViewModel의 책임

---

## 5. 메시지 전송 흐름

### 5.1 사용자 텍스트 입력 → BT 전송 전체 흐름

```
[사용자 텍스트 입력]
    │
    ▼
ViewModel.sendChat(text)
    │
    ├─→ ChatRepository.addUserMessage(text)     ← UI 즉시 표시
    │
    ├─→ BluetoothRepository.sendChat(text)      ← BT 전송
    │       │
    │       ▼
    │   sendMessageInternal(OutgoingMessage.Chat(text), "채팅", addToQueue=true)
    │       │                                               (라인 489~490)
    │       ▼
    │   service.prepareMessage(message)          ← JSON 직렬화 + "\n"
    │       │                                       (BluetoothService.kt:51~55)
    │       ▼
    │   withTimeoutOrNull(BT_SEND_TIMEOUT_MS)    ← 5초 타임아웃
    │       │                                       (라인 467~470)
    │       ▼
    │   service.sendData(data)                   ← OutputStream.write() + flush()
    │       │                                       (BluetoothService.kt:97~121)
    │       ▼
    │   BluetoothSocket → RPi 서버
    │
    └─→ [전송 실패 시] addToPendingQueue(message)  ← 재연결 후 재전송
                                                     (라인 478)
```

### 5.2 sendMessageInternal 공통 로직 (`BluetoothRepository.kt`, 라인 458~481)

- **타임아웃**: `BT_SEND_TIMEOUT_MS` (5초) 적용 (`sendStatusRequest`, `sendSettingsRequest` 제외)
- **실패 시 큐잉**: `addToQueue=true`인 경우 `PendingMessageQueue`에 저장
- **재전송 지원**: `Chat`, `Setting`, `MicControl`, `WifiConfig`만 재전송 대상 (라인 117~123)

### 5.3 직렬화 예시

```kotlin
// OutgoingMessage.Chat(text="안녕하세요")
// → MessageProtocol.serialize() → {"type":"chat","text":"안녕하세요"}
// → BluetoothService.prepareMessage() → {"type":"chat","text":"안녕하세요"}\n
// → BluetoothService.sendData() → OutputStream.write(bytes) + flush()
```

---

## 6. BluetoothRepository와 Service의 관계

### 6.1 의존성 구조

```
BluetoothRepository
    ├── BluetoothService          (필수, 생성자 주입)
    │       └── IMessageProtocol  (직렬화/역직렬화)
    ├── BluetoothConnectionManager (선택적, 실제 소켓 관리)
    ├── MessageParser             (내부 생성, 스트림 파싱)
    ├── PendingMessageQueue       (내부 생성, 실패 메시지 큐)
    └── ReconnectionManager       (내부 생성, 재연결 로직)
```

### 6.2 계층별 역할 분리

| 계층 | 클래스 | 역할 |
|------|--------|------|
| **인터페이스** | `IBluetoothRepository` | UI/ViewModel과의 계약 (Flow, 메서드 시그니처) |
| **Repository** | `BluetoothRepository` | 메시지 라우팅, 수신 루프, 재연결, 큐 관리 |
| **Service** | `BluetoothService` | 프로토콜 변환, 연결 상태, I/O 스트림 관리 |
| **Connection** | `BluetoothConnectionManager` | 실제 Android BT API, RFCOMM 소켓 |
| **Protocol** | `MessageProtocol` | JSON 직렬화/역직렬화 |
| **Parser** | `MessageParser` | 스트림 데이터 → 완성된 메시지 추출 |

### 6.3 콜백 패턴

**ReconnectionManager 콜백** (`BluetoothRepository.kt`, 라인 86~137):

| 콜백 | 트리거 | 동작 |
|------|--------|------|
| `onReconnectAttempt` | 재연결 시도 시 | `connectionManager.connect(lastAddress)` 호출 |
| `onReconnected` | 재연결 성공 시 | `messageParser.reset()` → `startReceiveLoop()` → `startInitialization()` → 펜딩 메시지 재전송 |
| `onMaxRetriesExceeded` | 10회 재시도 초과 | `service.updateConnectionState(ERROR)` |

**연결 성공 시 초기화 시퀀스** (라인 263~269):
```
connect() 성공
    → service.updateConnectionState(CONNECTED)
    → reconnectionManager.onConnected()
        → onReconnected 콜백 실행
            → messageParser.reset()
            → startReceiveLoop()       ← 수신 루프 시작
            → startInitialization()    ← status_request + settings_request 전송
            → pendingMessageQueue.drainAll() → 재전송
```

### 6.4 Flow 노출 패턴

```
BluetoothRepository 내부                    외부(ViewModel) 노출
─────────────────────                       ──────────────────
MutableStateFlow<DeviceStatus>      →  StateFlow<DeviceStatus> (deviceStatus)
MutableSharedFlow<ChatMessage>      →  Flow<ChatMessage> (incomingMessages)
MutableSharedFlow<SettingAck>       →  Flow<SettingAck> (settingAcks)
MutableSharedFlow<Settings>         →  Flow<Settings> (settingsResponse)
MutableSharedFlow<BluetoothError>   →  Flow<BluetoothError> (errors)
MutableStateFlow<WifiDeviceInfo?>   →  StateFlow<WifiDeviceInfo?> (wifiDeviceInfo)
MutableSharedFlow<WifiScanResult>   →  SharedFlow<WifiScanResult> (wifiScanResult)
MutableSharedFlow<WifiConnectAck>   →  SharedFlow<WifiConnectAck> (wifiConnectAck)
MutableSharedFlow<WifiStatus>       →  SharedFlow<WifiStatus> (wifiStatus)
```

---

## 7. 현재 구조의 한계점

### 7.1 음성 채팅 메시지를 수신할 수 없는 이유

**현재 프로토콜 지원 상황:**
- `voice_transcript` 타입의 수신은 **이미 구현되어 있음** (`MessageProtocol.kt`, 라인 128~131; `BluetoothRepository.kt`, 라인 575~583)
- 그러나 이것은 **서버가 능동적으로 보내는 경우에만** 동작

**실제 동작하지 않는 이유:**
1. **서버 측 음성 파이프라인과 BT 채팅의 분리**: RPi 서버에서 마이크로 음성을 인식하고 AI 응답을 TTS로 출력하는 "음성 파이프라인"은 Android 앱의 채팅 UI와 독립적으로 동작할 가능성이 높음
2. **voice_transcript 전송 조건 불명확**: 서버가 음성 인식 결과를 언제 `voice_transcript`로 전송하는지, 또는 AI 응답을 `chat_response`로 전송하는지의 조건이 프로토콜 수준에서 명확하지 않음
3. **양방향 동기화 부재**: 서버에서 음성으로 대화가 진행되어도 Android 앱은 이를 알 수 없음 (폴링이나 구독 메커니즘 없음)

### 7.2 실시간 동기화 부재 원인

1. **채팅 히스토리 동기화 프로토콜 부재**:
   - 현재 프로토콜에는 "대화 히스토리 요청" 타입이 없음 (`OutgoingMessage`에 해당 없음)
   - 서버에서 "대화 히스토리 응답" 타입도 없음 (`IncomingMessage`에 해당 없음)
   - 앱이 재연결되었을 때 이전 대화 내용을 가져올 방법이 없음

2. **메시지 순서/ID 관리 부재**:
   - `ChatMessage.id`는 클라이언트 측 UUID로, 서버와 공유되지 않음
   - 서버 측 메시지에는 ID가 없어 중복 감지나 순서 보장 불가
   - 재연결 시 어디까지 수신했는지 알 수 없음

3. **단방향 상태 전파**:
   - 서버 → 앱: `voice_transcript`로 음성 인식 결과 전달 (이론적으로만 가능)
   - 앱 → 서버: `chat` 메시지만 전송 (텍스트만)
   - 서버의 음성 대화 상태 변경을 앱에 push하는 메커니즘 없음

4. **ChatRepository의 메모리 전용 저장**:
   - 앱 재시작 시 대화 히스토리 소실
   - 서버와의 메시지 동기화 포인트(커서, 시퀀스 번호) 없음

5. **SharedFlow(replay=0) 사용의 한계**:
   - `_incomingMessages`가 `MutableSharedFlow<ChatMessage>()`로 생성되어 replay=0
   - 구독자가 없는 순간에 도착한 메시지는 유실됨
   - 화면 전환 중 메시지 수신 시 누락 가능

### 7.3 IncomingMessage.VoiceTranscript의 정보 손실

```kotlin
// VoiceTranscript에서 ChatMessage로 변환 시:
ChatMessage.fromVoiceTranscript(text, source)
    = ChatMessage(text=text, isFromUser=(source=="user"))

// 손실되는 정보:
// - 원본이 음성이었다는 사실 (isVoice 필드 없음)
// - source 값 ("user"/"character"/"assistant" 등 → isFromUser Boolean으로 축소)
// - emotion 정보 (VoiceTranscript에 emotion 필드 없음)
```

---

## 8. PendingMessageQueue 역할

### 8.1 개요 (`bluetooth/PendingMessageQueue.kt`)

- **목적**: BT 전송 실패 시 메시지를 임시 저장하여 재연결 후 순차 재전송
- **자료구조**: `ConcurrentLinkedQueue<OutgoingMessage>` (thread-safe)
- **최대 크기**: `PENDING_MESSAGE_QUEUE_MAX_SIZE` (100개)
- **동시성**: `synchronized(this)` + `AtomicInteger`로 TOCTOU 방지

### 8.2 큐잉 메커니즘

**메시지 추가 (전송 실패 시):**
```
sendMessageInternal() 실패
    → addToQueue=true인 경우
    → addToPendingQueue(message)     (BluetoothRepository.kt:478)
    → pendingMessageQueue.add()      (PendingMessageQueue.kt:33~48)
    → _pendingMessageCount.value 업데이트
```

**메시지 재전송 (재연결 성공 시):**
```
onReconnected 콜백
    → pendingMessageQueue.drainAll()   (BluetoothRepository.kt:111)
    → 각 메시지 타입별 재전송:
        - Chat → sendChat()
        - Setting → sendSetting()
        - MicControl → sendMicControl()
        - WifiConfig → sendWifiConfig()
    → 재전송 간 RESEND_DELAY_MS 대기 (라인 124)
    → _pendingMessageCount.value = 0  (라인 130)
```

### 8.3 재전송 제외 타입

- `StatusRequest`, `SettingsRequest`, `Pong`은 재전송하지 않음 (라인 122)
- 이유: 이들은 초기화 시 자동 재전송되거나(`startInitialization()`), heartbeat로 관리됨

### 8.4 큐 오버플로우 처리

- 100개 초과 시 `add()` 메서드가 `false` 반환 → 메시지 드롭
- 드롭된 메시지는 복구되지 않음 (로그만 출력)

---

## 9. ReconnectionManager 역할

### 9.1 개요 (`bluetooth/ReconnectionManager.kt`)

- **목적**: 연결 끊김 감지 시 자동 재연결 (지수 백오프)
- **최대 재시도**: `MAX_RETRIES` (10회)
- **지연 시간**: 지수 백오프 2초→4초→8초→16초→30초(최대)
  - 수식: `min(RECONNECTION_BASE_DELAY_MS * (1L shl retryCount), RECONNECTION_MAX_DELAY_MS)` (라인 60)

### 9.2 재연결 시 메시지 동기화

**현재 구현:**
```
재연결 성공 (onReconnected)
    ├── messageParser.reset()        ← 수신 버퍼 초기화
    ├── startReceiveLoop()           ← 새 수신 루프 시작
    ├── startInitialization()        ← status_request + settings_request 전송
    │       → 서버 상태/설정 재동기화
    └── pendingMessageQueue.drainAll() → 순차 재전송
            → 전송 실패했던 메시지 복구
```

**동기화되지 않는 것:**
- 재연결 동안 서버에서 발생한 음성 대화 내용
- 재연결 동안 서버가 보낸 `chat_response`나 `voice_transcript`
- 이전 세션의 대화 히스토리

### 9.3 재연결 트리거

- `onConnectionLost()` 호출 시 `reconnectionManager.scheduleReconnect()` (라인 298~304)
- 트리거 조건:
  1. 수신 루프에서 타임아웃 (`BT_READ_TIMEOUT_MS` = 120초 초과, 라인 366~368)
  2. 수신 루프에서 EOF 감지 (라인 343~345 → `data == null` → 라인 366~368)
  3. 수신 루프 비정상 종료 (라인 394~396)

### 9.4 중복 호출 방지

- `scheduleReconnect()`는 이미 `reconnectJob`이 활성 상태이면 무시 (라인 42~44)
- `onConnected()`는 `retryCount` 리셋 + `reconnectJob` 취소 (라인 83~89)

---

## 10. 통합을 위해 변경이 필요한 핵심 포인트

### 10.1 ChatMessage 모델 확장

**파일**: `data/model/ChatMessage.kt`

**변경 필요 사항:**
```kotlin
// 현재 (라인 8~14):
data class ChatMessage(
    val id: String = UUID.randomUUID().toString(),
    val text: String,
    val isFromUser: Boolean,
    val emotion: String = "neutral",
    val timestamp: Long = System.currentTimeMillis()
)

// 필요 추가 필드:
//   - messageSource: MessageSource (TEXT, VOICE, SYSTEM)
//   - serverMessageId: String? = null (서버 측 메시지 ID, 동기화용)
//   - sequenceNumber: Long? = null (순서 보장용)
//   - isStreaming: Boolean = false (실시간 스트리밍 중 여부)
```

**새 팩토리 메서드 추가 필요** (라인 15~31 companion object):
```kotlin
// fromVoiceTranscript()를 확장하여 emotion 지원
// fromStreamingChunk() 추가 (실시간 스트리밍용)
```

### 10.2 IncomingMessage 프로토콜 확장

**파일**: `data/model/BtMessage.kt`

**변경 필요 사항:**

1. **VoiceTranscript 확장** (라인 110~113):
   - `emotion` 필드 추가 (음성 대화에서도 감정 전달)
   - `messageId` 필드 추가 (서버 메시지 ID)
   - `isPartial` 필드 추가 (스트리밍 중간 결과 여부)

2. **새 수신 타입 추가**:
   - `ChatHistory` - 대화 히스토리 응답 (재연결 시 동기화용)
   - `StreamingChunk` - 실시간 텍스트 스트리밍 청크
   - `VoiceStateChange` - 음성 파이프라인 상태 변경 알림

3. **OutgoingMessage 확장** (라인 10~77):
   - `ChatHistoryRequest` - 대화 히스토리 요청 (마지막 수신 시퀀스 번호 포함)

### 10.3 MessageProtocol 역직렬화 확장

**파일**: `bluetooth/MessageProtocol.kt`

**변경 필요 사항:**

1. **deserialize()** (라인 92~181):
   - `voice_transcript` 분기에 `emotion`, `messageId`, `isPartial` 파싱 추가 (라인 128~131)
   - 새 타입 (`chat_history`, `streaming_chunk`, `voice_state_change`) 분기 추가

2. **serialize()** (라인 39~83):
   - `ChatHistoryRequest` 직렬화 추가

### 10.4 BluetoothRepository 수신 라우팅 확장

**파일**: `bluetooth/BluetoothRepository.kt`

**변경 필요 사항:**

1. **processIncomingMessage()** (라인 520~618):
   - `VoiceTranscript` 처리 로직 확장 (라인 575~583): 스트리밍 지원, 감정 전달
   - 새 수신 타입에 대한 라우팅 분기 추가
   - `ChatHistory` 수신 시 ChatRepository 동기화 로직

2. **새 Flow 추가**:
   ```kotlin
   private val _voiceStateChanges = MutableSharedFlow<IncomingMessage.VoiceStateChange>()
   private val _chatHistory = MutableSharedFlow<IncomingMessage.ChatHistory>()
   private val _streamingChunks = MutableSharedFlow<IncomingMessage.StreamingChunk>()
   ```

3. **IBluetoothRepository 인터페이스 확장** (`IBluetoothRepository.kt`, 라인 15~133):
   - 새 Flow 프로퍼티 추가
   - `sendChatHistoryRequest()` 메서드 추가

### 10.5 ChatRepository 동기화 기능 추가

**파일**: `data/repository/ChatRepository.kt`

**변경 필요 사항:**

1. **서버 메시지 ID 기반 중복 제거** (현재 없음):
   ```kotlin
   // 추가 필요:
   fun addMessageIfNotExists(message: ChatMessage): Boolean {
       // serverMessageId 기반 중복 확인
   }
   ```

2. **히스토리 동기화 메서드** (현재 없음):
   ```kotlin
   // 추가 필요:
   fun syncFromHistory(messages: List<ChatMessage>) {
       // 서버 히스토리와 로컬 메시지 병합
   }
   ```

3. **스트리밍 메시지 업데이트** (현재 없음):
   ```kotlin
   // 추가 필요:
   fun updateStreamingMessage(id: String, newText: String) {
       // 기존 스트리밍 메시지의 텍스트를 업데이트
   }
   ```

4. **메시지 최대 개수 제한** (현재 없음):
   - `_messages.value`가 무한 증가하므로 메모리 관리 필요

### 10.6 재연결 시 히스토리 동기화

**파일**: `bluetooth/BluetoothRepository.kt`

**변경 위치**: `onReconnected` 콜백 (라인 103~133)

```
현재:
    startInitialization()  → status_request + settings_request

필요 추가:
    startInitialization()  → status_request + settings_request + chat_history_request
    ← chat_history_request에 마지막 수신 sequenceNumber 포함
```

### 10.7 MockBluetoothRepository 테스트 지원

**파일**: `test/.../MockBluetoothRepository.kt`

- 새 Flow와 메서드에 대한 Mock 구현 추가 필요
- `simulateVoiceTranscript()` 등 테스트 헬퍼 확장

---

## 부록: 파일별 라인 수 및 역할 요약

| 파일 | 라인 수 | 핵심 역할 |
|------|---------|----------|
| `BluetoothService.kt` | 153 | 프로토콜 변환, I/O 스트림, 연결 상태 |
| `BluetoothConnectionManager.kt` | 405 | 실제 RFCOMM 소켓 관리, Discovery |
| `BluetoothRepository.kt` | 636 | 메시지 라우팅, 수신 루프, 재연결 조율 |
| `IBluetoothRepository.kt` | 157 | UI와의 인터페이스 계약 |
| `MessageProtocol.kt` | 182 | JSON 직렬화/역직렬화 |
| `IMessageProtocol.kt` | 16 | 프로토콜 인터페이스 |
| `MessageParser.kt` | 81 | 스트림 데이터 → 라인 단위 파싱 |
| `PendingMessageQueue.kt` | 105 | 전송 실패 메시지 큐잉 |
| `ReconnectionManager.kt` | 105 | 지수 백오프 재연결 |
| `BluetoothPermissionHelper.kt` | 59 | Android BT 권한 관리 |
| `BtMessage.kt` | 260 | OutgoingMessage/IncomingMessage sealed class |
| `ChatMessage.kt` | 32 | 채팅 UI 데이터 모델 |
| `DeviceStatus.kt` | 42 | RPi 디바이스 상태 모델 |
| `Settings.kt` | 8 | 설정 응답 래퍼 |
| `AppSettings.kt` | 133 | 앱 설정 데이터 모델 |
| `ChatRepository.kt` | 64 | 채팅 메시지 메모리 저장소 |
| `SettingsRepository.kt` | 84 | 설정 관리 + BT 전송 |

---

## 부록: 테스트 커버리지 요약

| 테스트 파일 | 테스트 수 | 주요 검증 항목 |
|------------|----------|--------------|
| `MessageProtocolTest.kt` | 19 | 직렬화/역직렬화 모든 타입 |
| `MessageParserTest.kt` | 10 | 스트림 파싱, 동시성 안전성 |
| `BluetoothRepositoryTest.kt` | 31 | Flow 라우팅, 전송, 타임아웃, UTF-8 |
| `BluetoothServiceTest.kt` | 15 | 연결 상태, prepareMessage, parseReceivedLine |
| `PendingMessageQueueTest.kt` | 8 | FIFO, 최대 크기, 드레인 |
| `ReconnectionManagerTest.kt` | 6 | 백오프, 최대 재시도, 중복 방지 |
| `BluetoothConnectionManagerTest.kt` | 10 | 초기 상태, Discovery, 스트림 |
| `E2EResilienceTest.kt` | 8 | 통합 시나리오 (송수신, 큐, 타임아웃) |
| `WifiProtocolTest.kt` | 15 | Wi-Fi 관련 신규 타입 |
| `ChatRepositoryTest.kt` | 13 | 메시지 CRUD, StateFlow |
| `SettingsRepositoryTest.kt` | 10 | 설정 CRUD, 원격 적용, 병합 |
| `MockMessageProtocol.kt` | - | 테스트용 Mock |
| `MockBluetoothRepository.kt` | - | 테스트용 Mock |
