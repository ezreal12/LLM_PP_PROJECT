# Android BT 레이어 심층 분석 보고서

## 분석 날짜: 2026-03-05

## 분석 대상 파일

### Android (Kotlin)
- `BluetoothConnectionManager.kt` (162줄)
- `BluetoothService.kt` (154줄)
- `ReconnectionManager.kt` (104줄)
- `MessageProtocol.kt` (125줄)
- `MessageParser.kt` (82줄)
- `IMessageProtocol.kt` (16줄)
- `IBluetoothRepository.kt` (91줄)
- `BluetoothRepository.kt` (719줄)
- `PendingMessageQueue.kt` (105줄)
- `BtMessage.kt` (149줄)
- `DeviceStatus.kt` (42줄)

### RPI (Python)
- `server.py` (549줄)
- `protocol.py` (158줄)

### 계약서
- `2026-03-02-shared-interface-contract.md`

---

## 1. 연결 흐름 분석

### 1.1 connect() 상세 흐름

#### Android 측 connect() 호출 경로

```
BluetoothRepository.connect(address)
  ├─ lastAddress = address (재연결용 저장)
  ├─ service.updateConnectionState(CONNECTING)
  ├─ connectionManager.connect(address)     ← 실제 RFCOMM 연결
  │   ├─ _connectionState = CONNECTING
  │   ├─ closeConnectionInternal() (기존 연결 정리)
  │   ├─ adapter.getRemoteDevice(address)
  │   ├─ device.createRfcommSocketToServiceRecord(SPP_UUID)
  │   ├─ adapter.cancelDiscovery()
  │   ├─ btSocket.connect()  ← 블로킹 (Dispatchers.IO)
  │   ├─ socket = btSocket
  │   ├─ inputStream = btSocket.inputStream
  │   ├─ outputStream = btSocket.outputStream
  │   └─ _connectionState = CONNECTED
  └─ 성공 시: reconnectionManager.onConnected()
               → onReconnected 콜백 실행 (새 코루틴)
                   ├─ messageParser.reset()
                   ├─ startReceiveLoop()
                   └─ startInitialization()
                        ├─ sendStatusRequest()
                        └─ sendSettingsRequest()
```

**SPP UUID 사용**: `00001101-0000-1000-8000-00805F9B34FB` - 계약서와 완벽 일치.

`BluetoothConnectionManager.kt:29`에서 정의, `connect()` 내부 `device.createRfcommSocketToServiceRecord(SPP_UUID)` 호출.

### 1.2 연결 직후 초기화 시퀀스 (계약서 3절 검증)

**계약서 3절 명시 흐름**:
```
1. Android에서 RPi 블루투스 장치 검색/선택
2. RFCOMM 연결 수립
3. RPi → Android: {"type": "status", "state": "idle", "mic": false, "bt": true}
4. Android → RPi: {"type": "settings_request"}
5. RPi → Android: {"type": "settings_response", "settings": {...}}
6. 이후 양방향 메시지 교환
```

**실제 구현 (Android 측)**:

`BluetoothRepository.kt:412-440` `startInitialization()`:
```
연결 성공 후 Android가 수행하는 동작:
  1. initializationComplete = false
  2. 15초 타임아웃 설정
  3. sendStatusRequest() 전송 → {"type": "status_request"}
  4. sendSettingsRequest() 전송 → {"type": "settings_request"}
  5. 15초 내 Status 수신 시 initializationComplete = true
  6. 15초 초과 시 INIT_TIMEOUT 에러 emit (재연결 시도 없음)
```

**불일치 발견**: 계약서 3절은 RPi가 연결 직후 자동으로 `status`를 전송한다고 명시하나, RPI `server.py`의 `_replace_connection()`에는 연결 직후 `status` 자동 전송 코드가 없다. Android는 이 불일치를 `sendStatusRequest()`로 능동적으로 대처함으로써 보완하고 있다.

**결론**: Android 측은 계약서 3절의 "RPi가 먼저 status를 보낸다" 의존 없이 독립적으로 `status_request` + `settings_request`를 먼저 전송하여 동기화를 진행하는 방어적 설계를 채택하고 있다. 계약서와 구현의 미세한 불일치가 존재하지만 Android 측이 이를 능동적으로 보완하고 있다.

