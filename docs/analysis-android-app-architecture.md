# 안드로이드 앱 아키텍처 심층 분석

> 분석 대상: EmotionalChat Android 앱 전체 소스코드
> 분석 목적: 메모리 관리 UI 추가를 위한 구조 파악
> 분석 일자: 2026-03-21

---

## 1. 전체 아키텍처 개요

### 1.1 MVVM 구조

앱은 **MVVM (Model-View-ViewModel)** 패턴을 따르며, 4개 레이어로 구성된다.

```
┌─────────────────────────────────────────────────────┐
│  UI Layer (Jetpack Compose)                         │
│  - ChatScreen, SettingsScreen, DeviceSelectionScreen │
│  - WifiComponents (재사용 컴포넌트)                   │
│  - ChatBubble, ConnectionStatus (공통 컴포넌트)       │
└────────────────────┬────────────────────────────────┘
                     │ StateFlow 구독 + 콜백 호출
┌────────────────────▼────────────────────────────────┐
│  ViewModel Layer                                     │
│  - ChatViewModel (채팅+디바이스 연결 관리)             │
│  - SettingsViewModel (설정+Wi-Fi 관리)                │
└────────────────────┬────────────────────────────────┘
                     │ Repository 호출
┌────────────────────▼────────────────────────────────┐
│  Repository Layer                                    │
│  - ChatRepository (메시지 인메모리 저장)               │
│  - SettingsRepository (설정 관리+BT 전송)             │
│  - BluetoothRepository (BT 통신 추상화, IBluetoothRepository 구현) │
└────────────────────┬────────────────────────────────┘
                     │ 블루투스 RFCOMM 통신
┌────────────────────▼────────────────────────────────┐
│  Bluetooth Layer                                     │
│  - BluetoothService (직렬화/역직렬화 + 스트림 관리)    │
│  - BluetoothConnectionManager (RFCOMM 소켓 관리)     │
│  - MessageProtocol / IMessageProtocol (JSON 프로토콜) │
│  - MessageParser (스트림 파싱, \n 기준 분리)           │
│  - ReconnectionManager (지수 백오프 재연결)            │
│  - PendingMessageQueue (실패 메시지 재전송 큐)         │
└─────────────────────────────────────────────────────┘
```

### 1.2 네비게이션 구조

Navigation Compose 기반 3-화면 구조. `NavGraph.kt`에서 라우팅을 정의한다.

```
[device_selection] ──연결 성공──→ [chat] ──설정 아이콘──→ [settings]
  (시작 화면)                     (채팅)    ←popBackStack──  (설정)
```

**라우트 정의** (`NavGraph.kt`):
- `"device_selection"` — 시작 화면. `DeviceSelectionScreen` 렌더링. 연결 성공 시 `"chat"`으로 이동하며 `device_selection`을 백스택에서 제거.
- `"chat"` — 채팅 화면. `ChatScreen` 렌더링.
- `"settings"` — 설정 화면. `SettingsScreen` 렌더링. 뒤로가기 시 `navController.popBackStack()`.

### 1.3 의존성 관계

`MainActivity.onCreate()`에서 수동 의존성 주입(DI 프레임워크 미사용):

```kotlin
// MainActivity.kt 95~104행
val protocol = MessageProtocol()
val connectionManager = BluetoothConnectionManager(bluetoothAdapter)
val btService = BluetoothService(protocol, connectionManager)
val btRepo = BluetoothRepository(btService, lifecycleScope, connectionManager, applicationContext)
val settingsRepo = SettingsRepository(btRepo)

chatViewModel = ChatViewModel(btRepo)
settingsViewModel = SettingsViewModel(settingsRepo, btRepo)
```

**의존성 그래프**:
```
BluetoothAdapter
    └→ BluetoothConnectionManager
        └→ BluetoothService ← MessageProtocol (IMessageProtocol)
            └→ BluetoothRepository (IBluetoothRepository)
                ├→ ChatViewModel ← ChatRepository
                └→ SettingsRepository
                    └→ SettingsViewModel ← btRepo
```

핵심: **모든 ViewModel은 `IBluetoothRepository`를 통해 블루투스 통신에 접근**한다. SettingsViewModel은 추가로 `SettingsRepository`를 사용한다.

---

## 2. 블루투스 통신 레이어

### 2.1 메시지 프로토콜

**프로토콜 구현**: `IMessageProtocol` 인터페이스 + `MessageProtocol` 구현체

