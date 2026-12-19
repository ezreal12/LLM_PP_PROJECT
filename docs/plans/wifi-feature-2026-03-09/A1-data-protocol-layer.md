# A1 팀 구현 플랜 — 데이터 + 통신 레이어

> **작성일**: 2026-03-09
> **버전**: v1.0
> **기준 문서**: `MASTER-PLAN.md` (Section 3, 4.2, 4.3)
> **담당 팀**: Android A1 (데이터 + 통신 레이어)

---

## 1. 구현 목표 및 범위

### 1.1 목표

MASTER-PLAN의 프로토콜 계약(Section 3)을 Kotlin 코드로 구현하고, A2(ViewModel), A3(UI) 팀이 독립적으로 작업할 수 있는 인터페이스와 Mock을 제공한다.

### 1.2 담당 파일

| 파일 | 위치 | 작업 유형 |
|------|------|---------|
| `BtMessage.kt` | `data/model/` | 기존 파일 수정 (신규 데이터 클래스 + 서브클래스 추가) |
| `IBluetoothRepository.kt` | `bluetooth/` | 기존 파일 수정 (신규 Flow + 메서드 추가) |
| `MessageProtocol.kt` | `bluetooth/` | 기존 파일 수정 (신규 타입 직렬화/역직렬화 추가) |
| `BluetoothRepository.kt` | `bluetooth/` | 기존 파일 수정 (신규 Flow 선언 + 처리 분기 추가) |
| `MockBluetoothRepository.kt` | `test/.../bluetooth/` | 기존 파일 수정 (신규 인터페이스 구현 + 시뮬레이션 메서드 추가) |
| `WifiProtocolTest.kt` | `test/.../bluetooth/` | 신규 파일 (Wi-Fi 관련 직렬화/역직렬화 테스트) |

### 1.3 신규 추가 타입 요약

**IncomingMessage 서브클래스 (4개)**:
- `WifiDeviceInfo` — RPi Wi-Fi 및 디바이스 정보 (블루투스 연결 직후 자동 수신)
- `WifiScanResult` — Wi-Fi 스캔 결과 목록
- `WifiConnectAck` — 연결 요청 수락 확인 (즉시 응답)
- `WifiStatus` — 실시간 연결 진행 상황 + 최종 결과

**OutgoingMessage 서브클래스 (2개)**:
- `WifiScanRequest` — Wi-Fi 스캔 요청
- `WifiConnectRequest` — Wi-Fi 연결 요청 (ssid, password)

**IBluetoothRepository 신규 항목 (6개)**:
- `val wifiDeviceInfo: StateFlow<WifiDeviceInfo?>` — 최신 디바이스 정보 (StateFlow)
- `val wifiScanResult: SharedFlow<WifiScanResult>` — 스캔 결과 이벤트
- `val wifiConnectAck: SharedFlow<WifiConnectAck>` — 연결 수락 확인 이벤트
- `val wifiStatus: SharedFlow<WifiStatus>` — 실시간 상태 이벤트
- `suspend fun sendWifiScanRequest()` — 스캔 요청 전송
- `suspend fun sendWifiConnectRequest(ssid, password)` — 연결 요청 전송

---

## 2. 독립 개발 전략

### 2.1 A1 팀이 의존하는 것

A1 팀은 RPi 서버(S1, S2, S3 팀) 코드 없이 독립적으로 작업한다.
의존하는 것은 **MASTER-PLAN의 프로토콜 계약(Section 3)뿐**이다.

```
A1 팀 작업 근거:
  - MASTER-PLAN Section 3.1 (Android → RPi 발신 메시지 JSON 포맷)
  - MASTER-PLAN Section 3.2 (RPi → Android 수신 메시지 JSON 포맷)
  - 기존 코드 스타일 (BtMessage.kt, MessageProtocol.kt, BluetoothRepository.kt)
```

### 2.2 A2, A3 팀이 A1 없이 작업하는 방법

A1 팀이 `MockBluetoothRepository.kt` 업데이트를 완료하면, A2, A3 팀은 해당 Mock을 사용하여 독립 개발한다.

```
A2 팀 (ViewModel):
  MockBluetoothRepository.simulateWifiDeviceInfo() 로 초기 Wi-Fi 정보 수신 시뮬레이션
  MockBluetoothRepository.simulateWifiScanResult() 로 스캔 결과 수신 시뮬레이션
  MockBluetoothRepository.simulateWifiStatus()     로 진행 상황 수신 시뮬레이션

A3 팀 (UI):
  Preview 데이터로 UI 상태 직접 주입 (ViewModel 없이도 렌더링 검증 가능)
```

### 2.3 A1 팀 작업 순서

```
1단계: BtMessage.kt 수정 (데이터 클래스 추가)
   → 이 파일이 완성되면 A2, A3 팀이 타입 참조 가능

2단계: IBluetoothRepository.kt 수정 (인터페이스 확장)
   → 이 파일이 완성되면 A2 팀이 ViewModel에서 타입 안전하게 코딩 가능

3단계: MockBluetoothRepository.kt 수정 (Mock 업데이트)
   → 이 파일이 완성되면 A2, A3 팀이 완전히 독립 작업 가능

4단계: MessageProtocol.kt 수정 (직렬화/역직렬화 추가)
   → 실제 RPi 연동 준비

5단계: BluetoothRepository.kt 수정 (Flow 선언 + 처리 분기 추가)
   → 실제 동작 구현 완료

6단계: WifiProtocolTest.kt 작성 (테스트)
   → 직렬화/역직렬화 정확성 검증
```

---

## 3. `BtMessage.kt` 수정 스펙

**파일 위치**: `android/app/src/main/java/com/emotionalchat/data/model/BtMessage.kt`

### 3.1 추가할 보조 데이터 클래스

아래 클래스들은 `BtMessage.kt` 파일 **맨 하단**에 추가한다. (`IncomingMessage` 클래스 정의 이후)

```kotlin
// =============================================
// Wi-Fi 관련 데이터 클래스 (MASTER-PLAN Section 4.3)
// =============================================

/**
 * Wi-Fi 네트워크 단일 항목.
 * wifi_scan_result의 networks 배열 요소.
 *
 * JSON 필드 매핑:
 *   ssid         → ssid
 *   signal       → signal       (dBm, 예: -45)
 *   signal_bars  → signalBars   (1~4)
 *   security     → security     ("open" | "WPA" | "WPA2" | "WPA3")
 *   frequency    → frequency    ("2.4GHz" | "5GHz" | "6GHz" | "")
 *   connected    → connected    (현재 연결 여부)
 */
data class WifiNetwork(
    val ssid: String,
    val signal: Int,
    val signalBars: Int,
    val security: String,
    val frequency: String,
    val connected: Boolean
)
```

### 3.2 `OutgoingMessage`에 추가할 서브클래스

기존 `Pong` data object 아래에 추가한다.

```kotlin
    @Serializable
    @SerialName("wifi_scan_request")
    data object WifiScanRequest : OutgoingMessage() {
        override val type: String = "wifi_scan_request"
    }

    @Serializable
    @SerialName("wifi_connect_request")
    data class WifiConnectRequest(
        override val type: String = "wifi_connect_request",
        val ssid: String,
        val password: String
    ) : OutgoingMessage()
```

### 3.3 `IncomingMessage`에 추가할 서브클래스

기존 `Unknown` data class 앞에 추가한다.

```kotlin
    /**
     * RPi Wi-Fi 및 디바이스 정보.
     * 블루투스 연결 직후 RPi가 자동으로 전송한다.
     *
     * JSON 필드 매핑:
     *   wifi_connected → wifiConnected
     *   ssid           → ssid
     *   ip             → ip
     *   signal         → signal       (dBm, 미연결 시 0)
     *   security       → security
     *   frequency      → frequency
     *   hostname       → hostname
     *   mac            → mac
     *
     * 주의: signalBars는 JSON에 없음. signal 값으로 직접 계산하거나 0으로 초기화.
     */
    data class WifiDeviceInfo(
        val wifiConnected: Boolean,
        val ssid: String,
        val ip: String,
        val signal: Int,
        val security: String,
        val frequency: String,
        val hostname: String,
        val mac: String
    ) : IncomingMessage()

    /**
     * Wi-Fi 스캔 결과.
     *
     * JSON 필드 매핑:
     *   networks → networks (WifiNetwork 리스트)
     */
    data class WifiScanResult(
        val networks: List<WifiNetwork>
    ) : IncomingMessage()

    /**
     * Wi-Fi 연결 요청 수락 확인.
     * wifi_connect_request를 받은 즉시 RPi가 전송한다 (연결 완료 아님).
     *
     * JSON 필드 매핑:
     *   ssid     → ssid
     *   accepted → accepted
     */
    data class WifiConnectAck(
        val ssid: String,
        val accepted: Boolean
    ) : IncomingMessage()

    /**
     * 실시간 Wi-Fi 연결 진행 상황 및 최종 결과.
     *
     * JSON 필드 매핑:
     *   ssid       → ssid
     *   phase      → phase       ("scanning" | "connecting" | "authenticating" |
     *                             "obtaining_ip" | "testing_internet" |
     *                             "connected" | "failed" | "disconnected")
     *   message    → message
     *   ip         → ip          (phase="connected" 시에만 존재, 없으면 "")
     *   internet   → internet    (phase="connected" 시에만 존재, 없으면 false)
     *   error_code → errorCode   (phase="failed" 시에만 존재, 없으면 "")
     */
    data class WifiStatus(
        val ssid: String,
        val phase: String,
        val message: String,
        val ip: String = "",
        val internet: Boolean = false,
        val errorCode: String = ""
    ) : IncomingMessage()
```

