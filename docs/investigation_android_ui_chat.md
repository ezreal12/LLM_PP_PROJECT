# Android UI 계층 및 채팅 시스템 심층 분석 보고서

**분석 일자**: 2026-03-17
**목적**: 음성 채팅과 텍스트 채팅을 단일 실시간 동기화 채팅 시스템으로 통합하기 위한 Android UI 계층 현황 분석

---

## 목차

1. [ChatScreen UI 구조](#1-chatscreen-ui-구조)
2. [ChatBubble 컴포넌트](#2-chatbubble-컴포넌트)
3. [ChatViewModel 상태 관리](#3-chatviewmodel-상태-관리)
4. [메시지 전송 흐름 (UI → BT)](#4-메시지-전송-흐름-ui--bt)
5. [메시지 수신 흐름 (BT → UI)](#5-메시지-수신-흐름-bt--ui)
6. [마이크 제어 UI](#6-마이크-제어-ui)
7. [Navigation 구조](#7-navigation-구조)
8. [현재 UI의 한계점](#8-현재-ui의-한계점)
9. [음성+텍스트 통합 시 UI 변경 필요 사항](#9-음성텍스트-통합-시-ui-변경-필요-사항)
10. [SettingsViewModel 구조](#10-settingsviewmodel-구조)

---

## 1. ChatScreen UI 구조

### 파일 위치
`android/app/src/main/java/com/emotionalchat/ui/screens/ChatScreen.kt` (225줄)

### Composable 계층 구조

```
ChatScreen (Stateless Composable)
├── Scaffold
│   ├── TopAppBar
│   │   ├── title: ConnectionStatus(connectionState, deviceStatus)
│   │   └── actions: IconButton(설정 아이콘) → onNavigateToSettings
│   └── Column (.fillMaxSize, .imePadding)
│       ├── LazyColumn (.weight(1f)) ─ 채팅 메시지 목록
│       │   └── items(messageList, key = { it.id })
│       │       └── ChatBubble(message)
│       ├── HorizontalDivider
│       └── ChatInputBar ─ 하단 입력 영역
│           ├── Row
│           │   ├── IconButton(마이크 토글)
│           │   ├── OutlinedTextField(메시지 입력)
│           │   └── IconButton(전송 버튼)
│           └── Row(글자 수 표시: "$charCount / $MESSAGE_MAX_LENGTH")
```

### ChatScreen 파라미터 (모두 StateFlow 기반)

| 파라미터 | 타입 | 용도 |
|---------|------|------|
| `messages` | `StateFlow<List<ChatMessage>>` | 채팅 메시지 목록 |
| `connectionState` | `StateFlow<ConnectionState>` | BT 연결 상태 |
| `deviceStatus` | `StateFlow<DeviceStatus>` | RPi 디바이스 상태 |
| `inputText` | `StateFlow<String>` | 현재 입력 텍스트 |
| `onInputChange` | `(String) -> Unit` | 입력 텍스트 변경 콜백 |
| `onSend` | `() -> Unit` | 전송 버튼 클릭 콜백 |
| `onMicToggle` | `() -> Unit` | 마이크 토글 콜백 |
| `onNavigateToSettings` | `() -> Unit` | 설정 화면 이동 콜백 |

### 메시지 목록 렌더링

- **LazyColumn** 사용: `items(messageList, key = { it.id })` 로 고유 키 기반 렌더링
- **자동 스크롤**: `LaunchedEffect(messageList.size)`로 새 메시지 추가 시 마지막 아이템으로 `animateScrollToItem` 호출
- **정렬**: `verticalArrangement = Arrangement.Bottom` -- 메시지가 적을 때 하단 정렬

### ChatInputBar 상세

- **마이크 토글 버튼**: `devStatus.micEnabled` 상태에 따라 `Icons.Default.Mic` / `Icons.Default.MicOff` 표시, 색상 변경 (primary / Gray)
- **텍스트 입력**: `OutlinedTextField`, maxLines=3, 4000자 제한 (`MESSAGE_MAX_LENGTH`), placeholder "메시지를 입력하세요"
- **전송 버튼**: `inputText.isNotBlank() && !isOverLimit` 조건으로 활성화/비활성화
- **글자 수 표시**: 90% 이상 `MESSAGE_WARNING_THRESHOLD=3600`이면 Magenta, 초과 시 Red, 그 외 Gray

---

## 2. ChatBubble 컴포넌트

### 파일 위치
`android/app/src/main/java/com/emotionalchat/ui/components/ChatBubble.kt` (107줄)

### 구조

```
ChatBubble(message: ChatMessage)
├── Row (.fillMaxWidth)
│   ├── [AI 메시지만] Text(emotionToEmoji) ─ 감정 이모지 (24sp)
│   └── Column
│       ├── Box (말풍선 배경)
│       │   └── Text(message.text) ─ 메시지 텍스트
│       └── Text(formatTimestamp) ─ 시간 표시 (HH:mm, 10sp)
```

### 사용자/AI 메시지 구분 방법

| 구분 | 사용자 메시지 (isFromUser=true) | AI 메시지 (isFromUser=false) |
|------|-------------------------------|------------------------------|
| **정렬** | `Arrangement.End` (오른쪽) | `Arrangement.Start` (왼쪽) |
| **배경색** | `ChatUserBubble` = `#2196F3` (파란색) | `ChatBotBubble` = `#E0E0E0` (밝은 회색) |
| **텍스트색** | `Color.White` | `Color.Black` |
| **모서리** | bottomEnd=4dp (오른쪽 하단 뾰족) | bottomStart=4dp (왼쪽 하단 뾰족) |
| **이모지** | 없음 | 감정 이모지 표시 (왼쪽) |
| **최대 너비** | 280dp | 280dp |

### 감정 이모지 매핑

```kotlin
"neutral"   → 😐
"happy"     → 😄
"sad"       → 😢
"angry"     → 😠
"surprised" → 😲
"worried"   → 😟
기본값       → 😐
```

### 현재 지원하는 메시지 타입

**단 1종류: 텍스트 메시지만 지원**

`ChatMessage` 데이터 클래스의 필드:
```kotlin
data class ChatMessage(
    val id: String = UUID.randomUUID().toString(),
    val text: String,              // 텍스트 본문만
    val isFromUser: Boolean,       // 사용자/AI 구분
    val emotion: String = "neutral", // 감정 (AI 메시지 전용)
    val timestamp: Long = System.currentTimeMillis()
)
```

팩토리 메서드:
- `fromUser(text)` -- 사용자 텍스트 메시지
- `fromCharacter(text, emotion)` -- AI 텍스트 메시지
- `fromVoiceTranscript(text, source)` -- 음성 전사 텍스트 (**미사용 상태**)

> **핵심**: `fromVoiceTranscript`가 존재하지만, ChatBubble에서 음성 메시지를 시각적으로 구분하는 로직이 전혀 없다. 일반 텍스트와 동일하게 렌더링된다.

---

## 3. ChatViewModel 상태 관리

### 파일 위치
`android/app/src/main/java/com/emotionalchat/viewmodel/ChatViewModel.kt` (225줄)

### StateFlow 구조

| StateFlow | 타입 | 소유 | 초기값 | 용도 |
|-----------|------|------|-------|------|
| `_messages` | `MutableStateFlow<List<ChatMessage>>` | ViewModel 자체 | `emptyList()` | 채팅 메시지 목록 |
| `connectionState` | `StateFlow<ConnectionState>` | btRepo 위임 | `DISCONNECTED` | BT 연결 상태 |
| `deviceStatus` | `StateFlow<DeviceStatus>` | btRepo 위임 | `DeviceStatus()` | RPi 상태 |
| `_inputText` | `MutableStateFlow<String>` | ViewModel 자체 | `""` | 입력 텍스트 |
| `_pairedDevices` | `MutableStateFlow<List<BluetoothDeviceInfo>>` | ViewModel 자체 | `emptyList()` | 페어링 디바이스 |
| `_isBluetoothEnabled` | `MutableStateFlow<Boolean>` | ViewModel 자체 | `false` | BT 활성화 여부 |
| `_pendingMessageCount` | `MutableStateFlow<Int>` | ViewModel 자체 | `0` | 대기 메시지 수 |
| `discoveredDevices` | `StateFlow<List<BluetoothDeviceInfo>>` | btRepo 위임 | `emptyList()` | 발견된 기기 |
| `isDiscovering` | `StateFlow<Boolean>` | btRepo 위임 | `false` | 스캔 진행 여부 |

### 메시지 목록 관리 방식

**불변 리스트 교체 패턴**:
```kotlin
_messages.value = _messages.value + newMessage
```

- 새 메시지 추가 시 기존 리스트에 `+` 연산으로 새 리스트 생성 후 교체
- 메시지 삭제/수정 기능 없음 (append-only)
- 메모리에만 유지, 영속화(DB/파일) 없음

### init 블록에서 설정하는 수집기 (3개)

1. **`collectIncomingMessages()`**: `btRepo.incomingMessages` Flow를 collect하여 `_messages`에 추가
2. **`collectErrors()`**: `btRepo.errors` Flow를 collect하여 `[오류]` 접두사로 `_messages`에 추가
3. **`collectPendingMessageCount()`**: `btRepo.pendingMessageCount` Flow를 collect하여 `_pendingMessageCount` 업데이트

### BT 메시지 수신 처리 상세

```kotlin
btRepo.incomingMessages.collect { message ->
    _messages.value = _messages.value + message
}
```

- `incomingMessages`는 `Flow<ChatMessage>` -- 각 수신 메시지가 이미 `ChatMessage` 형태로 파싱되어 전달됨
- BT 레이어에서 JSON 파싱 → `ChatMessage.fromCharacter(text, emotion)` 변환이 이미 완료된 상태
- ViewModel은 메시지의 출처(텍스트/음성)를 **전혀 구분하지 않음**

---

## 4. 메시지 전송 흐름 (UI → BT)

### 전체 흐름 다이어그램

```
사용자 텍스트 입력
    │
    ▼
OutlinedTextField.onValueChange
    │ (4000자 제한 체크)
    ▼
ChatScreen → onInputChange 콜백
    │
    ▼
ChatViewModel.updateInputText(text)
    │ _inputText.value = text
    ▼
사용자가 전송 버튼 클릭
    │
    ▼
ChatScreen → onSend 콜백
    │
    ▼
ChatViewModel.sendMessage()
    │
    ├─ 1. text = _inputText.value.trim()
    ├─ 2. 빈 문자열 / 공백만 있으면 return
    ├─ 3. 4000자 초과 시 return
    ├─ 4. ChatMessage.fromUser(text) 생성
    ├─ 5. _messages.value += userMessage (UI 즉시 반영)
    ├─ 6. _inputText.value = "" (입력창 초기화)
    │
    └─ viewModelScope.launch {
           btRepo.sendChat(text)  ← BT 전송 (비동기)
           │
           ├─ 성공: 로그만 출력
           └─ 실패: 로그만 출력 (UI 에러 표시 없음)
       }
```

### 핵심 특징

1. **UI 즉시 반영**: BT 전송 결과를 기다리지 않고 메시지 목록에 즉시 추가 (낙관적 업데이트)
2. **전송 실패 무시**: `sendChat` 실패 시 로그만 출력, 사용자에게 피드백 없음
3. **입력 유효성**: trim 후 빈 문자열과 4000자 초과만 거부
4. **비동기 전송**: `viewModelScope.launch`로 코루틴 실행, 메인 스레드 미차단

---

## 5. 메시지 수신 흐름 (BT → UI)

### 전체 흐름 다이어그램

```
RPi → Bluetooth SPP → BluetoothService
    │ (JSON 프레임 수신 + 파싱)
    ▼
BluetoothRepository
    │ (IncomingMessage 분류)
    │
    ├─ type="chat_response" → ChatMessage.fromCharacter(text, emotion)
    │                          → incomingMessages Flow에 emit
    │
    ├─ type="status" → DeviceStatus 업데이트
    │                   → deviceStatus StateFlow에 업데이트
    │
    └─ type="error" → BluetoothError
                       → errors Flow에 emit
    │
    ▼
ChatViewModel.init → collectIncomingMessages()
    │ btRepo.incomingMessages.collect { message ->
    │     _messages.value = _messages.value + message
    │ }
    ▼
_messages StateFlow 업데이트 (새 리스트)
    │
    ▼
ChatScreen Composable
    │ val messageList by messages.collectAsState()
    ▼
LazyColumn 리컴포지션
    │ items(messageList, key = { it.id })
    ▼
ChatBubble(message) 렌더링
    │
    ▼
LaunchedEffect(messageList.size) → animateScrollToItem (자동 스크롤)
```

### 핵심 특징

1. **단방향 데이터 흐름**: BT → Repository → Flow → ViewModel → StateFlow → Composable
2. **자동 리컴포지션**: `collectAsState()`로 StateFlow 변화 시 Composable 자동 업데이트
3. **키 기반 렌더링**: `key = { it.id }`로 UUID 기반 아이템 식별, 불필요한 재렌더링 방지
4. **에러도 메시지로 표시**: BT 에러는 `[오류]` 접두사가 붙은 ChatMessage로 채팅 목록에 삽입됨

---

## 6. 마이크 제어 UI

### UI 요소

```
ChatInputBar 내부:
IconButton(onClick = onMicToggle)
├── micEnabled=true  → Icons.Default.Mic (파란색, contentDescription="마이크 끄기")
└── micEnabled=false → Icons.Default.MicOff (회색, contentDescription="마이크 켜기")
```

### 상태 관리 흐름

```
마이크 버튼 클릭
    │
    ▼
ChatScreen → onMicToggle 콜백
    │
    ▼
ChatViewModel.toggleMic()
    │
    ├─ currentMicEnabled = btRepo.deviceStatus.value.micEnabled
    │
    └─ viewModelScope.launch {
           btRepo.sendMicControl(!currentMicEnabled)
           │
           ├─ 서버에 JSON 전송: { "type": "mic_control", "enabled": true/false }
           │
           └─ 서버가 Status 메시지로 응답
              → btRepo.deviceStatus 업데이트
              → chatViewModel.deviceStatus 자동 반영
              → ChatScreen UI 자동 업데이트
       }
```

### 핵심 특징

1. **서버 주도 상태 업데이트**: 마이크 토글 시 로컬에서 micEnabled를 직접 변경하지 않음. 서버가 Status 메시지를 보내면 `btRepo.deviceStatus`가 업데이트되고, 이것이 UI에 반영됨
2. **낙관적 업데이트 아님**: toggleMic 후 서버 응답까지 UI가 변경되지 않아, 미세한 지연이 존재할 수 있음
3. **mic_control은 메시지 목록과 무관**: 마이크 상태 변경은 채팅 메시지로 기록되지 않음

---

## 7. Navigation 구조

### 파일 위치
- `android/app/src/main/java/com/emotionalchat/navigation/NavGraph.kt` (87줄)
- `android/app/src/main/java/com/emotionalchat/ui/screens/MainScreen.kt` (25줄)
- `android/app/src/main/java/com/emotionalchat/MainActivity.kt` (174줄)

### 화면 간 이동 흐름

```
MainActivity.onCreate()
    │ setContent { EmotionalChatTheme { Surface { MainScreen(...) } } }
    ▼
MainScreen(chatViewModel, settingsViewModel)
    │ val navController = rememberNavController()
    │ NavGraph(navController, chatViewModel, settingsViewModel)
    ▼
NavHost(startDestination = "device_selection")

┌──────────────────────────────────────────────────────────────────┐
│  "device_selection"                                              │
│  DeviceSelectionScreen                                           │
│     ├─ 디바이스 선택 → chatViewModel.connect(address)            │
│     └─ ConnectionState.CONNECTED 감지                            │
│        → navController.navigate("chat") {                        │
│              popUpTo("device_selection") { inclusive = true }     │
│          }                                                       │
│        (device_selection을 백스택에서 제거 → 뒤로가기 불가)       │
└────────────────────────────────┬─────────────────────────────────┘
                                 │ 연결 성공 시
                                 ▼
┌──────────────────────────────────────────────────────────────────┐
│  "chat"                                                          │
│  ChatScreen                                                      │
│     ├─ 설정 아이콘 클릭                                          │
│     │  → navController.navigate("settings")                      │
│     │  (chat은 백스택에 유지)                                    │
│     ├─ 메시지 전송/수신                                          │
│     └─ 마이크 토글                                               │
└────────────────────────────────┬─────────────────────────────────┘
                                 │ 설정 아이콘
                                 ▼
┌──────────────────────────────────────────────────────────────────┐
│  "settings"                                                      │
│  SettingsScreen                                                  │
│     ├─ 뒤로 가기 버튼                                            │
│     │  → navController.popBackStack() → chat으로 복귀            │
│     ├─ 설정 변경/저장                                            │
│     └─ Wi-Fi 스캔/연결                                           │
└──────────────────────────────────────────────────────────────────┘
```

### 의존성 주입 구조

```
MainActivity
├── BluetoothManager → BluetoothAdapter
├── MessageProtocol
├── BluetoothConnectionManager(bluetoothAdapter)
├── BluetoothService(protocol, connectionManager)
├── BluetoothRepository(btService, lifecycleScope, connectionManager, context)
├── SettingsRepository(btRepo)
├── ChatViewModel(btRepo)          ─── 수동 생성 (DI 프레임워크 미사용)
└── SettingsViewModel(settingsRepo, btRepo) ─── 수동 생성
```

> **주의**: Hilt/Koin 등 DI 프레임워크 미사용. `ChatViewModel`과 `SettingsViewModel`은 `MainActivity.onCreate()`에서 수동으로 생성됨. 이로 인해 화면 회전 시 ViewModel이 재생성될 수 있는 문제가 잠재적으로 존재함 (현재는 `ComponentActivity` 사용으로 `setContent` 내부에서 recomposition만 발생).

---

## 8. 현재 UI의 한계점

### 8.1 음성 메시지 표시 불가

**원인**: `ChatMessage` 데이터 모델에 메시지 출처(텍스트/음성) 구분 필드가 없음

- `ChatMessage`에는 `text`, `isFromUser`, `emotion`, `timestamp`, `id`만 존재
- `fromVoiceTranscript(text, source)` 팩토리가 존재하지만 생성된 메시지는 일반 `ChatMessage`와 동일하게 취급됨
- `ChatBubble`은 `isFromUser`로만 좌/우 배치를 결정하며, 음성/텍스트 구분 렌더링 로직 없음
- **서버 측 음성 대화 결과가 앱 채팅 화면에 전혀 표시되지 않음** (음성 파이프라인은 RPi 서버에서만 동작)

### 8.2 실시간 채팅 동기화 부재 원인

1. **단방향 텍스트 전용 흐름**: 현재 앱은 사용자가 텍스트를 보내고 → 서버가 텍스트로 응답하는 1:1 요청-응답 패턴만 구현
2. **서버 음성 파이프라인 분리**: RPi 서버의 음성 인식(STT) → AI 응답 → TTS 파이프라인은 BT 프로토콜을 통해 채팅 메시지로 앱에 전달되지 않음
3. **DeviceState 표시만 존재**: 서버가 `LISTENING`, `PROCESSING`, `THINKING`, `SPEAKING` 상태를 전달하지만, 이는 `ConnectionStatus` 컴포넌트에서 상태 텍스트로만 표시될 뿐, 채팅 흐름에 통합되지 않음
4. **스트리밍 미지원**: AI 응답이 한 번에 완성된 텍스트로 수신됨. 토큰 단위 스트리밍이나 부분 응답 표시 기능 없음
5. **메시지 영속화 없음**: 메모리에만 유지되므로 앱 재시작 시 대화 내역 소실

### 8.3 기타 한계점

- **전송 실패 UI 피드백 없음**: `sendChat` 실패 시 사용자에게 알림 없음 (낙관적 업데이트 후 실패 롤백 없음)
- **pendingMessageCount 미활용**: `_pendingMessageCount`가 collect되지만 ChatScreen UI에서 표시되지 않음
- **메시지 삭제/수정 불가**: append-only 리스트
- **이미지/파일 미지원**: 텍스트만 가능

---

## 9. 음성+텍스트 통합 시 UI 변경 필요 사항

### 9.1 ChatMessage 데이터 모델 확장

```kotlin
// 현재
data class ChatMessage(
    val id: String,
    val text: String,
    val isFromUser: Boolean,
    val emotion: String,
    val timestamp: Long
)

// 확장 필요
data class ChatMessage(
    val id: String,
    val text: String,
    val isFromUser: Boolean,
    val emotion: String,
    val timestamp: Long,
    // === 신규 필드 ===
    val source: MessageSource,       // TEXT, VOICE, SYSTEM
    val isStreaming: Boolean = false, // 실시간 스트리밍 중 여부
    val isPartial: Boolean = false,  // 부분 텍스트 여부 (STT 중간결과)
    val voiceDuration: Long? = null, // 음성 메시지 길이 (ms)
    val sttConfidence: Float? = null // STT 신뢰도
)

enum class MessageSource {
    TEXT,   // 텍스트 입력
    VOICE,  // 음성 인식 결과
    SYSTEM  // 시스템 메시지 (에러, 알림)
}
```

### 9.2 ChatBubble 컴포넌트 확장

현재 `ChatBubble`은 텍스트만 표시. 음성 통합 시 다음 변경 필요:

1. **메시지 출처 표시**: 음성 메시지에 마이크 아이콘 + "음성" 라벨 추가
2. **스트리밍 표시**: AI가 응답 중일 때 "..." 타이핑 인디케이터 또는 점진적 텍스트 표시
3. **STT 중간 결과 표시**: 사용자 음성 인식 중 임시 텍스트를 회색/이탤릭으로 표시
4. **시스템 메시지 스타일**: `[오류]` 텍스트 대신 별도 시스템 메시지 버블 디자인

```
ChatBubble 확장 구조:
├── [기존] 사용자 텍스트 메시지 (오른쪽, 파란색)
├── [기존] AI 텍스트 응답 (왼쪽, 회색, 감정 이모지)
├── [신규] 사용자 음성 메시지 (오른쪽, 파란색 + 마이크 아이콘)
├── [신규] AI 음성 응답 (왼쪽, 회색 + 스피커 아이콘 + 감정 이모지)
├── [신규] 스트리밍 중 표시 (애니메이션 ... 또는 점진적 텍스트)
├── [신규] STT 중간 결과 (이탤릭, 반투명)
└── [신규] 시스템 메시지 (중앙 정렬, 별도 스타일)
```

### 9.3 ChatViewModel 변경

1. **메시지 업데이트(교체) 로직 추가**: 현재는 append-only이지만, 스트리밍/STT 중간 결과는 기존 메시지를 교체해야 함
   ```kotlin
   fun updateMessage(id: String, newText: String, isPartial: Boolean) {
       _messages.value = _messages.value.map {
           if (it.id == id) it.copy(text = newText, isPartial = isPartial)
           else it
       }
   }
   ```

2. **새 수신 Flow 추가**: 서버에서 음성 대화 결과를 별도 메시지 타입으로 수신
   - `voice_transcript`: 사용자 음성 인식 결과
   - `voice_response`: AI 음성 응답 텍스트
   - `stream_chunk`: 스트리밍 토큰

3. **DeviceState와 채팅 흐름 통합**: `LISTENING` → 사용자 음성 입력 중 표시, `THINKING` → AI 응답 대기 표시, `SPEAKING` → AI 응답 재생 중 표시

### 9.4 실시간 스트리밍 표시

```
서버 LISTENING 상태
    → ChatScreen에 "음성 인식 중..." 인디케이터 표시
    → STT 중간 결과가 오면 임시 버블로 표시

서버 THINKING 상태
    → AI 응답 대기 인디케이터 ("생각 중..." 애니메이션)

서버 stream_chunk 수신
    → 기존 AI 응답 버블의 텍스트를 점진적으로 업데이트
    → isStreaming=true 동안 타이핑 커서 애니메이션

서버 SPEAKING 상태
    → AI 응답 완료 표시 + 음성 재생 중 아이콘
```

### 9.5 ChatScreen 레이아웃 변경

- **상태 표시 확장**: 현재 `ConnectionStatus`는 단순 텍스트. DeviceState에 따라 채팅 영역 상단에 상태 배너 추가 (예: "상대방이 말하는 중...")
- **음성 입력 UI**: 마이크 버튼을 토글 방식에서 실시간 음성 파형/레벨 미터로 확장 가능

### 9.6 BT 프로토콜 확장 필요 사항

`IBluetoothRepository`에 신규 Flow 추가 필요:

| 신규 Flow | 타입 | 용도 |
|-----------|------|------|
| `voiceTranscripts` | `Flow<VoiceTranscript>` | 사용자 음성 STT 결과 |
| `aiResponseStream` | `Flow<StreamChunk>` | AI 응답 스트리밍 토큰 |
| `voiceResponses` | `Flow<VoiceResponse>` | AI 음성 응답 완성 텍스트 |

---

## 10. SettingsViewModel 구조

### 파일 위치
`android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt` (331줄)

### StateFlow 구조

| StateFlow | 타입 | 용도 |
|-----------|------|------|
| `settings` | `StateFlow<AppSettings>` | 현재 설정 (settingsRepo 위임) |
| `_saveStatus` | `MutableStateFlow<SaveStatus>` | 저장 상태 (IDLE/SAVING/SUCCESS/ERROR) |
| `_wifiDeviceInfo` | `MutableStateFlow<WifiDeviceInfo?>` | RPi Wi-Fi 현재 상태 |
| `_wifiNetworks` | `MutableStateFlow<List<WifiNetwork>>` | 스캔된 네트워크 목록 |
| `_isScanning` | `MutableStateFlow<Boolean>` | Wi-Fi 스캔 진행 여부 |
| `_wifiConnectPhase` | `MutableStateFlow<WifiConnectPhase?>` | Wi-Fi 연결 진행 단계 |

### WifiConnectPhase (sealed class)

```
WifiConnectPhase
├── AwaitingAck          -- 연결 요청 수락 대기
├── InProgress(phase, message) -- 진행 중 (scanning/connecting/authenticating/obtaining_ip/testing_internet)
├── Connected(ip, internet, message) -- 연결 완료
└── Failed(errorCode, message)       -- 연결 실패
```

### init 블록 수집기 (5개)

1. `btRepo.settingsResponse` → 원격 설정 자동 적용
2. `btRepo.settingAcks` → 설정 ACK 실패 시 ERROR 표시
3. `btRepo.wifiDeviceInfo` → Wi-Fi 디바이스 정보 상태 업데이트
4. `btRepo.wifiScanResult` → 스캔 결과 업데이트 + isScanning=false
5. `btRepo.wifiStatus` → 실시간 Wi-Fi 연결 진행 상황 처리

### 설정 저장 흐름

```
updateSetting(key, value)
    → settingsRepo.updateSetting() (로컬 즉시 반영)
    → _pendingChanges[key] = value (변경 추적)

saveAllSettings()
    → wifi_ssid/wifi_password → btRepo.sendWifiConfig() (별도 전송)
    → 나머지 → settingsRepo.saveSetting() (개별 전송)
    → _pendingChanges.clear()
    → 성공 시 settingsRepo.loadFromDevice() (최신 설정 자동 요청)
```

### 테스트 커버리지

`SettingsViewModelTest.kt` (609줄): 28개 테스트 케이스
- 기본 설정 CRUD (8개)
- Wi-Fi 스캔/연결 전체 흐름 (20개)
- 연결 진행 단계별 상태 전이 검증
- 에러 코드별 처리 검증

`ChatViewModelTest.kt` (474줄): 27개 테스트 케이스
- 초기 상태 검증 (4개)
- 입력 텍스트 관리 (2개)
- 메시지 전송/수신 (7개)
- 마이크 토글 (2개)
- BT 연결 (3개)
- 메시지 크기 제한 (6개)
- Discovery 스캔 (4개)

---

## 부록: 주요 파일 목록 및 줄 수

| 파일 | 줄 수 | 역할 |
|------|------|------|
| `ChatScreen.kt` | 225 | 채팅 화면 UI |
| `MainScreen.kt` | 25 | 최상위 화면 (NavGraph 호스트) |
| `DeviceSelectionScreen.kt` | 336 | BT 디바이스 선택 화면 |
| `SettingsScreen.kt` | 555 | 설정 화면 UI |
| `WifiComponents.kt` | 398 | Wi-Fi 관련 UI 컴포넌트 |
| `WifiComponentsPreview.kt` | 111 | Wi-Fi 컴포넌트 Preview |
| `ChatBubble.kt` | 107 | 채팅 말풍선 컴포넌트 |
| `ConnectionStatus.kt` | 58 | 연결 상태 표시 컴포넌트 |
| `Constants.kt` | 93 | 전역 상수 |
| `Color.kt` | 33 | 색상 정의 |
| `Theme.kt` | 45 | 테마 정의 |
| `Type.kt` | 17 | 타이포그래피 |
| `ChatViewModel.kt` | 225 | 채팅 ViewModel |
| `SettingsViewModel.kt` | 331 | 설정 ViewModel |
| `NavGraph.kt` | 87 | Navigation 라우팅 |
| `MainActivity.kt` | 174 | 메인 액티비티 |
| `ChatMessage.kt` | 32 | 메시지 데이터 모델 |
| `DeviceStatus.kt` | 42 | 디바이스 상태 모델 |
| `IBluetoothRepository.kt` | 157 | BT 통신 인터페이스 |
| `ChatViewModelTest.kt` | 474 | ChatViewModel 테스트 |
| `SettingsViewModelTest.kt` | 609 | SettingsViewModel 테스트 |