- **직렬화**: `OutgoingMessage` -> JSON 문자열 (`buildJsonObject` 사용)
- **역직렬화**: JSON 문자열 -> `IncomingMessage` (`Json.parseToJsonElement` + 수동 파싱)
- **라인 구분**: 각 메시지는 `\n`으로 구분 (RFCOMM 라인 프로토콜)
- **크기 제한**: `BT_MAX_MESSAGE_SIZE = 32768` 바이트

**메시지 흐름**:
```
[앱 -> RPi]
OutgoingMessage → MessageProtocol.serialize() → JSON 문자열 + "\n"
                → BluetoothService.sendData() → OutputStream.write()

[RPi -> 앱]
InputStream.read() → MessageParser.feed() → \n 기준 분리
                   → MessageProtocol.deserialize() → IncomingMessage
                   → BluetoothRepository.processIncomingMessage() → 적절한 Flow emit
```

### 2.2 메시지 타입 전체 목록

#### OutgoingMessage (앱 -> RPi) - `BtMessage.kt`의 `OutgoingMessage` sealed class

| 타입 | JSON type 필드 | 용도 | 주요 필드 |
|------|---------------|------|----------|
| `Setting` | `"setting"` | 개별 설정 전송 | `key`, `value` |
| `MicControl` | `"mic_control"` | 마이크 ON/OFF | `enabled` |
| `Chat` | `"chat"` | 텍스트 채팅 | `text` |
| `WifiConfig` | `"wifi_config"` | Wi-Fi 설정 (레거시) | `ssid`, `password` |
| `StatusRequest` | `"status_request"` | 상태 요청 | (없음) |
| `SettingsRequest` | `"settings_request"` | 전체 설정 요청 | (없음) |
| `Pong` | `"pong"` | Heartbeat 응답 | (없음) |
| `WifiScanRequest` | `"wifi_scan_request"` | Wi-Fi 스캔 요청 | (없음) |
| `WifiConnectRequest` | `"wifi_connect_request"` | Wi-Fi 연결 요청 | `ssid`, `password` |
| `ConversationHistoryRequest` | `"conversation_history_request"` | 대화 이력 요청 | `beforeId?`, `limit` |

#### IncomingMessage (RPi -> 앱) - `BtMessage.kt`의 `IncomingMessage` sealed class

| 타입 | JSON type 필드 | 용도 | 주요 필드 |
|------|---------------|------|----------|
| `Status` | `"status"` | 디바이스 상태 | `state`, `mic`, `bt` |
| `ConversationEntry` | `"conversation_entry"` | 채팅 응답/음성 인식 결과 | `id`, `role`, `source`, `text`, `emotion`, `timestamp` |
| `PipelineStatus` | `"pipeline_status"` | 음성 파이프라인 상태 | `phase`, `message` |
| `ConversationHistory` | `"conversation_history"` | 대화 이력 응답 | `entries[]`, `total`, `hasMore` |
| `SettingAck` | `"setting_ack"` | 설정 저장 확인 | `key`, `success`, `message` |
| `Error` | `"error"` | 에러 | `code`, `message` |
| `SettingsResponse` | `"settings_response"` | 전체 설정 응답 | `settings: Map` |
| `Ping` | `"ping"` | Heartbeat | (없음) |
| `WifiDeviceInfo` | `"wifi_device_info"` | Wi-Fi 디바이스 정보 | `wifiConnected`, `ssid`, `ip`, `signal`, `security`, `frequency`, `hostname`, `mac` |
| `WifiScanResult` | `"wifi_scan_result"` | Wi-Fi 스캔 결과 | `networks: List<WifiNetwork>` |
| `WifiConnectAck` | `"wifi_connect_ack"` | Wi-Fi 연결 수락 | `ssid`, `accepted` |
| `WifiStatus` | `"wifi_status"` | Wi-Fi 실시간 상태 | `ssid`, `phase`, `message`, `ip`, `internet`, `errorCode` |
| `Unknown` | 기타 | 알 수 없는 메시지 | `rawJson` |

### 2.3 메시지 처리 흐름

`BluetoothRepository.processIncomingMessage()`에서 수신 메시지를 적절한 Flow로 라우팅한다 (529~641행):

```
IncomingMessage 수신
├→ Status         → _deviceStatus (StateFlow) + 초기화 타임아웃 취소
├→ ConversationEntry → ChatMessage 변환 → _incomingMessages (SharedFlow)
├→ PipelineStatus → _pipelineStatus (StateFlow)
├→ ConversationHistory → _conversationHistory (SharedFlow)
├→ SettingAck     → _settingAcks (SharedFlow)
├→ Error          → _errors (SharedFlow)
├→ SettingsResponse → _settingsResponse (SharedFlow)
├→ Ping           → 즉시 sendPong() 호출
├→ WifiDeviceInfo → _wifiDeviceInfo (StateFlow)
├→ WifiScanResult → _wifiScanResult (SharedFlow)
├→ WifiConnectAck → _wifiConnectAck (SharedFlow)
├→ WifiStatus     → _wifiStatus (SharedFlow)
└→ Unknown        → 로그만 출력 후 무시
```

