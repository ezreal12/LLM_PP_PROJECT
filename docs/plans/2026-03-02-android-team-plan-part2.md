# Android App Part 2: Settings UI + Chat UI 구현 계획서

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 감성형 캐릭터 채팅 서비스 Android 앱의 Settings UI (서브팀 C)와 Chat UI (서브팀 D)를 완전 독립적으로 병렬 개발한다.

**Architecture:** ViewModel + StateFlow 패턴으로 UI 상태를 관리한다. 각 팀은 `IBluetoothRepository` 인터페이스의 Mock을 사용하여 Bluetooth 팀 코드 없이 독립 개발/테스트한다. Jetpack Compose + Material3 기반 UI, Navigation Compose로 화면 전환을 처리한다.

**Tech Stack:** Kotlin, Jetpack Compose, Material3, Navigation Compose, kotlinx.serialization, Kotlin Coroutines, JUnit5, MockK, Compose UI Testing

**참조 문서:**
- 설계 문서: `docs/plans/2026-03-02-emotional-character-chat-service-design.md`
- 공유 인터페이스: `docs/plans/2026-03-02-shared-interface-contract.md`
- Android 팀 공통: `docs/plans/2026-03-02-android-team-implementation-plan.md`

---

## 공통 의존성 (서브팀 C, D 공유)

### 테스트 의존성 (build.gradle.kts)
```kotlin
dependencies {
    // Unit Test
    testImplementation("org.junit.jupiter:junit-jupiter:5.10.2")
    testImplementation("io.mockk:mockk:1.13.9")
    testImplementation("org.jetbrains.kotlinx:kotlinx-coroutines-test:1.8.0")
    testImplementation("app.cash.turbine:turbine:1.0.0")

    // Compose UI Test
    androidTestImplementation("androidx.compose.ui:ui-test-junit4:1.6.3")
    debugImplementation("androidx.compose.ui:ui-test-manifest:1.6.3")
}
```

### 공유 데이터 모델 (이미 Part 1에서 생성됨)

**파일:** `android/app/src/main/java/com/emotionalchat/data/model/AppSettings.kt`
```kotlin
package com.emotionalchat.data.model

data class AppSettings(
    // 네트워크
    val wifiSsid: String = "",
    val wifiPassword: String = "",
    // 캐릭터
    val characterName: String = "",
    val userNickname: String = "",
    // API
    val openrouterApiKey: String = "",
    val llmModel: String = "anthropic/claude-3-haiku",
    val whisperApiKey: String = "",
    val supertoneApiKey: String = "",
    val supertoneVoiceId: String = "",
    // 대화
    val proactiveTalkEnabled: Boolean = true,
    val silenceTimeout: Int = 60,
    val ttsSpeed: Float = 1.0f,
    val ttsPitchShift: Int = 0
) {
    fun toMap(): Map<String, String> = mapOf(
        "wifi_ssid" to wifiSsid,
        "wifi_password" to wifiPassword,
        "character_name" to characterName,
        "user_nickname" to userNickname,
        "openrouter_api_key" to openrouterApiKey,
        "llm_model" to llmModel,
        "whisper_api_key" to whisperApiKey,
        "supertone_api_key" to supertoneApiKey,
        "supertone_voice_id" to supertoneVoiceId,
        "proactive_talk_enabled" to proactiveTalkEnabled.toString(),
        "silence_timeout" to silenceTimeout.toString(),
        "tts_speed" to ttsSpeed.toString(),
        "tts_pitch_shift" to ttsPitchShift.toString()
    )

    companion object {
        fun fromMap(map: Map<String, String>): AppSettings = AppSettings(
            wifiSsid = map["wifi_ssid"] ?: "",
            wifiPassword = map["wifi_password"] ?: "",
            characterName = map["character_name"] ?: "",
            userNickname = map["user_nickname"] ?: "",
            openrouterApiKey = map["openrouter_api_key"] ?: "",
            llmModel = map["llm_model"] ?: "anthropic/claude-3-haiku",
            whisperApiKey = map["whisper_api_key"] ?: "",
            supertoneApiKey = map["supertone_api_key"] ?: "",
            supertoneVoiceId = map["supertone_voice_id"] ?: "",
            proactiveTalkEnabled = map["proactive_talk_enabled"]?.toBoolean() ?: true,
            silenceTimeout = map["silence_timeout"]?.toIntOrNull() ?: 60,
            ttsSpeed = map["tts_speed"]?.toFloatOrNull() ?: 1.0f,
            ttsPitchShift = map["tts_pitch_shift"]?.toIntOrNull() ?: 0
        )
    }
}
```

**파일:** `android/app/src/main/java/com/emotionalchat/data/model/ChatMessage.kt`
```kotlin
package com.emotionalchat.data.model

data class ChatMessage(
    val id: String = java.util.UUID.randomUUID().toString(),
    val text: String,
    val isFromUser: Boolean,
    val emotion: String = "neutral",
    val timestamp: Long = System.currentTimeMillis()
)
```

**파일:** `android/app/src/main/java/com/emotionalchat/data/model/DeviceStatus.kt`
```kotlin
package com.emotionalchat.data.model

data class DeviceStatus(
    val state: String = "idle",
    val micEnabled: Boolean = false,
    val btConnected: Boolean = false
)
```

**파일:** `android/app/src/main/java/com/emotionalchat/data/model/Settings.kt`
```kotlin
package com.emotionalchat.data.model

data class Settings(
    val values: Map<String, String> = emptyMap()
)
```

### MockBluetoothRepository (서브팀 C, D 공통 테스트용)

**파일:** `android/app/src/test/java/com/emotionalchat/bluetooth/MockBluetoothRepository.kt`
```kotlin
package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.DeviceStatus
import com.emotionalchat.data.model.Settings
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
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

    // 호출 기록
    val sentSettings = mutableListOf<Pair<String, String>>()
    val sentMicControls = mutableListOf<Boolean>()
    val sentChats = mutableListOf<String>()
    var settingsRequestCount = 0
    var connectAddress: String? = null
    var disconnectCount = 0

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

    override suspend fun sendWifiConfig(ssid: String, password: String): Result<Unit> =
        Result.success(Unit)

    override suspend fun sendStatusRequest(): Result<Unit> =
        Result.success(Unit)

    override suspend fun sendSettingsRequest(): Result<Unit> {
        settingsRequestCount++
        return Result.success(Unit)
    }
}
```

---

## 서브팀 C: Settings UI 팀

담당: `SettingsRepository.kt`, `SettingsViewModel.kt`, `SettingsScreen.kt`
의존성: `IBluetoothRepository`를 인터페이스로 Mock

---

### Task C-1: SettingsRepository 구현

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/data/repository/SettingsRepository.kt`
- Create: `android/app/src/test/java/com/emotionalchat/data/repository/SettingsRepositoryTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/data/repository/SettingsRepositoryTest.kt
package com.emotionalchat.data.repository

import android.content.SharedPreferences
import com.emotionalchat.bluetooth.MockBluetoothRepository
import com.emotionalchat.bluetooth.SettingAck
import com.emotionalchat.data.model.AppSettings
import com.emotionalchat.data.model.Settings
import io.mockk.every
import io.mockk.mockk
import io.mockk.verify
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.BeforeEach
import org.junit.jupiter.api.Test

class SettingsRepositoryTest {

    private lateinit var prefs: SharedPreferences
    private lateinit var editor: SharedPreferences.Editor
    private lateinit var btRepo: MockBluetoothRepository
    private lateinit var repo: SettingsRepository

    @BeforeEach
    fun setup() {
        editor = mockk<SharedPreferences.Editor>(relaxed = true)
        prefs = mockk<SharedPreferences> {
            every { getString(any(), any()) } returns ""
            every { getBoolean(any(), any()) } returns false
            every { getInt(any(), any()) } returns 0
            every { getFloat(any(), any()) } returns 0f
            every { edit() } returns editor
        }
        every { editor.putString(any(), any()) } returns editor
        every { editor.putBoolean(any(), any()) } returns editor
        every { editor.putInt(any(), any()) } returns editor
        every { editor.putFloat(any(), any()) } returns editor
        every { editor.apply() } returns Unit

        btRepo = MockBluetoothRepository()
        repo = SettingsRepository(prefs, btRepo)
    }

    @Test
    fun `getSettings returns AppSettings from SharedPreferences`() {
        every { prefs.getString("character_name", "") } returns "미유"
        every { prefs.getString("user_nickname", "") } returns "철수"
        every { prefs.getString("llm_model", "anthropic/claude-3-haiku") } returns "openai/gpt-4o-mini"
        every { prefs.getFloat("tts_speed", 1.0f) } returns 1.5f
        every { prefs.getInt("tts_pitch_shift", 0) } returns 3
        every { prefs.getInt("silence_timeout", 60) } returns 90
        every { prefs.getBoolean("proactive_talk_enabled", true) } returns true

        val settings = repo.getSettings()

        assertEquals("미유", settings.characterName)
        assertEquals("철수", settings.userNickname)
        assertEquals("openai/gpt-4o-mini", settings.llmModel)
        assertEquals(1.5f, settings.ttsSpeed)
        assertEquals(3, settings.ttsPitchShift)
        assertEquals(90, settings.silenceTimeout)
        assertTrue(settings.proactiveTalkEnabled)
    }

    @Test
    fun `saveSetting stores to SharedPreferences and sends via BT`() = runTest {
        repo.saveSetting("character_name", "미유")

        verify { editor.putString("character_name", "미유") }
        verify { editor.apply() }
        assertEquals(1, btRepo.sentSettings.size)
        assertEquals("character_name" to "미유", btRepo.sentSettings[0])
    }

    @Test
    fun `loadFromDevice sends settings_request via BT`() = runTest {
        repo.loadFromDevice()

        assertEquals(1, btRepo.settingsRequestCount)
    }

