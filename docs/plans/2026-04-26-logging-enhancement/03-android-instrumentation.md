# Phase 3 — 안드로이드 앱 모듈 계측

선행 문서: [`00-overview.md`](00-overview.md), [`01-cross-cutting-infra.md`](01-cross-cutting-infra.md)
작업량: 2일 / 신규 파일 3개(Phase 1과 중복) / 수정 파일 8개
의존성: Phase 1의 `PerfLog.kt`/`LogContext.kt`/`FileLogger.kt`/`BtMessage.kt(reqId/serverSendTs 필드)` 완료

## 0. 산출물 체크리스트

- [ ] `MessageProtocol.kt` — `req_id`/`server_send_ts` deserialize, `OutgoingMessage`에 `reqId`/`clientSendTs` 직렬화 (+25줄)
- [ ] `BluetoothRepository.kt` — `startReceiveLoop`/`processIncomingMessage`/`sendMessageInternal` stage 계측 (+50줄)
- [ ] `BluetoothService.kt` — `sendData` write elapsed 측정 (+15줄)
- [ ] `MessageParser.kt` — `feed()` elapsed 측정 (+15줄)
- [ ] `ChatViewModel.kt` — `collectIncomingMessages`/`sendMessage` 계측 (+25줄)
- [ ] `ChatRepository.kt` — `addOrUpdateByServerId` 계측 (+10줄)
- [ ] `ChatScreen.kt` — `Choreographer` 첫 프레임 측정 (+15줄)
- [ ] `AudioStreamManager.kt` — 청크 송신 throttled timing (+15줄)
- [ ] `MainActivity.kt` — `FileLogger.init` (Phase 1과 합쳐 +10줄)

---

## 1. stage 카탈로그 (안드로이드 측)

| stage | 발생처 | 레벨 | 빈도 | 비고 |
|-------|--------|------|------|------|
| `android_recv_socket` | BluetoothRepository.startReceiveLoop 1 read 처리 | DEBUG | per-msg | bytes_read, conn_age |
| `android_parse` | MessageParser.feed | DEBUG | per-msg | msgs_count |
| `android_deserialize` | MessageProtocol.deserialize | DEBUG | per-msg | type |
| `android_route` | BluetoothRepository.processIncomingMessage | DEBUG | per-msg | type |
| `android_emit` | _incomingMessages.emit | DEBUG | per-msg | subscribers |
| `android_collect` | ChatViewModel.collectIncomingMessages 콜백 | DEBUG | per-msg | – |
| `android_state_update` | ChatRepository.addOrUpdateByServerId | DEBUG | per-msg | total_messages |
| `android_first_frame` | ChatScreen LaunchedEffect + Choreographer | INFO | per-msg | – |
| `e2e_total` | server_send_ts → android_first_frame | INFO | per-msg | server-client elapsed |
| **송신** | | | | |
| `android_send_chat` | ChatViewModel.sendMessage 외곽 | INFO | per-send | text_len |
| `android_send_serialize` | MessageProtocol.serialize | DEBUG | per-send | size |
| `android_send_write` | BluetoothService.sendData(write+flush) | INFO | per-send | bytes |
| `android_send_rtt` | sendMessage 시작 ~ 서버 ack 수신 | INFO | per-send | – |
| **오디오** | | | | |
| `android_audio_chunk_send` | AudioStreamManager onChunk → sendAudioChunk | TRACE(throttled) | N/turn | seq, dataLen — 1초당 집계 |
| `android_audio_stream_start` | AudioStreamManager 발화 시작 → sendAudioStreamStart | INFO | 1/turn | – |
| `android_audio_stream_stop` | AudioStreamManager 침묵 → sendAudioStreamStop | INFO | 1/turn | total_chunks, duration |
| **앱 라이프사이클** | | | | |
| `app_boot` | MainActivity.onCreate 외곽 | INFO | 1/launch | – |
| `app_bt_connect` | ChatViewModel.connect 외곽 | INFO | per-attempt | address, success |
| `app_bt_disconnect` | disconnect | INFO | per-attempt | – |

