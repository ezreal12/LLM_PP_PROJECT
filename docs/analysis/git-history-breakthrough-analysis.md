# Git 커밋 히스토리 기반 채팅 성공 원리 심층 분석
## 분석 날짜: 2026-03-05
## 목적: 향후 플랜 수립을 위한 기술적 돌파구 원리 파악

---

## 1. 전체 개발 타임라인

```
2026-03-03 오전  : [1단계] 초기 구현 - TCP/RFCOMM 혼재
2026-03-03 오전  : [2단계] RPI: TCP 제거 → RFCOMM 전용 전환 (04ac351)
2026-03-03 오후  : [3단계] Android: 초기 앱 전체 구현 (0aba9be)
2026-03-03 오후  : [4단계] Android: 실제 BT 인프라 구축 (634f527~b05c96d)
2026-03-04 오전  : [5단계] Android: 수신 루프 중복 버그 수정 (582cc27) ← 1차 돌파구
2026-03-04 UTC   : [6단계] RPI: 안정성 수정 4개 (0ab1e11~7b20bd2)
2026-03-04 UTC   : [7단계] Android: 안정성 수정 8개 (c324841~166af06)
2026-03-05 UTC   : [8단계] RPI: Connection ID 패턴 + 스레드풀 수정 (bf91d04) ← 2차 돌파구
2026-03-05 오전  : [9단계] Android: 초기화 타임아웃 3초→15초 (34fca6b) ← 3차 돌파구
```

---

## 2. 핵심 돌파구 1: 수신 루프 중복 실행 버그 수정 (582cc27)

### 문제 상황
`connect()` 메서드에서 `startReceiveLoop()`을 **두 번** 호출하는 버그:

```kotlin
// 버그: connect() 내에서 두 경로로 startReceiveLoop() 이중 호출
fun connect(address: String) {
    // 경로 1: reconnectionManager.onConnected() 콜백 내에서
    reconnectionManager.onConnected {
        startReceiveLoop()      // ← 호출됨
        sendStatusRequest()
        sendSettingsRequest()
    }

    // 경로 2: connect() 직접 호출 (중복!)
    startReceiveLoop()           // ← 또 호출됨 (버그!)
    sendStatusRequest()
    sendSettingsRequest()
}
```

### 결과
- **동일한 InputStream에 두 개의 코루틴이 동시 read() 실행**
- 데이터 경쟁(data race): 바이트가 두 루프 사이에 임의로 분배됨
- 메시지 조각화: `{"type":"chat","te` 는 루프1이, `xt":"안녕"}` 는 루프2가 받음
- **JSON 파싱 실패 → 채팅 메시지 전달 불가**

### 수정 (582cc27)
```kotlin
// 수정: connect()에서 직접 호출 3줄 제거, onConnected 콜백에만 위임
fun connect(address: String) {
    reconnectionManager.onConnected {
        startReceiveLoop()      // ← 여기서만 호출
        sendStatusRequest()
        sendSettingsRequest()
    }
    // 직접 호출 제거됨
}
```

### 추가 개선: BufferedReader → raw InputStream
```kotlin
// 변경 전: BufferedReader (BT 소켓에 부적합)
val reader = BufferedReader(InputStreamReader(inputStream))
val line = reader.readLine()  // 줄바꿈 없으면 영구 블로킹

// 변경 후: raw InputStream.read() (RFCOMM 스트림에 적합)
val buffer = ByteArray(4096)
val bytesRead = inputStream.read(buffer)
// → 데이터가 오면 즉시 반환, MessageParser로 버퍼링
```

**이유**: RFCOMM은 패킷 경계가 보장되지 않는 스트림 소켓. `BufferedReader.readLine()`은 `\n`을 찾을 때까지 블로킹되므로, 데이터가 분할 도착 시 행 재조합 시점이 예측 불가능.

---

## 3. 핵심 돌파구 2: RPI asyncio.Lock Race Condition 해결 (0ab1e11)

