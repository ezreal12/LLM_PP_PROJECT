# 블루투스 레이어 Mock/Stub 데이터 분석

## 분석 파일 목록

| 파일 | 경로 | 분석 결과 |
|------|------|---------|
| `BluetoothRepository.kt` | `app/src/main/java/com/emotionalchat/bluetooth/` | 조건부 테스트 fallback 존재 |
| `BluetoothConnectionManager.kt` | `app/src/main/java/com/emotionalchat/bluetooth/` | `bondedDevices` 전용, 스캔 없음 |
| `BluetoothService.kt` | `app/src/main/java/com/emotionalchat/bluetooth/` | 직접 스트림 setStreams() fallback 존재 |
| `IBluetoothRepository.kt` | `app/src/main/java/com/emotionalchat/bluetooth/` | 문제 없음 (순수 인터페이스) |
| `MessageProtocol.kt` | `app/src/main/java/com/emotionalchat/bluetooth/` | 문제 없음 (실제 JSON 직렬화/역직렬화) |

추가 분석 파일:

| 파일 | 경로 | 분석 결과 |
|------|------|---------|
| `MockBluetoothRepository.kt` | `app/src/test/java/com/emotionalchat/bluetooth/` | 더미 MAC 주소, 하드코딩 값 다수 존재 |
| `BluetoothRepositoryTest.kt` | `app/src/test/java/com/emotionalchat/bluetooth/` | 더미 MAC 주소, 가짜 연결 주소 사용 |
| `BluetoothConnectionManagerTest.kt` | `app/src/test/java/com/emotionalchat/bluetooth/` | adapter=null 기반 테스트 |

---

## 발견된 문제 목록

### [BluetoothConnectionManager.kt:49-61] bondedDevices 전용 사용 (startDiscovery 없음)

- **현재 코드**:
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
- **문제**: `getPairedDevices()`는 `adapter.bondedDevices`(기기에 이미 페어링된 장치 목록)만 반환하며, `startDiscovery()`를 통한 실제 블루투스 스캔은 전혀 수행하지 않는다. 페어링되지 않은 새 장치를 발견할 수 없다.
- **제안**: 새 장치 검색이 필요한 경우 `adapter.startDiscovery()`와 `BroadcastReceiver`(`ACTION_FOUND`)를 조합한 실제 스캔 로직을 추가해야 한다. 단, 현재 앱의 사용 시나리오가 "이미 페어링된 RPi에 연결"하는 구조라면 `bondedDevices`만으로도 충분하므로, 비즈니스 요구사항 확인 후 결정 필요.

---

### [BluetoothRepository.kt:40] isTestMode 파라미터 - 프로덕션 코드에 테스트 분기 존재

- **현재 코드**:
```kotlin
class BluetoothRepository(
    private val service: BluetoothService,
    private val scope: CoroutineScope = CoroutineScope(Dispatchers.IO + SupervisorJob()),
    private val connectionManager: BluetoothConnectionManager? = null,
    private val isTestMode: Boolean = false,    // ← 테스트 전용 파라미터
    private val ioDispatcher: kotlinx.coroutines.CoroutineDispatcher = Dispatchers.IO
) : IBluetoothRepository {
```
- **문제**: 프로덕션 소스 코드에 `isTestMode: Boolean` 파라미터가 존재한다. 이 플래그가 `true`이면 `ConnectionManager` 없이도 상태만 전환하는 가짜 연결 동작을 허용한다. 프로덕션 클래스에 테스트 분기가 포함되는 것은 안티패턴이다.
- **제안**: `isTestMode` 파라미터를 제거하고, 테스트 환경에서는 `IBluetoothRepository`의 Mock 구현체(`MockBluetoothRepository`)를 DI(의존성 주입)로 교체하여 사용하도록 리팩터링한다.

---

### [BluetoothRepository.kt:92-101] 테스트 환경 fallback 코드 - 가짜 연결 상태 전환

