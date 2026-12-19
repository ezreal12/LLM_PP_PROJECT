package com.emotionalchat.data.repository

import com.emotionalchat.bluetooth.MockBluetoothRepository
import com.emotionalchat.data.model.AppSettings
import com.emotionalchat.data.model.Settings
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class SettingsRepositoryTest {

    private lateinit var mockBtRepo: MockBluetoothRepository
    private lateinit var settingsRepo: SettingsRepository

    @Before
    fun setUp() {
        mockBtRepo = MockBluetoothRepository()
        settingsRepo = SettingsRepository(mockBtRepo)
    }

    @Test
    fun `초기 settings는 기본 AppSettings이다`() = runTest {
        val initial = settingsRepo.settings.first()
        assertEquals(AppSettings(), initial)
    }

    @Test
    fun `updateSetting으로 개별 설정을 업데이트하면 settings에 반영된다`() = runTest {
        settingsRepo.updateSetting("character_name", "미유")
        val updated = settingsRepo.settings.first()
        assertEquals("미유", updated.characterName)
    }

    @Test
    fun `updateSetting으로 여러 설정을 순차 업데이트하면 모두 반영된다`() = runTest {
        settingsRepo.updateSetting("wifi_ssid", "TestWifi")
        settingsRepo.updateSetting("wifi_password", "pass1234")
        val updated = settingsRepo.settings.first()
        assertEquals("TestWifi", updated.wifiSsid)
        assertEquals("pass1234", updated.wifiPassword)
    }

    @Test
    fun `updateAllSettings로 일괄 업데이트하면 settings에 반영된다`() = runTest {
        val newSettings = mapOf(
            "openrouter_api_key" to "sk-test-key",
            "llm_model" to "gpt-4",
            "tts_speed" to "1.5"
        )
        settingsRepo.updateAllSettings(newSettings)
        val updated = settingsRepo.settings.first()
        assertEquals("sk-test-key", updated.openrouterApiKey)
        assertEquals("gpt-4", updated.llmModel)
        assertEquals(1.5f, updated.ttsSpeed)
    }

    @Test
    fun `getCurrentSettings는 현재 스냅샷을 반환한다`() = runTest {
        settingsRepo.updateSetting("user_nickname", "테스트유저")
        val snapshot = settingsRepo.getCurrentSettings()
        assertEquals("테스트유저", snapshot.userNickname)
    }

    @Test
    fun `saveSetting은 로컬 업데이트 후 btRepo의 sendSetting을 호출한다`() = runTest {
        settingsRepo.saveSetting("character_name", "미유")

        // 로컬 업데이트 확인
        val updated = settingsRepo.settings.first()
        assertEquals("미유", updated.characterName)

        // btRepo 호출 확인
        assertTrue(mockBtRepo.sentSettings.contains("character_name" to "미유"))
    }

    @Test
    fun `loadFromDevice는 btRepo의 sendSettingsRequest를 호출한다`() = runTest {
        settingsRepo.loadFromDevice()
        assertEquals(1, mockBtRepo.settingsRequestCount)
    }

    @Test
    fun `applyRemoteSettings는 Settings의 values를 AppSettings로 변환하여 적용한다`() = runTest {
        val remoteSettings = Settings(
            values = mapOf(
                "character_name" to "원격캐릭터",
                "user_nickname" to "원격유저",
                "silence_timeout" to "30",
                "proactive_talk_enabled" to "false"
            )
        )
        settingsRepo.applyRemoteSettings(remoteSettings)

        val updated = settingsRepo.settings.first()
        assertEquals("원격캐릭터", updated.characterName)
        assertEquals("원격유저", updated.userNickname)
        assertEquals(30, updated.silenceTimeout)
        assertEquals(false, updated.proactiveTalkEnabled)
    }

    @Test
    fun `updateSetting으로 숫자 타입 설정을 업데이트할 수 있다`() = runTest {
        settingsRepo.updateSetting("silence_timeout", "45")
        settingsRepo.updateSetting("tts_speed", "1.2")

        val updated = settingsRepo.settings.first()
        assertEquals(45, updated.silenceTimeout)
        assertEquals(1.2f, updated.ttsSpeed)
    }

    @Test
    fun `updateSetting으로 boolean 타입 설정을 업데이트할 수 있다`() = runTest {
        settingsRepo.updateSetting("proactive_talk_enabled", "false")
        val updated = settingsRepo.settings.first()
        assertEquals(false, updated.proactiveTalkEnabled)
    }

    @Test
    fun `applyRemoteSettings는 서버 값을 기존 설정에 병합한다`() = runTest {
        // 먼저 로컬 설정 변경
        settingsRepo.updateSetting("character_name", "로컬캐릭터")

        // 원격 설정 적용 (character_name 미포함)
        val remoteSettings = Settings(
            values = mapOf("user_nickname" to "원격유저")
        )
        settingsRepo.applyRemoteSettings(remoteSettings)

        val updated = settingsRepo.settings.first()
        // 병합 방식이므로 서버에 없는 character_name은 기존 값 유지
        assertEquals("로컬캐릭터", updated.characterName)
        assertEquals("원격유저", updated.userNickname)
    }

    @Test
    fun `applyRemoteSettings merges server values into existing settings`() = runTest {
        // Given: 앱에 wifi 설정이 있는 상태
        settingsRepo.updateSetting("wifi_ssid", "CurrentWifi")
        settingsRepo.updateSetting("wifi_password", "currentpass")

        // When: 서버에서 wifi 없이 일부 설정만 응답
        val remoteSettingsWithoutWifi = Settings(
            values = mapOf(
                "user_nickname" to "홍길동",
                "character_name" to "미유"
            )
        )
        settingsRepo.applyRemoteSettings(remoteSettingsWithoutWifi)

        // Then: 서버 값은 반영되고, wifi는 기존 값 유지
        val current = settingsRepo.getCurrentSettings()
        assertEquals("홍길동", current.userNickname)
        assertEquals("미유", current.characterName)
        assertEquals("CurrentWifi", current.wifiSsid)
        assertEquals("currentpass", current.wifiPassword)
    }

    @Test
    fun `applyRemoteSettings applies wifi from server when provided`() = runTest {
        // Given: 앱에 기존 wifi 설정
        settingsRepo.updateSetting("wifi_ssid", "OldWifi")

        // When: 서버에서 wifi 포함 응답
        val remoteSettings = Settings(
            values = mapOf(
                "wifi_ssid" to "ServerWifi",
                "wifi_password" to "serverpass"
            )
        )
        settingsRepo.applyRemoteSettings(remoteSettings)

        // Then: 서버 wifi 값으로 업데이트
        val current = settingsRepo.getCurrentSettings()
        assertEquals("ServerWifi", current.wifiSsid)
        assertEquals("serverpass", current.wifiPassword)
    }
}