### 3.4 `IncomingMessage.fromJson()` 수정

`when (type)` 블록의 `"ping" -> Ping` 다음, `else` 분기 앞에 아래를 추가한다.

```kotlin
                "wifi_device_info" -> WifiDeviceInfo(
                    wifiConnected = obj["wifi_connected"]?.jsonPrimitive?.boolean ?: false,
                    ssid = obj["ssid"]?.jsonPrimitive?.content ?: "",
                    ip = obj["ip"]?.jsonPrimitive?.content ?: "",
                    signal = obj["signal"]?.jsonPrimitive?.int ?: 0,
                    security = obj["security"]?.jsonPrimitive?.content ?: "",
                    frequency = obj["frequency"]?.jsonPrimitive?.content ?: "",
                    hostname = obj["hostname"]?.jsonPrimitive?.content ?: "",
                    mac = obj["mac"]?.jsonPrimitive?.content ?: ""
                )
                "wifi_scan_result" -> {
                    val networksArray = obj["networks"]?.jsonArray ?: buildJsonArray {}
                    val networks = networksArray.map { element ->
                        val net = element.jsonObject
                        WifiNetwork(
                            ssid = net["ssid"]?.jsonPrimitive?.content ?: "",
                            signal = net["signal"]?.jsonPrimitive?.int ?: 0,
                            signalBars = net["signal_bars"]?.jsonPrimitive?.int ?: 0,
                            security = net["security"]?.jsonPrimitive?.content ?: "",
                            frequency = net["frequency"]?.jsonPrimitive?.content ?: "",
                            connected = net["connected"]?.jsonPrimitive?.boolean ?: false
                        )
                    }
                    WifiScanResult(networks = networks)
                }
                "wifi_connect_ack" -> WifiConnectAck(
                    ssid = obj["ssid"]?.jsonPrimitive?.content ?: "",
                    accepted = obj["accepted"]?.jsonPrimitive?.boolean ?: false
                )
                "wifi_status" -> WifiStatus(
                    ssid = obj["ssid"]?.jsonPrimitive?.content ?: "",
                    phase = obj["phase"]?.jsonPrimitive?.content ?: "",
                    message = obj["message"]?.jsonPrimitive?.content ?: "",
                    ip = obj["ip"]?.jsonPrimitive?.content ?: "",
                    internet = obj["internet"]?.jsonPrimitive?.boolean ?: false,
                    errorCode = obj["error_code"]?.jsonPrimitive?.content ?: ""
                )
```

### 3.5 수정 후 `BtMessage.kt` 전체 파일

```kotlin
package com.emotionalchat.data.model

import kotlinx.serialization.*
import kotlinx.serialization.json.*

/**
 * Android -> RPi 발신 메시지.
 * 공유 인터페이스 계약서 섹션 2.2 기반.
 * Wi-Fi 신규 타입: WifiScanRequest, WifiConnectRequest (MASTER-PLAN Section 3.1)
 */
@Serializable
sealed class OutgoingMessage {
    abstract val type: String

    @Serializable
    @SerialName("setting")
    data class Setting(
        override val type: String = "setting",
        val key: String,
        val value: String
    ) : OutgoingMessage()

    @Serializable
    @SerialName("mic_control")
    data class MicControl(
        override val type: String = "mic_control",
        val enabled: Boolean
    ) : OutgoingMessage()

    @Serializable
    @SerialName("chat")
    data class Chat(
        override val type: String = "chat",
        val text: String
    ) : OutgoingMessage()

    @Serializable
    @SerialName("wifi_config")
    data class WifiConfig(
        override val type: String = "wifi_config",
        val ssid: String,
        val password: String
    ) : OutgoingMessage()

    @Serializable
    @SerialName("status_request")
    data object StatusRequest : OutgoingMessage() {
        override val type: String = "status_request"
    }

    @Serializable
    @SerialName("settings_request")
    data object SettingsRequest : OutgoingMessage() {
        override val type: String = "settings_request"
    }

    @Serializable
    @SerialName("pong")
    data object Pong : OutgoingMessage() {
        override val type: String = "pong"
    }

    // ── 신규: Wi-Fi 스캔 요청 ──────────────────────────────────
    @Serializable
    @SerialName("wifi_scan_request")
    data object WifiScanRequest : OutgoingMessage() {
        override val type: String = "wifi_scan_request"
    }

    // ── 신규: Wi-Fi 연결 요청 ──────────────────────────────────
    @Serializable
    @SerialName("wifi_connect_request")
    data class WifiConnectRequest(
        override val type: String = "wifi_connect_request",
        val ssid: String,
        val password: String
    ) : OutgoingMessage()
}

/**
 * RPi -> Android 수신 메시지.
 * 공유 인터페이스 계약서 섹션 2.3 기반.
 * Wi-Fi 신규 타입: WifiDeviceInfo, WifiScanResult, WifiConnectAck, WifiStatus (MASTER-PLAN Section 3.2)
 */
sealed class IncomingMessage {
    data class Status(
        val state: String,
        val mic: Boolean,
        val bt: Boolean
    ) : IncomingMessage()

    data class ChatResponse(
        val text: String,
        val emotion: String
    ) : IncomingMessage()

    data class SettingAck(
        val key: String,
        val success: Boolean,
        val message: String
    ) : IncomingMessage()

    data class Error(
        val code: String,
        val message: String
    ) : IncomingMessage()

    data class SettingsResponse(
        val settings: Map<String, String>
    ) : IncomingMessage()

    data class VoiceTranscript(
        val text: String,
        val source: String
    ) : IncomingMessage()

    data object Ping : IncomingMessage()

    // ── 신규: Wi-Fi 디바이스 정보 ─────────────────────────────
    data class WifiDeviceInfo(
        val wifiConnected: Boolean,
        val ssid: String,
        val ip: String,
        val signal: Int,
        val security: String,
        val frequency: String,
        val hostname: String,
        val mac: String
    ) : IncomingMessage()

    // ── 신규: Wi-Fi 스캔 결과 ─────────────────────────────────
    data class WifiScanResult(
        val networks: List<WifiNetwork>
    ) : IncomingMessage()

    // ── 신규: Wi-Fi 연결 수락 확인 ────────────────────────────
    data class WifiConnectAck(
        val ssid: String,
        val accepted: Boolean
    ) : IncomingMessage()

    // ── 신규: Wi-Fi 실시간 상태 ──────────────────────────────
    data class WifiStatus(
        val ssid: String,
        val phase: String,
        val message: String,
        val ip: String = "",
        val internet: Boolean = false,
        val errorCode: String = ""
    ) : IncomingMessage()

    data class Unknown(val rawJson: String) : IncomingMessage()

    companion object {
        fun fromJson(json: Json, jsonStr: String): IncomingMessage {
            val obj = json.parseToJsonElement(jsonStr).jsonObject
            val type = obj["type"]?.jsonPrimitive?.content ?: return Unknown(jsonStr)

            return when (type) {
                "status" -> Status(
                    state = obj["state"]?.jsonPrimitive?.content ?: "",
                    mic = obj["mic"]?.jsonPrimitive?.boolean ?: false,
                    bt = obj["bt"]?.jsonPrimitive?.boolean ?: false
                )
                "chat_response" -> ChatResponse(
                    text = obj["text"]?.jsonPrimitive?.content ?: "",
                    emotion = obj["emotion"]?.jsonPrimitive?.content ?: "neutral"
                )
                "setting_ack" -> SettingAck(
                    key = obj["key"]?.jsonPrimitive?.content ?: "",
                    success = obj["success"]?.jsonPrimitive?.boolean ?: false,
                    message = obj["message"]?.jsonPrimitive?.content ?: ""
                )
                "error" -> Error(
                    code = obj["code"]?.jsonPrimitive?.content ?: "",
                    message = obj["message"]?.jsonPrimitive?.content ?: ""
                )
                "settings_response" -> {
                    val settingsObj = obj["settings"]?.jsonObject ?: JsonObject(emptyMap())
                    val settingsMap = settingsObj.mapValues { it.value.jsonPrimitive.content }
                    SettingsResponse(settings = settingsMap)
                }
                "voice_transcript" -> VoiceTranscript(
                    text = obj["text"]?.jsonPrimitive?.content ?: "",
                    source = obj["source"]?.jsonPrimitive?.content ?: ""
                )
                "ping" -> Ping
                "wifi_device_info" -> WifiDeviceInfo(
                    wifiConnected = obj["wifi_connected"]?.jsonPrimitive?.boolean ?: false,
                    ssid = obj["ssid"]?.jsonPrimitive?.content ?: "",
                    ip = obj["ip"]?.jsonPrimitive?.content ?: "",
                    signal = obj["signal"]?.jsonPrimitive?.int ?: 0,
                    security = obj["security"]?.jsonPrimitive?.content ?: "",
                    frequency = obj["frequency"]?.jsonPrimitive?.content ?: "",
                    hostname = obj["hostname"]?.jsonPrimitive?.content ?: "",
                    mac = obj["mac"]?.jsonPrimitive?.content ?: ""
                )
                "wifi_scan_result" -> {
                    val networksArray = obj["networks"]?.jsonArray ?: buildJsonArray {}
                    val networks = networksArray.map { element ->
                        val net = element.jsonObject
                        WifiNetwork(
                            ssid = net["ssid"]?.jsonPrimitive?.content ?: "",
                            signal = net["signal"]?.jsonPrimitive?.int ?: 0,
                            signalBars = net["signal_bars"]?.jsonPrimitive?.int ?: 0,
                            security = net["security"]?.jsonPrimitive?.content ?: "",
                            frequency = net["frequency"]?.jsonPrimitive?.content ?: "",
                            connected = net["connected"]?.jsonPrimitive?.boolean ?: false
                        )
                    }
                    WifiScanResult(networks = networks)
                }
                "wifi_connect_ack" -> WifiConnectAck(
                    ssid = obj["ssid"]?.jsonPrimitive?.content ?: "",
                    accepted = obj["accepted"]?.jsonPrimitive?.boolean ?: false
                )
                "wifi_status" -> WifiStatus(
                    ssid = obj["ssid"]?.jsonPrimitive?.content ?: "",
                    phase = obj["phase"]?.jsonPrimitive?.content ?: "",
                    message = obj["message"]?.jsonPrimitive?.content ?: "",
                    ip = obj["ip"]?.jsonPrimitive?.content ?: "",
                    internet = obj["internet"]?.jsonPrimitive?.boolean ?: false,
                    errorCode = obj["error_code"]?.jsonPrimitive?.content ?: ""
                )
                else -> Unknown(jsonStr)
            }
        }

        fun fromJsonOrNull(json: Json, jsonStr: String): IncomingMessage? {
            return try {
                fromJson(json, jsonStr)
            } catch (e: Exception) {
                null
            }
        }
    }
}

// =============================================
// Wi-Fi 보조 데이터 클래스
// =============================================

/**
 * Wi-Fi 네트워크 단일 항목.
 * IncomingMessage.WifiScanResult의 networks 배열 요소.
 *
 * JSON 필드 매핑:
 *   ssid         → ssid
 *   signal       → signal       (dBm 단위, 낮을수록 강함)
 *   signal_bars  → signalBars   (1~4, UI 막대 표시용)
 *   security     → security     ("open" | "WPA" | "WPA2" | "WPA3")
 *   frequency    → frequency    ("2.4GHz" | "5GHz" | "6GHz" | "")
 *   connected    → connected    (현재 연결 여부)
 */
data class WifiNetwork(
    val ssid: String,
    val signal: Int,
    val signalBars: Int,
    val security: String,
    val frequency: String,
    val connected: Boolean
)
```

