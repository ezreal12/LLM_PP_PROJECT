# UI 레이어 Mock/Stub 데이터 분석

## 분석 파일 목록

| 파일 | 경로 |
|------|------|
| DeviceSelectionScreen.kt | `ui/screens/DeviceSelectionScreen.kt` |
| ChatScreen.kt | `ui/screens/ChatScreen.kt` |
| SettingsScreen.kt | `ui/screens/SettingsScreen.kt` |
| WifiComponents.kt | `ui/screens/WifiComponents.kt` |
| ChatBubble.kt | `ui/components/ChatBubble.kt` |
| ConnectionStatus.kt | `ui/components/ConnectionStatus.kt` |
| NavGraph.kt | `navigation/NavGraph.kt` |
| MainActivity.kt | `MainActivity.kt` |

분석 참고 파일 (ViewModel/Repository 레이어):
- `viewmodel/ChatViewModel.kt`
- `viewmodel/SettingsViewModel.kt`
- `bluetooth/BluetoothRepository.kt`

---

## 발견된 문제 목록

---

### [DeviceSelectionScreen.kt:56~57] onRefresh가 스캔(Discovery)이 아닌 bonded 목록 재로드

- **현재 코드**:
  ```kotlin
  // NavGraph.kt:38
  onRefresh = { chatViewModel.loadPairedDevices() },
  ```
  ```kotlin
  // ChatViewModel.kt:116-120
  fun loadPairedDevices() {
      viewModelScope.launch {
          _pairedDevices.value = btRepo.getPairedDevices()
      }
  }
  ```
  ```kotlin
  // BluetoothRepository.kt:197-199
  override suspend fun getPairedDevices(): List<BluetoothDeviceInfo> {
      return connectionManager?.getPairedDevices() ?: emptyList()
  }
  ```

- **문제**: DeviceSelectionScreen의 새로고침(Refresh) 버튼(`Icons.Default.Refresh`)은 실제 Bluetooth Discovery(주변 기기 검색)를 수행하지 않는다.
  `chatViewModel.loadPairedDevices()` → `btRepo.getPairedDevices()` → `connectionManager.getPairedDevices()`는
  `BluetoothAdapter.bondedDevices`(이미 페어링된 기기 목록)를 반환할 뿐이다.
  사용자가 새로고침 버튼을 눌러도 주변에 새로운 기기가 있어도 발견되지 않으며, 화면 제목도 "페어링된 디바이스"로만 표기되어 있다.

- **제안**:
  1. 스캔(Discovery) 기능이 필요하다면 `BluetoothAdapter.startDiscovery()`를 호출하고 `BroadcastReceiver`로 발견된 기기를 수집하는 로직을 `BluetoothConnectionManager`에 추가한다.
  2. 현재 앱의 사용 시나리오(RPi와 1:1 페어링 후 연결)에서 Discovery가 불필요한 경우, 아이콘을 Refresh가 아닌 다른 아이콘으로 변경하거나 버튼 자체를 제거해 사용자에게 혼동을 주지 않는다.
  3. 최소한 버튼의 contentDescription을 "새로고침"에서 "페어링 목록 재로드"로 변경하고, 동작 의미를 명확히 한다.

---

### [DeviceSelectionScreen.kt:96~98] 스캔 기능 부재 - NoDevicesMessage가 잘못된 안내 문구

- **현재 코드**:
  ```kotlin
  // DeviceSelectionScreen.kt:96-98
  } else if (devices.isEmpty()) {
      NoDevicesMessage()
  }
  ```
  ```kotlin
  // DeviceSelectionScreen.kt:220-227
  Text(
      text = "페어링된 디바이스가 없습니다.\n기기 설정에서 먼저 페어링해 주세요.",
      ...
  )
  ```

- **문제**: 기기가 없을 때 "기기 설정에서 먼저 페어링해 주세요."라고 안내하지만, "새로고침" 버튼이 있음에도 스캔 기능이 없어 사용자 혼동을 유발한다.
  스캔 상태(isScanning)를 나타내는 StateFlow가 ChatViewModel에 없으므로 화면에서 스캔 진행 중 피드백도 줄 수 없다.

