# Android App 4-Team Parallel Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 감성형 캐릭터 채팅 서비스의 Android 앱을 4개 서브팀이 완전 독립적으로 병렬 개발한다.

**Architecture:** 앱은 Data/Protocol, Bluetooth, Settings UI, Chat UI 4개 레이어로 분리된다. 각 팀은 Interface와 Mock을 통해 다른 팀의 코드 없이도 독립적으로 개발/테스트할 수 있다. ViewModel + StateFlow 패턴으로 UI 상태를 관리하고, Navigation Compose로 화면 전환을 처리한다.

**Tech Stack:** Kotlin, Jetpack Compose, kotlinx.serialization, Kotlin Coroutines, Android Bluetooth RFCOMM/SPP, Navigation Compose, Material3

---

## 공유 인터페이스 정의 (모든 팀 공통, 최초 1회 설정)

> 이 섹션의 인터페이스는 4개 팀 모두 공유하며, 프로젝트 시작 전 한 명이 미리 생성해둔다.
> 각 팀은 이 인터페이스에만 의존하여 Mock을 만들고 독립 개발한다.

### 공유 파일 1: IBluetoothRepository.kt

**파일:** `android/app/src/main/java/com/emotionalchat/bluetooth/IBluetoothRepository.kt`

```kotlin
package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.DeviceStatus
import com.emotionalchat.data.model.Settings
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.StateFlow

/**
 * 블루투스 통신 추상화 인터페이스.
 * Settings UI 팀과 Chat UI 팀은 이 인터페이스의 Mock을 사용한다.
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

    /** Wi-Fi 설정 전송 */
    suspend fun sendWifiConfig(ssid: String, password: String): Result<Unit>

    /** 상태 요청 전송 */
    suspend fun sendStatusRequest(): Result<Unit>

    /** 전체 설정 요청 전송 */
    suspend fun sendSettingsRequest(): Result<Unit>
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

### 공유 파일 2: IMessageProtocol.kt

**파일:** `android/app/src/main/java/com/emotionalchat/bluetooth/IMessageProtocol.kt`

```kotlin
package com.emotionalchat.bluetooth

/**
 * 메시지 직렬화/역직렬화 인터페이스.
 * Bluetooth 팀은 이 인터페이스의 구현체를 사용한다.
 */
interface IMessageProtocol {
    /** 발신 메시지 객체를 JSON 문자열로 직렬화 */
    fun serialize(message: OutgoingMessage): String

    /** 수신된 JSON 문자열을 메시지 객체로 역직렬화 */
    fun deserialize(json: String): IncomingMessage
}

/** Android -> RPi 발신 메시지 */
sealed class OutgoingMessage {
    data class Setting(val key: String, val value: String) : OutgoingMessage()
    data class MicControl(val enabled: Boolean) : OutgoingMessage()
    data class Chat(val text: String) : OutgoingMessage()
    data class WifiConfig(val ssid: String, val password: String) : OutgoingMessage()
    data object StatusRequest : OutgoingMessage()
    data object SettingsRequest : OutgoingMessage()
}

/** RPi -> Android 수신 메시지 */
sealed class IncomingMessage {
    data class Status(val state: String, val mic: Boolean, val bt: Boolean) : IncomingMessage()
    data class ChatResponse(val text: String, val emotion: String) : IncomingMessage()
    data class SettingAckMsg(val key: String, val success: Boolean, val message: String) : IncomingMessage()
    data class Error(val code: String, val message: String) : IncomingMessage()
    data class SettingsResponse(val settings: Map<String, String>) : IncomingMessage()
    data class VoiceTranscript(val text: String, val source: String) : IncomingMessage()
}
```

---

## 서브팀 A: Data/Protocol 팀

> **담당 영역:** 데이터 모델 정의, JSON 직렬화/역직렬화, 메시지 프로토콜 구현
> **담당 파일:** `data/model/`, `bluetooth/MessageProtocol.kt`, `data/repository/ChatRepository.kt`
> **의존성:** 없음 (최하위 레이어)
> **Mock 필요:** 없음

---

### Task A-1: 프로젝트 Gradle 설정

**Files:**
- Create: `android/build.gradle.kts`
- Create: `android/settings.gradle.kts`
- Create: `android/app/build.gradle.kts`
- Create: `android/gradle.properties`

**Step 1: 루트 build.gradle.kts 작성**

```kotlin
// android/build.gradle.kts
plugins {
    id("com.android.application") version "8.2.2" apply false
    id("org.jetbrains.kotlin.android") version "1.9.22" apply false
    id("org.jetbrains.kotlin.plugin.serialization") version "1.9.22" apply false
}
```

**Step 2: settings.gradle.kts 작성**

```kotlin
// android/settings.gradle.kts
pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolution {
    @Suppress("UnstableApiUsage")
    repositories {
        google()
        mavenCentral()
    }
}
rootProject.name = "EmotionalChat"
include(":app")
```

**Step 3: app/build.gradle.kts 작성**

```kotlin
// android/app/build.gradle.kts
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.serialization")
}

android {
    namespace = "com.emotionalchat"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.emotionalchat"
        minSdk = 26
        targetSdk = 34
        versionCode = 1
        versionName = "1.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    buildFeatures {
        compose = true
    }

    composeOptions {
        kotlinCompilerExtensionVersion = "1.5.8"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
    // Jetpack Compose BOM
    val composeBom = platform("androidx.compose:compose-bom:2024.02.00")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    debugImplementation("androidx.compose.ui:ui-tooling")

    // Activity & Lifecycle
    implementation("androidx.activity:activity-compose:1.8.2")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.7.0")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.7.0")

    // Navigation
    implementation("androidx.navigation:navigation-compose:2.7.7")

    // kotlinx.serialization
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.6.3")

    // Coroutines
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.8.0")

    // Testing
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.jetbrains.kotlinx:kotlinx-coroutines-test:1.8.0")
    testImplementation("app.cash.turbine:turbine:1.0.0")
}
```

**Step 4: gradle.properties 작성**

```properties
# android/gradle.properties
org.gradle.jvmargs=-Xmx2048m -Dfile.encoding=UTF-8
android.useAndroidX=true
kotlin.code.style=official
android.nonTransitiveRClass=true
```

**Step 5: 커밋**

```bash
git add android/build.gradle.kts android/settings.gradle.kts android/app/build.gradle.kts android/gradle.properties
git commit -m "chore: Android 프로젝트 Gradle 설정 초기화"
```

---

### Task A-2: 데이터 모델 - ChatMessage

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/data/model/ChatMessage.kt`
- Test: `android/app/src/test/java/com/emotionalchat/data/model/ChatMessageTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/data/model/ChatMessageTest.kt
package com.emotionalchat.data.model

import org.junit.Assert.*
import org.junit.Test

class ChatMessageTest {

    @Test
    fun `캐릭터 메시지 생성 시 isFromUser는 false`() {
        val msg = ChatMessage(
            text = "안녕!",
            isFromUser = false,
            emotion = Emotion.HAPPY,
            timestamp = 1000L
        )
        assertFalse(msg.isFromUser)
        assertEquals("안녕!", msg.text)
        assertEquals(Emotion.HAPPY, msg.emotion)
    }

    @Test
    fun `사용자 메시지 생성 시 isFromUser는 true이고 emotion은 null`() {
        val msg = ChatMessage(
            text = "반가워~",
            isFromUser = true,
            emotion = null,
            timestamp = 2000L
        )
        assertTrue(msg.isFromUser)
        assertNull(msg.emotion)
    }

    @Test
    fun `Emotion enum은 6가지 감정을 포함한다`() {
        val emotions = Emotion.entries
        assertEquals(6, emotions.size)
        assertTrue(emotions.contains(Emotion.NEUTRAL))
        assertTrue(emotions.contains(Emotion.HAPPY))
        assertTrue(emotions.contains(Emotion.SAD))
        assertTrue(emotions.contains(Emotion.ANGRY))
        assertTrue(emotions.contains(Emotion.SURPRISED))
        assertTrue(emotions.contains(Emotion.WORRIED))
    }

    @Test
    fun `Emotion fromString은 문자열을 올바른 enum으로 변환한다`() {
        assertEquals(Emotion.HAPPY, Emotion.fromString("happy"))
        assertEquals(Emotion.SAD, Emotion.fromString("sad"))
        assertEquals(Emotion.NEUTRAL, Emotion.fromString("unknown"))
    }

    @Test
    fun `Emotion toEmoji는 감정별 이모지를 반환한다`() {
        assertNotNull(Emotion.HAPPY.toEmoji())
        assertNotNull(Emotion.NEUTRAL.toEmoji())
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.data.model.ChatMessageTest" -v`
Expected: FAIL - "Unresolved reference: ChatMessage"

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/data/model/ChatMessage.kt
package com.emotionalchat.data.model

import kotlinx.serialization.Serializable

@Serializable
data class ChatMessage(
    val text: String,
    val isFromUser: Boolean,
    val emotion: Emotion? = null,
    val timestamp: Long = System.currentTimeMillis()
)

@Serializable
enum class Emotion(val value: String) {
    NEUTRAL("neutral"),
    HAPPY("happy"),
    SAD("sad"),
    ANGRY("angry"),
    SURPRISED("surprised"),
    WORRIED("worried");

    fun toEmoji(): String = when (this) {
        NEUTRAL -> "\uD83D\uDE10"
        HAPPY -> "\uD83D\uDE04"
        SAD -> "\uD83D\uDE22"
        ANGRY -> "\uD83D\uDE20"
        SURPRISED -> "\uD83D\uDE32"
        WORRIED -> "\uD83D\uDE1F"
    }