### 문제 상황
공유 상태(`_is_connected`, `_rfcomm_client_sock`, `_heartbeat_miss_count`)에 대한 **Lock 없는 동시 접근**:

```python
# 버그: 동시에 두 코루틴에서 _is_connected 검사/수정
async def send(self, msg):
    if self._is_connected:          # ← Lock 없이 읽기
        self._rfcomm_client_sock.send(...)

async def _disconnect_client(self):
    self._is_connected = False      # ← Lock 없이 쓰기
    self._rfcomm_client_sock.close()
```

**시나리오**: heartbeat가 `send()` 진입 직후 `_disconnect_client()`가 실행되면 → 닫힌 소켓으로 send() 시도 → Errno 9(Bad file descriptor)

### 수정 (0ab1e11)
```python
async def send(self, msg):
    async with self._state_lock:
        if not self._is_connected:
            return False
        sock_ref = self._rfcomm_client_sock   # Lock 내에서 참조 획득
    # Lock 해제 후 I/O (I/O 중 Lock 보유 시 블로킹 문제)
    await loop.run_in_executor(None, sock_ref.send, data)
```

**원칙**: Lock 내에서 상태 확인 + 소켓 참조 획득, Lock 외부에서 I/O 수행

---

## 4. 핵심 돌파구 3: RPI 스레드풀 고갈 수정 (bf91d04)

### 문제 상황 (가장 어려웠던 버그)
```python
# 버그 패턴: asyncio.wait_for + run_in_executor
data = await asyncio.wait_for(
    loop.run_in_executor(None, client_sock.recv, 4096),
    timeout=1.0  # ← 1초 타임아웃
)
```

**동작 원리**:
1. `run_in_executor`가 스레드풀에 스레드를 할당하여 `recv(4096)` 실행
2. 1초 후 `wait_for` 타임아웃 → Future 취소
3. **그러나 스레드는 계속 `recv()`에서 블로킹 중** (소켓 타임아웃이 없으면 영원히)
4. 다음 루프 이터레이션마다 새 스레드 할당
5. RPi 기본 스레드풀 = 4코어 × 2 = **8 스레드**
6. 연결 후 8초(1초 × 8번) 후 스레드풀 **완전 고갈**

**증상**: 채팅 메시지는 zombie 스레드가 받지만 Future가 취소된 상태라 **silently 버려짐**. 이후 모든 `run_in_executor` 호출(send, heartbeat) 대기 → 사실상 전체 I/O 동결.

### 수정 (bf91d04)
```python
# 수정: 소켓 자체에 타임아웃 설정 → recv가 항상 2초 내 반환
new_sock.settimeout(2.0)  # ← _replace_connection에서

# recv 루프: wait_for 제거, OSError 처리
try:
    data = await loop.run_in_executor(None, client_sock.recv, 4096)
    if not data:
        break
    # ... 데이터 처리
except OSError as e:
    err_msg = str(e).lower()
    if 'timed out' in err_msg or 'temporarily unavailable' in err_msg:
        continue   # ← 정상적인 2초 폴링, 계속
    break          # ← 진짜 오류
```

**핵심**: 소켓 타임아웃 2초 → 스레드가 2초마다 반드시 반환 → 스레드풀 회전 정상화 → zombie 스레드 없음

---

## 5. 핵심 돌파구 4: Connection ID 소유권 패턴 (bf91d04)

### 문제 상황 (이전 Lock 방식의 한계)
Android 앱이 5분마다 자동 재연결 시도 → 새 연결 처리 중 구(舊) recv/heartbeat 루프가 **공유 상태를 덮어씀**:

```
t=0: Android 연결 A → recv_loop_A 시작, heartbeat_A 시작
t=300: Android 재연결 → 소켓 B로 교체
       recv_loop_A 아직 실행 중 (소켓 닫힘으로 OSError 발생 중)
       recv_loop_A의 finally 블록: _is_connected = False  ← 새 연결 B 상태 파괴
```

### 수정: Connection ID 패턴