> **줄 수 확인**: 수정 후 파일은 약 220줄로 600줄 제한 이내이다.

---

## 4. `IBluetoothRepository.kt` 수정 스펙

**파일 위치**: `android/app/src/main/java/com/emotionalchat/bluetooth/IBluetoothRepository.kt`

### 4.1 추가할 import

```kotlin
import com.emotionalchat.data.model.WifiNetwork
import kotlinx.coroutines.flow.SharedFlow
```

### 4.2 `IncomingMessage` 신규 서브클래스용 import 추가 이유

`IBluetoothRepository`가 `WifiDeviceInfo`, `WifiScanResult`, `WifiConnectAck`, `WifiStatus`를 타입으로 노출하므로, 아래 import가 필요하다.

```kotlin
import com.emotionalchat.data.model.IncomingMessage
```

> 이미 `IncomingMessage`의 서브클래스들은 sealed class 내부이므로 `IncomingMessage.WifiDeviceInfo` 형식으로 참조한다.

### 4.3 수정 후 `IBluetoothRepository.kt` 전체 파일

```kotlin
package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.DeviceStatus
import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.Settings
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow

/**
 * 블루투스 통신 추상화 인터페이스.
 * Settings UI 팀과 Chat UI 팀은 이 인터페이스의 Mock을 사용한다.
 *
 * Wi-Fi 신규 항목 (MASTER-PLAN Section 4.2):
 *   wifiDeviceInfo, wifiScanResult, wifiConnectAck, wifiStatus,
 *   sendWifiScanRequest(), sendWifiConnectRequest()
 */
interface IBluetoothRepository {
    /** 현재 연결 상태 */
    val connectionState: StateFlow<ConnectionState>

    /** RPi로부터 수신되는 디바이스 상태 */
    val deviceStatus: StateFlow<DeviceStatus>

    /** RPi로부터 수신되는 채팅 응답 스트림 */
    val incomingMessages: Flow<ChatMessage>

    /** RPi로부터 수신되는 설정 ACK 스트림 */
    val settingAcks: Flow<SettingAck>

    /** RPi로부터 수신되는 전체 설정 응답 */
    val settingsResponse: Flow<Settings>

    /** RPi로부터 수신되는 에러 스트림 */
    val errors: Flow<BluetoothError>

    /** 재연결 시도 중 여부 */
    val isReconnecting: StateFlow<Boolean>

    /** 재연결 대기 중인 메시지 개수 */
    val pendingMessageCount: StateFlow<Int>

    // ── 신규: Wi-Fi 관련 Flow (MASTER-PLAN Section 4.2) ──────────

    /**
     * RPi Wi-Fi 및 디바이스 정보.
     * 블루투스 연결 직후 자동 수신. 최신값 유지 (StateFlow).
     * 아직 수신 전이면 null.
     */
    val wifiDeviceInfo: StateFlow<IncomingMessage.WifiDeviceInfo?>

    /**
     * Wi-Fi 스캔 결과.
     * sendWifiScanRequest() 호출 후 RPi가 응답할 때 emit.
     * SharedFlow (수집자가 없으면 유실됨 — replay=0).
     */
    val wifiScanResult: SharedFlow<IncomingMessage.WifiScanResult>

    /**
     * Wi-Fi 연결 요청 수락 확인.
     * sendWifiConnectRequest() 호출 직후 RPi가 즉시 emit.
     * SharedFlow (replay=0).
     */
    val wifiConnectAck: SharedFlow<IncomingMessage.WifiConnectAck>

    /**
     * 실시간 Wi-Fi 연결 진행 상황.
     * 연결 시도 중 여러 번 emit될 수 있음 (phase 변화마다).
     * SharedFlow (replay=0).
     */
    val wifiStatus: SharedFlow<IncomingMessage.WifiStatus>

    // ── 기존 메서드 ──────────────────────────────────────────────

    /** 페어링된 디바이스 목록 조회 */
    suspend fun getPairedDevices(): List<BluetoothDeviceInfo>

    /** 특정 디바이스에 연결 */
    suspend fun connect(address: String): Result<Unit>

    /** 연결 해제 */
    suspend fun disconnect()

    /** 설정값 전송 */
    suspend fun sendSetting(key: String, value: String): Result<Unit>

    /** 마이크 ON/OFF 전송 */
    suspend fun sendMicControl(enabled: Boolean): Result<Unit>

    /** 텍스트 채팅 메시지 전송 */
    suspend fun sendChat(text: String): Result<Unit>

    /** Wi-Fi 설정 전송 (기존, 하위 호환 유지) */
    suspend fun sendWifiConfig(ssid: String, password: String): Result<Unit>

    /** 상태 요청 전송 */
    suspend fun sendStatusRequest(): Result<Unit>

    /** 전체 설정 요청 전송 */
    suspend fun sendSettingsRequest(): Result<Unit>

    /** Pong 응답 전송 (heartbeat) */
    suspend fun sendPong(): Result<Unit>

    // ── 신규: Wi-Fi 메서드 (MASTER-PLAN Section 4.2) ─────────────

    /**
     * Wi-Fi 스캔 요청 전송.
     * RPi는 수신 즉시 스캔 후 wifiScanResult로 응답.
     */
    suspend fun sendWifiScanRequest(): Result<Unit>

    /**
     * Wi-Fi 연결 요청 전송.
     * 오픈 네트워크인 경우 password에 빈 문자열("") 전달.
     * RPi는 즉시 wifiConnectAck로 수락 여부를 알리고,
     * 이후 wifiStatus로 진행 상황을 순차 전송.
     */
    suspend fun sendWifiConnectRequest(ssid: String, password: String): Result<Unit>
}

enum class ConnectionState {
    DISCONNECTED,
    CONNECTING,
    CONNECTED,
    ERROR
}

data class SettingAck(
    val key: String,
    val success: Boolean,
    val message: String
)

data class BluetoothError(
    val code: String,
    val message: String
)

data class BluetoothDeviceInfo(
    val name: String,
    val address: String
)
```

> **줄 수 확인**: 수정 후 파일은 약 120줄로 600줄 제한 이내이다.

---

## 5. `MessageProtocol.kt` 수정 스펙

**파일 위치**: `android/app/src/main/java/com/emotionalchat/bluetooth/MessageProtocol.kt`

### 5.1 `serialize()` — 신규 OutgoingMessage 처리

기존 `when (message)` 블록의 `is OutgoingMessage.Pong -> ...` 다음에 추가한다.

```kotlin
            is OutgoingMessage.WifiScanRequest -> buildJsonObject {
                put("type", "wifi_scan_request")
            }
            is OutgoingMessage.WifiConnectRequest -> buildJsonObject {
                put("type", "wifi_connect_request")
                put("ssid", message.ssid)
                put("password", message.password)
            }
```

### 5.2 `deserialize()` — 신규 IncomingMessage 처리

기존 `when (type)` 블록의 `"ping" -> IncomingMessage.Ping` 다음, `else ->` 분기 앞에 추가한다.