- **현재 코드** (`onReconnectAttempt` 콜백 내):
```kotlin
} else if (addr != null && isTestMode) {
    // 테스트 모드에서만 fallback 허용
    try {
        service.updateConnectionState(ConnectionState.CONNECTING)
        service.updateConnectionState(ConnectionState.CONNECTED)
        Result.success(Unit)
    } catch (e: Exception) {
        Result.failure(e)
    }
```
- **문제**: `isTestMode=true`일 때 실제 블루투스 소켓 연결 없이 상태만 `CONNECTED`로 변경한다. 실제 네트워크 통신 없이 연결 성공을 시뮬레이션하는 가짜 로직이다.
- **제안**: 프로덕션 코드에서 제거하고, 테스트 시에는 `MockBluetoothRepository`를 사용하도록 전환한다.

---

### [BluetoothRepository.kt:227-240] connect()의 fallback 경로 - 상태 전환만 하는 가짜 연결

- **현재 코드**:
```kotlin
} else {
    // fallback (테스트 환경에서만 허용)
    Log.w(TAG, "ConnectionManager 없음 - 테스트 환경 fallback")
    try {
        service.updateConnectionState(ConnectionState.CONNECTING)
        service.updateConnectionState(ConnectionState.CONNECTED)
        reconnectionManager.onConnected()
        Result.success(Unit)
    } catch (e: Exception) {
        Log.e(TAG, "테스트 환경 연결 실패: ${e.message}", e)
        service.updateConnectionState(ConnectionState.ERROR)
        Result.failure(e)
    }
}
```
- **문제**: `connectionManager == null`인 경우 실제 소켓 연결 없이 상태만 `CONNECTED`로 전환하고 `Result.success(Unit)`을 반환한다. 이는 실제 블루투스 연결이 일어나지 않았음에도 연결이 된 것처럼 행동하는 stub 구현이다.
- **제안**: 이 fallback 경로를 프로덕션에서 제거하고, `connectionManager == null`이면 즉시 `Result.failure()`를 반환하도록 변경한다. 또는 `isTestMode` 파라미터와 함께 제거하여 테스트는 `MockBluetoothRepository`로 대체한다.

---

### [BluetoothService.kt:87-98] setStreams() - 직접 스트림 주입 fallback

- **현재 코드**:
```kotlin
private var directOutputStream: OutputStream? = null
private var directInputStream: InputStream? = null

/**
 * I/O 스트림을 설정한다. 외부에서 BluetoothSocket 연결 후 스트림을 전달한다.
 * 하위 호환성을 위해 유지 (테스트 및 직접 스트림 설정 시 사용).
 */
fun setStreams(input: InputStream, output: OutputStream) {
    Log.d(TAG, "I/O 스트림 직접 설정")
    directInputStream = input
    directOutputStream = output
    updateConnectionState(ConnectionState.CONNECTED)
}
```
- **문제**: `setStreams()`는 외부에서 임의의 스트림을 직접 주입하고 상태를 `CONNECTED`로 강제 전환한다. 이 메서드는 주석에도 "테스트 및 직접 스트림 설정 시 사용"으로 명시되어 있으며, 실제로는 테스트 코드(`BluetoothRepositoryTest.setUp()`)에서만 사용된다. 프로덕션 클래스에 테스트 전용 로직이 포함되어 있다.
- **제안**: `setStreams()`를 `BluetoothService`에서 제거하거나, 프로덕션 경로에서는 호출하지 않도록 가시성을 `@VisibleForTesting`으로 명시적으로 제한한다.

---

### [MockBluetoothRepository.kt:63] getPairedDevices에 더미 MAC 주소 하드코딩