```python
async def _replace_connection(self, new_sock, addr):
    async with self._state_lock:
        # 구 태스크 모두 취소
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
        if self._client_handler_task:
            self._client_handler_task.cancel()

        # Connection ID 증가 (단조 증가)
        self._connection_id += 1
        conn_id = self._connection_id   # ← 현재 연결의 고유 ID

        # 새 태스크 시작 (conn_id 캡처)
        self._client_handler_task = asyncio.create_task(
            self._recv_loop(new_sock, addr, conn_id)
        )
        self._heartbeat_task = asyncio.create_task(
            self._heartbeat_loop(conn_id)
        )

async def _recv_loop(self, sock, addr, conn_id):
    try:
        while self._running:
            if self._connection_id != conn_id:  # ← 소유권 확인
                return  # 새 연결로 교체됨, 즉시 종료
            # ... recv
    finally:
        async with self._state_lock:
            if self._connection_id == conn_id:  # ← 내가 현재 연결인 경우만
                self._is_connected = False       # ← 안전하게 상태 변경
```

**효과**: 구 루프가 아무리 늦게 종료되어도 conn_id 불일치로 공유 상태를 건드리지 않음

---

## 6. 핵심 돌파구 5: Android 초기화 타임아웃 3초 → 15초 (34fca6b)

### 문제 상황
```kotlin
private const val INIT_TIMEOUT_MS = 3000L   // 3초

private suspend fun startInitialization() {
    // status_request + settings_request 전송
    initializationTimeout = scope.launch {
        delay(INIT_TIMEOUT_MS)
        if (!initializationComplete) {
            onConnectionLost()  // ← 3초 내 응답 없으면 재연결 트리거
        }
    }
}
```

**시나리오**:
1. Android 연결 → status_request 전송
2. RPI는 status를 처리하고 응답을 준비하는 데 **3초 이상** 소요
3. Android 3초 타임아웃 → `onConnectionLost()` → **재연결 시도**
4. RPI도 끊김 감지 → 다시 accept 대기
5. Android 재연결 → 다시 3초 타임아웃 → **무한 반복**

이것이 "5초 간격 연결/끊김 무한 루프"의 실제 원인.

### 수정 (34fca6b)
```kotlin
private const val INIT_TIMEOUT_MS = 15000L  // 15초로 연장

initializationTimeout = scope.launch {
    delay(INIT_TIMEOUT_MS)
    if (!initializationComplete) {
        Log.w(TAG, "초기화 응답 없음 - Heartbeat로 연결 상태 모니터링 계속")
        // onConnectionLost() 호출 않음 → 무한 재연결 방지
        _errors.emit(BluetoothError(code = "INIT_TIMEOUT", ...))
        // 수신 루프는 계속, heartbeat ping이 오면 연결 확인
    }
}
```

**효과**: RPI가 느려도 Android가 성급하게 재연결하지 않음 → 안정적인 초기화

---

## 7. 지원 수정들: 프로토콜 견고성 강화

### 7-1. RPI 버퍼 오버플로우 방지 (304b040)
```python
# 이전: 버퍼 무제한 누적 → 메모리 고갈 또는 예측 불가 동작
buffer += data.decode("utf-8")

# 수정: 1MB 초과 시 연결 종료
if len(buffer) > MAX_BUFFER_SIZE:  # 1MB
    logger.error("버퍼 오버플로우")
    break
# 단일 메시지 4KB 초과 시 무시
if len(line) > MAX_MESSAGE_SIZE:   # 4KB
    continue
```

### 7-2. RPI UTF-8 안전 처리 (a7a6ad1)
```python
# 이전: UnicodeDecodeError → recv 루프 전체 종료
buffer += data.decode("utf-8")  # ← 예외 시 루프 종료

# 수정: 손상된 패킷만 스킵, 루프 계속
try:
    decoded_data = data.decode("utf-8")
except UnicodeDecodeError as e:
    hex_bytes = ' '.join(f'{b:02x}' for b in data[:50])
    logger.warning("UTF-8 실패, hex: %s", hex_bytes)
    continue  # ← 다음 패킷으로 진행
```

