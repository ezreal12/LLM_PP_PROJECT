# A2 팀 구현 플랜 — ViewModel 레이어

> **작성일**: 2026-03-09
> **버전**: v1.0
> **담당 팀**: A2 (Android ViewModel 레이어)
> **기준 문서**: `MASTER-PLAN.md` v1.0

---

## 1. 구현 목표 및 범위

### 1.1 담당 파일

| 파일 | 작업 유형 |
|------|---------|
| `android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt` | 기존 수정 |
| `android/app/src/test/java/com/emotionalchat/viewmodel/SettingsViewModelTest.kt` | 기존 수정 (신규 테스트 추가) |

### 1.2 구현 목표

MASTER-PLAN의 5가지 요구사항 중 ViewModel이 담당하는 비즈니스 로직을 구현한다.

| 요구사항 | ViewModel 담당 역할 |
|---------|-----------------|
| R1: RPi Wi-Fi 정보 표시 | `wifiDeviceInfo` StateFlow로 상태 노출 |
| R2: 스캔 요청 + 결과 수신 | `requestWifiScan()` + `wifiNetworks` StateFlow |
| R3: 연결 요청 | `connectToWifi(ssid, password)` |
| R4: 실시간 진행 피드백 | `wifiConnectPhase`, `wifiConnectMessage` StateFlow |
| R5: 연결 완료/실패 표시 | `wifiConnectPhase == "connected"/"failed"` + `wifiConnectError` |

### 1.3 범위 외

- A1 팀 담당: `IBluetoothRepository` 인터페이스 확장, 신규 데이터 클래스 정의, `BluetoothRepository` 구현
- A3 팀 담당: `SettingsScreen.kt` UI 컴포저블
- 이 플랜은 ViewModel 로직과 테스트만 다룬다

---

## 2. 독립 개발 전략

### 2.1 핵심 원칙

A2 팀은 A1 팀의 구현체가 없어도 작업한다. MASTER-PLAN Section 4.2의 인터페이스 계약을 기준으로 `MockBluetoothRepository`에 신규 인터페이스를 직접 추가하여 테스트를 작성한다. A1 팀 완성 후 실제 `IBluetoothRepository`와 `BluetoothRepository`로 자동 교체된다.

### 2.2 작업 전제

A2 팀이 직접 정의하는 타입 (A1 팀 완성 전까지 임시 정의):

```kotlin
// 위치: android/app/src/test/java/com/emotionalchat/viewmodel/WifiTestModels.kt
// 또는 SettingsViewModelTest.kt 상단에 임시 정의
// A1 팀 완성 후 BtMessage.kt로 이전됨

data class WifiDeviceInfo(
    val wifiConnected: Boolean,
    val ssid: String,
    val ip: String,
    val signal: Int,
    val signalBars: Int,
    val security: String,
    val frequency: String,
    val hostname: String,
    val mac: String
)

data class WifiNetwork(
    val ssid: String,
    val signal: Int,
    val signalBars: Int,
    val security: String,
    val frequency: String,
    val connected: Boolean
)

data class WifiScanResult(val networks: List<WifiNetwork>)

data class WifiConnectAck(val ssid: String, val accepted: Boolean)

data class WifiStatus(
    val ssid: String,
    val phase: String,
    val message: String,
    val ip: String = "",
    val internet: Boolean = false,
    val errorCode: String = ""
)
```

### 2.3 MockBluetoothRepository 확장 방법

기존 `MockBluetoothRepository`를 직접 수정하지 않고, 테스트 파일 내에서 서브클래스로 확장한다.

```
MockBluetoothRepository (기존, A1 팀 소유)
    ↑ extends
WifiMockBluetoothRepository (A2 팀이 테스트에 추가)
    → 신규 Flow와 suspend fun 오버라이드 포함
```

---

## 3. 현재 `SettingsViewModel.kt` 구조 분석

### 3.1 파일 구조 (143줄)

```
SettingsViewModel (class)
├── companion object: TAG = "SettingsVM"
├── val settings: StateFlow<AppSettings>         ← SettingsRepository에서 노출
├── val saveStatus: StateFlow<SaveStatus>        ← MutableStateFlow(_saveStatus)
├── val pendingChanges: Map<String, String>      ← mutableMapOf(_pendingChanges)
├── init {}
│   ├── btRepo.settingsResponse.collect → applyRemoteSettings
│   └── btRepo.settingAcks.collect → 실패 시 ERROR 상태
├── fun updateSetting(key, value)                ← 로컬 반영 + pendingChanges 추가
├── fun saveAllSettings()                        ← pendingChanges 전체 전송
├── fun loadFromDevice()                         ← 전체 설정 요청
└── fun resetSaveStatus()                        ← IDLE 리셋

SaveStatus (enum): IDLE, SAVING, SUCCESS, ERROR
```

### 3.2 의존성

- `SettingsRepository`: 설정 관리 (로컬 저장 + 원격 동기화)
- `IBluetoothRepository`: 블루투스 통신 추상화

### 3.3 기존 코드 패턴 분석

**StateFlow 노출 패턴:**
```kotlin
private val _saveStatus = MutableStateFlow(SaveStatus.IDLE)
val saveStatus: StateFlow<SaveStatus> = _saveStatus.asStateFlow()
```

**init 블록에서 Flow collect 패턴:**
```kotlin
init {
    viewModelScope.launch {
        btRepo.someFlow.collect { value ->
            // 상태 업데이트
        }
    }
}
```

**suspend fun 호출 패턴:**
```kotlin
fun someAction() {
    viewModelScope.launch {
        try {
            btRepo.sendSomething()
        } catch (e: Exception) {
            Log.w(TAG, "...")
        }
    }
}
```

### 3.4 추가 시 주의사항

- 기존 `init {}` 블록에 새 `viewModelScope.launch { }` 코루틴을 추가한다 (기존 코루틴 수정 금지)
- 파일 600줄 제한: 현재 143줄 → 추가 후 예상 약 280줄 (여유 있음)
- `TAG = "SettingsVM"` 그대로 사용

