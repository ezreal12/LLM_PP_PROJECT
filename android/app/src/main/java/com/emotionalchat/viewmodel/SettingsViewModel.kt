package com.emotionalchat.viewmodel

import android.util.Log
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.emotionalchat.bluetooth.IBluetoothRepository
import com.emotionalchat.data.model.AppSettings
import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.WifiNetwork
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

    private val _wifiDeviceInfo = MutableStateFlow<IncomingMessage.WifiDeviceInfo?>(null)
    /**
     * 블루투스 연결 직후 RPi로부터 수신한 현재 Wi-Fi + 디바이스 정보.
     * null이면 아직 수신 전.
     */
    val wifiDeviceInfo: StateFlow<IncomingMessage.WifiDeviceInfo?> = _wifiDeviceInfo.asStateFlow()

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
        Log.i(TAG, "SettingsViewModel init 시작 — Flow 수집기 등록")

        // 원격 설정 수신 시 자동 적용
        viewModelScope.launch {
            Log.d(TAG, "settingsResponse collector 시작")
            btRepo.settingsResponse.collect { remoteSettings ->
                Log.d(TAG, "원격 설정 수신 → applyRemoteSettings 호출")
                settingsRepo.applyRemoteSettings(remoteSettings)
            }
        }

        // setting_ack 수신 시 실패 알림
        viewModelScope.launch {
            Log.d(TAG, "settingAcks collector 시작")
            btRepo.settingAcks.collect { ack ->
                Log.d(TAG, "설정 ACK 수신: key=${ack.key}, success=${ack.success}")
                if (!ack.success) {
                    Log.w(TAG, "설정 적용 실패: key=${ack.key}, msg=${ack.message}")
                    _saveStatus.value = SaveStatus.ERROR
                }
            }
        }

        // wifi_device_info 수신 → 현재 Wi-Fi 정보 상태 업데이트
        viewModelScope.launch {
            Log.d(TAG, "wifiDeviceInfo collector 시작")
            btRepo.wifiDeviceInfo.collect { info ->
                _wifiDeviceInfo.value = info
                Log.d(TAG, "Wi-Fi 디바이스 정보 수신: ssid=${info?.ssid}, connected=${info?.wifiConnected}")
            }
        }

        // wifi_scan_result 수신 → 네트워크 목록 업데이트 + 스캔 완료 처리
        viewModelScope.launch {
            Log.d(TAG, "wifiScanResult collector 시작")
            btRepo.wifiScanResult.collect { result ->
                Log.i(TAG, "Wi-Fi 스캔 결과 수신: ${result.networks.size}개 네트워크")
                _wifiNetworks.value = result.networks
                _isScanning.value = false
                Log.d(TAG, "isScanning → false, wifiNetworks 업데이트 완료 (${result.networks.size}개)")
                result.networks.forEachIndexed { idx, net ->
                    Log.d(TAG, "  네트워크[$idx]: ssid='${net.ssid}', signal=${net.signal}, security=${net.security}")
                }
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
     *
     * 단, mic_source는 안드로이드 로컬 전용 설정이므로 pendingChanges에 추가하지 않고
     * 즉시 영속화한다 (BUG-2 수정 — 저장 버튼 없이 라디오 버튼 선택만으로 즉시 반영).
     */
    fun updateSetting(key: String, value: String) {
        Log.d(TAG, "updateSetting: key='$key', value='$value'")
        settingsRepo.updateSetting(key, value)
        if (key == "mic_source") {
            // mic_source는 로컬 전용 설정 — pendingChanges를 거치지 않고 즉시 반영
            // (saveAllSettings() 때 BT 전송 불필요)
            Log.i(TAG, "mic_source 즉시 반영 (BUG-2): '$value' — pendingChanges 미추가")
            _pendingChanges.remove("mic_source")
        } else {
            _pendingChanges[key] = value
        }
    }

    /**
     * 마이크 소스를 즉시 영속화한다 (BUG-2 수정).
     * 라디오 버튼 선택 즉시 반영되어야 자연스러우므로 _pendingChanges를 거치지 않고 바로 저장.
     * 마이크 소스는 클라이언트 로컬 설정으로 BT 전송도 불필요.
     *
     * "server" = 서버(RPi) 마이크, "android" = 안드로이드 기기 마이크.
     */
    fun setMicSourceImmediate(source: String) {
        require(source in listOf("server", "android")) { "지원하지 않는 micSource: $source" }
        val before = settingsRepo.settings.value.micSource
        Log.i(TAG, "setMicSourceImmediate: '$before' → '$source'")
        settingsRepo.updateSetting("mic_source", source)
        _pendingChanges.remove("mic_source")
        val after = settingsRepo.settings.value.micSource
        Log.i(TAG, "setMicSourceImmediate 완료: settingsRepo.micSource='$after'")
    }

    /**
     * 마이크 소스를 변경한다.
     * "server" = 서버(RPi) 마이크, "android" = 안드로이드 기기 마이크.
     * @deprecated setMicSourceImmediate() 를 사용하세요.
     */
    fun updateMicSource(source: String) {
        setMicSourceImmediate(source)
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
            // mic_source는 로컬 전용 설정이므로 BT 전송 대상에서 제외 (BUG-2 수정)
            val nonWifiChanges = changesToSend.filterKeys {
                it != "wifi_ssid" && it != "wifi_password" && it != "mic_source"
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
            Log.i(TAG, "saveAllSettings 완료")
            _saveStatus.value = if (hasError) SaveStatus.ERROR else SaveStatus.SUCCESS
            // 저장 성공 시 서버로부터 최신 설정 자동 로드
            if (!hasError) {
                settingsRepo.loadFromDevice()
                Log.i(TAG, "설정 저장 후 최신 설정 자동 요청")
            }
        }
    }

    /**
     * 디바이스로부터 전체 설정을 요청한다.
     * 응답은 init 블록의 settingsResponse collect를 통해 자동 적용된다.
     */
    fun loadFromDevice() {
        Log.i(TAG, "loadFromDevice 시작")
        viewModelScope.launch {
            settingsRepo.loadFromDevice()
        }
    }

    /**
     * saveStatus를 IDLE로 리셋한다.
     * Snackbar 닫기 등 UI에서 상태 초기화 시 사용한다.
     */
    fun resetSaveStatus() {
        Log.d(TAG, "resetSaveStatus() 호출됨 (이전 상태=${_saveStatus.value})")
        _saveStatus.value = SaveStatus.IDLE
    }

    // ──────────────────────────────────────────────────────────────
    // 페어링 리셋 (비대칭 페어링 비상 회복)
    // ──────────────────────────────────────────────────────────────

    private val _resetPairingState = MutableStateFlow<ResetPairingState>(ResetPairingState.Idle)
    /**
     * 페어링 리셋 진행 상태.
     * IDLE → SENDING → REMOVING_BOND → DONE → IDLE (UI에서 reset 호출)
     * 또는 어느 단계에서든 → FAILED
     */
    val resetPairingState: StateFlow<ResetPairingState> = _resetPairingState.asStateFlow()

    /**
     * 페어링 리셋 — 양쪽 페어링 정보 삭제 후 디바이스 선택 화면으로 이동.
     *
     * 흐름:
     * 1. 서버에 reset_pairing_request 송신 (best-effort, ACK 미수신 시도 진행)
     * 2. 800ms 대기 — 서버가 ACK 송신 + RemoveDevice 호출할 시간
     * 3. 폰 측 BluetoothDevice.removeBond() reflection 호출
     * 4. RFCOMM 연결 해제
     * 5. resetPairingState = DONE → NavGraph가 디바이스 선택 화면으로 이동
     */
    fun resetPairing() {
        Log.i(TAG, "resetPairing() 호출됨 (현재 state=${_resetPairingState.value})")
        viewModelScope.launch {
            _resetPairingState.value = ResetPairingState.Sending
            // 1. 서버에 리셋 요청 (실패해도 진행 — best-effort)
            try {
                val result = btRepo.sendResetPairingRequest()
                Log.i(TAG, "[reset-pairing] sendResetPairingRequest result=$result")
            } catch (e: Exception) {
                Log.w(TAG, "[reset-pairing] sendResetPairingRequest 실패 (계속 진행): ${e.message}")
            }

            // 2. 서버가 ACK 송신 + RemoveDevice 처리할 시간 (300ms + α)
            kotlinx.coroutines.delay(800L)

            // 3. 폰 측 removeBond
            _resetPairingState.value = ResetPairingState.RemovingBond
            val bondRemoved = try {
                btRepo.removeBondLocally(null)
            } catch (e: Exception) {
                Log.e(TAG, "[reset-pairing] removeBondLocally 예외: ${e.message}", e)
                false
            }
            Log.i(TAG, "[reset-pairing] removeBondLocally 결과: $bondRemoved")

            // 4. RFCOMM disconnect (BlueZ가 이미 끊었을 수 있지만 polish)
            try {
                btRepo.disconnect()
            } catch (e: Exception) {
                Log.w(TAG, "[reset-pairing] disconnect 예외 (무시): ${e.message}")
            }

            // 5. 완료 통지 — UI/Nav가 collect하여 디바이스 선택 화면으로 이동
            _resetPairingState.value = ResetPairingState.Done(bondRemoved = bondRemoved)
            Log.i(TAG, "[reset-pairing] 완료 → DeviceSelection 화면 이동 트리거")
        }
    }

    /** 페어링 리셋 상태를 IDLE로 복귀 (디바이스 선택 화면 진입 후 호출) */
    fun resetResetPairingState() {
        Log.d(TAG, "resetResetPairingState() 호출 (이전=${_resetPairingState.value})")
        _resetPairingState.value = ResetPairingState.Idle
    }

    /**
     * RPi에 Wi-Fi 스캔을 요청한다.
     * 스캔 중에는 isScanning이 true가 된다.
     * 결과는 wifiNetworks StateFlow로 수신된다.
     */
    fun requestWifiScan() {
        Log.i(TAG, "requestWifiScan() 호출됨 (현재 isScanning=${_isScanning.value})")
        viewModelScope.launch {
            _isScanning.value = true
            Log.d(TAG, "isScanning → true 설정 완료, sendWifiScanRequest 호출 시작")
            try {
                val result = btRepo.sendWifiScanRequest()
                Log.d(TAG, "Wi-Fi 스캔 요청 전송 완료: result=$result")
            } catch (e: Exception) {
                Log.e(TAG, "Wi-Fi 스캔 요청 실패: ${e::class.simpleName}: ${e.message}", e)
                _isScanning.value = false
                Log.d(TAG, "isScanning → false 복원 (스캔 요청 실패)")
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
        Log.i(TAG, "connectToWifi() 호출됨: ssid='$ssid', passwordLength=${password.length}")
        viewModelScope.launch {
            _wifiConnectPhase.value = WifiConnectPhase.AwaitingAck
            try {
                btRepo.sendWifiConnectRequest(ssid, password)
                Log.d(TAG, "Wi-Fi 연결 요청 전송 완료: ssid=$ssid")
            } catch (e: Exception) {
                Log.w(TAG, "Wi-Fi 연결 요청 전송 실패: ${e::class.simpleName}: ${e.message}")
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
        Log.d(TAG, "resetWifiConnectPhase() 호출됨 (이전 상태=${_wifiConnectPhase.value})")
        _wifiConnectPhase.value = null
    }

    /**
     * wifi_status 메시지를 처리하여 wifiConnectPhase를 업데이트한다.
     */
    private fun handleWifiStatus(status: IncomingMessage.WifiStatus) {
        Log.d(TAG, "Wi-Fi 상태 수신: phase=${status.phase}, ssid=${status.ssid}, msg=${status.message}")
        _wifiConnectPhase.value = when (status.phase) {
            "scanning",
            "connecting",
            "authenticating",
            "obtaining_ip",
            "testing_internet" -> WifiConnectPhase.InProgress(
                phase = status.phase,
                message = status.message
            )
            "connected" -> {
                Log.i(TAG, "Wi-Fi 연결 완료: ip=${status.ip}, internet=${status.internet}")
                WifiConnectPhase.Connected(
                    ip = status.ip,
                    internet = status.internet,
                    message = status.message
                )
            }
            "failed" -> {
                Log.e(TAG, "Wi-Fi 연결 실패: errorCode=${status.errorCode}, msg=${status.message}")
                WifiConnectPhase.Failed(
                    errorCode = status.errorCode,
                    message = status.message
                )
            }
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

/**
 * 페어링 리셋 진행 상태를 나타내는 sealed class.
 *
 * Idle: 초기 또는 완료 후 리셋된 상태
 * Sending: 서버에 reset_pairing_request 송신 중
 * RemovingBond: 폰 측 removeBond reflection 호출 중
 * Done: 모든 단계 완료 — NavGraph가 이를 collect하여 DeviceSelectionScreen으로 이동
 */
sealed class ResetPairingState {
    data object Idle : ResetPairingState()
    data object Sending : ResetPairingState()
    data object RemovingBond : ResetPairingState()
    data class Done(val bondRemoved: Boolean) : ResetPairingState()
}