### 1.3 재연결 로직

**ReconnectionManager 설정** (`ReconnectionManager.kt`):

| 파라미터 | 값 | 비고 |
|---------|---|------|
| baseDelayMs | 2000ms (2초) | 첫 재연결 대기 |
| maxRetries | 10회 | 최대 재시도 횟수 |
| 백오프 공식 | `min(2000 * 2^n, 30000)` | 지수 백오프 |
| 최대 단일 대기 | 30초 | 5회차부터 |

**재연결 대기 시간 순서**: 2초 → 4초 → 8초 → 16초 → 30초 → 30초... (최대 10회)

**계약서와의 비교**: 계약서 4절은 "Android 측: 5초 간격 재연결 시도"를 명시하지만, 실제 구현은 지수 백오프(2초 시작)를 사용한다. 계약서보다 더 정교하게 구현되어 있으며, 첫 재연결 시도는 2초로 계약서(5초)보다 빠르다.

---

## 2. 프로토콜 호환성 매트릭스

### 2.1 Android → RPI 메시지 (발신)

| 메시지 타입 | 계약서 정의 | Android 구현 | RPI 처리 | 호환성 |
|------------|-----------|------------|---------|-------|
| `setting` | `{"type":"setting","key":"...","value":"..."}` | `OutgoingMessage.Setting` → `buildJsonObject {put("type","setting");put("key",...);put("value",...)}` | `handler.py._handle_setting()` | 완전 호환 |
| `mic_control` | `{"type":"mic_control","enabled":bool}` | `OutgoingMessage.MicControl` → `put("enabled", message.enabled)` | `handler.py._handle_mic_control()` | 완전 호환 |
| `chat` | `{"type":"chat","text":"..."}` | `OutgoingMessage.Chat` → `put("text", message.text)` | `handler.py._handle_chat()` | 완전 호환 |
| `wifi_config` | `{"type":"wifi_config","ssid":"...","password":"..."}` | `OutgoingMessage.WifiConfig` | `handler.py._handle_wifi_config()` | 완전 호환 |
| `status_request` | `{"type":"status_request"}` | `OutgoingMessage.StatusRequest` | `handler.py._handle_status_request()` | 완전 호환 |
| `settings_request` | `{"type":"settings_request"}` | `OutgoingMessage.SettingsRequest` | `handler.py._handle_settings_request()` | 완전 호환 |
| `pong` | (Heartbeat, 계약서 미명시) | `OutgoingMessage.Pong` → `put("type","pong")` | `handler.py._handle_pong()` | 구현됨 |

### 2.2 RPI → Android 메시지 (수신)

| 메시지 타입 | 계약서 정의 | RPI 생성 | Android 파싱 | 호환성 |
|------------|-----------|---------|------------|-------|
| `status` | `{"type":"status","state":"...","mic":bool,"bt":bool}` | `MessageProtocol.make_status()` | `IncomingMessage.Status(state, mic, bt)` | 완전 호환 |
| `chat_response` | `{"type":"chat_response","text":"...","emotion":"..."}` | `MessageProtocol.make_chat_response()` | `IncomingMessage.ChatResponse(text, emotion)` | 완전 호환 |
| `setting_ack` | `{"type":"setting_ack","key":"...","success":bool,"message":"..."}` | `MessageProtocol.make_setting_ack()` | `IncomingMessage.SettingAck(key, success, message)` | 완전 호환 |
| `error` | `{"type":"error","code":"...","message":"..."}` | `MessageProtocol.make_error()` | `IncomingMessage.Error(code, message)` | 완전 호환 |
| `settings_response` | `{"type":"settings_response","settings":{...}}` | `MessageProtocol.make_settings_response()` | `IncomingMessage.SettingsResponse(settings)` | 완전 호환 |
| `voice_transcript` | `{"type":"voice_transcript","text":"...","source":"..."}` | `MessageProtocol.make_voice_transcript()` | `IncomingMessage.VoiceTranscript(text, source)` | 완전 호환 |
| `ping` | (Heartbeat, 계약서 미명시) | `MessageProtocol.make_ping()` | `IncomingMessage.Ping` (object) | 구현됨 |

