# Android Critical/Major 이슈 수정 구현 플랜

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task.

**Goal:** 리뷰에서 발견된 Critical 3건 + Major 3건을 모두 수정하여 Integration Guide 준수율을 높인다.

**Architecture:** 프로토콜 계층(BtMessage, MessageProtocol)을 먼저 보강한 후, 통신 계층(BluetoothService, BluetoothRepository)에 실제 소켓 전송/수신 로직을 추가하고, 마지막으로 데이터 모델(AppSettings) + UI(SettingsScreen)에 누락된 14개 설정 키를 추가한다.

**Tech Stack:** Kotlin, Jetpack Compose, kotlinx.serialization, Coroutines/Flow, Android Bluetooth RFCOMM

---

## 수정 대상 이슈 목록

| ID | 심각도 | 제목 | 주요 파일 |
|----|--------|------|----------|
| C1 | 🔴 Critical | ping/pong Heartbeat 완전 부재 | BtMessage.kt, MessageProtocol.kt, BluetoothRepository.kt, IBluetoothRepository.kt |
| C2 | 🔴 Critical | 재연결 로직 없음 | BluetoothRepository.kt |
| C3 | 🔴 Critical | 소켓 전송 스텁 (prepareMessage 반환값 미사용) | BluetoothService.kt, BluetoothRepository.kt |
| M1 | 🟠 Major | 14개 설정 키 누락 (25개 중 11개만 매핑) | AppSettings.kt, SettingsScreen.kt |
| M2 | 🟠 Major | MessageParser 스트림 버퍼 처리 없음 | 신규: MessageParser.kt, BluetoothService.kt |
| M3 | 🟠 Major | deserialize() 알 수 없는 타입에 예외 발생 | MessageProtocol.kt |

---

## Task 1: Ping/Pong 메시지 타입 추가 (C1-1단계 + M3)

ping/pong 메시지 타입을 데이터 모델과 프로토콜에 추가하고, deserialize()의 예외 기반 흐름을 수정한다.

**Files:**
- Modify: `android/app/src/main/java/com/emotionalchat/data/model/BtMessage.kt`
- Modify: `android/app/src/main/java/com/emotionalchat/bluetooth/MessageProtocol.kt`
- Modify: `android/app/src/test/java/com/emotionalchat/bluetooth/MessageProtocolTest.kt`

**Step 1: BtMessage.kt에 Ping/Pong 타입 추가**

`OutgoingMessage` sealed class에 `Pong` data object 추가:
```kotlin
@Serializable
@SerialName("pong")
data object Pong : OutgoingMessage() {
    override val type: String = "pong"
}
```

`IncomingMessage` sealed class에 `Ping` data class 추가:
```kotlin
data object Ping : IncomingMessage()
```

`IncomingMessage.fromJson()`의 `when` 블록에 `"ping"` 분기 추가:
```kotlin
"ping" -> Ping
```

**Step 2: MessageProtocol.kt 수정**

`serialize()`의 `when` 블록에 `Pong` 분기 추가:
```kotlin
is OutgoingMessage.Pong -> buildJsonObject {
    put("type", "pong")
}
```

`deserialize()`의 `when` 블록에 `"ping"` 분기 추가:
```kotlin
"ping" -> IncomingMessage.Ping
```

`deserialize()`의 `else` 분기를 예외 대신 `Unknown` 반환으로 변경:
```kotlin
// 변경 전:
else -> throw IllegalArgumentException("알 수 없는 메시지 타입: $type")

// 변경 후:
else -> IncomingMessage.Unknown(jsonStr)
```

**Step 3: 테스트 추가**

`MessageProtocolTest.kt`에 다음 테스트 추가:
- `serialize_pong_generates_correct_json` — Pong → `{"type":"pong"}`
- `deserialize_ping_returns_ping_object` — `{"type":"ping"}` → IncomingMessage.Ping
- `deserialize_unknown_type_returns_unknown_instead_of_exception` — `{"type":"future_type"}` → IncomingMessage.Unknown

**Step 4: 테스트 실행**

```bash
cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.MessageProtocolTest" -q
```
Expected: 기존 테스트 + 신규 3개 전부 PASS

**Step 5: 커밋**

```bash
git add app/src/main/java/com/emotionalchat/data/model/BtMessage.kt \
       app/src/main/java/com/emotionalchat/bluetooth/MessageProtocol.kt \
       app/src/test/java/com/emotionalchat/bluetooth/MessageProtocolTest.kt
git commit -m "feat: add ping/pong message types and fix deserialize exception handling"
```

