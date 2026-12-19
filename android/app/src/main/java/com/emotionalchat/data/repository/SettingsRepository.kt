package com.emotionalchat.data.repository

import android.util.Log
import com.emotionalchat.bluetooth.IBluetoothRepository
import com.emotionalchat.data.model.AppSettings
import com.emotionalchat.data.model.Settings
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * 설정을 메모리에 관리하는 리포지토리.
 * AppSettings를 StateFlow로 노출하여 UI가 실시간으로 설정 변경을 감지할 수 있다.
 */
class SettingsRepository(
    private val btRepo: IBluetoothRepository
) {
    companion object {
        private const val TAG = "SettingsRepo"
    }

    private val _settings = MutableStateFlow(AppSettings())

    /** 현재 설정 (읽기 전용 StateFlow) */
    val settings: StateFlow<AppSettings> = _settings.asStateFlow()

    /**
     * 개별 설정 업데이트.
     * key에 해당하는 값을 변경하여 AppSettings를 재생성한다.
     */
    fun updateSetting(key: String, value: String) {
        Log.d(TAG, "updateSetting: key='$key', value='$value'")
        val currentMap = _settings.value.toMap().toMutableMap()
        currentMap[key] = value
        _settings.value = AppSettings.fromMap(currentMap)
    }

    /**
     * 여러 설정을 일괄 업데이트.
     * 전달된 map의 모든 key-value를 현재 설정에 병합하여 AppSettings를 재생성한다.
     */
    fun updateAllSettings(map: Map<String, String>) {
        Log.d(TAG, "updateAllSettings: ${map.size}개 키: ${map.keys.joinToString()}")
        val currentMap = _settings.value.toMap().toMutableMap()
        currentMap.putAll(map)
        _settings.value = AppSettings.fromMap(currentMap)
    }

    /**
     * 현재 설정의 스냅샷을 반환한다.
     */
    fun getCurrentSettings(): AppSettings = _settings.value

    /**
     * 로컬 저장 + 블루투스를 통해 디바이스에 설정 전송.
     * 먼저 로컬 AppSettings를 업데이트한 뒤, btRepo.sendSetting()을 호출한다.
     */
    suspend fun saveSetting(key: String, value: String) {
        Log.i(TAG, "saveSetting: key='$key'")
        updateSetting(key, value)
        btRepo.sendSetting(key, value)
    }

    /**
     * 디바이스에 전체 설정 요청을 전송한다.
     * 응답은 btRepo.settingsResponse Flow를 통해 수신된다.
     */
    suspend fun loadFromDevice() {
        Log.i(TAG, "기기에서 설정 로드 요청")
        btRepo.sendSettingsRequest()
    }

    /**
     * 원격(RPi)에서 수신한 설정을 로컬에 적용한다.
     * 현재 설정에 Settings.values를 병합하여 AppSettings를 재생성한다.
     * 서버 응답에 없는 키(예: wifi 설정)는 기존 값이 유지된다.
     */
    fun applyRemoteSettings(settings: Settings) {
        Log.i(TAG, "원격 설정 적용 시작 (${settings.values.size}개 키 병합)")
        val currentMap = _settings.value.toMap().toMutableMap()
        currentMap.putAll(settings.values)
        _settings.value = AppSettings.fromMap(currentMap)
    }
}