### 2.3 메시지 포맷 기술 요소 호환성

| 항목 | 계약서 | Android 구현 | RPI 구현 | 호환성 |
|-----|-------|------------|---------|-------|
| 구분자 | `\n` (줄바꿈) | `json + "\n"` (BluetoothService.kt:56) | `json.dumps(msg) + "\n"` (server.py:293) | 완전 호환 |
| 인코딩 | UTF-8 | `Charsets.UTF_8` (BluetoothService.kt:110) | `data.encode("utf-8")` (server.py:296) | 완전 호환 |
| 최대 메시지 크기 | 4KB (4096 bytes) | `MAX_MESSAGE_SIZE = 4096` (BluetoothService.kt:27) | `MAX_MESSAGE_SIZE = 4096` (server.py:31) | 완전 호환 |
| `type` 필드 | 필수 | `buildJsonObject {put("type", ...)}` | `json.dumps(msg)` (msg에 type 포함) | 완전 호환 |

---

## 3. MessageParser 버퍼링 분석

### 3.1 스트림 파싱 로직

`MessageParser.kt`의 `feed()` 메서드 (`MessageParser.kt:38-67`):

```kotlin
suspend fun feed(data: String): List<IncomingMessage> = mutex.withLock {
    buffer.append(data)  // 기존 버퍼에 새 데이터 추가
    val messages = mutableListOf<IncomingMessage>()

    while (true) {
        val idx = buffer.indexOf('\n')
        if (idx < 0) break  // \n이 없으면 더 기다림

        val line = buffer.substring(0, idx).trim()
        buffer.delete(0, idx + 1)  // 파싱된 부분 제거

        if (line.isNotEmpty()) {
            try {
                val msg = protocol.deserialize(line)
                messages.add(msg)
            } catch (e: Exception) {
                // 파싱 실패: 로그 기록 후 해당 줄 무시, 계속 진행
            }
        }
    }
    return@withLock messages
}
```

**설계 특징**:
1. `StringBuilder`를 사용하여 수신 데이터를 누적 버퍼링
2. `\n` 기준으로 완성된 메시지만 추출
3. 파싱 실패한 줄은 무시하고 다음 줄 처리 계속
4. `Mutex`로 동시성 안전 보장 (feed/reset 경쟁 조건 방지)

### 3.2 RFCOMM 분할 메시지 처리

RFCOMM은 스트림 프로토콜이므로 단일 논리 메시지가 여러 `read()` 호출에 걸쳐 도착할 수 있다.

**처리 능력 검증**:
- `BluetoothRepository.startReceiveLoop()`는 `ByteArray(4096)`으로 읽은 데이터를 UTF-8 문자열로 변환하여 `messageParser.feed(data)` 호출
- `MessageParser.feed()`는 `\n`이 없으면 버퍼에 보관했다가 다음 호출 시 결합
- 따라서 메시지가 4096바이트 경계에서 잘려도 올바르게 처리됨

**버퍼 크기 제한**: Android `MessageParser`에는 버퍼 크기 제한이 없다. 반면 RPI `server.py`는 `MAX_BUFFER_SIZE = 1MB`를 넘으면 연결을 끊는 방어 로직이 있다.

**잠재적 위험**: Android에서 `\n`이 없는 대량 데이터가 누적되면 메모리 부족(OOM) 가능성이 있다. 단, 실제 메시지는 모두 `\n`으로 끝나므로 정상 통신에서는 문제 없다.

### 3.3 재연결 시 버퍼 초기화

`BluetoothRepository.kt:133`에서 재연결 성공 후 `messageParser.reset()`을 호출하여 이전 연결의 불완전한 데이터를 제거한다. `reset()` 역시 `Mutex` 보호하에 실행되므로 동시성 안전하다.

---

## 4. Heartbeat 처리 분석

### 4.1 ping 수신 처리

