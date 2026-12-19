# ViewModel/데이터 레이어 Mock/Stub 데이터 분석

## 분석 파일 목록

| 파일 | 경로 | 분석 결과 요약 |
|------|------|--------------|
| `ChatViewModel.kt` | `app/src/main/java/com/emotionalchat/viewmodel/` | 실제 구현 (IBluetoothRepository에 완전 위임) |
| `SettingsViewModel.kt` | `app/src/main/java/com/emotionalchat/viewmodel/` | 실제 구현 (Wi-Fi Flow 실제 연결됨) |
| `BtMessage.kt` (= `OutgoingMessage` / `IncomingMessage`) | `app/src/main/java/com/emotionalchat/data/model/` | 일부 하드코딩 기본값 존재 |
| `AppSettings.kt` | `app/src/main/java/com/emotionalchat/data/model/` | 하드코딩된 기본값 다수 존재 (의도적 설계 vs 실제 문제 혼재) |
| `ChatMessage.kt` | `app/src/main/java/com/emotionalchat/data/model/` | 정상 (하드코딩값 없음) |
| `SettingsRepository.kt` | `app/src/main/java/com/emotionalchat/data/repository/` | 실제 구현 (btRepo를 통한 실제 통신) |
| `BluetoothRepository.kt` | `app/src/main/java/com/emotionalchat/bluetooth/` | 실제 구현 + 테스트 fallback 코드 혼재 |
| `MockBluetoothRepository.kt` | `app/src/test/java/com/emotionalchat/bluetooth/` | 테스트 전용 Mock (하드코딩 더미값 다수) |
| `DeviceStatus.kt` | `app/src/main/java/com/emotionalchat/data/model/` | 하드코딩 기본값 존재 (의도적) |

---

## 발견된 문제 목록

### [MockBluetoothRepository.kt:63] getPairedDevices()에 하드코딩된 더미 디바이스

- **현재 코드**:
  ```kotlin
  override suspend fun getPairedDevices(): List<BluetoothDeviceInfo> =
      listOf(BluetoothDeviceInfo("EmotionalChat", "AA:BB:CC:DD:EE:FF"))
  ```
- **문제**: 테스트용 Mock이지만 실제 존재하지 않는 MAC 주소(`AA:BB:CC:DD:EE:FF`)가 하드코딩되어 있다. 이 값은 프로덕션 코드에서는 사용되지 않지만, UI 팀이 임시로 이 Mock을 프로덕션에서 주입할 경우 가짜 디바이스가 표시된다.
- **제안**: Mock은 테스트 코드이므로 허용 가능하나, 반드시 `src/test/` 디렉토리에만 존재해야 하며 프로덕션 DI 그래프에 절대 주입되지 않도록 주의해야 한다. 현재는 올바르게 `src/test/` 경로에 있으므로 구조 자체는 적합하다.

---