---

## Task 2: MessageParser 스트림 버퍼 처리 구현 (M2)

Bluetooth RFCOMM 소켓에서 받은 바이트 데이터를 `\n` 기준으로 분리하는 MessageParser를 구현한다.

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/bluetooth/MessageParser.kt`
- Create: `android/app/src/test/java/com/emotionalchat/bluetooth/MessageParserTest.kt`

**Step 1: MessageParser.kt 작성**

```kotlin
package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.IncomingMessage

/**
 * RFCOMM 소켓에서 수신된 데이터를 \n 기준으로 분리하여
 * 완성된 메시지만 반환하는 스트림 파서.
 *
 * Integration Guide 섹션 3.2 구현.
 */
class MessageParser(
    private val protocol: IMessageProtocol
) {
    private val buffer = StringBuilder()

    /**
     * 수신 데이터를 버퍼에 추가하고, 완성된 메시지(줄)를 파싱하여 반환한다.
     * 아직 \n이 없는 나머지 데이터는 버퍼에 보관한다.
     *
     * @param data 수신된 문자열 데이터 (일부 또는 전체)
     * @return 파싱 완료된 IncomingMessage 목록
     */
    fun feed(data: String): List<IncomingMessage> {
        buffer.append(data)
        val messages = mutableListOf<IncomingMessage>()

        while (true) {
            val idx = buffer.indexOf('\n')
            if (idx < 0) break

            val line = buffer.substring(0, idx).trim()
            buffer.delete(0, idx + 1)

            if (line.isNotEmpty()) {
                try {
                    messages.add(protocol.deserialize(line))
                } catch (e: Exception) {
                    // 파싱 실패 시 무시 (로깅은 추후 추가)
                }
            }
        }
        return messages
    }

    /**
     * 버퍼를 초기화한다.
     * 재연결 시 반드시 호출해야 한다.
     */
    fun reset() {
        buffer.clear()
    }
}
```

**Step 2: 테스트 작성**

`MessageParserTest.kt`:
- `feed_complete_line_returns_message` — `{"type":"ping"}\n` → [Ping]
- `feed_partial_data_buffers_until_newline` — `{"type":"pi` → [], `ng"}\n` → [Ping]
- `feed_multiple_messages_in_one_chunk` — `{"type":"ping"}\n{"type":"ping"}\n` → [Ping, Ping]
- `feed_incomplete_json_is_ignored` — `not_json\n` → []
- `reset_clears_buffer` — feed partial → reset → feed complete different message → correct parse
- `empty_lines_are_skipped` — `\n\n{"type":"ping"}\n` → [Ping]

**Step 3: 테스트 실행**

```bash
cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.MessageParserTest" -q
```
Expected: 6개 전부 PASS

**Step 4: 커밋**

```bash
git add app/src/main/java/com/emotionalchat/bluetooth/MessageParser.kt \
       app/src/test/java/com/emotionalchat/bluetooth/MessageParserTest.kt
git commit -m "feat: add MessageParser for stream buffer processing"
```

---

## Task 3: 소켓 전송 인프라 구현 (C3)

BluetoothService에 실제 소켓 쓰기/읽기 메서드를 추가하고, BluetoothRepository의 send* 메서드가 실제로 소켓에 데이터를 쓰도록 수정한다.

**Files:**
- Modify: `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothService.kt`
- Modify: `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt`
- Modify: `android/app/src/main/java/com/emotionalchat/bluetooth/IBluetoothRepository.kt`
- Modify: `android/app/src/test/java/com/emotionalchat/bluetooth/BluetoothRepositoryTest.kt`

**Step 1: BluetoothService에 소켓 관리 메서드 추가**

BluetoothService.kt에 다음 추가:
```kotlin
import android.bluetooth.BluetoothSocket
import java.io.InputStream
import java.io.OutputStream

// 필드 추가
private var socket: BluetoothSocket? = null
private var outputStream: OutputStream? = null
private var inputStream: InputStream? = null

/**
 * 소켓을 설정한다. connect 시 외부에서 소켓을 전달받는다.
 */
fun setSocket(socket: BluetoothSocket) {
    this.socket = socket
    this.outputStream = socket.outputStream
    this.inputStream = socket.inputStream
    updateConnectionState(ConnectionState.CONNECTED)
}