`BluetoothRepository.kt:687-695` (`processIncomingMessage`의 Ping 처리):
```kotlin
is IncomingMessage.Ping -> {
    Log.d(TAG, "========== Ping 수신! Pong 응답 중... ==========")
    val result = sendPong()
    if (result.isSuccess) {
        Log.d(TAG, "========== Pong 응답 성공! ==========")
    } else {
        Log.e(TAG, "========== Pong 응답 실패! ${result.exceptionOrNull()?.message} - RPi 하트비트 타임아웃 위험 ==========")
    }
}
```

**평가**: Ping 수신 시 즉각 `sendPong()` 호출하며, 성공/실패 여부를 로그로 기록한다. 실패 시 별도 재시도나 연결 끊김 처리는 없다.

### 4.2 pong 전송 로직

`BluetoothRepository.kt:585-604`:
```kotlin
override suspend fun sendPong(): Result<Unit> {
    val data = service.prepareMessage(OutgoingMessage.Pong)
    withTimeoutOrNull(5000) {  // 5초 타임아웃
        withContext(Dispatchers.IO) {
            service.sendData(data)
        }
    } ?: throw TimeoutException("Pong 송신 타임아웃 (5초 초과)")
    return Result.success(Unit)
}
```

**특징**:
- 5초 타임아웃 적용 (블로킹 방지)
- 전송 실패 시 `Result.failure()` 반환
- `PendingMessageQueue`에 저장하지 않음 (Pong은 재전송 의미 없음)

### 4.3 타임아웃 감지

Android는 자체적인 heartbeat 타임아웃 감지 로직이 없다. 연결 상태 감지 방법은:
1. `inputStream.read()` 반환값 -1 (EOF)
2. `IOException` 발생 (소켓 닫힘)
3. `withTimeoutOrNull(120000)` 초과 (120초 읽기 타임아웃)

**RPI 측 heartbeat 간격**: 30초마다 ping 전송, 3회 미응답(90초) 시 연결 끊음.

**수신 루프 heartbeat 로그**: `BluetoothRepository.kt:318-323`의 5초 간격 로그는 실제 heartbeat이 아니라 수신 루프 동작 확인용 진단 로그임. 주석에 명확히 기재되어 있음:
```kotlin
// Note: 이 로그는 실제 heartbeat(ping/pong)가 아니라,
// 수신 루프가 정상 동작 중임을 나타내는 확인용 로그입니다.
```

---

## 5. PendingMessageQueue 분석

### 5.1 큐 동작 방식

`PendingMessageQueue.kt`:
- 내부 구현: `ConcurrentLinkedQueue<OutgoingMessage>`
- 크기 카운터: `AtomicInteger` (원자적 연산)
- 동시성: `synchronized(this)` 블록으로 TOCTOU 경쟁 조건 방지
- 최대 크기: 100개 (`MAX_QUEUE_SIZE = 100`)
- 초과 시: `add()` false 반환 및 경고 로그 (메시지 드롭)

### 5.2 큐에 저장되는 메시지 타입

`BluetoothRepository.kt`에서 `addToPendingQueue()`를 호출하는 위치:

| 메서드 | 저장 여부 | 비고 |
|-------|---------|------|
| `sendSetting()` | O | 전송 실패 시 큐 저장 |
| `sendMicControl()` | O | 전송 실패 시 큐 저장 |
| `sendChat()` | O | 전송 실패 시 큐 저장 |
| `sendWifiConfig()` | O | 전송 실패 시 큐 저장 |
| `sendStatusRequest()` | X | 큐 미저장 (재연결 후 항상 새로 전송됨) |
| `sendSettingsRequest()` | X | 큐 미저장 (재연결 후 항상 새로 전송됨) |
| `sendPong()` | X | 큐 미저장 (타임 크리티컬, 재전송 의미 없음) |

### 5.3 재연결 후 flush 로직