```kotlin
            "wifi_device_info" -> IncomingMessage.WifiDeviceInfo(
                wifiConnected = obj["wifi_connected"]?.jsonPrimitive?.boolean ?: false,
                ssid = obj["ssid"]?.jsonPrimitive?.content ?: "",
                ip = obj["ip"]?.jsonPrimitive?.content ?: "",
                signal = obj["signal"]?.jsonPrimitive?.int ?: 0,
                security = obj["security"]?.jsonPrimitive?.content ?: "",
                frequency = obj["frequency"]?.jsonPrimitive?.content ?: "",
                hostname = obj["hostname"]?.jsonPrimitive?.content ?: "",
                mac = obj["mac"]?.jsonPrimitive?.content ?: ""
            )
            "wifi_scan_result" -> {
                val networksArray = obj["networks"]?.jsonArray ?: buildJsonArray {}
                val networks = networksArray.map { element ->
                    val net = element.jsonObject
                    WifiNetwork(
                        ssid = net["ssid"]?.jsonPrimitive?.content ?: "",
                        signal = net["signal"]?.jsonPrimitive?.int ?: 0,
                        signalBars = net["signal_bars"]?.jsonPrimitive?.int ?: 0,
                        security = net["security"]?.jsonPrimitive?.content ?: "",
                        frequency = net["frequency"]?.jsonPrimitive?.content ?: "",
                        connected = net["connected"]?.jsonPrimitive?.boolean ?: false
                    )
                }
                IncomingMessage.WifiScanResult(networks = networks)
            }
            "wifi_connect_ack" -> IncomingMessage.WifiConnectAck(
                ssid = obj["ssid"]?.jsonPrimitive?.content ?: "",
                accepted = obj["accepted"]?.jsonPrimitive?.boolean ?: false
            )
            "wifi_status" -> IncomingMessage.WifiStatus(
                ssid = obj["ssid"]?.jsonPrimitive?.content ?: "",
                phase = obj["phase"]?.jsonPrimitive?.content ?: "",
                message = obj["message"]?.jsonPrimitive?.content ?: "",
                ip = obj["ip"]?.jsonPrimitive?.content ?: "",
                internet = obj["internet"]?.jsonPrimitive?.boolean ?: false,
                errorCode = obj["error_code"]?.jsonPrimitive?.content ?: ""
            )
```

### 5.3 JSON 필드명 ↔ Kotlin 프로퍼티 매핑 상세

| JSON 필드명 (snake_case) | Kotlin 프로퍼티 (camelCase) | 타입 | 기본값 |
|--------------------------|----------------------------|------|--------|
| `wifi_connected` | `wifiConnected` | Boolean | false |
| `ssid` | `ssid` | String | "" |
| `ip` | `ip` | String | "" |
| `signal` | `signal` | Int | 0 |
| `security` | `security` | String | "" |
| `frequency` | `frequency` | String | "" |
| `hostname` | `hostname` | String | "" |
| `mac` | `mac` | String | "" |
| `networks[*].signal_bars` | `signalBars` | Int | 0 |
| `networks[*].connected` | `connected` | Boolean | false |
| `accepted` | `accepted` | Boolean | false |
| `phase` | `phase` | String | "" |
| `message` | `message` | String | "" |
| `internet` | `internet` | Boolean | false |
| `error_code` | `errorCode` | String | "" |

### 5.4 수정 후 `MessageProtocol.kt` 전체 파일

```kotlin
package com.emotionalchat.bluetooth

import android.util.Log
import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.OutgoingMessage
import com.emotionalchat.data.model.WifiNetwork
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put

/**
 * IMessageProtocol 구현체.
 * OutgoingMessage를 JSON 문자열로 직렬화하고,
 * JSON 문자열을 IncomingMessage로 역직렬화한다.
 *
 * Wi-Fi 신규 타입 지원 (MASTER-PLAN Section 3):
 *   직렬화: WifiScanRequest, WifiConnectRequest
 *   역직렬화: wifi_device_info, wifi_scan_result, wifi_connect_ack, wifi_status
 */
class MessageProtocol : IMessageProtocol {
    companion object {
        private const val TAG = "BTMessageProtocol"
    }

    private val json = Json {
        ignoreUnknownKeys = true
        encodeDefaults = true
    }

    /**
     * OutgoingMessage를 JSON 문자열로 직렬화한다.
     * 줄바꿈 없이 한 줄로 출력한다.
     */
    override fun serialize(message: OutgoingMessage): String {
        Log.d(TAG, "serialize(): type=${message.type}")
        val jsonObject = when (message) {
            is OutgoingMessage.Setting -> buildJsonObject {
                put("type", "setting")
                put("key", message.key)
                put("value", message.value)
            }
            is OutgoingMessage.MicControl -> buildJsonObject {
                put("type", "mic_control")
                put("enabled", message.enabled)
            }
            is OutgoingMessage.Chat -> buildJsonObject {
                put("type", "chat")
                put("text", message.text)
            }
            is OutgoingMessage.WifiConfig -> buildJsonObject {
                put("type", "wifi_config")
                put("ssid", message.ssid)
                put("password", message.password)
            }
            is OutgoingMessage.StatusRequest -> buildJsonObject {
                put("type", "status_request")
            }
            is OutgoingMessage.SettingsRequest -> buildJsonObject {
                put("type", "settings_request")
            }
            is OutgoingMessage.Pong -> buildJsonObject {
                put("type", "pong")
            }
            // ── 신규: Wi-Fi 스캔 요청 ──────────────────────────
            is OutgoingMessage.WifiScanRequest -> buildJsonObject {
                put("type", "wifi_scan_request")
            }
            // ── 신규: Wi-Fi 연결 요청 ──────────────────────────
            is OutgoingMessage.WifiConnectRequest -> buildJsonObject {
                put("type", "wifi_connect_request")
                put("ssid", message.ssid)
                put("password", message.password)
            }
        }
        val result = jsonObject.toString()
        Log.d(TAG, "serialize(): 결과=$result")
        return result
    }

    /**
     * JSON 문자열을 IncomingMessage로 역직렬화한다.
     * 알 수 없는 type인 경우 IncomingMessage.Unknown을 반환한다.
     *
     * Wi-Fi 신규 type: wifi_device_info, wifi_scan_result, wifi_connect_ack, wifi_status
     *
     * @throws kotlinx.serialization.json.internal.JsonDecodingException 잘못된 JSON 형식인 경우
     */
    override fun deserialize(jsonStr: String): IncomingMessage {
        Log.d(TAG, "deserialize(): 입력='$jsonStr'")
        val element = json.parseToJsonElement(jsonStr)
        val obj = element.jsonObject
        val type = obj["type"]?.jsonPrimitive?.content
        if (type == null) {
            Log.e(TAG, "deserialize(): type 필드가 없습니다! 원본=$jsonStr")
            throw IllegalArgumentException("type 필드가 없습니다: $jsonStr")
        }
        Log.d(TAG, "deserialize(): type='$type'")

        return when (type) {
            "status" -> IncomingMessage.Status(
                state = obj["state"]?.jsonPrimitive?.content ?: "",
                mic = obj["mic"]?.jsonPrimitive?.boolean ?: false,
                bt = obj["bt"]?.jsonPrimitive?.boolean ?: false
            )
            "chat_response" -> IncomingMessage.ChatResponse(
                text = obj["text"]?.jsonPrimitive?.content ?: "",
                emotion = obj["emotion"]?.jsonPrimitive?.content ?: "neutral"
            )
            "setting_ack" -> IncomingMessage.SettingAck(
                key = obj["key"]?.jsonPrimitive?.content ?: "",
                success = obj["success"]?.jsonPrimitive?.boolean ?: false,
                message = obj["message"]?.jsonPrimitive?.content ?: ""
            )
            "error" -> IncomingMessage.Error(
                code = obj["code"]?.jsonPrimitive?.content ?: "",
                message = obj["message"]?.jsonPrimitive?.content ?: ""
            )
            "settings_response" -> {
                val settingsObj = obj["settings"]?.jsonObject ?: JsonObject(emptyMap())
                val settingsMap = settingsObj.mapValues { it.value.jsonPrimitive.content }
                IncomingMessage.SettingsResponse(settings = settingsMap)
            }
            "voice_transcript" -> IncomingMessage.VoiceTranscript(
                text = obj["text"]?.jsonPrimitive?.content ?: "",
                source = obj["source"]?.jsonPrimitive?.content ?: ""
            )
            "ping" -> IncomingMessage.Ping
            // ── 신규: Wi-Fi 디바이스 정보 ────────────────────────
            "wifi_device_info" -> IncomingMessage.WifiDeviceInfo(
                wifiConnected = obj["wifi_connected"]?.jsonPrimitive?.boolean ?: false,
                ssid = obj["ssid"]?.jsonPrimitive?.content ?: "",
                ip = obj["ip"]?.jsonPrimitive?.content ?: "",
                signal = obj["signal"]?.jsonPrimitive?.int ?: 0,
                security = obj["security"]?.jsonPrimitive?.content ?: "",
                frequency = obj["frequency"]?.jsonPrimitive?.content ?: "",
                hostname = obj["hostname"]?.jsonPrimitive?.content ?: "",
                mac = obj["mac"]?.jsonPrimitive?.content ?: ""
            )
            // ── 신규: Wi-Fi 스캔 결과 ────────────────────────────
            "wifi_scan_result" -> {
                val networksArray = obj["networks"]?.jsonArray ?: buildJsonArray {}
                val networks = networksArray.map { element ->
                    val net = element.jsonObject
                    WifiNetwork(
                        ssid = net["ssid"]?.jsonPrimitive?.content ?: "",
                        signal = net["signal"]?.jsonPrimitive?.int ?: 0,
                        signalBars = net["signal_bars"]?.jsonPrimitive?.int ?: 0,
                        security = net["security"]?.jsonPrimitive?.content ?: "",
                        frequency = net["frequency"]?.jsonPrimitive?.content ?: "",
                        connected = net["connected"]?.jsonPrimitive?.boolean ?: false
                    )
                }
                IncomingMessage.WifiScanResult(networks = networks)
            }
            // ── 신규: Wi-Fi 연결 수락 확인 ───────────────────────
            "wifi_connect_ack" -> IncomingMessage.WifiConnectAck(
                ssid = obj["ssid"]?.jsonPrimitive?.content ?: "",
                accepted = obj["accepted"]?.jsonPrimitive?.boolean ?: false
            )
            // ── 신규: Wi-Fi 실시간 상태 ──────────────────────────
            "wifi_status" -> IncomingMessage.WifiStatus(
                ssid = obj["ssid"]?.jsonPrimitive?.content ?: "",
                phase = obj["phase"]?.jsonPrimitive?.content ?: "",
                message = obj["message"]?.jsonPrimitive?.content ?: "",
                ip = obj["ip"]?.jsonPrimitive?.content ?: "",
                internet = obj["internet"]?.jsonPrimitive?.boolean ?: false,
                errorCode = obj["error_code"]?.jsonPrimitive?.content ?: ""
            )
            else -> {
                Log.w(TAG, "deserialize(): 알 수 없는 type='$type', Unknown 반환")
                IncomingMessage.Unknown(jsonStr)
            }
        }.also { result ->
            Log.d(TAG, "deserialize(): 결과=${result::class.simpleName}")
        }
    }
}
```