/**
 * 준비된 메시지를 소켓에 전송한다.
 * @throws IOException 소켓 쓰기 실패 시
 */
fun sendData(data: String) {
    val bytes = data.toByteArray(Charsets.UTF_8)
    if (bytes.size > MAX_MESSAGE_SIZE) {
        throw IllegalArgumentException("메시지 크기 초과: ${bytes.size} > $MAX_MESSAGE_SIZE")
    }
    outputStream?.write(bytes) ?: throw IllegalStateException("소켓이 연결되지 않음")
    outputStream?.flush()
}

/**
 * 소켓의 InputStream을 반환한다. 수신 루프용.
 */
fun getInputStream(): InputStream? = inputStream

/**
 * 소켓을 닫고 스트림을 정리한다.
 */
fun closeSocket() {
    try { inputStream?.close() } catch (_: Exception) {}
    try { outputStream?.close() } catch (_: Exception) {}
    try { socket?.close() } catch (_: Exception) {}
    inputStream = null
    outputStream = null
    socket = null
    updateConnectionState(ConnectionState.DISCONNECTED)
}
```

**Step 2: IBluetoothRepository에 sendPong 추가**

```kotlin
/** Pong 응답 전송 (heartbeat) */
suspend fun sendPong(): Result<Unit>
```

**Step 3: BluetoothRepository의 send* 메서드 수정**

모든 send* 메서드에서 `prepareMessage()`의 반환값을 `service.sendData()`로 전달:

```kotlin
override suspend fun sendSetting(key: String, value: String): Result<Unit> {
    return try {
        val data = service.prepareMessage(
            OutgoingMessage.Setting(key = key, value = value)
        )
        service.sendData(data)
        Result.success(Unit)
    } catch (e: Exception) {
        Result.failure(e)
    }
}
```

같은 패턴으로 모든 send 메서드 수정 (sendMicControl, sendChat, sendWifiConfig, sendStatusRequest, sendSettingsRequest).

`sendPong()` 신규 추가:
```kotlin
override suspend fun sendPong(): Result<Unit> {
    return try {
        val data = service.prepareMessage(OutgoingMessage.Pong)
        service.sendData(data)
        Result.success(Unit)
    } catch (e: Exception) {
        Result.failure(e)
    }
}
```

**Step 4: processReceivedLine에 Ping 처리 추가**

`BluetoothRepository.processReceivedLine()`의 `when` 블록에:
```kotlin
is IncomingMessage.Ping -> {
    // 서버 ping에 즉시 pong 응답
    sendPong()
}
```

**Step 5: 기존 테스트 수정 + 신규 테스트 추가**

`BluetoothRepositoryTest.kt`에서:
- 기존 send* 테스트들이 Mock BluetoothService를 사용하므로, `sendData()` 호출을 verify하도록 업데이트
- `processReceivedLine_ping_sends_pong` 테스트 추가
- `sendPong_sends_correct_data` 테스트 추가

**Step 6: 테스트 실행**

```bash
cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.*" -q
```
Expected: 전부 PASS

**Step 7: 커밋**

```bash
git add app/src/main/java/com/emotionalchat/bluetooth/BluetoothService.kt \
       app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt \
       app/src/main/java/com/emotionalchat/bluetooth/IBluetoothRepository.kt \
       app/src/test/java/com/emotionalchat/bluetooth/BluetoothRepositoryTest.kt
git commit -m "feat: implement socket send infrastructure and ping/pong auto-response"
```

---

## Task 4: 재연결 로직 구현 (C2)

지수 백오프 재연결 관리자를 구현하고, BluetoothRepository의 connect/disconnect 흐름에 통합한다.

**Files:**
- Create: `android/app/src/main/java/com/emotionalchat/bluetooth/ReconnectionManager.kt`
- Modify: `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt`
- Modify: `android/app/src/main/java/com/emotionalchat/bluetooth/IBluetoothRepository.kt`
- Create: `android/app/src/test/java/com/emotionalchat/bluetooth/ReconnectionManagerTest.kt`

**Step 1: ReconnectionManager.kt 작성**

```kotlin
package com.emotionalchat.bluetooth

import kotlinx.coroutines.*
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlin.math.min

/**
 * 블루투스 재연결 관리자.
 * Integration Guide 섹션 10.2 구현.
 *
 * 지수 백오프: 2초 → 4초 → 8초 → 16초 → 최대 30초
 * 최대 재시도: 10회
 */