### [MockBluetoothRepository.kt:127~146] simulateWifiDeviceInfo()에 하드코딩된 더미값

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
  )
  ```
- **문제**: `"TestNetwork"`, `"192.168.1.100"`, `"B8:27:EB:00:00:00"` 등 가짜 더미값이 기본 파라미터로 설정되어 있다. 이는 테스트 목적으로는 적합하지만, 테스트 코드에서 이 값들이 실제처럼 사용될 경우 혼동을 줄 수 있다.
- **제안**: 테스트용 더미값임을 명확히 하기 위해 주석이나 `@VisibleForTesting` 어노테이션을 추가하는 것이 좋다. 현재 코드 구조 자체는 테스트 전용이므로 프로덕션 문제는 없다.

---

### [MockBluetoothRepository.kt:175~203] simulateWifiScanResultDefault()에 하드코딩된 더미 네트워크 목록

- **현재 코드**:
  ```kotlin
  suspend fun simulateWifiScanResultDefault() {
      simulateWifiScanResult(
          listOf(
              WifiNetwork(ssid = "HomeNetwork", signal = -45, ...),
              WifiNetwork(ssid = "OfficeWifi", signal = -72, ..., connected = true),
              WifiNetwork(ssid = "OpenHotspot", signal = -65, ...)
          )
      )
  }
  ```
- **문제**: `"HomeNetwork"`, `"OfficeWifi"`, `"OpenHotspot"` 등 완전한 더미 네트워크 목록이다. `connected = true`로 설정된 `"OfficeWifi"`는 실제로 연결된 것처럼 보인다.
- **제안**: 테스트 전용이므로 프로덕션 영향 없음. 단, UI 팀이 이 Mock을 개발 중 화면 프리뷰 용도로 사용한다면 실제 스캔인지 Mock인지 혼동할 수 있다. 함수명에 `Mock` 또는 `Test` 접두어 추가를 권장한다.

---

### [AppSettings.kt:12] llmModel 기본값 하드코딩

- **현재 코드**:
  ```kotlin
  val llmModel: String = "anthropic/claude-3-haiku",
  ```
- **문제**: LLM 모델명이 하드코딩되어 있다. 이 기본값은 RPi에서 실제 설정을 받아오기 전까지 사용된다. 만약 RPi의 실제 모델이 다를 경우, 앱이 잘못된 기본값을 표시한다.
- **제안**: 기본값이 의도적이라면 주석으로 "서버 응답 전 임시 기본값"임을 명시해야 한다. 또는 기본값을 빈 문자열로 두고 UI에서 "로딩 중" 상태로 처리하는 것을 고려할 수 있다. 단, 이는 설계 의사결정 사항이므로 팀 합의가 필요하다.

---

### [AppSettings.kt:15~38] 다수의 하드코딩된 기본값

- **현재 코드**:
  ```kotlin
  val ttsSpeed: Float = 1.0f,
  val ttsPitchShift: Int = 0,
  val silenceTimeout: Int = 60,
  val proactiveTalkEnabled: Boolean = true,
  val llmTemperature: Float = 0.8f,
  val llmMaxTokens: Int = 500,
  val ttsModel: String = "sona_speech_2",
  val ttsDefaultStyle: String = "neutral",
  val sttLanguage: String = "ko",
  val sttVadAggressiveness: Int = 2,
  val sttSilenceThresholdMs: Int = 800,
  val sttMaxRecordingSeconds: Int = 30,
  val proactiveTalkMinDelay: Int = 30,
  val proactiveTalkMaxDelay: Int = 120,
  val contextWindowSize: Int = 20,
  val memoryExtractionInterval: Int = 5,
  val evolutionInterval: Int = 10
  ```
- **문제**: 모든 설정값에 기본값이 하드코딩되어 있다. 이 값들은 RPi에서 실제 `settings_response`를 받기 전까지 사용되므로, 실제 RPi 설정과 다를 수 있다. 특히 `proactiveTalkEnabled = true`는 기능이 자동 활성화되어 예기치 않은 동작을 일으킬 수 있다.
- **제안**:
  1. `loadFromDevice()`가 성공하기 전까지 UI에서 설정값을 편집 불가 상태로 표시하는 것을 고려한다.
  2. 기본값과 실제 디바이스 값이 충돌하는 상황을 방지하기 위해, 앱 시작 시 반드시 `loadFromDevice()` + `settingsResponse` 수신을 기다려야 한다.
  3. `SettingsViewModel.loadFromDevice()` 호출 타이밍을 UI 생명주기에서 명확히 정의해야 한다.

---

### [AppSettings.kt:8~9] API Key 기본값이 빈 문자열

- **현재 코드**:
  ```kotlin
  val openrouterApiKey: String = "",
  val whisperApiKey: String = "",
  val supertoneApiKey: String = "",
  val supertoneVoiceId: String = "",
  ```
- **문제**: API 키 기본값이 빈 문자열이다. 이는 정상적인 설계이지만, RPi로부터 실제 키를 받아오기 전에 앱이 이 빈 값으로 통신을 시도하면 기능이 동작하지 않는다.
- **제안**: UI에서 API 키가 비어있는 경우 경고 표시 또는 기능 비활성화 처리를 명확히 해야 한다. 현재 코드에서 이 처리가 되어있는지 UI 레이어 확인이 필요하다.

---

### [BluetoothRepository.kt:228~240] connectionManager 없을 때 테스트 fallback 코드가 프로덕션 코드에 존재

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
      } catch (e: Exception) { ... }
  }
  ```