총 stage 종류 ~17개. 한 수신 turn에서 발생: 8개. 한 송신 turn: 4개.

---

## 2. 모듈별 상세 변경

### 2.1 `MessageProtocol.kt` (+25줄)

#### Json 인스턴스 검증 및 명시
```kotlin
private val json = Json {
    ignoreUnknownKeys = true   // ← 서버 신규 필드(req_id/server_send_ts) 미인식 빌드 호환
    encodeDefaults = false     // 클라이언트 송신 시 null 필드는 생략
    coerceInputValues = true
}
```

#### `deserialize()` 변경
```kotlin
override fun deserialize(jsonStr: String): IncomingMessage {
    val recvTsMs = System.currentTimeMillis()
    val element = json.parseToJsonElement(jsonStr)
    val obj = element.jsonObject
    val type = obj["type"]?.jsonPrimitive?.content ?: throw IllegalArgumentException("type 누락")
    val reqId = obj["req_id"]?.jsonPrimitive?.contentOrNull
    val serverSendTs = obj["server_send_ts"]?.jsonPrimitive?.longOrNull

    val result: IncomingMessage = when (type) {
        "conversation_entry" -> json.decodeFromJsonElement<IncomingMessage.ConversationEntry>(element)
            .copy(reqId = reqId, serverSendTs = serverSendTs, clientRecvTs = recvTsMs)
        "chat_response" -> ...
        ...
    }
    Log.d(TAG, "req_id=${reqId ?: "-"} stage=android_deserialize type=$type recv_ts=$recvTsMs")
    FileLogger.appendAsync("BTMessageProtocol req_id=${reqId ?: "-"} stage=android_deserialize type=$type")
    return result
}
```

#### `IncomingMessage` 모든 서브클래스에 `clientRecvTs: Long? = null` 추가 (Phase 1에서 reqId/serverSendTs는 이미 추가됨)

#### `OutgoingMessage` 모두에 `reqId`/`clientSendTs` 옵션 필드 추가
```kotlin
@Serializable
sealed class OutgoingMessage {
    @Serializable @SerialName("chat")
    data class Chat(
        val text: String,
        @SerialName("req_id") val reqId: String? = null,
        @SerialName("client_send_ts") val clientSendTs: Long? = null,
    ) : OutgoingMessage()

    @Serializable @SerialName("audio_chunk")
    data class AudioChunk(
        val data: String,
        val seq: Int,
        @SerialName("req_id") val reqId: String? = null,
        @SerialName("client_send_ts") val clientSendTs: Long? = null,
    ) : OutgoingMessage()
    // ...
}
```

#### `serialize()` 변경
호출 측에서 reqId/clientSendTs를 자동 채워줌 (BluetoothRepository에서):
```kotlin
override fun serialize(message: OutgoingMessage): String {
    val jsonStr = json.encodeToString(serializer(message::class.java), message)
    return jsonStr + "\n"
}
```

### 2.2 `BluetoothRepository.kt` (+50줄)

#### `startReceiveLoop()` 변경 (현재 L350-405)
```kotlin
private fun startReceiveLoop(socket: BluetoothSocket) {
    receiveJob = scope.launch(ioDispatcher) {
        val inputStream = socket.inputStream
        val buffer = ByteArray(1024)
        var lastDataTime = System.currentTimeMillis()
        var heartbeatLogTime = System.currentTimeMillis()

        while (isActive && socket.isConnected) {
            // 5초마다 heartbeat 로그 (기존 유지)
            ...

            val bytesRead = withTimedStage("android_recv_socket", TAG, Log.DEBUG) {
                runCatching { inputStream.read(buffer) }.getOrElse { -1 }
            }
            if (bytesRead <= 0) {
                Log.w(TAG, "수신 종료: bytesRead=$bytesRead")
                break
            }
            lastDataTime = System.currentTimeMillis()

            val received = String(buffer, 0, bytesRead, Charsets.UTF_8)
            val messages = withTimedStage("android_parse", TAG, Log.DEBUG) {
                messageParser.feed(received)
            }

            for (message in messages) {
                processIncomingMessage(message)
            }
        }
    }
}
```