---

## 4. `SettingsViewModel.kt` 수정 스펙

### 4.1 추가할 import

```kotlin
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.MutableSharedFlow
```

A1 팀이 BtMessage.kt에 정의할 신규 데이터 클래스 import (A1 완성 후 추가):
```kotlin
import com.emotionalchat.bluetooth.WifiDeviceInfo
import com.emotionalchat.bluetooth.WifiNetwork
import com.emotionalchat.bluetooth.WifiScanResult
import com.emotionalchat.bluetooth.WifiConnectAck
import com.emotionalchat.bluetooth.WifiStatus
```

### 4.2 신규 UI 상태 정의

`SettingsViewModel.kt` 파일 하단 (`SaveStatus` enum 아래)에 추가:

```kotlin
/**
 * Wi-Fi 연결 단계를 나타내는 sealed class.
 * null이면 연결 시도 없음 / 대기 중 상태.
 */
sealed class WifiConnectPhase {
    /** 연결 요청 수락 확인 대기 중 */
    object AwaitingAck : WifiConnectPhase()
    /** 연결 진행 중 (connecting, authenticating, obtaining_ip, testing_internet) */
    data class InProgress(val phase: String, val message: String) : WifiConnectPhase()
    /** 연결 완료 */
    data class Connected(val ip: String, val internet: Boolean, val message: String) : WifiConnectPhase()
    /** 연결 실패 */
    data class Failed(val errorCode: String, val message: String) : WifiConnectPhase()
}
```

### 4.3 SettingsViewModel 클래스에 추가할 프로퍼티

기존 `val pendingChanges` 선언 이후에 추가:

```kotlin
// ──────────────────────────────────────────────────────────────
// Wi-Fi 관련 상태
// ──────────────────────────────────────────────────────────────

private val _wifiDeviceInfo = MutableStateFlow<WifiDeviceInfo?>(null)
/**
 * 블루투스 연결 직후 RPi로부터 수신한 현재 Wi-Fi + 디바이스 정보.
 * null이면 아직 수신 전.
 */
val wifiDeviceInfo: StateFlow<WifiDeviceInfo?> = _wifiDeviceInfo.asStateFlow()

private val _wifiNetworks = MutableStateFlow<List<WifiNetwork>>(emptyList())
/**
 * 가장 최근 Wi-Fi 스캔 결과 네트워크 목록.
 * 스캔 전이면 빈 목록.
 */
val wifiNetworks: StateFlow<List<WifiNetwork>> = _wifiNetworks.asStateFlow()

private val _isScanning = MutableStateFlow(false)
/**
 * Wi-Fi 스캔 진행 중 여부.
 */
val isScanning: StateFlow<Boolean> = _isScanning.asStateFlow()

private val _wifiConnectPhase = MutableStateFlow<WifiConnectPhase?>(null)
/**
 * 현재 Wi-Fi 연결 단계.
 * null이면 연결 시도 없음 / 대기 중.
 */
val wifiConnectPhase: StateFlow<WifiConnectPhase?> = _wifiConnectPhase.asStateFlow()
```

### 4.4 init 블록에 추가할 코루틴

기존 `init {}` 블록 내 마지막 코루틴 `btRepo.settingAcks.collect { ... }` 이후에 추가:

```kotlin
// wifi_device_info 수신 → 현재 Wi-Fi 정보 상태 업데이트
viewModelScope.launch {
    btRepo.wifiDeviceInfo.collect { info ->
        _wifiDeviceInfo.value = info
        Log.d(TAG, "Wi-Fi 디바이스 정보 수신: ssid=${info?.ssid}, connected=${info?.wifiConnected}")
    }
}

// wifi_scan_result 수신 → 네트워크 목록 업데이트 + 스캔 완료 처리
viewModelScope.launch {
    btRepo.wifiScanResult.collect { result ->
        _wifiNetworks.value = result.networks
        _isScanning.value = false
        Log.d(TAG, "Wi-Fi 스캔 결과 수신: ${result.networks.size}개 네트워크")
    }
}

// wifi_connect_ack 수신 → 연결 요청 수락 확인
viewModelScope.launch {
    btRepo.wifiConnectAck.collect { ack ->
        if (!ack.accepted) {
            Log.w(TAG, "Wi-Fi 연결 요청 거부됨: ssid=${ack.ssid}")
            _wifiConnectPhase.value = WifiConnectPhase.Failed(
                errorCode = "REQUEST_REJECTED",
                message = "연결 요청이 거부되었습니다"
            )
        } else {
            Log.d(TAG, "Wi-Fi 연결 요청 수락: ssid=${ack.ssid}")
        }
    }
}

// wifi_status 수신 → 실시간 연결 진행 상황 업데이트
viewModelScope.launch {
    btRepo.wifiStatus.collect { status ->
        handleWifiStatus(status)
    }
}
```

### 4.5 신규 public 함수

기존 `resetSaveStatus()` 이후에 추가:

