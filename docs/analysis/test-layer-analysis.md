# 테스트 레이어 Mock/Stub 데이터 분석

## 분석 파일 목록

| 파일 | 경로 |
|------|------|
| MockBluetoothRepository.kt | `app/src/test/java/com/emotionalchat/bluetooth/` |
| MockMessageProtocol.kt | `app/src/test/java/com/emotionalchat/bluetooth/` |
| WifiProtocolTest.kt | `app/src/test/java/com/emotionalchat/bluetooth/` |
| SettingsViewModelTest.kt | `app/src/test/java/com/emotionalchat/viewmodel/` |
| ChatViewModelTest.kt | `app/src/test/java/com/emotionalchat/viewmodel/` |
| BluetoothRepositoryTest.kt | `app/src/test/java/com/emotionalchat/bluetooth/` |
| BluetoothServiceTest.kt | `app/src/test/java/com/emotionalchat/bluetooth/` |
| BluetoothConnectionManagerTest.kt | `app/src/test/java/com/emotionalchat/bluetooth/` |
| BluetoothPermissionHelperTest.kt | `app/src/test/java/com/emotionalchat/bluetooth/` |
| MessageProtocolTest.kt | `app/src/test/java/com/emotionalchat/bluetooth/` |
| MessageParserTest.kt | `app/src/test/java/com/emotionalchat/bluetooth/` |
| PendingMessageQueueTest.kt | `app/src/test/java/com/emotionalchat/bluetooth/` |
| ReconnectionManagerTest.kt | `app/src/test/java/com/emotionalchat/bluetooth/` |
| E2EResilienceTest.kt | `app/src/test/java/com/emotionalchat/bluetooth/` |
| ChatRepositoryTest.kt | `app/src/test/java/com/emotionalchat/data/repository/` |
| SettingsRepositoryTest.kt | `app/src/test/java/com/emotionalchat/data/repository/` |

---

## 발견된 문제 목록

---

### [MockBluetoothRepository.kt:63] getPairedDevices 더미 데이터에 고정 MAC 주소 포함

- **현재 코드**:
  ```kotlin
  override suspend fun getPairedDevices(): List<BluetoothDeviceInfo> =
      listOf(BluetoothDeviceInfo("EmotionalChat", "AA:BB:CC:DD:EE:FF"))
  ```
- **문제**: `AA:BB:CC:DD:EE:FF`는 전형적인 더미 MAC 주소이다. 프로덕션에서는 실제 블루투스 어댑터의 `bondedDevices`를 조회하지만, Mock은 항상 고정 1개 기기만 반환한다. 이로 인해 ChatViewModelTest의 `loadPairedDevices` 테스트가 "1개 기기, 이름 EmotionalChat, 주소 AA:BB:CC:DD:EE:FF"를 하드코딩 기대값으로 사용하게 된다.
- **제안**: 생성자에서 `pairedDevices: List<BluetoothDeviceInfo>` 파라미터를 받도록 변경하여 각 테스트가 필요한 목록을 주입할 수 있게 한다.

---

### [MockBluetoothRepository.kt:134, 161] simulateWifiDeviceInfo 더미 MAC: B8:27:EB:00:00:00

- **현재 코드**:
  ```kotlin
  mac: String = "B8:27:EB:00:00:00"
  ```
  ```kotlin
  mac = "B8:27:EB:00:00:00"
  ```
- **문제**: `B8:27:EB`는 Raspberry Pi Foundation의 실제 OUI 이지만, 마지막 3옥텟 `00:00:00`은 존재할 수 없는 더미값이다. 실제 RPi 디바이스는 `B8:27:EB:xx:xx:xx` 형식의 유니크한 주소를 갖는다. 이 값이 실제 MAC 형식 검증 로직(있다면)을 우회할 수 있다.
- **제안**: 실제 RPi에서 수집한 대표 MAC 예시를 사용하거나, 파라미터로 주입받는다. 적어도 `B8:27:EB:12:34:56` 등 완전한 형식을 사용한다.

---

### [WifiProtocolTest.kt:82, 96] 테스트 JSON에 잘못된 MAC 형식 `B8:27:EB:xx:xx:xx` 사용

- **현재 코드**:
  ```kotlin
  "mac": "B8:27:EB:xx:xx:xx"
  ```
  (라인 82의 JSON 리터럴, 라인 96의 assertEquals 검증)