- **현재 코드**:
```kotlin
override suspend fun getPairedDevices(): List<BluetoothDeviceInfo> =
    listOf(BluetoothDeviceInfo("EmotionalChat", "AA:BB:CC:DD:EE:FF"))
```
- **문제**: `AA:BB:CC:DD:EE:FF`는 명백한 더미 MAC 주소다. 이 Mock 구현은 테스트 코드에 위치하므로 프로덕션 문제는 아니지만, 이 Mock이 UI 팀에게 제공되어 해당 MAC 주소로 연결 시도하는 코드가 프로덕션에 유입될 경우 버그가 된다.
- **제안**: 테스트 파일 내에서만 사용되므로 즉각적인 프로덕션 문제는 없으나, 문서화를 통해 이 값이 테스트 전용임을 명확히 표시한다. UI 팀에게 실기기 테스트 시에는 실제 MAC 주소를 사용해야 함을 공지한다.

---

### [MockBluetoothRepository.kt:127-163] 하드코딩된 더미 Wi-Fi 정보

- **현재 코드**:
```kotlin
fun simulateWifiDeviceInfo(
    wifiConnected: Boolean = true,
    ssid: String = "TestNetwork",
    ip: String = "192.168.1.100",
    signal: Int = -52,
    security: String = "WPA2",
    frequency: String = "5GHz",
    hostname: String = "emotionalchat",
    mac: String = "B8:27:EB:00:00:00"
) { ... }

fun simulateWifiDeviceInfoDisconnected() {
    wifiDeviceInfo.value = IncomingMessage.WifiDeviceInfo(
        ...
        mac = "B8:27:EB:00:00:00"
    )
}
```
- **문제**: `"TestNetwork"`, `"192.168.1.100"`, `"B8:27:EB:00:00:00"` 등의 값이 기본 파라미터로 하드코딩되어 있다. `B8:27:EB:xx:xx:xx`는 Raspberry Pi Foundation의 실제 MAC 주소 OUI로, RPi를 흉내내는 더미 주소다. 이 값들은 테스트 코드에만 존재하므로 프로덕션 영향은 없다.
- **제안**: 테스트 전용이므로 프로덕션 영향은 없다. 단, Mock 클래스의 기본값이 실제 네트워크 환경의 값처럼 보이는 것이 테스트 신뢰성을 오해하게 할 수 있으므로, 값 이름을 명확히 구분하는 것이 좋다(예: `"MOCK_NETWORK"`, `"0.0.0.0"`).

---

### [BluetoothRepositoryTest.kt:73, 86, 451, 452, 707, 726] 더미 MAC 주소 반복 사용

- **현재 코드** (여러 곳에서):
```kotlin
val result = repository.connect("AA:BB:CC:DD:EE:FF")
repository.connect("AA:BB:CC:DD:EE:FF")
```
- **문제**: `"AA:BB:CC:DD:EE:FF"`라는 더미 MAC 주소가 테스트 전반에 걸쳐 반복 사용된다. 이는 테스트 코드이므로 프로덕션 문제는 아니나, 상수로 정의하지 않아 값의 의미가 불명확하다.
- **제안**: 테스트 코드 내에 `companion object { const val TEST_MAC_ADDRESS = "AA:BB:CC:DD:EE:FF" }`를 정의하고 참조하도록 리팩터링한다.

---

### [BluetoothConnectionManager.kt:90] connect()에서 cancelDiscovery() 호출

- **현재 코드**:
```kotlin
// 검색 중지 (연결 성능 향상)
try {
    adapter.cancelDiscovery()
    Log.d(TAG, "블루투스 검색 중지 완료")
} catch (e: SecurityException) {
    Log.w(TAG, "블루투스 검색 중지 실패 (권한): ${e.message}")
}
```
- **문제**: 연결 전 `cancelDiscovery()`를 호출하는 것은 올바른 패턴이다. 그러나 `startDiscovery()`가 코드베이스 어디에도 존재하지 않는데 `cancelDiscovery()`를 호출하는 것은 불필요한 코드다. 진행 중인 스캔이 없으면 `cancelDiscovery()`는 아무 효과가 없다.
- **제안**: 향후 스캔 기능 추가 시를 대비해 현재 코드를 유지하거나, 스캔이 명백히 구현되지 않을 경우 제거한다. 이 코드 자체가 Mock/더미 데이터 문제는 아니지만, 구현되지 않은 스캔 기능의 흔적이다.

---

## 요약 테이블