`BluetoothRepository.kt:138-159` (`onReconnected` 콜백):
```kotlin
val pendingMessages = pendingMessageQueue.drainAll()
if (pendingMessages.isNotEmpty()) {
    pendingMessages.forEach { message ->
        when (message) {
            is OutgoingMessage.Chat -> sendChat(message.text)
            is OutgoingMessage.Setting -> sendSetting(message.key, message.value)
            is OutgoingMessage.MicControl -> sendMicControl(message.enabled)
            is OutgoingMessage.WifiConfig -> sendWifiConfig(message.ssid, message.password)
            else -> {} // StatusRequest, SettingsRequest, Pong는 재전송하지 않음
        }
        delay(100)  // 100ms 간격으로 순차 전송
    }
    _pendingMessageCount.value = 0
}
```

**평가**:
- 재연결 후 큐에 저장된 메시지를 FIFO 순서로 100ms 간격 재전송
- 순차 실행으로 메시지 순서 보장
- 재전송 실패 시 다시 큐에 저장되어 무한 재전송 루프 가능성 있음 (단, maxRetries 10회 제한으로 차단됨)

---

## 6. RPI-Android 불일치 항목

### 불일치 1: 연결 직후 status 자동 전송

| 항목 | 계약서 | RPI 구현 | Android 처리 |
|-----|-------|---------|------------|
| 연결 직후 status 전송 | RPi가 자동 전송 | **미구현** (`_replace_connection()`에 없음) | Android가 `status_request`로 능동 요청 |

- **심각도**: MEDIUM
- **현상**: 계약서 3절 위반. RPI `_replace_connection()` 완료 후 status 자동 전송 없음
- **영향**: Android가 `sendStatusRequest()`를 먼저 보내야만 초기 상태 수신 가능
- **보완**: Android의 `startInitialization()`이 `status_request` + `settings_request` 능동 발신으로 보완

### 불일치 2: 재연결 주기 (계약서 vs 실제)

| 항목 | 계약서 | Android 구현 |
|-----|-------|------------|
| 재연결 간격 | "5초 간격" | 지수 백오프 2초 → 최대 30초 |

- **심각도**: LOW
- **현상**: 계약서는 고정 5초 간격을 명시하나 실제는 지수 백오프
- **영향**: 기능적으로는 더 나은 구현이지만, 다른 팀이 계약서 기준으로 타임아웃을 설정했다면 불일치 발생 가능
- **권장**: 계약서를 실제 구현에 맞게 업데이트

### 불일치 3: error 코드 불일치

| 항목 | 계약서 | RPI 구현 |
|-----|-------|---------|
| 채팅 처리 오류 코드 | `LLM_FAILED` | `CHAT_ERROR` (`orchestrator.py:334`) |

- **심각도**: LOW
- **현상**: Android `MessageProtocol.kt`의 `deserialize()` 함수는 `error` 타입 수신 시 `code` 필드를 그대로 저장하므로, 알 수 없는 코드도 파싱됨
- **영향**: Android 앱 UI에서 에러 코드별 다른 처리를 한다면 `CHAT_ERROR`에 대한 처리가 없을 수 있음

### 불일치 4: settings_response 필드 수 과잉

| 항목 | 계약서 | RPI 구현 |
|-----|-------|---------|
| 반환 설정 키 | 11개 | `BT_KEY_MAP` 전체 (24개 이상) |

- **심각도**: LOW
- **현상**: RPI `get_settings_for_bt()`가 계약서 정의 11개보다 많은 키를 반환
- **Android 영향**: `MessageProtocol.kt:108-110`에서 `settings` 필드를 `Map<String, String>`으로 저장하므로, 계약서에 없는 키도 수신됨. UI 표시 시 처리되지 않은 키는 무시될 것임

---

## 7. Android BT 레이어 잠재적 버그

### 버그 1: Pong 전송 실패 시 연결 유지 확인 없음

- **위치**: `BluetoothRepository.kt:692-694`
- **현상**: `sendPong()` 실패를 로그로만 기록, 별도 처리 없음
- **영향**: Pong 전송 실패 후 RPI는 최대 90초(30초 * 3회) 후 연결을 끊는다. Android는 그 동안 연결이 살아있다고 판단하지만, 실제로는 데이터를 보내지 못하는 상태일 수 있다
- **심각도**: MEDIUM

### 버그 2: 재연결 완료 후 pendingMessage 재전송 중 다시 실패 시 무한 루프 가능

