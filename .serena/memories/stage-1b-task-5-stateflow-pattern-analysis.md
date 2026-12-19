# Stage 1b-Task 5: NavGraph StateFlow Pattern Unification Analysis

## Current Inconsistencies Found

### 1. Parameter Passing Pattern (Inconsistent)
- **DeviceSelectionScreen**: Mixes StateFlow and collected values
  - Lines 33-34: Collects some (discoveredDevices, isDiscovering)
  - Lines 37-45: Passes StateFlow directly for pairedDevices, discoveredDevices, isDiscovering, connectionState, isBluetoothEnabled
  
- **ChatScreen**: Passes StateFlow directly
  - Expects composable to collect internally
  
- **SettingsScreen**: Receives already-collected values (Wrong pattern!)
  - Lines 70-73: wifiDeviceInfo, wifiNetworks, isWifiScanning, wifiConnectPhase are NOT StateFlow
  - Lines 75-76: Still collects settings and saveStatus

### 2. Local Variable Naming Conventions

#### DeviceSelectionScreen:
```kotlin
val devices by pairedDevices.collectAsState()
val discovered by discoveredDevices.collectAsState()  // "discoveredDevices" → "discovered"
val isScanning by isDiscovering.collectAsState()      // "isDiscovering" → "isScanning"
val connState by connectionState.collectAsState()     // "connectionState" → "connState"
val btEnabled by isBluetoothEnabled.collectAsState()  // "isBluetoothEnabled" → "btEnabled"
```

#### ChatScreen:
```kotlin
val messageList by messages.collectAsState()
val connState by connectionState.collectAsState()
val devStatus by deviceStatus.collectAsState()
val currentInput by inputText.collectAsState()
```

#### SettingsScreen:
```kotlin
val currentSettings by settings.collectAsState()
val currentSaveStatus by saveStatus.collectAsState()
// Other values are not StateFlow, received as primitives
```

### 3. Callback Naming
- `onDeviceSelected`, `onRefresh`, `onStartScan`, `onStopScan`, `onConnected` (DeviceSelectionScreen)
- `onInputChange`, `onSend`, `onMicToggle`, `onNavigateToSettings` (ChatScreen)
- `onSettingChange`, `onSave`, `onLoadFromDevice`, `onResetSaveStatus`, `onNavigateBack` (SettingsScreen)
- `onWifiScanClick`, `onWifiNetworkClick`, `onWifiConnectDismiss` (SettingsScreen Wi-Fi)

Pattern: `on{Action}` or `on{Subject}{Action}` (e.g., onWifiConnectDismiss = on + WifiConnect + Dismiss)

### 4. Parameter Ordering in NavGraph

**Current order (device_selection):**
1. pairedDevices (StateFlow)
2. discoveredDevices (StateFlow) - NEW
3. isDiscovering (StateFlow) - NEW
4. connectionState (StateFlow)
5. isBluetoothEnabled (StateFlow)
6. onDeviceSelected (callback)
7. onRefresh (callback)
8. onStartScan (callback) - NEW
9. onStopScan (callback) - NEW
10. onConnected (callback)

**Current order (settings):**
1. settings (StateFlow)
2. saveStatus (StateFlow)
3. onSettingChange (callback)
4. onSave (callback)
5. onLoadFromDevice (callback)
6. onResetSaveStatus (callback)
7. onNavigateBack (callback)
8. wifiDeviceInfo (collected value - WRONG!)
9. wifiNetworks (collected value - WRONG!)
10. isWifiScanning (collected value - WRONG!)
11. wifiConnectPhase (collected value - WRONG!)
12. onWifiScanClick (callback)
13. onWifiNetworkClick (callback)
14. onWifiConnectDismiss (callback)

## Unified Naming Scheme

### Rule 1: Always pass StateFlow, collect in composable
- Composables should receive StateFlow parameters
- Composables collect internally using `collectAsState()`
- This separates concerns: NavGraph handles flow logic, Composable handles UI

### Rule 2: StateFlow local variable naming
Pattern: `{semanticName}` or `{adjective}{semanticName}`
- `items` for lists (devices, messages)
- `is{Feature}` for booleans (isScanning)
- `{feature}State` or `{feature}` for state objects (connState)

### Rule 3: Callback naming
Pattern: `on{Subject}{Action}` or `on{Action}`
- Prefer explicit: `onWifiConnectDismiss` over `onDismiss`
- Consistent with Compose conventions

### Rule 4: Parameter ordering
1. StateFlow parameters (data inputs)
2. Callback parameters (event handlers)
3. Optional parameters with defaults (last)

## Changes Required

### Fix 1: NavGraph.kt - Device Selection
- Remove unnecessary collectAsState calls (lines 33-34)
- Pass StateFlow directly to DeviceSelectionScreen ✓ Already correct

### Fix 2: NavGraph.kt - Settings
- Collect wifiDeviceInfo, wifiNetworks, isWifiScanning, wifiConnectPhase in NavGraph
- Pass collected values OR convert to StateFlow in SettingsScreen
- **Decision: Convert SettingsScreen to receive StateFlow (consistent pattern)**

### Fix 3: SettingsScreen function signature
- Change wifiDeviceInfo, wifiNetworks, isWifiScanning, wifiConnectPhase to StateFlow
- Remove default values (they should come from ViewModel)

### Fix 4: Parameter ordering in all composables
- Group StateFlow params together at top
- Callbacks second
- Optionals last