- **문제**: `B8:27:EB:xx:xx:xx`는 유효한 MAC 주소가 아니다. `xx`는 16진수 문자가 아니므로 실제 RPi가 전송하는 값과 다르다. 프로토콜 계약 검증 테스트이므로 실제 디바이스가 보낼 수 있는 값을 사용해야 한다. 역직렬화 시 MAC 형식 검증이 없는 현재 구조에서는 통과하지만, 향후 검증 로직 추가 시 테스트가 틀린 케이스를 통과시킬 수 있다.
- **제안**: `B8:27:EB:1A:2B:3C`와 같이 유효한 16진수 MAC 형식을 사용한다.

---

### [MockMessageProtocol.kt:21] deserializeResult 초기값이 단순 Status 더미

- **현재 코드**:
  ```kotlin
  var deserializeResult: IncomingMessage = IncomingMessage.Status("idle", false, false)
  ```
- **문제**: `deserialize()`는 항상 `deserializeResult` 필드 하나를 반환한다. 즉, 어떤 JSON 입력을 넣어도 같은 결과만 나온다. 이는 실제 `MessageProtocol.deserialize()`가 JSON을 파싱하는 것과 근본적으로 다른 동작이다. `BluetoothRepositoryTest`에서 `deserializeResult`를 매 테스트마다 교체하는 방식으로 우회하지만, 동일 테스트 내에서 여러 타입의 메시지를 순차 수신하는 시나리오는 테스트할 수 없다.
- **제안**: `Queue<IncomingMessage>`를 내부에 두어 순차적으로 다른 메시지를 반환할 수 있는 `enqueueDeserializeResult(vararg messages)` 메서드를 추가한다.

---

### [MockMessageProtocol.kt:30-48] serialize 구현이 실제 MessageProtocol과 다름 (JSON 이스케이프 미처리)

- **현재 코드**:
  ```kotlin
  is OutgoingMessage.Chat ->
      """{"type":"chat","text":"${message.text}"}"""
  ```