| 파일 | 라인 | 문제 유형 | 심각도 | 프로덕션 영향 |
|------|------|---------|--------|-------------|
| `BluetoothConnectionManager.kt` | 49-61 | 실제 스캔 없음 (`bondedDevices`만 사용) | 중간 | 있음 (새 장치 발견 불가) |
| `BluetoothRepository.kt` | 40 | 프로덕션 코드에 `isTestMode` 파라미터 | 낮음 | 간접적 |
| `BluetoothRepository.kt` | 92-101 | 재연결 시 가짜 상태 전환 (isTestMode fallback) | 중간 | 있음 (테스트 모드로 배포 시) |
| `BluetoothRepository.kt` | 227-240 | `connect()`의 가짜 연결 fallback | 중간 | 있음 (connectionManager=null로 배포 시) |
| `BluetoothService.kt` | 87-98 | `setStreams()` 테스트 전용 메서드 프로덕션 포함 | 낮음 | 간접적 |
| `MockBluetoothRepository.kt` | 63 | 더미 MAC 주소 `AA:BB:CC:DD:EE:FF` | 낮음 | 없음 (테스트 전용) |
| `MockBluetoothRepository.kt` | 127-163 | 하드코딩된 가짜 Wi-Fi 정보 | 낮음 | 없음 (테스트 전용) |
| `BluetoothRepositoryTest.kt` | 여러 곳 | 더미 MAC 주소 반복 사용 | 낮음 | 없음 (테스트 전용) |
| `BluetoothConnectionManager.kt` | 90 | `cancelDiscovery()` (스캔 미구현 상태) | 낮음 | 없음 (무해) |

---

## 결론

### 주요 발견 사항

1. **실제 블루투스 스캔 기능 없음**: `BluetoothConnectionManager.getPairedDevices()`는 `adapter.bondedDevices`(이미 페어링된 장치 목록)만 반환하며, `startDiscovery()`를 이용한 실시간 스캔은 구현되어 있지 않다. `startDiscovery()` API는 코드베이스 전체에서 사용되지 않는다. 현재 앱의 사용 시나리오(미리 페어링된 RPi와 연결)에서는 문제가 없지만, 새 장치 발견 기능이 필요하다면 추가 구현이 필요하다.

2. **프로덕션 코드의 테스트 분기**: `BluetoothRepository`에 `isTestMode` 파라미터와 `connectionManager == null` fallback 경로가 존재한다. 이는 실제 블루투스 연결 없이 상태만 `CONNECTED`로 전환하는 stub 동작을 유발한다. `isTestMode=false`이고 실제 `BluetoothConnectionManager`가 주입되는 프로덕션 환경에서는 이 경로가 실행되지 않지만, 프로덕션 코드에 테스트 로직이 포함된 것은 안티패턴이다.

3. **테스트 Mock의 더미 데이터는 정상 범위**: `MockBluetoothRepository.kt`와 `BluetoothRepositoryTest.kt`의 더미 MAC 주소, 가짜 Wi-Fi 데이터는 테스트 전용 파일에 위치하며 프로덕션 코드에 영향을 주지 않는다.

4. **`MessageProtocol.kt`은 완전히 실제 구현**: JSON 직렬화/역직렬화 로직에 Mock/더미 데이터가 전혀 없으며, 실제 프로토콜을 정확히 구현하고 있다.

### 권고 사항

- **단기**: `isTestMode` 파라미터와 `connectionManager == null` fallback을 프로덕션 코드에서 제거하고, 테스트는 `MockBluetoothRepository` DI 방식으로 전환한다.
- **중기**: 새 블루투스 장치 검색이 필요한 경우 `startDiscovery()` + `BroadcastReceiver` 기반 스캔 로직을 `BluetoothConnectionManager`에 추가한다.
- **유지**: `MockBluetoothRepository`의 더미 데이터는 테스트 목적에 맞게 유지하되, 문서화를 강화하여 UI 팀이 프로덕션 연결 시 실제 값을 사용해야 함을 명확히 한다.