- **제안**:
  - Discovery 기능 추가 시: NoDevicesMessage에 "스캔 중..." 상태와 "스캔하기" 버튼을 추가한다.
  - Discovery 기능 미추가 시: "새로고침" 버튼을 제거하고, 안내 문구를 "페어링된 기기가 없습니다. 기기 설정(Settings > Bluetooth)에서 RPi와 먼저 페어링해 주세요." 로 명확히 한다.

---

### [DeviceSelectionScreen.kt:64~67] onConnected 콜백의 Compose 부수효과 위반

- **현재 코드**:
  ```kotlin
  // DeviceSelectionScreen.kt:63-67
  if (connState == ConnectionState.CONNECTED) {
      onConnected()
      return
  }
  ```

- **문제**: Composable 함수 본문에서 직접 `onConnected()` (= `navController.navigate(...)`)를 호출하는 것은 Compose의 부수효과 규칙 위반이다.
  매 recomposition마다 `onConnected()`가 호출될 수 있으며, `LaunchedEffect`나 `SideEffect`를 사용해야 한다.
  다만 `return`으로 즉시 탈출하고, NavGraph에서 `popUpTo("device_selection") { inclusive = true }`로 스택을 지우기 때문에 실제로 무한 호출되지는 않으나, 이는 명백한 안티패턴이다.

- **제안**:
  ```kotlin
  LaunchedEffect(connState) {
      if (connState == ConnectionState.CONNECTED) {
          onConnected()
      }
  }
  ```
  로 변경하여 Compose 부수효과 처리 규칙을 준수한다.

---

### [ChatScreen.kt:45, 152~153] 하드코딩된 매직 넘버

- **현재 코드**:
  ```kotlin
  // ChatScreen.kt:45
  private const val MAX_MESSAGE_LENGTH = 4000

  // ChatScreen.kt:152
  val isNearLimit = charCount > 3600  // 90% 이상
  ```

- **문제**: `3600`은 `MAX_MESSAGE_LENGTH * 0.9`의 계산값이지만 별도 상수나 계산식 없이 하드코딩되어 있다.
  향후 `MAX_MESSAGE_LENGTH`가 변경되면 `3600`도 수동으로 같이 변경해야 한다.
  또한 `ChatViewModel`에도 동일한 `MAX_MESSAGE_LENGTH = 4000`이 별도 선언되어 있다 (`ChatViewModel.kt:28`).
  두 곳이 동기화 없이 각자 선언되어 있어 불일치 가능성이 있다.

- **제안**:
  1. `MAX_MESSAGE_LENGTH`를 공유 상수(예: `ChatConstants.kt` 또는 `ChatViewModel.MAX_MESSAGE_LENGTH`)로 단일화한다.
  2. `isNearLimit` 계산을 `charCount > (MAX_MESSAGE_LENGTH * 0.9).toInt()` 형태로 변경하여 매직 넘버를 제거한다.

---

### [ChatScreen.kt:216~220] 하드코딩된 Color 값

- **현재 코드**:
  ```kotlin
  // ChatScreen.kt:216-220
  color = when {
      isOverLimit -> Color.Red
      isNearLimit -> Color.Magenta
      else -> Color.Gray
  }
  ```

- **문제**: `Color.Red`, `Color.Magenta`, `Color.Gray`는 Material Theme 색상 시스템을 무시한 하드코딩이다.
  다크 모드에서 가독성 문제가 생길 수 있다.

- **제안**: `MaterialTheme.colorScheme.error`, `MaterialTheme.colorScheme.secondary`, `MaterialTheme.colorScheme.onSurfaceVariant`로 교체하거나, 앱 테마에 커스텀 색상을 정의한다.

---

### [SettingsScreen.kt:71~73] Wi-Fi 파라미터에 빈 람다 기본값 사용 (Silent Failure 위험)

- **현재 코드**:
  ```kotlin
  // SettingsScreen.kt:71-73
  onWifiScanClick: () -> Unit = {},
  onWifiNetworkClick: (ssid: String, password: String) -> Unit = { _, _ -> },
  onWifiConnectDismiss: () -> Unit = {}
  ```