---

## 3. ViewModel 분석

### 3.1 ChatViewModel

**파일**: `viewmodel/ChatViewModel.kt` (304행)

**역할**: 채팅 UI + 디바이스 연결 관리

**주요 StateFlow**:
| StateFlow | 타입 | 소스 |
|-----------|------|------|
| `messages` | `List<ChatMessage>` | `ChatRepository` 위임 |
| `pipelinePhase` | `String?` | `btRepo.pipelineStatus` 수집 |
| `historyLoading` | `Boolean` | 내부 관리 |
| `hasMoreHistory` | `Boolean` | `conversationHistory` 수집 시 갱신 |
| `connectionState` | `ConnectionState` | `btRepo` 위임 |
| `deviceStatus` | `DeviceStatus` | `btRepo` 위임 |
| `inputText` | `String` | 사용자 입력 |
| `pairedDevices` | `List<BluetoothDeviceInfo>` | `btRepo.getPairedDevices()` 로드 |
| `isBluetoothEnabled` | `Boolean` | `MainActivity`에서 설정 |
| `pendingMessageCount` | `Int` | `btRepo.pendingMessageCount` 수집 |
| `discoveredDevices` | `List<BluetoothDeviceInfo>` | `btRepo` 위임 |
| `isDiscovering` | `Boolean` | `btRepo` 위임 |

**init 블록에서 수집 시작**:
```kotlin
init {
    collectIncomingMessages()   // btRepo.incomingMessages -> chatRepository.addOrUpdateByServerId
    collectErrors()             // btRepo.errors -> 에러 메시지로 변환 후 chatRepository.addMessage
    collectPendingMessageCount() // btRepo.pendingMessageCount -> _pendingMessageCount
    collectPipelineStatus()     // btRepo.pipelineStatus -> _pipelinePhase
    collectConversationHistory() // btRepo.conversationHistory -> chatRepository 동기화
}
```

**주요 액션**:
- `sendMessage()` — 낙관적 UI 표시 후 `btRepo.sendChat()` 호출
- `toggleMic()` — `btRepo.sendMicControl(!currentMicEnabled)` 호출
- `connect(address)` — `btRepo.connect(address)` 호출
- `loadPairedDevices()` — `btRepo.getPairedDevices()` 호출
- `loadMoreHistory()` — `btRepo.sendConversationHistoryRequest()` 호출

### 3.2 SettingsViewModel

**파일**: `viewmodel/SettingsViewModel.kt` (350행)

**역할**: 설정 관리 + Wi-Fi 스캔/연결 관리

**주요 StateFlow**:
| StateFlow | 타입 | 소스 |
|-----------|------|------|
| `settings` | `AppSettings` | `settingsRepo.settings` 위임 |
| `saveStatus` | `SaveStatus` | 내부 관리 (IDLE/SAVING/SUCCESS/ERROR) |
| `wifiDeviceInfo` | `WifiDeviceInfo?` | `btRepo.wifiDeviceInfo` 수집 |
| `wifiNetworks` | `List<WifiNetwork>` | `btRepo.wifiScanResult` 수집 |
| `isScanning` | `Boolean` | 내부 관리 |
| `wifiConnectPhase` | `WifiConnectPhase?` | `btRepo.wifiStatus` 수집 + 내부 변환 |

**init 블록에서 수집 시작**:
```kotlin
init {
    // settingsResponse -> settingsRepo.applyRemoteSettings()
    // settingAcks -> 실패 시 SaveStatus.ERROR
    // wifiDeviceInfo -> _wifiDeviceInfo 업데이트
    // wifiScanResult -> _wifiNetworks 업데이트 + _isScanning=false
    // wifiConnectAck -> 거부 시 Failed 상태
    // wifiStatus -> handleWifiStatus()로 phase 변환
}
```

**주요 액션**:
- `updateSetting(key, value)` — 로컬 반영 + pendingChanges에 추가
- `saveAllSettings()` — pendingChanges 일괄 전송 (wifi는 별도 `sendWifiConfig`)
- `requestWifiScan()` — `btRepo.sendWifiScanRequest()` 호출
- `connectToWifi(ssid, password)` — `btRepo.sendWifiConnectRequest()` 호출