#### `processIncomingMessage()` 변경 (현재 L586-731)
```kotlin
private suspend fun processIncomingMessage(message: IncomingMessage) {
    val rid = message.reqId ?: "android-${UUID.randomUUID().toString().take(8)}"
    withRequestId(rid) {
        // server_send_ts → 수신 시각 차이 = "BT 전파 시간"
        val transitMs = if (message.serverSendTs != null && message.clientRecvTs != null) {
            message.clientRecvTs - message.serverSendTs
        } else null
        if (transitMs != null) {
            stageMark("bt_transit_ms=$transitMs", TAG)
            FileLogger.appendAsync("BluetoothRepository req_id=$rid stage=bt_transit transit_ms=$transitMs")
        }

        withTimedStage("android_route", TAG, Log.DEBUG) {
            when (message) {
                is IncomingMessage.ConversationEntry -> {
                    Log.i(TAG, "req_id=$rid stage=android_route ConversationEntry id=${message.id} role=${message.role}")
                    val chatMsg = ChatMessage.fromConversationEntry(message)
                    withTimedStage("android_emit", TAG, Log.DEBUG) {
                        _incomingMessages.emit(chatMsg)
                    }
                }
                is IncomingMessage.ChatResponse -> { ... }
                // 다른 타입들도 동일 패턴
            }
        }
    }
}
```

#### `sendMessageInternal()` 변경 (현재 L485-508)
```kotlin
private suspend fun sendMessageInternal(
    message: OutgoingMessage,
    label: String,
    addToQueue: Boolean = false,
    useTimeout: Boolean = true,
): Result<Unit> {
    val rid = LogContext.current().takeIf { it != "-" }
        ?: "send-${UUID.randomUUID().toString().take(8)}"

    // reqId/clientSendTs 자동 주입
    val enriched: OutgoingMessage = when (message) {
        is OutgoingMessage.Chat -> message.copy(reqId = rid, clientSendTs = System.currentTimeMillis())
        is OutgoingMessage.AudioChunk -> message.copy(reqId = rid, clientSendTs = System.currentTimeMillis())
        else -> message  // ping/pong/setting 등은 그대로
    }

    return withRequestId(rid) {
        withTimedStage("android_send_$label", TAG, Log.INFO) {
            try {
                val data = withTimedStage("android_send_serialize", TAG, Log.DEBUG) {
                    service.prepareMessage(enriched)
                }
                if (useTimeout) {
                    withTimeoutOrNull(BT_SEND_TIMEOUT_MS) {
                        withContext(ioDispatcher) {
                            withTimedStage("android_send_write", TAG, Log.INFO) {
                                service.sendData(data)
                            }
                        }
                    } ?: throw TimeoutException("송신 타임아웃 (${BT_SEND_TIMEOUT_MS}ms 초과)")
                } else {
                    service.sendData(data)
                }
                Result.success(Unit)
            } catch (e: Exception) {
                Log.e(TAG, "req_id=$rid $label 전송 실패: ${e.message}", e)
                if (addToQueue) addToPendingQueue(enriched)
                Result.failure(e)
            }
        }
    }
}
```

### 2.3 `BluetoothService.kt` (+15줄)