> **줄 수 확인**: 수정 후 파일은 약 190줄로 600줄 제한 이내이다.

---

## 6. `BluetoothRepository.kt` 수정 스펙

**파일 위치**: `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt`

### 6.1 추가할 import

```kotlin
import com.emotionalchat.data.model.IncomingMessage
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.MutableStateFlow
```

> 주의: 기존 파일에 이미 `MutableSharedFlow`, `MutableStateFlow` import가 있으므로 `IncomingMessage`, `SharedFlow`만 추가하면 된다.

### 6.2 신규 StateFlow / SharedFlow 선언

기존 `_pendingMessageCount` 선언 아래에 추가한다.

```kotlin
    // ── 신규: Wi-Fi 관련 Flow ────────────────────────────────────
    private val _wifiDeviceInfo = MutableStateFlow<IncomingMessage.WifiDeviceInfo?>(null)
    override val wifiDeviceInfo: StateFlow<IncomingMessage.WifiDeviceInfo?> = _wifiDeviceInfo.asStateFlow()

    private val _wifiScanResult = MutableSharedFlow<IncomingMessage.WifiScanResult>()
    override val wifiScanResult: SharedFlow<IncomingMessage.WifiScanResult> = _wifiScanResult.asSharedFlow()

    private val _wifiConnectAck = MutableSharedFlow<IncomingMessage.WifiConnectAck>()
    override val wifiConnectAck: SharedFlow<IncomingMessage.WifiConnectAck> = _wifiConnectAck.asSharedFlow()

    private val _wifiStatus = MutableSharedFlow<IncomingMessage.WifiStatus>()
    override val wifiStatus: SharedFlow<IncomingMessage.WifiStatus> = _wifiStatus.asSharedFlow()
```

### 6.3 `processIncomingMessage()` 분기 추가

기존 `is IncomingMessage.Unknown ->` 분기 앞에 추가한다.

```kotlin
            is IncomingMessage.WifiDeviceInfo -> {
                Log.d(TAG, "  -> WifiDeviceInfo: connected=${message.wifiConnected}, ssid=${message.ssid}")
                _wifiDeviceInfo.value = message
            }

            is IncomingMessage.WifiScanResult -> {
                Log.d(TAG, "  -> WifiScanResult: ${message.networks.size}개 네트워크")
                _wifiScanResult.emit(message)
            }

            is IncomingMessage.WifiConnectAck -> {
                Log.d(TAG, "  -> WifiConnectAck: ssid=${message.ssid}, accepted=${message.accepted}")
                _wifiConnectAck.emit(message)
            }

            is IncomingMessage.WifiStatus -> {
                Log.d(TAG, "  -> WifiStatus: ssid=${message.ssid}, phase=${message.phase}")
                _wifiStatus.emit(message)
            }
```

### 6.4 `sendWifiScanRequest()` 구현

기존 `sendPong()` 메서드 다음에 추가한다.

```kotlin
    /**
     * Wi-Fi 스캔 요청을 전송한다.
     * RPi는 수신 즉시 스캔을 시작하고 wifiScanResult로 응답한다.
     * 전송 실패 시 Result.failure 반환 (큐 저장 안 함 — 재시도는 UI에서 처리).
     */
    override suspend fun sendWifiScanRequest(): Result<Unit> {
        Log.d(TAG, "Wi-Fi 스캔 요청 전송")
        return try {
            val data = service.prepareMessage(OutgoingMessage.WifiScanRequest)
            withTimeoutOrNull(5000) {
                withContext(ioDispatcher) {
                    service.sendData(data)
                }
            } ?: throw TimeoutException("송신 타임아웃 (5초 초과)")
            Log.d(TAG, "Wi-Fi 스캔 요청 전송 성공")
            Result.success(Unit)
        } catch (e: Exception) {
            Log.e(TAG, "Wi-Fi 스캔 요청 전송 실패: ${e.message}", e)
            Result.failure(e)
        }
    }

    /**
     * Wi-Fi 연결 요청을 전송한다.
     * 오픈 네트워크는 password에 빈 문자열("") 전달.
     * RPi는 즉시 wifiConnectAck로 수락 여부를 알리고,
     * 이후 wifiStatus로 진행 상황을 순차 전송한다.
     * 전송 실패 시 Result.failure 반환 (큐 저장 안 함).
     */
    override suspend fun sendWifiConnectRequest(ssid: String, password: String): Result<Unit> {
        Log.d(TAG, "Wi-Fi 연결 요청 전송: ssid=$ssid")
        return try {
            val data = service.prepareMessage(
                OutgoingMessage.WifiConnectRequest(ssid = ssid, password = password)
            )
            withTimeoutOrNull(5000) {
                withContext(ioDispatcher) {
                    service.sendData(data)
                }
            } ?: throw TimeoutException("송신 타임아웃 (5초 초과)")
            Log.d(TAG, "Wi-Fi 연결 요청 전송 성공")
            Result.success(Unit)
        } catch (e: Exception) {
            Log.e(TAG, "Wi-Fi 연결 요청 전송 실패: ${e.message}", e)
            Result.failure(e)
        }
    }
```

### 6.5 설계 결정: Wi-Fi 메서드의 PendingQueue 미사용

Wi-Fi 스캔 요청과 연결 요청은 **PendingQueue에 저장하지 않는다**.

| 이유 | 설명 |
|------|------|
| 스캔 재전송 불필요 | 재연결 후에는 UI에서 다시 스캔 버튼을 누름 |
| 연결 재전송 위험 | 재연결 후 이전 연결 요청이 자동 재전송되면 의도치 않은 Wi-Fi 전환 발생 |
| 실패 처리는 ViewModel | 전송 실패 시 UI에서 사용자에게 알리고 재시도 유도 |

### 6.6 `BluetoothRepository.kt` 줄 수 확인

현재 파일: 약 719줄. 신규 추가 약 80줄 → **약 799줄 예상**.

600줄 초과가 우려되므로 아래 방법을 검토한다:

**방법 A (권장)**: `WifiScanRequest`, `WifiConnectRequest` 전송 로직만 추가. 기존 주석 중 불필요한 주석을 일부 정리하여 줄 수를 맞춘다.

**방법 B**: Wi-Fi 관련 전송 메서드를 별도 파일 `BluetoothRepositoryWifi.kt`로 분리하고, extension function으로 구현한다. 단, sealed class `when` 분기는 분리 불가능하므로 `processIncomingMessage()` 내 분기 추가는 원본 파일에서 수행해야 한다.

> **A1 팀은 방법 A를 우선 시도한다.** 최종 파일이 600줄을 초과하면 방법 B로 전환한다.

---

## 7. `MockBluetoothRepository.kt` 수정 스펙

**파일 위치**: `android/app/src/test/java/com/emotionalchat/bluetooth/MockBluetoothRepository.kt`

### 7.1 설계 원칙

- A2, A3 팀이 실제 블루투스 없이 Wi-Fi 기능을 완전히 테스트할 수 있어야 한다.
- 시뮬레이션 메서드 (`simulate*`)를 통해 테스트에서 임의의 이벤트를 주입할 수 있다.
- 호출 기록 (`sentWifiScanRequests`, `sentWifiConnectRequests`)으로 검증 가능하다.

### 7.2 수정 후 `MockBluetoothRepository.kt` 전체 파일