class ReconnectionManager(
    private val scope: CoroutineScope,
    private val onReconnectAttempt: suspend () -> Result<Unit>,
    private val onReconnected: suspend () -> Unit,
    private val onMaxRetriesExceeded: () -> Unit
) {
    private var retryCount = 0
    private val maxRetries = 10
    private val baseDelayMs = 2000L  // 2초

    private var reconnectJob: Job? = null

    private val _isReconnecting = MutableStateFlow(false)
    val isReconnecting: StateFlow<Boolean> = _isReconnecting.asStateFlow()

    /**
     * 재연결 시도를 시작한다.
     * 이미 재연결 중이면 무시한다.
     */
    fun scheduleReconnect() {
        if (reconnectJob?.isActive == true) return

        if (retryCount >= maxRetries) {
            _isReconnecting.value = false
            onMaxRetriesExceeded()
            return
        }

        _isReconnecting.value = true
        val delay = min(baseDelayMs * (1L shl retryCount), 30000L)
        retryCount++

        reconnectJob = scope.launch {
            delay(delay)
            val result = onReconnectAttempt()
            if (result.isSuccess) {
                onConnected()
            } else {
                scheduleReconnect()
            }
        }
    }

    /**
     * 연결 성공 시 호출. 카운터를 리셋한다.
     */
    fun onConnected() {
        retryCount = 0
        _isReconnecting.value = false
        reconnectJob?.cancel()
        scope.launch { onReconnected() }
    }

    /**
     * 재연결 시도를 중단한다.
     */
    fun cancel() {
        reconnectJob?.cancel()
        retryCount = 0
        _isReconnecting.value = false
    }

    /** 현재 재시도 횟수 (테스트용) */
    fun getRetryCount(): Int = retryCount
}
```

**Step 2: IBluetoothRepository에 reconnecting 상태 추가**

```kotlin
/** 재연결 시도 중 여부 */
val isReconnecting: StateFlow<Boolean>
```

**Step 3: BluetoothRepository에 ReconnectionManager 통합**

BluetoothRepository에 다음 추가:
- `ReconnectionManager` 인스턴스 생성 (CoroutineScope 주입 필요)
- `MessageParser` 인스턴스 필드
- connect() 성공 시 `reconnectionManager.onConnected()` + 수신 루프 시작
- disconnect() 시 `reconnectionManager.cancel()` + 소켓 정리
- 연결 끊김 감지 시 `reconnectionManager.scheduleReconnect()` 호출
- 재연결 성공 시: `messageParser.reset()` + `sendStatusRequest()` + `sendSettingsRequest()`

**Step 4: 테스트 작성**

`ReconnectionManagerTest.kt`:
- `initial_state_is_not_reconnecting` — isReconnecting == false
- `schedule_reconnect_sets_reconnecting_true`
- `on_connected_resets_retry_count_and_stops_reconnecting`
- `max_retries_exceeded_calls_callback`
- `exponential_backoff_delays_correctly` — 1차=2s, 2차=4s, 3차=8s 확인 (테스트에서는 delay mocking)
- `cancel_stops_reconnection`

**Step 5: 테스트 실행**

```bash
cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.ReconnectionManagerTest" -q
```
Expected: 6개 전부 PASS

**Step 6: 전체 bluetooth 테스트 실행**

```bash
cd android && ./gradlew test --tests "com.emotionalchat.bluetooth.*" -q
```
Expected: 전부 PASS

**Step 7: 커밋**

```bash
git add app/src/main/java/com/emotionalchat/bluetooth/ReconnectionManager.kt \
       app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt \
       app/src/main/java/com/emotionalchat/bluetooth/IBluetoothRepository.kt \
       app/src/test/java/com/emotionalchat/bluetooth/ReconnectionManagerTest.kt
git commit -m "feat: implement exponential backoff reconnection manager"
```

---

## Task 5: 누락 설정 14개 추가 — AppSettings 데이터 모델 (M1-1단계)

AppSettings에 14개 누락된 설정 필드를 추가하고, toSettingPairs/toMap/fromMap을 업데이트한다.

**Files:**
- Modify: `android/app/src/main/java/com/emotionalchat/data/model/AppSettings.kt`
- Modify: `android/app/src/test/java/com/emotionalchat/data/repository/SettingsRepositoryTest.kt` (fromMap/toMap 테스트 업데이트)

**Step 1: AppSettings.kt에 14개 필드 추가**

`data class AppSettings`에 다음 필드 추가 (기존 필드 아래):

```kotlin
// LLM 추가
val llmTemperature: Float = 0.8f,
val llmMaxTokens: Int = 500,