```kotlin
/**
 * RPi에 Wi-Fi 스캔을 요청한다.
 * 스캔 중에는 isScanning이 true가 된다.
 * 결과는 wifiNetworks StateFlow로 수신된다.
 */
fun requestWifiScan() {
    viewModelScope.launch {
        _isScanning.value = true
        try {
            btRepo.sendWifiScanRequest()
            Log.d(TAG, "Wi-Fi 스캔 요청 전송 완료")
        } catch (e: Exception) {
            Log.w(TAG, "Wi-Fi 스캔 요청 실패: ${e.message}")
            _isScanning.value = false
        }
    }
}

/**
 * RPi에 Wi-Fi 연결을 요청한다.
 * 오픈 네트워크의 경우 password에 빈 문자열을 전달한다.
 * 진행 상황은 wifiConnectPhase StateFlow로 수신된다.
 *
 * @param ssid 연결할 네트워크 SSID
 * @param password 비밀번호 (오픈 네트워크이면 "")
 */
fun connectToWifi(ssid: String, password: String) {
    viewModelScope.launch {
        _wifiConnectPhase.value = WifiConnectPhase.AwaitingAck
        try {
            btRepo.sendWifiConnectRequest(ssid, password)
            Log.d(TAG, "Wi-Fi 연결 요청 전송 완료: ssid=$ssid")
        } catch (e: Exception) {
            Log.w(TAG, "Wi-Fi 연결 요청 전송 실패: ${e.message}")
            _wifiConnectPhase.value = WifiConnectPhase.Failed(
                errorCode = "SEND_FAILED",
                message = "연결 요청 전송에 실패했습니다"
            )
        }
    }
}

/**
 * wifiConnectPhase를 null로 리셋한다.
 * 연결 완료/실패 다이얼로그 닫기 등 UI 상태 초기화 시 사용한다.
 */
fun resetWifiConnectPhase() {
    _wifiConnectPhase.value = null
}
```

### 4.6 신규 private 함수

`resetWifiConnectPhase()` 이후에 추가:

```kotlin
/**
 * wifi_status 메시지를 처리하여 wifiConnectPhase를 업데이트한다.
 */
private fun handleWifiStatus(status: WifiStatus) {
    Log.d(TAG, "Wi-Fi 상태 수신: phase=${status.phase}, ssid=${status.ssid}, msg=${status.message}")
    _wifiConnectPhase.value = when (status.phase) {
        "connecting",
        "authenticating",
        "obtaining_ip",
        "testing_internet" -> WifiConnectPhase.InProgress(
            phase = status.phase,
            message = status.message
        )
        "connected" -> {
            // 연결 완료 → wifiDeviceInfo 갱신을 위해 별도 요청 불필요
            // (RPi가 다음 연결 시 wifi_device_info를 재전송하지 않으므로 로컬 업데이트)
            WifiConnectPhase.Connected(
                ip = status.ip,
                internet = status.internet,
                message = status.message
            )
        }
        "failed" -> WifiConnectPhase.Failed(
            errorCode = status.errorCode,
            message = status.message
        )
        "disconnected" -> {
            Log.d(TAG, "Wi-Fi 연결 해제됨: ssid=${status.ssid}")
            null // 연결 해제는 phase 상태 초기화
        }
        else -> {
            Log.w(TAG, "알 수 없는 Wi-Fi 상태 phase: ${status.phase}")
            WifiConnectPhase.InProgress(phase = status.phase, message = status.message)
        }
    }
}
```

### 4.7 최종 `SettingsViewModel.kt` 전체 코드