#### `sendData()` 변경 (현재 L97-121)
```kotlin
fun sendData(data: String) {
    val rid = LogContext.currentBlocking()
    val bytes = data.toByteArray(Charsets.UTF_8)
    val start = SystemClock.elapsedRealtime()
    Log.d(TAG, "req_id=$rid stage=android_send_write_enter size=${bytes.size}")

    val out = outputStream ?: throw IllegalStateException("OutputStream null")
    try {
        out.write(bytes)
        out.flush()
        val elapsed = SystemClock.elapsedRealtime() - start
        Log.i(TAG, "req_id=$rid stage=android_send_write elapsed_ms=$elapsed size=${bytes.size}")
        FileLogger.appendAsync("BTService req_id=$rid stage=android_send_write elapsed_ms=$elapsed size=${bytes.size}")
    } catch (e: Exception) {
        val elapsed = SystemClock.elapsedRealtime() - start
        Log.e(TAG, "req_id=$rid stage=android_send_write_error elapsed_ms=$elapsed: ${e.message}", e)
        throw e
    }
}
```

### 2.4 `MessageParser.kt` (+15줄)

`feed()`를 `withTimedStage`로 감싼다 (suspend로 변환).
```kotlin
suspend fun feed(data: String): List<IncomingMessage> = mutex.withLock {
    withTimedStage("android_parse", TAG, Log.DEBUG) {
        Log.v(TAG, "feed(): ${data.length}자 수신, 버퍼=${buffer.length}")
        buffer.append(data)
        val messages = mutableListOf<IncomingMessage>()
        while (true) {
            val nlIdx = buffer.indexOf('\n')
            if (nlIdx < 0) break
            val line = buffer.substring(0, nlIdx)
            buffer.delete(0, nlIdx + 1)
            if (line.isBlank()) continue
            try {
                val msg = withTimedStage("android_deserialize", TAG, Log.DEBUG) {
                    protocol.deserialize(line)
                }
                messages.add(msg)
            } catch (e: Exception) {
                Log.w(TAG, "feed(): JSON 파싱 실패: ${e.message}")
            }
        }
        messages
    }
}
```

### 2.5 `ChatViewModel.kt` (+25줄)

#### `collectIncomingMessages()` 변경 (현재 L282-291)
```kotlin
private fun collectIncomingMessages() {
    viewModelScope.launch {
        Log.i(TAG, "수신 메시지 collect 시작 (incomingMessages)")
        btRepo.incomingMessages.collect { message ->
            val rid = LogContext.current()
            withTimedStage("android_collect", TAG, Log.DEBUG) {
                Log.i(TAG, "req_id=$rid stage=android_collect 수신 도착 isFromUser=${message.isFromUser}, text='${message.text.take(50)}'")
                withTimedStage("android_state_update", TAG, Log.DEBUG) {
                    chatRepository.addOrUpdateByServerId(message)
                }
                FileLogger.appendAsync("ChatViewModel req_id=$rid stage=android_collect total_msgs=${chatRepository.messages.value.size}")
            }
        }
    }
}
```

#### `sendMessage()` 변경 (현재 L104-132)
```kotlin
fun sendMessage() {
    val text = _inputText.value.trim()
    if (text.isBlank()) return

    val rid = "send-${UUID.randomUUID().toString().take(8)}"
    LogContext.set(rid)

    Log.i(TAG, "req_id=$rid stage=android_send_chat 사용자 입력: '$text'")
    chatRepository.addMessage(ChatMessage.fromUser(text))
    _inputText.value = ""

    viewModelScope.launch(RequestIdElement(rid)) {
        withTimedStage("android_send_rtt", TAG, Log.INFO) {
            val result = btRepo.sendChat(text)
            if (result.isSuccess) Log.i(TAG, "req_id=$rid 송신 성공")
            else Log.e(TAG, "req_id=$rid 송신 실패: ${result.exceptionOrNull()?.message}")
        }
    }
}
```

> 결정: `android_send_rtt` 는 송신 완료까지만 측정 (서버 ack는 별도 메시지로 도착하지 않으므로 RTT 측정에 포함되지 않음). 진정한 RTT가 필요하면 서버에 `chat_ack { req_id }` 메시지를 추가해야 하나 본 플랜에서는 비범위.

### 2.6 `ChatRepository.kt` (+10줄)