- **문제**: Wi-Fi 관련 콜백들이 빈 람다(`{}`)를 기본값으로 가지고 있다.
  NavGraph에서는 이 파라미터들이 모두 실제 ViewModel 함수로 연결되어 있으므로 실제 실행에서는 문제가 없다.
  그러나 만약 NavGraph에서 실수로 파라미터를 누락해도 컴파일 에러가 발생하지 않아 Wi-Fi 기능이 완전히 무음 실패(silent failure)하는 상황이 발생할 수 있다.

- **제안**: Wi-Fi 기능이 핵심 기능이라면 기본값을 제거하여 파라미터를 필수(required)로 만든다.
  기본값을 유지해야 한다면, 디버그 빌드에서만 `error()`나 `Log.e()`를 통해 누락 감지를 추가한다.

---

### [WifiComponents.kt:191, 263, 305~306] onClick = {} 인 SuggestionChip (클릭 불가 UI 요소)

- **현재 코드**:
  ```kotlin
  // WifiComponents.kt:191-195 (WifiStatusCard)
  SuggestionChip(
      onClick = {},
      label = { Text(deviceInfo.frequency, ...) },
      ...
  )

  // WifiComponents.kt:262-268 (WifiNetworkCard)
  SuggestionChip(
      onClick = {},
      label = { Text(network.frequency.ifBlank { "-" }, ...) },
      ...
  )

  // WifiComponents.kt:305-306 (WifiConnectDialog)
  SuggestionChip(onClick = {}, label = { Text(network.frequency.ifBlank { "-" }) })
  SuggestionChip(onClick = {}, label = { Text(if (isOpen) "오픈 네트워크" else network.security) })
  ```

- **문제**: `SuggestionChip`은 클릭 가능한 UI 요소이므로 사용자가 탭해도 아무 반응이 없는 빈 클릭 핸들러(`onClick = {}`)를 사용하는 것은 사용자에게 혼란을 줄 수 있다.
  이 칩들은 단순히 정보(주파수, 보안 타입) 표시 목적이므로 클릭 가능성을 암시하지 않는 컴포넌트를 사용하는 것이 적합하다.

- **제안**: 정보 표시 전용이라면 `SuggestionChip` 대신 클릭 이벤트가 없는 `AssistChip` (클릭 비활성화 버전) 또는 `FilterChip`(비활성화 상태)으로 교체하거나, 단순 `Text` + `Box`(배경 설정)로 교체한다.
  또는 `SuggestionChip`에 `enabled = false`를 추가하여 클릭 가능성을 명시적으로 차단한다.

---

### [WifiComponents.kt:397~409] Preview 전용 private 데이터가 파일 내부에 노출

- **현재 코드**:
  ```kotlin
  // WifiComponents.kt:397-409
  private val previewInfoConnected = IncomingMessage.WifiDeviceInfo(
      wifiConnected = true, ssid = "HomeNetwork_5G", ip = "192.168.1.100",
      signal = -52, security = "WPA2", frequency = "5GHz", hostname = "emotionalchat", mac = "B8:27:EB:xx:xx:xx"
  )
  private val previewInfoDisconnected = IncomingMessage.WifiDeviceInfo(
      wifiConnected = false, ssid = "", ip = "", signal = 0, security = "", frequency = "", hostname = "emotionalchat", mac = ""
  )
  private val previewNetworks = listOf(
      WifiNetwork("HomeNetwork_5G", -45, 4, "WPA2", "5GHz", true),
      WifiNetwork("OfficeWifi", -72, 2, "WPA2", "2.4GHz", false),
      WifiNetwork("OpenHotspot", -65, 3, "open", "2.4GHz", false),
      WifiNetwork("Neighbor_Net", -82, 1, "WPA3", "2.4GHz", false)
  )
  ```

- **문제**: Preview 더미 데이터는 `private val`로 선언되어 실제 실행 코드와 혼용되지 않는다. 이 점은 올바르다.
  그러나 `mac = "B8:27:EB:xx:xx:xx"` 형태의 하드코딩된 MAC 주소 패턴이 포함되어 있어, 실수로 실제 코드에서 참조될 경우 잘못된 MAC 주소가 사용될 수 있다.
  또한 Preview 데이터가 프로덕션 파일(WifiComponents.kt)에 포함되어 파일 크기가 불필요하게 증가한다.