- **문제**: `connectionManager`가 null일 때 실제 연결 없이 상태만 `CONNECTED`로 전환하는 코드가 프로덕션 소스에 존재한다. `isTestMode` 체크 없이도 이 경로가 진입 가능하다 (connect() 함수에서는 `isTestMode` 체크 없이 connectionManager null 여부만 확인).
- **제안**: `connect()` 함수의 else 브랜치도 `reconnectionManager`의 콜백처럼 `isTestMode` 조건을 추가해야 한다. 즉:
  ```kotlin
  } else if (!isTestMode) {
      Log.e(TAG, "ConnectionManager가 없고 isTestMode도 false - 연결 불가능")
      Result.failure(IllegalStateException("ConnectionManager 필수"))
  } else {
      // 테스트 환경 fallback
      ...
  }
  ```

---

### [BluetoothRepository.kt:93~101] 재연결 콜백에서 테스트 모드 fallback

- **현재 코드**:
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
  }
  ```
- **문제**: `isTestMode` 플래그가 생성자 파라미터로 존재하며 기본값 `false`이다. 이 플래그는 프로덕션 코드에 테스트 전용 분기를 만든다. 이는 테스트와 프로덕션 로직이 같은 클래스에 혼재하는 나쁜 패턴이다.
- **제안**: `isTestMode` 파라미터와 관련된 모든 분기를 제거하고, 테스트에서는 `BluetoothRepository`를 직접 사용하지 않고 `MockBluetoothRepository`만 사용하도록 리팩토링하는 것을 권장한다.

---

### [DeviceStatus.kt:6~10] 초기 상태 하드코딩

- **현재 코드**:
  ```kotlin
  data class DeviceStatus(
      val state: DeviceState = DeviceState.IDLE,
      val micEnabled: Boolean = false,
      val btConnected: Boolean = false
  )
  ```
- **문제**: 기본값이 `IDLE`, `micEnabled = false`, `btConnected = false`로 하드코딩되어 있다. 실제 RPi 상태를 수신하기 전까지 이 더미 상태가 UI에 표시된다.
- **제안**: 이는 Android 관행상 합리적인 초기값 설정으로 큰 문제는 아니다. 단, UI에서 "연결 전" 상태와 "실제 IDLE 상태"를 구분할 수 없으므로, 필요하다면 `isInitialized: Boolean = false` 같은 플래그를 추가하여 최초 상태 수신 여부를 추적하는 것을 고려할 수 있다.

---

### [BtMessage.kt(IncomingMessage.kt):160~165] JSON 파싱 시 기본값 fallback

- **현재 코드**:
  ```kotlin
  "status" -> Status(
      state = obj["state"]?.jsonPrimitive?.content ?: "",
      mic = obj["mic"]?.jsonPrimitive?.boolean ?: false,
      bt = obj["bt"]?.jsonPrimitive?.boolean ?: false
  )
  "chat_response" -> ChatResponse(
      text = obj["text"]?.jsonPrimitive?.content ?: "",
      emotion = obj["emotion"]?.jsonPrimitive?.content ?: "neutral"
  )
  ```
- **문제**: JSON 필드가 없거나 null일 경우 `?: ""`, `?: false`, `?: "neutral"` 같은 기본값으로 자동 대체된다. `"neutral"`이 하드코딩되어 있어서, RPi가 emotion 필드를 생략한 경우 항상 neutral 감정으로 처리된다.
- **제안**: 파싱 실패 시 예외를 발생시키거나 `null`을 반환하여 `Unknown` 타입으로 처리하는 것이 더 명시적이다. 특히 `mic`, `bt` 필드가 없을 때 `false`로 처리하면 실제 마이크가 켜져 있어도 꺼진 것으로 표시될 수 있다.

---

### [SettingsRepository.kt:17] 초기 설정이 모두 기본값

- **현재 코드**:
  ```kotlin
  private val _settings = MutableStateFlow(AppSettings())
  ```
- **문제**: 앱 시작 시 설정이 `AppSettings()` 기본값으로 초기화된다. 즉, `loadFromDevice()` 또는 `SettingsViewModel.init`의 `settingsResponse.collect`가 동작하기 전까지 UI는 모두 하드코딩된 기본값을 표시한다.
- **제안**:
  1. SharedPreferences 또는 DataStore에 마지막으로 받은 설정을 로컬 캐시로 저장하고, 앱 시작 시 캐시 값으로 초기화하면 사용자 경험이 향상된다.
  2. 현재 구조에서는 블루투스 연결 → `loadFromDevice()` 호출 → `settingsResponse` 수신이 완료되어야만 실제 설정이 표시된다. UI에서 이 흐름을 "로딩 중" 상태로 명확히 표현해야 한다.

---

### [SettingsViewModel.kt:151~163] WiFi 설정 전송 로직에서 wifiSsid/Password가 누락될 수 있음

- **현재 코드**:
  ```kotlin
  val wifiSsid = changesToSend["wifi_ssid"]
  val wifiPassword = changesToSend["wifi_password"]
  if (wifiSsid != null || wifiPassword != null) {
      val currentSettings = settings.value
      btRepo.sendWifiConfig(
          ssid = wifiSsid ?: currentSettings.wifiSsid,
          password = wifiPassword ?: currentSettings.wifiPassword
      )
  }
  ```
- **문제**: SSID 또는 Password 중 하나만 변경된 경우, 나머지는 `currentSettings`의 기본값(하드코딩 `""`)으로 대체된다. 초기 상태에서 RPi로부터 실제 wifi_ssid를 받지 않은 경우 `currentSettings.wifiSsid`는 `""`이 된다.
- **제안**: `sendWifiConfig()` 호출 전에 ssid와 password 모두 유효한지 검증하는 로직을 추가해야 한다. 빈 SSID로 Wi-Fi 설정을 전송하면 RPi에서 오류가 발생할 수 있다.

---

### [ChatViewModel.kt:162~165] collectDeviceStatus()가 빈 함수

- **현재 코드**:
  ```kotlin
  private fun collectDeviceStatus() {
      // deviceStatus는 btRepo.deviceStatus를 직접 위임하므로
      // 별도 collect 없이도 최신 상태를 반영한다.
  }
  ```
- **문제**: `collectDeviceStatus()`는 `init` 블록에서 호출되지만 함수 본문이 비어있다. 이는 dead code이다. 주석으로 의도를 설명하고 있지만, 빈 함수를 유지하면 코드 혼란을 야기한다.
- **제안**: 빈 함수를 제거하고 `init` 블록에서의 호출도 제거하거나, 실제로 collect 로직이 필요하다면 구현을 추가해야 한다. 현재는 불필요한 코드이다.

---

## ChatViewModel 분석

### loadPairedDevices() - 실제 동작 여부
`loadPairedDevices()`는 `btRepo.getPairedDevices()`를 호출하며, `BluetoothRepository`에서는 `connectionManager?.getPairedDevices() ?: emptyList()`를 반환한다. 즉:
- `connectionManager`가 있으면 **실제 Android 블루투스 페어링 목록을 반환** (정상)
- `connectionManager`가 null이면 **빈 리스트 반환** (문제 없음, 단 기능 미동작)

테스트에서 MockBluetoothRepository 사용 시 `"AA:BB:CC:DD:EE:FF"`라는 더미 MAC 주소가 반환된다.

### connect() - 실제 동작 여부
`connect(address)`는 `btRepo.connect(address)`를 호출하며, `BluetoothRepository`에서:
- `connectionManager`가 있으면 **실제 RFCOMM 소켓 연결 시도** (정상)
- `connectionManager`가 null이면 **상태만 CONNECTED로 전환** (테스트 fallback, 문제)

프로덕션에서 `connectionManager`가 반드시 주입되어야 한다.

---

## SettingsViewModel Wi-Fi 기능 분석

### StateFlow 실제 데이터 연결 여부
모든 Wi-Fi 관련 StateFlow는 `init` 블록에서 `btRepo`의 Flow를 collect하여 실제 데이터와 연결되어 있다:

| StateFlow | 데이터 소스 | 연결 여부 |
|-----------|------------|---------|
| `wifiDeviceInfo` | `btRepo.wifiDeviceInfo` | 실제 연결됨 |
| `wifiNetworks` | `btRepo.wifiScanResult` | 실제 연결됨 |
| `isScanning` | `requestWifiScan()` 호출/`wifiScanResult` 수신 시 토글 | 실제 연결됨 |
| `wifiConnectPhase` | `btRepo.wifiConnectAck`, `btRepo.wifiStatus` | 실제 연결됨 |

SettingsViewModel의 Wi-Fi 기능은 Mock/Stub 없이 실제 BluetoothRepository Flow와 올바르게 연결되어 있다.

---

## 결론

### 심각도 분류

#### 높음 (프로덕션 동작에 영향 가능)

1. **`BluetoothRepository.kt:228~240`**: `connectionManager`가 null일 때 실제 연결 없이 `CONNECTED` 상태로 전환하는 코드가 `isTestMode` 체크 없이도 실행 가능하다. DI 설정이 잘못될 경우 앱이 가짜 "연결됨" 상태를 보여줄 수 있다.

2. **`BluetoothRepository.kt:40` (`isTestMode` 파라미터)**: 프로덕션 코드에 테스트 전용 분기가 존재한다. 이 파라미터가 실수로 `true`로 설정되면 모든 블루투스 연결이 가짜 성공으로 처리된다.

3. **`SettingsViewModel.kt:151~163`**: Wi-Fi 설정 전송 시 한쪽 값이 없으면 `AppSettings` 기본값인 빈 문자열이 사용되어 RPi에 잘못된 Wi-Fi 설정이 전송될 수 있다.

#### 중간 (사용자 경험에 영향)

4. **`AppSettings.kt` 전체**: 블루투스 연결 전/설정 수신 전까지 하드코딩된 기본값이 표시된다. `"anthropic/claude-3-haiku"`, `proactiveTalkEnabled = true` 등은 실제 RPi 설정과 다를 수 있다.

5. **`SettingsRepository.kt:17`**: 로컬 캐시 없이 매번 기본값부터 시작한다. 블루투스 연결이 느릴 경우 사용자가 잘못된 값을 설정할 가능성이 있다.

6. **`IncomingMessage.fromJson()` 파싱 기본값**: JSON 필드 누락 시 silent fallback으로 처리되어 디버깅이 어렵다.

#### 낮음 (코드 품질)

7. **`ChatViewModel.kt:162~165`**: `collectDeviceStatus()`가 빈 함수이며 dead code이다.

8. **`MockBluetoothRepository.kt` 전반**: 테스트 전용 파일이므로 프로덕션 영향은 없으나, 더미값의 출처를 주석으로 명확히 해두면 유지보수성이 향상된다.

### 전체 평가

`ChatViewModel`과 `SettingsViewModel`은 실제 데이터와 올바르게 연결되어 있으며, 특별한 Mock/Stub 동작이 없다. 주요 문제는 **`BluetoothRepository`의 `isTestMode` 파라미터와 `connectionManager null` fallback**이 프로덕션 코드에 존재한다는 점과, **`AppSettings`의 하드코딩 기본값**이 실제 RPi 설정을 수신하기 전까지 UI에 표시된다는 점이다. `MockBluetoothRepository`는 올바르게 `src/test/` 경로에 분리되어 있어 프로덕션 영향은 없다.