```kotlin
fun addOrUpdateByServerId(message: ChatMessage) {
    val rid = LogContext.currentBlocking()
    val start = SystemClock.elapsedRealtime()
    val current = _messages.value
    val existingIdx = message.serverId?.let { sid -> current.indexOfFirst { it.serverId == sid } } ?: -1

    val updated = if (existingIdx >= 0) {
        current.toMutableList().apply { this[existingIdx] = message }
    } else {
        current + message
    }
    _messages.value = updated

    val elapsed = SystemClock.elapsedRealtime() - start
    Log.d(TAG, "req_id=$rid stage=android_state_update elapsed_ms=$elapsed total=${updated.size}")
    FileLogger.appendAsync("ChatRepository req_id=$rid stage=android_state_update elapsed_ms=$elapsed total=${updated.size}")
}
```

### 2.7 `ChatScreen.kt` (+15줄) — Choreographer 첫 프레임 측정

가장 까다로운 부분. Compose recomposition 자체는 측정 불가하지만, **state change → 다음 프레임 그리기 완료**는 `Choreographer.postFrameCallback`으로 측정 가능.

```kotlin
@Composable
fun ChatScreen(
    viewModel: ChatViewModel,
    ...
) {
    val messageList by viewModel.messages.collectAsState()
    val listState = rememberLazyListState()
    var lastSeenSize by remember { mutableStateOf(messageList.size) }

    LaunchedEffect(messageList.size) {
        if (messageList.size > lastSeenSize) {
            // 최근 추가된 메시지의 req_id (동일 prefix가 있다면)
            val newest = messageList.lastOrNull()
            val rid = newest?.reqId ?: "ui-${System.currentTimeMillis()}"
            val mark = SystemClock.elapsedRealtime()
            Choreographer.getInstance().postFrameCallback { frameTimeNanos ->
                val elapsed = SystemClock.elapsedRealtime() - mark
                Log.i("ChatScreen", "req_id=$rid stage=android_first_frame elapsed_ms=$elapsed")
                FileLogger.appendAsync("ChatScreen req_id=$rid stage=android_first_frame elapsed_ms=$elapsed")

                // e2e_total 계산: server_send_ts → first_frame
                val serverSendTs = newest?.serverSendTs
                if (serverSendTs != null) {
                    val e2e = System.currentTimeMillis() - serverSendTs
                    Log.i("ChatScreen", "req_id=$rid stage=e2e_total elapsed_ms=$e2e (server_send → first_frame)")
                    FileLogger.appendAsync("E2ETrace req_id=$rid stage=e2e_total elapsed_ms=$e2e")
                }
            }
            if (messageList.isNotEmpty()) {
                listState.animateScrollToItem(messageList.size - 1)
            }
            lastSeenSize = messageList.size
        }
    }

    // ... 기존 UI 코드
}
```

### 2.8 `AudioStreamManager.kt` (+15줄) — 청크 throttled timing