- **제안**: Preview 데이터와 Preview 함수들을 별도 파일(`WifiComponentsPreview.kt`)로 분리하거나,
  `@VisibleForTesting` 또는 PreviewParameterProvider를 사용하는 방식으로 관리한다.
  현재는 `private val`이므로 실제 실행에 영향 없이 안전하다.

---

### [WifiComponents.kt:282~283] 하드코딩된 Color 값

- **현재 코드**:
  ```kotlin
  // WifiComponents.kt:282-283
  Icon(Icons.Filled.CheckCircle, "현재 연결됨", tint = Color(0xFF4CAF50), modifier = Modifier.size(18.dp))
  Text("연결됨", style = MaterialTheme.typography.labelSmall, color = Color(0xFF4CAF50))
  ```
  동일한 패턴이 `WifiConnectProgress`에도 반복됨:
  ```kotlin
  // WifiComponents.kt:351, 363, 375, 383-384
  Color(0xFF4CAF50), Color(0xFF2E7D32), Color(0xFF388E3C) 등
  ```

- **문제**: Material Design의 `MaterialTheme.colorScheme`을 사용하지 않고 특정 그린 계열 색상을 직접 하드코딩하고 있다.
  다크 모드 지원 시 가독성 문제가 생길 수 있으며, 앱 테마 변경 시 이 색상들이 자동으로 따라오지 않는다.

- **제안**: 앱 테마에 `success` 색상 역할(semantic color)을 정의하거나, `MaterialTheme.colorScheme.tertiary` 등 적절한 역할 색상으로 대체한다.
  최소한 공통 상수(`val SuccessGreen = Color(0xFF4CAF50)`)로 단일화한다.

---

### [NavGraph.kt:63~66] Wi-Fi StateFlow를 NavGraph에서 직접 collectAsState() 호출

- **현재 코드**:
  ```kotlin
  // NavGraph.kt:63-66
  val wifiDeviceInfo by settingsViewModel.wifiDeviceInfo.collectAsState()
  val wifiNetworks by settingsViewModel.wifiNetworks.collectAsState()
  val isWifiScanning by settingsViewModel.isScanning.collectAsState()
  val wifiConnectPhase by settingsViewModel.wifiConnectPhase.collectAsState()
  ```

- **문제**: 일부 파라미터는 StateFlow 그 자체를 Composable에 전달하고 (`settings = settingsViewModel.settings`), 일부는 NavGraph에서 미리 collectAsState() 해서 이미 수집된 값을 전달하는 (`wifiDeviceInfo = wifiDeviceInfo`) 비일관적인 패턴이다.
  특히 `SettingsScreen`의 `settings` 파라미터는 `StateFlow<AppSettings>` 타입인데, Wi-Fi 파라미터들은 단순 값(`IncomingMessage.WifiDeviceInfo?`, `List<WifiNetwork>` 등)으로 전달된다.
  이 혼용으로 인해 `SettingsScreen`의 시그니처가 일관성 없이 복잡해진다.

- **제안**: 두 가지 방향 중 하나로 통일한다.
  1. 모든 상태를 NavGraph에서 `collectAsState()`로 수집하여 단순 값으로 전달 (Stateless Composable 강화)
  2. 모든 상태를 StateFlow로 SettingsScreen에 전달하고, SettingsScreen 내부에서 `collectAsState()`로 수집

---

### [NavGraph.kt:82] onWifiConnectDismiss 콜백이 연결 완료 후에도 자동 호출되지 않음

- **현재 코드**:
  ```kotlin
  // NavGraph.kt:82
  onWifiConnectDismiss = settingsViewModel::resetWifiConnectPhase
  ```
  ```kotlin
  // SettingsScreen.kt:437-450
  if (showConnectDialog && selectedNetwork != null) {
      WifiConnectDialog(
          ...
          onDismiss = {
              showConnectDialog = false
              selectedNetwork = null
          }
      )
  }
  ```

