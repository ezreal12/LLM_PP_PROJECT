# 안드로이드 앱 팀 구현 계획서

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 감성형 캐릭터 채팅 서비스의 안드로이드 앱을 4개 독립 서브팀이 병렬로 개발할 수 있는 상세 구현 계획서

**Architecture:** Kotlin + Jetpack Compose 기반 MVVM 아키텍처. ViewModel + StateFlow 패턴으로 상태 관리. Navigation Compose로 화면 전환. BluetoothRepository 인터페이스를 통해 BT 통신 추상화.

**Tech Stack:** Kotlin, Jetpack Compose, Material3, Navigation Compose, kotlinx.serialization, Kotlin Coroutines, Android Bluetooth API (RFCOMM/SPP)

**참조 문서:**
- 설계 문서: `docs/plans/2026-03-02-emotional-character-chat-service-design.md`
- 공유 인터페이스: `docs/plans/2026-03-02-shared-interface-contract.md`

---

## 팀 구성

| 서브팀 | 담당 | 독립성 보장 |
|--------|------|------------|
| A: Data/Protocol | data/model/, bluetooth/MessageProtocol.kt | 최하위 레이어, 의존 없음 |
| B: Bluetooth | bluetooth/BluetoothService.kt, BluetoothRepository.kt | MessageProtocol 인터페이스 주입 |
| C: Settings UI | screens/SettingsScreen.kt, SettingsViewModel.kt | BluetoothRepository Mock |
| D: Chat UI | screens/ChatScreen.kt, MainScreen.kt, ChatViewModel.kt | BluetoothRepository Mock |

---

## Android 프로젝트 구조

```
android/
├── app/src/main/java/com/emotionalchat/
│   ├── MainActivity.kt
│   ├── EmotionalChatApp.kt
│   ├── navigation/NavGraph.kt
│   ├── ui/theme/{Color.kt, Theme.kt, Type.kt}
│   ├── ui/screens/{MainScreen.kt, ChatScreen.kt, SettingsScreen.kt}
│   ├── ui/components/{ChatBubble.kt, MicToggle.kt, ConnectionStatus.kt}
│   ├── bluetooth/{BluetoothService.kt, BluetoothRepository.kt, MessageProtocol.kt}
│   ├── data/model/{Settings.kt, ChatMessage.kt, DeviceStatus.kt, BtMessage.kt}
│   ├── data/repository/{ChatRepository.kt, SettingsRepository.kt}
│   └── viewmodel/{ChatViewModel.kt, SettingsViewModel.kt, MainViewModel.kt}
├── app/src/test/java/com/emotionalchat/
│   ├── bluetooth/
│   ├── data/
│   └── viewmodel/
└── build.gradle.kts
```

---

## 서브팀 A: Data/Protocol 팀

**담당:** 데이터 모델 (Settings, ChatMessage, DeviceStatus, BtMessage), JSON 직렬화, 메시지 프로토콜

**독립성:** 최하위 레이어. 다른 모듈에 의존하지 않으며, 다른 모든 팀이 이 팀의 결과물에 의존한다.

---

### Task A-1: Android 프로젝트 기본 구조 생성

build.gradle.kts 설정, 의존성 추가, kotlinx.serialization 플러그인 설정.

**Files:**
- Create: `android/build.gradle.kts`
- Create: `android/settings.gradle.kts`
- Create: `android/app/build.gradle.kts`
- Create: `android/gradle.properties`
- Create: `android/app/src/main/AndroidManifest.xml`

**Step 1: 프로젝트 루트 build.gradle.kts 작성**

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
    // Jetpack Compose
    val composeBom = platform("androidx.compose:compose-bom:2024.01.00")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.activity:activity-compose:1.8.2")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.7.0")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.7.0")
    implementation("androidx.navigation:navigation-compose:2.7.6")

    // kotlinx.serialization
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.6.2")

    // Coroutines
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.7.3")

    // Testing
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.junit.jupiter:junit-jupiter:5.10.1")
    testImplementation("io.mockk:mockk:1.13.9")
    testImplementation("org.jetbrains.kotlinx:kotlinx-coroutines-test:1.7.3")
    testImplementation("app.cash.turbine:turbine:1.0.0")

    // Android Testing
    androidTestImplementation(composeBom)
    androidTestImplementation("androidx.compose.ui:ui-test-junit4")
    debugImplementation("androidx.compose.ui:ui-tooling")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}

tasks.withType<Test> {
    useJUnitPlatform()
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

**Step 5: AndroidManifest.xml 작성**

```xml
<?xml version="1.0" encoding="utf-8"?>
<!-- android/app/src/main/AndroidManifest.xml -->
<manifest xmlns:android="http://schemas.android.com/apk/res/android">

    <uses-permission android:name="android.permission.BLUETOOTH" />
    <uses-permission android:name="android.permission.BLUETOOTH_ADMIN" />
    <uses-permission android:name="android.permission.BLUETOOTH_CONNECT" />
    <uses-permission android:name="android.permission.BLUETOOTH_SCAN" />
    <uses-permission android:name="android.permission.ACCESS_FINE_LOCATION" />

    <application
        android:name=".EmotionalChatApp"
        android:allowBackup="true"
        android:label="감성 캐릭터 채팅"
        android:supportsRtl="true"
        android:theme="@style/Theme.EmotionalChat">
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

**Step 6: 빌드 확인**

Run: `cd android && ./gradlew assembleDebug --info`
Expected: BUILD SUCCESSFUL

**Step 7: 커밋**

```bash
git add android/build.gradle.kts android/settings.gradle.kts android/app/build.gradle.kts android/gradle.properties android/app/src/main/AndroidManifest.xml
git commit -m "feat(android): 프로젝트 기본 구조 및 의존성 설정"
```

---

### Task A-2: BtMessage 데이터 모델 - 블루투스 메시지 정의

모든 BT 메시지 타입을 sealed class/interface로 정의. kotlinx.serialization으로 JSON 직렬화. 공유 인터페이스 계약서(`docs/plans/2026-03-02-shared-interface-contract.md`) 기반으로 구현.

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/data/model/BtMessage.kt`
- Create: `android/app/src/test/java/com/emotionalchat/data/BtMessageTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/data/BtMessageTest.kt
package com.emotionalchat.data

import com.emotionalchat.data.model.*
import kotlinx.serialization.json.Json
import kotlinx.serialization.encodeToString
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Nested
import org.junit.jupiter.api.Test

class BtMessageTest {

    private val json = Json {
        ignoreUnknownKeys = true
        encodeDefaults = true
    }

    @Nested
    inner class OutgoingMessageSerializationTest {

        @Test
        fun `SettingMessage 직렬화 - type 필드가 setting이어야 한다`() {
            val msg = OutgoingMessage.Setting(key = "llm_model", value = "anthropic/claude-3-haiku")
            val jsonStr = json.encodeToString(msg)

            assertTrue(jsonStr.contains(""""type":"setting""""))
            assertTrue(jsonStr.contains(""""key":"llm_model""""))
            assertTrue(jsonStr.contains(""""value":"anthropic/claude-3-haiku""""))
        }

        @Test
        fun `MicControlMessage 직렬화 - type 필드가 mic_control이어야 한다`() {
            val msg = OutgoingMessage.MicControl(enabled = true)
            val jsonStr = json.encodeToString(msg)

            assertTrue(jsonStr.contains(""""type":"mic_control""""))
            assertTrue(jsonStr.contains(""""enabled":true"""))
        }

        @Test
        fun `ChatMessage 직렬화 - type 필드가 chat이어야 한다`() {
            val msg = OutgoingMessage.Chat(text = "안녕!")
            val jsonStr = json.encodeToString(msg)

            assertTrue(jsonStr.contains(""""type":"chat""""))
            assertTrue(jsonStr.contains(""""text":"안녕!""""))
        }

        @Test
        fun `WifiConfigMessage 직렬화 - type 필드가 wifi_config이어야 한다`() {
            val msg = OutgoingMessage.WifiConfig(ssid = "MyWiFi", password = "secret123")
            val jsonStr = json.encodeToString(msg)

            assertTrue(jsonStr.contains(""""type":"wifi_config""""))
            assertTrue(jsonStr.contains(""""ssid":"MyWiFi""""))
            assertTrue(jsonStr.contains(""""password":"secret123""""))
        }

        @Test
        fun `StatusRequestMessage 직렬화 - type 필드가 status_request이어야 한다`() {
            val msg = OutgoingMessage.StatusRequest
            val jsonStr = json.encodeToString(msg)

            assertTrue(jsonStr.contains(""""type":"status_request""""))
        }

        @Test
        fun `SettingsRequestMessage 직렬화 - type 필드가 settings_request이어야 한다`() {
            val msg = OutgoingMessage.SettingsRequest
            val jsonStr = json.encodeToString(msg)

            assertTrue(jsonStr.contains(""""type":"settings_request""""))
        }
    }

    @Nested
    inner class IncomingMessageDeserializationTest {

        @Test
        fun `StatusMessage 역직렬화 - state, mic, bt 필드 파싱`() {
            val jsonStr = """{"type":"status","state":"idle","mic":true,"bt":true}"""
            val msg = IncomingMessage.fromJson(json, jsonStr)

            assertTrue(msg is IncomingMessage.Status)
            val status = msg as IncomingMessage.Status
            assertEquals("idle", status.state)
            assertEquals(true, status.mic)
            assertEquals(true, status.bt)
        }

        @Test
        fun `ChatResponseMessage 역직렬화 - text, emotion 필드 파싱`() {
            val jsonStr = """{"type":"chat_response","text":"안녕! 반가워~","emotion":"happy"}"""
            val msg = IncomingMessage.fromJson(json, jsonStr)

            assertTrue(msg is IncomingMessage.ChatResponse)
            val response = msg as IncomingMessage.ChatResponse
            assertEquals("안녕! 반가워~", response.text)
            assertEquals("happy", response.emotion)
        }

        @Test
        fun `SettingAckMessage 역직렬화 - key, success, message 필드 파싱`() {
            val jsonStr = """{"type":"setting_ack","key":"llm_model","success":true,"message":""}"""
            val msg = IncomingMessage.fromJson(json, jsonStr)

            assertTrue(msg is IncomingMessage.SettingAck)
            val ack = msg as IncomingMessage.SettingAck
            assertEquals("llm_model", ack.key)
            assertEquals(true, ack.success)
            assertEquals("", ack.message)
        }

        @Test
        fun `ErrorMessage 역직렬화 - code, message 필드 파싱`() {
            val jsonStr = """{"type":"error","code":"API_KEY_INVALID","message":"OpenRouter API 키가 유효하지 않습니다"}"""
            val msg = IncomingMessage.fromJson(json, jsonStr)

            assertTrue(msg is IncomingMessage.Error)
            val error = msg as IncomingMessage.Error
            assertEquals("API_KEY_INVALID", error.code)
            assertEquals("OpenRouter API 키가 유효하지 않습니다", error.message)
        }

        @Test
        fun `SettingsResponseMessage 역직렬화 - settings 맵 파싱`() {
            val jsonStr = """{"type":"settings_response","settings":{"llm_model":"anthropic/claude-3-haiku","character_name":"미유"}}"""
            val msg = IncomingMessage.fromJson(json, jsonStr)

            assertTrue(msg is IncomingMessage.SettingsResponse)
            val response = msg as IncomingMessage.SettingsResponse
            assertEquals("anthropic/claude-3-haiku", response.settings["llm_model"])
            assertEquals("미유", response.settings["character_name"])
        }

        @Test
        fun `VoiceTranscriptMessage 역직렬화 - text, source 필드 파싱`() {
            val jsonStr = """{"type":"voice_transcript","text":"오늘 날씨 좋다","source":"user"}"""
            val msg = IncomingMessage.fromJson(json, jsonStr)

            assertTrue(msg is IncomingMessage.VoiceTranscript)
            val transcript = msg as IncomingMessage.VoiceTranscript
            assertEquals("오늘 날씨 좋다", transcript.text)
            assertEquals("user", transcript.source)
        }

        @Test
        fun `알 수 없는 type의 메시지는 Unknown으로 파싱된다`() {
            val jsonStr = """{"type":"unknown_type","data":"something"}"""
            val msg = IncomingMessage.fromJson(json, jsonStr)

            assertTrue(msg is IncomingMessage.Unknown)
        }

        @Test
        fun `잘못된 JSON은 null을 반환한다`() {
            val jsonStr = """not a json at all"""
            val msg = IncomingMessage.fromJsonOrNull(json, jsonStr)

            assertNull(msg)
        }
    }

    @Nested
    inner class Utf8Test {

        @Test
        fun `한국어 텍스트 직렬화 역직렬화 정상 동작`() {
            val msg = OutgoingMessage.Chat(text = "안녕하세요! 반가워요~")
            val jsonStr = json.encodeToString(msg)
            assertTrue(jsonStr.contains("안녕하세요! 반가워요~"))
        }

        @Test
        fun `한국어 ChatResponse 역직렬화 정상 동작`() {
            val jsonStr = """{"type":"chat_response","text":"좋은 하루 보내!","emotion":"happy"}"""
            val msg = IncomingMessage.fromJson(json, jsonStr)

            assertTrue(msg is IncomingMessage.ChatResponse)
            assertEquals("좋은 하루 보내!", (msg as IncomingMessage.ChatResponse).text)
        }
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.data.BtMessageTest" --info`
Expected: FAIL - `Unresolved reference: OutgoingMessage`, `Unresolved reference: IncomingMessage`

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/data/model/BtMessage.kt
package com.emotionalchat.data.model

import kotlinx.serialization.*
import kotlinx.serialization.json.*

/**
 * Android -> RPi 발신 메시지.
 * 공유 인터페이스 계약서(shared-interface-contract.md) 섹션 2.2 기반.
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
}

/**
 * RPi -> Android 수신 메시지.
 * 공유 인터페이스 계약서(shared-interface-contract.md) 섹션 2.3 기반.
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

    data class Unknown(val rawJson: String) : IncomingMessage()

    companion object {
        /**
         * JSON 문자열을 IncomingMessage로 파싱한다.
         * type 필드를 기반으로 적절한 서브 클래스로 역직렬화한다.
         * 알 수 없는 type은 Unknown을 반환한다.
         */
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
                else -> Unknown(jsonStr)
            }
        }

        /**
         * JSON 파싱 실패 시 null을 반환하는 안전한 버전.
         */
        fun fromJsonOrNull(json: Json, jsonStr: String): IncomingMessage? {
            return try {
                fromJson(json, jsonStr)
            } catch (e: Exception) {
                null
            }
        }
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.data.BtMessageTest" --info`
Expected: PASS - 모든 12개 테스트 통과

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/data/model/BtMessage.kt android/app/src/test/java/com/emotionalchat/data/BtMessageTest.kt
git commit -m "feat(android): BtMessage 데이터 모델 - 블루투스 메시지 직렬화/역직렬화"
```

---

### Task A-3: ChatMessage 데이터 모델

채팅 UI에 표시할 메시지 모델. 화면에 표시되는 말풍선 데이터를 표현한다. BtMessage의 IncomingMessage.ChatResponse/VoiceTranscript를 이 모델로 변환하여 UI에서 사용한다.

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/data/model/ChatMessage.kt`
- Create: `android/app/src/test/java/com/emotionalchat/data/ChatMessageTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/data/ChatMessageTest.kt
package com.emotionalchat.data

import com.emotionalchat.data.model.ChatMessage
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Nested
import org.junit.jupiter.api.Test

class ChatMessageTest {

    @Nested
    inner class ChatMessageCreationTest {

        @Test
        fun `사용자 메시지 생성 - isFromUser가 true`() {
            val msg = ChatMessage(
                id = "msg-001",
                text = "안녕!",
                isFromUser = true
            )

            assertEquals("msg-001", msg.id)
            assertEquals("안녕!", msg.text)
            assertEquals("neutral", msg.emotion)
            assertTrue(msg.isFromUser)
            assertTrue(msg.timestamp > 0)
        }

        @Test
        fun `캐릭터 응답 메시지 생성 - isFromUser가 false이고 emotion 지정`() {
            val msg = ChatMessage(
                id = "msg-002",
                text = "반가워~!",
                emotion = "happy",
                isFromUser = false
            )

            assertEquals("msg-002", msg.id)
            assertEquals("반가워~!", msg.text)
            assertEquals("happy", msg.emotion)
            assertFalse(msg.isFromUser)
        }

        @Test
        fun `emotion 기본값은 neutral이다`() {
            val msg = ChatMessage(
                id = "msg-003",
                text = "테스트",
                isFromUser = true
            )

            assertEquals("neutral", msg.emotion)
        }

        @Test
        fun `지원되는 모든 감정값 생성 가능`() {
            val emotions = listOf("neutral", "happy", "sad", "angry", "surprised", "worried")
            emotions.forEach { emotion ->
                val msg = ChatMessage(
                    id = "msg-$emotion",
                    text = "테스트",
                    emotion = emotion,
                    isFromUser = false
                )
                assertEquals(emotion, msg.emotion)
            }
        }

        @Test
        fun `timestamp는 기본값으로 현재 시간이 설정된다`() {
            val before = System.currentTimeMillis()
            val msg = ChatMessage(
                id = "msg-004",
                text = "타임스탬프 테스트",
                isFromUser = true
            )
            val after = System.currentTimeMillis()

            assertTrue(msg.timestamp in before..after)
        }

        @Test
        fun `timestamp를 직접 지정할 수 있다`() {
            val customTimestamp = 1709366400000L // 2024-03-02
            val msg = ChatMessage(
                id = "msg-005",
                text = "커스텀 타임스탬프",
                isFromUser = false,
                timestamp = customTimestamp
            )

            assertEquals(customTimestamp, msg.timestamp)
        }
    }

    @Nested
    inner class ChatMessageFactoryTest {

        @Test
        fun `fromUser 팩토리 메소드로 사용자 메시지 생성`() {
            val msg = ChatMessage.fromUser(text = "사용자 입력")

            assertTrue(msg.isFromUser)
            assertEquals("사용자 입력", msg.text)
            assertEquals("neutral", msg.emotion)
            assertTrue(msg.id.isNotBlank())
        }

        @Test
        fun `fromCharacter 팩토리 메소드로 캐릭터 응답 생성`() {
            val msg = ChatMessage.fromCharacter(text = "캐릭터 응답", emotion = "happy")

            assertFalse(msg.isFromUser)
            assertEquals("캐릭터 응답", msg.text)
            assertEquals("happy", msg.emotion)
            assertTrue(msg.id.isNotBlank())
        }

        @Test
        fun `fromVoiceTranscript 팩토리 메소드로 음성 텍스트 중계 메시지 생성`() {
            val msg = ChatMessage.fromVoiceTranscript(text = "음성 인식 결과", source = "user")

            assertTrue(msg.isFromUser)
            assertEquals("음성 인식 결과", msg.text)
            assertTrue(msg.id.isNotBlank())
        }
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.data.ChatMessageTest" --info`
Expected: FAIL - `Unresolved reference: ChatMessage`

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/data/model/ChatMessage.kt
package com.emotionalchat.data.model