// TTS 추가
val ttsModel: String = "sona_speech_2",
val ttsDefaultStyle: String = "neutral",
val ttsPitchVariance: Float = 1.0f,

// STT
val sttLanguage: String = "ko",
val sttVadAggressiveness: Int = 2,
val sttSilenceThresholdMs: Int = 800,
val sttMaxRecordingSeconds: Int = 30,

// 대화 추가
val proactiveTalkMinDelay: Int = 30,
val proactiveTalkMaxDelay: Int = 120,
val contextWindowSize: Int = 20,
val memoryExtractionInterval: Int = 5,
val evolutionInterval: Int = 10
```

**Step 2: toSettingPairs()에 14개 키 추가**

```kotlin
"llm_temperature" to llmTemperature.toString(),
"llm_max_tokens" to llmMaxTokens.toString(),
"tts_model" to ttsModel,
"tts_default_style" to ttsDefaultStyle,
"tts_pitch_variance" to ttsPitchVariance.toString(),
"stt_language" to sttLanguage,
"stt_vad_aggressiveness" to sttVadAggressiveness.toString(),
"stt_silence_threshold_ms" to sttSilenceThresholdMs.toString(),
"stt_max_recording_seconds" to sttMaxRecordingSeconds.toString(),
"proactive_talk_min_delay" to proactiveTalkMinDelay.toString(),
"proactive_talk_max_delay" to proactiveTalkMaxDelay.toString(),
"context_window_size" to contextWindowSize.toString(),
"memory_extraction_interval" to memoryExtractionInterval.toString(),
"evolution_interval" to evolutionInterval.toString()
```

**Step 3: toMap()에도 14개 추가** (toSettingPairs와 동일 키-값)

**Step 4: fromMap()에도 14개 매핑 추가**

```kotlin
llmTemperature = map["llm_temperature"]?.toFloatOrNull() ?: defaults.llmTemperature,
llmMaxTokens = map["llm_max_tokens"]?.toIntOrNull() ?: defaults.llmMaxTokens,
ttsModel = map["tts_model"] ?: defaults.ttsModel,
ttsDefaultStyle = map["tts_default_style"] ?: defaults.ttsDefaultStyle,
ttsPitchVariance = map["tts_pitch_variance"]?.toFloatOrNull() ?: defaults.ttsPitchVariance,
sttLanguage = map["stt_language"] ?: defaults.sttLanguage,
sttVadAggressiveness = map["stt_vad_aggressiveness"]?.toIntOrNull() ?: defaults.sttVadAggressiveness,
sttSilenceThresholdMs = map["stt_silence_threshold_ms"]?.toIntOrNull() ?: defaults.sttSilenceThresholdMs,
sttMaxRecordingSeconds = map["stt_max_recording_seconds"]?.toIntOrNull() ?: defaults.sttMaxRecordingSeconds,
proactiveTalkMinDelay = map["proactive_talk_min_delay"]?.toIntOrNull() ?: defaults.proactiveTalkMinDelay,
proactiveTalkMaxDelay = map["proactive_talk_max_delay"]?.toIntOrNull() ?: defaults.proactiveTalkMaxDelay,
contextWindowSize = map["context_window_size"]?.toIntOrNull() ?: defaults.contextWindowSize,
memoryExtractionInterval = map["memory_extraction_interval"]?.toIntOrNull() ?: defaults.memoryExtractionInterval,
evolutionInterval = map["evolution_interval"]?.toIntOrNull() ?: defaults.evolutionInterval
```

**Step 5: 테스트 실행**

```bash
cd android && ./gradlew test -q
```
Expected: 모든 기존 테스트 PASS (AppSettings는 기본값이 있으므로 하위 호환)

**Step 6: 커밋**

```bash
git add app/src/main/java/com/emotionalchat/data/model/AppSettings.kt \
       app/src/test/java/com/emotionalchat/data/repository/SettingsRepositoryTest.kt