- **문제**: `onWifiConnectDismiss`는 `SettingsScreen`에서 `WifiConnectDialog`의 onDismiss에 직접 연결되지 않는다.
  `WifiConnectDialog`의 onDismiss는 로컬 상태(`showConnectDialog`, `selectedNetwork`)만 초기화하며, `settingsViewModel.resetWifiConnectPhase()`는 호출되지 않는다.
  따라서 `wifiConnectPhase`가 `Connected`나 `Failed` 상태로 남아있을 경우, 사용자가 다이얼로그를 닫아도 `WifiConnectProgress` 카드가 화면에 계속 표시된다.

- **제안**: `WifiConnectDialog`의 `onDismiss`에서 `onWifiConnectDismiss`도 함께 호출하도록 수정한다:
  ```kotlin
  onDismiss = {
      showConnectDialog = false
      selectedNetwork = null
      onWifiConnectDismiss()  // 추가 필요
  }
  ```

---

### [MainActivity.kt:60] 블루투스 활성화 상태가 앱 실행 시 1회만 체크됨

- **현재 코드**:
  ```kotlin
  // MainActivity.kt:59-60
  // 블루투스 활성화 상태 설정
  chatViewModel.setBluetoothEnabled(bluetoothAdapter?.isEnabled == true)
  ```

- **문제**: 블루투스 활성화 여부(`isBluetoothEnabled`)가 앱 시작 시 `onCreate`에서 1회만 설정된다.
  앱 실행 중 사용자가 블루투스를 끄거나 켜도 `_isBluetoothEnabled`가 업데이트되지 않으므로
  `DeviceSelectionScreen`의 `BluetoothDisabledMessage` 분기가 실시간으로 작동하지 않는다.

- **제안**: `BroadcastReceiver`로 `BluetoothAdapter.ACTION_STATE_CHANGED`를 수신하여 블루투스 상태 변화를 실시간으로 반영한다:
  ```kotlin
  // MainActivity에 BroadcastReceiver 등록
  val btStateReceiver = object : BroadcastReceiver() {
      override fun onReceive(context: Context, intent: Intent) {
          val state = intent.getIntExtra(BluetoothAdapter.EXTRA_STATE, BluetoothAdapter.ERROR)
          chatViewModel.setBluetoothEnabled(state == BluetoothAdapter.STATE_ON)
      }
  }
  registerReceiver(btStateReceiver, IntentFilter(BluetoothAdapter.ACTION_STATE_CHANGED))
  ```
  `onDestroy`에서 `unregisterReceiver(btStateReceiver)` 처리도 필요하다.

---

### [ChatBubble.kt:88~96] emotionToEmoji의 기본값이 항상 neutral 이모지

- **현재 코드**:
  ```kotlin
  // ChatBubble.kt:88-96
  fun emotionToEmoji(emotion: String): String = when (emotion.lowercase()) {
      "neutral" -> "\uD83D\uDE10"
      "happy"   -> "\uD83D\uDE04"
      "sad"     -> "\uD83D\uDE22"
      "angry"   -> "\uD83D\uDE20"
      "surprised" -> "\uD83D\uDE32"
      "worried" -> "\uD83D\uDE1F"
      else      -> "\uD83D\uDE10"  // 😐 기본값
  }
  ```

- **문제**: 알 수 없는 emotion 값이 들어올 경우 항상 neutral(😐)로 폴백한다. 이 자체는 안전한 처리지만, RPi에서 새로운 emotion 타입이 추가될 경우 앱을 업데이트하기 전까지는 항상 neutral 이모지로 표시되며 디버깅이 어렵다.
  또한 `fun`으로 선언되어 있어 패키지 전역에서 접근 가능하지만, 이 함수가 `ChatBubble` 외부에서 사용되는 곳은 없다.

- **제안**:
  1. `private fun`으로 변경하여 의도치 않은 외부 사용을 방지한다.
  2. 디버그 빌드에서는 `else -> { Log.w("ChatBubble", "Unknown emotion: $emotion"); "\uD83D\uDE10" }` 형태로 미지원 emotion을 로깅한다.

