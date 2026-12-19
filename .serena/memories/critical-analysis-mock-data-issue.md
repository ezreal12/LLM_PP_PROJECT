# 긴급 분석: Bluetooth 기기 목록에서 목업 데이터가 여전히 표시되는 근본 원인

## 문제 현상
화면에 MAC 주소가 'A'뿐인 이상한 기기가 여전히 표시됨 (예상: 실제 페어링된 기기 표시)

## 근본 원인 분석

### 1. 목업 데이터의 정확한 위치: MockBluetoothRepository.kt (Line 71)

**파일**: `android/app/src/test/java/com/emotionalchat/bluetooth/MockBluetoothRepository.kt`

```kotlin
override suspend fun getPairedDevices(): List<BluetoothDeviceInfo> =
    listOf(BluetoothDeviceInfo("EmotionalChat", "AA:BB:CC:DD:EE:FF"))
```

**문제**: 이것은 테스트 파일에만 있어야 하는데, 프로덕션 코드가 이것을 참조할 수 있는 경로가 있을 수 있습니다.

### 2. 실제 데이터 흐름 추적 (프로덕션)

#### Step 1: ChatViewModel.pairedDevices 초기화
**파일**: `android/app/src/main/java/com/emotionalchat/viewmodel/ChatViewModel.kt` (Line 45-47)

```kotlin
private val _pairedDevices = MutableStateFlow<List<BluetoothDeviceInfo>>(emptyList())
/** 페어링된 디바이스 목록 */
val pairedDevices: StateFlow<List<BluetoothDeviceInfo>> = _pairedDevices.asStateFlow()
```

**상태**: ✅ **emptyList()로 초기화됨 - 정상**

#### Step 2: 페어링된 기기 로드
**파일**: `android/app/src/main/java/com/emotionalchat/viewmodel/ChatViewModel.kt` (Line 120-125)

```kotlin
/** 페어링된 디바이스 목록을 로드한다. */
fun loadPairedDevices() {
    viewModelScope.launch {
        _pairedDevices.value = btRepo.getPairedDevices()
    }
}
```

**호출 시점**: `MainActivity.kt` (Line 133) - 권한 부여 후
```kotlin
private fun onPermissionsGranted() {
    chatViewModel.loadPairedDevices()  // ← 프로덕션에서 호출됨
}
```

**상태**: ✅ **실제 btRepo.getPairedDevices() 호출 - 정상**

#### Step 3: BluetoothRepository.getPairedDevices()
**파일**: `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt` (Line 201-203)

```kotlin
override suspend fun getPairedDevices(): List<BluetoothDeviceInfo> {
    return connectionManager?.getPairedDevices() ?: emptyList()
}
```

**상태**: ✅ **connectionManager에 위임 - 정상**

#### Step 4: BluetoothConnectionManager.getPairedDevices()
**파일**: `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothConnectionManager.kt` (Line 68-81)

```kotlin
@SuppressLint("MissingPermission")
fun getPairedDevices(): List<BluetoothDeviceInfo> {
    if (adapter == null) return emptyList()
    return try {
        adapter.bondedDevices?.map { device ->
            BluetoothDeviceInfo(
                name = device.name ?: "Unknown",
                address = device.address
            )
        } ?: emptyList()
    } catch (e: SecurityException) {
        Log.e(TAG, "권한 없음: ${e.message}")
        emptyList()
    }
}
```

**상태**: ✅ **실제 adapter.bondedDevices 사용 - 정상**

#### Step 5: DeviceSelectionScreen에서 표시
**파일**: `android/app/src/main/java/com/emotionalchat/ui/screens/DeviceSelectionScreen.kt` (Line 65, 132-137)

```kotlin
val devices by pairedDevices.collectAsState()

// ...

items(devices) { device ->
    DeviceCard(
        device = device,
        onClick = { onDeviceSelected(device.address) }
    )
}
```

**상태**: ✅ **변수 `devices`에서 올바른 데이터 사용 - 정상**

### 3. BluetoothRepository.discoveredDevices (발견된 기기)
**파일**: `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt` (Line 184-186)

```kotlin
override val discoveredDevices: StateFlow<List<BluetoothDeviceInfo>>
    get() = connectionManager?.discoveredDevices
        ?: MutableStateFlow<List<BluetoothDeviceInfo>>(emptyList()).asStateFlow()
```

**상태**: ⚠️ **잠깐! 발견된 기기 초기값이 emptyList - 정상**

### 4. BluetoothConnectionManager.discoveredDevices
**파일**: `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothConnectionManager.kt` (Line 42-44)

```kotlin
private val _discoveredDevices = MutableStateFlow<List<BluetoothDeviceInfo>>(emptyList())
/** Discovery로 발견된 주변 기기 목록 */
val discoveredDevices: StateFlow<List<BluetoothDeviceInfo>> = _discoveredDevices.asStateFlow()
```

**상태**: ✅ **emptyList()로 초기화 - 정상**

## 결론: 목업 데이터가 **프로덕션 코드에서는 사용되지 않음**

프로덕션 코드 (`src/main/java`)의 모든 경로를 추적한 결과:

1. **ChatViewModel._pairedDevices** → emptyList() 초기화 ✅
2. **loadPairedDevices()** → btRepo.getPairedDevices() 호출 ✅
3. **BluetoothRepository** → connectionManager에 위임 ✅
4. **BluetoothConnectionManager** → adapter.bondedDevices 사용 ✅
5. **MockBluetoothRepository** → **테스트 파일에만 존재** (src/test/java) ✅

### 그러면 왜 "A" MAC 주소가 보일까?

**가능한 원인들:**

1. **APK 빌드 문제**: 테스트 코드 포함 빌드 (src/test 포함)
2. **BluetoothConnectionManager가 null인 경우**: 
   - BluetoothRepository.getPairedDevices()에서 `emptyList()` 반환 → UI는 "페어링 기기 없음" 표시
   - 하지만 developedDevices에서는 다른 문제 발생 가능

3. **프로덕션 코드에 숨겨진 하드코딩**:
   - grep 검색: "address = \"A\"" → **결과 없음** ✅
   - 하드코딩된 EmotionalChat → MockBluetoothRepository에만 있음 ✅

4. **앱 캐시/데이터 문제**: 이전 실행에서 저장된 기기 정보

5. **Preview 함수의 목업 데이터**: Compose @Preview 함수에 하드코딩된 데이터?

## 다음 디버깅 단계

1. **Logcat 확인**: BluetoothConnectionManager.getPairedDevices() 호출 여부
2. **APK 검증**: 테스트 코드 포함 여부 확인
3. **Preview 함수 검색**: @Preview에 하드코딩된 기기 데이터
4. **BluetoothConnectionManager 생성 확인**: MainActivity에서 null이 아닌지 확인
5. **실제 bondedDevices 확인**: adb shell로 페어링된 기기 목록 확인

## 우선순위 조사
1. ⭐⭐⭐ Preview 함수에 목업 기기 하드코딩되었는지 확인
2. ⭐⭐⭐ Logcat로 실제 pairedDevices 값 추적
3. ⭐⭐ APK 빌드 설정 검증