- **위치**: `BluetoothRepository.kt:138-159`
- **현상**: 재연결 성공 후 큐 메시지 재전송 시, `sendChat()` 등을 호출하면 전송 실패 시 다시 `addToPendingQueue()`로 큐에 저장됨. 재연결 직후 연결이 다시 끊기면 큐가 계속 누적될 수 있음
- **영향**: 최대 100개 제한이 있으므로 메모리 고갈은 없지만, 같은 메시지가 반복 재전송 시도될 수 있음
- **심각도**: LOW

### 버그 3: 수신 루프의 onConnectionLost() 중복 호출 가능성

- **위치**: `BluetoothRepository.kt:360-394`
- **현상**: 수신 루프 내에서 타임아웃과 EOF 두 경로 모두 `onConnectionLost()`를 호출. `ReconnectionManager`의 `scheduleReconnect()`는 중복 호출 시 무시하는 로직이 있으나, `startReconnectLoop()`의 중복 방지는 `reconnectJob?.isActive == true` 체크에만 의존
- **구체적 시나리오**: 수신 루프 종료 후 `finally` 블록에서 `onConnectionLost()`를 호출하고, 이와 거의 동시에 상위 `catch (e: Exception)` 블록에서도 호출되는 경우
- **심각도**: LOW (ReconnectionManager에서 중복 방지 로직 있음)

### 버그 4: MessageParser 버퍼 크기 무제한

- **위치**: `MessageParser.kt:25` (`buffer = StringBuilder()`)
- **현상**: RPI에서 `\n` 없이 대량 데이터를 전송하면 Android 메모리를 계속 소비
- **영향**: 정상 통신에서는 발생하지 않지만, RPI 서버 버그나 악의적 입력 시 Android OOM 가능
- **심각도**: LOW (정상 시나리오에서 발생 안 함)

### 버그 5: 초기화 타임아웃(15초) 후 INIT_TIMEOUT 에러 emit

- **위치**: `BluetoothRepository.kt:420-436`
- **현상**: `startInitialization()` 후 15초 내 `status` 수신 없으면 `BluetoothError(code = "INIT_TIMEOUT")` emit. 재연결 시도 없이 수신 루프는 계속 유지됨
- **영향**: RPI가 느리게 응답하는 경우 UI에 오류가 표시되지만 연결 자체는 유지됨. 이후 RPI에서 status가 오면 정상 처리됨
- **심각도**: LOW (기능적으로 안전한 구현)

### 버그 6: connect() 내 reconnectionManager.onConnected()와 onReconnected 콜백의 중복 startInitialization 가능성

- **위치**: `BluetoothRepository.kt:228`, `BluetoothRepository.kt:412`
- **현상**: `BluetoothRepository.connect()` 성공 후 `reconnectionManager.onConnected()` 호출 → `onReconnected` 콜백에서 `startInitialization()` 실행. 주석에서 "중복 호출하면 수신 루프가 2개 동시 실행"을 경고하고 있으며, 이를 방지하기 위해 `connect()` 내에서는 직접 `startReceiveLoop()`를 호출하지 않음
- **코드 주석**:
  ```kotlin
  // onConnected() -> onReconnected 콜백에서 startReceiveLoop, sendStatusRequest,
  // sendSettingsRequest 호출
  // 여기서 중복 호출하면 수신 루프가 2개 동시 실행되어 InputStream 데이터 경쟁 발생!
  ```
- **평가**: 잠재적 위험을 인식하고 있으며, 현재 구현은 올바르게 단일 경로로 처리됨
- **심각도**: 현재는 LOW (설계상 인식된 위험, 올바르게 회피됨)

---

## 8. 종합 권장사항

### P1 (높은 우선순위)

#### P1-1: Pong 전송 실패 시 연결 끊김 강제 처리

`BluetoothRepository.kt:692-694` 수정 검토:
- `sendPong()` 실패 시 단순 로그만이 아닌, 연속 실패 카운터를 유지하여 일정 횟수 초과 시 `onConnectionLost()` 호출 고려

#### P1-2: 수신 루프 onConnectionLost 중복 호출 방지 강화