```kotlin
package com.emotionalchat.viewmodel

import android.util.Log
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.emotionalchat.bluetooth.IBluetoothRepository
import com.emotionalchat.bluetooth.WifiConnectAck
import com.emotionalchat.bluetooth.WifiDeviceInfo
import com.emotionalchat.bluetooth.WifiNetwork
import com.emotionalchat.bluetooth.WifiScanResult
import com.emotionalchat.bluetooth.WifiStatus
import com.emotionalchat.data.model.AppSettings
import com.emotionalchat.data.repository.SettingsRepository
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/**
 * 설정 화면의 UI 상태를 관리하는 ViewModel.
 * SettingsRepository를 통해 설정을 관리하며, 블루투스 통신으로 디바이스와 동기화한다.
 * Wi-Fi 스캔·연결·실시간 피드백 기능을 포함한다.
 */
class SettingsViewModel(
    private val settingsRepo: SettingsRepository,
    private val btRepo: IBluetoothRepository
) : ViewModel() {

    companion object {
        private const val TAG = "SettingsVM"
    }

    /** 현재 설정 */
    val settings: StateFlow<AppSettings> = settingsRepo.settings

    private val _saveStatus = MutableStateFlow(SaveStatus.IDLE)
    /** 저장 상태 */
    val saveStatus: StateFlow<SaveStatus> = _saveStatus.asStateFlow()

    private val _pendingChanges = mutableMapOf<String, String>()
    /** 아직 저장되지 않은 변경사항 */
    val pendingChanges: Map<String, String> get() = _pendingChanges.toMap()

    // ──────────────────────────────────────────────────────────────
    // Wi-Fi 관련 상태
    // ──────────────────────────────────────────────────────────────

    private val _wifiDeviceInfo = MutableStateFlow<WifiDeviceInfo?>(null)
    /**
     * 블루투스 연결 직후 RPi로부터 수신한 현재 Wi-Fi + 디바이스 정보.
     * null이면 아직 수신 전.
     */
    val wifiDeviceInfo: StateFlow<WifiDeviceInfo?> = _wifiDeviceInfo.asStateFlow()

    private val _wifiNetworks = MutableStateFlow<List<WifiNetwork>>(emptyList())
    /**
     * 가장 최근 Wi-Fi 스캔 결과 네트워크 목록.
     * 스캔 전이면 빈 목록.
     */
    val wifiNetworks: StateFlow<List<WifiNetwork>> = _wifiNetworks.asStateFlow()

    private val _isScanning = MutableStateFlow(false)
    /**
     * Wi-Fi 스캔 진행 중 여부.
     */
    val isScanning: StateFlow<Boolean> = _isScanning.asStateFlow()

    private val _wifiConnectPhase = MutableStateFlow<WifiConnectPhase?>(null)
    /**
     * 현재 Wi-Fi 연결 단계.
     * null이면 연결 시도 없음 / 대기 중.
     */
    val wifiConnectPhase: StateFlow<WifiConnectPhase?> = _wifiConnectPhase.asStateFlow()

    init {
        // 원격 설정 수신 시 자동 적용
        viewModelScope.launch {
            btRepo.settingsResponse.collect { remoteSettings ->
                settingsRepo.applyRemoteSettings(remoteSettings)
            }
        }

        // setting_ack 수신 시 실패 알림
        viewModelScope.launch {
            btRepo.settingAcks.collect { ack ->
                if (!ack.success) {
                    Log.w(TAG, "설정 적용 실패: key=${ack.key}, msg=${ack.message}")
                    _saveStatus.value = SaveStatus.ERROR
                }
            }
        }

        // wifi_device_info 수신 → 현재 Wi-Fi 정보 상태 업데이트
        viewModelScope.launch {
            btRepo.wifiDeviceInfo.collect { info ->
                _wifiDeviceInfo.value = info
                Log.d(TAG, "Wi-Fi 디바이스 정보 수신: ssid=${info?.ssid}, connected=${info?.wifiConnected}")
            }
        }

        // wifi_scan_result 수신 → 네트워크 목록 업데이트 + 스캔 완료 처리
        viewModelScope.launch {
            btRepo.wifiScanResult.collect { result ->
                _wifiNetworks.value = result.networks
                _isScanning.value = false
                Log.d(TAG, "Wi-Fi 스캔 결과 수신: ${result.networks.size}개 네트워크")
            }
        }

        // wifi_connect_ack 수신 → 연결 요청 수락 확인
        viewModelScope.launch {
            btRepo.wifiConnectAck.collect { ack ->
                if (!ack.accepted) {
                    Log.w(TAG, "Wi-Fi 연결 요청 거부됨: ssid=${ack.ssid}")
                    _wifiConnectPhase.value = WifiConnectPhase.Failed(
                        errorCode = "REQUEST_REJECTED",
                        message = "연결 요청이 거부되었습니다"
                    )
                } else {
                    Log.d(TAG, "Wi-Fi 연결 요청 수락: ssid=${ack.ssid}")
                }
            }
        }

        // wifi_status 수신 → 실시간 연결 진행 상황 업데이트
        viewModelScope.launch {
            btRepo.wifiStatus.collect { status ->
                handleWifiStatus(status)
            }
        }
    }

    /**
     * 로컬에 설정값을 즉시 반영하고, pendingChanges에 추가한다.
     * 실제 디바이스 전송은 saveAllSettings() 호출 시 이루어진다.
     */
    fun updateSetting(key: String, value: String) {
        settingsRepo.updateSetting(key, value)
        _pendingChanges[key] = value
    }

    /**
     * pendingChanges에 쌓인 모든 변경사항을 디바이스로 전송한다.
     * 성공 시 SUCCESS, 실패 시 ERROR로 saveStatus를 업데이트한다.
     */
    fun saveAllSettings() {
        viewModelScope.launch {
            _saveStatus.value = SaveStatus.SAVING
            var hasError = false

            val changesToSend = _pendingChanges.toMap()

            // WiFi는 wifi_config 타입으로 별도 전송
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

            // 나머지 설정은 개별 전송 (하나 실패해도 나머지 계속)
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

    /**
     * 디바이스로부터 전체 설정을 요청한다.
     * 응답은 init 블록의 settingsResponse collect를 통해 자동 적용된다.
     */
    fun loadFromDevice() {
        viewModelScope.launch {
            settingsRepo.loadFromDevice()
        }
    }

    /**
     * saveStatus를 IDLE로 리셋한다.
     * Snackbar 닫기 등 UI에서 상태 초기화 시 사용한다.
     */
    fun resetSaveStatus() {
        _saveStatus.value = SaveStatus.IDLE
    }

    /**
     * RPi에 Wi-Fi 스캔을 요청한다.
     * 스캔 중에는 isScanning이 true가 된다.
     * 결과는 wifiNetworks StateFlow로 수신된다.
     */
    fun requestWifiScan() {
        viewModelScope.launch {
            _isScanning.value = true
            try {
                btRepo.sendWifiScanRequest()
                Log.d(TAG, "Wi-Fi 스캔 요청 전송 완료")
            } catch (e: Exception) {
                Log.w(TAG, "Wi-Fi 스캔 요청 실패: ${e.message}")
                _isScanning.value = false
            }
        }
    }

    /**
     * RPi에 Wi-Fi 연결을 요청한다.
     * 오픈 네트워크의 경우 password에 빈 문자열을 전달한다.
     * 진행 상황은 wifiConnectPhase StateFlow로 수신된다.
     *
     * @param ssid 연결할 네트워크 SSID
     * @param password 비밀번호 (오픈 네트워크이면 "")
     */
    fun connectToWifi(ssid: String, password: String) {
        viewModelScope.launch {
            _wifiConnectPhase.value = WifiConnectPhase.AwaitingAck
            try {
                btRepo.sendWifiConnectRequest(ssid, password)
                Log.d(TAG, "Wi-Fi 연결 요청 전송 완료: ssid=$ssid")
            } catch (e: Exception) {
                Log.w(TAG, "Wi-Fi 연결 요청 전송 실패: ${e.message}")
                _wifiConnectPhase.value = WifiConnectPhase.Failed(
                    errorCode = "SEND_FAILED",
                    message = "연결 요청 전송에 실패했습니다"
                )
            }
        }
    }

    /**
     * wifiConnectPhase를 null로 리셋한다.
     * 연결 완료/실패 다이얼로그 닫기 등 UI 상태 초기화 시 사용한다.
     */
    fun resetWifiConnectPhase() {
        _wifiConnectPhase.value = null
    }

    /**
     * wifi_status 메시지를 처리하여 wifiConnectPhase를 업데이트한다.
     */
    private fun handleWifiStatus(status: WifiStatus) {
        Log.d(TAG, "Wi-Fi 상태 수신: phase=${status.phase}, ssid=${status.ssid}, msg=${status.message}")
        _wifiConnectPhase.value = when (status.phase) {
            "connecting",
            "authenticating",
            "obtaining_ip",
            "testing_internet" -> WifiConnectPhase.InProgress(
                phase = status.phase,
                message = status.message
            )
            "connected" -> WifiConnectPhase.Connected(
                ip = status.ip,
                internet = status.internet,
                message = status.message
            )
            "failed" -> WifiConnectPhase.Failed(
                errorCode = status.errorCode,
                message = status.message
            )
            "disconnected" -> {
                Log.d(TAG, "Wi-Fi 연결 해제됨: ssid=${status.ssid}")
                null
            }
            else -> {
                Log.w(TAG, "알 수 없는 Wi-Fi 상태 phase: ${status.phase}")
                WifiConnectPhase.InProgress(phase = status.phase, message = status.message)
            }
        }
    }
}

/**
 * 설정 저장 상태를 나타내는 enum.
 */
enum class SaveStatus {
    /** 초기 상태 또는 리셋 후 */
    IDLE,
    /** 저장 진행 중 */
    SAVING,
    /** 저장 성공 */
    SUCCESS,
    /** 저장 실패 */
    ERROR
}

/**
 * Wi-Fi 연결 단계를 나타내는 sealed class.
 * null이면 연결 시도 없음 / 대기 중 상태.
 */
sealed class WifiConnectPhase {
    /** 연결 요청 수락 확인 대기 중 */
    object AwaitingAck : WifiConnectPhase()

    /** 연결 진행 중 (connecting, authenticating, obtaining_ip, testing_internet) */
    data class InProgress(val phase: String, val message: String) : WifiConnectPhase()

    /** 연결 완료 */
    data class Connected(val ip: String, val internet: Boolean, val message: String) : WifiConnectPhase()

    /** 연결 실패 */
    data class Failed(val errorCode: String, val message: String) : WifiConnectPhase()
}
```