**WifiConnectPhase sealed class** (SettingsViewModel.kt 337~348행):
```kotlin
sealed class WifiConnectPhase {
    object AwaitingAck : WifiConnectPhase()
    data class InProgress(val phase: String, val message: String) : WifiConnectPhase()
    data class Connected(val ip: String, val internet: Boolean, val message: String) : WifiConnectPhase()
    data class Failed(val errorCode: String, val message: String) : WifiConnectPhase()
}
```

---

## 4. UI 레이어 분석

### 4.1 화면 구조

#### 4.1.1 MainScreen (`MainScreen.kt`, 25행)
최상위 Composable. `NavGraph`를 호스팅하고 두 ViewModel을 전달:
```kotlin
@Composable
fun MainScreen(chatViewModel: ChatViewModel, settingsViewModel: SettingsViewModel) {
    val navController = rememberNavController()
    NavGraph(navController, chatViewModel, settingsViewModel)
}
```

#### 4.1.2 DeviceSelectionScreen (`DeviceSelectionScreen.kt`, 336행)
블루투스 디바이스 선택 화면. **Stateless Composable** 패턴 (모든 상태를 StateFlow로 수신):
- 파라미터: `pairedDevices`, `discoveredDevices`, `isDiscovering`, `connectionState`, `isBluetoothEnabled` (모두 StateFlow)
- 콜백: `onDeviceSelected`, `onRefresh`, `onStartScan`, `onStopScan`, `onConnected`
- `LaunchedEffect(connState)`로 연결 성공 시 `onConnected()` 호출

#### 4.1.3 ChatScreen (`ChatScreen.kt`, 306행)
채팅 화면. **Stateless Composable** 패턴:
- 파라미터: `messages`, `connectionState`, `deviceStatus`, `inputText`, `pipelinePhase`, `hasMoreHistory`, `historyLoading` (모두 StateFlow)
- 콜백: `onInputChange`, `onSend`, `onMicToggle`, `onNavigateToSettings`, `onLoadMoreHistory`
- 구성: TopAppBar(ConnectionStatus + 설정 아이콘) + LazyColumn(ChatBubble) + ChatInputBar

#### 4.1.4 SettingsScreen (`SettingsScreen.kt`, 573행)
설정 화면. **Stateless Composable** 패턴:
- 기본 설정 StateFlow: `settings`, `saveStatus`
- Wi-Fi StateFlow: `wifiDeviceInfo`, `wifiNetworks`, `isWifiScanning`, `wifiConnectPhase`
- 기본 콜백: `onSettingChange`, `onSave`, `onLoadFromDevice`, `onResetSaveStatus`, `onNavigateBack`
- Wi-Fi 콜백: `onWifiScanClick`, `onWifiNetworkClick`, `onWifiConnectDismiss`

### 4.2 SettingsScreen 상세 (Wi-Fi 관리 UI 패턴)

SettingsScreen은 `LazyColumn` 안에 `item {}` 블록으로 섹션을 구성한다. 총 8개 섹션:

```
섹션 1: 네트워크 (Wi-Fi 관리 전체 UI)
  ├─ WifiConnectProgress (연결 진행 중일 때만)
  ├─ WifiStatusCard (RPi 현재 Wi-Fi 상태)
  ├─ WifiScanButton (스캔 버튼)
  └─ WifiNetworkList (스캔 결과 목록)

섹션 2: 캐릭터 (캐릭터 이름, 사용자 닉네임)
섹션 3: API 설정 (API 키들, LLM 모델, TTS 음성)
섹션 4: AI 모델 (Temperature, Max Tokens)
섹션 5: 음성 합성 TTS (모델, 스타일, 속도)
섹션 6: 음성 인식 STT (언어, VAD, 침묵 시간, 최대 녹음)
섹션 7: 대화 설정 (선제 대화, 침묵 타임아웃, 기억 추출 등)
섹션 8: 저장/로드 버튼
```

**SettingsSection 패턴** (재사용 컴포넌트):
```kotlin
@Composable
private fun SettingsSection(title: String, content: @Composable () -> Unit) {
    Card(modifier = Modifier.fillMaxWidth(), ...) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(text = title, style = MaterialTheme.typography.titleMedium, color = primary)
            Spacer(modifier = Modifier.height(12.dp))
            content()
        }
    }
}
```