- **문제**: 문자열 보간을 사용하므로 `message.text`에 큰따옴표(`"`)나 역슬래시(`\`)가 포함되면 JSON이 깨진다. 실제 `MessageProtocol`은 kotlinx.serialization을 사용하여 올바르게 이스케이프 처리한다. `MessageProtocolTest`의 `특수문자가_포함된_Chat_메시지도_직렬화된다` 테스트는 실제 `MessageProtocol`로 수행하므로 Mock 불일치를 발견하지 못한다.
- **제안**: Mock의 serialize에서는 실제 직렬화 결과를 검증하기보다 `lastSerializedMessage`에 메시지를 기록하는 역할에만 집중하도록 단순화하거나, kotlinx.serialization을 동일하게 활용한다.

---

### [SettingsViewModelTest.kt:134-146] 테스트에서 Settings.values 키 사용 — 실제 applyRemoteSettings와 계약 불일치 위험

- **현재 코드**:
  ```kotlin
  val remoteSettings = Settings(
      values = mapOf(
          "character_name" to "원격캐릭터",
          "user_nickname" to "원격유저"
      )
  )
  mockBtRepo._settingsResponse.emit(remoteSettings)
  ```
- **문제**: `Settings` 데이터 클래스는 `values: Map<String, String>` 필드를 가진다. 그러나 `SettingsRepositoryTest.applyRemoteSettings` 테스트는 `Settings(values = mapOf(...))` 형태로 사용한다. 한편, `IncomingMessage.SettingsResponse`의 JSON 필드는 `settings`(라인 177: `obj["settings"]?.jsonObject`)인데, `Settings` 래퍼는 `values`라는 이름으로 저장한다. `BluetoothRepository`에서 `SettingsResponse`를 받아 `Settings`로 변환할 때 `SettingsResponse.settings → Settings.values`로 매핑해야 하는데, 이 매핑이 명시적으로 테스트되지 않는다.
- **제안**: `BluetoothRepositoryTest` 또는 통합 테스트에서 `SettingsResponse(settings = mapOf("key" to "val"))` → `Settings(values = mapOf("key" to "val"))`의 변환을 명시적으로 검증하는 테스트를 추가한다.

---

### [BluetoothRepositoryTest.kt:73, 86] connect 테스트에 더미 MAC 주소 AA:BB:CC:DD:EE:FF 사용

- **현재 코드**:
  ```kotlin
  val result = repository.connect("AA:BB:CC:DD:EE:FF")
  ```
  ```kotlin
  repository.connect("AA:BB:CC:DD:EE:FF")
  repository.disconnect()
  ```
- **문제**: `AA:BB:CC:DD:EE:FF`는 브로드캐스트 MAC이며 실제 존재하지 않는 더미 주소이다. `BluetoothRepository.connect()`는 내부적으로 `BluetoothConnectionManager.connect(address)`를 호출하는데, 이 주소가 테스트 모드(isTestMode=true)에서는 실제 연결을 시도하지 않으므로 문제 없다. 그러나 실제 ConnectionManager를 사용하는 테스트(`ConnectionManager가_있으면_connect_호출_경로_동작` 테스트, 라인 734-752)에서도 동일 주소를 사용하여 "실패가 예상된 동작"임을 검증한다. 이는 의도적이지만, 테스트 코드 리더에게 혼란을 줄 수 있다.
- **제안**: 더미 주소임을 명확히 하는 상수를 정의한다:
  ```kotlin
  private const val DUMMY_MAC = "AA:BB:CC:DD:EE:FF" // 테스트 전용 더미 MAC
  ```

---

### [MockBluetoothRepository.kt] startDiscovery/스캔 기능 미구현

- **현재 상황**: `IBluetoothRepository`에는 `getPairedDevices()`만 있고 `startDiscovery()` 같은 스캔 메서드는 없다. Wi-Fi 스캔은 `sendWifiScanRequest()`를 통해 RPi 측에서 수행되므로 인터페이스 수준에서는 문제 없다.
- **Mock 상황**: `MockBluetoothRepository`는 `sendWifiScanRequest()`를 올바르게 구현하고 카운터를 기록한다(라인 111-113). 블루투스 기기 스캔(페어링되지 않은 기기 탐색)은 인터페이스에 없으므로 Mock에도 없다.
- **결론**: 현재 인터페이스 정의 범위 내에서는 문제 없음. 향후 블루투스 기기 스캔 기능이 필요하다면 인터페이스와 Mock 모두 업데이트 필요.

---

### [MockBluetoothRepository.kt:19] _incomingMessages가 public으로 노출됨 (캡슐화 미흡)

- **현재 코드**:
  ```kotlin
  val _incomingMessages = MutableSharedFlow<ChatMessage>()
  ```
- **문제**: `_`로 시작하는 관례상 내부 구현임을 표시하지만, `public`으로 선언되어 있다. `ChatViewModelTest`에서 `mockRepo._incomingMessages.emit(...)` 형태로 직접 접근한다. 이 패턴 자체는 테스트 헬퍼로서 허용되는 설계이나, 프로덕션 코드의 `BluetoothRepository`에서 `_incomingMessages`는 `private`으로 선언된다. 테스트 코드 작성자가 MockBluetoothRepository의 내부 구현 방식에 의존하게 된다.
- **제안**: 테스트용 emit 메서드를 명시적으로 추가한다:
  ```kotlin
  suspend fun simulateIncomingMessage(message: ChatMessage) {
      _incomingMessages.emit(message)
  }
  ```

---

### [SettingsViewModelTest.kt:157-162] wifi_ssid/wifi_password가 sendWifiConfig로 라우팅됨을 검증하지만, sentWifiConfigs가 legacy sendWifiConfig와 신규 sendWifiConnectRequest 둘 다 존재

- **현재 코드**:
  ```kotlin
  assertEquals(1, mockBtRepo.sentWifiConfigs.size)
  assertEquals("MyWifi" to "pw123", mockBtRepo.sentWifiConfigs[0])
  ```
- **문제**: `IBluetoothRepository`에는 `sendWifiConfig(ssid, password)`와 `sendWifiConnectRequest(ssid, password)` 두 가지 메서드가 존재한다. SettingsViewModel의 `saveAllSettings`는 wifi 설정을 `sendWifiConfig`로 전송하고(`sentWifiConfigs` 기록), Wi-Fi 연결 요청은 `sendWifiConnectRequest`로 전송한다(`sentWifiConnectRequests` 기록). 두 메서드의 역할 구분이 테스트에서 명확하지 않아, 동일한 SSID/Password 쌍이 어느 경로로 전송되어야 하는지 혼동될 수 있다. `sendWifiConfig`는 구형 설정 저장 방식이고, `sendWifiConnectRequest`는 실시간 Wi-Fi 연결 요청임을 명시하는 테스트 주석이 없다.
- **제안**: 각 메서드의 사용 맥락을 테스트 주석 또는 메서드명으로 명확히 구분한다.

---

### [BluetoothRepositoryTest.kt:421-435] 송신 타임아웃 테스트가 실제 타임아웃을 검증하지 않음

- **현재 코드**:
  ```kotlin
  @Test
  fun `송신_타임아웃_시_메시지_큐에_저장`() = runTest {
      // ...
      // 실제 환경에서는 실패하지만, 테스트 환경에서는 즉시 성공하므로
      // 실제 타임아웃을 테스트하기 위해서는 advanceTimeBy 필요
      // 현재는 성공으로 처리되므로 pendingMessageCount 확인
      assertEquals(0, repository.pendingMessageCount.value)
  }
  ```
- **문제**: 테스트 주석 자체가 "실제 타임아웃을 검증하지 못한다"는 점을 인정하고 있다. `pendingMessageCount == 0`은 타임아웃이 발생하지 않았음을 의미하므로, 이 테스트는 타임아웃 시 큐에 저장된다는 요구사항을 검증하지 못한다. 이 테스트는 사실상 빈 테스트(녹색이지만 아무것도 검증하지 않음)이다.
- **제안**: `advanceTimeBy(5001)`을 사용하거나, 고의적으로 전송이 느린 OutputStream을 주입하여 실제 타임아웃 후 `pendingMessageCount > 0`임을 검증한다.

---

### [BluetoothRepositoryTest.kt:653-690] FastInputStream에서 Thread.sleep 사용 — 코루틴 테스트 환경 비호환

- **현재 코드**:
  ```kotlin
  private class FastInputStream(private val intervalMs: Long, private val count: Int) : InputStream() {
      override fun read(): Int {
          if (readCount > 0) {
              Thread.sleep(intervalMs)
          }
          // ...
      }
  }
  ```
- **문제**: `runTest`의 `advanceTimeBy`는 코루틴 가상 시간을 제어하지만, `Thread.sleep`은 실제 시간을 소비한다. `FastInputStream`은 테스트 클래스 내에 정의되어 있지만, 어떤 테스트에서도 실제로 사용되지 않는 데드 코드이다(모든 타임아웃 테스트는 `SlowInputStream` 사용). 그러나 향후 누군가 이를 참조하여 잘못된 방식으로 테스트를 작성할 위험이 있다.
- **제안**: `FastInputStream`을 제거하거나, 코루틴 친화적인 구현(`delay()` 기반)으로 교체한다. 단, InputStream 구현 내에서 `delay()`를 직접 사용할 수 없으므로 채널/플로우 기반 접근이 필요하다.

---

### [WifiProtocolTest.kt] startDiscovery 관련 테스트 없음

- **현재 상황**: `WifiProtocolTest`는 직렬화/역직렬화 계약을 검증하는 프로토콜 테스트이다. `wifi_scan_request` 직렬화 테스트(`WifiScanRequest를_JSON으로_직렬화한다`, 라인 28-34)가 있어 스캔 요청이 올바른 JSON을 생성하는지 검증한다.
- **결론**: MASTER-PLAN Section 3의 프로토콜 계약 관점에서는 충분히 검증됨. 별도 문제 없음.

---

### [MessageProtocolTest.kt:163-167] SettingsResponse의 values 키 이름 계약 미검증

- **현재 코드**:
  ```kotlin
  val json = """{"type":"settings_response","settings":{"volume":"80","brightness":"50"}}"""
  val result = protocol.deserialize(json)
  val response = result as IncomingMessage.SettingsResponse
  assertEquals("80", response.settings["volume"])
  ```
- **문제**: `IncomingMessage.SettingsResponse.settings` 필드는 JSON의 `settings` 키에서 파싱된다. 이를 `Settings(values = ...)` 래퍼로 변환할 때 `settings → values`로 이름이 바뀌는데, 이 변환 계약이 테스트에 없다. `BluetoothRepository.processIncomingMessage`에서 `SettingsResponse` → `Settings` 변환 코드가 `SettingsResponse.settings`를 `Settings.values`에 올바르게 매핑하는지 직접 테스트하는 테스트가 없다.
- **제안**: `BluetoothRepositoryTest`의 `processReceivedLine은 SettingsResponse를 settingsResponse에 emit한다` 테스트(라인 272-286)에서 emit된 `Settings.values`의 키를 검증하도록 보완한다.

---

### [ChatViewModelTest.kt:285-286] loadPairedDevices 테스트가 Mock의 하드코딩 값에 의존

- **현재 코드**:
  ```kotlin
  assertEquals("EmotionalChat", devices[0].name)
  assertEquals("AA:BB:CC:DD:EE:FF", devices[0].address)
  ```
- **문제**: 이 테스트는 `MockBluetoothRepository.getPairedDevices()`의 하드코딩 반환값(라인 63)과 1:1 대응된다. Mock 구현이 변경되면 이 테스트도 함께 수정해야 한다. 실질적으로 테스트하는 것은 "Mock이 올바른 더미 데이터를 반환하는가"이지, "ViewModel이 리포지토리 결과를 올바르게 표시하는가"가 아니다.
- **제안**: MockBluetoothRepository 생성자에서 더미 기기 목록을 주입하고, 테스트에서는 직접 정의한 목록으로 검증한다.

---

## 결론

### IBluetoothRepository 인터페이스 완전 구현 여부

`MockBluetoothRepository`는 `IBluetoothRepository`의 **모든 메서드와 프로퍼티를 완전히 구현**하고 있다. 누락된 항목 없음.

- Properties: `connectionState`, `deviceStatus`, `incomingMessages`, `settingAcks`, `settingsResponse`, `errors`, `isReconnecting`, `pendingMessageCount`, `wifiDeviceInfo`, `wifiScanResult`, `wifiConnectAck`, `wifiStatus` — 모두 구현됨
- Methods: `getPairedDevices`, `connect`, `disconnect`, `sendSetting`, `sendMicControl`, `sendChat`, `sendWifiConfig`, `sendStatusRequest`, `sendSettingsRequest`, `sendPong`, `sendWifiScanRequest`, `sendWifiConnectRequest` — 모두 구현됨

### 더미 MAC 주소 목록

| 위치 | MAC 주소 | 유형 |
|------|---------|------|
| `MockBluetoothRepository.kt:63` | `AA:BB:CC:DD:EE:FF` | 브로드캐스트 주소 (더미) |
| `MockBluetoothRepository.kt:134,161` | `B8:27:EB:00:00:00` | RPi OUI + 더미 끝 3옥텟 |
| `WifiProtocolTest.kt:82,96,112` | `B8:27:EB:xx:xx:xx` | 유효하지 않은 16진수 MAC |
| `BluetoothRepositoryTest.kt:73,86,707,…` | `AA:BB:CC:DD:EE:FF` | 브로드캐스트 주소 (더미) |
| `SettingsViewModelTest.kt:258,282` | `B8:27:EB:xx:xx:xx` | 유효하지 않은 16진수 MAC |

### 실제 프로토콜 계약 검증 여부

- `WifiProtocolTest`는 실제 `MessageProtocol`(Mock 아님)을 사용하여 직렬화/역직렬화를 검증하므로, **프로토콜 계약을 실질적으로 검증**한다.
- Wi-Fi 타입 4종(`wifi_device_info`, `wifi_scan_result`, `wifi_connect_ack`, `wifi_status`) 모두 테스트됨.
- `신규_Wi-Fi_타입이_unknown으로_분류되지_않는다` 테스트(라인 386-401)가 계약 준수 여부를 명시적으로 검증함.

### 주요 위험 요약

1. **더미 MAC 주소**: `B8:27:EB:xx:xx:xx`는 유효하지 않은 형식이며 실제 RPi 값과 다름 (심각도: 낮음, 현재 MAC 검증 로직 없음)
2. **Mock deserialize 단순화**: 순차 메시지 수신 시나리오 테스트 불가 (심각도: 중간)
3. **송신 타임아웃 테스트 무효화**: 타임아웃 시 큐 저장을 실제로 검증하지 못함 (심각도: 중간)
4. **FastInputStream의 Thread.sleep**: 코루틴 테스트 환경과 비호환, 현재는 미사용이나 향후 오용 가능성 (심각도: 낮음)
5. **SettingsResponse → Settings 변환 계약 테스트 부재**: `settings` → `values` 키 매핑이 명시적으로 검증되지 않음 (심각도: 낮음)