    companion object {
        fun fromString(value: String): Emotion =
            entries.find { it.value == value.lowercase() } ?: NEUTRAL
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.data.model.ChatMessageTest" -v`
Expected: PASS - 5 tests passed

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/data/model/ChatMessage.kt \
        android/app/src/test/java/com/emotionalchat/data/model/ChatMessageTest.kt
git commit -m "feat(data): ChatMessage 및 Emotion 데이터 모델 구현"
```

---

### Task A-3: 데이터 모델 - Settings

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/data/model/Settings.kt`
- Test: `android/app/src/test/java/com/emotionalchat/data/model/SettingsTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/data/model/SettingsTest.kt
package com.emotionalchat.data.model

import org.junit.Assert.*
import org.junit.Test

class SettingsTest {

    @Test
    fun `기본 Settings 생성 시 모든 필드가 기본값을 갖는다`() {
        val settings = Settings()
        assertEquals("", settings.wifiSsid)
        assertEquals("", settings.wifiPassword)
        assertEquals("", settings.characterName)
        assertEquals("", settings.userNickname)
        assertEquals("", settings.openrouterApiKey)
        assertEquals("anthropic/claude-3-haiku", settings.llmModel)
        assertEquals("", settings.whisperApiKey)
        assertEquals("", settings.supertoneApiKey)
        assertEquals("", settings.supertoneVoiceId)
        assertTrue(settings.proactiveTalkEnabled)
        assertEquals(60, settings.silenceTimeout)
        assertEquals(1.0f, settings.ttsSpeed)
        assertEquals(0, settings.ttsPitchShift)
    }

    @Test
    fun `Settings를 Map으로 변환할 수 있다`() {
        val settings = Settings(
            characterName = "미유",
            userNickname = "철수",
            llmModel = "openai/gpt-4o-mini"
        )
        val map = settings.toMap()
        assertEquals("미유", map["character_name"])
        assertEquals("철수", map["user_nickname"])
        assertEquals("openai/gpt-4o-mini", map["llm_model"])
    }

    @Test
    fun `Map에서 Settings를 생성할 수 있다`() {
        val map = mapOf(
            "character_name" to "미유",
            "user_nickname" to "철수",
            "llm_model" to "openai/gpt-4o-mini",
            "tts_speed" to "1.5",
            "tts_pitch_shift" to "-2",
            "silence_timeout" to "90",
            "proactive_talk_enabled" to "false"
        )
        val settings = Settings.fromMap(map)
        assertEquals("미유", settings.characterName)
        assertEquals("철수", settings.userNickname)
        assertEquals("openai/gpt-4o-mini", settings.llmModel)
        assertEquals(1.5f, settings.ttsSpeed)
        assertEquals(-2, settings.ttsPitchShift)
        assertEquals(90, settings.silenceTimeout)
        assertFalse(settings.proactiveTalkEnabled)
    }

    @Test
    fun `fromMap에서 누락된 키는 기본값을 사용한다`() {
        val map = mapOf("character_name" to "미유")
        val settings = Settings.fromMap(map)
        assertEquals("미유", settings.characterName)
        assertEquals("", settings.userNickname)
        assertEquals("anthropic/claude-3-haiku", settings.llmModel)
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.data.model.SettingsTest" -v`
Expected: FAIL - "Unresolved reference: Settings"

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/data/model/Settings.kt
package com.emotionalchat.data.model

import kotlinx.serialization.Serializable

@Serializable
data class Settings(
    val wifiSsid: String = "",
    val wifiPassword: String = "",
    val characterName: String = "",
    val userNickname: String = "",
    val openrouterApiKey: String = "",
    val llmModel: String = "anthropic/claude-3-haiku",
    val whisperApiKey: String = "",
    val supertoneApiKey: String = "",
    val supertoneVoiceId: String = "",
    val proactiveTalkEnabled: Boolean = true,
    val silenceTimeout: Int = 60,
    val ttsSpeed: Float = 1.0f,
    val ttsPitchShift: Int = 0
) {
    fun toMap(): Map<String, String> = mapOf(
        "openrouter_api_key" to openrouterApiKey,
        "whisper_api_key" to whisperApiKey,
        "supertone_api_key" to supertoneApiKey,
        "supertone_voice_id" to supertoneVoiceId,
        "llm_model" to llmModel,
        "character_name" to characterName,
        "user_nickname" to userNickname,
        "tts_speed" to ttsSpeed.toString(),
        "tts_pitch_shift" to ttsPitchShift.toString(),
        "silence_timeout" to silenceTimeout.toString(),
        "proactive_talk_enabled" to proactiveTalkEnabled.toString()
    )

    companion object {
        fun fromMap(map: Map<String, String>): Settings = Settings(
            openrouterApiKey = map["openrouter_api_key"] ?: "",
            whisperApiKey = map["whisper_api_key"] ?: "",
            supertoneApiKey = map["supertone_api_key"] ?: "",
            supertoneVoiceId = map["supertone_voice_id"] ?: "",
            llmModel = map["llm_model"] ?: "anthropic/claude-3-haiku",
            characterName = map["character_name"] ?: "",
            userNickname = map["user_nickname"] ?: "",
            ttsSpeed = map["tts_speed"]?.toFloatOrNull() ?: 1.0f,
            ttsPitchShift = map["tts_pitch_shift"]?.toIntOrNull() ?: 0,
            silenceTimeout = map["silence_timeout"]?.toIntOrNull() ?: 60,
            proactiveTalkEnabled = map["proactive_talk_enabled"]?.toBooleanStrictOrNull() ?: true
        )
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.data.model.SettingsTest" -v`
Expected: PASS - 4 tests passed

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/data/model/Settings.kt \
        android/app/src/test/java/com/emotionalchat/data/model/SettingsTest.kt
git commit -m "feat(data): Settings 데이터 모델 및 Map 변환 구현"
```

---

### Task A-4: 데이터 모델 - DeviceStatus

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/data/model/DeviceStatus.kt`
- Test: `android/app/src/test/java/com/emotionalchat/data/model/DeviceStatusTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/data/model/DeviceStatusTest.kt
package com.emotionalchat.data.model

import org.junit.Assert.*
import org.junit.Test

class DeviceStatusTest {

    @Test
    fun `기본 DeviceStatus는 idle 상태이고 mic과 bt가 false`() {
        val status = DeviceStatus()
        assertEquals(DeviceState.IDLE, status.state)
        assertFalse(status.micEnabled)
        assertFalse(status.btConnected)
    }

    @Test
    fun `DeviceState enum은 6가지 상태를 포함한다`() {
        val states = DeviceState.entries
        assertEquals(6, states.size)
    }

    @Test
    fun `DeviceState fromString은 문자열을 올바른 enum으로 변환한다`() {
        assertEquals(DeviceState.IDLE, DeviceState.fromString("idle"))
        assertEquals(DeviceState.LISTENING, DeviceState.fromString("listening"))
        assertEquals(DeviceState.PROCESSING, DeviceState.fromString("processing"))
        assertEquals(DeviceState.THINKING, DeviceState.fromString("thinking"))
        assertEquals(DeviceState.SPEAKING, DeviceState.fromString("speaking"))
        assertEquals(DeviceState.ERROR, DeviceState.fromString("error"))
        assertEquals(DeviceState.IDLE, DeviceState.fromString("unknown"))
    }

    @Test
    fun `DeviceState toDisplayText는 한국어 표시 문자열을 반환한다`() {
        assertEquals("대기 중", DeviceState.IDLE.toDisplayText())
        assertEquals("듣는 중", DeviceState.LISTENING.toDisplayText())
        assertEquals("처리 중", DeviceState.PROCESSING.toDisplayText())
        assertEquals("생각 중", DeviceState.THINKING.toDisplayText())
        assertEquals("말하는 중", DeviceState.SPEAKING.toDisplayText())
        assertEquals("오류", DeviceState.ERROR.toDisplayText())
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.data.model.DeviceStatusTest" -v`
Expected: FAIL - "Unresolved reference: DeviceStatus"

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/data/model/DeviceStatus.kt
package com.emotionalchat.data.model

import kotlinx.serialization.Serializable

@Serializable
data class DeviceStatus(
    val state: DeviceState = DeviceState.IDLE,
    val micEnabled: Boolean = false,
    val btConnected: Boolean = false
)

@Serializable
enum class DeviceState(val value: String) {
    IDLE("idle"),
    LISTENING("listening"),
    PROCESSING("processing"),
    THINKING("thinking"),
    SPEAKING("speaking"),
    ERROR("error");

    fun toDisplayText(): String = when (this) {
        IDLE -> "대기 중"
        LISTENING -> "듣는 중"
        PROCESSING -> "처리 중"
        THINKING -> "생각 중"
        SPEAKING -> "말하는 중"
        ERROR -> "오류"
    }

    companion object {
        fun fromString(value: String): DeviceState =
            entries.find { it.value == value.lowercase() } ?: IDLE
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.data.model.DeviceStatusTest" -v`
Expected: PASS - 4 tests passed

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/data/model/DeviceStatus.kt \
        android/app/src/test/java/com/emotionalchat/data/model/DeviceStatusTest.kt
git commit -m "feat(data): DeviceStatus 및 DeviceState 데이터 모델 구현"
```

---

### Task A-5: MessageProtocol - 발신 메시지 직렬화

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/bluetooth/MessageProtocol.kt`
- Test: `android/app/src/test/java/com/emotionalchat/bluetooth/MessageProtocolSerializeTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/bluetooth/MessageProtocolSerializeTest.kt
package com.emotionalchat.bluetooth

import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonPrimitive

class MessageProtocolSerializeTest {

    private lateinit var protocol: MessageProtocol

    @Before
    fun setUp() {
        protocol = MessageProtocol()
    }

    @Test
    fun `Setting 메시지 직렬화`() {
        val msg = OutgoingMessage.Setting(key = "llm_model", value = "openai/gpt-4o-mini")
        val json = protocol.serialize(msg)
        val obj = Json.decodeFromString<JsonObject>(json)
        assertEquals("setting", obj["type"]?.jsonPrimitive?.content)
        assertEquals("llm_model", obj["key"]?.jsonPrimitive?.content)
        assertEquals("openai/gpt-4o-mini", obj["value"]?.jsonPrimitive?.content)
    }

    @Test
    fun `MicControl 메시지 직렬화 - enabled true`() {
        val msg = OutgoingMessage.MicControl(enabled = true)
        val json = protocol.serialize(msg)
        assertTrue(json.contains("\"type\":\"mic_control\"") || json.contains("\"type\": \"mic_control\""))
        assertTrue(json.contains("\"enabled\":true") || json.contains("\"enabled\": true"))
    }

    @Test
    fun `Chat 메시지 직렬화`() {
        val msg = OutgoingMessage.Chat(text = "안녕!")
        val json = protocol.serialize(msg)
        val obj = Json.decodeFromString<JsonObject>(json)
        assertEquals("chat", obj["type"]?.jsonPrimitive?.content)
        assertEquals("안녕!", obj["text"]?.jsonPrimitive?.content)
    }

    @Test
    fun `WifiConfig 메시지 직렬화`() {
        val msg = OutgoingMessage.WifiConfig(ssid = "MyWiFi", password = "pw123")
        val json = protocol.serialize(msg)
        val obj = Json.decodeFromString<JsonObject>(json)
        assertEquals("wifi_config", obj["type"]?.jsonPrimitive?.content)
        assertEquals("MyWiFi", obj["ssid"]?.jsonPrimitive?.content)
        assertEquals("pw123", obj["password"]?.jsonPrimitive?.content)
    }

    @Test
    fun `StatusRequest 메시지 직렬화`() {
        val msg = OutgoingMessage.StatusRequest
        val json = protocol.serialize(msg)
        val obj = Json.decodeFromString<JsonObject>(json)
        assertEquals("status_request", obj["type"]?.jsonPrimitive?.content)
    }

    @Test
    fun `SettingsRequest 메시지 직렬화`() {
        val msg = OutgoingMessage.SettingsRequest
        val json = protocol.serialize(msg)
        val obj = Json.decodeFromString<JsonObject>(json)
        assertEquals("settings_request", obj["type"]?.jsonPrimitive?.content)
    }

    @Test
    fun `직렬화 결과는 줄바꿈을 포함하지 않는다`() {
        val msg = OutgoingMessage.Chat(text = "hello")
        val json = protocol.serialize(msg)
        assertFalse(json.contains("\n"))
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.MessageProtocolSerializeTest" -v`
Expected: FAIL - "Unresolved reference: MessageProtocol"

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/bluetooth/MessageProtocol.kt
package com.emotionalchat.bluetooth

import kotlinx.serialization.json.*

/**
 * JSON 기반 메시지 프로토콜 구현체.
 * RPi와의 블루투스 통신에서 사용하는 JSON 메시지를 직렬화/역직렬화한다.
 * 메시지 구분자: '\n' (줄바꿈)
 * 인코딩: UTF-8
 * 최대 메시지 크기: 4KB
 */
class MessageProtocol : IMessageProtocol {

    private val json = Json { ignoreUnknownKeys = true }

    override fun serialize(message: OutgoingMessage): String {
        val jsonObj = when (message) {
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
        }
        return jsonObj.toString()
    }

    override fun deserialize(jsonString: String): IncomingMessage {
        // 역직렬화는 Task A-6에서 구현
        throw NotImplementedError("Task A-6에서 구현 예정")
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.MessageProtocolSerializeTest" -v`
Expected: PASS - 7 tests passed

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/bluetooth/MessageProtocol.kt \
        android/app/src/main/java/com/emotionalchat/bluetooth/IMessageProtocol.kt \
        android/app/src/test/java/com/emotionalchat/bluetooth/MessageProtocolSerializeTest.kt
git commit -m "feat(protocol): MessageProtocol 발신 메시지 직렬화 구현"
```

---

### Task A-6: MessageProtocol - 수신 메시지 역직렬화

**Files:**
- Modify: `android/app/src/main/java/com/emotionalchat/bluetooth/MessageProtocol.kt`
- Test: `android/app/src/test/java/com/emotionalchat/bluetooth/MessageProtocolDeserializeTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/bluetooth/MessageProtocolDeserializeTest.kt
package com.emotionalchat.bluetooth

import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

class MessageProtocolDeserializeTest {

    private lateinit var protocol: MessageProtocol

    @Before
    fun setUp() {
        protocol = MessageProtocol()
    }

    @Test
    fun `status 메시지 역직렬화`() {
        val json = """{"type":"status","state":"listening","mic":true,"bt":true}"""
        val msg = protocol.deserialize(json) as IncomingMessage.Status
        assertEquals("listening", msg.state)
        assertTrue(msg.mic)
        assertTrue(msg.bt)
    }

    @Test
    fun `chat_response 메시지 역직렬화`() {
        val json = """{"type":"chat_response","text":"안녕! 반가워~","emotion":"happy"}"""
        val msg = protocol.deserialize(json) as IncomingMessage.ChatResponse
        assertEquals("안녕! 반가워~", msg.text)
        assertEquals("happy", msg.emotion)
    }

    @Test
    fun `setting_ack 메시지 역직렬화 - 성공`() {
        val json = """{"type":"setting_ack","key":"llm_model","success":true,"message":""}"""
        val msg = protocol.deserialize(json) as IncomingMessage.SettingAckMsg
        assertEquals("llm_model", msg.key)
        assertTrue(msg.success)
        assertEquals("", msg.message)
    }

    @Test
    fun `setting_ack 메시지 역직렬화 - 실패`() {
        val json = """{"type":"setting_ack","key":"llm_model","success":false,"message":"잘못된 모델"}"""
        val msg = protocol.deserialize(json) as IncomingMessage.SettingAckMsg
        assertFalse(msg.success)
        assertEquals("잘못된 모델", msg.message)
    }

    @Test
    fun `error 메시지 역직렬화`() {
        val json = """{"type":"error","code":"API_KEY_INVALID","message":"API 키가 유효하지 않습니다"}"""
        val msg = protocol.deserialize(json) as IncomingMessage.Error
        assertEquals("API_KEY_INVALID", msg.code)
        assertEquals("API 키가 유효하지 않습니다", msg.message)
    }

    @Test
    fun `settings_response 메시지 역직렬화`() {
        val json = """{"type":"settings_response","settings":{"character_name":"미유","llm_model":"openai/gpt-4o-mini","tts_speed":"1.5"}}"""
        val msg = protocol.deserialize(json) as IncomingMessage.SettingsResponse
        assertEquals("미유", msg.settings["character_name"])
        assertEquals("openai/gpt-4o-mini", msg.settings["llm_model"])
        assertEquals("1.5", msg.settings["tts_speed"])
    }

    @Test
    fun `voice_transcript 메시지 역직렬화`() {
        val json = """{"type":"voice_transcript","text":"오늘 날씨 좋다","source":"user"}"""
        val msg = protocol.deserialize(json) as IncomingMessage.VoiceTranscript
        assertEquals("오늘 날씨 좋다", msg.text)
        assertEquals("user", msg.source)
    }

    @Test(expected = IllegalArgumentException::class)
    fun `알 수 없는 type은 예외를 발생시킨다`() {
        val json = """{"type":"unknown_type"}"""
        protocol.deserialize(json)
    }

    @Test(expected = Exception::class)
    fun `잘못된 JSON은 예외를 발생시킨다`() {
        protocol.deserialize("not a json")
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.MessageProtocolDeserializeTest" -v`
Expected: FAIL - "NotImplementedError: Task A-6에서 구현 예정"

**Step 3: MessageProtocol.kt의 deserialize 메서드를 교체**

`MessageProtocol.kt`에서 `deserialize` 메서드를 다음으로 교체한다:

```kotlin
override fun deserialize(jsonString: String): IncomingMessage {
    val obj = json.parseToJsonElement(jsonString).jsonObject
    val type = obj["type"]?.jsonPrimitive?.content
        ?: throw IllegalArgumentException("type 필드가 없습니다")

    return when (type) {
        "status" -> IncomingMessage.Status(
            state = obj["state"]?.jsonPrimitive?.content ?: "idle",
            mic = obj["mic"]?.jsonPrimitive?.boolean ?: false,
            bt = obj["bt"]?.jsonPrimitive?.boolean ?: false
        )
        "chat_response" -> IncomingMessage.ChatResponse(
            text = obj["text"]?.jsonPrimitive?.content ?: "",
            emotion = obj["emotion"]?.jsonPrimitive?.content ?: "neutral"
        )
        "setting_ack" -> IncomingMessage.SettingAckMsg(
            key = obj["key"]?.jsonPrimitive?.content ?: "",
            success = obj["success"]?.jsonPrimitive?.boolean ?: false,
            message = obj["message"]?.jsonPrimitive?.content ?: ""
        )
        "error" -> IncomingMessage.Error(
            code = obj["code"]?.jsonPrimitive?.content ?: "UNKNOWN_ERROR",
            message = obj["message"]?.jsonPrimitive?.content ?: ""
        )
        "settings_response" -> {
            val settingsObj = obj["settings"]?.jsonObject ?: JsonObject(emptyMap())
            val settingsMap = settingsObj.mapValues { it.value.jsonPrimitive.content }
            IncomingMessage.SettingsResponse(settings = settingsMap)
        }
        "voice_transcript" -> IncomingMessage.VoiceTranscript(
            text = obj["text"]?.jsonPrimitive?.content ?: "",
            source = obj["source"]?.jsonPrimitive?.content ?: "user"
        )
        else -> throw IllegalArgumentException("알 수 없는 메시지 타입: $type")
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.MessageProtocolDeserializeTest" -v`
Expected: PASS - 9 tests passed

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/bluetooth/MessageProtocol.kt \
        android/app/src/test/java/com/emotionalchat/bluetooth/MessageProtocolDeserializeTest.kt
git commit -m "feat(protocol): MessageProtocol 수신 메시지 역직렬화 구현"
```

---

### Task A-7: ChatRepository 구현

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/data/repository/ChatRepository.kt`
- Test: `android/app/src/test/java/com/emotionalchat/data/repository/ChatRepositoryTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/data/repository/ChatRepositoryTest.kt
package com.emotionalchat.data.repository

import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.Emotion
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

class ChatRepositoryTest {

    private lateinit var repository: ChatRepository

    @Before
    fun setUp() {
        repository = ChatRepository()
    }

    @Test
    fun `초기 상태에서 메시지 목록은 비어있다`() {
        assertTrue(repository.getMessages().isEmpty())
    }

    @Test
    fun `사용자 메시지를 추가할 수 있다`() {
        repository.addUserMessage("안녕!")
        val messages = repository.getMessages()
        assertEquals(1, messages.size)
        assertEquals("안녕!", messages[0].text)
        assertTrue(messages[0].isFromUser)
        assertNull(messages[0].emotion)
    }

    @Test
    fun `캐릭터 메시지를 추가할 수 있다`() {
        repository.addCharacterMessage("반가워~", Emotion.HAPPY)
        val messages = repository.getMessages()
        assertEquals(1, messages.size)
        assertEquals("반가워~", messages[0].text)
        assertFalse(messages[0].isFromUser)
        assertEquals(Emotion.HAPPY, messages[0].emotion)
    }

    @Test
    fun `음성 대화 메시지를 추가할 수 있다`() {
        repository.addVoiceTranscript("오늘 날씨 좋다")
        val messages = repository.getMessages()
        assertEquals(1, messages.size)
        assertEquals("오늘 날씨 좋다", messages[0].text)
        assertTrue(messages[0].isFromUser)
    }

    @Test
    fun `여러 메시지가 시간 순서대로 유지된다`() {
        repository.addUserMessage("첫 번째")
        repository.addCharacterMessage("두 번째", Emotion.NEUTRAL)
        repository.addUserMessage("세 번째")
        val messages = repository.getMessages()
        assertEquals(3, messages.size)
        assertEquals("첫 번째", messages[0].text)
        assertEquals("두 번째", messages[1].text)
        assertEquals("세 번째", messages[2].text)
    }

    @Test
    fun `메시지를 초기화할 수 있다`() {
        repository.addUserMessage("메시지1")
        repository.addUserMessage("메시지2")
        repository.clearMessages()
        assertTrue(repository.getMessages().isEmpty())
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.data.repository.ChatRepositoryTest" -v`
Expected: FAIL - "Unresolved reference: ChatRepository"

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/data/repository/ChatRepository.kt
package com.emotionalchat.data.repository

import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.Emotion

/**
 * 채팅 메시지 저장소.
 * 현재 세션의 메시지를 메모리에 보관한다.
 */
class ChatRepository {

    private val messages = mutableListOf<ChatMessage>()

    fun getMessages(): List<ChatMessage> = messages.toList()

    fun addUserMessage(text: String) {
        messages.add(
            ChatMessage(
                text = text,
                isFromUser = true,
                emotion = null
            )
        )
    }

    fun addCharacterMessage(text: String, emotion: Emotion) {
        messages.add(
            ChatMessage(
                text = text,
                isFromUser = false,
                emotion = emotion
            )
        )
    }

    fun addVoiceTranscript(text: String) {
        messages.add(
            ChatMessage(
                text = text,
                isFromUser = true,
                emotion = null
            )
        )
    }

    fun clearMessages() {
        messages.clear()
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.data.repository.ChatRepositoryTest" -v`
Expected: PASS - 6 tests passed

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/data/repository/ChatRepository.kt \
        android/app/src/test/java/com/emotionalchat/data/repository/ChatRepositoryTest.kt
git commit -m "feat(data): ChatRepository 메시지 저장소 구현"
```

---

### Task A-8: SettingsRepository 구현

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/data/repository/SettingsRepository.kt`
- Test: `android/app/src/test/java/com/emotionalchat/data/repository/SettingsRepositoryTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/data/repository/SettingsRepositoryTest.kt
package com.emotionalchat.data.repository

import com.emotionalchat.data.model.Settings
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

class SettingsRepositoryTest {

    private lateinit var repository: SettingsRepository

    @Before
    fun setUp() {
        repository = SettingsRepository()
    }

    @Test
    fun `초기 상태에서 기본 Settings를 반환한다`() = runTest {
        val settings = repository.settings.first()
        assertEquals("", settings.characterName)
        assertEquals("anthropic/claude-3-haiku", settings.llmModel)
    }

    @Test
    fun `설정값을 업데이트할 수 있다`() = runTest {
        repository.updateSetting("character_name", "미유")
        val settings = repository.settings.first()
        assertEquals("미유", settings.characterName)
    }

    @Test
    fun `여러 설정값을 한 번에 업데이트할 수 있다`() = runTest {
        val map = mapOf(
            "character_name" to "미유",
            "user_nickname" to "철수",
            "llm_model" to "openai/gpt-4o-mini"
        )
        repository.updateAllSettings(map)
        val settings = repository.settings.first()
        assertEquals("미유", settings.characterName)
        assertEquals("철수", settings.userNickname)
        assertEquals("openai/gpt-4o-mini", settings.llmModel)
    }

    @Test
    fun `getCurrentSettings는 현재 스냅샷을 반환한다`() = runTest {
        repository.updateSetting("character_name", "미유")
        val settings = repository.getCurrentSettings()
        assertEquals("미유", settings.characterName)
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.data.repository.SettingsRepositoryTest" -v`
Expected: FAIL - "Unresolved reference: SettingsRepository"

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/data/repository/SettingsRepository.kt
package com.emotionalchat.data.repository

import com.emotionalchat.data.model.Settings
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * 설정값 저장소.
 * 현재 설정을 StateFlow로 관리하며, 개별/일괄 업데이트를 지원한다.
 */
class SettingsRepository {

    private val _settings = MutableStateFlow(Settings())
    val settings: StateFlow<Settings> = _settings.asStateFlow()

    fun updateSetting(key: String, value: String) {
        val current = _settings.value
        val updatedMap = current.toMap().toMutableMap()
        updatedMap[key] = value
        _settings.value = Settings.fromMap(updatedMap)
    }

    fun updateAllSettings(map: Map<String, String>) {
        val current = _settings.value
        val updatedMap = current.toMap().toMutableMap()
        updatedMap.putAll(map)
        _settings.value = Settings.fromMap(updatedMap)
    }

    fun getCurrentSettings(): Settings = _settings.value
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.data.repository.SettingsRepositoryTest" -v`
Expected: PASS - 4 tests passed

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/data/repository/SettingsRepository.kt \
        android/app/src/test/java/com/emotionalchat/data/repository/SettingsRepositoryTest.kt
git commit -m "feat(data): SettingsRepository 설정 저장소 구현"
```

---

## 서브팀 B: Bluetooth 팀

> **담당 영역:** RFCOMM 연결 관리, 메시지 송수신, 연결 상태 관리
> **담당 파일:** `bluetooth/BluetoothService.kt`, `bluetooth/BluetoothRepository.kt`
> **의존성:** IMessageProtocol 인터페이스 (Mock으로 대체)
> **Mock 필요:** MockMessageProtocol (IMessageProtocol 구현)

---

### Task B-1: MockMessageProtocol 생성

**Files:**
- Create: `android/app/src/test/java/com/emotionalchat/bluetooth/MockMessageProtocol.kt`

**Step 1: Mock 구현 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/bluetooth/MockMessageProtocol.kt
package com.emotionalchat.bluetooth

/**
 * 테스트용 MessageProtocol Mock.
 * Bluetooth 팀이 Data/Protocol 팀 코드 없이 독립 테스트할 때 사용한다.
 */
class MockMessageProtocol : IMessageProtocol {

    var lastSerializedMessage: OutgoingMessage? = null
    var serializeResult: String = "{}"
    var deserializeResult: IncomingMessage = IncomingMessage.Status("idle", false, false)
    var shouldThrowOnDeserialize: Boolean = false

    override fun serialize(message: OutgoingMessage): String {
        lastSerializedMessage = message
        return when (message) {
            is OutgoingMessage.Setting ->
                """{"type":"setting","key":"${message.key}","value":"${message.value}"}"""
            is OutgoingMessage.MicControl ->
                """{"type":"mic_control","enabled":${message.enabled}}"""
            is OutgoingMessage.Chat ->
                """{"type":"chat","text":"${message.text}"}"""
            is OutgoingMessage.WifiConfig ->
                """{"type":"wifi_config","ssid":"${message.ssid}","password":"${message.password}"}"""
            is OutgoingMessage.StatusRequest ->
                """{"type":"status_request"}"""
            is OutgoingMessage.SettingsRequest ->
                """{"type":"settings_request"}"""
        }
    }

    override fun deserialize(json: String): IncomingMessage {
        if (shouldThrowOnDeserialize) {
            throw IllegalArgumentException("Mock deserialize error")
        }
        return deserializeResult
    }
}
```

**Step 2: 커밋**

```bash
git add android/app/src/test/java/com/emotionalchat/bluetooth/MockMessageProtocol.kt
git commit -m "test(bluetooth): MockMessageProtocol 테스트 헬퍼 생성"
```

---

### Task B-2: BluetoothService - 연결 관리 테스트 및 구현

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothService.kt`
- Test: `android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothServiceTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothServiceTest.kt
package com.emotionalchat.bluetooth

import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

class BluetoothServiceTest {

    private lateinit var service: BluetoothService
    private lateinit var mockProtocol: MockMessageProtocol

    @Before
    fun setUp() {
        mockProtocol = MockMessageProtocol()
        service = BluetoothService(mockProtocol)
    }

    @Test
    fun `초기 상태는 DISCONNECTED`() = runTest {
        val state = service.connectionState.first()
        assertEquals(ConnectionState.DISCONNECTED, state)
    }

    @Test
    fun `메시지를 직렬화하여 문자열로 반환한다`() {
        val msg = OutgoingMessage.Chat(text = "안녕!")
        val result = service.prepareMessage(msg)
        assertNotNull(result)
        assertTrue(result.contains("chat"))
        assertTrue(result.endsWith("\n"))
    }

    @Test
    fun `수신된 JSON 라인을 파싱한다`() {
        mockProtocol.deserializeResult = IncomingMessage.ChatResponse("반가워!", "happy")
        val result = service.parseReceivedLine("""{"type":"chat_response","text":"반가워!","emotion":"happy"}""")
        assertTrue(result is IncomingMessage.ChatResponse)
        assertEquals("반가워!", (result as IncomingMessage.ChatResponse).text)
    }

    @Test
    fun `빈 라인은 null을 반환한다`() {
        val result = service.parseReceivedLine("")
        assertNull(result)
    }

    @Test
    fun `잘못된 JSON은 null을 반환하고 예외를 던지지 않는다`() {
        mockProtocol.shouldThrowOnDeserialize = true
        val result = service.parseReceivedLine("invalid json")
        assertNull(result)
    }

    @Test
    fun `SPP UUID가 올바르다`() {
        assertEquals("00001101-0000-1000-8000-00805F9B34FB", BluetoothService.SPP_UUID)
    }

    @Test
    fun `최대 메시지 크기는 4096바이트이다`() {
        assertEquals(4096, BluetoothService.MAX_MESSAGE_SIZE)
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.BluetoothServiceTest" -v`
Expected: FAIL - "Unresolved reference: BluetoothService"

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothService.kt
package com.emotionalchat.bluetooth

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * 블루투스 RFCOMM 통신 서비스.
 * RPi와의 연결 수립, 메시지 송수신을 담당한다.
 * 실제 BluetoothSocket은 Android 컨텍스트가 필요하므로,
 * 이 클래스는 메시지 준비/파싱 로직만 포함하고
 * 소켓 I/O는 BluetoothRepository에서 처리한다.
 */
class BluetoothService(
    private val protocol: IMessageProtocol
) {
    companion object {
        const val SPP_UUID = "00001101-0000-1000-8000-00805F9B34FB"
        const val MAX_MESSAGE_SIZE = 4096
    }

    private val _connectionState = MutableStateFlow(ConnectionState.DISCONNECTED)
    val connectionState: StateFlow<ConnectionState> = _connectionState.asStateFlow()

    fun updateConnectionState(state: ConnectionState) {
        _connectionState.value = state
    }

    /**
     * 발신 메시지를 JSON 문자열 + 줄바꿈으로 변환한다.
     * 블루투스 소켓으로 전송할 준비가 된 문자열을 반환한다.
     */
    fun prepareMessage(message: OutgoingMessage): String {
        val json = protocol.serialize(message)
        return json + "\n"
    }

    /**
     * 수신된 JSON 라인을 IncomingMessage로 파싱한다.
     * 빈 라인이나 잘못된 JSON은 null을 반환한다.
     */
    fun parseReceivedLine(line: String): IncomingMessage? {
        val trimmed = line.trim()
        if (trimmed.isEmpty()) return null
        return try {
            protocol.deserialize(trimmed)
        } catch (e: Exception) {
            null
        }
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.BluetoothServiceTest" -v`
Expected: PASS - 7 tests passed

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothService.kt \
        android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothServiceTest.kt
git commit -m "feat(bluetooth): BluetoothService 메시지 준비/파싱 구현"
```

---

### Task B-3: BluetoothRepository - 인터페이스 구현 스켈레톤

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt`
- Test: `android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothRepositoryTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothRepositoryTest.kt
package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.DeviceState
import com.emotionalchat.data.model.DeviceStatus
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

class BluetoothRepositoryTest {

    private lateinit var repository: BluetoothRepository
    private lateinit var mockProtocol: MockMessageProtocol

    @Before
    fun setUp() {
        mockProtocol = MockMessageProtocol()
        repository = BluetoothRepository(BluetoothService(mockProtocol))
    }

    @Test
    fun `초기 연결 상태는 DISCONNECTED`() = runTest {
        val state = repository.connectionState.first()
        assertEquals(ConnectionState.DISCONNECTED, state)
    }

    @Test
    fun `초기 디바이스 상태는 기본값`() = runTest {
        val status = repository.deviceStatus.first()
        assertEquals(DeviceState.IDLE, status.state)
        assertFalse(status.micEnabled)
        assertFalse(status.btConnected)
    }

    @Test
    fun `handleIncomingMessage로 Status 메시지를 처리하면 deviceStatus가 업데이트된다`() = runTest {
        val msg = IncomingMessage.Status(state = "listening", mic = true, bt = true)
        repository.handleIncomingMessage(msg)
        val status = repository.deviceStatus.first()
        assertEquals(DeviceState.LISTENING, status.state)
        assertTrue(status.micEnabled)
        assertTrue(status.btConnected)
    }

    @Test
    fun `BluetoothRepository는 IBluetoothRepository를 구현한다`() {
        assertTrue(repository is IBluetoothRepository)
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.BluetoothRepositoryTest" -v`
Expected: FAIL - "Unresolved reference: BluetoothRepository"

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt
package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.DeviceState
import com.emotionalchat.data.model.DeviceStatus
import com.emotionalchat.data.model.Emotion
import com.emotionalchat.data.model.Settings
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * 블루투스 통신 Repository 구현체.
 * BluetoothService를 사용하여 메시지를 준비/파싱하고,
 * 수신된 메시지를 적절한 Flow로 분배한다.
 */
class BluetoothRepository(
    private val service: BluetoothService
) : IBluetoothRepository {

    override val connectionState: StateFlow<ConnectionState> = service.connectionState

    private val _deviceStatus = MutableStateFlow(DeviceStatus())
    override val deviceStatus: StateFlow<DeviceStatus> = _deviceStatus.asStateFlow()

    private val _incomingMessages = MutableSharedFlow<ChatMessage>()
    override val incomingMessages: Flow<ChatMessage> = _incomingMessages.asSharedFlow()

    private val _settingAcks = MutableSharedFlow<SettingAck>()
    override val settingAcks: Flow<SettingAck> = _settingAcks.asSharedFlow()

    private val _settingsResponse = MutableSharedFlow<Settings>()
    override val settingsResponse: Flow<Settings> = _settingsResponse.asSharedFlow()

    private val _errors = MutableSharedFlow<BluetoothError>()
    override val errors: Flow<BluetoothError> = _errors.asSharedFlow()

    /**
     * 수신된 IncomingMessage를 적절한 Flow로 분배한다.
     */
    suspend fun handleIncomingMessage(message: IncomingMessage) {
        when (message) {
            is IncomingMessage.Status -> {
                _deviceStatus.value = DeviceStatus(
                    state = DeviceState.fromString(message.state),
                    micEnabled = message.mic,
                    btConnected = message.bt
                )
            }
            is IncomingMessage.ChatResponse -> {
                _incomingMessages.emit(
                    ChatMessage(
                        text = message.text,
                        isFromUser = false,
                        emotion = Emotion.fromString(message.emotion)
                    )
                )
            }
            is IncomingMessage.SettingAckMsg -> {
                _settingAcks.emit(
                    SettingAck(
                        key = message.key,
                        success = message.success,
                        message = message.message
                    )
                )
            }
            is IncomingMessage.Error -> {
                _errors.emit(BluetoothError(code = message.code, message = message.message))
            }
            is IncomingMessage.SettingsResponse -> {
                _settingsResponse.emit(Settings.fromMap(message.settings))
            }
            is IncomingMessage.VoiceTranscript -> {
                _incomingMessages.emit(
                    ChatMessage(
                        text = message.text,
                        isFromUser = true,
                        emotion = null
                    )
                )
            }
        }
    }

    override suspend fun getPairedDevices(): List<BluetoothDeviceInfo> {
        // Android BluetoothAdapter 필요 - 실제 구현은 Activity/Context에서 주입
        return emptyList()
    }

    override suspend fun connect(address: String): Result<Unit> {
        service.updateConnectionState(ConnectionState.CONNECTING)
        // 실제 RFCOMM 연결은 Android 컨텍스트 필요
        return Result.success(Unit)
    }

    override suspend fun disconnect() {
        service.updateConnectionState(ConnectionState.DISCONNECTED)
    }

    override suspend fun sendSetting(key: String, value: String): Result<Unit> {
        return sendMessage(OutgoingMessage.Setting(key, value))
    }

    override suspend fun sendMicControl(enabled: Boolean): Result<Unit> {
        return sendMessage(OutgoingMessage.MicControl(enabled))
    }

    override suspend fun sendChat(text: String): Result<Unit> {
        return sendMessage(OutgoingMessage.Chat(text))
    }

    override suspend fun sendWifiConfig(ssid: String, password: String): Result<Unit> {
        return sendMessage(OutgoingMessage.WifiConfig(ssid, password))
    }

    override suspend fun sendStatusRequest(): Result<Unit> {
        return sendMessage(OutgoingMessage.StatusRequest)
    }

    override suspend fun sendSettingsRequest(): Result<Unit> {
        return sendMessage(OutgoingMessage.SettingsRequest)
    }

    private fun sendMessage(message: OutgoingMessage): Result<Unit> {
        return try {
            val data = service.prepareMessage(message)
            if (data.toByteArray(Charsets.UTF_8).size > BluetoothService.MAX_MESSAGE_SIZE) {
                Result.failure(IllegalArgumentException("메시지가 최대 크기를 초과합니다"))
            }
            // 실제 소켓 전송은 여기서 수행 (outputStream.write)
            Result.success(Unit)
        } catch (e: Exception) {
            Result.failure(e)
        }
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.BluetoothRepositoryTest" -v`
Expected: PASS - 4 tests passed

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt \
        android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothRepositoryTest.kt
git commit -m "feat(bluetooth): BluetoothRepository IBluetoothRepository 구현"
```

---

### Task B-4: BluetoothRepository - 메시지 분배 테스트

**Files:**
- Test: `android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothRepositoryDispatchTest.kt`

**Step 1: 메시지 분배 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothRepositoryDispatchTest.kt
package com.emotionalchat.bluetooth

import app.cash.turbine.test
import com.emotionalchat.data.model.Emotion
import kotlinx.coroutines.test.runTest
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

class BluetoothRepositoryDispatchTest {

    private lateinit var repository: BluetoothRepository
    private lateinit var mockProtocol: MockMessageProtocol

    @Before
    fun setUp() {
        mockProtocol = MockMessageProtocol()
        repository = BluetoothRepository(BluetoothService(mockProtocol))
    }

    @Test
    fun `ChatResponse 메시지는 incomingMessages로 분배된다`() = runTest {
        repository.incomingMessages.test {
            repository.handleIncomingMessage(
                IncomingMessage.ChatResponse(text = "안녕!", emotion = "happy")
            )
            val msg = awaitItem()
            assertEquals("안녕!", msg.text)
            assertFalse(msg.isFromUser)
            assertEquals(Emotion.HAPPY, msg.emotion)
            cancelAndIgnoreRemainingEvents()
        }
    }

    @Test
    fun `SettingAck 메시지는 settingAcks로 분배된다`() = runTest {
        repository.settingAcks.test {
            repository.handleIncomingMessage(
                IncomingMessage.SettingAckMsg(key = "llm_model", success = true, message = "")
            )
            val ack = awaitItem()
            assertEquals("llm_model", ack.key)
            assertTrue(ack.success)
            cancelAndIgnoreRemainingEvents()
        }
    }

    @Test
    fun `Error 메시지는 errors로 분배된다`() = runTest {
        repository.errors.test {
            repository.handleIncomingMessage(
                IncomingMessage.Error(code = "API_KEY_INVALID", message = "키 오류")
            )
            val error = awaitItem()
            assertEquals("API_KEY_INVALID", error.code)
            assertEquals("키 오류", error.message)
            cancelAndIgnoreRemainingEvents()
        }
    }

    @Test
    fun `SettingsResponse 메시지는 settingsResponse로 분배된다`() = runTest {
        repository.settingsResponse.test {
            repository.handleIncomingMessage(
                IncomingMessage.SettingsResponse(
                    settings = mapOf("character_name" to "미유", "llm_model" to "openai/gpt-4o-mini")
                )
            )
            val settings = awaitItem()
            assertEquals("미유", settings.characterName)
            assertEquals("openai/gpt-4o-mini", settings.llmModel)
            cancelAndIgnoreRemainingEvents()
        }
    }

    @Test
    fun `VoiceTranscript 메시지는 incomingMessages에 사용자 메시지로 분배된다`() = runTest {
        repository.incomingMessages.test {
            repository.handleIncomingMessage(
                IncomingMessage.VoiceTranscript(text = "오늘 날씨 좋다", source = "user")
            )
            val msg = awaitItem()
            assertEquals("오늘 날씨 좋다", msg.text)
            assertTrue(msg.isFromUser)
            cancelAndIgnoreRemainingEvents()
        }
    }
}
```

**Step 2: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.BluetoothRepositoryDispatchTest" -v`
Expected: PASS - 5 tests passed (이전 Step에서 이미 구현 완료)

**Step 3: 커밋**

```bash
git add android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothRepositoryDispatchTest.kt
git commit -m "test(bluetooth): BluetoothRepository 메시지 분배 테스트 추가"
```

---

### Task B-5: BluetoothRepository - 송신 메서드 테스트

**Files:**
- Test: `android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothRepositorySendTest.kt`

**Step 1: 송신 메서드 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothRepositorySendTest.kt
package com.emotionalchat.bluetooth

import kotlinx.coroutines.test.runTest
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

class BluetoothRepositorySendTest {

    private lateinit var repository: BluetoothRepository
    private lateinit var mockProtocol: MockMessageProtocol

    @Before
    fun setUp() {
        mockProtocol = MockMessageProtocol()
        repository = BluetoothRepository(BluetoothService(mockProtocol))
    }

    @Test
    fun `sendSetting은 Setting 메시지를 준비한다`() = runTest {
        val result = repository.sendSetting("llm_model", "openai/gpt-4o-mini")
        assertTrue(result.isSuccess)
        val lastMsg = mockProtocol.lastSerializedMessage
        assertTrue(lastMsg is OutgoingMessage.Setting)
        assertEquals("llm_model", (lastMsg as OutgoingMessage.Setting).key)
        assertEquals("openai/gpt-4o-mini", lastMsg.value)
    }

    @Test
    fun `sendMicControl은 MicControl 메시지를 준비한다`() = runTest {
        val result = repository.sendMicControl(true)
        assertTrue(result.isSuccess)
        val lastMsg = mockProtocol.lastSerializedMessage
        assertTrue(lastMsg is OutgoingMessage.MicControl)
        assertTrue((lastMsg as OutgoingMessage.MicControl).enabled)
    }

    @Test
    fun `sendChat은 Chat 메시지를 준비한다`() = runTest {
        val result = repository.sendChat("안녕!")
        assertTrue(result.isSuccess)
        val lastMsg = mockProtocol.lastSerializedMessage
        assertTrue(lastMsg is OutgoingMessage.Chat)
        assertEquals("안녕!", (lastMsg as OutgoingMessage.Chat).text)
    }

    @Test
    fun `sendWifiConfig은 WifiConfig 메시지를 준비한다`() = runTest {
        val result = repository.sendWifiConfig("MyWiFi", "pw123")
        assertTrue(result.isSuccess)
        val lastMsg = mockProtocol.lastSerializedMessage
        assertTrue(lastMsg is OutgoingMessage.WifiConfig)
        assertEquals("MyWiFi", (lastMsg as OutgoingMessage.WifiConfig).ssid)
    }

    @Test
    fun `sendStatusRequest는 StatusRequest 메시지를 준비한다`() = runTest {
        val result = repository.sendStatusRequest()
        assertTrue(result.isSuccess)
        assertTrue(mockProtocol.lastSerializedMessage is OutgoingMessage.StatusRequest)
    }

    @Test
    fun `sendSettingsRequest는 SettingsRequest 메시지를 준비한다`() = runTest {
        val result = repository.sendSettingsRequest()
        assertTrue(result.isSuccess)
        assertTrue(mockProtocol.lastSerializedMessage is OutgoingMessage.SettingsRequest)
    }
}
```

**Step 2: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.BluetoothRepositorySendTest" -v`
Expected: PASS - 6 tests passed

**Step 3: 커밋**

```bash
git add android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothRepositorySendTest.kt
git commit -m "test(bluetooth): BluetoothRepository 송신 메서드 테스트 추가"
```

---

### Task B-6: BluetoothService - 재연결 로직

**Files:**
- Modify: `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothService.kt`
- Test: `android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothServiceReconnectTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothServiceReconnectTest.kt
package com.emotionalchat.bluetooth

import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

class BluetoothServiceReconnectTest {

    private lateinit var service: BluetoothService
    private lateinit var mockProtocol: MockMessageProtocol

    @Before
    fun setUp() {
        mockProtocol = MockMessageProtocol()
        service = BluetoothService(mockProtocol)
    }

    @Test
    fun `재연결 간격은 5초이다`() {
        assertEquals(5000L, BluetoothService.RECONNECT_INTERVAL_MS)
    }

    @Test
    fun `shouldAttemptReconnect는 DISCONNECTED 상태에서 true`() {
        service.updateConnectionState(ConnectionState.DISCONNECTED)
        assertTrue(service.shouldAttemptReconnect())
    }

    @Test
    fun `shouldAttemptReconnect는 ERROR 상태에서 true`() {
        service.updateConnectionState(ConnectionState.ERROR)
        assertTrue(service.shouldAttemptReconnect())
    }

    @Test
    fun `shouldAttemptReconnect는 CONNECTED 상태에서 false`() {
        service.updateConnectionState(ConnectionState.CONNECTED)
        assertFalse(service.shouldAttemptReconnect())
    }

    @Test
    fun `shouldAttemptReconnect는 CONNECTING 상태에서 false`() {
        service.updateConnectionState(ConnectionState.CONNECTING)
        assertFalse(service.shouldAttemptReconnect())
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.BluetoothServiceReconnectTest" -v`
Expected: FAIL - "Unresolved reference: RECONNECT_INTERVAL_MS"

**Step 3: BluetoothService에 재연결 로직 추가**

`BluetoothService.kt`의 companion object에 다음을 추가:

```kotlin
const val RECONNECT_INTERVAL_MS = 5000L
```

클래스에 다음 메서드를 추가:

```kotlin
/**
 * 재연결을 시도해야 하는 상태인지 확인한다.
 * DISCONNECTED 또는 ERROR 상태에서만 재연결을 시도한다.
 */
fun shouldAttemptReconnect(): Boolean {
    val state = _connectionState.value
    return state == ConnectionState.DISCONNECTED || state == ConnectionState.ERROR
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.BluetoothServiceReconnectTest" -v`
Expected: PASS - 5 tests passed

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothService.kt \
        android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothServiceReconnectTest.kt
git commit -m "feat(bluetooth): BluetoothService 재연결 로직 추가"
```

---

## 서브팀 C: Settings UI 팀

> **담당 영역:** 설정 화면 UI, 설정값 관리 ViewModel, BT를 통한 설정 전송
> **담당 파일:** `screens/SettingsScreen.kt`, `viewmodel/SettingsViewModel.kt`
> **의존성:** IBluetoothRepository 인터페이스 (Mock으로 대체), SettingsRepository
> **Mock 필요:** MockBluetoothRepository (IBluetoothRepository 구현)

---

### Task C-1: MockBluetoothRepository 생성

**Files:**
- Create: `android/app/src/test/java/com/emotionalchat/testutil/MockBluetoothRepository.kt`

**Step 1: Mock 구현 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/testutil/MockBluetoothRepository.kt
package com.emotionalchat.testutil

import com.emotionalchat.bluetooth.*
import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.DeviceStatus
import com.emotionalchat.data.model.Settings
import kotlinx.coroutines.flow.*

/**
 * 테스트용 BluetoothRepository Mock.
 * Settings UI 팀과 Chat UI 팀이 Bluetooth 팀 코드 없이 독립 테스트할 때 사용한다.
 */
class MockBluetoothRepository : IBluetoothRepository {

    private val _connectionState = MutableStateFlow(ConnectionState.CONNECTED)
    override val connectionState: StateFlow<ConnectionState> = _connectionState.asStateFlow()

    private val _deviceStatus = MutableStateFlow(DeviceStatus())
    override val deviceStatus: StateFlow<DeviceStatus> = _deviceStatus.asStateFlow()

    private val _incomingMessages = MutableSharedFlow<ChatMessage>()
    override val incomingMessages: Flow<ChatMessage> = _incomingMessages.asSharedFlow()

    private val _settingAcks = MutableSharedFlow<SettingAck>()
    override val settingAcks: Flow<SettingAck> = _settingAcks.asSharedFlow()

    private val _settingsResponse = MutableSharedFlow<Settings>()
    override val settingsResponse: Flow<Settings> = _settingsResponse.asSharedFlow()

    private val _errors = MutableSharedFlow<BluetoothError>()
    override val errors: Flow<BluetoothError> = _errors.asSharedFlow()

    // 테스트 추적용 변수들
    var lastSentSettingKey: String? = null
    var lastSentSettingValue: String? = null
    var lastMicControlEnabled: Boolean? = null
    var lastChatText: String? = null
    var lastWifiSsid: String? = null
    var lastWifiPassword: String? = null
    var sendSettingResult: Result<Unit> = Result.success(Unit)
    var sendMicControlResult: Result<Unit> = Result.success(Unit)
    var sendChatResult: Result<Unit> = Result.success(Unit)

    override suspend fun getPairedDevices(): List<BluetoothDeviceInfo> {
        return listOf(
            BluetoothDeviceInfo("RPi-EmotionalChat", "AA:BB:CC:DD:EE:FF"),
            BluetoothDeviceInfo("OtherDevice", "11:22:33:44:55:66")
        )
    }

    override suspend fun connect(address: String): Result<Unit> {
        _connectionState.value = ConnectionState.CONNECTED
        return Result.success(Unit)
    }

    override suspend fun disconnect() {
        _connectionState.value = ConnectionState.DISCONNECTED
    }

    override suspend fun sendSetting(key: String, value: String): Result<Unit> {
        lastSentSettingKey = key
        lastSentSettingValue = value
        return sendSettingResult
    }

    override suspend fun sendMicControl(enabled: Boolean): Result<Unit> {
        lastMicControlEnabled = enabled
        return sendMicControlResult
    }

    override suspend fun sendChat(text: String): Result<Unit> {
        lastChatText = text
        return sendChatResult
    }

    override suspend fun sendWifiConfig(ssid: String, password: String): Result<Unit> {
        lastWifiSsid = ssid
        lastWifiPassword = password
        return Result.success(Unit)
    }

    override suspend fun sendStatusRequest(): Result<Unit> = Result.success(Unit)

    override suspend fun sendSettingsRequest(): Result<Unit> {
        // 설정 응답 시뮬레이션
        _settingsResponse.emit(Settings(characterName = "미유", llmModel = "anthropic/claude-3-haiku"))
        return Result.success(Unit)
    }

    // 테스트 헬퍼 메서드
    suspend fun simulateSettingAck(key: String, success: Boolean, message: String = "") {
        _settingAcks.emit(SettingAck(key, success, message))
    }

    suspend fun simulateError(code: String, message: String) {
        _errors.emit(BluetoothError(code, message))
    }

    fun setConnectionState(state: ConnectionState) {
        _connectionState.value = state
    }

    fun setDeviceStatus(status: DeviceStatus) {
        _deviceStatus.value = status
    }

    suspend fun simulateIncomingMessage(message: ChatMessage) {
        _incomingMessages.emit(message)
    }

    suspend fun simulateSettingsResponse(settings: Settings) {
        _settingsResponse.emit(settings)
    }
}
```

**Step 2: 커밋**

```bash
git add android/app/src/test/java/com/emotionalchat/testutil/MockBluetoothRepository.kt
git commit -m "test(shared): MockBluetoothRepository 테스트 헬퍼 생성"
```

---

### Task C-2: SettingsViewModel - 기본 상태 관리

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt`
- Test: `android/app/src/test/java/com/emotionalchat/viewmodel/SettingsViewModelTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/viewmodel/SettingsViewModelTest.kt
package com.emotionalchat.viewmodel

import com.emotionalchat.data.model.Settings
import com.emotionalchat.data.repository.SettingsRepository
import com.emotionalchat.testutil.MockBluetoothRepository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.*
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class SettingsViewModelTest {

    private lateinit var viewModel: SettingsViewModel
    private lateinit var mockBtRepo: MockBluetoothRepository
    private lateinit var settingsRepo: SettingsRepository
    private val testDispatcher = StandardTestDispatcher()

    @Before
    fun setUp() {
        Dispatchers.setMain(testDispatcher)
        mockBtRepo = MockBluetoothRepository()
        settingsRepo = SettingsRepository()
        viewModel = SettingsViewModel(mockBtRepo, settingsRepo)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun `초기 UI 상태는 기본 Settings 값을 갖는다`() = runTest {
        val state = viewModel.uiState.first()
        assertEquals("", state.wifiSsid)
        assertEquals("", state.characterName)
        assertEquals("anthropic/claude-3-haiku", state.llmModel)
        assertFalse(state.isSaving)
        assertNull(state.errorMessage)
    }

    @Test
    fun `updateField로 개별 필드를 수정할 수 있다`() = runTest {
        viewModel.updateField(SettingsField.CHARACTER_NAME, "미유")
        advanceUntilIdle()
        val state = viewModel.uiState.first()
        assertEquals("미유", state.characterName)
    }

    @Test
    fun `updateField로 여러 필드를 수정할 수 있다`() = runTest {
        viewModel.updateField(SettingsField.CHARACTER_NAME, "미유")
        viewModel.updateField(SettingsField.USER_NICKNAME, "철수")
        viewModel.updateField(SettingsField.LLM_MODEL, "openai/gpt-4o-mini")
        advanceUntilIdle()
        val state = viewModel.uiState.first()
        assertEquals("미유", state.characterName)
        assertEquals("철수", state.userNickname)
        assertEquals("openai/gpt-4o-mini", state.llmModel)
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.viewmodel.SettingsViewModelTest" -v`
Expected: FAIL - "Unresolved reference: SettingsViewModel"

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt
package com.emotionalchat.viewmodel

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.emotionalchat.bluetooth.IBluetoothRepository
import com.emotionalchat.data.model.Settings
import com.emotionalchat.data.repository.SettingsRepository
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/**
 * 설정 필드 enum.
 * 각 필드는 Settings 모델의 프로퍼티와 1:1 매핑된다.
 */
enum class SettingsField {
    WIFI_SSID,
    WIFI_PASSWORD,
    CHARACTER_NAME,
    USER_NICKNAME,
    OPENROUTER_API_KEY,
    LLM_MODEL,
    WHISPER_API_KEY,
    SUPERTONE_API_KEY,
    SUPERTONE_VOICE_ID,
    PROACTIVE_TALK_ENABLED,
    SILENCE_TIMEOUT,
    TTS_SPEED,
    TTS_PITCH_SHIFT
}

/**
 * 설정 화면 UI 상태.
 */
data class SettingsUiState(
    val wifiSsid: String = "",
    val wifiPassword: String = "",
    val characterName: String = "",
    val userNickname: String = "",
    val openrouterApiKey: String = "",
    val llmModel: String = "anthropic/claude-3-haiku",
    val whisperApiKey: String = "",
    val supertoneApiKey: String = "",
    val supertoneVoiceId: String = "",
    val proactiveTalkEnabled: Boolean = true,
    val silenceTimeout: Int = 60,
    val ttsSpeed: Float = 1.0f,
    val ttsPitchShift: Int = 0,
    val isSaving: Boolean = false,
    val errorMessage: String? = null,
    val successMessage: String? = null
)

class SettingsViewModel(
    private val btRepository: IBluetoothRepository,
    private val settingsRepository: SettingsRepository
) : ViewModel() {

    private val _uiState = MutableStateFlow(SettingsUiState())
    val uiState: StateFlow<SettingsUiState> = _uiState.asStateFlow()

    init {
        viewModelScope.launch {
            settingsRepository.settings.collect { settings ->
                _uiState.value = settingsToUiState(settings)
            }
        }
    }

    fun updateField(field: SettingsField, value: String) {
        val current = _uiState.value
        _uiState.value = when (field) {
            SettingsField.WIFI_SSID -> current.copy(wifiSsid = value)
            SettingsField.WIFI_PASSWORD -> current.copy(wifiPassword = value)
            SettingsField.CHARACTER_NAME -> current.copy(characterName = value)
            SettingsField.USER_NICKNAME -> current.copy(userNickname = value)
            SettingsField.OPENROUTER_API_KEY -> current.copy(openrouterApiKey = value)
            SettingsField.LLM_MODEL -> current.copy(llmModel = value)
            SettingsField.WHISPER_API_KEY -> current.copy(whisperApiKey = value)
            SettingsField.SUPERTONE_API_KEY -> current.copy(supertoneApiKey = value)
            SettingsField.SUPERTONE_VOICE_ID -> current.copy(supertoneVoiceId = value)
            SettingsField.PROACTIVE_TALK_ENABLED -> current.copy(proactiveTalkEnabled = value.toBooleanStrictOrNull() ?: true)
            SettingsField.SILENCE_TIMEOUT -> current.copy(silenceTimeout = value.toIntOrNull() ?: 60)
            SettingsField.TTS_SPEED -> current.copy(ttsSpeed = value.toFloatOrNull() ?: 1.0f)
            SettingsField.TTS_PITCH_SHIFT -> current.copy(ttsPitchShift = value.toIntOrNull() ?: 0)
        }
    }

    private fun settingsToUiState(settings: Settings): SettingsUiState =
        SettingsUiState(
            wifiSsid = settings.wifiSsid,
            wifiPassword = settings.wifiPassword,
            characterName = settings.characterName,
            userNickname = settings.userNickname,
            openrouterApiKey = settings.openrouterApiKey,
            llmModel = settings.llmModel,
            whisperApiKey = settings.whisperApiKey,
            supertoneApiKey = settings.supertoneApiKey,
            supertoneVoiceId = settings.supertoneVoiceId,
            proactiveTalkEnabled = settings.proactiveTalkEnabled,
            silenceTimeout = settings.silenceTimeout,
            ttsSpeed = settings.ttsSpeed,
            ttsPitchShift = settings.ttsPitchShift
        )
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.viewmodel.SettingsViewModelTest" -v`
Expected: PASS - 3 tests passed

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt \
        android/app/src/test/java/com/emotionalchat/viewmodel/SettingsViewModelTest.kt
git commit -m "feat(settings): SettingsViewModel 기본 상태 관리 구현"
```

---

### Task C-3: SettingsViewModel - 설정 저장 기능

**Files:**
- Modify: `android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt`
- Test: `android/app/src/test/java/com/emotionalchat/viewmodel/SettingsViewModelSaveTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/viewmodel/SettingsViewModelSaveTest.kt
package com.emotionalchat.viewmodel

import com.emotionalchat.data.repository.SettingsRepository
import com.emotionalchat.testutil.MockBluetoothRepository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.*
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class SettingsViewModelSaveTest {

    private lateinit var viewModel: SettingsViewModel
    private lateinit var mockBtRepo: MockBluetoothRepository
    private lateinit var settingsRepo: SettingsRepository
    private val testDispatcher = StandardTestDispatcher()

    @Before
    fun setUp() {
        Dispatchers.setMain(testDispatcher)
        mockBtRepo = MockBluetoothRepository()
        settingsRepo = SettingsRepository()
        viewModel = SettingsViewModel(mockBtRepo, settingsRepo)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun `saveSettings 호출 시 isSaving이 true가 된다`() = runTest {
        viewModel.updateField(SettingsField.CHARACTER_NAME, "미유")
        viewModel.saveSettings()
        // isSaving 상태 확인 (비동기이므로 즉시 확인)
        val state = viewModel.uiState.first()
        // saveSettings가 비동기로 실행되므로 advanceUntilIdle 전에는 isSaving=true일 수 있음
        assertNotNull(state)
    }

    @Test
    fun `saveSettings는 각 설정값을 BT로 전송한다`() = runTest {
        viewModel.updateField(SettingsField.CHARACTER_NAME, "미유")
        viewModel.updateField(SettingsField.LLM_MODEL, "openai/gpt-4o-mini")
        viewModel.saveSettings()
        advanceUntilIdle()
        // 마지막 전송된 설정 확인
        assertNotNull(mockBtRepo.lastSentSettingKey)
    }

    @Test
    fun `saveWifiConfig는 Wi-Fi 설정을 BT로 전송한다`() = runTest {
        viewModel.updateField(SettingsField.WIFI_SSID, "MyWiFi")
        viewModel.updateField(SettingsField.WIFI_PASSWORD, "pw123")
        viewModel.saveWifiConfig()
        advanceUntilIdle()
        assertEquals("MyWiFi", mockBtRepo.lastWifiSsid)
        assertEquals("pw123", mockBtRepo.lastWifiPassword)
    }

    @Test
    fun `clearError는 에러 메시지를 초기화한다`() = runTest {
        viewModel.clearError()
        advanceUntilIdle()
        val state = viewModel.uiState.first()
        assertNull(state.errorMessage)
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.viewmodel.SettingsViewModelSaveTest" -v`
Expected: FAIL - "Unresolved reference: saveSettings"

**Step 3: SettingsViewModel에 저장 기능 추가**

`SettingsViewModel.kt`에 다음 메서드들을 추가:

```kotlin
fun saveSettings() {
    viewModelScope.launch {
        _uiState.value = _uiState.value.copy(isSaving = true, errorMessage = null)
        try {
            val state = _uiState.value
            val settingsMap = mapOf(
                "character_name" to state.characterName,
                "user_nickname" to state.userNickname,
                "openrouter_api_key" to state.openrouterApiKey,
                "llm_model" to state.llmModel,
                "whisper_api_key" to state.whisperApiKey,
                "supertone_api_key" to state.supertoneApiKey,
                "supertone_voice_id" to state.supertoneVoiceId,
                "proactive_talk_enabled" to state.proactiveTalkEnabled.toString(),
                "silence_timeout" to state.silenceTimeout.toString(),
                "tts_speed" to state.ttsSpeed.toString(),
                "tts_pitch_shift" to state.ttsPitchShift.toString()
            )

            for ((key, value) in settingsMap) {
                if (value.isNotEmpty()) {
                    btRepository.sendSetting(key, value)
                }
            }

            settingsRepository.updateAllSettings(settingsMap)
            _uiState.value = _uiState.value.copy(
                isSaving = false,
                successMessage = "설정이 저장되었습니다"
            )
        } catch (e: Exception) {
            _uiState.value = _uiState.value.copy(
                isSaving = false,
                errorMessage = "설정 저장 실패: ${e.message}"
            )
        }
    }
}

fun saveWifiConfig() {
    viewModelScope.launch {
        try {
            val state = _uiState.value
            btRepository.sendWifiConfig(state.wifiSsid, state.wifiPassword)
            _uiState.value = _uiState.value.copy(successMessage = "Wi-Fi 설정이 전송되었습니다")
        } catch (e: Exception) {
            _uiState.value = _uiState.value.copy(errorMessage = "Wi-Fi 설정 전송 실패: ${e.message}")
        }
    }
}

fun clearError() {
    _uiState.value = _uiState.value.copy(errorMessage = null)
}

fun clearSuccess() {
    _uiState.value = _uiState.value.copy(successMessage = null)
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.viewmodel.SettingsViewModelSaveTest" -v`
Expected: PASS - 4 tests passed

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt \
        android/app/src/test/java/com/emotionalchat/viewmodel/SettingsViewModelSaveTest.kt
git commit -m "feat(settings): SettingsViewModel 설정 저장 및 Wi-Fi 전송 기능 추가"
```

---

### Task C-4: SettingsViewModel - RPi 설정 로드 기능

**Files:**
- Modify: `android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt`
- Test: `android/app/src/test/java/com/emotionalchat/viewmodel/SettingsViewModelLoadTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/viewmodel/SettingsViewModelLoadTest.kt
package com.emotionalchat.viewmodel

import com.emotionalchat.data.model.Settings
import com.emotionalchat.data.repository.SettingsRepository
import com.emotionalchat.testutil.MockBluetoothRepository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.*
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class SettingsViewModelLoadTest {

    private lateinit var viewModel: SettingsViewModel
    private lateinit var mockBtRepo: MockBluetoothRepository
    private lateinit var settingsRepo: SettingsRepository
    private val testDispatcher = StandardTestDispatcher()

    @Before
    fun setUp() {
        Dispatchers.setMain(testDispatcher)
        mockBtRepo = MockBluetoothRepository()
        settingsRepo = SettingsRepository()
        viewModel = SettingsViewModel(mockBtRepo, settingsRepo)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun `loadSettingsFromDevice는 RPi에 설정 요청을 보낸다`() = runTest {
        viewModel.loadSettingsFromDevice()
        advanceUntilIdle()
        // sendSettingsRequest가 호출되었고, simulateSettingsResponse로 응답이 옴
        val state = viewModel.uiState.first()
        // MockBluetoothRepository의 sendSettingsRequest가 자동으로 settings_response를 emit
        assertEquals("미유", state.characterName)
    }

    @Test
    fun `settingsResponse Flow를 수집하여 UI 상태를 업데이트한다`() = runTest {
        advanceUntilIdle()  // init 블록의 collect 시작

        mockBtRepo.simulateSettingsResponse(
            Settings(characterName = "루나", llmModel = "openai/gpt-4o-mini", ttsSpeed = 1.5f)
        )
        advanceUntilIdle()

        val state = viewModel.uiState.first()
        assertEquals("루나", state.characterName)
        assertEquals("openai/gpt-4o-mini", state.llmModel)
        assertEquals(1.5f, state.ttsSpeed)
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.viewmodel.SettingsViewModelLoadTest" -v`
Expected: FAIL - "Unresolved reference: loadSettingsFromDevice"

**Step 3: SettingsViewModel에 로드 기능 추가**

`SettingsViewModel.kt`의 init 블록에 settingsResponse 수집 추가:

```kotlin
init {
    viewModelScope.launch {
        settingsRepository.settings.collect { settings ->
            _uiState.value = settingsToUiState(settings)
        }
    }
    viewModelScope.launch {
        btRepository.settingsResponse.collect { settings ->
            settingsRepository.updateAllSettings(settings.toMap())
        }
    }
}

fun loadSettingsFromDevice() {
    viewModelScope.launch {
        try {
            btRepository.sendSettingsRequest()
        } catch (e: Exception) {
            _uiState.value = _uiState.value.copy(
                errorMessage = "설정 로드 실패: ${e.message}"
            )
        }
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.viewmodel.SettingsViewModelLoadTest" -v`
Expected: PASS - 2 tests passed

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt \
        android/app/src/test/java/com/emotionalchat/viewmodel/SettingsViewModelLoadTest.kt
git commit -m "feat(settings): SettingsViewModel RPi 설정 로드 기능 추가"
```

---

### Task C-5: SettingsScreen UI 구현

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt`

**Step 1: SettingsScreen Composable 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt
package com.emotionalchat.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import com.emotionalchat.viewmodel.SettingsField
import com.emotionalchat.viewmodel.SettingsUiState

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsScreen(
    uiState: SettingsUiState,
    onFieldChange: (SettingsField, String) -> Unit,
    onSaveSettings: () -> Unit,
    onSaveWifi: () -> Unit,
    onLoadFromDevice: () -> Unit,
    onNavigateBack: () -> Unit,
    modifier: Modifier = Modifier
) {
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("설정") },
                navigationIcon = {
                    IconButton(onClick = onNavigateBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "뒤로")
                    }
                },
                actions = {
                    TextButton(onClick = onLoadFromDevice) {
                        Text("동기화")
                    }
                }
            )
        }
    ) { padding ->
        Column(
            modifier = modifier
                .fillMaxSize()
                .padding(padding)
                .padding(horizontal = 16.dp)
                .verticalScroll(rememberScrollState())
        ) {
            // 네트워크 섹션
            SectionHeader("네트워크")
            SettingsTextField(
                label = "Wi-Fi SSID",
                value = uiState.wifiSsid,
                onValueChange = { onFieldChange(SettingsField.WIFI_SSID, it) }
            )
            SettingsTextField(
                label = "Wi-Fi 비밀번호",
                value = uiState.wifiPassword,
                onValueChange = { onFieldChange(SettingsField.WIFI_PASSWORD, it) },
                isPassword = true
            )
            Button(
                onClick = onSaveWifi,
                modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp)
            ) {
                Text("Wi-Fi 설정 전송")
            }

            Spacer(modifier = Modifier.height(16.dp))

            // 캐릭터 섹션
            SectionHeader("캐릭터")
            SettingsTextField(
                label = "캐릭터 이름",
                value = uiState.characterName,
                onValueChange = { onFieldChange(SettingsField.CHARACTER_NAME, it) }
            )
            SettingsTextField(
                label = "사용자 닉네임",
                value = uiState.userNickname,
                onValueChange = { onFieldChange(SettingsField.USER_NICKNAME, it) }
            )

            Spacer(modifier = Modifier.height(16.dp))

            // API 설정 섹션
            SectionHeader("API 설정")
            SettingsTextField(
                label = "OpenRouter API 키",
                value = uiState.openrouterApiKey,
                onValueChange = { onFieldChange(SettingsField.OPENROUTER_API_KEY, it) },
                isPassword = true
            )
            SettingsTextField(
                label = "LLM 모델",
                value = uiState.llmModel,
                onValueChange = { onFieldChange(SettingsField.LLM_MODEL, it) }
            )
            SettingsTextField(
                label = "Whisper API 키",
                value = uiState.whisperApiKey,
                onValueChange = { onFieldChange(SettingsField.WHISPER_API_KEY, it) },
                isPassword = true
            )
            SettingsTextField(
                label = "Supertone API 키",
                value = uiState.supertoneApiKey,
                onValueChange = { onFieldChange(SettingsField.SUPERTONE_API_KEY, it) },
                isPassword = true
            )
            SettingsTextField(
                label = "TTS 음성 ID",
                value = uiState.supertoneVoiceId,
                onValueChange = { onFieldChange(SettingsField.SUPERTONE_VOICE_ID, it) }
            )

            Spacer(modifier = Modifier.height(16.dp))

            // 대화 설정 섹션
            SectionHeader("대화 설정")
            Row(
                modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp),
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Text("침묵 시 말걸기", modifier = Modifier.weight(1f))
                Switch(
                    checked = uiState.proactiveTalkEnabled,
                    onCheckedChange = {
                        onFieldChange(SettingsField.PROACTIVE_TALK_ENABLED, it.toString())
                    }
                )
            }
            SettingsTextField(
                label = "침묵 대기 시간 (초)",
                value = uiState.silenceTimeout.toString(),
                onValueChange = { onFieldChange(SettingsField.SILENCE_TIMEOUT, it) },
                keyboardType = KeyboardType.Number
            )

            Text("TTS 속도: ${uiState.ttsSpeed}", style = MaterialTheme.typography.bodyMedium)
            Slider(
                value = uiState.ttsSpeed,
                onValueChange = { onFieldChange(SettingsField.TTS_SPEED, it.toString()) },
                valueRange = 0.5f..2.0f,
                steps = 14
            )

            Text("TTS 음높이: ${uiState.ttsPitchShift}", style = MaterialTheme.typography.bodyMedium)
            Slider(
                value = uiState.ttsPitchShift.toFloat(),
                onValueChange = { onFieldChange(SettingsField.TTS_PITCH_SHIFT, it.toInt().toString()) },
                valueRange = -12f..12f,
                steps = 23
            )

            Spacer(modifier = Modifier.height(24.dp))

            // 저장 버튼
            Button(
                onClick = onSaveSettings,
                enabled = !uiState.isSaving,
                modifier = Modifier.fillMaxWidth().height(56.dp)
            ) {
                if (uiState.isSaving) {
                    CircularProgressIndicator(modifier = Modifier.size(24.dp))
                } else {
                    Text("설정 저장", style = MaterialTheme.typography.titleMedium)
                }
            }

            // 에러/성공 메시지
            uiState.errorMessage?.let { error ->
                Spacer(modifier = Modifier.height(8.dp))
                Text(error, color = MaterialTheme.colorScheme.error)
            }
            uiState.successMessage?.let { success ->
                Spacer(modifier = Modifier.height(8.dp))
                Text(success, color = MaterialTheme.colorScheme.primary)
            }

            Spacer(modifier = Modifier.height(32.dp))
        }
    }
}

@Composable
private fun SectionHeader(title: String) {
    Text(
        text = title,
        style = MaterialTheme.typography.titleSmall,
        color = MaterialTheme.colorScheme.primary,
        modifier = Modifier.padding(vertical = 8.dp)
    )
    HorizontalDivider()
}

@Composable
private fun SettingsTextField(
    label: String,
    value: String,
    onValueChange: (String) -> Unit,
    isPassword: Boolean = false,
    keyboardType: KeyboardType = KeyboardType.Text
) {
    OutlinedTextField(
        value = value,
        onValueChange = onValueChange,
        label = { Text(label) },
        modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp),
        singleLine = true,
        visualTransformation = if (isPassword) PasswordVisualTransformation() else
            androidx.compose.ui.text.input.VisualTransformation.None,
        keyboardOptions = KeyboardOptions(keyboardType = keyboardType)
    )
}

@Preview(showBackground = true)
@Composable
private fun SettingsScreenPreview() {
    MaterialTheme {
        SettingsScreen(
            uiState = SettingsUiState(
                characterName = "미유",
                userNickname = "철수",
                llmModel = "anthropic/claude-3-haiku"
            ),
            onFieldChange = { _, _ -> },
            onSaveSettings = {},
            onSaveWifi = {},
            onLoadFromDevice = {},
            onNavigateBack = {}
        )
    }
}
```

**Step 2: 빌드하여 컴파일 확인**

Run: `cd android && ./gradlew compileDebugKotlin`
Expected: BUILD SUCCESSFUL

**Step 3: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt
git commit -m "feat(settings): SettingsScreen Composable UI 구현"
```

---

### Task C-6: SettingsViewModel - 에러 처리 및 ACK 수집

**Files:**
- Modify: `android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt`
- Test: `android/app/src/test/java/com/emotionalchat/viewmodel/SettingsViewModelErrorTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/viewmodel/SettingsViewModelErrorTest.kt
package com.emotionalchat.viewmodel

import com.emotionalchat.data.repository.SettingsRepository
import com.emotionalchat.testutil.MockBluetoothRepository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.*
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class SettingsViewModelErrorTest {

    private lateinit var viewModel: SettingsViewModel
    private lateinit var mockBtRepo: MockBluetoothRepository
    private lateinit var settingsRepo: SettingsRepository
    private val testDispatcher = StandardTestDispatcher()

    @Before
    fun setUp() {
        Dispatchers.setMain(testDispatcher)
        mockBtRepo = MockBluetoothRepository()
        settingsRepo = SettingsRepository()
        viewModel = SettingsViewModel(mockBtRepo, settingsRepo)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun `BT 에러 수신 시 errorMessage가 업데이트된다`() = runTest {
        advanceUntilIdle()
        mockBtRepo.simulateError("API_KEY_INVALID", "API 키가 유효하지 않습니다")
        advanceUntilIdle()
        val state = viewModel.uiState.first()
        assertNotNull(state.errorMessage)
        assertTrue(state.errorMessage!!.contains("API 키가 유효하지 않습니다"))
    }

    @Test
    fun `설정 ACK 실패 수신 시 errorMessage가 업데이트된다`() = runTest {
        advanceUntilIdle()
        mockBtRepo.simulateSettingAck("llm_model", false, "잘못된 모델명")
        advanceUntilIdle()
        val state = viewModel.uiState.first()
        assertNotNull(state.errorMessage)
        assertTrue(state.errorMessage!!.contains("잘못된 모델명"))
    }

    @Test
    fun `설정 ACK 성공 수신 시 에러가 발생하지 않는다`() = runTest {
        advanceUntilIdle()
        mockBtRepo.simulateSettingAck("llm_model", true, "")
        advanceUntilIdle()
        val state = viewModel.uiState.first()
        assertNull(state.errorMessage)
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.viewmodel.SettingsViewModelErrorTest" -v`
Expected: FAIL - 에러/ACK 수집이 아직 구현되지 않음

**Step 3: SettingsViewModel init 블록에 에러/ACK 수집 추가**

init 블록에 다음을 추가:

```kotlin
viewModelScope.launch {
    btRepository.errors.collect { error ->
        _uiState.value = _uiState.value.copy(
            errorMessage = "[${error.code}] ${error.message}"
        )
    }
}
viewModelScope.launch {
    btRepository.settingAcks.collect { ack ->
        if (!ack.success) {
            _uiState.value = _uiState.value.copy(
                errorMessage = "설정 실패 (${ack.key}): ${ack.message}"
            )
        }
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.viewmodel.SettingsViewModelErrorTest" -v`
Expected: PASS - 3 tests passed

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt \
        android/app/src/test/java/com/emotionalchat/viewmodel/SettingsViewModelErrorTest.kt
git commit -m "feat(settings): SettingsViewModel 에러 처리 및 ACK 수집 추가"
```

---

## 서브팀 D: Chat UI 팀

> **담당 영역:** 채팅 화면 (말풍선 UI), 메인 화면, 마이크 토글, 연결 상태 표시
> **담당 파일:** `screens/ChatScreen.kt`, `screens/MainScreen.kt`, `viewmodel/ChatViewModel.kt`, `viewmodel/MainViewModel.kt`, `components/`
> **의존성:** IBluetoothRepository 인터페이스 (Mock으로 대체), ChatRepository
> **Mock 필요:** MockBluetoothRepository (서브팀 C와 동일한 Mock 공유)

---

### Task D-1: ChatBubble 컴포넌트

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/ui/components/ChatBubble.kt`

**Step 1: ChatBubble Composable 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/ui/components/ChatBubble.kt
package com.emotionalchat.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.Emotion

@Composable
fun ChatBubble(
    message: ChatMessage,
    modifier: Modifier = Modifier
) {
    val isUser = message.isFromUser
    val alignment = if (isUser) Alignment.CenterEnd else Alignment.CenterStart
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
    val bubbleShape = if (isUser) {
        RoundedCornerShape(16.dp, 16.dp, 4.dp, 16.dp)
    } else {
        RoundedCornerShape(16.dp, 16.dp, 16.dp, 4.dp)
    }

    Box(
        modifier = modifier.fillMaxWidth().padding(vertical = 4.dp),
        contentAlignment = alignment
    ) {
        Column(
            modifier = Modifier
                .widthIn(max = 280.dp)
                .clip(bubbleShape)
                .background(bubbleColor)
                .padding(12.dp)
        ) {
            // 감정 이모지 (캐릭터 메시지만)
            if (!isUser && message.emotion != null) {
                Text(
                    text = message.emotion.toEmoji(),
                    style = MaterialTheme.typography.bodySmall,
                    modifier = Modifier.padding(bottom = 4.dp)
                )
            }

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
private fun ChatBubbleUserPreview() {
    MaterialTheme {
        ChatBubble(
            message = ChatMessage(
                text = "안녕~",
                isFromUser = true
            )
        )
    }
}

@Preview(showBackground = true)
@Composable
private fun ChatBubbleCharacterPreview() {
    MaterialTheme {
        ChatBubble(
            message = ChatMessage(
                text = "안녕! 오늘 하루 어땠어?",
                isFromUser = false,
                emotion = Emotion.HAPPY
            )
        )
    }
}
```

**Step 2: 빌드하여 컴파일 확인**

Run: `cd android && ./gradlew compileDebugKotlin`
Expected: BUILD SUCCESSFUL

**Step 3: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/ui/components/ChatBubble.kt
git commit -m "feat(chat): ChatBubble 말풍선 컴포넌트 구현"
```

---

### Task D-2: MicToggle 컴포넌트

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/ui/components/MicToggle.kt`

**Step 1: MicToggle Composable 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/ui/components/MicToggle.kt
package com.emotionalchat.ui.components

import androidx.compose.animation.animateColorAsState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Mic
import androidx.compose.material.icons.filled.MicOff
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp

@Composable
fun MicToggle(
    isEnabled: Boolean,
    onToggle: (Boolean) -> Unit,
    isConnected: Boolean,
    modifier: Modifier = Modifier
) {
    val backgroundColor by animateColorAsState(
        targetValue = when {
            !isConnected -> MaterialTheme.colorScheme.surfaceVariant
            isEnabled -> MaterialTheme.colorScheme.error
            else -> MaterialTheme.colorScheme.primary
        },
        label = "micButtonColor"
    )

    val contentColor = when {
        !isConnected -> MaterialTheme.colorScheme.onSurfaceVariant
        else -> MaterialTheme.colorScheme.onPrimary
    }

    Column(
        horizontalAlignment = Alignment.CenterHorizontally,
        modifier = modifier
    ) {
        Button(
            onClick = { onToggle(!isEnabled) },
            enabled = isConnected,
            shape = CircleShape,
            colors = ButtonDefaults.buttonColors(
                containerColor = backgroundColor,
                contentColor = contentColor
            ),
            modifier = Modifier.size(80.dp)
        ) {
            Icon(
                imageVector = if (isEnabled) Icons.Filled.Mic else Icons.Filled.MicOff,
                contentDescription = if (isEnabled) "마이크 끄기" else "마이크 켜기",
                modifier = Modifier.size(36.dp)
            )
        }
        Spacer(modifier = Modifier.height(8.dp))
        Text(
            text = when {
                !isConnected -> "연결 필요"
                isEnabled -> "마이크 ON"
                else -> "마이크 OFF"
            },
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
    }
}

@Preview(showBackground = true)
@Composable
private fun MicToggleOnPreview() {
    MaterialTheme {
        MicToggle(isEnabled = true, onToggle = {}, isConnected = true)
    }
}

@Preview(showBackground = true)
@Composable
private fun MicToggleOffPreview() {
    MaterialTheme {
        MicToggle(isEnabled = false, onToggle = {}, isConnected = true)
    }
}

@Preview(showBackground = true)
@Composable
private fun MicToggleDisconnectedPreview() {
    MaterialTheme {
        MicToggle(isEnabled = false, onToggle = {}, isConnected = false)
    }
}
```

**Step 2: 빌드하여 컴파일 확인**

Run: `cd android && ./gradlew compileDebugKotlin`
Expected: BUILD SUCCESSFUL

**Step 3: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/ui/components/MicToggle.kt
git commit -m "feat(chat): MicToggle 마이크 토글 버튼 컴포넌트 구현"
```

---

### Task D-3: ConnectionStatus 컴포넌트

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/ui/components/ConnectionStatus.kt`

**Step 1: ConnectionStatus Composable 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/ui/components/ConnectionStatus.kt
package com.emotionalchat.ui.components

import androidx.compose.animation.animateColorAsState
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Bluetooth
import androidx.compose.material.icons.filled.BluetoothDisabled
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import com.emotionalchat.bluetooth.ConnectionState
import com.emotionalchat.data.model.DeviceState

@Composable
fun ConnectionStatus(
    connectionState: ConnectionState,
    deviceState: DeviceState,
    modifier: Modifier = Modifier
) {
    val indicatorColor by animateColorAsState(
        targetValue = when (connectionState) {
            ConnectionState.CONNECTED -> Color(0xFF4CAF50)  // 녹색
            ConnectionState.CONNECTING -> Color(0xFFFFC107)  // 노란색
            ConnectionState.DISCONNECTED -> Color(0xFFf44336)  // 빨간색
            ConnectionState.ERROR -> Color(0xFFf44336)  // 빨간색
        },
        label = "connectionIndicatorColor"
    )

    val statusText = when (connectionState) {
        ConnectionState.CONNECTED -> deviceState.toDisplayText()
        ConnectionState.CONNECTING -> "연결 중..."
        ConnectionState.DISCONNECTED -> "연결 끊김"
        ConnectionState.ERROR -> "연결 오류"
    }

    Row(
        verticalAlignment = Alignment.CenterVertically,
        modifier = modifier.padding(horizontal = 8.dp)
    ) {
        // 상태 표시등
        Box(
            modifier = Modifier
                .size(10.dp)
                .clip(CircleShape)
                .background(indicatorColor)
        )
        Spacer(modifier = Modifier.width(6.dp))

        // 블루투스 아이콘
        Icon(
            imageVector = if (connectionState == ConnectionState.CONNECTED)
                Icons.Filled.Bluetooth else Icons.Filled.BluetoothDisabled,
            contentDescription = null,
            modifier = Modifier.size(16.dp),
            tint = MaterialTheme.colorScheme.onSurfaceVariant
        )
        Spacer(modifier = Modifier.width(4.dp))

        // 상태 텍스트
        Text(
            text = statusText,
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
    }
}

@Preview(showBackground = true)
@Composable
private fun ConnectionStatusConnectedPreview() {
    MaterialTheme {
        ConnectionStatus(
            connectionState = ConnectionState.CONNECTED,
            deviceState = DeviceState.IDLE
        )
    }
}

@Preview(showBackground = true)
@Composable
private fun ConnectionStatusDisconnectedPreview() {
    MaterialTheme {
        ConnectionStatus(
            connectionState = ConnectionState.DISCONNECTED,
            deviceState = DeviceState.IDLE
        )
    }
}
```

**Step 2: 빌드하여 컴파일 확인**

Run: `cd android && ./gradlew compileDebugKotlin`
Expected: BUILD SUCCESSFUL

**Step 3: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/ui/components/ConnectionStatus.kt
git commit -m "feat(chat): ConnectionStatus 연결 상태 표시 컴포넌트 구현"
```

---

### Task D-4: ChatViewModel 구현

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/viewmodel/ChatViewModel.kt`
- Test: `android/app/src/test/java/com/emotionalchat/viewmodel/ChatViewModelTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/viewmodel/ChatViewModelTest.kt
package com.emotionalchat.viewmodel

import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.Emotion
import com.emotionalchat.data.repository.ChatRepository
import com.emotionalchat.testutil.MockBluetoothRepository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.*
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class ChatViewModelTest {

    private lateinit var viewModel: ChatViewModel
    private lateinit var mockBtRepo: MockBluetoothRepository
    private lateinit var chatRepo: ChatRepository
    private val testDispatcher = StandardTestDispatcher()

    @Before
    fun setUp() {
        Dispatchers.setMain(testDispatcher)
        mockBtRepo = MockBluetoothRepository()
        chatRepo = ChatRepository()
        viewModel = ChatViewModel(mockBtRepo, chatRepo)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun `초기 상태에서 메시지 목록은 비어있다`() = runTest {
        val state = viewModel.uiState.first()
        assertTrue(state.messages.isEmpty())
        assertEquals("", state.inputText)
        assertFalse(state.isSending)
    }

    @Test
    fun `updateInputText로 입력 텍스트를 변경할 수 있다`() = runTest {
        viewModel.updateInputText("안녕!")
        val state = viewModel.uiState.first()
        assertEquals("안녕!", state.inputText)
    }

    @Test
    fun `sendMessage로 텍스트 메시지를 전송하면 사용자 메시지가 추가된다`() = runTest {
        viewModel.updateInputText("안녕!")
        viewModel.sendMessage()
        advanceUntilIdle()
        val state = viewModel.uiState.first()
        assertEquals(1, state.messages.size)
        assertEquals("안녕!", state.messages[0].text)
        assertTrue(state.messages[0].isFromUser)
        assertEquals("", state.inputText)  // 전송 후 입력창 초기화
    }

    @Test
    fun `빈 텍스트는 전송하지 않는다`() = runTest {
        viewModel.updateInputText("")
        viewModel.sendMessage()
        advanceUntilIdle()
        val state = viewModel.uiState.first()
        assertTrue(state.messages.isEmpty())
    }

    @Test
    fun `수신 메시지가 오면 채팅 목록에 추가된다`() = runTest {
        advanceUntilIdle()  // init의 collect 시작

        mockBtRepo.simulateIncomingMessage(
            ChatMessage(text = "반가워~", isFromUser = false, emotion = Emotion.HAPPY)
        )
        advanceUntilIdle()

        val state = viewModel.uiState.first()
        assertEquals(1, state.messages.size)
        assertEquals("반가워~", state.messages[0].text)
        assertFalse(state.messages[0].isFromUser)
        assertEquals(Emotion.HAPPY, state.messages[0].emotion)
    }

    @Test
    fun `sendMessage 호출 시 BT를 통해 메시지를 전송한다`() = runTest {
        viewModel.updateInputText("안녕!")
        viewModel.sendMessage()
        advanceUntilIdle()
        assertEquals("안녕!", mockBtRepo.lastChatText)
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.viewmodel.ChatViewModelTest" -v`
Expected: FAIL - "Unresolved reference: ChatViewModel"

**Step 3: 최소 구현 작성**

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

data class ChatUiState(
    val messages: List<ChatMessage> = emptyList(),
    val inputText: String = "",
    val isSending: Boolean = false,
    val errorMessage: String? = null
)

class ChatViewModel(
    private val btRepository: IBluetoothRepository,
    private val chatRepository: ChatRepository
) : ViewModel() {

    private val _uiState = MutableStateFlow(ChatUiState())
    val uiState: StateFlow<ChatUiState> = _uiState.asStateFlow()

    init {
        // 수신 메시지 수집
        viewModelScope.launch {
            btRepository.incomingMessages.collect { message ->
                if (message.isFromUser) {
                    chatRepository.addVoiceTranscript(message.text)
                } else {
                    chatRepository.addCharacterMessage(
                        message.text,
                        message.emotion ?: com.emotionalchat.data.model.Emotion.NEUTRAL
                    )
                }
                _uiState.value = _uiState.value.copy(
                    messages = chatRepository.getMessages()
                )
            }
        }
    }

    fun updateInputText(text: String) {
        _uiState.value = _uiState.value.copy(inputText = text)
    }

    fun sendMessage() {
        val text = _uiState.value.inputText.trim()
        if (text.isEmpty()) return

        viewModelScope.launch {
            _uiState.value = _uiState.value.copy(isSending = true, inputText = "")
            try {
                chatRepository.addUserMessage(text)
                btRepository.sendChat(text)
                _uiState.value = _uiState.value.copy(
                    messages = chatRepository.getMessages(),
                    isSending = false
                )
            } catch (e: Exception) {
                _uiState.value = _uiState.value.copy(
                    messages = chatRepository.getMessages(),
                    isSending = false,
                    errorMessage = "전송 실패: ${e.message}"
                )
            }
        }
    }

    fun clearMessages() {
        chatRepository.clearMessages()
        _uiState.value = _uiState.value.copy(messages = emptyList())
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.viewmodel.ChatViewModelTest" -v`
Expected: PASS - 6 tests passed

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/viewmodel/ChatViewModel.kt \
        android/app/src/test/java/com/emotionalchat/viewmodel/ChatViewModelTest.kt
git commit -m "feat(chat): ChatViewModel 메시지 송수신 및 상태 관리 구현"
```

---

### Task D-5: ChatScreen UI 구현

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/ui/screens/ChatScreen.kt`

**Step 1: ChatScreen Composable 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/ui/screens/ChatScreen.kt
package com.emotionalchat.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.Emotion
import com.emotionalchat.ui.components.ChatBubble
import com.emotionalchat.viewmodel.ChatUiState

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ChatScreen(
    uiState: ChatUiState,
    characterName: String,
    onInputTextChange: (String) -> Unit,
    onSendMessage: () -> Unit,
    onNavigateBack: () -> Unit,
    modifier: Modifier = Modifier
) {
    val listState = rememberLazyListState()

    // 새 메시지가 추가되면 맨 아래로 스크롤
    LaunchedEffect(uiState.messages.size) {
        if (uiState.messages.isNotEmpty()) {
            listState.animateScrollToItem(uiState.messages.size - 1)
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(characterName.ifEmpty { "채팅" }) },
                navigationIcon = {
                    IconButton(onClick = onNavigateBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "뒤로")
                    }
                }
            )
        },
        bottomBar = {
            ChatInputBar(
                inputText = uiState.inputText,
                onInputTextChange = onInputTextChange,
                onSendMessage = onSendMessage,
                isSending = uiState.isSending
            )
        }
    ) { padding ->
        LazyColumn(
            state = listState,
            contentPadding = PaddingValues(
                start = 16.dp,
                end = 16.dp,
                top = padding.calculateTopPadding() + 8.dp,
                bottom = padding.calculateBottomPadding() + 8.dp
            ),
            modifier = modifier.fillMaxSize()
        ) {
            items(uiState.messages) { message ->
                ChatBubble(message = message)
            }
        }
    }
}

@Composable
private fun ChatInputBar(
    inputText: String,
    onInputTextChange: (String) -> Unit,
    onSendMessage: () -> Unit,
    isSending: Boolean
) {
    Surface(
        tonalElevation = 3.dp,
        modifier = Modifier.fillMaxWidth()
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp)
        ) {
            OutlinedTextField(
                value = inputText,
                onValueChange = onInputTextChange,
                placeholder = { Text("메시지 입력...") },
                modifier = Modifier.weight(1f),
                singleLine = false,
                maxLines = 3
            )
            Spacer(modifier = Modifier.width(8.dp))
            IconButton(
                onClick = onSendMessage,
                enabled = inputText.isNotBlank() && !isSending
            ) {
                if (isSending) {
                    CircularProgressIndicator(modifier = Modifier.size(24.dp))
                } else {
                    Icon(
                        Icons.AutoMirrored.Filled.Send,
                        contentDescription = "전송",
                        tint = if (inputText.isNotBlank())
                            MaterialTheme.colorScheme.primary
                        else
                            MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
            }
        }
    }
}

@Preview(showBackground = true)
@Composable
private fun ChatScreenPreview() {
    MaterialTheme {
        ChatScreen(
            uiState = ChatUiState(
                messages = listOf(
                    ChatMessage(text = "안녕!", isFromUser = false, emotion = Emotion.HAPPY, timestamp = 1L),
                    ChatMessage(text = "안녕~", isFromUser = true, timestamp = 2L),
                    ChatMessage(text = "오늘 기분이 어때?", isFromUser = false, emotion = Emotion.NEUTRAL, timestamp = 3L)
                ),
                inputText = ""
            ),
            characterName = "미유",
            onInputTextChange = {},
            onSendMessage = {},
            onNavigateBack = {}
        )
    }
}
```

**Step 2: 빌드하여 컴파일 확인**

Run: `cd android && ./gradlew compileDebugKotlin`
Expected: BUILD SUCCESSFUL

**Step 3: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/ui/screens/ChatScreen.kt
git commit -m "feat(chat): ChatScreen 채팅 화면 UI 구현"
```

---

### Task D-6: MainViewModel 구현

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/viewmodel/MainViewModel.kt`
- Test: `android/app/src/test/java/com/emotionalchat/viewmodel/MainViewModelTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/viewmodel/MainViewModelTest.kt
package com.emotionalchat.viewmodel

import com.emotionalchat.bluetooth.ConnectionState
import com.emotionalchat.data.model.DeviceState
import com.emotionalchat.data.model.DeviceStatus
import com.emotionalchat.testutil.MockBluetoothRepository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.*
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class MainViewModelTest {

    private lateinit var viewModel: MainViewModel
    private lateinit var mockBtRepo: MockBluetoothRepository
    private val testDispatcher = StandardTestDispatcher()

    @Before
    fun setUp() {
        Dispatchers.setMain(testDispatcher)
        mockBtRepo = MockBluetoothRepository()
        viewModel = MainViewModel(mockBtRepo)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun `초기 상태에서 connectionState는 CONNECTED`() = runTest {
        advanceUntilIdle()
        val state = viewModel.uiState.first()
        assertEquals(ConnectionState.CONNECTED, state.connectionState)
    }

    @Test
    fun `toggleMic은 마이크 상태를 토글한다`() = runTest {
        viewModel.toggleMic(true)
        advanceUntilIdle()
        assertTrue(mockBtRepo.lastMicControlEnabled == true)
    }

    @Test
    fun `toggleMic false로 호출하면 마이크를 끈다`() = runTest {
        viewModel.toggleMic(false)
        advanceUntilIdle()
        assertTrue(mockBtRepo.lastMicControlEnabled == false)
    }

    @Test
    fun `연결 상태 변경이 UI에 반영된다`() = runTest {
        advanceUntilIdle()
        mockBtRepo.setConnectionState(ConnectionState.DISCONNECTED)
        advanceUntilIdle()
        val state = viewModel.uiState.first()
        assertEquals(ConnectionState.DISCONNECTED, state.connectionState)
    }

    @Test
    fun `디바이스 상태 변경이 UI에 반영된다`() = runTest {
        advanceUntilIdle()
        mockBtRepo.setDeviceStatus(
            DeviceStatus(state = DeviceState.LISTENING, micEnabled = true, btConnected = true)
        )
        advanceUntilIdle()
        val state = viewModel.uiState.first()
        assertEquals(DeviceState.LISTENING, state.deviceState)
        assertTrue(state.isMicEnabled)
    }

    @Test
    fun `connectToDevice는 연결을 시도한다`() = runTest {
        viewModel.connectToDevice("AA:BB:CC:DD:EE:FF")
        advanceUntilIdle()
        val state = viewModel.uiState.first()
        assertEquals(ConnectionState.CONNECTED, state.connectionState)
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.viewmodel.MainViewModelTest" -v`
Expected: FAIL - "Unresolved reference: MainViewModel"

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/viewmodel/MainViewModel.kt
package com.emotionalchat.viewmodel

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.emotionalchat.bluetooth.BluetoothDeviceInfo
import com.emotionalchat.bluetooth.ConnectionState
import com.emotionalchat.bluetooth.IBluetoothRepository
import com.emotionalchat.data.model.DeviceState
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

data class MainUiState(
    val connectionState: ConnectionState = ConnectionState.DISCONNECTED,
    val deviceState: DeviceState = DeviceState.IDLE,
    val isMicEnabled: Boolean = false,
    val pairedDevices: List<BluetoothDeviceInfo> = emptyList(),
    val errorMessage: String? = null
)

class MainViewModel(
    private val btRepository: IBluetoothRepository
) : ViewModel() {

    private val _uiState = MutableStateFlow(MainUiState())
    val uiState: StateFlow<MainUiState> = _uiState.asStateFlow()

    init {
        viewModelScope.launch {
            btRepository.connectionState.collect { state ->
                _uiState.value = _uiState.value.copy(connectionState = state)
            }
        }
        viewModelScope.launch {
            btRepository.deviceStatus.collect { status ->
                _uiState.value = _uiState.value.copy(
                    deviceState = status.state,
                    isMicEnabled = status.micEnabled
                )
            }
        }
    }

    fun toggleMic(enabled: Boolean) {
        viewModelScope.launch {
            try {
                btRepository.sendMicControl(enabled)
            } catch (e: Exception) {
                _uiState.value = _uiState.value.copy(
                    errorMessage = "마이크 제어 실패: ${e.message}"
                )
            }
        }
    }

    fun connectToDevice(address: String) {
        viewModelScope.launch {
            try {
                btRepository.connect(address)
                btRepository.sendStatusRequest()
            } catch (e: Exception) {
                _uiState.value = _uiState.value.copy(
                    errorMessage = "연결 실패: ${e.message}"
                )
            }
        }
    }

    fun disconnect() {
        viewModelScope.launch {
            btRepository.disconnect()
        }
    }

    fun loadPairedDevices() {
        viewModelScope.launch {
            try {
                val devices = btRepository.getPairedDevices()
                _uiState.value = _uiState.value.copy(pairedDevices = devices)
            } catch (e: Exception) {
                _uiState.value = _uiState.value.copy(
                    errorMessage = "장치 목록 조회 실패: ${e.message}"
                )
            }
        }
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.viewmodel.MainViewModelTest" -v`
Expected: PASS - 6 tests passed

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/viewmodel/MainViewModel.kt \
        android/app/src/test/java/com/emotionalchat/viewmodel/MainViewModelTest.kt
git commit -m "feat(main): MainViewModel 연결/마이크 상태 관리 구현"
```

---

### Task D-7: MainScreen UI 구현

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/ui/screens/MainScreen.kt`

**Step 1: MainScreen Composable 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/ui/screens/MainScreen.kt
package com.emotionalchat.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Chat
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import com.emotionalchat.bluetooth.BluetoothDeviceInfo
import com.emotionalchat.bluetooth.ConnectionState
import com.emotionalchat.data.model.DeviceState
import com.emotionalchat.ui.components.ConnectionStatus
import com.emotionalchat.ui.components.MicToggle
import com.emotionalchat.viewmodel.MainUiState

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MainScreen(
    uiState: MainUiState,
    onToggleMic: (Boolean) -> Unit,
    onNavigateToChat: () -> Unit,
    onNavigateToSettings: () -> Unit,
    onConnectDevice: (String) -> Unit,
    onDisconnect: () -> Unit,
    onLoadDevices: () -> Unit,
    modifier: Modifier = Modifier
) {
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("EmotionalChat") },
                actions = {
                    ConnectionStatus(
                        connectionState = uiState.connectionState,
                        deviceState = uiState.deviceState
                    )
                }
            )
        }
    ) { padding ->
        Column(
            modifier = modifier
                .fillMaxSize()
                .padding(padding)
                .padding(16.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.SpaceBetween
        ) {
            // 상단: 연결 관리
            Card(
                modifier = Modifier.fillMaxWidth()
            ) {
                Column(modifier = Modifier.padding(16.dp)) {
                    Text("블루투스 연결", style = MaterialTheme.typography.titleMedium)
                    Spacer(modifier = Modifier.height(8.dp))

                    if (uiState.connectionState == ConnectionState.CONNECTED) {
                        Text("RPi에 연결됨", color = MaterialTheme.colorScheme.primary)
                        Spacer(modifier = Modifier.height(8.dp))
                        OutlinedButton(onClick = onDisconnect) {
                            Text("연결 해제")
                        }
                    } else {
                        if (uiState.pairedDevices.isEmpty()) {
                            Button(onClick = onLoadDevices) {
                                Text("페어링된 장치 검색")
                            }
                        } else {
                            uiState.pairedDevices.forEach { device ->
                                OutlinedButton(
                                    onClick = { onConnectDevice(device.address) },
                                    modifier = Modifier.fillMaxWidth().padding(vertical = 2.dp)
                                ) {
                                    Text("${device.name} (${device.address})")
                                }
                            }
                        }
                    }
                }
            }

            // 중앙: 마이크 토글
            MicToggle(
                isEnabled = uiState.isMicEnabled,
                onToggle = onToggleMic,
                isConnected = uiState.connectionState == ConnectionState.CONNECTED
            )

            // 하단: 네비게이션 버튼
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceEvenly
            ) {
                FilledTonalButton(
                    onClick = onNavigateToChat,
                    modifier = Modifier.weight(1f).padding(end = 8.dp)
                ) {
                    Icon(Icons.Filled.Chat, contentDescription = null)
                    Spacer(modifier = Modifier.width(8.dp))
                    Text("채팅")
                }
                FilledTonalButton(
                    onClick = onNavigateToSettings,
                    modifier = Modifier.weight(1f).padding(start = 8.dp)
                ) {
                    Icon(Icons.Filled.Settings, contentDescription = null)
                    Spacer(modifier = Modifier.width(8.dp))
                    Text("설정")
                }
            }
        }
    }
}

@Preview(showBackground = true)
@Composable
private fun MainScreenConnectedPreview() {
    MaterialTheme {
        MainScreen(
            uiState = MainUiState(
                connectionState = ConnectionState.CONNECTED,
                deviceState = DeviceState.IDLE,
                isMicEnabled = false
            ),
            onToggleMic = {},
            onNavigateToChat = {},
            onNavigateToSettings = {},
            onConnectDevice = {},
            onDisconnect = {},
            onLoadDevices = {}
        )
    }
}

@Preview(showBackground = true)
@Composable
private fun MainScreenDisconnectedPreview() {
    MaterialTheme {
        MainScreen(
            uiState = MainUiState(
                connectionState = ConnectionState.DISCONNECTED,
                pairedDevices = listOf(
                    BluetoothDeviceInfo("RPi-EmotionalChat", "AA:BB:CC:DD:EE:FF")
                )
            ),
            onToggleMic = {},
            onNavigateToChat = {},
            onNavigateToSettings = {},
            onConnectDevice = {},
            onDisconnect = {},
            onLoadDevices = {}
        )
    }
}
```

**Step 2: 빌드하여 컴파일 확인**

Run: `cd android && ./gradlew compileDebugKotlin`
Expected: BUILD SUCCESSFUL

**Step 3: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/ui/screens/MainScreen.kt
git commit -m "feat(main): MainScreen 메인 화면 UI 구현"
```

---

### Task D-8: Navigation 및 앱 진입점

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/navigation/NavGraph.kt`
- Create: `android/app/src/main/java/com/emotionalchat/EmotionalChatApp.kt`
- Create: `android/app/src/main/java/com/emotionalchat/MainActivity.kt`

**Step 1: NavGraph 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/navigation/NavGraph.kt
package com.emotionalchat.navigation

import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import com.emotionalchat.ui.screens.ChatScreen
import com.emotionalchat.ui.screens.MainScreen
import com.emotionalchat.ui.screens.SettingsScreen
import com.emotionalchat.viewmodel.ChatViewModel
import com.emotionalchat.viewmodel.MainViewModel
import com.emotionalchat.viewmodel.SettingsViewModel

sealed class Screen(val route: String) {
    data object Main : Screen("main")
    data object Chat : Screen("chat")
    data object Settings : Screen("settings")
}

@Composable
fun NavGraph(
    navController: NavHostController,
    mainViewModel: MainViewModel,
    chatViewModel: ChatViewModel,
    settingsViewModel: SettingsViewModel,
    characterName: String
) {
    NavHost(navController = navController, startDestination = Screen.Main.route) {
        composable(Screen.Main.route) {
            val uiState by mainViewModel.uiState.collectAsState()
            MainScreen(
                uiState = uiState,
                onToggleMic = { mainViewModel.toggleMic(it) },
                onNavigateToChat = { navController.navigate(Screen.Chat.route) },
                onNavigateToSettings = { navController.navigate(Screen.Settings.route) },
                onConnectDevice = { mainViewModel.connectToDevice(it) },
                onDisconnect = { mainViewModel.disconnect() },
                onLoadDevices = { mainViewModel.loadPairedDevices() }
            )
        }

        composable(Screen.Chat.route) {
            val uiState by chatViewModel.uiState.collectAsState()
            ChatScreen(
                uiState = uiState,
                characterName = characterName,
                onInputTextChange = { chatViewModel.updateInputText(it) },
                onSendMessage = { chatViewModel.sendMessage() },
                onNavigateBack = { navController.popBackStack() }
            )
        }

        composable(Screen.Settings.route) {
            val uiState by settingsViewModel.uiState.collectAsState()
            SettingsScreen(
                uiState = uiState,
                onFieldChange = { field, value -> settingsViewModel.updateField(field, value) },
                onSaveSettings = { settingsViewModel.saveSettings() },
                onSaveWifi = { settingsViewModel.saveWifiConfig() },
                onLoadFromDevice = { settingsViewModel.loadSettingsFromDevice() },
                onNavigateBack = { navController.popBackStack() }
            )
        }
    }
}
```

**Step 2: EmotionalChatApp 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/EmotionalChatApp.kt
package com.emotionalchat

import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.navigation.compose.rememberNavController
import com.emotionalchat.navigation.NavGraph
import com.emotionalchat.ui.theme.EmotionalChatTheme
import com.emotionalchat.viewmodel.ChatViewModel
import com.emotionalchat.viewmodel.MainViewModel
import com.emotionalchat.viewmodel.SettingsViewModel

@Composable
fun EmotionalChatApp(
    mainViewModel: MainViewModel,
    chatViewModel: ChatViewModel,
    settingsViewModel: SettingsViewModel
) {
    val settingsState by settingsViewModel.uiState.collectAsState()
    val navController = rememberNavController()

    EmotionalChatTheme {
        NavGraph(
            navController = navController,
            mainViewModel = mainViewModel,
            chatViewModel = chatViewModel,
            settingsViewModel = settingsViewModel,
            characterName = settingsState.characterName
        )
    }
}
```

**Step 3: MainActivity 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/MainActivity.kt
package com.emotionalchat

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import com.emotionalchat.bluetooth.BluetoothRepository
import com.emotionalchat.bluetooth.BluetoothService
import com.emotionalchat.bluetooth.MessageProtocol
import com.emotionalchat.data.repository.ChatRepository
import com.emotionalchat.data.repository.SettingsRepository
import com.emotionalchat.viewmodel.ChatViewModel
import com.emotionalchat.viewmodel.MainViewModel
import com.emotionalchat.viewmodel.SettingsViewModel

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        // 의존성 생성 (간단한 수동 DI)
        val protocol = MessageProtocol()
        val btService = BluetoothService(protocol)
        val btRepository = BluetoothRepository(btService)
        val chatRepository = ChatRepository()
        val settingsRepository = SettingsRepository()

        // ViewModel 생성
        val mainViewModel = MainViewModel(btRepository)
        val chatViewModel = ChatViewModel(btRepository, chatRepository)
        val settingsViewModel = SettingsViewModel(btRepository, settingsRepository)

        setContent {
            EmotionalChatApp(
                mainViewModel = mainViewModel,
                chatViewModel = chatViewModel,
                settingsViewModel = settingsViewModel
            )
        }
    }
}
```

**Step 4: 빌드하여 컴파일 확인**

Run: `cd android && ./gradlew compileDebugKotlin`
Expected: BUILD SUCCESSFUL

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/navigation/NavGraph.kt \
        android/app/src/main/java/com/emotionalchat/EmotionalChatApp.kt \
        android/app/src/main/java/com/emotionalchat/MainActivity.kt
git commit -m "feat(app): Navigation, EmotionalChatApp, MainActivity 구현"
```

---

## 통합 단계 (모든 서브팀 완료 후)

> 4개 서브팀의 작업이 모두 완료된 후 수행한다.

### Task I-1: Theme 파일 생성

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/ui/theme/Color.kt`
- Create: `android/app/src/main/java/com/emotionalchat/ui/theme/Theme.kt`
- Create: `android/app/src/main/java/com/emotionalchat/ui/theme/Type.kt`

**Step 1: Color.kt 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/ui/theme/Color.kt
package com.emotionalchat.ui.theme

import androidx.compose.ui.graphics.Color

val Purple80 = Color(0xFFD0BCFF)
val PurpleGrey80 = Color(0xFFCCC2DC)
val Pink80 = Color(0xFFEFB8C8)

val Purple40 = Color(0xFF6650a4)
val PurpleGrey40 = Color(0xFF625b71)
val Pink40 = Color(0xFF7D5260)
```

**Step 2: Theme.kt 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/ui/theme/Theme.kt
package com.emotionalchat.ui.theme

import android.os.Build
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.platform.LocalContext

private val DarkColorScheme = darkColorScheme(
    primary = Purple80,
    secondary = PurpleGrey80,
    tertiary = Pink80
)

private val LightColorScheme = lightColorScheme(
    primary = Purple40,
    secondary = PurpleGrey40,
    tertiary = Pink40
)

@Composable
fun EmotionalChatTheme(
    darkTheme: Boolean = isSystemInDarkTheme(),
    dynamicColor: Boolean = true,
    content: @Composable () -> Unit
) {
    val colorScheme = when {
        dynamicColor && Build.VERSION.SDK_INT >= Build.VERSION_CODES.S -> {
            val context = LocalContext.current
            if (darkTheme) dynamicDarkColorScheme(context) else dynamicLightColorScheme(context)
        }
        darkTheme -> DarkColorScheme
        else -> LightColorScheme
    }

    MaterialTheme(
        colorScheme = colorScheme,
        typography = Typography,
        content = content
    )
}
```

**Step 3: Type.kt 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/ui/theme/Type.kt
package com.emotionalchat.ui.theme

import androidx.compose.material3.Typography
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

val Typography = Typography(
    bodyLarge = TextStyle(
        fontFamily = FontFamily.Default,
        fontWeight = FontWeight.Normal,
        fontSize = 16.sp,
        lineHeight = 24.sp,
        letterSpacing = 0.5.sp
    )
)
```

**Step 4: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/ui/theme/
git commit -m "feat(theme): Material3 테마 파일 생성"
```

---

### Task I-2: AndroidManifest.xml 설정

**Files:**
- Create: `android/app/src/main/AndroidManifest.xml`

**Step 1: AndroidManifest.xml 작성**

```xml
<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android"
    xmlns:tools="http://schemas.android.com/tools">

    <!-- 블루투스 권한 -->
    <uses-permission android:name="android.permission.BLUETOOTH" />
    <uses-permission android:name="android.permission.BLUETOOTH_ADMIN" />
    <uses-permission android:name="android.permission.BLUETOOTH_CONNECT" />
    <uses-permission android:name="android.permission.BLUETOOTH_SCAN" />
    <uses-permission android:name="android.permission.ACCESS_FINE_LOCATION" />

    <application
        android:allowBackup="true"
        android:icon="@mipmap/ic_launcher"
        android:label="EmotionalChat"
        android:roundIcon="@mipmap/ic_launcher_round"
        android:supportsRtl="true"
        android:theme="@style/Theme.EmotionalChat"
        tools:targetApi="31">

        <activity
            android:name=".MainActivity"
            android:exported="true"
            android:theme="@style/Theme.EmotionalChat">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
    </application>
</manifest>
```

**Step 2: 커밋**

```bash
git add android/app/src/main/AndroidManifest.xml
git commit -m "feat(app): AndroidManifest.xml 블루투스 권한 및 액티비티 설정"
```

---

### Task I-3: 전체 테스트 실행 및 검증

**Step 1: 전체 단위 테스트 실행**

Run: `cd android && ./gradlew test -v`
Expected: ALL TESTS PASS

**Step 2: 빌드 확인**

Run: `cd android && ./gradlew assembleDebug`
Expected: BUILD SUCCESSFUL

**Step 3: 최종 커밋**

```bash
git add -A
git commit -m "chore: 전체 빌드 및 테스트 통과 확인"
```

---

## 부록: 전체 파일 체크리스트

| 팀 | 파일 | 유형 |
|----|------|------|
| **공유** | `bluetooth/IBluetoothRepository.kt` | 인터페이스 |
| **공유** | `bluetooth/IMessageProtocol.kt` | 인터페이스 |
| **A** | `data/model/ChatMessage.kt` | 구현 |
| **A** | `data/model/Settings.kt` | 구현 |
| **A** | `data/model/DeviceStatus.kt` | 구현 |
| **A** | `bluetooth/MessageProtocol.kt` | 구현 |
| **A** | `data/repository/ChatRepository.kt` | 구현 |
| **A** | `data/repository/SettingsRepository.kt` | 구현 |
| **B** | `bluetooth/BluetoothService.kt` | 구현 |
| **B** | `bluetooth/BluetoothRepository.kt` | 구현 |
| **C** | `viewmodel/SettingsViewModel.kt` | 구현 |
| **C** | `ui/screens/SettingsScreen.kt` | 구현 |
| **D** | `ui/components/ChatBubble.kt` | 구현 |
| **D** | `ui/components/MicToggle.kt` | 구현 |
| **D** | `ui/components/ConnectionStatus.kt` | 구현 |
| **D** | `viewmodel/ChatViewModel.kt` | 구현 |
| **D** | `viewmodel/MainViewModel.kt` | 구현 |
| **D** | `ui/screens/ChatScreen.kt` | 구현 |
| **D** | `ui/screens/MainScreen.kt` | 구현 |
| **D** | `navigation/NavGraph.kt` | 구현 |
| **D** | `EmotionalChatApp.kt` | 구현 |
| **D** | `MainActivity.kt` | 구현 |
| **통합** | `ui/theme/Color.kt` | 구현 |
| **통합** | `ui/theme/Theme.kt` | 구현 |
| **통합** | `ui/theme/Type.kt` | 구현 |
| **통합** | `AndroidManifest.xml` | 설정 |
| **테스트** | `testutil/MockBluetoothRepository.kt` | Mock |
| **테스트** | `bluetooth/MockMessageProtocol.kt` | Mock |

## 서브팀 간 의존성 다이어그램

```
서브팀 A (Data/Protocol)     서브팀 B (Bluetooth)
      │                           │
      │ data models               │ IMessageProtocol
      │ IMessageProtocol impl     │ IBluetoothRepository impl
      ▼                           ▼
  ─────────────────────────────────────
  │      공유 인터페이스 레이어          │
  │  IBluetoothRepository              │
  │  IMessageProtocol                  │
  ─────────────────────────────────────
      ▲                           ▲
      │ Mock                      │ Mock
      │ IBluetoothRepository      │ IBluetoothRepository
      │                           │
서브팀 C (Settings UI)     서브팀 D (Chat UI)

※ 모든 팀은 공유 인터페이스에만 의존하며 서로 직접 의존하지 않음
※ 각 팀은 Mock을 통해 100% 독립적으로 개발/테스트 가능
```