**Wi-Fi UI 컴포넌트** (`WifiComponents.kt`, 398행):
- `WifiStatusCard` — RPi 현재 Wi-Fi 상태 카드 (ElevatedCard)
- `WifiScanButton` — 스캔 버튼 (isScanning 시 프로그레스)
- `WifiNetworkList` — 스캔 결과 목록
- `WifiNetworkCard` — 개별 네트워크 카드 (신호, 보안, 연결 상태)
- `WifiConnectDialog` — 비밀번호 입력 AlertDialog
- `WifiConnectProgress` — 연결 진행 상황 카드 (AwaitingAck/InProgress/Connected/Failed)
- 유틸 함수: `phaseToKorean()`, `errorCodeToKorean()`, `signalToBar()`, `SignalIcon()`

### 4.3 공통 컴포넌트

**ChatBubble** (`ui/components/ChatBubble.kt`, 138행):
- 사용자/AI 메시지 말풍선
- emotion -> 이모지 변환
- source별 아이콘 (VOICE -> 마이크, PROACTIVE -> 별)

**ConnectionStatus** (`ui/components/ConnectionStatus.kt`, 59행):
- 연결 상태 표시 (색상 점 + 텍스트)
- DISCONNECTED(빨강), CONNECTING(노랑), CONNECTED(초록), ERROR(빨강)

**SettingsScreen 내부 컴포넌트** (private):
- `SettingsSection` — 카드 형태 섹션
- `SettingsTextField` — 텍스트 입력 필드 (비밀번호 마스킹 지원)
- `SettingsSwitchRow` — 스위치 행
- `SettingsSliderRow` — 슬라이더 행

---

## 5. Wi-Fi 기능 구현 패턴 분석 (신규 기능 참고용)

Wi-Fi 기능이 기존 코드 베이스에 추가된 패턴을 분석한다. **메모리 관리 기능 추가 시 동일한 패턴**을 따르면 된다.

### 5.1 서버 -> 앱 데이터 흐름 (수신)

**단계 1: IncomingMessage 정의** (`BtMessage.kt`)
```kotlin
// 4개의 Wi-Fi 관련 IncomingMessage 서브클래스 추가
data class WifiDeviceInfo(...) : IncomingMessage()
data class WifiScanResult(...) : IncomingMessage()
data class WifiConnectAck(...) : IncomingMessage()
data class WifiStatus(...) : IncomingMessage()
```

**단계 2: 보조 데이터 클래스 정의** (`BtMessage.kt`)
```kotlin
data class WifiNetwork(ssid, signal, signalBars, security, frequency, connected)
```

**단계 3: MessageProtocol에서 역직렬화 추가** (`MessageProtocol.kt`)
```kotlin
override fun deserialize(jsonStr: String): IncomingMessage {
    // when(type) 블록에 케이스 추가:
    "wifi_device_info" -> IncomingMessage.WifiDeviceInfo(...)
    "wifi_scan_result" -> IncomingMessage.WifiScanResult(...)
    "wifi_connect_ack" -> IncomingMessage.WifiConnectAck(...)
    "wifi_status"      -> IncomingMessage.WifiStatus(...)
}
```

**단계 4: IBluetoothRepository에 Flow 선언** (`IBluetoothRepository.kt`)
```kotlin
val wifiDeviceInfo: StateFlow<IncomingMessage.WifiDeviceInfo?>
val wifiScanResult: SharedFlow<IncomingMessage.WifiScanResult>
val wifiConnectAck: SharedFlow<IncomingMessage.WifiConnectAck>
val wifiStatus: SharedFlow<IncomingMessage.WifiStatus>
```

**단계 5: BluetoothRepository에서 Flow 구현 + 라우팅** (`BluetoothRepository.kt`)
```kotlin
// Flow 구현
private val _wifiDeviceInfo = MutableStateFlow<IncomingMessage.WifiDeviceInfo?>(null)
override val wifiDeviceInfo: StateFlow<IncomingMessage.WifiDeviceInfo?> = _wifiDeviceInfo.asStateFlow()
// ... (나머지 3개도 동일 패턴)

// processIncomingMessage()에 라우팅 추가
is IncomingMessage.WifiDeviceInfo -> _wifiDeviceInfo.value = message
is IncomingMessage.WifiScanResult -> _wifiScanResult.emit(message)
// ...
```

**단계 6: ViewModel에서 수집** (`SettingsViewModel.kt`)
```kotlin
init {
    viewModelScope.launch { btRepo.wifiDeviceInfo.collect { _wifiDeviceInfo.value = it } }
    viewModelScope.launch { btRepo.wifiScanResult.collect { _wifiNetworks.value = it.networks; _isScanning.value = false } }
    // ...
}
```

### 5.2 앱 -> 서버 명령 흐름 (송신)

