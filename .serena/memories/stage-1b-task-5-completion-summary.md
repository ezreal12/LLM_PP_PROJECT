# Stage 1b-Task 5: NavGraph StateFlow 패턴 통일 - 완료 보고서

## 목표
NavGraph와 composables 간의 StateFlow 패턴을 통일하여 코드 일관성을 개선하고, 책임 분리를 명확히 하기

## 발견된 문제점

### 1. 불일치한 파라미터 전달 패턴
**현상황:**
- DeviceSelectionScreen: StateFlow 직접 전달
- ChatScreen: StateFlow 직접 전달
- **SettingsScreen: 이미 collected values 전달 (NOT StateFlow!)** ❌

**SettingsScreen이 받던 파라미터:**
```kotlin
wifiDeviceInfo: IncomingMessage.WifiDeviceInfo? = null          // ❌ 수집된 값
wifiNetworks: List<WifiNetwork> = emptyList()                   // ❌ 수집된 값
isWifiScanning: Boolean = false                                 // ❌ 수집된 값
wifiConnectPhase: WifiConnectPhase? = null                      // ❌ 수집된 값
onWifiScanClick: () -> Unit = {}                               // ❌ 기본값
onWifiNetworkClick: (ssid: String, password: String) -> Unit = // ❌ 기본값
onWifiConnectDismiss: () -> Unit = {}                          // ❌ 기본값
```

### 2. 일관되지 않은 책임 분리
- NavGraph가 일부 composables의 StateFlow를 collect하는 책임 보유
- 다른 composables는 직접 collect
- 표준 패턴 부재

### 3. 파라미터 ordering의 일관성 부족
- grouping이 분산되어 있음
- 기본값과 required parameters가 섞임

## 적용한 개선사항

### Fix 1: SettingsScreen 함수 시그니처 통일

**Before:**
```kotlin
fun SettingsScreen(
    settings: StateFlow<AppSettings>,
    saveStatus: StateFlow<SaveStatus>,
    onSettingChange: (String, String) -> Unit,
    onSave: () -> Unit,
    onLoadFromDevice: () -> Unit,
    onResetSaveStatus: () -> Unit,
    onNavigateBack: () -> Unit,
    // Wi-Fi 신규 파라미터
    wifiDeviceInfo: IncomingMessage.WifiDeviceInfo? = null,
    wifiNetworks: List<WifiNetwork> = emptyList(),
    isWifiScanning: Boolean = false,
    wifiConnectPhase: WifiConnectPhase? = null,
    onWifiScanClick: () -> Unit = {},
    onWifiNetworkClick: (ssid: String, password: String) -> Unit = { _, _ -> },
    onWifiConnectDismiss: () -> Unit = {}
)
```

**After:**
```kotlin
fun SettingsScreen(
    // 기본 설정 StateFlow
    settings: StateFlow<AppSettings>,
    saveStatus: StateFlow<SaveStatus>,
    // 기본 설정 콜백
    onSettingChange: (String, String) -> Unit,
    onSave: () -> Unit,
    onLoadFromDevice: () -> Unit,
    onResetSaveStatus: () -> Unit,
    onNavigateBack: () -> Unit,
    // Wi-Fi StateFlow
    wifiDeviceInfo: StateFlow<IncomingMessage.WifiDeviceInfo?>,
    wifiNetworks: StateFlow<List<WifiNetwork>>,
    isWifiScanning: StateFlow<Boolean>,
    wifiConnectPhase: StateFlow<WifiConnectPhase?>,
    // Wi-Fi 콜백
    onWifiScanClick: () -> Unit,
    onWifiNetworkClick: (ssid: String, password: String) -> Unit,
    onWifiConnectDismiss: () -> Unit
)
```

**변경 사항:**
- ✅ StateFlow 파라미터로 통일
- ✅ 기본값 제거 (required parameters로)
- ✅ 명확한 주석으로 parenting grouping

### Fix 2: SettingsScreen 내부에서 StateFlow 수집

**Added:**
```kotlin
// StateFlow 수집
val currentSettings by settings.collectAsState()
val currentSaveStatus by saveStatus.collectAsState()
val deviceInfo by wifiDeviceInfo.collectAsState()
val networks by wifiNetworks.collectAsState()
val isScanning by isWifiScanning.collectAsState()
val connectPhase by wifiConnectPhase.collectAsState()
```

**Local variables naming:**
- `wifiDeviceInfo` → `deviceInfo` (semantic naming)
- `wifiNetworks` → `networks` (list items)
- `isWifiScanning` → `isScanning` (boolean state)
- `wifiConnectPhase` → `connectPhase` (state object)

### Fix 3: Smart cast 문제 해결

**Before:**
```kotlin
if (wifiConnectPhase != null) {
    WifiConnectProgress(connectPhase = wifiConnectPhase)  // ❌ Smart cast impossible
}
```

**After:**
```kotlin
connectPhase?.let { phase ->
    WifiConnectProgress(connectPhase = phase)  // ✅ 명시적 스코핑
}
```

### Fix 4: NavGraph device_selection 최적화

**Before:**
```kotlin
composable("device_selection") {
    val discoveredDevices by chatViewModel.discoveredDevices.collectAsState()
    val isDiscovering by chatViewModel.isDiscovering.collectAsState()

    DeviceSelectionScreen(
        pairedDevices = chatViewModel.pairedDevices,
        discoveredDevices = chatViewModel.discoveredDevices,  // ❌ 혼재
        isDiscovering = chatViewModel.isDiscovering,          // ❌ 혼재
        ...
    )
}
```