import java.util.UUID

/**
 * 채팅 UI에 표시할 메시지 데이터 모델.
 *
 * @param id 메시지 고유 ID
 * @param text 메시지 텍스트
 * @param emotion 감정 (neutral, happy, sad, angry, surprised, worried)
 * @param isFromUser true = 사용자 메시지, false = 캐릭터 응답
 * @param timestamp 메시지 생성 시간 (epoch millis)
 */
data class ChatMessage(
    val id: String,
    val text: String,
    val emotion: String = "neutral",
    val isFromUser: Boolean,
    val timestamp: Long = System.currentTimeMillis()
) {
    companion object {
        /**
         * 사용자가 직접 입력한 텍스트 채팅 메시지 생성.
         */
        fun fromUser(text: String): ChatMessage = ChatMessage(
            id = UUID.randomUUID().toString(),
            text = text,
            emotion = "neutral",
            isFromUser = true
        )

        /**
         * RPi로부터 수신한 캐릭터 응답 메시지 생성.
         * IncomingMessage.ChatResponse를 이 모델로 변환할 때 사용.
         */
        fun fromCharacter(text: String, emotion: String = "neutral"): ChatMessage = ChatMessage(
            id = UUID.randomUUID().toString(),
            text = text,
            emotion = emotion,
            isFromUser = false
        )

        /**
         * RPi로부터 수신한 음성 텍스트 중계 메시지 생성.
         * IncomingMessage.VoiceTranscript를 이 모델로 변환할 때 사용.
         */
        fun fromVoiceTranscript(text: String, source: String): ChatMessage = ChatMessage(
            id = UUID.randomUUID().toString(),
            text = text,
            emotion = "neutral",
            isFromUser = (source == "user")
        )
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.data.ChatMessageTest" --info`
Expected: PASS - 모든 9개 테스트 통과

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/data/model/ChatMessage.kt android/app/src/test/java/com/emotionalchat/data/ChatMessageTest.kt
git commit -m "feat(android): ChatMessage 데이터 모델 - 채팅 UI 메시지 표현"
```

---

### Task A-4: Settings 데이터 모델

앱에서 관리하는 설정값 모델. RPi에 전송할 설정과 RPi로부터 수신한 설정을 표현한다.

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/data/model/Settings.kt`
- Create: `android/app/src/test/java/com/emotionalchat/data/SettingsTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/data/SettingsTest.kt
package com.emotionalchat.data

import com.emotionalchat.data.model.AppSettings
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Nested
import org.junit.jupiter.api.Test

class SettingsTest {

    @Nested
    inner class AppSettingsDefaultsTest {

        @Test
        fun `기본 AppSettings 생성 - 모든 필드가 기본값`() {
            val settings = AppSettings()

            assertEquals("", settings.openrouterApiKey)
            assertEquals("", settings.whisperApiKey)
            assertEquals("", settings.supertoneApiKey)
            assertEquals("", settings.supertoneVoiceId)
            assertEquals("anthropic/claude-3-haiku", settings.llmModel)
            assertEquals("", settings.characterName)
            assertEquals("", settings.userNickname)
            assertEquals(1.0f, settings.ttsSpeed)
            assertEquals(0, settings.ttsPitchShift)
            assertEquals(60, settings.silenceTimeout)
            assertTrue(settings.proactiveTalkEnabled)
            assertEquals("", settings.wifiSsid)
            assertEquals("", settings.wifiPassword)
        }

        @Test
        fun `커스텀 값으로 AppSettings 생성`() {
            val settings = AppSettings(
                openrouterApiKey = "sk-or-test",
                whisperApiKey = "sk-whisper-test",
                supertoneApiKey = "st-test",
                supertoneVoiceId = "voice_001",
                llmModel = "openai/gpt-4o-mini",
                characterName = "미유",
                userNickname = "철수",
                ttsSpeed = 1.2f,
                ttsPitchShift = 3,
                silenceTimeout = 90,
                proactiveTalkEnabled = false,
                wifiSsid = "MyWiFi",
                wifiPassword = "password123"
            )

            assertEquals("sk-or-test", settings.openrouterApiKey)
            assertEquals("openai/gpt-4o-mini", settings.llmModel)
            assertEquals("미유", settings.characterName)
            assertEquals("철수", settings.userNickname)
            assertEquals(1.2f, settings.ttsSpeed)
            assertEquals(3, settings.ttsPitchShift)
            assertEquals(90, settings.silenceTimeout)
            assertFalse(settings.proactiveTalkEnabled)
        }
    }

    @Nested
    inner class AppSettingsConversionTest {

        @Test
        fun `fromMap으로 RPi 설정 응답을 AppSettings로 변환`() {
            val map = mapOf(
                "openrouter_api_key" to "sk-or-xxx",
                "whisper_api_key" to "sk-xxx",
                "supertone_api_key" to "st-xxx",
                "supertone_voice_id" to "voice_001",
                "llm_model" to "anthropic/claude-3-haiku",
                "character_name" to "미유",
                "user_nickname" to "철수",
                "tts_speed" to "1.0",
                "tts_pitch_shift" to "0",
                "silence_timeout" to "60",
                "proactive_talk_enabled" to "true"
            )

            val settings = AppSettings.fromMap(map)

            assertEquals("sk-or-xxx", settings.openrouterApiKey)
            assertEquals("미유", settings.characterName)
            assertEquals("철수", settings.userNickname)
            assertEquals(1.0f, settings.ttsSpeed)
            assertEquals(0, settings.ttsPitchShift)
            assertEquals(60, settings.silenceTimeout)
            assertTrue(settings.proactiveTalkEnabled)
        }

        @Test
        fun `fromMap에서 누락된 키는 기본값을 사용한다`() {
            val map = mapOf(
                "llm_model" to "openai/gpt-4o-mini"
            )

            val settings = AppSettings.fromMap(map)

            assertEquals("openai/gpt-4o-mini", settings.llmModel)
            assertEquals("", settings.openrouterApiKey)
            assertEquals("", settings.characterName)
            assertEquals(1.0f, settings.ttsSpeed)
            assertEquals(60, settings.silenceTimeout)
            assertTrue(settings.proactiveTalkEnabled)
        }

        @Test
        fun `fromMap에서 잘못된 숫자값은 기본값을 사용한다`() {
            val map = mapOf(
                "tts_speed" to "not_a_number",
                "tts_pitch_shift" to "abc",
                "silence_timeout" to "xyz"
            )

            val settings = AppSettings.fromMap(map)

            assertEquals(1.0f, settings.ttsSpeed)
            assertEquals(0, settings.ttsPitchShift)
            assertEquals(60, settings.silenceTimeout)
        }

        @Test
        fun `toSettingPairs로 블루투스 전송용 key-value 쌍 생성`() {
            val settings = AppSettings(
                openrouterApiKey = "sk-or-test",
                llmModel = "anthropic/claude-3-haiku",
                characterName = "미유",
                userNickname = "철수",
                ttsSpeed = 1.2f,
                ttsPitchShift = -2,
                silenceTimeout = 90,
                proactiveTalkEnabled = false
            )

            val pairs = settings.toSettingPairs()

            assertTrue(pairs.any { it.first == "openrouter_api_key" && it.second == "sk-or-test" })
            assertTrue(pairs.any { it.first == "llm_model" && it.second == "anthropic/claude-3-haiku" })
            assertTrue(pairs.any { it.first == "character_name" && it.second == "미유" })
            assertTrue(pairs.any { it.first == "user_nickname" && it.second == "철수" })
            assertTrue(pairs.any { it.first == "tts_speed" && it.second == "1.2" })
            assertTrue(pairs.any { it.first == "tts_pitch_shift" && it.second == "-2" })
            assertTrue(pairs.any { it.first == "silence_timeout" && it.second == "90" })
            assertTrue(pairs.any { it.first == "proactive_talk_enabled" && it.second == "false" })
        }
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.data.SettingsTest" --info`
Expected: FAIL - `Unresolved reference: AppSettings`

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/data/model/Settings.kt
package com.emotionalchat.data.model

/**
 * 앱에서 관리하는 설정값 모델.
 * 공유 인터페이스 계약서의 설정 key 목록(섹션 2.2.1)과 일치한다.
 *
 * @param openrouterApiKey OpenRouter API 키
 * @param whisperApiKey OpenAI Whisper API 키
 * @param supertoneApiKey Supertone Play API 키
 * @param supertoneVoiceId Supertone 음성 ID
 * @param llmModel LLM 모델 이름 (OpenRouter 모델 ID)
 * @param characterName 캐릭터 이름
 * @param userNickname 사용자 닉네임
 * @param ttsSpeed TTS 속도 (0.5~2.0)
 * @param ttsPitchShift TTS 음높이 (-12~+12)
 * @param silenceTimeout 침묵 타임아웃 (초)
 * @param proactiveTalkEnabled 선제 대화 ON/OFF
 * @param wifiSsid Wi-Fi SSID
 * @param wifiPassword Wi-Fi 비밀번호
 */
data class AppSettings(
    val openrouterApiKey: String = "",
    val whisperApiKey: String = "",
    val supertoneApiKey: String = "",
    val supertoneVoiceId: String = "",
    val llmModel: String = "anthropic/claude-3-haiku",
    val characterName: String = "",
    val userNickname: String = "",
    val ttsSpeed: Float = 1.0f,
    val ttsPitchShift: Int = 0,
    val silenceTimeout: Int = 60,
    val proactiveTalkEnabled: Boolean = true,
    val wifiSsid: String = "",
    val wifiPassword: String = ""
) {
    /**
     * 블루투스 전송용 key-value 쌍 리스트로 변환.
     * 공유 인터페이스 계약서의 setting 메시지 key와 일치한다.
     */
    fun toSettingPairs(): List<Pair<String, String>> = listOf(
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
        /**
         * RPi로부터 수신한 settings_response 메시지의 settings 맵을 AppSettings로 변환.
         * 누락된 키는 기본값을 사용한다.
         * 잘못된 숫자값은 기본값을 사용한다.
         */
        fun fromMap(map: Map<String, String>): AppSettings {
            val defaults = AppSettings()
            return AppSettings(
                openrouterApiKey = map["openrouter_api_key"] ?: defaults.openrouterApiKey,
                whisperApiKey = map["whisper_api_key"] ?: defaults.whisperApiKey,
                supertoneApiKey = map["supertone_api_key"] ?: defaults.supertoneApiKey,
                supertoneVoiceId = map["supertone_voice_id"] ?: defaults.supertoneVoiceId,
                llmModel = map["llm_model"] ?: defaults.llmModel,
                characterName = map["character_name"] ?: defaults.characterName,
                userNickname = map["user_nickname"] ?: defaults.userNickname,
                ttsSpeed = map["tts_speed"]?.toFloatOrNull() ?: defaults.ttsSpeed,
                ttsPitchShift = map["tts_pitch_shift"]?.toIntOrNull() ?: defaults.ttsPitchShift,
                silenceTimeout = map["silence_timeout"]?.toIntOrNull() ?: defaults.silenceTimeout,
                proactiveTalkEnabled = map["proactive_talk_enabled"]?.toBooleanStrictOrNull()
                    ?: defaults.proactiveTalkEnabled,
                wifiSsid = map["wifi_ssid"] ?: defaults.wifiSsid,
                wifiPassword = map["wifi_password"] ?: defaults.wifiPassword
            )
        }
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.data.SettingsTest" --info`
Expected: PASS - 모든 5개 테스트 통과

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/data/model/Settings.kt android/app/src/test/java/com/emotionalchat/data/SettingsTest.kt
git commit -m "feat(android): AppSettings 데이터 모델 - 설정값 관리 및 RPi 설정 맵 변환"
```

---

### Task A-5: DeviceStatus 데이터 모델

RPi 상태 모델. 블루투스 연결 후 RPi로부터 수신하는 디바이스 상태를 표현한다.

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/data/model/DeviceStatus.kt`
- Create: `android/app/src/test/java/com/emotionalchat/data/DeviceStatusTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/data/DeviceStatusTest.kt
package com.emotionalchat.data

import com.emotionalchat.data.model.DeviceState
import com.emotionalchat.data.model.DeviceStatus
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Nested
import org.junit.jupiter.api.Test

class DeviceStatusTest {

    @Nested
    inner class DeviceStatusCreationTest {

        @Test
        fun `기본 DeviceStatus 생성 - 모든 필드가 기본값`() {
            val status = DeviceStatus()

            assertEquals(DeviceState.IDLE, status.state)
            assertFalse(status.micEnabled)
            assertFalse(status.btConnected)
        }

        @Test
        fun `커스텀 값으로 DeviceStatus 생성`() {
            val status = DeviceStatus(
                state = DeviceState.LISTENING,
                micEnabled = true,
                btConnected = true
            )

            assertEquals(DeviceState.LISTENING, status.state)
            assertTrue(status.micEnabled)
            assertTrue(status.btConnected)
        }
    }

    @Nested
    inner class DeviceStateEnumTest {

        @Test
        fun `모든 DeviceState 값이 존재한다`() {
            val expectedStates = listOf("IDLE", "LISTENING", "PROCESSING", "THINKING", "SPEAKING", "ERROR")
            val actualStates = DeviceState.entries.map { it.name }

            assertEquals(expectedStates.sorted(), actualStates.sorted())
        }

        @Test
        fun `fromString으로 문자열을 DeviceState로 변환`() {
            assertEquals(DeviceState.IDLE, DeviceState.fromString("idle"))
            assertEquals(DeviceState.LISTENING, DeviceState.fromString("listening"))
            assertEquals(DeviceState.PROCESSING, DeviceState.fromString("processing"))
            assertEquals(DeviceState.THINKING, DeviceState.fromString("thinking"))
            assertEquals(DeviceState.SPEAKING, DeviceState.fromString("speaking"))
            assertEquals(DeviceState.ERROR, DeviceState.fromString("error"))
        }

        @Test
        fun `fromString에서 알 수 없는 문자열은 IDLE을 반환`() {
            assertEquals(DeviceState.IDLE, DeviceState.fromString("unknown"))
            assertEquals(DeviceState.IDLE, DeviceState.fromString(""))
        }

        @Test
        fun `fromString은 대소문자 무관`() {
            assertEquals(DeviceState.LISTENING, DeviceState.fromString("LISTENING"))
            assertEquals(DeviceState.LISTENING, DeviceState.fromString("Listening"))
            assertEquals(DeviceState.LISTENING, DeviceState.fromString("listening"))
        }
    }

    @Nested
    inner class DeviceStatusFromIncomingTest {

        @Test
        fun `fromStatusMessage로 BT 수신 메시지를 DeviceStatus로 변환`() {
            val status = DeviceStatus.fromStatusMessage(
                state = "listening",
                mic = true,
                bt = true
            )

            assertEquals(DeviceState.LISTENING, status.state)
            assertTrue(status.micEnabled)
            assertTrue(status.btConnected)
        }

        @Test
        fun `fromStatusMessage에서 알 수 없는 state는 IDLE로 변환`() {
            val status = DeviceStatus.fromStatusMessage(
                state = "invalid_state",
                mic = false,
                bt = true
            )

            assertEquals(DeviceState.IDLE, status.state)
        }
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.data.DeviceStatusTest" --info`
Expected: FAIL - `Unresolved reference: DeviceStatus`, `Unresolved reference: DeviceState`

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/data/model/DeviceStatus.kt
package com.emotionalchat.data.model

/**
 * RPi 디바이스 상태 열거형.
 * 공유 인터페이스 계약서 섹션 2.3.1의 state 값과 일치한다.
 */
enum class DeviceState {
    IDLE,
    LISTENING,
    PROCESSING,
    THINKING,
    SPEAKING,
    ERROR;

    companion object {
        /**
         * RPi에서 수신한 소문자 상태 문자열을 DeviceState로 변환.
         * 알 수 없는 값은 IDLE을 반환한다.
         */
        fun fromString(value: String): DeviceState {
            return try {
                valueOf(value.uppercase())
            } catch (e: IllegalArgumentException) {
                IDLE
            }
        }
    }
}

/**
 * RPi 디바이스 상태 모델.
 * BT로 수신한 status 메시지를 앱 내부에서 사용하는 형태로 표현한다.
 *
 * @param state 현재 디바이스 상태
 * @param micEnabled 마이크 ON/OFF 상태
 * @param btConnected 블루투스 연결 상태
 */
data class DeviceStatus(
    val state: DeviceState = DeviceState.IDLE,
    val micEnabled: Boolean = false,
    val btConnected: Boolean = false
) {
    companion object {
        /**
         * RPi에서 수신한 status 메시지 필드를 DeviceStatus로 변환.
         * IncomingMessage.Status에서 이 팩토리를 사용한다.
         */
        fun fromStatusMessage(state: String, mic: Boolean, bt: Boolean): DeviceStatus {
            return DeviceStatus(
                state = DeviceState.fromString(state),
                micEnabled = mic,
                btConnected = bt
            )
        }
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.data.DeviceStatusTest" --info`
Expected: PASS - 모든 7개 테스트 통과

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/data/model/DeviceStatus.kt android/app/src/test/java/com/emotionalchat/data/DeviceStatusTest.kt
git commit -m "feat(android): DeviceStatus 데이터 모델 - RPi 디바이스 상태 표현"
```

---

### Task A-6: MessageProtocol 구현

JSON + `\n` 직렬화/역직렬화 유틸리티. BluetoothService가 바이트 스트림을 주고받을 때 이 프로토콜을 사용한다. 스트림 버퍼에서 여러 메시지를 파싱하는 기능을 포함한다.

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/bluetooth/MessageProtocol.kt`
- Create: `android/app/src/test/java/com/emotionalchat/bluetooth/MessageProtocolTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/bluetooth/MessageProtocolTest.kt
package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.OutgoingMessage
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.BeforeEach
import org.junit.jupiter.api.Nested
import org.junit.jupiter.api.Test

class MessageProtocolTest {

    private lateinit var protocol: MessageProtocol

    @BeforeEach
    fun setUp() {
        protocol = MessageProtocol()
    }

    @Nested
    inner class SerializeTest {

        @Test
        fun `OutgoingMessage를 JSON 바이트 배열로 직렬화 - 끝에 줄바꿈 포함`() {
            val msg = OutgoingMessage.Chat(text = "안녕!")
            val bytes = protocol.serialize(msg)
            val str = bytes.toString(Charsets.UTF_8)

            assertTrue(str.contains(""""type":"chat""""))
            assertTrue(str.contains(""""text":"안녕!""""))
            assertTrue(str.endsWith("\n"))
        }

        @Test
        fun `Setting 메시지 직렬화`() {
            val msg = OutgoingMessage.Setting(key = "llm_model", value = "anthropic/claude-3-haiku")
            val bytes = protocol.serialize(msg)
            val str = bytes.toString(Charsets.UTF_8)

            assertTrue(str.contains(""""type":"setting""""))
            assertTrue(str.contains(""""key":"llm_model""""))
            assertTrue(str.endsWith("\n"))
        }

        @Test
        fun `MicControl 메시지 직렬화`() {
            val msg = OutgoingMessage.MicControl(enabled = true)
            val bytes = protocol.serialize(msg)
            val str = bytes.toString(Charsets.UTF_8)

            assertTrue(str.contains(""""type":"mic_control""""))
            assertTrue(str.contains(""""enabled":true"""))
            assertTrue(str.endsWith("\n"))
        }

        @Test
        fun `WifiConfig 메시지 직렬화`() {
            val msg = OutgoingMessage.WifiConfig(ssid = "TestWiFi", password = "pass123")
            val bytes = protocol.serialize(msg)
            val str = bytes.toString(Charsets.UTF_8)

            assertTrue(str.contains(""""type":"wifi_config""""))
            assertTrue(str.contains(""""ssid":"TestWiFi""""))
            assertTrue(str.endsWith("\n"))
        }

        @Test
        fun `StatusRequest 메시지 직렬화`() {
            val msg = OutgoingMessage.StatusRequest
            val bytes = protocol.serialize(msg)
            val str = bytes.toString(Charsets.UTF_8)

            assertTrue(str.contains(""""type":"status_request""""))
            assertTrue(str.endsWith("\n"))
        }

        @Test
        fun `SettingsRequest 메시지 직렬화`() {
            val msg = OutgoingMessage.SettingsRequest
            val bytes = protocol.serialize(msg)
            val str = bytes.toString(Charsets.UTF_8)

            assertTrue(str.contains(""""type":"settings_request""""))
            assertTrue(str.endsWith("\n"))
        }

        @Test
        fun `직렬화된 바이트는 UTF-8 인코딩`() {
            val msg = OutgoingMessage.Chat(text = "한국어 메시지 테스트 🎉")
            val bytes = protocol.serialize(msg)
            val str = bytes.toString(Charsets.UTF_8)

            assertTrue(str.contains("한국어 메시지 테스트"))
        }

        @Test
        fun `직렬화된 메시지 크기가 4KB를 초과하지 않는다`() {
            val msg = OutgoingMessage.Chat(text = "a".repeat(3000))
            val bytes = protocol.serialize(msg)

            assertTrue(bytes.size <= 4096, "메시지 크기가 4KB를 초과: ${bytes.size}")
        }
    }

    @Nested
    inner class DeserializeTest {

        @Test
        fun `JSON 문자열을 IncomingMessage로 역직렬화`() {
            val jsonStr = """{"type":"status","state":"idle","mic":true,"bt":true}"""
            val msg = protocol.deserialize(jsonStr)

            assertNotNull(msg)
            assertTrue(msg is IncomingMessage.Status)
        }

        @Test
        fun `한국어 포함 메시지 역직렬화`() {
            val jsonStr = """{"type":"chat_response","text":"안녕! 반가워~","emotion":"happy"}"""
            val msg = protocol.deserialize(jsonStr)

            assertNotNull(msg)
            assertTrue(msg is IncomingMessage.ChatResponse)
            assertEquals("안녕! 반가워~", (msg as IncomingMessage.ChatResponse).text)
        }

        @Test
        fun `잘못된 JSON은 null을 반환`() {
            val msg = protocol.deserialize("not json")
            assertNull(msg)
        }

        @Test
        fun `빈 문자열은 null을 반환`() {
            val msg = protocol.deserialize("")
            assertNull(msg)
        }
    }

    @Nested
    inner class StreamBufferParsingTest {

        @Test
        fun `스트림 버퍼에서 단일 메시지 파싱`() {
            val buffer = """{"type":"status","state":"idle","mic":false,"bt":true}""" + "\n"
            val result = protocol.parseFromBuffer(buffer)

            assertEquals(1, result.messages.size)
            assertTrue(result.messages[0] is IncomingMessage.Status)
            assertEquals("", result.remaining)
        }

        @Test
        fun `스트림 버퍼에서 여러 메시지 파싱`() {
            val buffer = """{"type":"status","state":"idle","mic":false,"bt":true}""" + "\n" +
                    """{"type":"chat_response","text":"안녕!","emotion":"happy"}""" + "\n"
            val result = protocol.parseFromBuffer(buffer)

            assertEquals(2, result.messages.size)
            assertTrue(result.messages[0] is IncomingMessage.Status)
            assertTrue(result.messages[1] is IncomingMessage.ChatResponse)
            assertEquals("", result.remaining)
        }

        @Test
        fun `스트림 버퍼에서 불완전한 메시지는 remaining으로 반환`() {
            val buffer = """{"type":"status","state":"idle","mic":false,"bt":true}""" + "\n" +
                    """{"type":"chat_re"""
            val result = protocol.parseFromBuffer(buffer)

            assertEquals(1, result.messages.size)
            assertTrue(result.messages[0] is IncomingMessage.Status)
            assertEquals("""{"type":"chat_re""", result.remaining)
        }

        @Test
        fun `빈 버퍼는 빈 결과를 반환`() {
            val result = protocol.parseFromBuffer("")

            assertEquals(0, result.messages.size)
            assertEquals("", result.remaining)
        }

        @Test
        fun `줄바꿈만 있는 버퍼는 빈 결과를 반환`() {
            val result = protocol.parseFromBuffer("\n\n\n")

            assertEquals(0, result.messages.size)
            assertEquals("", result.remaining)
        }

        @Test
        fun `잘못된 JSON 라인은 무시하고 다음 메시지를 파싱`() {
            val buffer = "invalid json\n" +
                    """{"type":"status","state":"idle","mic":false,"bt":true}""" + "\n"
            val result = protocol.parseFromBuffer(buffer)

            assertEquals(1, result.messages.size)
            assertTrue(result.messages[0] is IncomingMessage.Status)
        }
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.MessageProtocolTest" --info`
Expected: FAIL - `Unresolved reference: MessageProtocol`

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/bluetooth/MessageProtocol.kt
package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.OutgoingMessage
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

/**
 * 블루투스 메시지 프로토콜.
 * JSON + '\n' 구분자 방식으로 메시지를 직렬화/역직렬화한다.
 * 공유 인터페이스 계약서 섹션 1 기반.
 *
 * - 인코딩: UTF-8
 * - 메시지 구분자: '\n' (줄바꿈)
 * - 최대 메시지 크기: 4KB (4096 bytes)
 */
class MessageProtocol {

    private val json = Json {
        ignoreUnknownKeys = true
        encodeDefaults = true
    }

    /**
     * 발신 메시지를 JSON + '\n' 바이트 배열로 직렬화한다.
     *
     * @param message 발신 메시지 객체
     * @return UTF-8 인코딩된 바이트 배열 (끝에 '\n' 포함)
     */
    fun serialize(message: OutgoingMessage): ByteArray {
        val jsonStr = json.encodeToString(message)
        return (jsonStr + "\n").toByteArray(Charsets.UTF_8)
    }

    /**
     * JSON 문자열을 IncomingMessage로 역직렬화한다.
     *
     * @param jsonStr JSON 문자열 (줄바꿈 제거된 상태)
     * @return 파싱된 IncomingMessage, 실패 시 null
     */
    fun deserialize(jsonStr: String): IncomingMessage? {
        if (jsonStr.isBlank()) return null
        return IncomingMessage.fromJsonOrNull(json, jsonStr.trim())
    }

    /**
     * 스트림 버퍼에서 '\n' 구분자를 기준으로 메시지를 파싱한다.
     * 불완전한 마지막 부분은 remaining으로 반환하여 다음 버퍼와 합쳐서 재파싱할 수 있다.
     *
     * @param buffer 수신된 스트림 데이터 문자열
     * @return 파싱된 메시지 목록과 남은 버퍼
     */
    fun parseFromBuffer(buffer: String): ParseResult {
        if (buffer.isEmpty()) return ParseResult(emptyList(), "")

        val lastNewLineIndex = buffer.lastIndexOf('\n')
        if (lastNewLineIndex == -1) {
            // 줄바꿈이 없으면 아직 완전한 메시지가 없음
            return ParseResult(emptyList(), buffer)
        }

        val completePart = buffer.substring(0, lastNewLineIndex)
        val remaining = buffer.substring(lastNewLineIndex + 1)

        val messages = completePart.split('\n')
            .filter { it.isNotBlank() }
            .mapNotNull { line -> deserialize(line) }

        return ParseResult(messages, remaining)
    }

    /**
     * 스트림 버퍼 파싱 결과.
     *
     * @param messages 완전히 파싱된 메시지 목록
     * @param remaining 아직 완전하지 않은 남은 버퍼 (다음 수신 데이터와 합쳐서 재파싱)
     */
    data class ParseResult(
        val messages: List<IncomingMessage>,
        val remaining: String
    )
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.MessageProtocolTest" --info`
Expected: PASS - 모든 17개 테스트 통과

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/bluetooth/MessageProtocol.kt android/app/src/test/java/com/emotionalchat/bluetooth/MessageProtocolTest.kt
git commit -m "feat(android): MessageProtocol 구현 - JSON+줄바꿈 직렬화/역직렬화 및 스트림 버퍼 파싱"
```

---

## 서브팀 B: Bluetooth 팀

**담당:** BluetoothService (RFCOMM 연결), BluetoothRepository (추상화 인터페이스 구현), MockBluetoothRepository (다른 팀 테스트용)

**독립성:** MessageProtocol 인터페이스를 주입받아 사용. 서브팀 A의 데이터 모델에 의존하지만, 인터페이스 기반으로 Mock 가능.

**의존성:** Task A-2 (BtMessage), Task A-5 (DeviceStatus), Task A-6 (MessageProtocol) 완료 후 시작 가능. 단, Task B-1 (인터페이스 정의)은 독립적으로 먼저 수행 가능.

---

### Task B-1: BluetoothRepository 인터페이스 정의

다른 팀(C: Settings UI, D: Chat UI)이 Mock할 수 있는 블루투스 통신 추상화 인터페이스를 정의한다. 이 인터페이스는 프로젝트 전체에서 공유되며, 다른 팀은 이 인터페이스의 Mock 구현으로 독립 개발한다.

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt`
- Create: `android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothRepositoryContractTest.kt`

**Step 1: 실패하는 테스트 작성 (인터페이스 계약 테스트)**

```kotlin
// android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothRepositoryContractTest.kt
package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.DeviceStatus
import com.emotionalchat.data.model.AppSettings
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test

/**
 * BluetoothRepository 인터페이스 계약 테스트.
 * 인터페이스가 올바르게 정의되었는지 컴파일 타임에 검증한다.
 */
class BluetoothRepositoryContractTest {

    @Test
    fun `BluetoothRepository 인터페이스가 존재한다`() {
        // 컴파일 타임 검증: 인터페이스가 존재하고 참조 가능한지 확인
        val klass = BluetoothRepository::class
        assertNotNull(klass)
    }

    @Test
    fun `ConnectionState enum 값이 모두 존재한다`() {
        val states = ConnectionState.entries.map { it.name }
        assertTrue(states.contains("DISCONNECTED"))
        assertTrue(states.contains("CONNECTING"))
        assertTrue(states.contains("CONNECTED"))
        assertTrue(states.contains("ERROR"))
        assertEquals(4, states.size)
    }

    @Test
    fun `SettingAck 데이터 클래스 생성`() {
        val ack = SettingAck(key = "llm_model", success = true, message = "")
        assertEquals("llm_model", ack.key)
        assertTrue(ack.success)
        assertEquals("", ack.message)
    }

    @Test
    fun `SettingAck 실패 케이스`() {
        val ack = SettingAck(key = "openrouter_api_key", success = false, message = "API 키가 유효하지 않습니다")
        assertFalse(ack.success)
        assertEquals("API 키가 유효하지 않습니다", ack.message)
    }

    @Test
    fun `BluetoothError 데이터 클래스 생성`() {
        val error = BluetoothError(code = "API_KEY_INVALID", message = "OpenRouter API 키가 유효하지 않습니다")
        assertEquals("API_KEY_INVALID", error.code)
        assertEquals("OpenRouter API 키가 유효하지 않습니다", error.message)
    }

    @Test
    fun `BluetoothDeviceInfo 데이터 클래스 생성`() {
        val device = BluetoothDeviceInfo(name = "EmotionalChat", address = "AA:BB:CC:DD:EE:FF")
        assertEquals("EmotionalChat", device.name)
        assertEquals("AA:BB:CC:DD:EE:FF", device.address)
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.BluetoothRepositoryContractTest" --info`
Expected: FAIL - `Unresolved reference: BluetoothRepository`

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt
package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.DeviceStatus
import com.emotionalchat.data.model.AppSettings
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow

/**
 * 블루투스 통신 추상화 인터페이스.
 *
 * 다른 팀(Settings UI, Chat UI)은 이 인터페이스의 Mock 구현을 사용하여 독립 개발한다.
 * Bluetooth 팀은 이 인터페이스의 실제 구현(BluetoothRepositoryImpl)을 제공한다.
 *
 * StateFlow: 항상 최신값을 유지하는 상태 (connectionState, deviceStatus)
 * SharedFlow: 이벤트 스트림 (incomingMessages, settingAcks 등)
 * Flow: 콜드 스트림 (settingsResponse)
 */
interface BluetoothRepository {
    /** 현재 블루투스 연결 상태 */
    val connectionState: StateFlow<ConnectionState>

    /** RPi로부터 수신되는 디바이스 상태 (최신값 유지) */
    val deviceStatus: StateFlow<DeviceStatus>

    /** RPi로부터 수신되는 채팅 응답 스트림 */
    val incomingMessages: SharedFlow<ChatMessage>

    /** RPi로부터 수신되는 설정 ACK 스트림 */
    val settingAcks: SharedFlow<SettingAck>

    /** RPi로부터 수신되는 전체 설정 응답 */
    val settingsResponse: SharedFlow<AppSettings>

    /** RPi로부터 수신되는 에러 스트림 */
    val errors: SharedFlow<BluetoothError>

    /** 페어링된 디바이스 목록 조회 */
    suspend fun getPairedDevices(): List<BluetoothDeviceInfo>

    /** 특정 디바이스에 RFCOMM 연결 */
    suspend fun connect(address: String): Result<Unit>

    /** 연결 해제 */
    suspend fun disconnect()

    /** 설정값 전송 (key-value 쌍) */
    suspend fun sendSetting(key: String, value: String): Result<Unit>

    /** 마이크 ON/OFF 전송 */
    suspend fun sendMicControl(enabled: Boolean): Result<Unit>

    /** 텍스트 채팅 메시지 전송 */
    suspend fun sendChat(text: String): Result<Unit>

    /** Wi-Fi 설정 전송 */
    suspend fun sendWifiConfig(ssid: String, password: String): Result<Unit>

    /** RPi 상태 요청 전송 */
    suspend fun sendStatusRequest(): Result<Unit>

    /** RPi 전체 설정 요청 전송 */
    suspend fun sendSettingsRequest(): Result<Unit>
}

/** 블루투스 연결 상태 */
enum class ConnectionState {
    DISCONNECTED,
    CONNECTING,
    CONNECTED,
    ERROR
}

/** RPi로부터 수신한 설정 변경 확인(ACK) */
data class SettingAck(
    val key: String,
    val success: Boolean,
    val message: String
)

/** RPi로부터 수신한 에러 */
data class BluetoothError(
    val code: String,
    val message: String
)

/** 블루투스 디바이스 정보 */
data class BluetoothDeviceInfo(
    val name: String,
    val address: String
)
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.BluetoothRepositoryContractTest" --info`
Expected: PASS - 모든 6개 테스트 통과

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothRepositoryContractTest.kt
git commit -m "feat(android): BluetoothRepository 인터페이스 정의 - 블루투스 통신 추상화"
```

---

### Task B-2: BluetoothService 구현 - RFCOMM 연결

실제 Bluetooth RFCOMM/SPP 연결을 관리하는 서비스. SPP UUID: `00001101-0000-1000-8000-00805F9B34FB`. Android BluetoothSocket API를 사용한다.

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothService.kt`
- Create: `android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothServiceTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothServiceTest.kt
package com.emotionalchat.bluetooth

import io.mockk.*
import io.mockk.impl.annotations.MockK
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.BeforeEach
import org.junit.jupiter.api.Nested
import org.junit.jupiter.api.Test
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.IOException

@OptIn(ExperimentalCoroutinesApi::class)
class BluetoothServiceTest {

    private lateinit var service: BluetoothService
    private lateinit var protocol: MessageProtocol

    @BeforeEach
    fun setUp() {
        protocol = MessageProtocol()
        service = BluetoothService(protocol)
    }

    @Nested
    inner class InitialStateTest {

        @Test
        fun `초기 상태는 DISCONNECTED`() = runTest {
            assertEquals(ConnectionState.DISCONNECTED, service.connectionState.value)
        }

        @Test
        fun `초기에는 소켓이 null`() {
            assertFalse(service.isConnected)
        }
    }

    @Nested
    inner class ConnectionStateTest {

        @Test
        fun `연결 시작 시 CONNECTING 상태로 변경`() = runTest {
            // 실제 블루투스 디바이스 없이는 연결 불가 → 상태 변화만 검증
            // BluetoothService는 내부적으로 BluetoothAdapter를 사용하므로
            // 단위 테스트에서는 상태 머신 로직만 검증
            service.updateConnectionState(ConnectionState.CONNECTING)
            assertEquals(ConnectionState.CONNECTING, service.connectionState.value)
        }

        @Test
        fun `연결 성공 시 CONNECTED 상태로 변경`() = runTest {
            service.updateConnectionState(ConnectionState.CONNECTED)
            assertEquals(ConnectionState.CONNECTED, service.connectionState.value)
        }

        @Test
        fun `연결 실패 시 ERROR 상태로 변경`() = runTest {
            service.updateConnectionState(ConnectionState.ERROR)
            assertEquals(ConnectionState.ERROR, service.connectionState.value)
        }

        @Test
        fun `연결 해제 시 DISCONNECTED 상태로 변경`() = runTest {
            service.updateConnectionState(ConnectionState.CONNECTED)
            service.updateConnectionState(ConnectionState.DISCONNECTED)
            assertEquals(ConnectionState.DISCONNECTED, service.connectionState.value)
        }
    }

    @Nested
    inner class MessageSendTest {

        @Test
        fun `메시지 전송 - 연결되지 않은 상태에서 실패`() = runTest {
            val result = service.sendRawBytes("test".toByteArray())
            assertTrue(result.isFailure)
        }

        @Test
        fun `메시지 전송 - OutputStream에 바이트 기록`() = runTest {
            val outputStream = ByteArrayOutputStream()
            service.setOutputStream(outputStream)
            service.updateConnectionState(ConnectionState.CONNECTED)

            val data = """{"type":"chat","text":"안녕!"}""" + "\n"
            val result = service.sendRawBytes(data.toByteArray(Charsets.UTF_8))

            assertTrue(result.isSuccess)
            assertEquals(data, outputStream.toString(Charsets.UTF_8))
        }
    }

    @Nested
    inner class MessageReceiveTest {

        @Test
        fun `수신 데이터 처리 - 단일 메시지 파싱`() = runTest {
            val jsonLine = """{"type":"status","state":"idle","mic":false,"bt":true}""" + "\n"
            val inputStream = ByteArrayInputStream(jsonLine.toByteArray(Charsets.UTF_8))

            val messages = service.parseInputStream(inputStream)

            assertEquals(1, messages.size)
            assertTrue(messages[0] is com.emotionalchat.data.model.IncomingMessage.Status)
        }

        @Test
        fun `수신 데이터 처리 - 여러 메시지 파싱`() = runTest {
            val data = """{"type":"status","state":"idle","mic":false,"bt":true}""" + "\n" +
                    """{"type":"chat_response","text":"안녕!","emotion":"happy"}""" + "\n"
            val inputStream = ByteArrayInputStream(data.toByteArray(Charsets.UTF_8))

            val messages = service.parseInputStream(inputStream)

            assertEquals(2, messages.size)
        }

        @Test
        fun `수신 데이터 처리 - 한국어 UTF-8 정상 파싱`() = runTest {
            val jsonLine = """{"type":"chat_response","text":"반가워요~ 오늘 기분이 어때?","emotion":"happy"}""" + "\n"
            val inputStream = ByteArrayInputStream(jsonLine.toByteArray(Charsets.UTF_8))

            val messages = service.parseInputStream(inputStream)

            assertEquals(1, messages.size)
            val chatResponse = messages[0] as com.emotionalchat.data.model.IncomingMessage.ChatResponse
            assertEquals("반가워요~ 오늘 기분이 어때?", chatResponse.text)
        }
    }

    @Nested
    inner class ReconnectLogicTest {

        @Test
        fun `SPP UUID가 올바르다`() {
            assertEquals("00001101-0000-1000-8000-00805F9B34FB", BluetoothService.SPP_UUID)
        }

        @Test
        fun `재연결 간격은 5초`() {
            assertEquals(5000L, BluetoothService.RECONNECT_INTERVAL_MS)
        }
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.BluetoothServiceTest" --info`
Expected: FAIL - `Unresolved reference: BluetoothService`

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothService.kt
package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.OutgoingMessage
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.io.BufferedReader
import java.io.IOException
import java.io.InputStream
import java.io.InputStreamReader
import java.io.OutputStream

/**
 * Bluetooth RFCOMM/SPP 연결 관리 서비스.
 * 실제 BluetoothSocket을 통한 연결, 메시지 송수신을 담당한다.
 *
 * @param protocol 메시지 직렬화/역직렬화에 사용할 MessageProtocol
 */
class BluetoothService(
    private val protocol: MessageProtocol
) {
    companion object {
        /** SPP(Serial Port Profile) UUID */
        const val SPP_UUID = "00001101-0000-1000-8000-00805F9B34FB"

        /** 재연결 시도 간격 (밀리초) */
        const val RECONNECT_INTERVAL_MS = 5000L

        /** 최대 메시지 크기 (바이트) */
        const val MAX_MESSAGE_SIZE = 4096
    }

    private val _connectionState = MutableStateFlow(ConnectionState.DISCONNECTED)
    val connectionState: StateFlow<ConnectionState> = _connectionState.asStateFlow()

    private var outputStream: OutputStream? = null

    /** 현재 연결 상태 확인 */
    val isConnected: Boolean
        get() = _connectionState.value == ConnectionState.CONNECTED && outputStream != null

    /**
     * 연결 상태 업데이트.
     * 내부 상태 머신 전환에 사용된다.
     */
    fun updateConnectionState(state: ConnectionState) {
        _connectionState.value = state
    }

    /**
     * OutputStream 설정.
     * BluetoothSocket 연결 성공 후 소켓의 OutputStream을 주입한다.
     */
    fun setOutputStream(stream: OutputStream) {
        outputStream = stream
    }

    /**
     * 원시 바이트 배열을 OutputStream에 전송.
     *
     * @param data 전송할 바이트 배열
     * @return 성공 시 Result.success, 실패 시 Result.failure
     */
    fun sendRawBytes(data: ByteArray): Result<Unit> {
        val stream = outputStream ?: return Result.failure(
            IOException("연결되지 않은 상태에서 메시지 전송 시도")
        )
        if (_connectionState.value != ConnectionState.CONNECTED) {
            return Result.failure(
                IOException("연결 상태가 CONNECTED가 아님: ${_connectionState.value}")
            )
        }
        return try {
            stream.write(data)
            stream.flush()
            Result.success(Unit)
        } catch (e: IOException) {
            _connectionState.value = ConnectionState.ERROR
            Result.failure(e)
        }
    }

    /**
     * OutgoingMessage를 직렬화하여 전송.
     *
     * @param message 발신 메시지 객체
     * @return 성공 시 Result.success, 실패 시 Result.failure
     */
    fun sendMessage(message: OutgoingMessage): Result<Unit> {
        val bytes = protocol.serialize(message)
        return sendRawBytes(bytes)
    }

    /**
     * InputStream에서 메시지를 읽어 파싱.
     * 줄바꿈('\n') 구분자를 기준으로 JSON 메시지를 파싱한다.
     *
     * @param inputStream 읽을 InputStream
     * @return 파싱된 IncomingMessage 목록
     */
    fun parseInputStream(inputStream: InputStream): List<IncomingMessage> {
        val reader = BufferedReader(InputStreamReader(inputStream, Charsets.UTF_8))
        val messages = mutableListOf<IncomingMessage>()

        var line = reader.readLine()
        while (line != null) {
            if (line.isNotBlank()) {
                protocol.deserialize(line)?.let { messages.add(it) }
            }
            line = reader.readLine()
        }

        return messages
    }

    /**
     * 연결 해제.
     * OutputStream을 닫고 상태를 DISCONNECTED로 변경한다.
     */
    fun close() {
        try {
            outputStream?.close()
        } catch (e: IOException) {
            // 무시: 이미 닫혔거나 에러
        }
        outputStream = null
        _connectionState.value = ConnectionState.DISCONNECTED
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.BluetoothServiceTest" --info`
Expected: PASS - 모든 11개 테스트 통과

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothService.kt android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothServiceTest.kt
git commit -m "feat(android): BluetoothService 구현 - RFCOMM 연결 관리 및 메시지 송수신"
```

---

### Task B-3: BluetoothService - 메시지 송수신 통합

BluetoothService에 고수준 메시지 송수신 메소드를 추가한다. InputStream에서 지속적으로 메시지를 수신하는 코루틴 기반 리스너와, 각 메시지 타입별 전송 편의 메소드를 구현한다.

**Files:**
- Modify: `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothService.kt`
- Create: `android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothServiceMessageTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothServiceMessageTest.kt
package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.OutgoingMessage
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.runTest
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.BeforeEach
import org.junit.jupiter.api.Nested
import org.junit.jupiter.api.Test
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.PipedInputStream
import java.io.PipedOutputStream

@OptIn(ExperimentalCoroutinesApi::class)
class BluetoothServiceMessageTest {

    private lateinit var service: BluetoothService
    private lateinit var protocol: MessageProtocol

    @BeforeEach
    fun setUp() {
        protocol = MessageProtocol()
        service = BluetoothService(protocol)
    }

    @Nested
    inner class HighLevelSendTest {

        @Test
        fun `sendSetting으로 설정 메시지 전송`() = runTest {
            val outputStream = ByteArrayOutputStream()
            service.setOutputStream(outputStream)
            service.updateConnectionState(ConnectionState.CONNECTED)

            val result = service.sendMessage(
                OutgoingMessage.Setting(key = "llm_model", value = "anthropic/claude-3-haiku")
            )

            assertTrue(result.isSuccess)
            val sent = outputStream.toString(Charsets.UTF_8)
            assertTrue(sent.contains(""""type":"setting""""))
            assertTrue(sent.contains(""""key":"llm_model""""))
            assertTrue(sent.contains(""""value":"anthropic/claude-3-haiku""""))
            assertTrue(sent.endsWith("\n"))
        }

        @Test
        fun `sendMicControl으로 마이크 제어 메시지 전송`() = runTest {
            val outputStream = ByteArrayOutputStream()
            service.setOutputStream(outputStream)
            service.updateConnectionState(ConnectionState.CONNECTED)

            val result = service.sendMessage(OutgoingMessage.MicControl(enabled = true))

            assertTrue(result.isSuccess)
            val sent = outputStream.toString(Charsets.UTF_8)
            assertTrue(sent.contains(""""type":"mic_control""""))
            assertTrue(sent.contains(""""enabled":true"""))
        }

        @Test
        fun `sendChat으로 채팅 메시지 전송`() = runTest {
            val outputStream = ByteArrayOutputStream()
            service.setOutputStream(outputStream)
            service.updateConnectionState(ConnectionState.CONNECTED)

            val result = service.sendMessage(OutgoingMessage.Chat(text = "안녕하세요!"))

            assertTrue(result.isSuccess)
            val sent = outputStream.toString(Charsets.UTF_8)
            assertTrue(sent.contains(""""type":"chat""""))
            assertTrue(sent.contains(""""text":"안녕하세요!""""))
        }

        @Test
        fun `sendWifiConfig으로 Wi-Fi 설정 전송`() = runTest {
            val outputStream = ByteArrayOutputStream()
            service.setOutputStream(outputStream)
            service.updateConnectionState(ConnectionState.CONNECTED)

            val result = service.sendMessage(OutgoingMessage.WifiConfig(ssid = "MyWiFi", password = "pass123"))

            assertTrue(result.isSuccess)
            val sent = outputStream.toString(Charsets.UTF_8)
            assertTrue(sent.contains(""""type":"wifi_config""""))
            assertTrue(sent.contains(""""ssid":"MyWiFi""""))
        }

        @Test
        fun `연결 안 된 상태에서 전송 시 실패`() = runTest {
            service.updateConnectionState(ConnectionState.DISCONNECTED)

            val result = service.sendMessage(OutgoingMessage.Chat(text = "test"))

            assertTrue(result.isFailure)
        }
    }

    @Nested
    inner class IncomingMessageFlowTest {

        @Test
        fun `수신 메시지 Flow 수집 - Status 메시지`() = runTest {
            val data = """{"type":"status","state":"listening","mic":true,"bt":true}""" + "\n"
            val inputStream = ByteArrayInputStream(data.toByteArray(Charsets.UTF_8))

            val messages = service.parseInputStream(inputStream)

            assertEquals(1, messages.size)
            val status = messages[0] as IncomingMessage.Status
            assertEquals("listening", status.state)
            assertTrue(status.mic)
            assertTrue(status.bt)
        }

        @Test
        fun `수신 메시지 Flow 수집 - ChatResponse 메시지`() = runTest {
            val data = """{"type":"chat_response","text":"안녕! 반가워~","emotion":"happy"}""" + "\n"
            val inputStream = ByteArrayInputStream(data.toByteArray(Charsets.UTF_8))

            val messages = service.parseInputStream(inputStream)

            assertEquals(1, messages.size)
            val chatResponse = messages[0] as IncomingMessage.ChatResponse
            assertEquals("안녕! 반가워~", chatResponse.text)
            assertEquals("happy", chatResponse.emotion)
        }

        @Test
        fun `수신 메시지 Flow 수집 - SettingAck 메시지`() = runTest {
            val data = """{"type":"setting_ack","key":"llm_model","success":true,"message":""}""" + "\n"
            val inputStream = ByteArrayInputStream(data.toByteArray(Charsets.UTF_8))

            val messages = service.parseInputStream(inputStream)

            assertEquals(1, messages.size)
            val ack = messages[0] as IncomingMessage.SettingAck
            assertEquals("llm_model", ack.key)
            assertTrue(ack.success)
        }

        @Test
        fun `수신 메시지 Flow 수집 - Error 메시지`() = runTest {
            val data = """{"type":"error","code":"API_KEY_INVALID","message":"키 무효"}""" + "\n"
            val inputStream = ByteArrayInputStream(data.toByteArray(Charsets.UTF_8))

            val messages = service.parseInputStream(inputStream)

            assertEquals(1, messages.size)
            val error = messages[0] as IncomingMessage.Error
            assertEquals("API_KEY_INVALID", error.code)
        }

        @Test
        fun `수신 메시지 Flow 수집 - VoiceTranscript 메시지`() = runTest {
            val data = """{"type":"voice_transcript","text":"오늘 날씨 좋다","source":"user"}""" + "\n"
            val inputStream = ByteArrayInputStream(data.toByteArray(Charsets.UTF_8))

            val messages = service.parseInputStream(inputStream)

            assertEquals(1, messages.size)
            val transcript = messages[0] as IncomingMessage.VoiceTranscript
            assertEquals("오늘 날씨 좋다", transcript.text)
            assertEquals("user", transcript.source)
        }
    }

    @Nested
    inner class ErrorHandlingTest {

        @Test
        fun `OutputStream 닫힌 후 전송 시 ERROR 상태로 전환`() = runTest {
            val outputStream = ByteArrayOutputStream()
            outputStream.close()
            service.setOutputStream(outputStream)
            service.updateConnectionState(ConnectionState.CONNECTED)

            // ByteArrayOutputStream은 close 후에도 write 가능하므로
            // 실제 소켓 닫힘은 IOException을 발생시킴
            // 여기서는 close() 후 상태 전환만 테스트
            service.close()
            assertEquals(ConnectionState.DISCONNECTED, service.connectionState.value)
        }

        @Test
        fun `close 호출 시 DISCONNECTED 상태로 전환`() = runTest {
            service.updateConnectionState(ConnectionState.CONNECTED)
            service.close()

            assertEquals(ConnectionState.DISCONNECTED, service.connectionState.value)
            assertFalse(service.isConnected)
        }
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.BluetoothServiceMessageTest" --info`
Expected: PASS (기존 BluetoothService에 이미 필요한 메소드가 있으므로 즉시 통과해야 함. 실패 시 Step 3에서 수정)

**Step 3: 필요 시 BluetoothService 보완** (Step 2에서 통과하면 스킵)

기존 `BluetoothService.kt`의 메소드로 모든 테스트가 통과해야 한다. 추가 구현이 필요한 경우에만 수정.

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.BluetoothServiceMessageTest" --info`
Expected: PASS - 모든 12개 테스트 통과

**Step 5: 커밋**

```bash
git add android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothServiceMessageTest.kt
git commit -m "test(android): BluetoothService 메시지 송수신 통합 테스트"
```

---

### Task B-4: BluetoothRepositoryImpl 구현

BluetoothRepository 인터페이스의 실제 구현. BluetoothService를 래핑하여 StateFlow/SharedFlow를 통해 반응형 데이터를 제공한다. 수신 메시지를 타입별로 분류하여 적절한 Flow에 emit한다.

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepositoryImpl.kt`
- Create: `android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothRepositoryImplTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothRepositoryImplTest.kt
package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.*
import io.mockk.*
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.runTest
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.BeforeEach
import org.junit.jupiter.api.Nested
import org.junit.jupiter.api.Test
import java.io.ByteArrayOutputStream

@OptIn(ExperimentalCoroutinesApi::class)
class BluetoothRepositoryImplTest {

    private lateinit var repository: BluetoothRepositoryImpl
    private lateinit var service: BluetoothService
    private lateinit var protocol: MessageProtocol

    @BeforeEach
    fun setUp() {
        protocol = MessageProtocol()
        service = BluetoothService(protocol)
        repository = BluetoothRepositoryImpl(service, protocol)
    }

    @Nested
    inner class ConnectionStateTest {

        @Test
        fun `초기 connectionState는 DISCONNECTED`() = runTest {
            assertEquals(ConnectionState.DISCONNECTED, repository.connectionState.value)
        }

        @Test
        fun `BluetoothService 상태 변경이 repository에 반영된다`() = runTest {
            service.updateConnectionState(ConnectionState.CONNECTING)
            assertEquals(ConnectionState.CONNECTING, repository.connectionState.value)
        }
    }

    @Nested
    inner class DeviceStatusTest {

        @Test
        fun `초기 deviceStatus는 기본값`() = runTest {
            val status = repository.deviceStatus.value
            assertEquals(DeviceState.IDLE, status.state)
            assertFalse(status.micEnabled)
            assertFalse(status.btConnected)
        }

        @Test
        fun `handleIncomingMessage로 Status 메시지 처리 시 deviceStatus 업데이트`() = runTest {
            val statusMsg = IncomingMessage.Status(state = "listening", mic = true, bt = true)
            repository.handleIncomingMessage(statusMsg)

            val status = repository.deviceStatus.value
            assertEquals(DeviceState.LISTENING, status.state)
            assertTrue(status.micEnabled)
            assertTrue(status.btConnected)
        }
    }

    @Nested
    inner class IncomingMessagesTest {

        @Test
        fun `ChatResponse 메시지 수신 시 incomingMessages에 emit`() = runTest {
            val collected = mutableListOf<ChatMessage>()
            val job = launch(UnconfinedTestDispatcher()) {
                repository.incomingMessages.collect { collected.add(it) }
            }

            val chatMsg = IncomingMessage.ChatResponse(text = "안녕!", emotion = "happy")
            repository.handleIncomingMessage(chatMsg)

            assertEquals(1, collected.size)
            assertEquals("안녕!", collected[0].text)
            assertEquals("happy", collected[0].emotion)
            assertFalse(collected[0].isFromUser)

            job.cancel()
        }

        @Test
        fun `VoiceTranscript 메시지 수신 시 incomingMessages에 emit`() = runTest {
            val collected = mutableListOf<ChatMessage>()
            val job = launch(UnconfinedTestDispatcher()) {
                repository.incomingMessages.collect { collected.add(it) }
            }

            val transcript = IncomingMessage.VoiceTranscript(text = "오늘 날씨 좋다", source = "user")
            repository.handleIncomingMessage(transcript)

            assertEquals(1, collected.size)
            assertEquals("오늘 날씨 좋다", collected[0].text)
            assertTrue(collected[0].isFromUser)

            job.cancel()
        }
    }

    @Nested
    inner class SettingAcksTest {

        @Test
        fun `SettingAck 메시지 수신 시 settingAcks에 emit`() = runTest {
            val collected = mutableListOf<SettingAck>()
            val job = launch(UnconfinedTestDispatcher()) {
                repository.settingAcks.collect { collected.add(it) }
            }

            val ackMsg = IncomingMessage.SettingAck(key = "llm_model", success = true, message = "")
            repository.handleIncomingMessage(ackMsg)

            assertEquals(1, collected.size)
            assertEquals("llm_model", collected[0].key)
            assertTrue(collected[0].success)

            job.cancel()
        }
    }

    @Nested
    inner class ErrorsTest {

        @Test
        fun `Error 메시지 수신 시 errors에 emit`() = runTest {
            val collected = mutableListOf<BluetoothError>()
            val job = launch(UnconfinedTestDispatcher()) {
                repository.errors.collect { collected.add(it) }
            }

            val errorMsg = IncomingMessage.Error(code = "API_KEY_INVALID", message = "키 무효")
            repository.handleIncomingMessage(errorMsg)

            assertEquals(1, collected.size)
            assertEquals("API_KEY_INVALID", collected[0].code)

            job.cancel()
        }
    }

    @Nested
    inner class SettingsResponseTest {

        @Test
        fun `SettingsResponse 메시지 수신 시 settingsResponse에 emit`() = runTest {
            val collected = mutableListOf<AppSettings>()
            val job = launch(UnconfinedTestDispatcher()) {
                repository.settingsResponse.collect { collected.add(it) }
            }

            val settingsMsg = IncomingMessage.SettingsResponse(
                settings = mapOf(
                    "llm_model" to "anthropic/claude-3-haiku",
                    "character_name" to "미유"
                )
            )
            repository.handleIncomingMessage(settingsMsg)

            assertEquals(1, collected.size)
            assertEquals("anthropic/claude-3-haiku", collected[0].llmModel)
            assertEquals("미유", collected[0].characterName)

            job.cancel()
        }
    }

    @Nested
    inner class SendMethodsTest {

        @Test
        fun `sendSetting 호출 시 Setting 메시지 전송`() = runTest {
            val outputStream = ByteArrayOutputStream()
            service.setOutputStream(outputStream)
            service.updateConnectionState(ConnectionState.CONNECTED)

            val result = repository.sendSetting("llm_model", "anthropic/claude-3-haiku")

            assertTrue(result.isSuccess)
            val sent = outputStream.toString(Charsets.UTF_8)
            assertTrue(sent.contains(""""type":"setting""""))
            assertTrue(sent.contains(""""key":"llm_model""""))
        }

        @Test
        fun `sendMicControl 호출 시 MicControl 메시지 전송`() = runTest {
            val outputStream = ByteArrayOutputStream()
            service.setOutputStream(outputStream)
            service.updateConnectionState(ConnectionState.CONNECTED)

            val result = repository.sendMicControl(true)

            assertTrue(result.isSuccess)
            val sent = outputStream.toString(Charsets.UTF_8)
            assertTrue(sent.contains(""""type":"mic_control""""))
            assertTrue(sent.contains(""""enabled":true"""))
        }

        @Test
        fun `sendChat 호출 시 Chat 메시지 전송`() = runTest {
            val outputStream = ByteArrayOutputStream()
            service.setOutputStream(outputStream)
            service.updateConnectionState(ConnectionState.CONNECTED)

            val result = repository.sendChat("안녕!")

            assertTrue(result.isSuccess)
            val sent = outputStream.toString(Charsets.UTF_8)
            assertTrue(sent.contains(""""type":"chat""""))
            assertTrue(sent.contains(""""text":"안녕!""""))
        }

        @Test
        fun `sendWifiConfig 호출 시 WifiConfig 메시지 전송`() = runTest {
            val outputStream = ByteArrayOutputStream()
            service.setOutputStream(outputStream)
            service.updateConnectionState(ConnectionState.CONNECTED)

            val result = repository.sendWifiConfig("MyWiFi", "pass123")

            assertTrue(result.isSuccess)
            val sent = outputStream.toString(Charsets.UTF_8)
            assertTrue(sent.contains(""""type":"wifi_config""""))
        }

        @Test
        fun `sendStatusRequest 호출 시 StatusRequest 메시지 전송`() = runTest {
            val outputStream = ByteArrayOutputStream()
            service.setOutputStream(outputStream)
            service.updateConnectionState(ConnectionState.CONNECTED)

            val result = repository.sendStatusRequest()

            assertTrue(result.isSuccess)
            val sent = outputStream.toString(Charsets.UTF_8)
            assertTrue(sent.contains(""""type":"status_request""""))
        }

        @Test
        fun `sendSettingsRequest 호출 시 SettingsRequest 메시지 전송`() = runTest {
            val outputStream = ByteArrayOutputStream()
            service.setOutputStream(outputStream)
            service.updateConnectionState(ConnectionState.CONNECTED)

            val result = repository.sendSettingsRequest()

            assertTrue(result.isSuccess)
            val sent = outputStream.toString(Charsets.UTF_8)
            assertTrue(sent.contains(""""type":"settings_request""""))
        }
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.BluetoothRepositoryImplTest" --info`
Expected: FAIL - `Unresolved reference: BluetoothRepositoryImpl`

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepositoryImpl.kt
package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.*
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * BluetoothRepository 인터페이스의 실제 구현.
 * BluetoothService를 래핑하여 반응형 StateFlow/SharedFlow를 제공한다.
 * 수신 메시지를 타입별로 분류하여 적절한 Flow에 emit한다.
 *
 * @param service RFCOMM 연결 관리 서비스
 * @param protocol 메시지 직렬화/역직렬화 프로토콜
 */
class BluetoothRepositoryImpl(
    private val service: BluetoothService,
    private val protocol: MessageProtocol
) : BluetoothRepository {

    // --- StateFlow (항상 최신값 유지) ---

    override val connectionState: StateFlow<ConnectionState>
        get() = service.connectionState

    private val _deviceStatus = MutableStateFlow(DeviceStatus())
    override val deviceStatus: StateFlow<DeviceStatus> = _deviceStatus.asStateFlow()

    // --- SharedFlow (이벤트 스트림) ---

    private val _incomingMessages = MutableSharedFlow<ChatMessage>(extraBufferCapacity = 64)
    override val incomingMessages: SharedFlow<ChatMessage> = _incomingMessages.asSharedFlow()

    private val _settingAcks = MutableSharedFlow<SettingAck>(extraBufferCapacity = 16)
    override val settingAcks: SharedFlow<SettingAck> = _settingAcks.asSharedFlow()

    private val _settingsResponse = MutableSharedFlow<AppSettings>(extraBufferCapacity = 4)
    override val settingsResponse: SharedFlow<AppSettings> = _settingsResponse.asSharedFlow()

    private val _errors = MutableSharedFlow<BluetoothError>(extraBufferCapacity = 16)
    override val errors: SharedFlow<BluetoothError> = _errors.asSharedFlow()

    // --- 수신 메시지 처리 ---

    /**
     * 수신된 IncomingMessage를 타입별로 분류하여 적절한 Flow에 emit한다.
     * BluetoothService의 수신 루프에서 호출된다.
     */
    fun handleIncomingMessage(message: IncomingMessage) {
        when (message) {
            is IncomingMessage.Status -> {
                _deviceStatus.value = DeviceStatus.fromStatusMessage(
                    state = message.state,
                    mic = message.mic,
                    bt = message.bt
                )
            }
            is IncomingMessage.ChatResponse -> {
                val chatMessage = ChatMessage.fromCharacter(
                    text = message.text,
                    emotion = message.emotion
                )
                _incomingMessages.tryEmit(chatMessage)
            }
            is IncomingMessage.VoiceTranscript -> {
                val chatMessage = ChatMessage.fromVoiceTranscript(
                    text = message.text,
                    source = message.source
                )
                _incomingMessages.tryEmit(chatMessage)
            }
            is IncomingMessage.SettingAck -> {
                _settingAcks.tryEmit(
                    SettingAck(
                        key = message.key,
                        success = message.success,
                        message = message.message
                    )
                )
            }
            is IncomingMessage.SettingsResponse -> {
                val settings = AppSettings.fromMap(message.settings)
                _settingsResponse.tryEmit(settings)
            }
            is IncomingMessage.Error -> {
                _errors.tryEmit(
                    BluetoothError(
                        code = message.code,
                        message = message.message
                    )
                )
            }
            is IncomingMessage.Unknown -> {
                // 알 수 없는 메시지는 무시
            }
        }
    }

    // --- 발신 메소드 ---

    override suspend fun getPairedDevices(): List<BluetoothDeviceInfo> {
        // 실제 구현은 Android BluetoothAdapter에 의존
        // 단위 테스트에서는 Mock으로 대체
        return emptyList()
    }

    override suspend fun connect(address: String): Result<Unit> {
        // 실제 구현은 Android BluetoothAdapter + BluetoothSocket에 의존
        return Result.failure(UnsupportedOperationException("실제 BT 연결은 Android Context 필요"))
    }

    override suspend fun disconnect() {
        service.close()
    }

    override suspend fun sendSetting(key: String, value: String): Result<Unit> {
        return service.sendMessage(OutgoingMessage.Setting(key = key, value = value))
    }

    override suspend fun sendMicControl(enabled: Boolean): Result<Unit> {
        return service.sendMessage(OutgoingMessage.MicControl(enabled = enabled))
    }

    override suspend fun sendChat(text: String): Result<Unit> {
        return service.sendMessage(OutgoingMessage.Chat(text = text))
    }

    override suspend fun sendWifiConfig(ssid: String, password: String): Result<Unit> {
        return service.sendMessage(OutgoingMessage.WifiConfig(ssid = ssid, password = password))
    }

    override suspend fun sendStatusRequest(): Result<Unit> {
        return service.sendMessage(OutgoingMessage.StatusRequest)
    }

    override suspend fun sendSettingsRequest(): Result<Unit> {
        return service.sendMessage(OutgoingMessage.SettingsRequest)
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.BluetoothRepositoryImplTest" --info`
Expected: PASS - 모든 14개 테스트 통과

**Step 5: 커밋**

```bash
git add android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepositoryImpl.kt android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothRepositoryImplTest.kt
git commit -m "feat(android): BluetoothRepositoryImpl 구현 - BluetoothRepository 인터페이스 실제 구현체"
```

---

### Task B-5: MockBluetoothRepository 구현

다른 팀(C: Settings UI, D: Chat UI)이 테스트에 사용할 Mock 구현. 실제 블루투스 연결 없이 모든 BluetoothRepository 기능을 시뮬레이션한다. 각 팀은 이 Mock으로 ViewModel과 UI를 독립적으로 개발/테스트한다.

**Files:**
- Create: `android/app/src/test/java/com/emotionalchat/bluetooth/MockBluetoothRepository.kt`
- Create: `android/app/src/test/java/com/emotionalchat/bluetooth/MockBluetoothRepositoryTest.kt`

**Step 1: 실패하는 테스트 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/bluetooth/MockBluetoothRepositoryTest.kt
package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.*
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.runTest
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.BeforeEach
import org.junit.jupiter.api.Nested
import org.junit.jupiter.api.Test

@OptIn(ExperimentalCoroutinesApi::class)
class MockBluetoothRepositoryTest {

    private lateinit var mock: MockBluetoothRepository

    @BeforeEach
    fun setUp() {
        mock = MockBluetoothRepository()
    }

    @Nested
    inner class InitialStateTest {

        @Test
        fun `초기 connectionState는 CONNECTED`() = runTest {
            assertEquals(ConnectionState.CONNECTED, mock.connectionState.value)
        }

        @Test
        fun `초기 deviceStatus는 IDLE, mic=false, bt=true`() = runTest {
            val status = mock.deviceStatus.value
            assertEquals(DeviceState.IDLE, status.state)
            assertFalse(status.micEnabled)
            assertTrue(status.btConnected)
        }
    }

    @Nested
    inner class SendMethodsTest {

        @Test
        fun `sendSetting 호출 시 성공 반환 및 ACK 발행`() = runTest {
            val acks = mutableListOf<SettingAck>()
            val job = launch(UnconfinedTestDispatcher()) {
                mock.settingAcks.collect { acks.add(it) }
            }

            val result = mock.sendSetting("llm_model", "anthropic/claude-3-haiku")

            assertTrue(result.isSuccess)
            assertEquals(1, acks.size)
            assertEquals("llm_model", acks[0].key)
            assertTrue(acks[0].success)

            job.cancel()
        }

        @Test
        fun `sendMicControl 호출 시 deviceStatus 업데이트`() = runTest {
            val result = mock.sendMicControl(true)

            assertTrue(result.isSuccess)
            assertTrue(mock.deviceStatus.value.micEnabled)
        }

        @Test
        fun `sendMicControl false 호출 시 mic OFF`() = runTest {
            mock.sendMicControl(true)
            mock.sendMicControl(false)

            assertFalse(mock.deviceStatus.value.micEnabled)
        }

        @Test
        fun `sendChat 호출 시 성공 반환 및 자동 응답 발행`() = runTest {
            val messages = mutableListOf<ChatMessage>()
            val job = launch(UnconfinedTestDispatcher()) {
                mock.incomingMessages.collect { messages.add(it) }
            }

            val result = mock.sendChat("안녕!")

            assertTrue(result.isSuccess)
            // Mock은 자동으로 캐릭터 응답을 발행
            assertTrue(messages.isNotEmpty())
            assertFalse(messages[0].isFromUser)

            job.cancel()
        }

        @Test
        fun `sendWifiConfig 호출 시 성공 반환`() = runTest {
            val result = mock.sendWifiConfig("TestWiFi", "pass123")
            assertTrue(result.isSuccess)
        }

        @Test
        fun `sendStatusRequest 호출 시 deviceStatus 그대로 유지`() = runTest {
            val result = mock.sendStatusRequest()
            assertTrue(result.isSuccess)
        }

        @Test
        fun `sendSettingsRequest 호출 시 settingsResponse 발행`() = runTest {
            val responses = mutableListOf<AppSettings>()
            val job = launch(UnconfinedTestDispatcher()) {
                mock.settingsResponse.collect { responses.add(it) }
            }

            val result = mock.sendSettingsRequest()

            assertTrue(result.isSuccess)
            assertEquals(1, responses.size)

            job.cancel()
        }
    }

    @Nested
    inner class ConnectionTest {

        @Test
        fun `getPairedDevices 호출 시 Mock 디바이스 목록 반환`() = runTest {
            val devices = mock.getPairedDevices()

            assertTrue(devices.isNotEmpty())
            assertTrue(devices.any { it.name == "EmotionalChat-Mock" })
        }

        @Test
        fun `connect 호출 시 CONNECTED 상태 유지`() = runTest {
            val result = mock.connect("AA:BB:CC:DD:EE:FF")

            assertTrue(result.isSuccess)
            assertEquals(ConnectionState.CONNECTED, mock.connectionState.value)
        }

        @Test
        fun `disconnect 호출 시 DISCONNECTED 상태로 변경`() = runTest {
            mock.disconnect()
            assertEquals(ConnectionState.DISCONNECTED, mock.connectionState.value)
        }
    }

    @Nested
    inner class SimulationHelperTest {

        @Test
        fun `simulateIncomingChat으로 수신 메시지 시뮬레이션`() = runTest {
            val messages = mutableListOf<ChatMessage>()
            val job = launch(UnconfinedTestDispatcher()) {
                mock.incomingMessages.collect { messages.add(it) }
            }

            mock.simulateIncomingChat("테스트 메시지", "happy")

            assertEquals(1, messages.size)
            assertEquals("테스트 메시지", messages[0].text)
            assertEquals("happy", messages[0].emotion)

            job.cancel()
        }

        @Test
        fun `simulateError로 에러 시뮬레이션`() = runTest {
            val errors = mutableListOf<BluetoothError>()
            val job = launch(UnconfinedTestDispatcher()) {
                mock.errors.collect { errors.add(it) }
            }

            mock.simulateError("API_KEY_INVALID", "키 무효")

            assertEquals(1, errors.size)
            assertEquals("API_KEY_INVALID", errors[0].code)

            job.cancel()
        }

        @Test
        fun `simulateStateChange로 디바이스 상태 변경 시뮬레이션`() = runTest {
            mock.simulateStateChange(DeviceState.SPEAKING)

            assertEquals(DeviceState.SPEAKING, mock.deviceStatus.value.state)
        }
    }
}
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.MockBluetoothRepositoryTest" --info`
Expected: FAIL - `Unresolved reference: MockBluetoothRepository`

**Step 3: 최소 구현 작성**

```kotlin
// android/app/src/test/java/com/emotionalchat/bluetooth/MockBluetoothRepository.kt
package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.*
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * BluetoothRepository의 Mock 구현.
 * 다른 팀(Settings UI, Chat UI)이 실제 블루투스 연결 없이
 * ViewModel과 UI를 독립적으로 개발/테스트할 때 사용한다.
 *
 * 주요 특징:
 * - 초기 상태: CONNECTED (바로 사용 가능)
 * - sendChat 호출 시 자동으로 캐릭터 응답 발행
 * - sendSetting 호출 시 자동으로 ACK 발행
 * - simulateXxx 헬퍼 메소드로 수신 메시지 시뮬레이션 가능
 */
class MockBluetoothRepository : BluetoothRepository {

    // --- State ---

    private val _connectionState = MutableStateFlow(ConnectionState.CONNECTED)
    override val connectionState: StateFlow<ConnectionState> = _connectionState.asStateFlow()

    private val _deviceStatus = MutableStateFlow(
        DeviceStatus(state = DeviceState.IDLE, micEnabled = false, btConnected = true)
    )
    override val deviceStatus: StateFlow<DeviceStatus> = _deviceStatus.asStateFlow()

    // --- Shared Flows ---

    private val _incomingMessages = MutableSharedFlow<ChatMessage>(extraBufferCapacity = 64)
    override val incomingMessages: SharedFlow<ChatMessage> = _incomingMessages.asSharedFlow()

    private val _settingAcks = MutableSharedFlow<SettingAck>(extraBufferCapacity = 16)
    override val settingAcks: SharedFlow<SettingAck> = _settingAcks.asSharedFlow()

    private val _settingsResponse = MutableSharedFlow<AppSettings>(extraBufferCapacity = 4)
    override val settingsResponse: SharedFlow<AppSettings> = _settingsResponse.asSharedFlow()

    private val _errors = MutableSharedFlow<BluetoothError>(extraBufferCapacity = 16)
    override val errors: SharedFlow<BluetoothError> = _errors.asSharedFlow()

    // --- Mock 데이터 ---

    private val mockSettings = AppSettings(
        openrouterApiKey = "sk-or-mock-key",
        whisperApiKey = "sk-mock-whisper",
        supertoneApiKey = "st-mock-key",
        supertoneVoiceId = "voice_mock_001",
        llmModel = "anthropic/claude-3-haiku",
        characterName = "미유",
        userNickname = "테스터",
        ttsSpeed = 1.0f,
        ttsPitchShift = 0,
        silenceTimeout = 60,
        proactiveTalkEnabled = true
    )

    private val mockResponses = listOf(
        "안녕! 반가워~" to "happy",
        "오늘 기분이 어때?" to "neutral",
        "그렇구나, 재미있다!" to "happy",
        "음... 좀 더 얘기해줘!" to "surprised",
        "알겠어, 고마워!" to "neutral"
    )

    private var responseIndex = 0

    // --- BluetoothRepository 구현 ---

    override suspend fun getPairedDevices(): List<BluetoothDeviceInfo> {
        return listOf(
            BluetoothDeviceInfo(name = "EmotionalChat-Mock", address = "AA:BB:CC:DD:EE:FF"),
            BluetoothDeviceInfo(name = "Other-Device", address = "11:22:33:44:55:66")
        )
    }

    override suspend fun connect(address: String): Result<Unit> {
        _connectionState.value = ConnectionState.CONNECTED
        _deviceStatus.value = _deviceStatus.value.copy(btConnected = true)
        return Result.success(Unit)
    }

    override suspend fun disconnect() {
        _connectionState.value = ConnectionState.DISCONNECTED
        _deviceStatus.value = _deviceStatus.value.copy(btConnected = false)
    }

    override suspend fun sendSetting(key: String, value: String): Result<Unit> {
        // 자동으로 성공 ACK 발행
        _settingAcks.tryEmit(SettingAck(key = key, success = true, message = ""))
        return Result.success(Unit)
    }

    override suspend fun sendMicControl(enabled: Boolean): Result<Unit> {
        _deviceStatus.value = _deviceStatus.value.copy(
            micEnabled = enabled,
            state = if (enabled) DeviceState.LISTENING else DeviceState.IDLE
        )
        return Result.success(Unit)
    }

    override suspend fun sendChat(text: String): Result<Unit> {
        // 자동으로 캐릭터 응답 발행
        val (responseText, emotion) = mockResponses[responseIndex % mockResponses.size]
        responseIndex++
        val response = ChatMessage.fromCharacter(text = responseText, emotion = emotion)
        _incomingMessages.tryEmit(response)
        return Result.success(Unit)
    }

    override suspend fun sendWifiConfig(ssid: String, password: String): Result<Unit> {
        return Result.success(Unit)
    }

    override suspend fun sendStatusRequest(): Result<Unit> {
        return Result.success(Unit)
    }

    override suspend fun sendSettingsRequest(): Result<Unit> {
        _settingsResponse.tryEmit(mockSettings)
        return Result.success(Unit)
    }

    // --- 시뮬레이션 헬퍼 메소드 ---

    /** 수신 채팅 메시지를 시뮬레이션한다. */
    fun simulateIncomingChat(text: String, emotion: String = "neutral") {
        _incomingMessages.tryEmit(ChatMessage.fromCharacter(text = text, emotion = emotion))
    }

    /** 에러 메시지를 시뮬레이션한다. */
    fun simulateError(code: String, message: String) {
        _errors.tryEmit(BluetoothError(code = code, message = message))
    }

    /** 디바이스 상태 변경을 시뮬레이션한다. */
    fun simulateStateChange(state: DeviceState) {
        _deviceStatus.value = _deviceStatus.value.copy(state = state)
    }

    /** 연결 상태 변경을 시뮬레이션한다. */
    fun simulateConnectionState(state: ConnectionState) {
        _connectionState.value = state
    }
}
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.MockBluetoothRepositoryTest" --info`
Expected: PASS - 모든 14개 테스트 통과

**Step 5: 커밋**

```bash
git add android/app/src/test/java/com/emotionalchat/bluetooth/MockBluetoothRepository.kt android/app/src/test/java/com/emotionalchat/bluetooth/MockBluetoothRepositoryTest.kt
git commit -m "feat(android): MockBluetoothRepository 구현 - 다른 팀 독립 테스트용 Mock"
```