**단계 1: OutgoingMessage 정의** (`BtMessage.kt`)
```kotlin
data object WifiScanRequest : OutgoingMessage() { override val type = "wifi_scan_request" }
data class WifiConnectRequest(ssid, password) : OutgoingMessage() { override val type = "wifi_connect_request" }
```

**단계 2: MessageProtocol에서 직렬화 추가** (`MessageProtocol.kt`)
```kotlin
is OutgoingMessage.WifiScanRequest -> buildJsonObject { put("type", "wifi_scan_request") }
is OutgoingMessage.WifiConnectRequest -> buildJsonObject { put("type", "wifi_connect_request"); put("ssid", ...); put("password", ...) }
```

**단계 3: IBluetoothRepository에 전송 메서드 선언** (`IBluetoothRepository.kt`)
```kotlin
suspend fun sendWifiScanRequest(): Result<Unit>
suspend fun sendWifiConnectRequest(ssid: String, password: String): Result<Unit>
```

**단계 4: BluetoothRepository에서 전송 구현** (`BluetoothRepository.kt`)
```kotlin
override suspend fun sendWifiScanRequest(): Result<Unit> =
    sendMessageInternal(OutgoingMessage.WifiScanRequest, "Wi-Fi 스캔 요청")
override suspend fun sendWifiConnectRequest(ssid: String, password: String): Result<Unit> =
    sendMessageInternal(OutgoingMessage.WifiConnectRequest(ssid, password), "Wi-Fi 연결 요청")
```

**단계 5: ViewModel에서 액션 메서드** (`SettingsViewModel.kt`)
```kotlin
fun requestWifiScan() {
    viewModelScope.launch { _isScanning.value = true; btRepo.sendWifiScanRequest() }
}
fun connectToWifi(ssid: String, password: String) {
    viewModelScope.launch { _wifiConnectPhase.value = WifiConnectPhase.AwaitingAck; btRepo.sendWifiConnectRequest(ssid, password) }
}
```

**단계 6: NavGraph에서 UI 연결** (`NavGraph.kt`)
```kotlin
composable("settings") {
    SettingsScreen(
        wifiDeviceInfo = settingsViewModel.wifiDeviceInfo,
        wifiNetworks = settingsViewModel.wifiNetworks,
        isWifiScanning = settingsViewModel.isScanning,
        wifiConnectPhase = settingsViewModel.wifiConnectPhase,
        onWifiScanClick = { settingsViewModel.requestWifiScan() },
        onWifiNetworkClick = { ssid, pw -> settingsViewModel.connectToWifi(ssid, pw) },
        onWifiConnectDismiss = { settingsViewModel.resetWifiConnectPhase() }
    )
}
```

**단계 7: UI 컴포넌트 구현** (`WifiComponents.kt`)
- 별도 파일로 분리 (재사용 가능한 Composable)
- SettingsScreen에서 `SettingsSection` 내부에 배치

---

## 6. 메모리 관리 화면 추가를 위한 수정 포인트

### 6.1 신규 생성 파일

| 파일 | 경로 | 내용 |
|------|------|------|
| **MemoryComponents.kt** | `ui/screens/MemoryComponents.kt` | 메모리 관련 UI 컴포넌트 (Wi-Fi의 `WifiComponents.kt`에 해당) |
| | | - 메모리 목록 카드, 메모리 상세 보기, 검색 UI, 삭제 확인 다이얼로그 등 |

> 만약 메모리 관리가 SettingsScreen 내 섹션이 아닌 **독립 화면**으로 구현될 경우, 추가 파일 필요:

| 파일 | 경로 | 내용 |
|------|------|------|
| **MemoryScreen.kt** | `ui/screens/MemoryScreen.kt` | 메모리 관리 전용 화면 (Stateless Composable) |
| **MemoryViewModel.kt** | `viewmodel/MemoryViewModel.kt` | 메모리 관련 UI 상태 관리 (Wi-Fi의 `SettingsViewModel` Wi-Fi 부분에 해당) |

### 6.2 수정 필요 파일

**반드시 수정해야 하는 파일** (Wi-Fi 패턴과 동일 순서):