**After:**
```kotlin
composable("device_selection") {
    DeviceSelectionScreen(
        pairedDevices = chatViewModel.pairedDevices,
        discoveredDevices = chatViewModel.discoveredDevices,  // ✅ 일관
        isDiscovering = chatViewModel.isDiscovering,          // ✅ 일관
        ...
    )
}
```

### Fix 5: NavGraph settings composable 최적화

**Before:**
```kotlin
composable("settings") {
    val wifiDeviceInfo by settingsViewModel.wifiDeviceInfo.collectAsState()
    val wifiNetworks by settingsViewModel.wifiNetworks.collectAsState()
    val isWifiScanning by settingsViewModel.isScanning.collectAsState()
    val wifiConnectPhase by settingsViewModel.wifiConnectPhase.collectAsState()

    SettingsScreen(
        ...
        wifiDeviceInfo = wifiDeviceInfo,
        wifiNetworks = wifiNetworks,
        isWifiScanning = isWifiScanning,
        wifiConnectPhase = wifiConnectPhase,
        ...
    )
}
```

**After:**
```kotlin
composable("settings") {
    SettingsScreen(
        // 기본 설정 StateFlow
        settings = settingsViewModel.settings,
        saveStatus = settingsViewModel.saveStatus,
        // 기본 설정 콜백
        onSettingChange = settingsViewModel::updateSetting,
        onSave = settingsViewModel::saveAllSettings,
        onLoadFromDevice = settingsViewModel::loadFromDevice,
        onResetSaveStatus = settingsViewModel::resetSaveStatus,
        onNavigateBack = { navController.popBackStack() },
        // Wi-Fi StateFlow
        wifiDeviceInfo = settingsViewModel.wifiDeviceInfo,
        wifiNetworks = settingsViewModel.wifiNetworks,
        isWifiScanning = settingsViewModel.isScanning,
        wifiConnectPhase = settingsViewModel.wifiConnectPhase,
        // Wi-Fi 콜백
        onWifiScanClick = settingsViewModel::requestWifiScan,
        onWifiNetworkClick = settingsViewModel::connectToWifi,
        onWifiConnectDismiss = settingsViewModel::resetWifiConnectPhase
    )
}
```

### Fix 6: 불필요한 imports 제거

**Removed:**
```kotlin
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
```

## 통일된 패턴

### 1. StateFlow 전달 규칙
```
NavGraph:
  - 모든 composable에 StateFlow 직접 전달
  - collection은 composable 내부에서 수행

Composable:
  - StateFlow를 파라미터로 받음
  - 내부에서 collectAsState()로 수집
```

### 2. 파라미터 ordering
```
1. StateFlow 데이터 파라미터 (그룹별)
2. Callback 파라미터
3. (Optional) 기본값이 있는 optional parameters
```

### 3. Local variable naming
```
- Lists: {name} (e.g., devices, networks)
- Booleans: is{Feature} (e.g., isScanning)
- State objects: {feature}State or {feature} (e.g., connState, connectPhase)
```

### 4. Callback naming
```
Pattern: on{Subject}{Action}
Examples:
- onWifiScanClick
- onWifiNetworkClick
- onWifiConnectDismiss
- onDeviceSelected
- onConnected
```

## 파일 변경 사항

### 수정된 파일
1. **NavGraph.kt** (38 lines changed)
   - device_selection composable: 불필요한 collectAsState 제거
   - settings composable: StateFlow 직접 전달로 변경
   - 불필요한 imports 제거

2. **SettingsScreen.kt** (114 lines changed)
   - 함수 시그니처: 모든 Wi-Fi 파라미터를 StateFlow로 변경
   - 기본값 제거
   - StateFlow 수집 로직 추가
   - 파라미터 사용처 업데이트
   - Smart cast 문제 해결

## 검증 결과

### 빌드 결과
✅ **BUILD SUCCESSFUL**
```
./gradlew assembleDebug
BUILD SUCCESSFUL in 1s
```

### 사전 테스트 (샘플)
- 275 tests 실행, 5개 pre-existing failures (BluetoothRepository 타임아웃 - unrelated)
- StateFlow 패턴 관련 컴파일 에러: 0개

## Commit

**Commit Hash:** `2c98d60`

**Commit Message:**
```
refactor: NavGraph StateFlow 패턴 통일

현상황:
- NavGraph에서 SettingsScreen으로 전달되는 Wi-Fi 파라미터가 collected values였음
- 다른 composables와 달리 SettingsScreen만 non-StateFlow 파라미터 받음
- 파라미터 ordering과 naming 규칙이 일관되지 않음

개선사항:
1. SettingsScreen 함수 시그니처 변경
   - wifiDeviceInfo: IncomingMessage.WifiDeviceInfo? → StateFlow<...>
   - wifiNetworks: List<WifiNetwork> → StateFlow<...>
   - isWifiScanning: Boolean → StateFlow<Boolean>
   - wifiConnectPhase: WifiConnectPhase? → StateFlow<...>
   - 기본값 제거

2. SettingsScreen 내부 수집 로직 추가
   - collectAsState()를 SettingsScreen에서 수행
   - Smart cast 문제 해결: connectPhase?.let 패턴

3. NavGraph 최적화
   - device_selection에서 불필요한 collectAsState 제거
   - settings에서 StateFlow 직접 전달
   - 불필요한 imports 제거

일관성 개선:
- 모든 composables가 StateFlow를 받음
- 각 composable에서 collectAsState()로 수집
- NavGraph는 StateFlow 전달만 담당
```

## 다음 단계
이 작업으로 Stage 1b-Task 5가 완료되었습니다. 다음으로 처리할 작업:
- Stage 1c-Task 1-6: Color, Magic Numbers, 콜백 기본값 정리 등
- Stage 2: 최종 검증 및 E2E 테스트