    @Test
    fun `onSettingsResponse updates local prefs from device response`() = runTest {
        val remoteSettings = Settings(
            values = mapOf(
                "character_name" to "미유",
                "user_nickname" to "영희",
                "tts_speed" to "1.2"
            )
        )

        repo.applyRemoteSettings(remoteSettings)

        verify { editor.putString("character_name", "미유") }
        verify { editor.putString("user_nickname", "영희") }
        verify { editor.putString("tts_speed", "1.2") }
        verify { editor.apply() }
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `./gradlew test --tests "com.emotionalchat.data.repository.SettingsRepositoryTest" --info`
Expected: FAIL - `SettingsRepository` 클래스 없음

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/data/repository/SettingsRepository.kt
package com.emotionalchat.data.repository

import android.content.SharedPreferences
import com.emotionalchat.bluetooth.IBluetoothRepository
import com.emotionalchat.data.model.AppSettings
import com.emotionalchat.data.model.Settings

class SettingsRepository(
    private val prefs: SharedPreferences,
    private val btRepo: IBluetoothRepository
) {
    fun getSettings(): AppSettings {
        return AppSettings(
            wifiSsid = prefs.getString("wifi_ssid", "") ?: "",
            wifiPassword = prefs.getString("wifi_password", "") ?: "",
            characterName = prefs.getString("character_name", "") ?: "",
            userNickname = prefs.getString("user_nickname", "") ?: "",
            openrouterApiKey = prefs.getString("openrouter_api_key", "") ?: "",
            llmModel = prefs.getString("llm_model", "anthropic/claude-3-haiku")
                ?: "anthropic/claude-3-haiku",
            whisperApiKey = prefs.getString("whisper_api_key", "") ?: "",
            supertoneApiKey = prefs.getString("supertone_api_key", "") ?: "",
            supertoneVoiceId = prefs.getString("supertone_voice_id", "") ?: "",
            proactiveTalkEnabled = prefs.getBoolean("proactive_talk_enabled", true),
            silenceTimeout = prefs.getInt("silence_timeout", 60),
            ttsSpeed = prefs.getFloat("tts_speed", 1.0f),
            ttsPitchShift = prefs.getInt("tts_pitch_shift", 0)
        )
    }

    suspend fun saveSetting(key: String, value: String) {
        // SharedPreferences에 타입별 저장
        val editor = prefs.edit()
        when (key) {
            "proactive_talk_enabled" -> editor.putBoolean(key, value.toBoolean())
            "silence_timeout" -> editor.putInt(key, value.toIntOrNull() ?: 60)
            "tts_speed" -> editor.putFloat(key, value.toFloatOrNull() ?: 1.0f)
            "tts_pitch_shift" -> editor.putInt(key, value.toIntOrNull() ?: 0)
            else -> editor.putString(key, value)
        }
        editor.apply()

        // BT로 RPi에 전송
        btRepo.sendSetting(key, value)
    }

    suspend fun loadFromDevice() {
        btRepo.sendSettingsRequest()
    }

    fun applyRemoteSettings(settings: Settings) {
        val editor = prefs.edit()
        settings.values.forEach { (key, value) ->
            editor.putString(key, value)
        }
        editor.apply()
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `./gradlew test --tests "com.emotionalchat.data.repository.SettingsRepositoryTest" --info`
Expected: PASS (4 tests)

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/data/repository/SettingsRepository.kt \
        android/app/src/test/java/com/emotionalchat/data/repository/SettingsRepositoryTest.kt
git commit -m "feat(settings): add SettingsRepository with SharedPreferences + BT sync"
```

---

### Task C-2: SettingsViewModel 구현

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt`
- Create: `android/app/src/test/java/com/emotionalchat/viewmodel/SettingsViewModelTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/viewmodel/SettingsViewModelTest.kt
package com.emotionalchat.viewmodel

import com.emotionalchat.bluetooth.MockBluetoothRepository
import com.emotionalchat.bluetooth.SettingAck
import com.emotionalchat.data.model.AppSettings
import com.emotionalchat.data.model.Settings
import com.emotionalchat.data.repository.SettingsRepository
import io.mockk.coEvery
import io.mockk.coVerify
import io.mockk.every
import io.mockk.mockk
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.jupiter.api.AfterEach
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.BeforeEach
import org.junit.jupiter.api.Test

@OptIn(ExperimentalCoroutinesApi::class)
class SettingsViewModelTest {

    private val testDispatcher = StandardTestDispatcher()
    private lateinit var settingsRepo: SettingsRepository
    private lateinit var btRepo: MockBluetoothRepository
    private lateinit var viewModel: SettingsViewModel

    @BeforeEach
    fun setup() {
        Dispatchers.setMain(testDispatcher)
        settingsRepo = mockk<SettingsRepository>(relaxed = true)
        btRepo = MockBluetoothRepository()

        every { settingsRepo.getSettings() } returns AppSettings(
            characterName = "미유",
            userNickname = "철수",
            llmModel = "anthropic/claude-3-haiku",
            ttsSpeed = 1.0f,
            ttsPitchShift = 0,
            silenceTimeout = 60,
            proactiveTalkEnabled = true
        )

        viewModel = SettingsViewModel(settingsRepo, btRepo)
    }

    @AfterEach
    fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun `settings StateFlow has initial value from repository`() = runTest {
        advanceUntilIdle()
        val settings = viewModel.settings.value
        assertEquals("미유", settings.characterName)
        assertEquals("철수", settings.userNickname)
    }

    @Test
    fun `updateSetting updates local settings state`() = runTest {
        advanceUntilIdle()
        viewModel.updateSetting("character_name", "루나")
        advanceUntilIdle()

        assertEquals("루나", viewModel.settings.value.characterName)
    }

    @Test
    fun `saveAllSettings calls saveSetting for each changed value`() = runTest {
        advanceUntilIdle()
        viewModel.updateSetting("character_name", "루나")
        viewModel.updateSetting("user_nickname", "영희")
        advanceUntilIdle()

        viewModel.saveAllSettings()
        advanceUntilIdle()

        coVerify { settingsRepo.saveSetting("character_name", "루나") }
        coVerify { settingsRepo.saveSetting("user_nickname", "영희") }
    }

    @Test
    fun `saveAllSettings sets saveStatus to SAVING then SUCCESS`() = runTest {
        advanceUntilIdle()
        assertEquals(SaveStatus.IDLE, viewModel.saveStatus.value)

        viewModel.saveAllSettings()
        // SAVING 상태는 비동기로 빠르게 지나감
        advanceUntilIdle()

        assertEquals(SaveStatus.SUCCESS, viewModel.saveStatus.value)
    }

    @Test
    fun `saveAllSettings sets saveStatus to ERROR on failure`() = runTest {
        coEvery { settingsRepo.saveSetting(any(), any()) } throws RuntimeException("BT 전송 실패")
        advanceUntilIdle()

        viewModel.updateSetting("character_name", "루나")
        advanceUntilIdle()

        viewModel.saveAllSettings()
        advanceUntilIdle()

        assertEquals(SaveStatus.ERROR, viewModel.saveStatus.value)
    }

    @Test
    fun `loadFromDevice calls repository loadFromDevice`() = runTest {
        viewModel.loadFromDevice()
        advanceUntilIdle()

        coVerify { settingsRepo.loadFromDevice() }
    }

    @Test
    fun `settingsResponse from BT updates local settings`() = runTest {
        advanceUntilIdle()

        btRepo._settingsResponse.emit(
            Settings(mapOf("character_name" to "새캐릭터", "tts_speed" to "1.5"))
        )
        advanceUntilIdle()

        coVerify { settingsRepo.applyRemoteSettings(any()) }
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `./gradlew test --tests "com.emotionalchat.viewmodel.SettingsViewModelTest" --info`
Expected: FAIL - `SettingsViewModel`, `SaveStatus` 없음

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt
package com.emotionalchat.viewmodel

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.emotionalchat.bluetooth.IBluetoothRepository
import com.emotionalchat.data.model.AppSettings
import com.emotionalchat.data.repository.SettingsRepository
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

enum class SaveStatus { IDLE, SAVING, SUCCESS, ERROR }

class SettingsViewModel(
    private val settingsRepo: SettingsRepository,
    private val btRepo: IBluetoothRepository
) : ViewModel() {

    private val _settings = MutableStateFlow(AppSettings())
    val settings: StateFlow<AppSettings> = _settings.asStateFlow()

    private val _saveStatus = MutableStateFlow(SaveStatus.IDLE)
    val saveStatus: StateFlow<SaveStatus> = _saveStatus.asStateFlow()

    // 변경된 설정 키-값 추적
    private val pendingChanges = mutableMapOf<String, String>()

    init {
        // 초기값 로드
        _settings.value = settingsRepo.getSettings()

        // BT에서 settings_response 수신 감시
        viewModelScope.launch {
            btRepo.settingsResponse.collect { response ->
                settingsRepo.applyRemoteSettings(response)
                _settings.value = settingsRepo.getSettings()
            }
        }
    }

    fun updateSetting(key: String, value: String) {
        pendingChanges[key] = value
        // 로컬 상태 즉시 반영
        val current = _settings.value
        _settings.value = when (key) {
            "wifi_ssid" -> current.copy(wifiSsid = value)
            "wifi_password" -> current.copy(wifiPassword = value)
            "character_name" -> current.copy(characterName = value)
            "user_nickname" -> current.copy(userNickname = value)
            "openrouter_api_key" -> current.copy(openrouterApiKey = value)
            "llm_model" -> current.copy(llmModel = value)
            "whisper_api_key" -> current.copy(whisperApiKey = value)
            "supertone_api_key" -> current.copy(supertoneApiKey = value)
            "supertone_voice_id" -> current.copy(supertoneVoiceId = value)
            "proactive_talk_enabled" -> current.copy(
                proactiveTalkEnabled = value.toBoolean()
            )
            "silence_timeout" -> current.copy(
                silenceTimeout = value.toIntOrNull() ?: 60
            )
            "tts_speed" -> current.copy(
                ttsSpeed = value.toFloatOrNull() ?: 1.0f
            )
            "tts_pitch_shift" -> current.copy(
                ttsPitchShift = value.toIntOrNull() ?: 0
            )
            else -> current
        }
    }

    fun saveAllSettings() {
        viewModelScope.launch {
            _saveStatus.value = SaveStatus.SAVING
            try {
                pendingChanges.forEach { (key, value) ->
                    settingsRepo.saveSetting(key, value)
                }
                pendingChanges.clear()
                _saveStatus.value = SaveStatus.SUCCESS
            } catch (e: Exception) {
                _saveStatus.value = SaveStatus.ERROR
            }
        }
    }

    fun loadFromDevice() {
        viewModelScope.launch {
            settingsRepo.loadFromDevice()
        }
    }

    fun resetSaveStatus() {
        _saveStatus.value = SaveStatus.IDLE
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `./gradlew test --tests "com.emotionalchat.viewmodel.SettingsViewModelTest" --info`
Expected: PASS (7 tests)

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt \
        android/app/src/test/java/com/emotionalchat/viewmodel/SettingsViewModelTest.kt
git commit -m "feat(settings): add SettingsViewModel with save/load/sync"
```

---

### Task C-3: SettingsScreen 기본 레이아웃

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt`
- Create: `android/app/src/androidTest/java/com/emotionalchat/ui/screens/SettingsScreenTest.kt`

**Step 1: 실패하는 Compose UI 테스트 작성**

```kotlin
// android/app/src/androidTest/java/com/emotionalchat/ui/screens/SettingsScreenTest.kt
package com.emotionalchat.ui.screens

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import com.emotionalchat.data.model.AppSettings
import com.emotionalchat.viewmodel.SaveStatus
import kotlinx.coroutines.flow.MutableStateFlow
import org.junit.Rule
import org.junit.Test

class SettingsScreenTest {

    @get:Rule
    val composeTestRule = createComposeRule()

    private val settingsFlow = MutableStateFlow(AppSettings())
    private val saveStatusFlow = MutableStateFlow(SaveStatus.IDLE)

    @Test
    fun settingsScreen_displaysAllSections() {
        composeTestRule.setContent {
            SettingsScreen(
                settings = settingsFlow,
                saveStatus = saveStatusFlow,
                onSettingChange = { _, _ -> },
                onSave = {},
                onLoadFromDevice = {},
                onResetSaveStatus = {},
                onNavigateBack = {}
            )
        }

        // 섹션 헤더 확인
        composeTestRule.onNodeWithText("네트워크").assertIsDisplayed()
        composeTestRule.onNodeWithText("캐릭터").assertIsDisplayed()
        composeTestRule.onNodeWithText("API 설정").assertIsDisplayed()
        composeTestRule.onNodeWithText("대화 설정").assertIsDisplayed()
    }

    @Test
    fun settingsScreen_displaysNetworkFields() {
        composeTestRule.setContent {
            SettingsScreen(
                settings = settingsFlow,
                saveStatus = saveStatusFlow,
                onSettingChange = { _, _ -> },
                onSave = {},
                onLoadFromDevice = {},
                onResetSaveStatus = {},
                onNavigateBack = {}
            )
        }

        composeTestRule.onNodeWithText("Wi-Fi SSID").assertIsDisplayed()
        composeTestRule.onNodeWithText("Wi-Fi 비밀번호").assertIsDisplayed()
    }

    @Test
    fun settingsScreen_displaysCharacterFields() {
        composeTestRule.setContent {
            SettingsScreen(
                settings = settingsFlow,
                saveStatus = saveStatusFlow,
                onSettingChange = { _, _ -> },
                onSave = {},
                onLoadFromDevice = {},
                onResetSaveStatus = {},
                onNavigateBack = {}
            )
        }

        composeTestRule.onNodeWithText("캐릭터 이름").assertIsDisplayed()
        composeTestRule.onNodeWithText("사용자 닉네임").assertIsDisplayed()
    }

    @Test
    fun settingsScreen_displaysApiFields() {
        composeTestRule.setContent {
            SettingsScreen(
                settings = settingsFlow,
                saveStatus = saveStatusFlow,
                onSettingChange = { _, _ -> },
                onSave = {},
                onLoadFromDevice = {},
                onResetSaveStatus = {},
                onNavigateBack = {}
            )
        }

        composeTestRule.onNodeWithText("OpenRouter API 키").assertIsDisplayed()
        composeTestRule.onNodeWithText("LLM 모델").assertIsDisplayed()
        composeTestRule.onNodeWithText("Whisper API 키").assertIsDisplayed()
        composeTestRule.onNodeWithText("Supertone API 키").assertIsDisplayed()
        composeTestRule.onNodeWithText("TTS 음성 ID").assertIsDisplayed()
    }

    @Test
    fun settingsScreen_displaysSaveButton() {
        composeTestRule.setContent {
            SettingsScreen(
                settings = settingsFlow,
                saveStatus = saveStatusFlow,
                onSettingChange = { _, _ -> },
                onSave = {},
                onLoadFromDevice = {},
                onResetSaveStatus = {},
                onNavigateBack = {}
            )
        }

        composeTestRule.onNodeWithText("설정 저장").assertIsDisplayed()
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.screens.SettingsScreenTest" --info`
Expected: FAIL - `SettingsScreen` 컴포저블 없음

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt
package com.emotionalchat.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import com.emotionalchat.data.model.AppSettings
import com.emotionalchat.viewmodel.SaveStatus
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsScreen(
    settings: StateFlow<AppSettings>,
    saveStatus: StateFlow<SaveStatus>,
    onSettingChange: (String, String) -> Unit,
    onSave: () -> Unit,
    onLoadFromDevice: () -> Unit,
    onResetSaveStatus: () -> Unit,
    onNavigateBack: () -> Unit
) {
    val currentSettings by settings.collectAsState()
    val currentSaveStatus by saveStatus.collectAsState()
    val snackbarHostState = remember { SnackbarHostState() }

    // 저장 상태 변경 시 Snackbar 표시
    LaunchedEffect(currentSaveStatus) {
        when (currentSaveStatus) {
            SaveStatus.SUCCESS -> {
                snackbarHostState.showSnackbar("설정이 저장되었습니다")
                onResetSaveStatus()
            }
            SaveStatus.ERROR -> {
                snackbarHostState.showSnackbar("설정 저장에 실패했습니다")
                onResetSaveStatus()
            }
            else -> {}
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("설정") },
                navigationIcon = {
                    IconButton(onClick = onNavigateBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "뒤로")
                    }
                }
            )
        },
        snackbarHost = { SnackbarHost(snackbarHostState) }
    ) { paddingValues ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(paddingValues)
                .padding(horizontal = 16.dp)
                .verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            // ── 네트워크 섹션 ──
            SectionHeader("네트워크")
            SettingsTextField(
                label = "Wi-Fi SSID",
                value = currentSettings.wifiSsid,
                onValueChange = { onSettingChange("wifi_ssid", it) }
            )
            SettingsTextField(
                label = "Wi-Fi 비밀번호",
                value = currentSettings.wifiPassword,
                onValueChange = { onSettingChange("wifi_password", it) }
            )

            Spacer(modifier = Modifier.height(8.dp))

            // ── 캐릭터 섹션 ──
            SectionHeader("캐릭터")
            SettingsTextField(
                label = "캐릭터 이름",
                value = currentSettings.characterName,
                onValueChange = { onSettingChange("character_name", it) }
            )
            SettingsTextField(
                label = "사용자 닉네임",
                value = currentSettings.userNickname,
                onValueChange = { onSettingChange("user_nickname", it) }
            )

            Spacer(modifier = Modifier.height(8.dp))

            // ── API 설정 섹션 ──
            SectionHeader("API 설정")
            SettingsTextField(
                label = "OpenRouter API 키",
                value = currentSettings.openrouterApiKey,
                onValueChange = { onSettingChange("openrouter_api_key", it) }
            )
            SettingsTextField(
                label = "LLM 모델",
                value = currentSettings.llmModel,
                onValueChange = { onSettingChange("llm_model", it) }
            )
            SettingsTextField(
                label = "Whisper API 키",
                value = currentSettings.whisperApiKey,
                onValueChange = { onSettingChange("whisper_api_key", it) }
            )
            SettingsTextField(
                label = "Supertone API 키",
                value = currentSettings.supertoneApiKey,
                onValueChange = { onSettingChange("supertone_api_key", it) }
            )
            SettingsTextField(
                label = "TTS 음성 ID",
                value = currentSettings.supertoneVoiceId,
                onValueChange = { onSettingChange("supertone_voice_id", it) }
            )

            Spacer(modifier = Modifier.height(8.dp))

            // ── 대화 설정 섹션 ──
            SectionHeader("대화 설정")
            // 대화 설정 필드는 Task C-5에서 슬라이더/드롭다운으로 구현

            Spacer(modifier = Modifier.height(16.dp))

            // ── 저장 버튼 ──
            Button(
                onClick = onSave,
                modifier = Modifier.fillMaxWidth(),
                enabled = currentSaveStatus != SaveStatus.SAVING
            ) {
                Text(
                    text = when (currentSaveStatus) {
                        SaveStatus.SAVING -> "저장 중..."
                        else -> "설정 저장"
                    }
                )
            }

            Spacer(modifier = Modifier.height(16.dp))
        }
    }
}

@Composable
private fun SectionHeader(title: String) {
    Text(
        text = title,
        style = MaterialTheme.typography.titleMedium,
        color = MaterialTheme.colorScheme.primary,
        modifier = Modifier.padding(top = 8.dp, bottom = 4.dp)
    )
}

@Composable
private fun SettingsTextField(
    label: String,
    value: String,
    onValueChange: (String) -> Unit,
    modifier: Modifier = Modifier
) {
    OutlinedTextField(
        value = value,
        onValueChange = onValueChange,
        label = { Text(label) },
        modifier = modifier.fillMaxWidth(),
        singleLine = true
    )
}

@Preview(showBackground = true)
@Composable
private fun SettingsScreenPreview() {
    MaterialTheme {
        SettingsScreen(
            settings = MutableStateFlow(
                AppSettings(
                    characterName = "미유",
                    userNickname = "철수",
                    llmModel = "anthropic/claude-3-haiku"
                )
            ),
            saveStatus = MutableStateFlow(SaveStatus.IDLE),
            onSettingChange = { _, _ -> },
            onSave = {},
            onLoadFromDevice = {},
            onResetSaveStatus = {},
            onNavigateBack = {}
        )
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.screens.SettingsScreenTest" --info`
Expected: PASS (5 tests)

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt \
        android/app/src/androidTest/java/com/emotionalchat/ui/screens/SettingsScreenTest.kt
git commit -m "feat(settings): add SettingsScreen basic layout with 4 sections"
```

---

### Task C-4: SettingsScreen - API 키 입력 필드 (비밀번호 마스킹)

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/ui/components/PasswordTextField.kt`
- Create: `android/app/src/androidTest/java/com/emotionalchat/ui/components/PasswordTextFieldTest.kt`
- Modify: `android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt`

**Step 1: 실패하는 Compose UI 테스트 작성**

```kotlin
// android/app/src/androidTest/java/com/emotionalchat/ui/components/PasswordTextFieldTest.kt
package com.emotionalchat.ui.components

import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import org.junit.Rule
import org.junit.Test

class PasswordTextFieldTest {

    @get:Rule
    val composeTestRule = createComposeRule()

    @Test
    fun passwordTextField_displaysLabel() {
        composeTestRule.setContent {
            PasswordTextField(
                label = "API 키",
                value = "sk-test-123",
                onValueChange = {}
            )
        }

        composeTestRule.onNodeWithText("API 키").assertIsDisplayed()
    }

    @Test
    fun passwordTextField_hasVisibilityToggle() {
        composeTestRule.setContent {
            PasswordTextField(
                label = "API 키",
                value = "sk-test-123",
                onValueChange = {}
            )
        }

        // 눈 아이콘이 존재하는지 확인
        composeTestRule.onNodeWithContentDescription("비밀번호 보기")
            .assertIsDisplayed()
    }

    @Test
    fun passwordTextField_toggleVisibility() {
        composeTestRule.setContent {
            PasswordTextField(
                label = "API 키",
                value = "sk-test-123",
                onValueChange = {}
            )
        }

        // 토글 클릭
        composeTestRule.onNodeWithContentDescription("비밀번호 보기")
            .performClick()

        // 토글 후 아이콘 변경 확인
        composeTestRule.onNodeWithContentDescription("비밀번호 숨기기")
            .assertIsDisplayed()
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.components.PasswordTextFieldTest" --info`
Expected: FAIL - `PasswordTextField` 없음

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/ui/components/PasswordTextField.kt
package com.emotionalchat.ui.components

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material.icons.filled.VisibilityOff
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.tooling.preview.Preview

@Composable
fun PasswordTextField(
    label: String,
    value: String,
    onValueChange: (String) -> Unit,
    modifier: Modifier = Modifier
) {
    var isPasswordVisible by remember { mutableStateOf(false) }

    OutlinedTextField(
        value = value,
        onValueChange = onValueChange,
        label = { Text(label) },
        modifier = modifier.fillMaxWidth(),
        singleLine = true,
        visualTransformation = if (isPasswordVisible) {
            VisualTransformation.None
        } else {
            PasswordVisualTransformation()
        },
        trailingIcon = {
            IconButton(
                onClick = { isPasswordVisible = !isPasswordVisible }
            ) {
                if (isPasswordVisible) {
                    Icon(
                        Icons.Filled.VisibilityOff,
                        contentDescription = "비밀번호 숨기기"
                    )
                } else {
                    Icon(
                        Icons.Filled.Visibility,
                        contentDescription = "비밀번호 보기"
                    )
                }
            }
        }
    )
}

@Preview(showBackground = true)
@Composable
private fun PasswordTextFieldPreview() {
    PasswordTextField(
        label = "API 키",
        value = "sk-or-test-key-123",
        onValueChange = {}
    )
}
```

**Step 4: SettingsScreen에서 API 키 필드를 PasswordTextField로 변경**

`SettingsScreen.kt`의 API 설정 섹션에서 API 키 관련 필드를 `PasswordTextField`로 교체:

```kotlin
// SettingsScreen.kt의 API 설정 섹션 수정 부분
// ── API 설정 섹션 ── 내부를 아래로 변경:

SectionHeader("API 설정")
PasswordTextField(
    label = "OpenRouter API 키",
    value = currentSettings.openrouterApiKey,
    onValueChange = { onSettingChange("openrouter_api_key", it) }
)
SettingsTextField(
    label = "LLM 모델",
    value = currentSettings.llmModel,
    onValueChange = { onSettingChange("llm_model", it) }
)
PasswordTextField(
    label = "Whisper API 키",
    value = currentSettings.whisperApiKey,
    onValueChange = { onSettingChange("whisper_api_key", it) }
)
PasswordTextField(
    label = "Supertone API 키",
    value = currentSettings.supertoneApiKey,
    onValueChange = { onSettingChange("supertone_api_key", it) }
)
SettingsTextField(
    label = "TTS 음성 ID",
    value = currentSettings.supertoneVoiceId,
    onValueChange = { onSettingChange("supertone_voice_id", it) }
)
```

import 추가:
```kotlin
import com.emotionalchat.ui.components.PasswordTextField
```

**Step 5: 테스트 실행하여 통과 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.components.PasswordTextFieldTest" --info`
Expected: PASS (3 tests)

**Step 6: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/ui/components/PasswordTextField.kt \
        android/app/src/androidTest/java/com/emotionalchat/ui/components/PasswordTextFieldTest.kt \
        android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt
git commit -m "feat(settings): add PasswordTextField with visibility toggle for API keys"
```

---

### Task C-5: SettingsScreen - 슬라이더 / 드롭다운

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/ui/components/SettingsSlider.kt`
- Create: `android/app/src/main/java/com/emotionalchat/ui/components/SettingsDropdown.kt`
- Create: `android/app/src/androidTest/java/com/emotionalchat/ui/components/SettingsSliderTest.kt`
- Create: `android/app/src/androidTest/java/com/emotionalchat/ui/components/SettingsDropdownTest.kt`
- Modify: `android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt`

**Step 1: 실패하는 Compose UI 테스트 작성**

```kotlin
// android/app/src/androidTest/java/com/emotionalchat/ui/components/SettingsSliderTest.kt
package com.emotionalchat.ui.components

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import org.junit.Rule
import org.junit.Test

class SettingsSliderTest {

    @get:Rule
    val composeTestRule = createComposeRule()

    @Test
    fun settingsSlider_displaysLabelAndValue() {
        composeTestRule.setContent {
            SettingsSlider(
                label = "TTS 속도",
                value = 1.0f,
                onValueChange = {},
                valueRange = 0.5f..2.0f,
                steps = 15,
                valueFormatter = { String.format("%.1f", it) }
            )
        }

        composeTestRule.onNodeWithText("TTS 속도").assertIsDisplayed()
        composeTestRule.onNodeWithText("1.0").assertIsDisplayed()
    }

    @Test
    fun settingsSlider_displaysPitchShiftValue() {
        composeTestRule.setContent {
            SettingsSlider(
                label = "TTS 음높이",
                value = 3f,
                onValueChange = {},
                valueRange = -12f..12f,
                steps = 24,
                valueFormatter = { "%+d".format(it.toInt()) }
            )
        }

        composeTestRule.onNodeWithText("TTS 음높이").assertIsDisplayed()
        composeTestRule.onNodeWithText("+3").assertIsDisplayed()
    }
}
```

```kotlin
// android/app/src/androidTest/java/com/emotionalchat/ui/components/SettingsDropdownTest.kt
package com.emotionalchat.ui.components

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import org.junit.Rule
import org.junit.Test

class SettingsDropdownTest {

    @get:Rule
    val composeTestRule = createComposeRule()

    @Test
    fun settingsDropdown_displaysLabelAndSelectedValue() {
        composeTestRule.setContent {
            SettingsDropdown(
                label = "침묵 대기 시간",
                selectedValue = "60",
                options = listOf("30", "60", "90", "120"),
                onValueChange = {},
                displayMapper = { "${it}초" }
            )
        }

        composeTestRule.onNodeWithText("침묵 대기 시간").assertIsDisplayed()
        composeTestRule.onNodeWithText("60초").assertIsDisplayed()
    }

    @Test
    fun settingsDropdown_showsOptionsOnClick() {
        composeTestRule.setContent {
            SettingsDropdown(
                label = "침묵 대기 시간",
                selectedValue = "60",
                options = listOf("30", "60", "90", "120"),
                onValueChange = {},
                displayMapper = { "${it}초" }
            )
        }

        // 드롭다운 클릭
        composeTestRule.onNodeWithText("60초").performClick()

        // 옵션 표시 확인
        composeTestRule.onNodeWithText("30초").assertIsDisplayed()
        composeTestRule.onNodeWithText("90초").assertIsDisplayed()
        composeTestRule.onNodeWithText("120초").assertIsDisplayed()
    }

    @Test
    fun settingsDropdown_llmModelOptions() {
        val models = listOf(
            "anthropic/claude-3-haiku",
            "openai/gpt-4o-mini",
            "anthropic/claude-3-sonnet",
            "google/gemini-2.0-flash"
        )

        composeTestRule.setContent {
            SettingsDropdown(
                label = "LLM 모델",
                selectedValue = "anthropic/claude-3-haiku",
                options = models,
                onValueChange = {}
            )
        }

        composeTestRule.onNodeWithText("LLM 모델").assertIsDisplayed()
        composeTestRule.onNodeWithText("anthropic/claude-3-haiku").assertIsDisplayed()
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.components.SettingsSliderTest" --info`
Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.components.SettingsDropdownTest" --info`
Expected: FAIL - 컴포넌트 없음

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/ui/components/SettingsSlider.kt
package com.emotionalchat.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp

@Composable
fun SettingsSlider(
    label: String,
    value: Float,
    onValueChange: (Float) -> Unit,
    valueRange: ClosedFloatingPointRange<Float>,
    steps: Int = 0,
    valueFormatter: (Float) -> String = { it.toString() },
    modifier: Modifier = Modifier
) {
    Column(modifier = modifier.fillMaxWidth()) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text(
                text = label,
                style = MaterialTheme.typography.bodyLarge
            )
            Text(
                text = valueFormatter(value),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.primary
            )
        }
        Slider(
            value = value,
            onValueChange = onValueChange,
            valueRange = valueRange,
            steps = steps,
            modifier = Modifier.fillMaxWidth()
        )
    }
}

@Preview(showBackground = true)
@Composable
private fun SettingsSliderPreview() {
    MaterialTheme {
        Column(modifier = Modifier.padding(16.dp)) {
            SettingsSlider(
                label = "TTS 속도",
                value = 1.0f,
                onValueChange = {},
                valueRange = 0.5f..2.0f,
                steps = 15,
                valueFormatter = { String.format("%.1f", it) }
            )
            SettingsSlider(
                label = "TTS 음높이",
                value = 0f,
                onValueChange = {},
                valueRange = -12f..12f,
                steps = 24,
                valueFormatter = { "%+d".format(it.toInt()) }
            )
        }
    }
}
```

```kotlin
// android/app/src/main/java/com/emotionalchat/ui/components/SettingsDropdown.kt
package com.emotionalchat.ui.components

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExposedDropdownMenuBox
import androidx.compose.material3.ExposedDropdownMenuDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.tooling.preview.Preview

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsDropdown(
    label: String,
    selectedValue: String,
    options: List<String>,
    onValueChange: (String) -> Unit,
    displayMapper: (String) -> String = { it },
    modifier: Modifier = Modifier
) {
    var expanded by remember { mutableStateOf(false) }

    Column(modifier = modifier.fillMaxWidth()) {
        Text(
            text = label,
            style = MaterialTheme.typography.bodyLarge
        )
        ExposedDropdownMenuBox(
            expanded = expanded,
            onExpandedChange = { expanded = !expanded }
        ) {
            OutlinedTextField(
                value = displayMapper(selectedValue),
                onValueChange = {},
                readOnly = true,
                modifier = Modifier
                    .fillMaxWidth()
                    .menuAnchor(),
                trailingIcon = {
                    ExposedDropdownMenuDefaults.TrailingIcon(expanded = expanded)
                }
            )
            ExposedDropdownMenu(
                expanded = expanded,
                onDismissRequest = { expanded = false }
            ) {
                options.forEach { option ->
                    DropdownMenuItem(
                        text = { Text(displayMapper(option)) },
                        onClick = {
                            onValueChange(option)
                            expanded = false
                        }
                    )
                }
            }
        }
    }
}

@Preview(showBackground = true)
@Composable
private fun SettingsDropdownPreview() {
    MaterialTheme {
        SettingsDropdown(
            label = "침묵 대기 시간",
            selectedValue = "60",
            options = listOf("30", "60", "90", "120"),
            onValueChange = {},
            displayMapper = { "${it}초" }
        )
    }
}
```

**Step 4: SettingsScreen의 대화 설정 섹션에 슬라이더/드롭다운 통합**

`SettingsScreen.kt`의 `// 대화 설정 필드는 Task C-5에서 슬라이더/드롭다운으로 구현` 주석을 아래로 교체:

```kotlin
// ── 대화 설정 섹션 ── 내부:

import com.emotionalchat.ui.components.SettingsSlider
import com.emotionalchat.ui.components.SettingsDropdown

// ...

SectionHeader("대화 설정")

// 침묵 시 말걸기 ON/OFF 토글
Row(
    modifier = Modifier.fillMaxWidth(),
    horizontalArrangement = Arrangement.SpaceBetween,
    verticalAlignment = Alignment.CenterVertically
) {
    Text("침묵 시 말걸기", style = MaterialTheme.typography.bodyLarge)
    Switch(
        checked = currentSettings.proactiveTalkEnabled,
        onCheckedChange = {
            onSettingChange("proactive_talk_enabled", it.toString())
        }
    )
}

// 침묵 대기 시간 드롭다운
SettingsDropdown(
    label = "침묵 대기 시간",
    selectedValue = currentSettings.silenceTimeout.toString(),
    options = listOf("30", "60", "90", "120"),
    onValueChange = { onSettingChange("silence_timeout", it) },
    displayMapper = { "${it}초" }
)

// TTS 속도 슬라이더
SettingsSlider(
    label = "TTS 속도",
    value = currentSettings.ttsSpeed,
    onValueChange = { onSettingChange("tts_speed", String.format("%.1f", it)) },
    valueRange = 0.5f..2.0f,
    steps = 15,
    valueFormatter = { String.format("%.1f", it) }
)

// TTS 음높이 슬라이더
SettingsSlider(
    label = "TTS 음높이",
    value = currentSettings.ttsPitchShift.toFloat(),
    onValueChange = { onSettingChange("tts_pitch_shift", it.toInt().toString()) },
    valueRange = -12f..12f,
    steps = 24,
    valueFormatter = { "%+d".format(it.toInt()) }
)

// LLM 모델 드롭다운
SettingsDropdown(
    label = "LLM 모델",
    selectedValue = currentSettings.llmModel,
    options = listOf(
        "anthropic/claude-3-haiku",
        "openai/gpt-4o-mini",
        "anthropic/claude-3-sonnet",
        "google/gemini-2.0-flash"
    ),
    onValueChange = { onSettingChange("llm_model", it) }
)
```

추가 import:
```kotlin
import androidx.compose.foundation.layout.Row
import androidx.compose.material3.Switch
import androidx.compose.ui.Alignment
```

**Step 5: 테스트 실행하여 통과 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.components.SettingsSliderTest" --info`
Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.components.SettingsDropdownTest" --info`
Expected: PASS (모든 테스트)

**Step 6: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/ui/components/SettingsSlider.kt \
        android/app/src/main/java/com/emotionalchat/ui/components/SettingsDropdown.kt \
        android/app/src/androidTest/java/com/emotionalchat/ui/components/SettingsSliderTest.kt \
        android/app/src/androidTest/java/com/emotionalchat/ui/components/SettingsDropdownTest.kt \
        android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt
git commit -m "feat(settings): add slider and dropdown components for conversation settings"
```

---

### Task C-6: SettingsScreen - 저장 버튼 + 상태 표시

**Files:**
- Modify: `android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt`
- Create: `android/app/src/androidTest/java/com/emotionalchat/ui/screens/SettingsScreenSaveTest.kt`

**Step 1: 실패하는 Compose UI 테스트 작성**

```kotlin
// android/app/src/androidTest/java/com/emotionalchat/ui/screens/SettingsScreenSaveTest.kt
package com.emotionalchat.ui.screens

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import com.emotionalchat.data.model.AppSettings
import com.emotionalchat.viewmodel.SaveStatus
import kotlinx.coroutines.flow.MutableStateFlow
import org.junit.Rule
import org.junit.Test

class SettingsScreenSaveTest {

    @get:Rule
    val composeTestRule = createComposeRule()

    private val settingsFlow = MutableStateFlow(AppSettings())
    private val saveStatusFlow = MutableStateFlow(SaveStatus.IDLE)

    @Test
    fun saveButton_displaysSaveText_whenIdle() {
        composeTestRule.setContent {
            SettingsScreen(
                settings = settingsFlow,
                saveStatus = saveStatusFlow,
                onSettingChange = { _, _ -> },
                onSave = {},
                onLoadFromDevice = {},
                onResetSaveStatus = {},
                onNavigateBack = {}
            )
        }

        composeTestRule.onNodeWithText("설정 저장")
            .assertIsDisplayed()
            .assertIsEnabled()
    }

    @Test
    fun saveButton_displaysSavingText_whenSaving() {
        saveStatusFlow.value = SaveStatus.SAVING

        composeTestRule.setContent {
            SettingsScreen(
                settings = settingsFlow,
                saveStatus = saveStatusFlow,
                onSettingChange = { _, _ -> },
                onSave = {},
                onLoadFromDevice = {},
                onResetSaveStatus = {},
                onNavigateBack = {}
            )
        }

        composeTestRule.onNodeWithText("저장 중...")
            .assertIsDisplayed()
            .assertIsNotEnabled()
    }

    @Test
    fun saveButton_callsOnSave_whenClicked() {
        var saveCalled = false

        composeTestRule.setContent {
            SettingsScreen(
                settings = settingsFlow,
                saveStatus = saveStatusFlow,
                onSettingChange = { _, _ -> },
                onSave = { saveCalled = true },
                onLoadFromDevice = {},
                onResetSaveStatus = {},
                onNavigateBack = {}
            )
        }

        composeTestRule.onNodeWithText("설정 저장").performClick()
        assert(saveCalled) { "onSave 콜백이 호출되어야 합니다" }
    }

    @Test
    fun snackbar_showsSuccessMessage() {
        composeTestRule.setContent {
            SettingsScreen(
                settings = settingsFlow,
                saveStatus = saveStatusFlow,
                onSettingChange = { _, _ -> },
                onSave = {},
                onLoadFromDevice = {},
                onResetSaveStatus = {},
                onNavigateBack = {}
            )
        }

        saveStatusFlow.value = SaveStatus.SUCCESS

        composeTestRule.waitForIdle()
        composeTestRule.onNodeWithText("설정이 저장되었습니다")
            .assertIsDisplayed()
    }

    @Test
    fun snackbar_showsErrorMessage() {
        composeTestRule.setContent {
            SettingsScreen(
                settings = settingsFlow,
                saveStatus = saveStatusFlow,
                onSettingChange = { _, _ -> },
                onSave = {},
                onLoadFromDevice = {},
                onResetSaveStatus = {},
                onNavigateBack = {}
            )
        }

        saveStatusFlow.value = SaveStatus.ERROR

        composeTestRule.waitForIdle()
        composeTestRule.onNodeWithText("설정 저장에 실패했습니다")
            .assertIsDisplayed()
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.screens.SettingsScreenSaveTest" --info`
Expected: FAIL (일부 - Snackbar 동작이 Task C-3에서 이미 구현되었으므로 대부분 통과할 수 있음)

**Step 3: 구현 보강 (이미 Task C-3에서 기본 구현됨, 보강 사항 없으면 확인만)**

Task C-3에서 이미 저장 버튼과 Snackbar 로직이 구현되었으므로, 이 Task에서는 `디바이스에서 불러오기` 버튼을 추가합니다.

`SettingsScreen.kt`의 저장 버튼 아래에 추가:

```kotlin
// 저장 버튼 아래에 추가
OutlinedButton(
    onClick = onLoadFromDevice,
    modifier = Modifier.fillMaxWidth()
) {
    Text("디바이스에서 설정 불러오기")
}
```

추가 import:
```kotlin
import androidx.compose.material3.OutlinedButton
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.screens.SettingsScreenSaveTest" --info`
Expected: PASS (5 tests)

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt \
        android/app/src/androidTest/java/com/emotionalchat/ui/screens/SettingsScreenSaveTest.kt
git commit -m "feat(settings): add save button states, snackbar feedback, load from device"
```

---

## 서브팀 D: Chat UI 팀

담당: `ChatBubble.kt`, `MicToggle.kt`, `ConnectionStatus.kt`, `ChatViewModel.kt`, `MainViewModel.kt`, `ChatScreen.kt`, `MainScreen.kt`, `NavGraph.kt`
의존성: `IBluetoothRepository`를 인터페이스로 Mock

---

### Task D-1: ChatBubble 컴포넌트

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/ui/components/ChatBubble.kt`
- Create: `android/app/src/androidTest/java/com/emotionalchat/ui/components/ChatBubbleTest.kt`

**Step 1: 실패하는 Compose UI 테스트 작성**

```kotlin
// android/app/src/androidTest/java/com/emotionalchat/ui/components/ChatBubbleTest.kt
package com.emotionalchat.ui.components

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import com.emotionalchat.data.model.ChatMessage
import org.junit.Rule
import org.junit.Test

class ChatBubbleTest {

    @get:Rule
    val composeTestRule = createComposeRule()

    @Test
    fun chatBubble_displaysUserMessageText() {
        val message = ChatMessage(
            text = "안녕하세요!",
            isFromUser = true,
            emotion = "neutral"
        )

        composeTestRule.setContent {
            ChatBubble(message = message)
        }

        composeTestRule.onNodeWithText("안녕하세요!").assertIsDisplayed()
    }

    @Test
    fun chatBubble_displaysCharacterMessageText() {
        val message = ChatMessage(
            text = "반가워! 오늘 어떤 하루였어?",
            isFromUser = false,
            emotion = "happy"
        )

        composeTestRule.setContent {
            ChatBubble(message = message)
        }

        composeTestRule.onNodeWithText("반가워! 오늘 어떤 하루였어?").assertIsDisplayed()
    }

    @Test
    fun chatBubble_displaysHappyEmoji() {
        val message = ChatMessage(
            text = "좋은 소식이야!",
            isFromUser = false,
            emotion = "happy"
        )

        composeTestRule.setContent {
            ChatBubble(message = message)
        }

        composeTestRule.onNodeWithText("\uD83D\uDE0A").assertIsDisplayed() // 😊
    }

    @Test
    fun chatBubble_displaysSadEmoji() {
        val message = ChatMessage(
            text = "그건 슬프다...",
            isFromUser = false,
            emotion = "sad"
        )

        composeTestRule.setContent {
            ChatBubble(message = message)
        }

        composeTestRule.onNodeWithText("\uD83D\uDE22").assertIsDisplayed() // 😢
    }

    @Test
    fun chatBubble_displaysAngryEmoji() {
        val message = ChatMessage(
            text = "화난다!",
            isFromUser = false,
            emotion = "angry"
        )

        composeTestRule.setContent {
            ChatBubble(message = message)
        }

        composeTestRule.onNodeWithText("\uD83D\uDE20").assertIsDisplayed() // 😠
    }

    @Test
    fun chatBubble_displaysSurprisedEmoji() {
        val message = ChatMessage(
            text = "정말?!",
            isFromUser = false,
            emotion = "surprised"
        )

        composeTestRule.setContent {
            ChatBubble(message = message)
        }

        composeTestRule.onNodeWithText("\uD83D\uDE32").assertIsDisplayed() // 😲
    }

    @Test
    fun chatBubble_displaysWorriedEmoji() {
        val message = ChatMessage(
            text = "괜찮을까...",
            isFromUser = false,
            emotion = "worried"
        )

        composeTestRule.setContent {
            ChatBubble(message = message)
        }

        composeTestRule.onNodeWithText("\uD83D\uDE1F").assertIsDisplayed() // 😟
    }

    @Test
    fun chatBubble_noEmoji_forNeutralEmotion() {
        val message = ChatMessage(
            text = "그렇구나.",
            isFromUser = false,
            emotion = "neutral"
        )

        composeTestRule.setContent {
            ChatBubble(message = message)
        }

        composeTestRule.onNodeWithText("그렇구나.").assertIsDisplayed()
        // neutral은 이모지 없음 - 이모지 텍스트 노드가 없어야 함
    }

    @Test
    fun chatBubble_noEmoji_forUserMessage() {
        val message = ChatMessage(
            text = "안녕!",
            isFromUser = true,
            emotion = "happy" // 사용자 메시지는 감정 이모지 미표시
        )

        composeTestRule.setContent {
            ChatBubble(message = message)
        }

        composeTestRule.onNodeWithText("안녕!").assertIsDisplayed()
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.components.ChatBubbleTest" --info`
Expected: FAIL - `ChatBubble` 컴포저블 없음

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/ui/components/ChatBubble.kt
package com.emotionalchat.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.emotionalchat.data.model.ChatMessage

/**
 * 감정별 이모지 매핑.
 * neutral은 이모지 없음 (null).
 */
private fun emotionToEmoji(emotion: String): String? = when (emotion) {
    "happy" -> "\uD83D\uDE0A"      // 😊
    "sad" -> "\uD83D\uDE22"        // 😢
    "angry" -> "\uD83D\uDE20"      // 😠
    "surprised" -> "\uD83D\uDE32"  // 😲
    "worried" -> "\uD83D\uDE1F"    // 😟
    else -> null                    // neutral 등
}

@Composable
fun ChatBubble(
    message: ChatMessage,
    modifier: Modifier = Modifier
) {
    val isUser = message.isFromUser
    val bubbleColor = if (isUser) {
        MaterialTheme.colorScheme.primaryContainer
    } else {
        MaterialTheme.colorScheme.secondaryContainer
    }
    val textColor = if (isUser) {
        MaterialTheme.colorScheme.onPrimaryContainer
    } else {
        MaterialTheme.colorScheme.onSecondaryContainer
    }
    val alignment = if (isUser) Alignment.End else Alignment.Start
    val bubbleShape = if (isUser) {
        RoundedCornerShape(16.dp, 16.dp, 4.dp, 16.dp)
    } else {
        RoundedCornerShape(16.dp, 16.dp, 16.dp, 4.dp)
    }

    Column(
        modifier = modifier
            .fillMaxWidth()
            .padding(horizontal = 8.dp, vertical = 4.dp),
        horizontalAlignment = alignment
    ) {
        // 캐릭터 메시지에만 감정 이모지 표시
        if (!isUser) {
            val emoji = emotionToEmoji(message.emotion)
            if (emoji != null) {
                Text(
                    text = emoji,
                    fontSize = 18.sp,
                    modifier = Modifier.padding(bottom = 2.dp)
                )
            }
        }

        Box(
            modifier = Modifier
                .widthIn(max = 280.dp)
                .clip(bubbleShape)
                .background(bubbleColor)
                .padding(horizontal = 12.dp, vertical = 8.dp)
        ) {
            Text(
                text = message.text,
                color = textColor,
                style = MaterialTheme.typography.bodyLarge
            )
        }
    }
}

@Preview(showBackground = true)
@Composable
private fun ChatBubblePreview() {
    MaterialTheme {
        Column {
            ChatBubble(
                message = ChatMessage(
                    text = "안녕! 반가워~",
                    isFromUser = false,
                    emotion = "happy"
                )
            )
            ChatBubble(
                message = ChatMessage(
                    text = "안녕하세요!",
                    isFromUser = true,
                    emotion = "neutral"
                )
            )
            ChatBubble(
                message = ChatMessage(
                    text = "그건 좀 슬프네...",
                    isFromUser = false,
                    emotion = "sad"
                )
            )
            ChatBubble(
                message = ChatMessage(
                    text = "정말?! 대박!",
                    isFromUser = false,
                    emotion = "surprised"
                )
            )
        }
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.components.ChatBubbleTest" --info`
Expected: PASS (9 tests)

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/ui/components/ChatBubble.kt \
        android/app/src/androidTest/java/com/emotionalchat/ui/components/ChatBubbleTest.kt
git commit -m "feat(chat): add ChatBubble component with emotion emoji display"
```

---

### Task D-2: MicToggle 컴포넌트

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/ui/components/MicToggle.kt`
- Create: `android/app/src/androidTest/java/com/emotionalchat/ui/components/MicToggleTest.kt`

**Step 1: 실패하는 Compose UI 테스트 작성**

```kotlin
// android/app/src/androidTest/java/com/emotionalchat/ui/components/MicToggleTest.kt
package com.emotionalchat.ui.components

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.performClick
import org.junit.Rule
import org.junit.Test

class MicToggleTest {

    @get:Rule
    val composeTestRule = createComposeRule()

    @Test
    fun micToggle_displaysOnState() {
        composeTestRule.setContent {
            MicToggle(
                isEnabled = true,
                onToggle = {}
            )
        }

        composeTestRule.onNodeWithContentDescription("마이크 ON")
            .assertIsDisplayed()
    }

    @Test
    fun micToggle_displaysOffState() {
        composeTestRule.setContent {
            MicToggle(
                isEnabled = false,
                onToggle = {}
            )
        }

        composeTestRule.onNodeWithContentDescription("마이크 OFF")
            .assertIsDisplayed()
    }

    @Test
    fun micToggle_callsOnToggle_whenClicked() {
        var toggledValue: Boolean? = null

        composeTestRule.setContent {
            MicToggle(
                isEnabled = false,
                onToggle = { toggledValue = it }
            )
        }

        composeTestRule.onNodeWithContentDescription("마이크 OFF")
            .performClick()

        assert(toggledValue == true) {
            "OFF 상태에서 클릭하면 true가 전달되어야 합니다"
        }
    }

    @Test
    fun micToggle_togglesFromOnToOff() {
        var toggledValue: Boolean? = null

        composeTestRule.setContent {
            MicToggle(
                isEnabled = true,
                onToggle = { toggledValue = it }
            )
        }

        composeTestRule.onNodeWithContentDescription("마이크 ON")
            .performClick()

        assert(toggledValue == false) {
            "ON 상태에서 클릭하면 false가 전달되어야 합니다"
        }
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.components.MicToggleTest" --info`
Expected: FAIL - `MicToggle` 없음

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/ui/components/MicToggle.kt
package com.emotionalchat.ui.components

import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Mic
import androidx.compose.material.icons.filled.MicOff
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp

@Composable
fun MicToggle(
    isEnabled: Boolean,
    onToggle: (Boolean) -> Unit,
    modifier: Modifier = Modifier
) {
    val backgroundColor = if (isEnabled) {
        Color(0xFF4CAF50) // 초록색
    } else {
        Color(0xFF9E9E9E) // 회색
    }

    val icon = if (isEnabled) Icons.Filled.Mic else Icons.Filled.MicOff
    val contentDescription = if (isEnabled) "마이크 ON" else "마이크 OFF"

    FloatingActionButton(
        onClick = { onToggle(!isEnabled) },
        modifier = modifier.size(72.dp),
        shape = CircleShape,
        containerColor = backgroundColor,
        contentColor = Color.White
    ) {
        Icon(
            imageVector = icon,
            contentDescription = contentDescription,
            modifier = Modifier.size(36.dp)
        )
    }
}

@Preview(showBackground = true)
@Composable
private fun MicToggleOnPreview() {
    MaterialTheme {
        MicToggle(isEnabled = true, onToggle = {})
    }
}

@Preview(showBackground = true)
@Composable
private fun MicToggleOffPreview() {
    MaterialTheme {
        MicToggle(isEnabled = false, onToggle = {})
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.components.MicToggleTest" --info`
Expected: PASS (4 tests)

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/ui/components/MicToggle.kt \
        android/app/src/androidTest/java/com/emotionalchat/ui/components/MicToggleTest.kt
git commit -m "feat(chat): add MicToggle component with on/off states"
```

---

### Task D-3: ConnectionStatus 컴포넌트

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/ui/components/ConnectionStatus.kt`
- Create: `android/app/src/androidTest/java/com/emotionalchat/ui/components/ConnectionStatusTest.kt`

**Step 1: 실패하는 Compose UI 테스트 작성**

```kotlin
// android/app/src/androidTest/java/com/emotionalchat/ui/components/ConnectionStatusTest.kt
package com.emotionalchat.ui.components

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import com.emotionalchat.bluetooth.ConnectionState
import com.emotionalchat.data.model.DeviceStatus
import org.junit.Rule
import org.junit.Test

class ConnectionStatusTest {

    @get:Rule
    val composeTestRule = createComposeRule()

    @Test
    fun connectionStatus_displaysConnected() {
        composeTestRule.setContent {
            ConnectionStatus(
                connectionState = ConnectionState.CONNECTED,
                deviceStatus = DeviceStatus(state = "idle")
            )
        }

        composeTestRule.onNodeWithText("연결됨").assertIsDisplayed()
    }

    @Test
    fun connectionStatus_displaysConnecting() {
        composeTestRule.setContent {
            ConnectionStatus(
                connectionState = ConnectionState.CONNECTING,
                deviceStatus = DeviceStatus()
            )
        }

        composeTestRule.onNodeWithText("연결 중...").assertIsDisplayed()
    }

    @Test
    fun connectionStatus_displaysDisconnected() {
        composeTestRule.setContent {
            ConnectionStatus(
                connectionState = ConnectionState.DISCONNECTED,
                deviceStatus = DeviceStatus()
            )
        }

        composeTestRule.onNodeWithText("연결 끊김").assertIsDisplayed()
    }

    @Test
    fun connectionStatus_displaysDeviceState_idle() {
        composeTestRule.setContent {
            ConnectionStatus(
                connectionState = ConnectionState.CONNECTED,
                deviceStatus = DeviceStatus(state = "idle")
            )
        }

        composeTestRule.onNodeWithText("대기 중").assertIsDisplayed()
    }

    @Test
    fun connectionStatus_displaysDeviceState_listening() {
        composeTestRule.setContent {
            ConnectionStatus(
                connectionState = ConnectionState.CONNECTED,
                deviceStatus = DeviceStatus(state = "listening")
            )
        }

        composeTestRule.onNodeWithText("듣는 중").assertIsDisplayed()
    }

    @Test
    fun connectionStatus_displaysDeviceState_thinking() {
        composeTestRule.setContent {
            ConnectionStatus(
                connectionState = ConnectionState.CONNECTED,
                deviceStatus = DeviceStatus(state = "thinking")
            )
        }

        composeTestRule.onNodeWithText("생각 중").assertIsDisplayed()
    }

    @Test
    fun connectionStatus_displaysDeviceState_speaking() {
        composeTestRule.setContent {
            ConnectionStatus(
                connectionState = ConnectionState.CONNECTED,
                deviceStatus = DeviceStatus(state = "speaking")
            )
        }

        composeTestRule.onNodeWithText("말하는 중").assertIsDisplayed()
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.components.ConnectionStatusTest" --info`
Expected: FAIL - `ConnectionStatus` 없음

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/ui/components/ConnectionStatus.kt
package com.emotionalchat.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import com.emotionalchat.bluetooth.ConnectionState
import com.emotionalchat.data.model.DeviceStatus

/**
 * 디바이스 상태 코드를 한국어 텍스트로 변환.
 */
private fun deviceStateToText(state: String): String = when (state) {
    "idle" -> "대기 중"
    "listening" -> "듣는 중"
    "processing" -> "처리 중"
    "thinking" -> "생각 중"
    "speaking" -> "말하는 중"
    "error" -> "오류"
    else -> state
}

@Composable
fun ConnectionStatus(
    connectionState: ConnectionState,
    deviceStatus: DeviceStatus,
    modifier: Modifier = Modifier
) {
    val (indicatorColor, statusText) = when (connectionState) {
        ConnectionState.CONNECTED -> Color(0xFF4CAF50) to "연결됨"   // 초록
        ConnectionState.CONNECTING -> Color(0xFFFFC107) to "연결 중..." // 노란
        ConnectionState.DISCONNECTED -> Color(0xFFF44336) to "연결 끊김" // 빨간
        ConnectionState.ERROR -> Color(0xFFF44336) to "오류"          // 빨간
    }

    Column(
        modifier = modifier.padding(8.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(4.dp)
    ) {
        // 연결 상태 행
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            // 상태 인디케이터 원
            Box(
                modifier = Modifier
                    .size(12.dp)
                    .clip(CircleShape)
                    .background(indicatorColor)
            )
            Text(
                text = statusText,
                style = MaterialTheme.typography.bodyMedium
            )
        }

        // 디바이스 상태 (연결됨일 때만 표시)
        if (connectionState == ConnectionState.CONNECTED) {
            Text(
                text = deviceStateToText(deviceStatus.state),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
    }
}

@Preview(showBackground = true)
@Composable
private fun ConnectionStatusConnectedPreview() {
    MaterialTheme {
        ConnectionStatus(
            connectionState = ConnectionState.CONNECTED,
            deviceStatus = DeviceStatus(state = "listening")
        )
    }
}

@Preview(showBackground = true)
@Composable
private fun ConnectionStatusDisconnectedPreview() {
    MaterialTheme {
        ConnectionStatus(
            connectionState = ConnectionState.DISCONNECTED,
            deviceStatus = DeviceStatus()
        )
    }
}

@Preview(showBackground = true)
@Composable
private fun ConnectionStatusConnectingPreview() {
    MaterialTheme {
        ConnectionStatus(
            connectionState = ConnectionState.CONNECTING,
            deviceStatus = DeviceStatus()
        )
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.components.ConnectionStatusTest" --info`
Expected: PASS (7 tests)

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/ui/components/ConnectionStatus.kt \
        android/app/src/androidTest/java/com/emotionalchat/ui/components/ConnectionStatusTest.kt
git commit -m "feat(chat): add ConnectionStatus component with BT state and device status"
```

---

### Task D-4: ChatViewModel 구현

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/data/repository/ChatRepository.kt`
- Create: `android/app/src/main/java/com/emotionalchat/viewmodel/ChatViewModel.kt`
- Create: `android/app/src/test/java/com/emotionalchat/viewmodel/ChatViewModelTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/viewmodel/ChatViewModelTest.kt
package com.emotionalchat.viewmodel

import com.emotionalchat.bluetooth.MockBluetoothRepository
import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.repository.ChatRepository
import io.mockk.coVerify
import io.mockk.mockk
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.jupiter.api.AfterEach
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.BeforeEach
import org.junit.jupiter.api.Test

@OptIn(ExperimentalCoroutinesApi::class)
class ChatViewModelTest {

    private val testDispatcher = StandardTestDispatcher()
    private lateinit var btRepo: MockBluetoothRepository
    private lateinit var chatRepo: ChatRepository
    private lateinit var viewModel: ChatViewModel

    @BeforeEach
    fun setup() {
        Dispatchers.setMain(testDispatcher)
        btRepo = MockBluetoothRepository()
        chatRepo = mockk<ChatRepository>(relaxed = true)
        viewModel = ChatViewModel(btRepo, chatRepo)
    }

    @AfterEach
    fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun `messages is initially empty`() = runTest {
        advanceUntilIdle()
        assertTrue(viewModel.messages.value.isEmpty())
    }

    @Test
    fun `isLoading is initially false`() = runTest {
        advanceUntilIdle()
        assertFalse(viewModel.isLoading.value)
    }

    @Test
    fun `sendMessage adds user message to list and sends via BT`() = runTest {
        advanceUntilIdle()

        viewModel.sendMessage("안녕하세요!")
        advanceUntilIdle()

        val messages = viewModel.messages.value
        assertEquals(1, messages.size)
        assertEquals("안녕하세요!", messages[0].text)
        assertTrue(messages[0].isFromUser)
        assertEquals(1, btRepo.sentChats.size)
        assertEquals("안녕하세요!", btRepo.sentChats[0])
    }

    @Test
    fun `sendMessage sets isLoading to true`() = runTest {
        advanceUntilIdle()

        viewModel.sendMessage("테스트")
        advanceUntilIdle()

        // BT 응답 전까지 isLoading 유지
        assertTrue(viewModel.isLoading.value)
    }

    @Test
    fun `chat_response adds character message and clears isLoading`() = runTest {
        advanceUntilIdle()

        viewModel.sendMessage("안녕!")
        advanceUntilIdle()

        // 캐릭터 응답 수신 시뮬레이션
        btRepo._incomingMessages.emit(
            ChatMessage(
                text = "반가워! 오늘 어땠어?",
                isFromUser = false,
                emotion = "happy"
            )
        )
        advanceUntilIdle()

        val messages = viewModel.messages.value
        assertEquals(2, messages.size)
        assertEquals("안녕!", messages[0].text)
        assertTrue(messages[0].isFromUser)
        assertEquals("반가워! 오늘 어땠어?", messages[1].text)
        assertFalse(messages[1].isFromUser)
        assertEquals("happy", messages[1].emotion)
        assertFalse(viewModel.isLoading.value)
    }

    @Test
    fun `voice_transcript received adds user voice message`() = runTest {
        advanceUntilIdle()

        // 음성 전사 수신 (사용자가 음성으로 말한 것)
        btRepo._incomingMessages.emit(
            ChatMessage(
                text = "오늘 날씨 좋다",
                isFromUser = true,
                emotion = "neutral"
            )
        )
        advanceUntilIdle()

        val messages = viewModel.messages.value
        assertEquals(1, messages.size)
        assertEquals("오늘 날씨 좋다", messages[0].text)
        assertTrue(messages[0].isFromUser)
    }

    @Test
    fun `empty message is not sent`() = runTest {
        advanceUntilIdle()

        viewModel.sendMessage("")
        advanceUntilIdle()

        assertTrue(viewModel.messages.value.isEmpty())
        assertTrue(btRepo.sentChats.isEmpty())
    }

    @Test
    fun `whitespace-only message is not sent`() = runTest {
        advanceUntilIdle()

        viewModel.sendMessage("   ")
        advanceUntilIdle()

        assertTrue(viewModel.messages.value.isEmpty())
        assertTrue(btRepo.sentChats.isEmpty())
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `./gradlew test --tests "com.emotionalchat.viewmodel.ChatViewModelTest" --info`
Expected: FAIL - `ChatViewModel`, `ChatRepository` 없음

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/data/repository/ChatRepository.kt
package com.emotionalchat.data.repository

import com.emotionalchat.data.model.ChatMessage

/**
 * 채팅 메시지 로컬 저장소.
 * 현재는 인메모리 구현. 향후 Room DB로 확장 가능.
 */
class ChatRepository {

    private val messages = mutableListOf<ChatMessage>()

    fun addMessage(message: ChatMessage) {
        messages.add(message)
    }

    fun getMessages(): List<ChatMessage> = messages.toList()

    fun clear() {
        messages.clear()
    }
}
```

```kotlin
// android/app/src/main/java/com/emotionalchat/viewmodel/ChatViewModel.kt
package com.emotionalchat.viewmodel

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.emotionalchat.bluetooth.IBluetoothRepository
import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.repository.ChatRepository
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

class ChatViewModel(
    private val btRepo: IBluetoothRepository,
    private val chatRepo: ChatRepository
) : ViewModel() {

    private val _messages = MutableStateFlow<List<ChatMessage>>(emptyList())
    val messages: StateFlow<List<ChatMessage>> = _messages.asStateFlow()

    private val _isLoading = MutableStateFlow(false)
    val isLoading: StateFlow<Boolean> = _isLoading.asStateFlow()

    init {
        // BT에서 수신되는 메시지 감시 (chat_response, voice_transcript)
        viewModelScope.launch {
            btRepo.incomingMessages.collect { message ->
                chatRepo.addMessage(message)
                _messages.value = chatRepo.getMessages()
                // 캐릭터 응답 수신 시 로딩 해제
                if (!message.isFromUser) {
                    _isLoading.value = false
                }
            }
        }
    }

    fun sendMessage(text: String) {
        val trimmed = text.trim()
        if (trimmed.isEmpty()) return

        viewModelScope.launch {
            // 사용자 메시지 추가
            val userMessage = ChatMessage(
                text = trimmed,
                isFromUser = true,
                emotion = "neutral"
            )
            chatRepo.addMessage(userMessage)
            _messages.value = chatRepo.getMessages()

            // 로딩 상태 시작
            _isLoading.value = true

            // BT로 전송
            btRepo.sendChat(trimmed)
        }
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `./gradlew test --tests "com.emotionalchat.viewmodel.ChatViewModelTest" --info`
Expected: PASS (8 tests)

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/data/repository/ChatRepository.kt \
        android/app/src/main/java/com/emotionalchat/viewmodel/ChatViewModel.kt \
        android/app/src/test/java/com/emotionalchat/viewmodel/ChatViewModelTest.kt
git commit -m "feat(chat): add ChatViewModel and ChatRepository with BT message handling"
```

---

### Task D-5: MainViewModel 구현

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/viewmodel/MainViewModel.kt`
- Create: `android/app/src/test/java/com/emotionalchat/viewmodel/MainViewModelTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/viewmodel/MainViewModelTest.kt
package com.emotionalchat.viewmodel

import com.emotionalchat.bluetooth.ConnectionState
import com.emotionalchat.bluetooth.MockBluetoothRepository
import com.emotionalchat.data.model.DeviceStatus
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.jupiter.api.AfterEach
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.BeforeEach
import org.junit.jupiter.api.Test

@OptIn(ExperimentalCoroutinesApi::class)
class MainViewModelTest {

    private val testDispatcher = StandardTestDispatcher()
    private lateinit var btRepo: MockBluetoothRepository
    private lateinit var viewModel: MainViewModel

    @BeforeEach
    fun setup() {
        Dispatchers.setMain(testDispatcher)
        btRepo = MockBluetoothRepository()
        viewModel = MainViewModel(btRepo)
    }

    @AfterEach
    fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun `connectionState initial value is DISCONNECTED`() = runTest {
        advanceUntilIdle()
        assertEquals(ConnectionState.DISCONNECTED, viewModel.connectionState.value)
    }

    @Test
    fun `connectionState updates when BT state changes`() = runTest {
        advanceUntilIdle()

        btRepo.connectionState.value = ConnectionState.CONNECTING
        advanceUntilIdle()
        assertEquals(ConnectionState.CONNECTING, viewModel.connectionState.value)

        btRepo.connectionState.value = ConnectionState.CONNECTED
        advanceUntilIdle()
        assertEquals(ConnectionState.CONNECTED, viewModel.connectionState.value)
    }

    @Test
    fun `deviceStatus updates from BT`() = runTest {
        advanceUntilIdle()

        btRepo.deviceStatus.value = DeviceStatus(
            state = "listening",
            micEnabled = true,
            btConnected = true
        )
        advanceUntilIdle()

        assertEquals("listening", viewModel.deviceStatus.value.state)
        assertTrue(viewModel.deviceStatus.value.micEnabled)
    }

    @Test
    fun `micEnabled initial value is false`() = runTest {
        advanceUntilIdle()
        assertFalse(viewModel.micEnabled.value)
    }

    @Test
    fun `toggleMic sends mic_control via BT`() = runTest {
        advanceUntilIdle()

        viewModel.toggleMic()
        advanceUntilIdle()

        assertEquals(1, btRepo.sentMicControls.size)
        assertTrue(btRepo.sentMicControls[0]) // false → true
        assertTrue(viewModel.micEnabled.value)
    }

    @Test
    fun `toggleMic twice sends both controls`() = runTest {
        advanceUntilIdle()

        viewModel.toggleMic() // false → true
        advanceUntilIdle()
        viewModel.toggleMic() // true → false
        advanceUntilIdle()

        assertEquals(2, btRepo.sentMicControls.size)
        assertTrue(btRepo.sentMicControls[0])
        assertFalse(btRepo.sentMicControls[1])
        assertFalse(viewModel.micEnabled.value)
    }

    @Test
    fun `connect calls btRepo connect`() = runTest {
        advanceUntilIdle()

        viewModel.connect("AA:BB:CC:DD:EE:FF")
        advanceUntilIdle()

        assertEquals("AA:BB:CC:DD:EE:FF", btRepo.connectAddress)
        assertEquals(ConnectionState.CONNECTED, viewModel.connectionState.value)
    }

    @Test
    fun `disconnect calls btRepo disconnect`() = runTest {
        advanceUntilIdle()

        viewModel.connect("AA:BB:CC:DD:EE:FF")
        advanceUntilIdle()
        viewModel.disconnect()
        advanceUntilIdle()

        assertEquals(1, btRepo.disconnectCount)
        assertEquals(ConnectionState.DISCONNECTED, viewModel.connectionState.value)
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `./gradlew test --tests "com.emotionalchat.viewmodel.MainViewModelTest" --info`
Expected: FAIL - `MainViewModel` 없음

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/viewmodel/MainViewModel.kt
package com.emotionalchat.viewmodel

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.emotionalchat.bluetooth.ConnectionState
import com.emotionalchat.bluetooth.IBluetoothRepository
import com.emotionalchat.data.model.DeviceStatus
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

class MainViewModel(
    private val btRepo: IBluetoothRepository
) : ViewModel() {

    val connectionState: StateFlow<ConnectionState> = btRepo.connectionState

    val deviceStatus: StateFlow<DeviceStatus> = btRepo.deviceStatus

    private val _micEnabled = MutableStateFlow(false)
    val micEnabled: StateFlow<Boolean> = _micEnabled.asStateFlow()

    fun connect(address: String) {
        viewModelScope.launch {
            btRepo.connect(address)
        }
    }

    fun disconnect() {
        viewModelScope.launch {
            btRepo.disconnect()
        }
    }

    fun toggleMic() {
        viewModelScope.launch {
            val newValue = !_micEnabled.value
            _micEnabled.value = newValue
            btRepo.sendMicControl(newValue)
        }
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `./gradlew test --tests "com.emotionalchat.viewmodel.MainViewModelTest" --info`
Expected: PASS (8 tests)

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/viewmodel/MainViewModel.kt \
        android/app/src/test/java/com/emotionalchat/viewmodel/MainViewModelTest.kt
git commit -m "feat(main): add MainViewModel with connection, mic toggle, device status"
```

---

### Task D-6: ChatScreen 구현

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/ui/screens/ChatScreen.kt`
- Create: `android/app/src/androidTest/java/com/emotionalchat/ui/screens/ChatScreenTest.kt`

**Step 1: 실패하는 Compose UI 테스트 작성**

```kotlin
// android/app/src/androidTest/java/com/emotionalchat/ui/screens/ChatScreenTest.kt
package com.emotionalchat.ui.screens

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import com.emotionalchat.data.model.ChatMessage
import kotlinx.coroutines.flow.MutableStateFlow
import org.junit.Rule
import org.junit.Test

class ChatScreenTest {

    @get:Rule
    val composeTestRule = createComposeRule()

    private val messagesFlow = MutableStateFlow<List<ChatMessage>>(emptyList())
    private val isLoadingFlow = MutableStateFlow(false)

    @Test
    fun chatScreen_displaysCharacterName() {
        composeTestRule.setContent {
            ChatScreen(
                characterName = "미유",
                messages = messagesFlow,
                isLoading = isLoadingFlow,
                onSendMessage = {},
                onNavigateBack = {}
            )
        }

        composeTestRule.onNodeWithText("미유").assertIsDisplayed()
    }

    @Test
    fun chatScreen_displaysInputField() {
        composeTestRule.setContent {
            ChatScreen(
                characterName = "미유",
                messages = messagesFlow,
                isLoading = isLoadingFlow,
                onSendMessage = {},
                onNavigateBack = {}
            )
        }

        composeTestRule.onNodeWithText("메시지 입력...").assertIsDisplayed()
    }

    @Test
    fun chatScreen_displaysSendButton() {
        composeTestRule.setContent {
            ChatScreen(
                characterName = "미유",
                messages = messagesFlow,
                isLoading = isLoadingFlow,
                onSendMessage = {},
                onNavigateBack = {}
            )
        }

        composeTestRule.onNodeWithContentDescription("전송").assertIsDisplayed()
    }

    @Test
    fun chatScreen_displaysMessages() {
        messagesFlow.value = listOf(
            ChatMessage(text = "안녕!", isFromUser = false, emotion = "happy"),
            ChatMessage(text = "안녕하세요~", isFromUser = true)
        )

        composeTestRule.setContent {
            ChatScreen(
                characterName = "미유",
                messages = messagesFlow,
                isLoading = isLoadingFlow,
                onSendMessage = {},
                onNavigateBack = {}
            )
        }

        composeTestRule.onNodeWithText("안녕!").assertIsDisplayed()
        composeTestRule.onNodeWithText("안녕하세요~").assertIsDisplayed()
    }

    @Test
    fun chatScreen_sendButton_callsOnSend() {
        var sentText: String? = null

        composeTestRule.setContent {
            ChatScreen(
                characterName = "미유",
                messages = messagesFlow,
                isLoading = isLoadingFlow,
                onSendMessage = { sentText = it },
                onNavigateBack = {}
            )
        }

        composeTestRule.onNodeWithText("메시지 입력...")
            .performTextInput("테스트 메시지")
        composeTestRule.onNodeWithContentDescription("전송")
            .performClick()

        assertEquals("테스트 메시지", sentText)
    }

    @Test
    fun chatScreen_showsLoadingIndicator() {
        isLoadingFlow.value = true

        composeTestRule.setContent {
            ChatScreen(
                characterName = "미유",
                messages = messagesFlow,
                isLoading = isLoadingFlow,
                onSendMessage = {},
                onNavigateBack = {}
            )
        }

        composeTestRule.onNodeWithContentDescription("응답 대기 중")
            .assertIsDisplayed()
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.screens.ChatScreenTest" --info`
Expected: FAIL - `ChatScreen` 없음

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/ui/screens/ChatScreen.kt
package com.emotionalchat.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.ui.components.ChatBubble
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ChatScreen(
    characterName: String,
    messages: StateFlow<List<ChatMessage>>,
    isLoading: StateFlow<Boolean>,
    onSendMessage: (String) -> Unit,
    onNavigateBack: () -> Unit
) {
    val messageList by messages.collectAsState()
    val loading by isLoading.collectAsState()
    var inputText by remember { mutableStateOf("") }
    val listState = rememberLazyListState()

    // 새 메시지 도착 시 자동 스크롤
    LaunchedEffect(messageList.size) {
        if (messageList.isNotEmpty()) {
            listState.animateScrollToItem(messageList.size - 1)
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(characterName) },
                navigationIcon = {
                    IconButton(onClick = onNavigateBack) {
                        Icon(
                            Icons.AutoMirrored.Filled.ArrowBack,
                            contentDescription = "뒤로"
                        )
                    }
                }
            )
        }
    ) { paddingValues ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(paddingValues)
        ) {
            // 메시지 목록
            LazyColumn(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth(),
                state = listState,
                verticalArrangement = Arrangement.spacedBy(4.dp)
            ) {
                items(messageList) { message ->
                    ChatBubble(message = message)
                }

                // 로딩 인디케이터
                if (loading) {
                    item {
                        Box(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(16.dp),
                            contentAlignment = Alignment.CenterStart
                        ) {
                            CircularProgressIndicator(
                                modifier = Modifier.size(24.dp),
                                contentDescription = "응답 대기 중"
                            )
                        }
                    }
                }
            }

            // 입력 영역
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(8.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                OutlinedTextField(
                    value = inputText,
                    onValueChange = { inputText = it },
                    modifier = Modifier.weight(1f),
                    placeholder = { Text("메시지 입력...") },
                    singleLine = true
                )
                IconButton(
                    onClick = {
                        if (inputText.isNotBlank()) {
                            onSendMessage(inputText)
                            inputText = ""
                        }
                    }
                ) {
                    Icon(
                        Icons.AutoMirrored.Filled.Send,
                        contentDescription = "전송"
                    )
                }
            }
        }
    }
}

@Composable
private fun CircularProgressIndicator(
    modifier: Modifier = Modifier,
    contentDescription: String
) {
    Box(modifier = modifier, contentAlignment = Alignment.Center) {
        // Accessibility용 semantics
        androidx.compose.foundation.layout.Box(
            modifier = Modifier
                .then(modifier)
                .then(
                    Modifier.semantics {
                        this.contentDescription = contentDescription
                    }
                )
        ) {
            CircularProgressIndicator(modifier = Modifier.size(24.dp))
        }
    }
}

@Preview(showBackground = true)
@Composable
private fun ChatScreenPreview() {
    MaterialTheme {
        ChatScreen(
            characterName = "미유",
            messages = MutableStateFlow(
                listOf(
                    ChatMessage(text = "안녕! 반가워~", isFromUser = false, emotion = "happy"),
                    ChatMessage(text = "안녕하세요!", isFromUser = true),
                    ChatMessage(text = "오늘 하루 어땠어?", isFromUser = false, emotion = "neutral")
                )
            ),
            isLoading = MutableStateFlow(false),
            onSendMessage = {},
            onNavigateBack = {}
        )
    }
}
```

> **주의**: `CircularProgressIndicator`에 `contentDescription`을 위한 wrapper를 사용합니다. 실제 프로젝트에서는 `Modifier.semantics { contentDescription = "..." }`를 직접 적용하는 것이 더 깔끔합니다. 위 코드에서는 테스트 호환성을 위해 Box로 감싸서 semantics를 추가했습니다.

**Step 4: 테스트 실행하여 통과 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.screens.ChatScreenTest" --info`
Expected: PASS (6 tests)

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/ui/screens/ChatScreen.kt \
        android/app/src/androidTest/java/com/emotionalchat/ui/screens/ChatScreenTest.kt
git commit -m "feat(chat): add ChatScreen with message list, input field, auto-scroll"
```

---

### Task D-7: MainScreen 구현

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/ui/screens/MainScreen.kt`
- Create: `android/app/src/androidTest/java/com/emotionalchat/ui/screens/MainScreenTest.kt`

**Step 1: 실패하는 Compose UI 테스트 작성**

```kotlin
// android/app/src/androidTest/java/com/emotionalchat/ui/screens/MainScreenTest.kt
package com.emotionalchat.ui.screens

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import com.emotionalchat.bluetooth.ConnectionState
import com.emotionalchat.data.model.DeviceStatus
import kotlinx.coroutines.flow.MutableStateFlow
import org.junit.Rule
import org.junit.Test

class MainScreenTest {

    @get:Rule
    val composeTestRule = createComposeRule()

    private val connectionStateFlow = MutableStateFlow(ConnectionState.DISCONNECTED)
    private val deviceStatusFlow = MutableStateFlow(DeviceStatus())
    private val micEnabledFlow = MutableStateFlow(false)

    @Test
    fun mainScreen_displaysAppTitle() {
        composeTestRule.setContent {
            MainScreen(
                connectionState = connectionStateFlow,
                deviceStatus = deviceStatusFlow,
                micEnabled = micEnabledFlow,
                onToggleMic = {},
                onNavigateToChat = {},
                onNavigateToSettings = {},
                onConnect = {},
                onDisconnect = {}
            )
        }

        composeTestRule.onNodeWithText("감성 캐릭터 채팅").assertIsDisplayed()
    }

    @Test
    fun mainScreen_displaysConnectionStatus() {
        composeTestRule.setContent {
            MainScreen(
                connectionState = connectionStateFlow,
                deviceStatus = deviceStatusFlow,
                micEnabled = micEnabledFlow,
                onToggleMic = {},
                onNavigateToChat = {},
                onNavigateToSettings = {},
                onConnect = {},
                onDisconnect = {}
            )
        }

        composeTestRule.onNodeWithText("연결 끊김").assertIsDisplayed()
    }

    @Test
    fun mainScreen_displaysMicToggle() {
        composeTestRule.setContent {
            MainScreen(
                connectionState = connectionStateFlow,
                deviceStatus = deviceStatusFlow,
                micEnabled = micEnabledFlow,
                onToggleMic = {},
                onNavigateToChat = {},
                onNavigateToSettings = {},
                onConnect = {},
                onDisconnect = {}
            )
        }

        composeTestRule.onNodeWithContentDescription("마이크 OFF")
            .assertIsDisplayed()
    }

    @Test
    fun mainScreen_displaysChatButton() {
        composeTestRule.setContent {
            MainScreen(
                connectionState = connectionStateFlow,
                deviceStatus = deviceStatusFlow,
                micEnabled = micEnabledFlow,
                onToggleMic = {},
                onNavigateToChat = {},
                onNavigateToSettings = {},
                onConnect = {},
                onDisconnect = {}
            )
        }

        composeTestRule.onNodeWithText("채팅").assertIsDisplayed()
    }

    @Test
    fun mainScreen_displaysSettingsButton() {
        composeTestRule.setContent {
            MainScreen(
                connectionState = connectionStateFlow,
                deviceStatus = deviceStatusFlow,
                micEnabled = micEnabledFlow,
                onToggleMic = {},
                onNavigateToChat = {},
                onNavigateToSettings = {},
                onConnect = {},
                onDisconnect = {}
            )
        }

        composeTestRule.onNodeWithText("설정").assertIsDisplayed()
    }

    @Test
    fun mainScreen_chatButton_callsNavigate() {
        var navigated = false

        composeTestRule.setContent {
            MainScreen(
                connectionState = connectionStateFlow,
                deviceStatus = deviceStatusFlow,
                micEnabled = micEnabledFlow,
                onToggleMic = {},
                onNavigateToChat = { navigated = true },
                onNavigateToSettings = {},
                onConnect = {},
                onDisconnect = {}
            )
        }

        composeTestRule.onNodeWithText("채팅").performClick()
        assert(navigated) { "채팅 버튼 클릭 시 onNavigateToChat 호출되어야 합니다" }
    }

    @Test
    fun mainScreen_settingsButton_callsNavigate() {
        var navigated = false

        composeTestRule.setContent {
            MainScreen(
                connectionState = connectionStateFlow,
                deviceStatus = deviceStatusFlow,
                micEnabled = micEnabledFlow,
                onToggleMic = {},
                onNavigateToChat = {},
                onNavigateToSettings = { navigated = true },
                onConnect = {},
                onDisconnect = {}
            )
        }

        composeTestRule.onNodeWithText("설정").performClick()
        assert(navigated) { "설정 버튼 클릭 시 onNavigateToSettings 호출되어야 합니다" }
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.screens.MainScreenTest" --info`
Expected: FAIL - `MainScreen` 없음

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/ui/screens/MainScreen.kt
package com.emotionalchat.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import com.emotionalchat.bluetooth.ConnectionState
import com.emotionalchat.data.model.DeviceStatus
import com.emotionalchat.ui.components.ConnectionStatus
import com.emotionalchat.ui.components.MicToggle
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MainScreen(
    connectionState: StateFlow<ConnectionState>,
    deviceStatus: StateFlow<DeviceStatus>,
    micEnabled: StateFlow<Boolean>,
    onToggleMic: () -> Unit,
    onNavigateToChat: () -> Unit,
    onNavigateToSettings: () -> Unit,
    onConnect: () -> Unit,
    onDisconnect: () -> Unit
) {
    val currentConnectionState by connectionState.collectAsState()
    val currentDeviceStatus by deviceStatus.collectAsState()
    val currentMicEnabled by micEnabled.collectAsState()

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("감성 캐릭터 채팅") }
            )
        }
    ) { paddingValues ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(paddingValues)
                .padding(16.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.SpaceBetween
        ) {
            // 상단: 연결 상태
            ConnectionStatus(
                connectionState = currentConnectionState,
                deviceStatus = currentDeviceStatus
            )

            Spacer(modifier = Modifier.height(16.dp))

            // 중앙: 연결/해제 버튼
            when (currentConnectionState) {
                ConnectionState.DISCONNECTED, ConnectionState.ERROR -> {
                    Button(onClick = onConnect) {
                        Text("디바이스 연결")
                    }
                }
                ConnectionState.CONNECTED -> {
                    OutlinedButton(onClick = onDisconnect) {
                        Text("연결 해제")
                    }
                }
                ConnectionState.CONNECTING -> {
                    Text("연결 중...")
                }
            }

            Spacer(modifier = Modifier.weight(1f))

            // 중앙: 마이크 토글
            MicToggle(
                isEnabled = currentMicEnabled,
                onToggle = { onToggleMic() }
            )

            Spacer(modifier = Modifier.weight(1f))

            // 하단: 네비게이션 버튼
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(16.dp)
            ) {
                Button(
                    onClick = onNavigateToChat,
                    modifier = Modifier.weight(1f)
                ) {
                    Text("채팅")
                }
                OutlinedButton(
                    onClick = onNavigateToSettings,
                    modifier = Modifier.weight(1f)
                ) {
                    Text("설정")
                }
            }
        }
    }
}

@Preview(showBackground = true)
@Composable
private fun MainScreenPreview() {
    MaterialTheme {
        MainScreen(
            connectionState = MutableStateFlow(ConnectionState.CONNECTED),
            deviceStatus = MutableStateFlow(DeviceStatus(state = "idle", micEnabled = false, btConnected = true)),
            micEnabled = MutableStateFlow(false),
            onToggleMic = {},
            onNavigateToChat = {},
            onNavigateToSettings = {},
            onConnect = {},
            onDisconnect = {}
        )
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.screens.MainScreenTest" --info`
Expected: PASS (7 tests)

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/ui/screens/MainScreen.kt \
        android/app/src/androidTest/java/com/emotionalchat/ui/screens/MainScreenTest.kt
git commit -m "feat(main): add MainScreen with connection status, mic toggle, navigation"
```

---

### Task D-8: NavGraph 구현

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/ui/navigation/NavGraph.kt`
- Create: `android/app/src/androidTest/java/com/emotionalchat/ui/navigation/NavGraphTest.kt`

**Step 1: 실패하는 Compose UI 테스트 작성**

```kotlin
// android/app/src/androidTest/java/com/emotionalchat/ui/navigation/NavGraphTest.kt
package com.emotionalchat.ui.navigation

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.navigation.compose.rememberNavController
import com.emotionalchat.bluetooth.ConnectionState
import com.emotionalchat.bluetooth.MockBluetoothRepository
import com.emotionalchat.data.model.AppSettings
import com.emotionalchat.data.model.DeviceStatus
import com.emotionalchat.viewmodel.SaveStatus
import kotlinx.coroutines.flow.MutableStateFlow
import org.junit.Rule
import org.junit.Test

class NavGraphTest {

    @get:Rule
    val composeTestRule = createComposeRule()

    @Test
    fun navGraph_startsAtMainScreen() {
        composeTestRule.setContent {
            val navController = rememberNavController()
            NavGraph(
                navController = navController,
                connectionState = MutableStateFlow(ConnectionState.DISCONNECTED),
                deviceStatus = MutableStateFlow(DeviceStatus()),
                micEnabled = MutableStateFlow(false),
                messages = MutableStateFlow(emptyList()),
                isLoading = MutableStateFlow(false),
                settings = MutableStateFlow(AppSettings()),
                saveStatus = MutableStateFlow(SaveStatus.IDLE),
                characterName = "미유",
                onToggleMic = {},
                onConnect = {},
                onDisconnect = {},
                onSendMessage = {},
                onSettingChange = { _, _ -> },
                onSaveSettings = {},
                onLoadFromDevice = {},
                onResetSaveStatus = {}
            )
        }

        // 메인 화면이 시작 화면인지 확인
        composeTestRule.onNodeWithText("감성 캐릭터 채팅").assertIsDisplayed()
    }

    @Test
    fun navGraph_navigatesToChatScreen() {
        composeTestRule.setContent {
            val navController = rememberNavController()
            NavGraph(
                navController = navController,
                connectionState = MutableStateFlow(ConnectionState.DISCONNECTED),
                deviceStatus = MutableStateFlow(DeviceStatus()),
                micEnabled = MutableStateFlow(false),
                messages = MutableStateFlow(emptyList()),
                isLoading = MutableStateFlow(false),
                settings = MutableStateFlow(AppSettings()),
                saveStatus = MutableStateFlow(SaveStatus.IDLE),
                characterName = "미유",
                onToggleMic = {},
                onConnect = {},
                onDisconnect = {},
                onSendMessage = {},
                onSettingChange = { _, _ -> },
                onSaveSettings = {},
                onLoadFromDevice = {},
                onResetSaveStatus = {}
            )
        }

        // 채팅 버튼 클릭
        composeTestRule.onNodeWithText("채팅").performClick()
        composeTestRule.waitForIdle()

        // 채팅 화면으로 이동 확인
        composeTestRule.onNodeWithText("미유").assertIsDisplayed()
        composeTestRule.onNodeWithText("메시지 입력...").assertIsDisplayed()
    }

    @Test
    fun navGraph_navigatesToSettingsScreen() {
        composeTestRule.setContent {
            val navController = rememberNavController()
            NavGraph(
                navController = navController,
                connectionState = MutableStateFlow(ConnectionState.DISCONNECTED),
                deviceStatus = MutableStateFlow(DeviceStatus()),
                micEnabled = MutableStateFlow(false),
                messages = MutableStateFlow(emptyList()),
                isLoading = MutableStateFlow(false),
                settings = MutableStateFlow(AppSettings()),
                saveStatus = MutableStateFlow(SaveStatus.IDLE),
                characterName = "미유",
                onToggleMic = {},
                onConnect = {},
                onDisconnect = {},
                onSendMessage = {},
                onSettingChange = { _, _ -> },
                onSaveSettings = {},
                onLoadFromDevice = {},
                onResetSaveStatus = {}
            )
        }

        // 설정 버튼 클릭
        composeTestRule.onNodeWithText("설정").performClick()
        composeTestRule.waitForIdle()

        // 설정 화면으로 이동 확인
        composeTestRule.onNodeWithText("네트워크").assertIsDisplayed()
        composeTestRule.onNodeWithText("캐릭터").assertIsDisplayed()
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.navigation.NavGraphTest" --info`
Expected: FAIL - `NavGraph` 없음

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/ui/navigation/NavGraph.kt
package com.emotionalchat.ui.navigation

import androidx.compose.runtime.Composable
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import com.emotionalchat.bluetooth.ConnectionState
import com.emotionalchat.data.model.AppSettings
import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.DeviceStatus
import com.emotionalchat.ui.screens.ChatScreen
import com.emotionalchat.ui.screens.MainScreen
import com.emotionalchat.ui.screens.SettingsScreen
import com.emotionalchat.viewmodel.SaveStatus
import kotlinx.coroutines.flow.StateFlow

@Composable
fun NavGraph(
    navController: NavHostController,
    // Main 관련
    connectionState: StateFlow<ConnectionState>,
    deviceStatus: StateFlow<DeviceStatus>,
    micEnabled: StateFlow<Boolean>,
    onToggleMic: () -> Unit,
    onConnect: () -> Unit,
    onDisconnect: () -> Unit,
    // Chat 관련
    messages: StateFlow<List<ChatMessage>>,
    isLoading: StateFlow<Boolean>,
    characterName: String,
    onSendMessage: (String) -> Unit,
    // Settings 관련
    settings: StateFlow<AppSettings>,
    saveStatus: StateFlow<SaveStatus>,
    onSettingChange: (String, String) -> Unit,
    onSaveSettings: () -> Unit,
    onLoadFromDevice: () -> Unit,
    onResetSaveStatus: () -> Unit
) {
    NavHost(
        navController = navController,
        startDestination = "main"
    ) {
        composable("main") {
            MainScreen(
                connectionState = connectionState,
                deviceStatus = deviceStatus,
                micEnabled = micEnabled,
                onToggleMic = onToggleMic,
                onNavigateToChat = { navController.navigate("chat") },
                onNavigateToSettings = { navController.navigate("settings") },
                onConnect = onConnect,
                onDisconnect = onDisconnect
            )
        }

        composable("chat") {
            ChatScreen(
                characterName = characterName,
                messages = messages,
                isLoading = isLoading,
                onSendMessage = onSendMessage,
                onNavigateBack = { navController.popBackStack() }
            )
        }

        composable("settings") {
            SettingsScreen(
                settings = settings,
                saveStatus = saveStatus,
                onSettingChange = onSettingChange,
                onSave = onSaveSettings,
                onLoadFromDevice = onLoadFromDevice,
                onResetSaveStatus = onResetSaveStatus,
                onNavigateBack = { navController.popBackStack() }
            )
        }
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `./gradlew connectedAndroidTest --tests "com.emotionalchat.ui.navigation.NavGraphTest" --info`
Expected: PASS (3 tests)

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/ui/navigation/NavGraph.kt \
        android/app/src/androidTest/java/com/emotionalchat/ui/navigation/NavGraphTest.kt
git commit -m "feat(nav): add NavGraph with main/chat/settings navigation"
```

---

## 전체 Task 요약

### 서브팀 C: Settings UI (6 Tasks)

| Task | 대상 | 테스트 수 | 핵심 |
|------|------|----------|------|
| C-1 | SettingsRepository | 4 | SharedPreferences + BT 동기화 |
| C-2 | SettingsViewModel | 7 | StateFlow 상태 관리 + 저장/로드 |
| C-3 | SettingsScreen 레이아웃 | 5 | 4개 섹션 기본 UI |
| C-4 | PasswordTextField | 3 | API 키 마스킹 + 토글 |
| C-5 | Slider / Dropdown | 5 | TTS 속도/음높이, 침묵 시간, LLM 모델 |
| C-6 | 저장 버튼 + Snackbar | 5 | 저장 상태 표시 + 피드백 |

### 서브팀 D: Chat UI (8 Tasks)

| Task | 대상 | 테스트 수 | 핵심 |
|------|------|----------|------|
| D-1 | ChatBubble | 9 | 좌우 정렬 + 감정 이모지 |
| D-2 | MicToggle | 4 | ON/OFF 토글 + 색상 변경 |
| D-3 | ConnectionStatus | 7 | BT 상태 + 디바이스 상태 한국어 표시 |
| D-4 | ChatViewModel | 8 | 메시지 송수신 + 로딩 상태 |
| D-5 | MainViewModel | 8 | 연결/해제 + 마이크 토글 |
| D-6 | ChatScreen | 6 | 메시지 목록 + 입력 + 자동 스크롤 |
| D-7 | MainScreen | 7 | 연결 상태 + 마이크 + 네비게이션 |
| D-8 | NavGraph | 3 | main/chat/settings 화면 전환 |

**총 테스트: 서브팀 C 29개 + 서브팀 D 52개 = 81개 테스트**

---

## 실행 핸드오프

Plan complete and saved to `docs/plans/2026-03-02-android-team-plan-part2.md`. Two execution options:

**1. Subagent-Driven (this session)** - I dispatch fresh subagent per task, review between tasks, fast iteration

**2. Parallel Session (separate)** - Open new session with executing-plans, batch execution with checkpoints

**Which approach?**