### 7-3. RPI Heartbeat 복구력 (7b20bd2)
```python
# 이전: ping 전송 실패 시 break → heartbeat 루프 종료 → 타임아웃 체크 불가
result = await self.send(ping)
if not result:
    break  # ← 버그: 일시적 실패에 즉시 종료

# 수정: 실패해도 계속 (3회 누적 시에만 연결 끊기)
result = await self.send(ping)
if not result:
    logger.warning("ping 실패 - 재시도")
    # break 없음 → 다음 30초 후 재시도
```

### 7-4. Android MessageParser Mutex 동기화 (5372f22)
```kotlin
// 이전: feed()와 reset()이 동시 호출 시 버퍼 오염
fun feed(data: ByteArray): List<String> {
    buffer.append(...)   // ← 동시성 미보호
}
fun reset() {
    buffer.clear()        // ← feed() 중에 호출 시 데이터 유실
}

// 수정: Mutex로 직렬화
private val mutex = Mutex()
suspend fun feed(data: ByteArray): List<String> = mutex.withLock {
    buffer.append(...)
}
suspend fun reset() = mutex.withLock {
    buffer.clear()
}
```

### 7-5. Android PendingMessageQueue AtomicInteger (c446a80)
```kotlin
// 이전: TOCTOU race condition
fun add(msg: OutgoingMessage): Boolean {
    if (messageCount.get() >= MAX_SIZE) return false  // ← 확인
    queue.offer(msg)                                    // ← 추가 (사이에 다른 스레드가 추가할 수 있음)
    messageCount.incrementAndGet()
}

// 수정: AtomicInteger compare-and-set
fun add(msg: OutgoingMessage): Boolean {
    val current = messageCount.get()
    if (current >= MAX_SIZE) return false
    if (messageCount.compareAndSet(current, current + 1)) {
        queue.offer(msg)
        return true
    }
    return false
}
```

### 7-6. RPI preflight check + 자동 재시도 (1fefa0e)
- RFCOMM 커널 모듈, BlueZ 데몬, HCI 어댑터 자동 검증
- BT 시작 실패해도 10회 자동 재시도 (10초 간격)
- BT 실패해도 다른 서비스(LLM, TTS 등) 계속 시작

---

## 8. 실패의 연쇄 → 성공의 연쇄: 버그 간 상호작용 분석

### 채팅이 전달되지 않았던 원인 (동시 복합 버그)

```
[Android 측 버그]
  ↓ 수신 루프 2개 → 메시지 바이트 분배됨 → JSON 파싱 불가
  ↓ BufferedReader → RFCOMM 분할 메시지 손실
  ↓ 초기화 타임아웃 3초 → 무한 재연결

[RPI 측 버그]
  ↓ asyncio.Lock 없음 → race condition → Errno 9/104/107
  ↓ wait_for+run_in_executor → 스레드풀 고갈 → I/O 동결
  ↓ heartbeat ping 실패 시 break → 타임아웃 체크 불가

결과: Android에서 보낸 채팅 메시지가
  - 서버 도착 전에 소켓 닫힘 (race condition)
  - 서버 도착했지만 zombie 스레드가 받아서 버려짐 (스레드풀 고갈)
  - 서버 recv 루프가 타임아웃으로 멈춰있음 (타임아웃 체크 불가)
  중 하나가 발생하여 전달 불가
```

### 성공한 이유

각 수정이 **독립적으로 필요**했으며 **모두 적용된 후**에야 안정적 동작:

| 수정 | 해결한 문제 | 없었다면 |
|------|-----------|---------|
| 수신 루프 중복 제거 | 메시지 바이트 분배 | 채팅 데이터 분실 |
| asyncio.Lock | 소켓 상태 race condition | Errno 9/104/107 |
| 소켓 타임아웃 2초 | 스레드풀 고갈 | I/O 전체 동결 |
| Connection ID 패턴 | 재연결 시 상태 오염 | 5분마다 연결 끊김 |
| 초기화 타임아웃 15초 | 무한 재연결 루프 | 5초 재연결 루프 |