```kotlin
class AudioStreamManager(...) {
    private val chunkThrottle = ChunkThrottleLogger("android_audio_chunk_send", "AudioStreamMgr", 1000L)

    private fun startRecording() {
        recordingJob = scope.launch(Dispatchers.IO) {
            // ...
            while (isActive && _isRecording.value && totalFrames < maxFrames) {
                val readCount = audioRecord?.read(buffer, 0, chunkSamples) ?: break
                if (readCount <= 0) continue
                totalFrames++

                val rms = calculateRms(buffer, readCount)
                val isSpeech = rms >= rmsThreshold

                if (isSpeech) {
                    if (!speechDetected) {
                        speechDetected = true
                        Log.i(TAG, "stage=android_audio_stream_start frame=$totalFrames rms=$rms")
                        FileLogger.appendAsync("AudioStreamMgr stage=android_audio_stream_start frame=$totalFrames")
                        onStreamStart?.invoke()
                    }
                    val chunkStart = SystemClock.elapsedRealtime()
                    val pcmBytes = shortsToBytes(buffer, readCount)
                    val b64 = Base64.encodeToString(pcmBytes, Base64.NO_WRAP)
                    onChunk?.invoke(b64, seq++)
                    chunkThrottle.record(seq - 1, b64.length, SystemClock.elapsedRealtime() - chunkStart)
                }
                // 침묵 처리 ...
            }
            chunkThrottle.flush()
            Log.i(TAG, "stage=android_audio_stream_stop total_chunks=$seq duration_ms=${...}")
            FileLogger.appendAsync("AudioStreamMgr stage=android_audio_stream_stop total_chunks=$seq")
        }
    }
}

class ChunkThrottleLogger(
    private val stage: String,
    private val tag: String,
    private val intervalMs: Long,
) {
    private var windowStart = SystemClock.elapsedRealtime()
    private var count = 0
    private var firstSeq = -1
    private var lastSeq = -1
    private var totalBytes = 0L
    private var totalElapsed = 0L

    fun record(seq: Int, dataLen: Int, elapsedMs: Long) {
        if (firstSeq < 0) firstSeq = seq
        lastSeq = seq
        count++
        totalBytes += dataLen
        totalElapsed += elapsedMs
        val now = SystemClock.elapsedRealtime()
        if (now - windowStart >= intervalMs) flush()
    }

    fun flush() {
        if (count == 0) return
        val avgMs = totalElapsed / count
        Log.d(tag, "stage=$stage count=$count seq_range=$firstSeq..$lastSeq " +
                   "total_bytes=$totalBytes avg_chunk_ms=$avgMs")
        FileLogger.appendAsync("$tag stage=$stage count=$count avg_ms=$avgMs total_bytes=$totalBytes")
        // reset
        windowStart = SystemClock.elapsedRealtime()
        count = 0; firstSeq = -1; lastSeq = -1; totalBytes = 0; totalElapsed = 0
    }
}
```

### 2.9 `MainActivity.kt` (+10줄, Phase 1과 통합)

```kotlin
override fun onCreate(savedInstanceState: Bundle?) {
    super.onCreate(savedInstanceState)
    FileLogger.init(applicationContext)  // Phase 1
    val rid = "boot-${System.currentTimeMillis()}"
    LogContext.set(rid)
    val bootStart = SystemClock.elapsedRealtime()
    Log.i(TAG, "req_id=$rid stage=app_boot 시작")
    FileLogger.appendAsync("MainActivity req_id=$rid stage=app_boot 시작")

    // ... 기존 onCreate 본체 ...

    val bootElapsed = SystemClock.elapsedRealtime() - bootStart
    Log.i(TAG, "req_id=$rid stage=app_boot elapsed_ms=$bootElapsed")
    FileLogger.appendAsync("MainActivity req_id=$rid stage=app_boot elapsed_ms=$bootElapsed")
}

override fun onTerminate() {
    FileLogger.shutdown()
    super.onTerminate()
}
```

---

## 3. ChatMessage 모델 변경

`ChatMessage.kt`에 `reqId: String?`, `serverSendTs: Long?` 필드 추가:
```kotlin
data class ChatMessage(
    val id: String,
    val text: String,
    val isFromUser: Boolean,
    val timestamp: Long,
    val emotion: String? = null,
    val serverId: String? = null,
    val reqId: String? = null,           // 신규
    val serverSendTs: Long? = null,      // 신규
) {
    companion object {
        fun fromConversationEntry(entry: IncomingMessage.ConversationEntry): ChatMessage = ChatMessage(
            id = UUID.randomUUID().toString(),
            text = entry.text,
            isFromUser = entry.role == "user",
            timestamp = entry.timestamp,
            emotion = entry.emotion,
            serverId = entry.id,
            reqId = entry.reqId,
            serverSendTs = entry.serverSendTs,
        )
    }
}
```

---

## 4. logcat tag 명명 통일