`BluetoothRepository.kt`에서 `onConnectionLost()` 중복 호출이 실제 문제를 일으키지 않도록 추가 방어 코드 검토

### P2 (중간 우선순위)

#### P2-1: MessageParser 버퍼 크기 상한 설정

`MessageParser.kt`에 최대 버퍼 크기 제한 추가 (예: 1MB). RPI 서버처럼 `MAX_BUFFER_SIZE` 상수를 정의하고 초과 시 버퍼 초기화 및 연결 끊김 처리

#### P2-2: 계약서 재연결 간격 업데이트

계약서 4절의 "5초 간격 재연결"을 실제 구현(지수 백오프, 2초 시작)에 맞게 업데이트하여 문서 정확성 유지

#### P2-3: 계약서 3절 연결 흐름 명확화

계약서 3절의 "RPi가 자동으로 status 전송" 항목과 실제 구현(Android가 status_request로 요청) 간의 불일치 해소. 계약서를 업데이트하거나 RPI 서버에 자동 전송 로직 추가

### P3 (낮은 우선순위)

#### P3-1: RPI settings_response 필터링

`config.py`의 `get_settings_for_bt()`가 계약서 정의 11개 키만 반환하도록 필터링 추가

#### P3-2: error 코드 통일

RPI `orchestrator.py:334`의 `"CHAT_ERROR"` → 계약서 정의 `"LLM_FAILED"` 또는 `"UNKNOWN_ERROR"`로 변경

---

## 9. 정상 동작 확인 항목

다음 항목들은 분석 결과 올바르게 구현된 것으로 확인됨:

1. **SPP UUID**: `00001101-0000-1000-8000-00805F9B34FB` 정확히 사용
2. **메시지 구분자**: `\n` 올바르게 사용 (송신 시 추가, 수신 시 파싱 기준)
3. **UTF-8 인코딩**: 송수신 모두 UTF-8 명시적 사용
4. **4KB 크기 제한**: Android/RPI 양측 동일한 4096 bytes 제한
5. **Heartbeat ping/pong**: Ping 수신 → Pong 즉시 응답 로직 구현
6. **chat_response emotion 필드**: `IncomingMessage.ChatResponse(text, emotion)` 처리
7. **스트림 파싱**: RFCOMM 분할 메시지 버퍼링 처리
8. **재연결 후 상태 동기화**: `status_request` + `settings_request` 자동 전송
9. **PendingMessageQueue**: 전송 실패 메시지 저장 후 재연결 시 자동 재전송
10. **MessageParser 동시성**: `Mutex`로 feed/reset 경쟁 조건 방지
11. **SettingsResponse settings 맵**: 모든 키-값 파싱 (계약서에 없는 키도 수신 가능)
12. **VoiceTranscript**: `source` 필드 포함 올바르게 파싱
13. **Unknown 타입**: `IncomingMessage.Unknown(rawJson)` 처리하여 무시

---

## 부록: 핵심 파일 위치 참조

| 파일 | 경로 |
|-----|------|
| Android 연결 관리자 | `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothConnectionManager.kt` |
| Android 통신 서비스 | `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothService.kt` |
| Android 재연결 관리자 | `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/bluetooth/ReconnectionManager.kt` |
| Android 메시지 프로토콜 | `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/bluetooth/MessageProtocol.kt` |
| Android 메시지 파서 | `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/bluetooth/MessageParser.kt` |
| Android 저장소 | `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt` |
| Android 펜딩 큐 | `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/bluetooth/PendingMessageQueue.kt` |
| Android 메시지 모델 | `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/data/model/BtMessage.kt` |
| RPI BT 서버 | `/home/ubuntu/first/emotional-chat/src/bluetooth/server.py` |
| RPI 프로토콜 | `/home/ubuntu/first/emotional-chat/src/bluetooth/protocol.py` |
| 공유 인터페이스 계약서 | `/home/ubuntu/first/docs/plans/2026-03-02-shared-interface-contract.md` |

---

*분석 완료: 2026-03-05*
*분석 범위: Android BT 레이어 11개 파일, RPI 서버 2개 파일, 계약서 1개, 기존 분석 보고서 4개*