> **파일 라인 수 예상**: 약 270줄 (600줄 제한 내)

---

## 5. `SettingsViewModelTest.kt` 추가 테스트

### 5.1 MockBluetoothRepository 확장 코드

기존 `MockBluetoothRepository`는 수정하지 않는다. `SettingsViewModelTest.kt` 파일 내 별도 private 클래스로 확장한다.

```kotlin
/**
 * Wi-Fi 신규 인터페이스를 포함한 테스트용 Mock.
 * A1 팀 완성 전까지 A2 팀이 독립 개발에 사용한다.
 */
private class WifiMockBluetoothRepository : MockBluetoothRepository() {

    // ── Wi-Fi 신규 Flow ──────────────────────────────────────────
    val _wifiDeviceInfo = MutableStateFlow<WifiDeviceInfo?>(null)
    override val wifiDeviceInfo: StateFlow<WifiDeviceInfo?> = _wifiDeviceInfo

    val _wifiScanResult = MutableSharedFlow<WifiScanResult>()
    override val wifiScanResult: SharedFlow<WifiScanResult> = _wifiScanResult

    val _wifiConnectAck = MutableSharedFlow<WifiConnectAck>()
    override val wifiConnectAck: SharedFlow<WifiConnectAck> = _wifiConnectAck

    val _wifiStatus = MutableSharedFlow<WifiStatus>()
    override val wifiStatus: SharedFlow<WifiStatus> = _wifiStatus

    // ── Wi-Fi 신규 호출 기록 ─────────────────────────────────────
    var wifiScanRequestCount = 0
    val sentWifiConnectRequests = mutableListOf<Pair<String, String>>()

    override suspend fun sendWifiScanRequest() {
        wifiScanRequestCount++
    }

    override suspend fun sendWifiConnectRequest(ssid: String, password: String) {
        sentWifiConnectRequests.add(ssid to password)
    }
}
```

### 5.2 추가할 신규 import

```kotlin
import com.emotionalchat.bluetooth.WifiConnectAck
import com.emotionalchat.bluetooth.WifiDeviceInfo
import com.emotionalchat.bluetooth.WifiNetwork
import com.emotionalchat.bluetooth.WifiScanResult
import com.emotionalchat.bluetooth.WifiStatus
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
```

### 5.3 테스트 클래스 setUp 변경

```kotlin
// 기존: private lateinit var mockBtRepo: MockBluetoothRepository
// 변경: private lateinit var mockBtRepo: WifiMockBluetoothRepository

private lateinit var mockBtRepo: WifiMockBluetoothRepository

@Before
fun setUp() {
    Dispatchers.setMain(testDispatcher)
    mockBtRepo = WifiMockBluetoothRepository()  // 변경
    settingsRepo = SettingsRepository(mockBtRepo)
    viewModel = SettingsViewModel(settingsRepo, mockBtRepo)
}
```

> **참고**: 기존 테스트는 `WifiMockBluetoothRepository`가 `MockBluetoothRepository`를 상속하므로 모두 그대로 동작한다.

### 5.4 신규 테스트 전체 코드

기존 테스트 파일의 마지막 테스트(`pendingChanges가 없을 때...`) 이후에 아래 테스트들을 추가한다.