기존 tag 혼재(약자/접두사/전체명)를 정리:

| 변경 전 | 변경 후 | 영향 범위 |
|---------|---------|----------|
| `BTConnectionManager` | `BluetoothConnectionManager` | 내부 코드 정합성 |
| `BTService` | `BluetoothService` | – |
| `BTMessageParser` | `MessageParser` | – |
| `BTMessageProtocol` | `MessageProtocol` | – |
| `BTPermissionHelper` | `BluetoothPermissionHelper` | – |
| `BTReconnection` | `ReconnectionManager` | – |
| `AudioStreamMgr` | `AudioStreamManager` | – |

원칙: **클래스 simpleName을 그대로 사용**. 변경은 grep replace 1회로 끝남. 기존 운영 logcat grep 스크립트가 있으면 함께 업데이트 (Phase 4의 README 업데이트).

> 비범위: 만약 운영 모니터링이 기존 tag 이름을 의존하고 있다면 본 정리는 skip 하고 기존 tag 유지. 결정은 PR 리뷰에서.

---

## 5. 단위 테스트

Phase 1에서 추가한 인프라 테스트(`PerfLogTest`, `LogContextTest`, `FileLoggerTest`) 외에:

- `MessageProtocolTest` — req_id/server_send_ts deserialize 정상 (옵셔널 필드 누락 시 null)
- `MessageProtocolTest` — req_id/client_send_ts serialize 시 직렬화 결과에 포함
- `BluetoothRepositoryTest` — sendMessageInternal이 reqId를 outgoing 메시지에 자동 주입
- `ChatViewModelTest` — sendMessage 호출 시 LogContext에 req_id가 박힘 (간접 검증: stub FileLogger spy)

---

## 6. 검증 매뉴얼 (Phase 4와 연결)

```bash
# 1. 안드로이드 파일 로그 확인
adb shell run-as com.emotionalchat ls -la files/logs/
adb shell run-as com.emotionalchat cat files/logs/app-2026-04-30.log | head -50

# 2. 한 사이클 추적 (서버에서 req_id 추출)
SERVER_REQ=$(ssh pi "tail -n 200 ~/first/emotional-chat/logs/app.log | grep -oE 'req_id=[a-z0-9-]+' | tail -1")
echo "서버 req_id: $SERVER_REQ"

# 3. 같은 req_id로 안드로이드 stage 추출
adb shell run-as com.emotionalchat cat files/logs/app-$(date +%Y-%m-%d).log | grep "$SERVER_REQ"
# 기대: android_recv_socket / android_parse / android_deserialize / android_route / android_emit /
#       android_collect / android_state_update / android_first_frame / e2e_total

# 4. 송신 RTT 추적
adb logcat -d | grep -E "stage=android_send_chat|stage=android_send_write|stage=android_send_rtt"
```

---

## 7. Phase 3 완료 정의

- [ ] 모든 신규/수정 파일 컴파일 통과 (`./gradlew :app:assembleDebug`)
- [ ] 안드로이드 단위 테스트 전체 PASS (`./gradlew :app:testDebugUnitTest`)
- [ ] 앱 launch 후 `/data/data/com.emotionalchat/files/logs/app-YYYY-MM-DD.log` 생성 확인 (`adb shell run-as`)
- [ ] 서버에서 보낸 conversation_entry 1건이 `e2e_total` 까지 동일 req_id로 grep됨 (안드로이드 파일 로그)
- [ ] 송신 chat 1건의 `android_send_chat`/`android_send_serialize`/`android_send_write` 모두 logcat에 출력
- [ ] 음성 모드 1턴: `android_audio_stream_start`/`android_audio_chunk_send`(throttled summary)/`android_audio_stream_stop` 출력
- [ ] tag 정리 commit 회귀 0건 (기존 테스트 PASS)
- [ ] Choreographer 첫 프레임 측정값이 16~33ms 범위 내 (60Hz 디스플레이 기준)