---

### [ConnectionStatus.kt] @Preview 함수 부재

- **현재 코드**: `ConnectionStatus.kt`에는 `@Preview` 함수가 없다.

- **문제**: 경미한 문제이나, `ConnectionStatus`는 앱의 채팅 화면 상단에 항상 표시되는 핵심 컴포넌트임에도 불구하고 Preview를 통한 빠른 UI 확인이 불가능하다.

- **제안**: 각 ConnectionState(DISCONNECTED, CONNECTING, CONNECTED, ERROR) 상태에 대한 `@Preview` 함수를 추가하여 UI 확인 용이성을 높인다.

---

## 결론

### 실제 실행에 영향을 주는 버그 (높은 우선순위)

| 번호 | 파일 | 문제 | 심각도 |
|------|------|------|--------|
| 1 | NavGraph.kt:82 / SettingsScreen.kt:444 | WifiConnectDialog 닫힐 때 onWifiConnectDismiss가 호출되지 않아 WifiConnectProgress 카드가 계속 표시됨 | **높음** |
| 2 | MainActivity.kt:60 | 블루투스 활성화 상태가 앱 시작 시 1회만 체크되어 실시간 반영 불가 | **높음** |
| 3 | DeviceSelectionScreen.kt:64~67 | Composable 본문에서 직접 onConnected() 호출 (Compose 부수효과 위반, recomposition 안전성 문제) | **중간** |

### 기능 누락 (중간 우선순위)

| 번호 | 파일 | 문제 | 심각도 |
|------|------|------|--------|
| 4 | DeviceSelectionScreen.kt / ChatViewModel.kt | "새로고침" 버튼이 BT Discovery가 아닌 bonded 목록 재로드만 수행 | **중간** |
| 5 | DeviceSelectionScreen.kt:96~98 | 스캔 기능 없이 "페어링 먼저 하세요" 안내만 표시, 사용자 혼동 가능성 | **중간** |

### 코드 품질 문제 (낮은 우선순위)

| 번호 | 파일 | 문제 | 심각도 |
|------|------|------|--------|
| 6 | ChatScreen.kt:45, 152 / ChatViewModel.kt:28 | MAX_MESSAGE_LENGTH 중복 선언 및 3600 매직 넘버 | **낮음** |
| 7 | ChatScreen.kt:216~220 / WifiComponents.kt:282~283,351 등 | 하드코딩된 Color 값 (Material Theme 미사용) | **낮음** |
| 8 | SettingsScreen.kt:71~73 | Wi-Fi 콜백의 빈 람다 기본값으로 인한 Silent Failure 위험 | **낮음** |
| 9 | WifiComponents.kt:191,263,305~306 | onClick={} 인 SuggestionChip (클릭 불가 UI 요소의 클릭 가능 컴포넌트 사용) | **낮음** |
| 10 | NavGraph.kt:63~66 / SettingsScreen.kt | StateFlow vs 수집된 값 혼용으로 인한 비일관적 파라미터 패턴 | **낮음** |
| 11 | ChatBubble.kt:88~96 | emotionToEmoji가 public fun으로 불필요하게 노출됨 | **낮음** |
| 12 | WifiComponents.kt:397~409 | Preview 더미 데이터가 프로덕션 파일에 포함 (실행에는 영향 없음, private val) | **정보** |

### Mock/Stub/Dummy 데이터 실제 사용 여부 판정

**WifiComponents.kt의 Preview 데이터(`previewInfoConnected`, `previewInfoDisconnected`, `previewNetworks`)는 모두 `private val`로 선언되어 있으며, `@Preview` 전용 함수에서만 사용된다. 실제 실행 코드에서는 이 더미 데이터를 참조하지 않는다.** 따라서 Mock 데이터가 실제 실행에 혼용되는 케이스는 발견되지 않았다.

단, **"새로고침" 버튼이 Discovery가 아닌 bonded 목록 재로드를 수행하는 것**은 UI가 암시하는 동작(주변 기기 검색)과 실제 동작(페어링된 목록 재로드)이 다르다는 점에서 기능적 stub으로 볼 수 있다.