git commit -m "feat: add 14 missing settings fields to AppSettings model"
```

---

## Task 6: 누락 설정 14개 추가 — SettingsScreen UI (M1-2단계)

SettingsScreen에 누락된 14개 설정에 대한 UI 섹션을 추가한다. 가이드 권장 섹션 구조(AI 모델, 음성/TTS, STT)에 맞게 재구성한다.

**Files:**
- Modify: `android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt`

**Step 1: 섹션 3 "API 설정" 뒤에 "AI 모델" 섹션 추가**

새 `item` 블록:
```kotlin
// 섹션: AI 모델
item {
    SettingsSection(title = "AI 모델") {
        SettingsSliderRow(
            label = "창의성 (Temperature)",
            value = currentSettings.llmTemperature,
            valueRange = 0.0f..1.0f,
            steps = 9,
            valueLabel = String.format("%.1f", currentSettings.llmTemperature),
            onValueChange = {
                val rounded = Math.round(it * 10f) / 10f
                onSettingChange("llm_temperature", rounded.toString())
            }
        )
        Spacer(modifier = Modifier.height(8.dp))
        SettingsSliderRow(
            label = "최대 응답 토큰",
            value = currentSettings.llmMaxTokens.toFloat(),
            valueRange = 100f..4000f,
            steps = 38,
            valueLabel = "${currentSettings.llmMaxTokens}",
            onValueChange = {
                onSettingChange("llm_max_tokens", it.toInt().toString())
            }
        )
    }
}
```

**Step 2: "음성 합성 (TTS)" 섹션 추가**

기존 "대화 설정"에서 TTS 관련(tts_speed, tts_pitch_shift)을 제거하고 새 섹션으로 이동:

```kotlin
// 섹션: 음성 합성 (TTS)
item {
    SettingsSection(title = "음성 합성 (TTS)") {
        SettingsTextField(
            label = "TTS 모델",
            value = currentSettings.ttsModel,
            onValueChange = { onSettingChange("tts_model", it) }
        )
        SettingsTextField(
            label = "기본 음성 스타일",
            value = currentSettings.ttsDefaultStyle,
            onValueChange = { onSettingChange("tts_default_style", it) }
        )
        Spacer(modifier = Modifier.height(8.dp))
        SettingsSliderRow(
            label = "TTS 속도",
            value = currentSettings.ttsSpeed,
            valueRange = 0.5f..2.0f,
            steps = 14,
            valueLabel = String.format("%.1f", currentSettings.ttsSpeed),
            onValueChange = {
                val rounded = Math.round(it * 10f) / 10f
                onSettingChange("tts_speed", rounded.toString())
            }
        )
        Spacer(modifier = Modifier.height(8.dp))
        SettingsSliderRow(
            label = "TTS 음높이",
            value = currentSettings.ttsPitchShift.toFloat(),
            valueRange = -12f..12f,
            steps = 23,
            valueLabel = "${currentSettings.ttsPitchShift}",
            onValueChange = {
                onSettingChange("tts_pitch_shift", it.toInt().toString())
            }
        )
        Spacer(modifier = Modifier.height(8.dp))
        SettingsSliderRow(
            label = "음정 변화폭",
            value = currentSettings.ttsPitchVariance,
            valueRange = 0.0f..2.0f,
            steps = 19,
            valueLabel = String.format("%.1f", currentSettings.ttsPitchVariance),
            onValueChange = {
                val rounded = Math.round(it * 10f) / 10f
                onSettingChange("tts_pitch_variance", rounded.toString())
            }
        )
    }
}
```

**Step 3: "음성 인식 (STT)" 섹션 추가**

```kotlin
// 섹션: 음성 인식 (STT)
item {
    SettingsSection(title = "음성 인식 (STT)") {
        SettingsTextField(
            label = "인식 언어",
            value = currentSettings.sttLanguage,
            onValueChange = { onSettingChange("stt_language", it) }
        )
        Spacer(modifier = Modifier.height(8.dp))
        SettingsSliderRow(
            label = "VAD 민감도",
            value = currentSettings.sttVadAggressiveness.toFloat(),
            valueRange = 0f..3f,
            steps = 2,
            valueLabel = "${currentSettings.sttVadAggressiveness}",
            onValueChange = {
                onSettingChange("stt_vad_aggressiveness", it.toInt().toString())
            }
        )
        Spacer(modifier = Modifier.height(8.dp))
        SettingsSliderRow(
            label = "무음 판단 시간",
            value = currentSettings.sttSilenceThresholdMs.toFloat(),
            valueRange = 300f..2000f,
            steps = 16,
            valueLabel = "${currentSettings.sttSilenceThresholdMs}ms",
            onValueChange = {
                onSettingChange("stt_silence_threshold_ms", it.toInt().toString())
            }
        )
        Spacer(modifier = Modifier.height(8.dp))
        SettingsSliderRow(
            label = "최대 녹음 시간",
            value = currentSettings.sttMaxRecordingSeconds.toFloat(),
            valueRange = 5f..120f,
            steps = 22,
            valueLabel = "${currentSettings.sttMaxRecordingSeconds}초",
            onValueChange = {
                onSettingChange("stt_max_recording_seconds", it.toInt().toString())
            }
        )
    }
}
```

**Step 4: "대화 설정" 섹션에 3개 누락 필드 추가 + TTS 필드 제거**

기존 "대화 설정"에서 TTS 속도/음높이 슬라이더를 제거하고, 다음 필드 추가:

```kotlin
// 선제 대화 최소 대기 시간
SettingsSliderRow(
    label = "선제 대화 최소 대기",
    value = currentSettings.proactiveTalkMinDelay.toFloat(),
    valueRange = 10f..300f,
    steps = 28,
    valueLabel = "${currentSettings.proactiveTalkMinDelay}초",
    onValueChange = {
        onSettingChange("proactive_talk_min_delay", it.toInt().toString())
    }
)

