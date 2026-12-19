# Android 코드 변경 내역 상세

> **이번 작업(2026-03-05)에서 수정된 Android 파일 목록과 변경 이유**

---

## 변경 파일 목록

| 파일 | 커밋 | 변경 유형 |
|------|------|----------|
| `bluetooth/BluetoothService.kt` | `3a1d432` | 상수 변경 |
| `bluetooth/BluetoothRepository.kt` | `3a1d432` | 버퍼 크기 변경 |
| `viewmodel/SettingsViewModel.kt` | `3e49b4a` | 기능 추가 |
| `test/.../BluetoothServiceTest.kt` | `3307bca` | 테스트 수정 |
| `test/.../BluetoothRepositoryTest.kt` | `3307bca` | 테스트 수정 |
| `test/.../MockBluetoothRepository.kt` | `3307bca` | Mock 보완 |
| `test/.../SettingsViewModelTest.kt` | `3307bca` | 테스트 수정 |
| `test/.../E2EResilienceTest.kt` | `3307bca` | 테스트 재작성 |

---

## 1. BluetoothService.kt

**경로**: `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothService.kt`

### 변경 내용

```kotlin
// 변경 전 (line 27)
const val MAX_MESSAGE_SIZE = 4096

// 변경 후
const val MAX_MESSAGE_SIZE = 32768
```

### 이유

계약서 v2.0에서 최대 메시지 크기를 32KB(32768 bytes)로 상향. 한글 4000자는 UTF-8로 최대 12KB이므로 기존 4KB 제한으로는 수용 불가. `sendData()`에서 이 상수로 크기 검증을 하므로 반드시 일치해야 함.

### 영향 범위

`sendData()` 내부의 크기 검증 로직:
```kotlin
if (bytes.size > MAX_MESSAGE_SIZE) {
    throw IllegalArgumentException("메시지 크기 초과: ${bytes.size} > $MAX_MESSAGE_SIZE")
}
```
이 상수만 바꾸면 됨. 로직 변경 없음.

---

## 2. BluetoothRepository.kt

**경로**: `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt`

### 변경 내용

```kotlin
// startReceiveLoop() 내부 (line 333)

// 변경 전
val buffer = ByteArray(4096)

// 변경 후
val buffer = ByteArray(32768)
```

### 이유

recv 루프에서 소켓에서 읽는 버퍼가 4096 bytes면 한 번의 `read()`로 전체 메시지를 받지 못할 수 있음. 32768로 확대하여 32KB 메시지를 단일 read로 처리 가능.

> **주의**: `MessageParser`가 스트림 기반 누적 버퍼를 사용하므로 버퍼가 작아도 이론상 여러 번에 걸쳐 받을 수 있지만, 실제 블루투스 소켓 환경에서는 단일 read에 전체가 들어오는 경우가 많음. 버퍼를 크게 설정하는 것이 안정적.

---

## 3. SettingsViewModel.kt

**경로**: `android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt`

### 변경 내용 (총 3가지)

#### 3-1. import + companion object 추가

```kotlin
// 추가된 import
import android.util.Log

// 클래스 상단에 추가
companion object {
    private const val TAG = "SettingsVM"
}
```

#### 3-2. init 블록에 setting_ack 구독 추가

```kotlin
init {
    // 기존 코드 유지
    viewModelScope.launch {
        btRepo.settingsResponse.collect { remoteSettings ->
            settingsRepo.applyRemoteSettings(remoteSettings)
        }
    }

    // 새로 추가: setting_ack 수신 시 실패 알림
    viewModelScope.launch {
        btRepo.settingAcks.collect { ack ->
            if (!ack.success) {
                Log.w(TAG, "설정 적용 실패: key=${ack.key}, msg=${ack.message}")
                _saveStatus.value = SaveStatus.ERROR
            }
        }
    }
}
```

**이유**: RPI 서버가 설정을 적용한 후 `setting_ack` 메시지로 성공/실패를 알림. 기존 코드는 이를 완전히 무시했음. 실패 시 UI에 오류를 표시해야 사용자가 인지 가능.

`btRepo.settingAcks`는 `IBluetoothRepository`에 이미 `Flow<SettingAck>`으로 정의되어 있고 `BluetoothRepository`에 구현되어 있음.

#### 3-3. saveAllSettings() 재작성

**기존 문제**:
- WiFi SSID/Password를 `setting` 타입 개별 메시지로 전송 → RPI가 `wifi_config` 타입을 기대하므로 무시됨
- 하나의 설정 전송 실패 시 나머지를 전송하지 않고 중단

**변경 후 로직**:

```kotlin
fun saveAllSettings() {
    viewModelScope.launch {
        _saveStatus.value = SaveStatus.SAVING
        var hasError = false

        val changesToSend = _pendingChanges.toMap()

        // WiFi는 wifi_config 타입으로 별도 전송 (계약서 v2.0 2.2.4절)
        val wifiSsid = changesToSend["wifi_ssid"]
        val wifiPassword = changesToSend["wifi_password"]
        if (wifiSsid != null || wifiPassword != null) {
            try {
                val currentSettings = settings.value
                btRepo.sendWifiConfig(
                    ssid = wifiSsid ?: currentSettings.wifiSsid,
                    password = wifiPassword ?: currentSettings.wifiPassword
                )
            } catch (e: Exception) {
                Log.w(TAG, "WiFi 설정 전송 실패: ${e.message}")
                hasError = true
            }
        }

        // 나머지 설정은 개별 setting 메시지로 전송 (하나 실패해도 나머지 계속)
        val nonWifiChanges = changesToSend.filterKeys {
            it != "wifi_ssid" && it != "wifi_password"
        }
        for ((key, value) in nonWifiChanges) {
            try {
                settingsRepo.saveSetting(key, value)
            } catch (e: Exception) {
                Log.w(TAG, "설정 전송 실패: key=$key, ${e.message}")
                hasError = true
            }
        }

        _pendingChanges.clear()
        _saveStatus.value = if (hasError) SaveStatus.ERROR else SaveStatus.SUCCESS
    }
}
```

### 확인 필요 사항

`currentSettings.wifiSsid`와 `currentSettings.wifiPassword`가 `AppSettings` 데이터 클래스에 존재해야 함.

```kotlin
// AppSettings.kt 확인 필요
data class AppSettings(
    val wifiSsid: String = "",
    val wifiPassword: String = "",
    // ...
)
```

만약 필드명이 다르다면 (`wifi_ssid` 대신 `wifiSsid` 등) 해당 필드명으로 수정 필요.

---

## 4. 테스트 파일 변경 내역

### 4-1. BluetoothServiceTest.kt

```kotlin
// 변경 전
assertEquals(4096, BluetoothService.MAX_MESSAGE_SIZE)

// 변경 후
assertEquals(32768, BluetoothService.MAX_MESSAGE_SIZE)
```

### 4-2. MockBluetoothRepository.kt

```kotlin
// 추가된 항목들
override val pendingMessageCount = MutableStateFlow(0)  // IBluetoothRepository 인터페이스 준수

val sentWifiConfigs = mutableListOf<Pair<String, String>>()  // WiFi 전송 기록

override suspend fun sendWifiConfig(ssid: String, password: String): Result<Unit> {
    sentWifiConfigs.add(ssid to password)  // 기존에는 기록 없이 success만 반환
    return Result.success(Unit)
}
```

### 4-3. SettingsViewModelTest.kt

WiFi 설정이 `sentSettings`가 아닌 `sentWifiConfigs`에 기록되도록 검증 로직 변경:

```kotlin
// 변경 전 (wifi_ssid, wifi_password, openrouter_api_key 모두 sentSettings에 기록)
assertEquals(3, mockBtRepo.sentSettings.size)

// 변경 후
assertEquals(1, mockBtRepo.sentSettings.size)  // openrouter_api_key만
assertTrue(mockBtRepo.sentSettings.contains("openrouter_api_key" to "sk-key"))
assertEquals(1, mockBtRepo.sentWifiConfigs.size)
assertEquals("MyWifi" to "pw123", mockBtRepo.sentWifiConfigs[0])
```

### 4-4. BluetoothRepositoryTest.kt

초기화 타임아웃 관련 테스트 수정:
- 기존: 3초 타임아웃 → `DISCONNECTED` 상태 기대
- 변경: 15초 타임아웃 (`INIT_TIMEOUT_MS = 15000L`) → `errors` Flow에 `INIT_TIMEOUT` 에러 emit 기대

```kotlin
// 변경 후 테스트 패턴
fun `초기화_15초_내_완료_되지_않으면_INIT_TIMEOUT_에러_emit`() = runTest {
    repository.connect("AA:BB:CC:DD:EE:FF")
    repository.errors.test {
        advanceTimeBy(15100)
        val error = awaitItem()
        assertEquals("INIT_TIMEOUT", error.code)
        cancelAndIgnoreRemainingEvents()
    }
}
```

### 4-5. E2EResilienceTest.kt

존재하지 않는 API 호출 전부 제거, 실제 API로 재작성:
- `repository.sendMessage()` → `repository.sendChat()`
- `repository.receivedMessages` → `repository.incomingMessages`
- `pendingQueue.enqueue()` → `pendingQueue.add()`
- `pendingQueue.dequeue()` → `pendingQueue.drainAll()`
- `"메시지 크기 4KB 제한"` → `"메시지 크기 32KB 제한"`

---

## 5. 변경하지 않은 항목 (의도적)

| 항목 | 파일 | 이유 |
|------|------|------|
| `MAX_MESSAGE_LENGTH = 4000` | `ChatViewModel.kt` | 문자 수 제한. 한글 4000자 ≈ 12KB < 32KB이므로 유지 |
| WiFi UI 코드 | `SettingsScreen.kt` | UI 레이아웃은 변경 없음. ViewModel 레이어만 수정 |
| `sendWifiConfig()` 구현 | `BluetoothRepository.kt` | 이미 `wifi_config` 타입으로 올바르게 구현됨 |
| `IBluetoothRepository` 인터페이스 | `IBluetoothRepository.kt` | 변경 불필요 (이미 `sendWifiConfig` 포함) |