```kotlin
    // ──────────────────────────────────────────────────────────────
    // Wi-Fi 신규 기능 테스트
    // ──────────────────────────────────────────────────────────────

    @Test
    fun `초기 wifiDeviceInfo는 null이다`() = runTest {
        assertNull(viewModel.wifiDeviceInfo.first())
    }

    @Test
    fun `초기 wifiNetworks는 빈 목록이다`() = runTest {
        assertTrue(viewModel.wifiNetworks.first().isEmpty())
    }

    @Test
    fun `초기 isScanning은 false이다`() = runTest {
        assertFalse(viewModel.isScanning.first())
    }

    @Test
    fun `초기 wifiConnectPhase는 null이다`() = runTest {
        assertNull(viewModel.wifiConnectPhase.first())
    }

    @Test
    fun `requestWifiScan 호출 시 isScanning이 true가 된다`() = runTest {
        advanceUntilIdle() // init collect 시작 대기

        viewModel.requestWifiScan()
        advanceUntilIdle()

        assertTrue(viewModel.isScanning.first())
        assertEquals(1, mockBtRepo.wifiScanRequestCount)
    }

    @Test
    fun `wifiScanResult를 수신하면 wifiNetworks가 업데이트되고 isScanning이 false가 된다`() = runTest {
        advanceUntilIdle()

        // 스캔 요청 → isScanning = true
        viewModel.requestWifiScan()
        advanceUntilIdle()
        assertTrue(viewModel.isScanning.first())

        // 스캔 결과 수신
        val networks = listOf(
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
            )
        )
        mockBtRepo._wifiScanResult.emit(WifiScanResult(networks))
        advanceUntilIdle()

        val result = viewModel.wifiNetworks.first()
        assertEquals(2, result.size)
        assertEquals("HomeNetwork", result[0].ssid)
        assertEquals("OfficeWifi", result[1].ssid)
        assertFalse(viewModel.isScanning.first())
    }

    @Test
    fun `wifiDeviceInfo 수신 시 wifiDeviceInfo StateFlow가 업데이트된다`() = runTest {
        advanceUntilIdle()

        val deviceInfo = WifiDeviceInfo(
            wifiConnected = true,
            ssid = "CurrentNetwork",
            ip = "192.168.1.100",
            signal = -52,
            signalBars = 3,
            security = "WPA2",
            frequency = "5GHz",
            hostname = "emotionalchat",
            mac = "B8:27:EB:xx:xx:xx"
        )
        mockBtRepo._wifiDeviceInfo.value = deviceInfo
        advanceUntilIdle()

        val received = viewModel.wifiDeviceInfo.first()
        assertNotNull(received)
        assertEquals("CurrentNetwork", received!!.ssid)
        assertEquals("192.168.1.100", received.ip)
        assertTrue(received.wifiConnected)
    }

    @Test
    fun `wifiDeviceInfo에서 Wi-Fi 미연결 상태를 수신할 수 있다`() = runTest {
        advanceUntilIdle()

        val deviceInfo = WifiDeviceInfo(
            wifiConnected = false,
            ssid = "",
            ip = "",
            signal = 0,
            signalBars = 0,
            security = "",
            frequency = "",
            hostname = "emotionalchat",
            mac = "B8:27:EB:xx:xx:xx"
        )
        mockBtRepo._wifiDeviceInfo.value = deviceInfo
        advanceUntilIdle()

        val received = viewModel.wifiDeviceInfo.first()
        assertNotNull(received)
        assertFalse(received!!.wifiConnected)
        assertEquals("", received.ssid)
    }

    @Test
    fun `connectToWifi 호출 시 wifiConnectPhase가 AwaitingAck이 된다`() = runTest {
        advanceUntilIdle()

        viewModel.connectToWifi("HomeNetwork", "password123")
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.AwaitingAck)
        assertEquals(1, mockBtRepo.sentWifiConnectRequests.size)
        assertEquals("HomeNetwork" to "password123", mockBtRepo.sentWifiConnectRequests[0])
    }

    @Test
    fun `connectToWifi 오픈 네트워크 호출 시 빈 비밀번호로 전송된다`() = runTest {
        advanceUntilIdle()

        viewModel.connectToWifi("OpenHotspot", "")
        advanceUntilIdle()

        assertEquals(1, mockBtRepo.sentWifiConnectRequests.size)
        assertEquals("OpenHotspot" to "", mockBtRepo.sentWifiConnectRequests[0])
    }

    @Test
    fun `wifi_connect_ack accepted=false 수신 시 wifiConnectPhase가 Failed가 된다`() = runTest {
        advanceUntilIdle()

        viewModel.connectToWifi("HomeNetwork", "pw")
        advanceUntilIdle()

        mockBtRepo._wifiConnectAck.emit(WifiConnectAck(ssid = "HomeNetwork", accepted = false))
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.Failed)
        assertEquals("REQUEST_REJECTED", (phase as WifiConnectPhase.Failed).errorCode)
    }

    @Test
    fun `wifi_status connecting 수신 시 wifiConnectPhase가 InProgress가 된다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            WifiStatus(
                ssid = "HomeNetwork",
                phase = "connecting",
                message = "연결 시도 중..."
            )
        )
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.InProgress)
        assertEquals("connecting", (phase as WifiConnectPhase.InProgress).phase)
        assertEquals("연결 시도 중...", phase.message)
    }

    @Test
    fun `wifi_status authenticating 수신 시 wifiConnectPhase가 InProgress가 된다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            WifiStatus(
                ssid = "HomeNetwork",
                phase = "authenticating",
                message = "인증 진행 중..."
            )
        )
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.InProgress)
        assertEquals("authenticating", (phase as WifiConnectPhase.InProgress).phase)
    }

    @Test
    fun `wifi_status obtaining_ip 수신 시 wifiConnectPhase가 InProgress가 된다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            WifiStatus(
                ssid = "HomeNetwork",
                phase = "obtaining_ip",
                message = "IP 주소 획득 중..."
            )
        )
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.InProgress)
        assertEquals("obtaining_ip", (phase as WifiConnectPhase.InProgress).phase)
    }

    @Test
    fun `wifi_status testing_internet 수신 시 wifiConnectPhase가 InProgress가 된다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            WifiStatus(
                ssid = "HomeNetwork",
                phase = "testing_internet",
                message = "인터넷 연결 테스트 중..."
            )
        )
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.InProgress)
        assertEquals("testing_internet", (phase as WifiConnectPhase.InProgress).phase)
    }

    @Test
    fun `wifi_status connected 수신 시 wifiConnectPhase가 Connected가 된다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            WifiStatus(
                ssid = "HomeNetwork",
                phase = "connected",
                message = "Wi-Fi 연결 성공, 인터넷 사용 가능",
                ip = "192.168.1.100",
                internet = true
            )
        )
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.Connected)
        val connected = phase as WifiConnectPhase.Connected
        assertEquals("192.168.1.100", connected.ip)
        assertTrue(connected.internet)
        assertEquals("Wi-Fi 연결 성공, 인터넷 사용 가능", connected.message)
    }

    @Test
    fun `wifi_status connected 인터넷 불가 수신 시 internet이 false이다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            WifiStatus(
                ssid = "HomeNetwork",
                phase = "connected",
                message = "Wi-Fi 연결됨, 인터넷 불가",
                ip = "192.168.1.100",
                internet = false
            )
        )
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.Connected)
        assertFalse((phase as WifiConnectPhase.Connected).internet)
    }

    @Test
    fun `wifi_status failed WRONG_PASSWORD 수신 시 wifiConnectPhase가 Failed가 된다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            WifiStatus(
                ssid = "HomeNetwork",
                phase = "failed",
                message = "비밀번호가 올바르지 않습니다",
                errorCode = "WRONG_PASSWORD"
            )
        )
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.Failed)
        val failed = phase as WifiConnectPhase.Failed
        assertEquals("WRONG_PASSWORD", failed.errorCode)
        assertEquals("비밀번호가 올바르지 않습니다", failed.message)
    }

    @Test
    fun `wifi_status failed SSID_NOT_FOUND 수신 시 errorCode가 올바르다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            WifiStatus(
                ssid = "GhostNetwork",
                phase = "failed",
                message = "해당 SSID를 찾을 수 없습니다",
                errorCode = "SSID_NOT_FOUND"
            )
        )
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.Failed)
        assertEquals("SSID_NOT_FOUND", (phase as WifiConnectPhase.Failed).errorCode)
    }

    @Test
    fun `wifi_status failed TIMEOUT 수신 시 errorCode가 올바르다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            WifiStatus(
                ssid = "HomeNetwork",
                phase = "failed",
                message = "연결 타임아웃",
                errorCode = "TIMEOUT"
            )
        )
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.Failed)
        assertEquals("TIMEOUT", (phase as WifiConnectPhase.Failed).errorCode)
    }

    @Test
    fun `wifi_status disconnected 수신 시 wifiConnectPhase가 null이 된다`() = runTest {
        advanceUntilIdle()

        // 먼저 connected 상태로 만들기
        mockBtRepo._wifiStatus.emit(
            WifiStatus(ssid = "HomeNetwork", phase = "connected", message = "연결됨", ip = "192.168.1.1", internet = true)
        )
        advanceUntilIdle()
        assertTrue(viewModel.wifiConnectPhase.first() is WifiConnectPhase.Connected)

        // disconnected 수신
        mockBtRepo._wifiStatus.emit(
            WifiStatus(ssid = "HomeNetwork", phase = "disconnected", message = "연결 해제됨")
        )
        advanceUntilIdle()

        assertNull(viewModel.wifiConnectPhase.first())
    }

    @Test
    fun `resetWifiConnectPhase 호출 시 wifiConnectPhase가 null이 된다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            WifiStatus(
                ssid = "HomeNetwork",
                phase = "connected",
                message = "연결됨",
                ip = "192.168.1.1",
                internet = true
            )
        )
        advanceUntilIdle()
        assertNotNull(viewModel.wifiConnectPhase.first())

        viewModel.resetWifiConnectPhase()
        assertNull(viewModel.wifiConnectPhase.first())
    }

    @Test
    fun `연결 완료 후 새 스캔 요청 시 isScanning이 true가 된다`() = runTest {
        advanceUntilIdle()

        // 연결 완료 상태
        mockBtRepo._wifiStatus.emit(
            WifiStatus(ssid = "HomeNetwork", phase = "connected", message = "연결됨", ip = "192.168.1.1", internet = true)
        )
        advanceUntilIdle()

        // 새 스캔 요청
        viewModel.requestWifiScan()
        advanceUntilIdle()

        assertTrue(viewModel.isScanning.first())
        assertEquals(1, mockBtRepo.wifiScanRequestCount)
    }

    @Test
    fun `연속 wifi_status 수신 시 마지막 상태가 반영된다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            WifiStatus(ssid = "HomeNetwork", phase = "connecting", message = "연결 시도 중...")
        )
        advanceUntilIdle()
        assertTrue(viewModel.wifiConnectPhase.first() is WifiConnectPhase.InProgress)

        mockBtRepo._wifiStatus.emit(
            WifiStatus(ssid = "HomeNetwork", phase = "authenticating", message = "인증 중...")
        )
        advanceUntilIdle()
        assertEquals("authenticating", (viewModel.wifiConnectPhase.first() as WifiConnectPhase.InProgress).phase)

        mockBtRepo._wifiStatus.emit(
            WifiStatus(ssid = "HomeNetwork", phase = "obtaining_ip", message = "IP 획득 중...")
        )
        advanceUntilIdle()
        assertEquals("obtaining_ip", (viewModel.wifiConnectPhase.first() as WifiConnectPhase.InProgress).phase)

        mockBtRepo._wifiStatus.emit(
            WifiStatus(ssid = "HomeNetwork", phase = "testing_internet", message = "인터넷 테스트 중...")
        )
        advanceUntilIdle()
        assertEquals("testing_internet", (viewModel.wifiConnectPhase.first() as WifiConnectPhase.InProgress).phase)

        mockBtRepo._wifiStatus.emit(
            WifiStatus(ssid = "HomeNetwork", phase = "connected", message = "연결됨", ip = "192.168.1.1", internet = true)
        )
        advanceUntilIdle()
        assertTrue(viewModel.wifiConnectPhase.first() is WifiConnectPhase.Connected)
    }