// 선제 대화 최대 대기 시간
SettingsSliderRow(
    label = "선제 대화 최대 대기",
    value = currentSettings.proactiveTalkMaxDelay.toFloat(),
    valueRange = 30f..600f,
    steps = 56,
    valueLabel = "${currentSettings.proactiveTalkMaxDelay}초",
    onValueChange = {
        onSettingChange("proactive_talk_max_delay", it.toInt().toString())
    }
)

// 단기 기억 대화 수
SettingsSliderRow(
    label = "단기 기억 대화 수",
    value = currentSettings.contextWindowSize.toFloat(),
    valueRange = 5f..50f,
    steps = 44,
    valueLabel = "${currentSettings.contextWindowSize}",
    onValueChange = {
        onSettingChange("context_window_size", it.toInt().toString())
    }
)

// 기억 추출 주기
SettingsSliderRow(
    label = "기억 추출 주기",
    value = currentSettings.memoryExtractionInterval.toFloat(),
    valueRange = 3f..20f,
    steps = 16,
    valueLabel = "${currentSettings.memoryExtractionInterval}턴",
    onValueChange = {
        onSettingChange("memory_extraction_interval", it.toInt().toString())
    }
)

// 캐릭터 진화 주기
SettingsSliderRow(
    label = "캐릭터 진화 주기",
    value = currentSettings.evolutionInterval.toFloat(),
    valueRange = 5f..50f,
    steps = 44,
    valueLabel = "${currentSettings.evolutionInterval}턴",
    onValueChange = {
        onSettingChange("evolution_interval", it.toInt().toString())
    }
)
```

**Step 5: 빌드 확인**

```bash
cd android && ./gradlew assembleDebug -q
```
Expected: BUILD SUCCESSFUL

**Step 6: 전체 테스트 실행**

```bash
cd android && ./gradlew test -q
```
Expected: 전부 PASS

**Step 7: 커밋**

```bash
git add app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt
git commit -m "feat: add 14 missing settings to SettingsScreen with proper section structure"
```

---

## Task 7: 전체 빌드 검증 + E2E 테스트 (최종)

모든 수정사항이 통합된 상태에서 전체 빌드, 테스트, 디바이스 설치를 검증한다.

**Step 1: 전체 단위 테스트 실행**

```bash
cd android && ./gradlew test -q
```
Expected: 기존 127개 + 신규 테스트 전부 PASS

**Step 2: 릴리즈 빌드**

```bash
cd android && ./gradlew assembleDebug
```
Expected: BUILD SUCCESSFUL

**Step 3: 디바이스 설치 및 기본 동작 확인**

- 앱 설치 + 실행
- 채팅 화면 정상 표시
- 설정 화면 진입 → 새로 추가된 섹션(AI 모델, 음성 합성, 음성 인식) 확인
- 14개 새 설정 슬라이더/입력 필드 동작 확인

**Step 4: 커밋 (필요 시)**

이전 Task에서 이미 커밋 완료. 추가 수정이 있을 경우에만 커밋.