---

## 9. Android ↔ RPI 협력 방어 설계

성공한 통신이 유지되는 이유는 단순한 버그 수정이 아닌 **양측의 방어적 설계 협력**:

### RPI측 방어
- Connection ID로 구 연결의 stale 영향 차단
- 소켓 타임아웃 2초로 스레드풀 항상 건강하게 유지
- Heartbeat miss 3회 허용 (일시적 네트워크 문제 허용)
- preflight check로 BT 환경 문제 조기 감지

### Android측 방어
- 지수 백오프 재연결 (2→4→8→16→30초): 서버 과부하 방지
- PendingMessageQueue: 재연결 후 미전송 메시지 자동 재전송
- startInitialization(): RPI status 미전송을 status_request로 보완
- 초기화 타임아웃 15초 + 타임아웃 시 재연결 대신 모니터링 계속
- MessageParser Mutex: 재연결 중 버퍼 race condition 방지

---

## 10. 향후 플랜 수립을 위한 핵심 교훈

### 교훈 1: 블루투스 RFCOMM의 스트림 특성 이해 필수
- RFCOMM은 TCP처럼 신뢰성 있는 스트림이지만 **메시지 경계가 없음**
- `recv(4096)` 한 번에 여러 메시지 또는 메시지 조각이 올 수 있음
- 반드시 `\n` 기반 버퍼링 파서 필요 (MessageParser, protocol.feed())

### 교훈 2: asyncio + blocking I/O 패턴 주의
- `wait_for(run_in_executor(blocking_recv), timeout)` 패턴은 zombie 스레드 누적
- 반드시 소켓 자체에 `settimeout()` 설정 후 `run_in_executor` 사용
- RPi 4코어 → 기본 스레드풀 8개 → 고갈 속도 매우 빠름

### 교훈 3: 재연결 설계는 양측 협력 필요
- 한쪽만 타임아웃/재연결 로직을 잘 구현해도 다른 쪽이 잘못되면 무한 루프
- 재연결 간격: Android(지수백오프)와 RPI(accept 즉시 재개)의 비대칭 설계가 유효
- 초기화 완료 확인 메커니즘 필요 (현재: status 응답으로 초기화 완료 판단)

### 교훈 4: 동시성 버그는 테스트 환경에서 재현 어려움
- 스레드풀 고갈: 8초 후 발생 → 단위 테스트에서 시간 제한으로 놓치기 쉬움
- Connection ID 패턴: 재연결 타이밍이 수십 ms 수준 → 수동 테스트로 불안정하게 재현
- 동시성 테스트 전략: `asyncio.gather`로 여러 태스크 동시 실행 + 상태 일관성 검증

### 교훈 5: 로깅이 핵심 디버깅 도구
- `75a575c` 커밋에서 대규모 로깅 추가 후 버그 원인 빠르게 식별 가능
- conn_id 같은 컨텍스트 정보를 모든 로그에 포함해야 다중 연결 추적 가능
- 수신/전송 바이트 수 로깅이 스레드풀 고갈 진단에 결정적이었음

---

## 11. 현재 상태 및 남은 과제

### 달성한 것
- Android 앱 → RPI 채팅 전송 성공
- RPI LLM 응답 → Android 수신 성공
- 안정적인 재연결 (무한 루프 없음)
- Heartbeat로 연결 상태 지속 모니터링

### 아직 해결되지 않은 것 (5개 분석 보고서 기반)
1. 한글 메시지 4000자 = 12KB 초과 → 전송 실패 (ChatViewModel.kt)
2. WiFi 설정 전송 형식 불일치 (Android: setting key vs RPI: wifi_config type)
3. 설정 6개 키 runtime 미반영 (openrouter_api_key 등)
4. setting_ack 미구독 → 설정 실패해도 UI에 성공 표시
5. API 키 로그 평문 노출 위험

이 5개 항목이 다음 플랜의 핵심 수정 대상.