| 순서 | 파일 | 수정 내용 |
|------|------|----------|
| 1 | `data/model/BtMessage.kt` | `OutgoingMessage`에 메모리 관련 서브클래스 추가 (예: `MemoryListRequest`, `MemorySearchRequest`, `MemoryDeleteRequest`). `IncomingMessage`에 서브클래스 추가 (예: `MemoryList`, `MemorySearchResult`, `MemoryDeleteAck`). 보조 데이터 클래스 추가 (예: `MemoryEntry`). |
| 2 | `bluetooth/MessageProtocol.kt` | `serialize()`에 메모리 OutgoingMessage 직렬화 케이스 추가. `deserialize()`에 메모리 IncomingMessage 역직렬화 케이스 추가. |
| 3 | `bluetooth/IBluetoothRepository.kt` | 메모리 관련 Flow 선언 추가 (예: `memoryList: SharedFlow`, `memorySearchResult: SharedFlow`). 메모리 관련 전송 메서드 선언 추가 (예: `sendMemoryListRequest()`, `sendMemorySearchRequest()`). |
| 4 | `bluetooth/BluetoothRepository.kt` | 메모리 Flow 구현 (MutableStateFlow/MutableSharedFlow). `processIncomingMessage()`에 메모리 메시지 라우팅 추가. 전송 메서드 구현. |
| 5 | `viewmodel/SettingsViewModel.kt` (또는 새 `MemoryViewModel.kt`) | 메모리 StateFlow 추가. init 블록에서 btRepo Flow 수집 시작. 액션 메서드 추가 (requestMemoryList, searchMemory, deleteMemory 등). |
| 6 | `navigation/NavGraph.kt` | 메모리 화면 라우트 추가 (`"memory"`) 또는 SettingsScreen 파라미터 확장. ViewModel 연결. |
| 7 | `MainActivity.kt` | 독립 ViewModel 사용 시 `MemoryViewModel` 인스턴스 생성 추가. `MainScreen`에 전달. |
| 8 | `ui/screens/MainScreen.kt` | 독립 ViewModel 사용 시 `MemoryViewModel` 파라미터 추가. |
| 9 | `ui/screens/SettingsScreen.kt` | SettingsScreen 내 섹션으로 구현할 경우: 새 SettingsSection 추가 + 메모리 관련 StateFlow/콜백 파라미터 추가. 독립 화면으로 구현할 경우: 메모리 관리 화면 진입 버튼만 추가. |
| 10 | `ui/screens/ChatScreen.kt` | 채팅 화면에서 메모리 화면으로 이동하는 네비게이션 추가 시 (선택). |

### 6.3 참고할 기존 패턴

#### 패턴 A: SettingsScreen 내 섹션으로 추가 (Wi-Fi와 동일 패턴, 권장)

Wi-Fi가 SettingsScreen의 "네트워크" 섹션으로 구현된 것처럼, 메모리 관리도 SettingsScreen에 새 섹션으로 추가하면 기존 구조를 최소 변경으로 확장할 수 있다.

**장점**:
- `NavGraph`에 새 라우트 불필요 (기존 `"settings"` 라우트 활용)
- `MainScreen`, `MainActivity` 변경 최소화
- `SettingsViewModel`에 메모리 로직 추가로 일관된 패턴 유지

**구현 포인트**:
```
SettingsScreen의 LazyColumn에 새 item {} 추가:
item {
    SettingsSection(title = "기억 관리") {
        MemoryStatusCard(...)        // 현재 기억 통계 표시
        MemorySearchBar(...)         // 기억 검색 UI
        MemoryList(...)              // 기억 목록
        MemoryDeleteConfirmDialog() // 삭제 확인
    }
}
```

**파라미터 확장 패턴** (SettingsScreen.kt 시그니처에 추가):
```kotlin
fun SettingsScreen(
    // ... 기존 파라미터 유지 ...
    // 메모리 StateFlow 추가
    memoryEntries: StateFlow<List<MemoryEntry>>,
    isMemoryLoading: StateFlow<Boolean>,
    memorySearchResult: StateFlow<List<MemoryEntry>>,
    // 메모리 콜백 추가
    onMemoryListRequest: () -> Unit,
    onMemorySearch: (query: String) -> Unit,
    onMemoryDelete: (id: String) -> Unit,
)
```

#### 패턴 B: 독립 화면으로 구현

메모리 관리 UI가 복잡해질 경우 (전체 화면 목록 + 검색 + 상세 보기 + 편집), 독립 화면으로 분리하는 것이 적합하다.

**구현 포인트**:
```
NavGraph 수정:
composable("memory") {
    MemoryScreen(
        memoryViewModel = memoryViewModel,
        onNavigateBack = { navController.popBackStack() }
    )
}

ChatScreen → 설정 아이콘 옆에 메모리 아이콘 추가
또는
SettingsScreen → "기억 관리" 섹션에 "자세히 보기" 버튼 → navigate("memory")
```

#### 패턴 C: 핵심 코드 패턴 요약 (체크리스트)

새 기능 추가 시 반드시 수정해야 하는 위치와 패턴:

```
1. [데이터 모델] BtMessage.kt
   □ OutgoingMessage에 sealed class 서브클래스 추가
   □ IncomingMessage에 sealed class 서브클래스 추가
   □ 보조 data class 추가 (필요시)

2. [프로토콜] MessageProtocol.kt
   □ serialize()의 when 블록에 케이스 추가
   □ deserialize()의 when 블록에 케이스 추가

3. [인터페이스] IBluetoothRepository.kt
   □ 수신용 Flow 프로퍼티 추가 (StateFlow 또는 SharedFlow)
   □ 송신용 suspend fun 추가

4. [구현] BluetoothRepository.kt
   □ MutableStateFlow/MutableSharedFlow 인스턴스 추가
   □ override로 Flow 프로퍼티 구현
   □ processIncomingMessage()에 when 케이스 추가
   □ sendMessageInternal() 래핑하여 송신 메서드 구현

5. [ViewModel] SettingsViewModel.kt 또는 새 ViewModel
   □ 내부 StateFlow 선언
   □ init 블록에서 btRepo Flow 수집 시작
   □ UI 액션 메서드 추가 (viewModelScope.launch)

6. [네비게이션] NavGraph.kt
   □ 새 라우트 추가 (독립 화면 시)
   □ ViewModel -> Screen 파라미터 연결

7. [UI] SettingsScreen.kt / 새 Screen 파일
   □ StateFlow 파라미터 + 콜백 파라미터 추가
   □ collectAsState()로 상태 수집
   □ UI 컴포넌트 배치

8. [UI 컴포넌트] 새 Components 파일 (WifiComponents.kt 참고)
   □ 재사용 가능한 Composable 함수 작성
   □ 유틸 함수 (한국어 변환 등)

9. [의존성] MainActivity.kt (독립 ViewModel 시)
   □ ViewModel 인스턴스 생성
   □ MainScreen에 전달

10. [상수] Constants.kt (필요시)
    □ 새 상수 추가
```

---

## 부록: 파일별 코드 규모

| 파일 | 행 수 | 비고 |
|------|-------|------|
| `BluetoothConnectionManager.kt` | 406 | RFCOMM 소켓 관리 |
| `BluetoothService.kt` | 154 | 메시지 직렬화+스트림 관리 |
| `BluetoothRepository.kt` | 659 | **가장 큰 파일** - 수신 라우팅+전송+재연결 |
| `IBluetoothRepository.kt` | 182 | 인터페이스 (모든 Flow+메서드 선언) |
| `MessageParser.kt` | 82 | 스트림 파서 |
| `MessageProtocol.kt` | 218 | JSON 직렬화/역직렬화 |
| `IMessageProtocol.kt` | 17 | 프로토콜 인터페이스 |
| `PendingMessageQueue.kt` | 106 | 실패 메시지 큐 |
| `ReconnectionManager.kt` | 106 | 재연결 관리 |
| `BtMessage.kt` | 320 | **모든 메시지 타입 정의** |
| `ChatMessage.kt` | 51 | UI용 메시지 모델 |
| `AppSettings.kt` | 134 | 설정 데이터 모델 |
| `Settings.kt` | 9 | 설정 래퍼 |
| `DeviceStatus.kt` | 43 | 디바이스 상태 모델 |
| `ChatRepository.kt` | 115 | 메시지 인메모리 저장 |
| `SettingsRepository.kt` | 85 | 설정 관리 |
| `ChatViewModel.kt` | 305 | 채팅+디바이스 관리 |
| `SettingsViewModel.kt` | 350 | 설정+Wi-Fi 관리 |
| `ChatScreen.kt` | 306 | 채팅 화면 |
| `SettingsScreen.kt` | 573 | 설정 화면 |
| `DeviceSelectionScreen.kt` | 336 | 디바이스 선택 화면 |
| `MainScreen.kt` | 26 | 최상위 화면 |
| `WifiComponents.kt` | 398 | Wi-Fi UI 컴포넌트 |
| `ChatBubble.kt` | 138 | 채팅 말풍선 |
| `ConnectionStatus.kt` | 59 | 연결 상태 표시 |
| `Constants.kt` | 93 | 전역 상수 |
| `NavGraph.kt` | 115 | 네비게이션 라우팅 |
| `MainActivity.kt` | 175 | 앱 진입점 |
| `Color.kt` | 33 | 색상 정의 |
| `Theme.kt` | 46 | 테마 정의 |

**주의**: `BluetoothRepository.kt`(659행)과 `SettingsScreen.kt`(573행)은 이미 600줄 규칙에 가깝다. 메모리 기능을 추가할 때 이 파일들의 규모 관리에 유의할 것.