```

### 5.5 최종 `SettingsViewModelTest.kt` 전체 구조

```
SettingsViewModelTest.kt
├── package + imports (기존 + 신규 import 추가)
├── WifiMockBluetoothRepository (신규 private class)
├── SettingsViewModelTest (기존 class)
│   ├── setUp(): mockBtRepo 타입을 WifiMockBluetoothRepository로 변경
│   ├── tearDown(): 변경 없음
│   ├── [기존 테스트 10개]: 변경 없음 (상속으로 호환)
│   └── [신규 Wi-Fi 테스트 20개]:
│       ├── 초기 상태 테스트 (4개)
│       ├── 스캔 요청/결과 테스트 (2개)
│       ├── wifiDeviceInfo 수신 테스트 (2개)
│       ├── connectToWifi 요청 테스트 (2개)
│       ├── connect_ack 거부 테스트 (1개)
│       ├── wifi_status InProgress 테스트 (4개: connecting/authenticating/obtaining_ip/testing_internet)
│       ├── wifi_status connected 테스트 (2개)
│       ├── wifi_status failed 테스트 (3개: WRONG_PASSWORD/SSID_NOT_FOUND/TIMEOUT)
│       ├── wifi_status disconnected 테스트 (1개)
│       ├── resetWifiConnectPhase 테스트 (1개)
│       └── 통합 시나리오 테스트 (2개)
```

> **파일 라인 수 예상**: 기존 171줄 + 신규 약 340줄 = 약 511줄 (600줄 제한 내)

---

## 6. 완료 기준 체크리스트

### 6.1 SettingsViewModel.kt 구현 완료 기준

- [ ] `wifiDeviceInfo: StateFlow<WifiDeviceInfo?>` 선언 및 초기값 null
- [ ] `wifiNetworks: StateFlow<List<WifiNetwork>>` 선언 및 초기값 emptyList()
- [ ] `isScanning: StateFlow<Boolean>` 선언 및 초기값 false
- [ ] `wifiConnectPhase: StateFlow<WifiConnectPhase?>` 선언 및 초기값 null
- [ ] `init {}` 블록에서 `btRepo.wifiDeviceInfo` collect 코루틴 추가
- [ ] `init {}` 블록에서 `btRepo.wifiScanResult` collect 코루틴 추가 (isScanning = false 포함)
- [ ] `init {}` 블록에서 `btRepo.wifiConnectAck` collect 코루틴 추가
- [ ] `init {}` 블록에서 `btRepo.wifiStatus` collect 코루틴 추가
- [ ] `requestWifiScan()`: isScanning = true 후 sendWifiScanRequest() 호출
- [ ] `connectToWifi(ssid, password)`: AwaitingAck 설정 후 sendWifiConnectRequest() 호출
- [ ] `resetWifiConnectPhase()`: wifiConnectPhase = null
- [ ] `handleWifiStatus()`: 7가지 phase 모두 처리 (connecting/authenticating/obtaining_ip/testing_internet/connected/failed/disconnected)
- [ ] `WifiConnectPhase` sealed class 정의 (AwaitingAck, InProgress, Connected, Failed)
- [ ] 기존 코드 (settings, saveStatus, pendingChanges, init 기존 코루틴, updateSetting, saveAllSettings, loadFromDevice, resetSaveStatus) 변경 없음
- [ ] 파일 600줄 이하 유지

### 6.2 SettingsViewModelTest.kt 테스트 완료 기준

- [ ] `WifiMockBluetoothRepository` private class 추가 (MockBluetoothRepository 상속)
- [ ] 4개 신규 Flow 오버라이드 (wifiDeviceInfo, wifiScanResult, wifiConnectAck, wifiStatus)
- [ ] 2개 신규 suspend fun 오버라이드 (sendWifiScanRequest, sendWifiConnectRequest)
- [ ] setUp()의 mockBtRepo 타입을 WifiMockBluetoothRepository로 변경
- [ ] 기존 10개 테스트 모두 그린 (변경 없이 통과)
- [ ] 초기 상태 테스트 4개 통과
- [ ] 스캔 요청/결과 테스트 2개 통과
- [ ] wifiDeviceInfo 수신 테스트 2개 통과
- [ ] connectToWifi 요청 테스트 2개 통과
- [ ] connect_ack 거부 테스트 1개 통과
- [ ] wifi_status InProgress 테스트 4개 통과
- [ ] wifi_status connected 테스트 2개 통과
- [ ] wifi_status failed 테스트 3개 통과
- [ ] wifi_status disconnected 테스트 1개 통과
- [ ] resetWifiConnectPhase 테스트 1개 통과
- [ ] 통합 시나리오 테스트 2개 통과
- [ ] 파일 600줄 이하 유지

### 6.3 A1 팀과 통합 체크리스트

A1 팀 완성 후 병합 시 확인:

- [ ] `IBluetoothRepository`에 `wifiDeviceInfo`, `wifiScanResult`, `wifiConnectAck`, `wifiStatus`, `sendWifiScanRequest()`, `sendWifiConnectRequest()` 추가됨 확인
- [ ] `WifiDeviceInfo`, `WifiNetwork`, `WifiScanResult`, `WifiConnectAck`, `WifiStatus` 데이터 클래스가 `com.emotionalchat.bluetooth` 패키지에 존재 확인
- [ ] SettingsViewModel.kt의 import에 신규 데이터 클래스 경로 추가
- [ ] `WifiMockBluetoothRepository`의 임시 타입 선언을 실제 import로 교체
- [ ] 빌드 오류 없음 확인
- [ ] 신규 테스트 20개 + 기존 테스트 10개 모두 그린 확인

### 6.4 A3 팀과 인터페이스 계약

A3 팀(UI)이 ViewModel에서 consume하는 StateFlow 목록:

| StateFlow | 타입 | 용도 |
|-----------|------|------|
| `wifiDeviceInfo` | `StateFlow<WifiDeviceInfo?>` | 현재 RPi Wi-Fi 정보 표시 |
| `wifiNetworks` | `StateFlow<List<WifiNetwork>>` | 스캔 결과 목록 표시 |
| `isScanning` | `StateFlow<Boolean>` | 스캔 중 로딩 인디케이터 |
| `wifiConnectPhase` | `StateFlow<WifiConnectPhase?>` | 연결 진행 상황 / 결과 표시 |

A3 팀이 호출하는 ViewModel 함수:

| 함수 | 호출 시점 |
|------|---------|
| `requestWifiScan()` | "스캔" 버튼 클릭 |
| `connectToWifi(ssid, password)` | "연결" 버튼 클릭 |
| `resetWifiConnectPhase()` | 결과 다이얼로그 닫기 |