```kotlin
package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.DeviceStatus
import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.Settings
import com.emotionalchat.data.model.WifiNetwork
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow

class MockBluetoothRepository : IBluetoothRepository {

    override val connectionState = MutableStateFlow(ConnectionState.DISCONNECTED)
    override val deviceStatus = MutableStateFlow(DeviceStatus())

    val _incomingMessages = MutableSharedFlow<ChatMessage>()
    override val incomingMessages: Flow<ChatMessage> = _incomingMessages

    val _settingAcks = MutableSharedFlow<SettingAck>()
    override val settingAcks: Flow<SettingAck> = _settingAcks

    val _settingsResponse = MutableSharedFlow<Settings>()
    override val settingsResponse: Flow<Settings> = _settingsResponse

    val _errors = MutableSharedFlow<BluetoothError>()
    override val errors: Flow<BluetoothError> = _errors

    override val isReconnecting = MutableStateFlow(false)
    override val pendingMessageCount = MutableStateFlow(0)

    // ── 신규: Wi-Fi Flow ─────────────────────────────────────────
    override val wifiDeviceInfo = MutableStateFlow<IncomingMessage.WifiDeviceInfo?>(null)

    val _wifiScanResult = MutableSharedFlow<IncomingMessage.WifiScanResult>()
    override val wifiScanResult: SharedFlow<IncomingMessage.WifiScanResult> = _wifiScanResult

    val _wifiConnectAck = MutableSharedFlow<IncomingMessage.WifiConnectAck>()
    override val wifiConnectAck: SharedFlow<IncomingMessage.WifiConnectAck> = _wifiConnectAck

    val _wifiStatus = MutableSharedFlow<IncomingMessage.WifiStatus>()
    override val wifiStatus: SharedFlow<IncomingMessage.WifiStatus> = _wifiStatus

    // ── 기존 호출 기록 ───────────────────────────────────────────
    val sentSettings = mutableListOf<Pair<String, String>>()
    val sentMicControls = mutableListOf<Boolean>()
    val sentChats = mutableListOf<String>()
    val sentWifiConfigs = mutableListOf<Pair<String, String>>()
    var settingsRequestCount = 0
    var pongCount = 0
    var connectAddress: String? = null
    var disconnectCount = 0

    // ── 신규 호출 기록 ───────────────────────────────────────────
    var wifiScanRequestCount = 0
    val sentWifiConnectRequests = mutableListOf<Pair<String, String>>()

    // ── 기존 메서드 ──────────────────────────────────────────────

    override suspend fun getPairedDevices(): List<BluetoothDeviceInfo> =
        listOf(BluetoothDeviceInfo("EmotionalChat", "AA:BB:CC:DD:EE:FF"))

    override suspend fun connect(address: String): Result<Unit> {
        connectAddress = address
        connectionState.value = ConnectionState.CONNECTED
        return Result.success(Unit)
    }

    override suspend fun disconnect() {
        disconnectCount++
        connectionState.value = ConnectionState.DISCONNECTED
    }

    override suspend fun sendSetting(key: String, value: String): Result<Unit> {
        sentSettings.add(key to value)
        return Result.success(Unit)
    }

    override suspend fun sendMicControl(enabled: Boolean): Result<Unit> {
        sentMicControls.add(enabled)
        return Result.success(Unit)
    }

    override suspend fun sendChat(text: String): Result<Unit> {
        sentChats.add(text)
        return Result.success(Unit)
    }

    override suspend fun sendWifiConfig(ssid: String, password: String): Result<Unit> {
        sentWifiConfigs.add(ssid to password)
        return Result.success(Unit)
    }

    override suspend fun sendStatusRequest(): Result<Unit> =
        Result.success(Unit)

    override suspend fun sendSettingsRequest(): Result<Unit> {
        settingsRequestCount++
        return Result.success(Unit)
    }

    override suspend fun sendPong(): Result<Unit> {
        pongCount++
        return Result.success(Unit)
    }

    // ── 신규 메서드 ──────────────────────────────────────────────

    override suspend fun sendWifiScanRequest(): Result<Unit> {
        wifiScanRequestCount++
        return Result.success(Unit)
    }

    override suspend fun sendWifiConnectRequest(ssid: String, password: String): Result<Unit> {
        sentWifiConnectRequests.add(ssid to password)
        return Result.success(Unit)
    }

    // ── 테스트 시뮬레이션 헬퍼 ──────────────────────────────────

    /**
     * 블루투스 연결 직후 RPi가 자동 전송하는 Wi-Fi 디바이스 정보를 시뮬레이션.
     *
     * 사용 예:
     * ```kotlin
     * mockRepo.simulateWifiDeviceInfo(
     *     wifiConnected = true,
     *     ssid = "HomeNetwork",
     *     ip = "192.168.1.100"
     * )
     * ```
     */
    fun simulateWifiDeviceInfo(
        wifiConnected: Boolean = true,
        ssid: String = "TestNetwork",
        ip: String = "192.168.1.100",
        signal: Int = -52,
        security: String = "WPA2",
        frequency: String = "5GHz",
        hostname: String = "emotionalchat",
        mac: String = "B8:27:EB:00:00:00"
    ) {
        wifiDeviceInfo.value = IncomingMessage.WifiDeviceInfo(
            wifiConnected = wifiConnected,
            ssid = ssid,
            ip = ip,
            signal = signal,
            security = security,
            frequency = frequency,
            hostname = hostname,
            mac = mac
        )
    }

    /**
     * Wi-Fi 미연결 상태의 디바이스 정보를 시뮬레이션.
     * R1 요구사항: 미연결 시 빈값 표시 테스트용.
     */
    fun simulateWifiDeviceInfoDisconnected() {
        wifiDeviceInfo.value = IncomingMessage.WifiDeviceInfo(
            wifiConnected = false,
            ssid = "",
            ip = "",
            signal = 0,
            security = "",
            frequency = "",
            hostname = "emotionalchat",
            mac = "B8:27:EB:00:00:00"
        )
    }

    /**
     * Wi-Fi 스캔 결과를 시뮬레이션.
     *
     * 사용 예:
     * ```kotlin
     * mockRepo.simulateWifiScanResult(
     *     listOf(
     *         WifiNetwork("HomeWifi", -45, 4, "WPA2", "5GHz", false),
     *         WifiNetwork("OpenHotspot", -65, 3, "open", "2.4GHz", false)
     *     )
     * )
     * ```
     */
    suspend fun simulateWifiScanResult(networks: List<WifiNetwork>) {
        _wifiScanResult.emit(IncomingMessage.WifiScanResult(networks = networks))
    }

    /**
     * 기본 테스트용 Wi-Fi 스캔 결과를 시뮬레이션 (3개 네트워크).
     */
    suspend fun simulateWifiScanResultDefault() {
        simulateWifiScanResult(
            listOf(
                WifiNetwork(
                    ssid = "HomeNetwork",
                    signal = -45,
                    signalBars = 4,
                    security = "WPA2",
                    frequency = "5GHz",
                    connected = false
                ),
                WifiNetwork(
                    ssid = "OfficeWifi",
                    signal = -72,
                    signalBars = 2,
                    security = "WPA2",
                    frequency = "2.4GHz",
                    connected = true
                ),
                WifiNetwork(
                    ssid = "OpenHotspot",
                    signal = -65,
                    signalBars = 3,
                    security = "open",
                    frequency = "2.4GHz",
                    connected = false
                )
            )
        )
    }

    /**
     * Wi-Fi 연결 수락 확인을 시뮬레이션.
     */
    suspend fun simulateWifiConnectAck(ssid: String, accepted: Boolean = true) {
        _wifiConnectAck.emit(IncomingMessage.WifiConnectAck(ssid = ssid, accepted = accepted))
    }

    /**
     * Wi-Fi 연결 진행 상황을 시뮬레이션.
     *
     * 사용 예 (단계별 순차 시뮬레이션):
     * ```kotlin
     * mockRepo.simulateWifiStatus("HomeNetwork", "connecting", "연결 시도 중...")
     * mockRepo.simulateWifiStatus("HomeNetwork", "authenticating", "인증 진행 중...")
     * mockRepo.simulateWifiStatus("HomeNetwork", "obtaining_ip", "IP 주소 획득 중...")
     * mockRepo.simulateWifiStatus("HomeNetwork", "connected", "연결 성공", ip = "192.168.1.100", internet = true)
     * ```
     */
    suspend fun simulateWifiStatus(
        ssid: String,
        phase: String,
        message: String,
        ip: String = "",
        internet: Boolean = false,
        errorCode: String = ""
    ) {
        _wifiStatus.emit(
            IncomingMessage.WifiStatus(
                ssid = ssid,
                phase = phase,
                message = message,
                ip = ip,
                internet = internet,
                errorCode = errorCode
            )
        )
    }

    /**
     * Wi-Fi 연결 성공 시나리오 전체를 시뮬레이션.
     * A2, A3 팀이 성공 플로우 테스트 시 한 번에 호출 가능.
     */
    suspend fun simulateWifiConnectSuccess(ssid: String, ip: String = "192.168.1.100") {
        simulateWifiConnectAck(ssid, accepted = true)
        simulateWifiStatus(ssid, "connecting", "연결 시도 중...")
        simulateWifiStatus(ssid, "authenticating", "인증 진행 중...")
        simulateWifiStatus(ssid, "obtaining_ip", "IP 주소 획득 중...")
        simulateWifiStatus(ssid, "testing_internet", "인터넷 연결 테스트 중...")
        simulateWifiStatus(ssid, "connected", "Wi-Fi 연결 성공", ip = ip, internet = true)
    }

    /**
     * Wi-Fi 연결 실패 시나리오를 시뮬레이션.
     * A2, A3 팀이 실패 플로우 테스트 시 한 번에 호출 가능.
     */
    suspend fun simulateWifiConnectFailure(
        ssid: String,
        errorCode: String = "WRONG_PASSWORD",
        message: String = "비밀번호가 올바르지 않습니다"
    ) {
        simulateWifiConnectAck(ssid, accepted = true)
        simulateWifiStatus(ssid, "connecting", "연결 시도 중...")
        simulateWifiStatus(ssid, "failed", message, errorCode = errorCode)
    }
}
```

> **줄 수 확인**: 수정 후 파일은 약 200줄로 600줄 제한 이내이다.

---

## 8. 테스트 코드 — `WifiProtocolTest.kt`

**파일 위치**: `android/app/src/test/java/com/emotionalchat/bluetooth/WifiProtocolTest.kt`

기존 `MessageProtocolTest.kt`에 추가하는 방식도 가능하지만, Wi-Fi 관련 테스트가 많아질 것을 고려하여 **별도 파일로 분리**한다.

```kotlin
package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.OutgoingMessage
import com.emotionalchat.data.model.WifiNetwork
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

/**
 * Wi-Fi 관련 신규 메시지 타입의 직렬화/역직렬화 테스트.
 * MASTER-PLAN Section 3의 프로토콜 계약 준수 여부를 검증한다.
 */
class WifiProtocolTest {

    private lateinit var protocol: MessageProtocol

    @Before
    fun setUp() {
        protocol = MessageProtocol()
    }

    // =============================================
    // serialize() — 신규 OutgoingMessage 테스트
    // =============================================

    @Test
    fun `WifiScanRequest를 JSON으로 직렬화한다`() {
        val message = OutgoingMessage.WifiScanRequest
        val json = protocol.serialize(message)

        assertEquals("""{"type":"wifi_scan_request"}""", json)
        assertFalse("줄바꿈이 없어야 한다", json.contains("\n"))
    }

    @Test
    fun `WifiConnectRequest를 JSON으로 직렬화한다 - 보안 네트워크`() {
        val message = OutgoingMessage.WifiConnectRequest(ssid = "HomeNetwork", password = "mypassword123")
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"type\":\"wifi_connect_request\""))
        assertTrue(json.contains("\"ssid\":\"HomeNetwork\""))
        assertTrue(json.contains("\"password\":\"mypassword123\""))
        assertFalse(json.contains("\n"))
    }

    @Test
    fun `WifiConnectRequest를 JSON으로 직렬화한다 - 오픈 네트워크`() {
        val message = OutgoingMessage.WifiConnectRequest(ssid = "OpenHotspot", password = "")
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"type\":\"wifi_connect_request\""))
        assertTrue(json.contains("\"ssid\":\"OpenHotspot\""))
        assertTrue(json.contains("\"password\":\"\""))
    }

    @Test
    fun `WifiConnectRequest에 한글 SSID가 포함되어도 직렬화된다`() {
        val message = OutgoingMessage.WifiConnectRequest(ssid = "집와이파이", password = "pw1234")
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"ssid\":\"집와이파이\""))
    }

    // =============================================
    // deserialize() — wifi_device_info 테스트
    // =============================================

    @Test
    fun `wifi_device_info를 WifiDeviceInfo로 역직렬화한다 - 연결됨`() {
        val json = """
            {
              "type": "wifi_device_info",
              "wifi_connected": true,
              "ssid": "CurrentNetwork",
              "ip": "192.168.1.100",
              "signal": -52,
              "security": "WPA2",
              "frequency": "5GHz",
              "hostname": "emotionalchat",
              "mac": "B8:27:EB:xx:xx:xx"
            }
        """.trimIndent()

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiDeviceInfo)
        val info = result as IncomingMessage.WifiDeviceInfo
        assertTrue(info.wifiConnected)
        assertEquals("CurrentNetwork", info.ssid)
        assertEquals("192.168.1.100", info.ip)
        assertEquals(-52, info.signal)
        assertEquals("WPA2", info.security)
        assertEquals("5GHz", info.frequency)
        assertEquals("emotionalchat", info.hostname)
        assertEquals("B8:27:EB:xx:xx:xx", info.mac)
    }

    @Test
    fun `wifi_device_info를 WifiDeviceInfo로 역직렬화한다 - 미연결`() {
        val json = """
            {
              "type": "wifi_device_info",
              "wifi_connected": false,
              "ssid": "",
              "ip": "",
              "signal": 0,
              "security": "",
              "frequency": "",
              "hostname": "emotionalchat",
              "mac": "B8:27:EB:xx:xx:xx"
            }
        """.trimIndent()

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiDeviceInfo)
        val info = result as IncomingMessage.WifiDeviceInfo
        assertFalse(info.wifiConnected)
        assertEquals("", info.ssid)
        assertEquals("", info.ip)
        assertEquals(0, info.signal)
    }

    @Test
    fun `wifi_device_info에서 선택적 필드 누락 시 기본값 처리`() {
        val json = """{"type":"wifi_device_info","wifi_connected":false}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiDeviceInfo)
        val info = result as IncomingMessage.WifiDeviceInfo
        assertFalse(info.wifiConnected)
        assertEquals("", info.ssid)
        assertEquals("", info.ip)
        assertEquals(0, info.signal)
        assertEquals("", info.security)
        assertEquals("", info.frequency)
        assertEquals("", info.hostname)
        assertEquals("", info.mac)
    }

    // =============================================
    // deserialize() — wifi_scan_result 테스트
    // =============================================

    @Test
    fun `wifi_scan_result를 WifiScanResult로 역직렬화한다`() {
        val json = """
            {
              "type": "wifi_scan_result",
              "networks": [
                {
                  "ssid": "HomeNetwork",
                  "signal": -45,
                  "signal_bars": 4,
                  "security": "WPA2",
                  "frequency": "5GHz",
                  "connected": false
                },
                {
                  "ssid": "OfficeWifi",
                  "signal": -72,
                  "signal_bars": 2,
                  "security": "WPA2",
                  "frequency": "2.4GHz",
                  "connected": true
                }
              ]
            }
        """.trimIndent()

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiScanResult)
        val scanResult = result as IncomingMessage.WifiScanResult
        assertEquals(2, scanResult.networks.size)

        val first = scanResult.networks[0]
        assertEquals("HomeNetwork", first.ssid)
        assertEquals(-45, first.signal)
        assertEquals(4, first.signalBars)
        assertEquals("WPA2", first.security)
        assertEquals("5GHz", first.frequency)
        assertFalse(first.connected)

        val second = scanResult.networks[1]
        assertEquals("OfficeWifi", second.ssid)
        assertEquals(-72, second.signal)
        assertEquals(2, second.signalBars)
        assertTrue(second.connected)
    }

    @Test
    fun `wifi_scan_result에 오픈 네트워크도 역직렬화된다`() {
        val json = """
            {
              "type": "wifi_scan_result",
              "networks": [
                {
                  "ssid": "OpenHotspot",
                  "signal": -65,
                  "signal_bars": 3,
                  "security": "open",
                  "frequency": "2.4GHz",
                  "connected": false
                }
              ]
            }
        """.trimIndent()

        val result = protocol.deserialize(json)
        val scanResult = result as IncomingMessage.WifiScanResult
        assertEquals("open", scanResult.networks[0].security)
    }

    @Test
    fun `wifi_scan_result에 빈 networks 배열도 역직렬화된다`() {
        val json = """{"type":"wifi_scan_result","networks":[]}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiScanResult)
        val scanResult = result as IncomingMessage.WifiScanResult
        assertTrue(scanResult.networks.isEmpty())
    }

    @Test
    fun `wifi_scan_result에 networks 필드 누락 시 빈 리스트로 처리`() {
        val json = """{"type":"wifi_scan_result"}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiScanResult)
        val scanResult = result as IncomingMessage.WifiScanResult
        assertTrue(scanResult.networks.isEmpty())
    }

    // =============================================
    // deserialize() — wifi_connect_ack 테스트
    // =============================================

    @Test
    fun `wifi_connect_ack를 WifiConnectAck로 역직렬화한다 - 수락`() {
        val json = """{"type":"wifi_connect_ack","ssid":"HomeNetwork","accepted":true}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiConnectAck)
        val ack = result as IncomingMessage.WifiConnectAck
        assertEquals("HomeNetwork", ack.ssid)
        assertTrue(ack.accepted)
    }

    @Test
    fun `wifi_connect_ack를 WifiConnectAck로 역직렬화한다 - 거절`() {
        val json = """{"type":"wifi_connect_ack","ssid":"","accepted":false}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiConnectAck)
        val ack = result as IncomingMessage.WifiConnectAck
        assertFalse(ack.accepted)
    }

    // =============================================
    // deserialize() — wifi_status 테스트
    // =============================================

    @Test
    fun `wifi_status를 WifiStatus로 역직렬화한다 - connecting 단계`() {
        val json = """
            {
              "type": "wifi_status",
              "ssid": "HomeNetwork",
              "phase": "connecting",
              "message": "연결 시도 중..."
            }
        """.trimIndent()

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiStatus)
        val status = result as IncomingMessage.WifiStatus
        assertEquals("HomeNetwork", status.ssid)
        assertEquals("connecting", status.phase)
        assertEquals("연결 시도 중...", status.message)
        assertEquals("", status.ip)
        assertFalse(status.internet)
        assertEquals("", status.errorCode)
    }

    @Test
    fun `wifi_status를 WifiStatus로 역직렬화한다 - connected 단계`() {
        val json = """
            {
              "type": "wifi_status",
              "ssid": "HomeNetwork",
              "phase": "connected",
              "ip": "192.168.1.100",
              "internet": true,
              "message": "Wi-Fi 연결 성공, 인터넷 사용 가능"
            }
        """.trimIndent()

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiStatus)
        val status = result as IncomingMessage.WifiStatus
        assertEquals("connected", status.phase)
        assertEquals("192.168.1.100", status.ip)
        assertTrue(status.internet)
    }

    @Test
    fun `wifi_status를 WifiStatus로 역직렬화한다 - failed 단계`() {
        val json = """
            {
              "type": "wifi_status",
              "ssid": "HomeNetwork",
              "phase": "failed",
              "error_code": "WRONG_PASSWORD",
              "message": "비밀번호가 올바르지 않습니다"
            }
        """.trimIndent()

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiStatus)
        val status = result as IncomingMessage.WifiStatus
        assertEquals("failed", status.phase)
        assertEquals("WRONG_PASSWORD", status.errorCode)
        assertEquals("비밀번호가 올바르지 않습니다", status.message)
    }

    @Test
    fun `wifi_status의 모든 phase 값이 역직렬화된다`() {
        val phases = listOf(
            "scanning", "connecting", "authenticating",
            "obtaining_ip", "testing_internet", "connected",
            "failed", "disconnected"
        )

        phases.forEach { phase ->
            val json = """{"type":"wifi_status","ssid":"Test","phase":"$phase","message":"테스트"}"""
            val result = protocol.deserialize(json)

            assertTrue("phase='$phase' 역직렬화 실패", result is IncomingMessage.WifiStatus)
            val status = result as IncomingMessage.WifiStatus
            assertEquals(phase, status.phase)
        }
    }

    @Test
    fun `wifi_status에서 선택적 필드 누락 시 기본값 처리`() {
        val json = """{"type":"wifi_status","ssid":"Test","phase":"connecting","message":""}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiStatus)
        val status = result as IncomingMessage.WifiStatus
        assertEquals("", status.ip)
        assertFalse(status.internet)
        assertEquals("", status.errorCode)
    }

    // =============================================
    // 통합 테스트 — 기존 타입과 공존 확인
    // =============================================

    @Test
    fun `기존 ping 타입은 여전히 정상 역직렬화된다`() {
        val json = """{"type":"ping"}"""
        val result = protocol.deserialize(json)
        assertTrue(result is IncomingMessage.Ping)
    }

    @Test
    fun `기존 status 타입은 여전히 정상 역직렬화된다`() {
        val json = """{"type":"status","state":"idle","mic":false,"bt":true}"""
        val result = protocol.deserialize(json)
        assertTrue(result is IncomingMessage.Status)
    }

    @Test
    fun `신규 Wi-Fi 타입이 unknown으로 분류되지 않는다`() {
        val wifiTypes = listOf(
            """{"type":"wifi_device_info","wifi_connected":false}""",
            """{"type":"wifi_scan_result","networks":[]}""",
            """{"type":"wifi_connect_ack","ssid":"Test","accepted":true}""",
            """{"type":"wifi_status","ssid":"Test","phase":"connecting","message":""}"""
        )

        wifiTypes.forEach { json ->
            val result = protocol.deserialize(json)
            assertFalse(
                "Wi-Fi 타입이 Unknown으로 분류됨: $json",
                result is IncomingMessage.Unknown
            )
        }
    }
}
```

> **줄 수 확인**: 약 280줄로 600줄 제한 이내이다.

---

## 9. 완료 기준 체크리스트

### 9.1 코드 완성도

- [ ] `BtMessage.kt`: `OutgoingMessage.WifiScanRequest`, `WifiConnectRequest` 추가
- [ ] `BtMessage.kt`: `IncomingMessage.WifiDeviceInfo`, `WifiScanResult`, `WifiConnectAck`, `WifiStatus` 추가
- [ ] `BtMessage.kt`: `WifiNetwork` data class 추가
- [ ] `BtMessage.kt`: `IncomingMessage.fromJson()` Wi-Fi 타입 분기 추가
- [ ] `IBluetoothRepository.kt`: 4개 Wi-Fi Flow 선언 추가
- [ ] `IBluetoothRepository.kt`: `sendWifiScanRequest()`, `sendWifiConnectRequest()` 선언 추가
- [ ] `MessageProtocol.kt`: `serialize()` Wi-Fi 발신 타입 처리 추가
- [ ] `MessageProtocol.kt`: `deserialize()` Wi-Fi 수신 타입 처리 추가
- [ ] `BluetoothRepository.kt`: 4개 Wi-Fi MutableStateFlow/MutableSharedFlow 선언
- [ ] `BluetoothRepository.kt`: `processIncomingMessage()` Wi-Fi 분기 추가
- [ ] `BluetoothRepository.kt`: `sendWifiScanRequest()`, `sendWifiConnectRequest()` 구현
- [ ] `MockBluetoothRepository.kt`: 신규 인터페이스 항목 전부 구현
- [ ] `MockBluetoothRepository.kt`: `simulate*` 헬퍼 메서드 추가

### 9.2 테스트 완성도

- [ ] `WifiProtocolTest.kt` 신규 파일 작성
- [ ] `WifiScanRequest` 직렬화 테스트 통과
- [ ] `WifiConnectRequest` 직렬화 테스트 통과 (보안망 + 오픈 네트워크)
- [ ] `wifi_device_info` 역직렬화 테스트 통과 (연결됨 + 미연결)
- [ ] `wifi_scan_result` 역직렬화 테스트 통과 (다수 네트워크 + 빈 배열)
- [ ] `wifi_connect_ack` 역직렬화 테스트 통과 (수락 + 거절)
- [ ] `wifi_status` 역직렬화 테스트 통과 (8가지 phase 전부)
- [ ] 기존 타입(ping, status 등)이 여전히 정상 동작함을 확인

### 9.3 인터페이스 계약 준수

- [ ] JSON 필드명 `wifi_connected` → Kotlin `wifiConnected` (camelCase 변환 확인)
- [ ] JSON 필드명 `signal_bars` → Kotlin `signalBars` 변환 확인
- [ ] JSON 필드명 `error_code` → Kotlin `errorCode` 변환 확인
- [ ] `wifiDeviceInfo`가 `StateFlow`임을 확인 (최신값 유지, replay 필요 없음)
- [ ] `wifiScanResult`, `wifiConnectAck`, `wifiStatus`가 `SharedFlow`임을 확인

### 9.4 A2, A3 팀 독립 작업 가능 여부 확인

- [ ] `MockBluetoothRepository.simulateWifiDeviceInfo()` 동작 확인
- [ ] `MockBluetoothRepository.simulateWifiScanResultDefault()` 동작 확인
- [ ] `MockBluetoothRepository.simulateWifiConnectSuccess()` 동작 확인
- [ ] `MockBluetoothRepository.simulateWifiConnectFailure()` 동작 확인
- [ ] A2 팀에 Mock 사용 방법 전달 완료

### 9.5 파일 줄 수 확인

- [ ] `BtMessage.kt` ≤ 600줄
- [ ] `IBluetoothRepository.kt` ≤ 600줄
- [ ] `MessageProtocol.kt` ≤ 600줄
- [ ] `BluetoothRepository.kt` ≤ 600줄 (초과 시 Wi-Fi 메서드 분리 파일로 이동)
- [ ] `MockBluetoothRepository.kt` ≤ 600줄
- [ ] `WifiProtocolTest.kt` ≤ 600줄

---

## 10. A2, A3 팀에 전달할 사용 가이드

A1 팀 작업 완료 후 A2, A3 팀에 아래 내용을 전달한다.

### A2 팀 (ViewModel)이 사용할 패턴

```kotlin
// SettingsViewModel에서 Wi-Fi Flow 수집 예시
class SettingsViewModel(
    private val btRepo: IBluetoothRepository
) : ViewModel() {

    // StateFlow — 블루투스 연결 직후 자동으로 최신값 보유
    val wifiDeviceInfo = btRepo.wifiDeviceInfo
        .stateIn(viewModelScope, SharingStarted.Eagerly, null)

    // SharedFlow 수집 — collect로 이벤트 처리
    init {
        viewModelScope.launch {
            btRepo.wifiScanResult.collect { result ->
                // 스캔 결과 처리
            }
        }
        viewModelScope.launch {
            btRepo.wifiStatus.collect { status ->
                // 진행 상황 처리
            }
        }
    }

    // Wi-Fi 스캔 요청
    fun requestWifiScan() {
        viewModelScope.launch {
            btRepo.sendWifiScanRequest()
        }
    }

    // Wi-Fi 연결 요청
    fun connectToWifi(ssid: String, password: String) {
        viewModelScope.launch {
            btRepo.sendWifiConnectRequest(ssid, password)
        }
    }
}
```

### A2 팀 ViewModel 테스트에서 Mock 사용 예시

```kotlin
@Test
fun `Wi-Fi 스캔 결과 수신 시 UI 상태가 업데이트된다`() = runTest {
    val mockRepo = MockBluetoothRepository()
    val viewModel = SettingsViewModel(mockRepo)

    // 수집 시작
    val scanResults = mutableListOf<IncomingMessage.WifiScanResult>()
    val job = launch { viewModel.wifiScanResult.toList(scanResults) }

    // 스캔 결과 시뮬레이션
    mockRepo.simulateWifiScanResultDefault()

    // 검증
    assertEquals(1, scanResults.size)
    assertEquals(3, scanResults[0].networks.size)

    job.cancel()
}
```
