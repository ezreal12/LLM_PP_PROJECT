# Phase 1 — 공통 인프라 (서버/안드로이드 양측)

선행 문서: [`00-overview.md`](00-overview.md)
작업량: 1일 / 신규 파일 9개 / 수정 파일 4개 / 단위테스트 3건

## 0. 산출물 체크리스트

- [ ] `emotional-chat/src/core/logging_setup.py` — Formatter / Filter / Handler 일괄 구성
- [ ] `emotional-chat/src/core/perf_log.py` — request_id contextvar + `timed_stage` async/sync context manager
- [ ] `emotional-chat/tests/test_perf_log.py` — 단위 테스트
- [ ] `emotional-chat/main.py` — 신규 setup 함수 호출로 교체 (+30줄)
- [ ] `emotional-chat/src/bluetooth/protocol.py` — 모든 `make_*`에 `req_id`/`server_send_ts` 자동 주입 (+25줄)
- [ ] `android/app/src/main/java/com/emotionalchat/log/PerfLog.kt` — `withTimedStage` inline + `LogContext` ThreadLocal/CoroutineContext
- [ ] `android/app/src/main/java/com/emotionalchat/log/LogContext.kt` — `CoroutineContext.Element` for req_id
- [ ] `android/app/src/main/java/com/emotionalchat/log/FileLogger.kt` — Daily-rotated 파일 핸들러 (백그라운드 코루틴)
- [ ] `android/app/src/test/java/com/emotionalchat/log/PerfLogTest.kt`, `LogContextTest.kt`, `FileLoggerTest.kt`
- [ ] `android/app/src/main/java/com/emotionalchat/data/model/BtMessage.kt` — `ConversationEntry`, `ChatResponse`, `PipelineStatus` 등에 `reqId: String?`, `serverSendTs: Long?` 옵셔널 필드 추가
- [ ] `android/app/src/main/java/com/emotionalchat/MainActivity.kt` — `FileLogger.init(applicationContext)` 호출 (+10줄)

---

## 1. 서버: `src/core/logging_setup.py` (신규)

### 책임
- 콘솔/파일 핸들러, Formatter, ContextFilter를 한 함수에서 구성.
- request_id/stage/elapsed_ms 필드가 없는 LogRecord에도 빈 문자열로 채워 grep 양식 일관성 보장.
- JSON 출력 옵션 (`LOG_FORMAT=json`).

### 인터페이스
```python
def setup_logging(
    *,
    log_dir: Path,
    file_level: int = logging.DEBUG,
    console_level: int = logging.INFO,
    when: str = "midnight",
    backup_count: int = 30,
    fmt: Literal["text", "json"] = "text",
) -> None
```

### 핵심 구성
1. **Formatter (text)**:
   ```
   %(asctime)s.%(msecs)03d [%(levelname)s] req_id=%(req_id)s stage=%(stage)s elapsed_ms=%(elapsed_ms)s %(name)s: %(message)s
   ```
   `datefmt="%Y-%m-%d %H:%M:%S"` 명시 → ms 정밀도 결정성 확보.
2. **Formatter (json)**: `python-json-logger.JsonFormatter` 사용. `requirements.txt`에 `python-json-logger>=2.0` 추가.
3. **ContextFilter**: 모든 LogRecord에 다음 기본 필드 주입.
   ```python
   class ContextFilter(logging.Filter):
       def filter(self, record):
           # contextvars에서 자동 추출
           record.req_id = _req_id_var.get("-")
           record.stage = getattr(record, "stage", "-")
           record.elapsed_ms = getattr(record, "elapsed_ms", "-")
           return True
   ```
4. **핸들러**:
   - `logging.StreamHandler(sys.stderr)` — console_level
   - `logging.handlers.TimedRotatingFileHandler(log_dir/"app.log", when=when, backupCount=backup_count, encoding="utf-8")` — file_level

### 마이그레이션 from main.py
`main.py:31-58` 현재 코드를 `setup_logging(log_dir=Path("logs"))` 한 줄로 대체. 기존 `TimedRotatingFileHandler` 옵션 그대로.

---

## 2. 서버: `src/core/perf_log.py` (신규)

### 책임
- request_id contextvar 정의 및 `new_request()` 진입 함수.
- `timed_stage` async context manager — 진입/완료 자동 로깅 + elapsed 자동 계산.
- 동기 컨텍스트용 `timed_stage_sync` 데코레이터 + context manager.
- 고빈도 stage용 `ThrottledStageLogger`.

### 인터페이스
```python
import contextvars
import time
import uuid
import logging
from contextlib import asynccontextmanager, contextmanager
from typing import Optional

_req_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("req_id", default="-")

def new_request(prefix: str = "") -> str:
    """현재 contextvars에 새 req_id를 할당하고 반환. prefix는 'voice'/'text'/'proactive' 등."""
    rid = (f"{prefix}-" if prefix else "") + uuid.uuid4().hex[:12]
    _req_id_var.set(rid)
    return rid

def current_request_id() -> str:
    return _req_id_var.get("-")

def with_request_id(rid: str):
    """기존 req_id를 현재 컨텍스트에 주입 (예: BT 핸들러가 페이로드의 req_id를 채택)."""
    _req_id_var.set(rid)

@asynccontextmanager
async def timed_stage(
    stage: str,
    logger: logging.Logger,
    *,
    level_enter: int = logging.DEBUG,
    level_exit: int = logging.DEBUG,
    msg_enter: str = "",
    msg_exit: str = "",
    extra: Optional[dict] = None,
):
    """
    진입 시 [stage 진입] 로그, 이탈 시 elapsed_ms 포함 [stage 완료] 로그.
    예외 발생 시에도 elapsed_ms 기록 후 재발생.
    """
    start = time.monotonic()
    extras = {"stage": stage, "elapsed_ms": "0.0"}
    if extra: extras.update(extra)
    if msg_enter:
        logger.log(level_enter, msg_enter, extra=extras)
    try:
        yield extras
    except Exception as e:
        elapsed = (time.monotonic() - start) * 1000
        extras["elapsed_ms"] = f"{elapsed:.1f}"
        logger.error("%s 예외: %s", stage, e, extra=extras, exc_info=True)
        raise
    finally:
        elapsed = (time.monotonic() - start) * 1000
        extras["elapsed_ms"] = f"{elapsed:.1f}"
        if msg_exit:
            logger.log(level_exit, msg_exit, extra=extras)

@contextmanager
def timed_stage_sync(stage, logger, *, level=logging.DEBUG, msg=""):
    """동기 코드용. asyncio.to_thread 외부, 워치독, 콜백 핸들러 등에서 사용."""
    ...

class ThrottledStageLogger:
    """audio_chunk 같은 고빈도 stage. 1초 간격으로 첫/마지막/총건수 집계 출력."""
    def __init__(self, stage: str, logger: logging.Logger, interval_sec: float = 1.0):
        self._stage, self._logger, self._interval = stage, logger, interval_sec
        self._window_start = time.monotonic()
        self._count = 0
        self._first_extras = None
        self._last_extras = None
    def record(self, extras: dict) -> None: ...
    def flush(self) -> None: ...
```

### 사용 예시 (Phase 2에서 적용)
```python
# orchestrator._process_message
async def _process_message(self, text: str, source: str) -> None:
    rid = new_request(prefix=source)
    async with timed_stage(
        "request_total", logger,
        level_exit=logging.INFO,
        msg_enter=f"메시지 수신 (source={source}): {text[:50]}",
        msg_exit="파이프라인 완료 (server-side)",
        extra={"source": source, "text_len": len(text)},
    ):
        async with timed_stage("conv_store_user", logger):
            user_entry = self._conv_store.add("user", source, text)
        async with timed_stage("bt_send_user", logger):
            await self._bt_server.send(MessageProtocol.make_conversation_entry(user_entry))
        # ... 이후 동일 패턴
```

### 단위 테스트 `tests/test_perf_log.py`
- `test_new_request_generates_unique_id`
- `test_timed_stage_logs_enter_and_exit_with_elapsed_under_5pct_drift`
- `test_timed_stage_logs_exception_and_reraises`
- `test_throttled_logger_emits_one_summary_per_interval`
- `test_contextvar_isolation_across_concurrent_tasks` — `asyncio.gather`로 2개 동시 실행 시 각자 다른 req_id 유지

---

## 3. 서버: `src/bluetooth/protocol.py` 수정 (+25줄)

### 변경 전 (현재 `protocol.py:30-200`)
```python
@staticmethod
def make_chat_response(text: str, emotion: str) -> dict:
    return {"type": "chat_response", "text": text, "emotion": emotion}

@staticmethod
def make_conversation_entry(entry: dict) -> dict:
    return {"type": "conversation_entry", "entry": entry}
```

### 변경 후
```python
import time
from src.core.perf_log import current_request_id

def _enrich(msg: dict) -> dict:
    """모든 사용자 흐름 메시지에 req_id/server_send_ts 자동 주입."""
    msg.setdefault("req_id", current_request_id())
    msg["server_send_ts"] = int(time.time() * 1000)  # ms epoch
    return msg

@staticmethod
def make_chat_response(text: str, emotion: str) -> dict:
    return _enrich({"type": "chat_response", "text": text, "emotion": emotion})

@staticmethod
def make_conversation_entry(entry: dict) -> dict:
    return _enrich({"type": "conversation_entry", "entry": entry})

@staticmethod
def make_pipeline_status(state: str, message: str) -> dict:
    return _enrich({"type": "pipeline_status", "state": state, "message": message})
```

### 적용 대상 함수 (전수)
- `make_chat_response`
- `make_conversation_entry`
- `make_conversation_history` (전체 history 회신)
- `make_pipeline_status`
- `make_settings_response`
- `make_audio_stream_ack`
- `make_error`
- `make_memory_*_response`
- `make_profile_response`
- `make_wifi_*` (사용자 흐름인 connect_progress/connect_result만, status broadcast는 제외)

### 제외 대상 (req_id 무관)
- `make_ping` / `make_pong` — heartbeat, 페이로드 최소화 유지
- `make_status` 자동 전송 (연결 직후) — req_id는 `connect-{conn_id}` 형태로 prefix 부여 (별도 인자)

### 안드로이드 호환성 사전 검증 (V1)
```bash
grep -n "ignoreUnknownKeys" android/app/src/main/java/com/emotionalchat/bluetooth/MessageProtocol.kt
```
→ `Json { ignoreUnknownKeys = true }` 설정이 이미 있으면 OK. 없으면 Phase 1에서 추가 (안드로이드 측 변경에 포함).

---

## 4. 안드로이드: `log/PerfLog.kt` (신규)

### 책임
- inline 함수 `withTimedStage(...)` — 람다 실행 전후 elapsed 자동 측정.
- `Log.*` 호출 시 req_id/stage/elapsed_ms를 메시지 prefix로 자동 부착.
- 코루틴 컨텍스트에서 `LogContext` 자동 조회.

### 골격
```kotlin
package com.emotionalchat.log

import android.os.SystemClock
import android.util.Log
import kotlin.coroutines.coroutineContext

/**
 * 단계별 elapsed를 자동 측정하는 inline helper.
 * 사용:
 *   withTimedStage("android_parse", "BTMessageParser") { messages ->
 *       protocol.deserialize(json)
 *   }
 */
suspend inline fun <T> withTimedStage(
    stage: String,
    tag: String,
    level: Int = Log.DEBUG,
    crossinline block: suspend () -> T,
): T {
    val rid = LogContext.current()
    val start = SystemClock.elapsedRealtime()
    Log.println(level, tag, "req_id=$rid stage=$stage elapsed_ms=0.0 [enter]")
    try {
        val result = block()
        val elapsed = SystemClock.elapsedRealtime() - start
        Log.println(level, tag, "req_id=$rid stage=$stage elapsed_ms=$elapsed [exit]")
        FileLogger.appendAsync("$tag req_id=$rid stage=$stage elapsed_ms=$elapsed [exit]")
        return result
    } catch (e: Throwable) {
        val elapsed = SystemClock.elapsedRealtime() - start
        Log.e(tag, "req_id=$rid stage=$stage elapsed_ms=$elapsed [error] ${e.message}", e)
        FileLogger.appendAsync("$tag req_id=$rid stage=$stage elapsed_ms=$elapsed [error] ${e.message}")
        throw e
    }
}

/** 비-suspend(콜백/UI) 영역에서 사용. */
inline fun <T> timedStageBlocking(stage: String, tag: String, block: () -> T): T { ... }

/** 단순 stage 마커 (elapsed 없이 시점만). */
fun stageMark(stage: String, tag: String, msg: String = "") {
    val rid = LogContext.current()
    Log.i(tag, "req_id=$rid stage=$stage $msg")
    FileLogger.appendAsync("$tag req_id=$rid stage=$stage $msg")
}
```

---

## 5. 안드로이드: `log/LogContext.kt` (신규)

### 책임
- 메인 스레드/코루틴에서 현재 req_id를 보관.
- `CoroutineContext.Element`로도 동작해 코루틴 위임 시 자동 전파.

### 골격
```kotlin
package com.emotionalchat.log

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.coroutines.AbstractCoroutineContextElement
import kotlin.coroutines.CoroutineContext
import kotlin.coroutines.coroutineContext

class RequestIdElement(val reqId: String) :
    AbstractCoroutineContextElement(Key) {
    companion object Key : CoroutineContext.Key<RequestIdElement>
}

object LogContext {
    private val threadLocal = ThreadLocal<String>()

    /** 코루틴 컨텍스트가 있으면 그걸, 없으면 ThreadLocal, 둘 다 없으면 "-". */
    suspend fun current(): String {
        val element = coroutineContext[RequestIdElement.Key]
        return element?.reqId ?: threadLocal.get() ?: "-"
    }

    fun currentBlocking(): String = threadLocal.get() ?: "-"

    fun set(rid: String) { threadLocal.set(rid) }
    fun clear() { threadLocal.remove() }
}

/** 수신한 메시지의 req_id로 컨텍스트를 박고 블록 실행. */
suspend inline fun <T> withRequestId(rid: String, crossinline block: suspend () -> T): T =
    withContext(RequestIdElement(rid)) { block() }
```

### 사용 예시 (Phase 3에서 적용)
```kotlin
// BluetoothRepository.processIncomingMessage
private suspend fun processIncomingMessage(message: IncomingMessage) {
    val rid = (message as? IncomingMessage.WithReqId)?.reqId ?: "android-${UUID.randomUUID().toString().take(8)}"
    withRequestId(rid) {
        withTimedStage("android_route", TAG) {
            when (message) {
                is IncomingMessage.ConversationEntry -> { ... _incomingMessages.emit(...) }
                ...
            }
        }
    }
}
```

---

## 6. 안드로이드: `log/FileLogger.kt` (신규)

### 책임
- 모든 `Log.*` 호출과 별개로 **파일 영속화**: `/data/data/com.emotionalchat/files/logs/app-YYYY-MM-DD.log`
- 백그라운드 IO 코루틴 + Channel buffer (UI 스레드 절대 차단 금지).
- 일별 회전 + `MAX_LOG_FILES = 14`로 오래된 파일 삭제.
- 부팅 시 1회 init, 디바이스 종료 시 flush.

### 골격
```kotlin
package com.emotionalchat.log

import android.content.Context
import kotlinx.coroutines.*
import kotlinx.coroutines.channels.Channel
import java.io.File
import java.io.FileWriter
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

object FileLogger {
    private const val MAX_FILES = 14
    private val channel = Channel<String>(capacity = 1024)
    private var scope: CoroutineScope? = null
    private lateinit var logDir: File

    fun init(context: Context) {
        logDir = File(context.filesDir, "logs").apply { mkdirs() }
        scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        scope!!.launch { writerLoop() }
        rotateAndCleanup()
    }

    /** 절대 호출 스레드를 차단하지 않음. 버퍼 가득 차면 가장 오래된 라인 drop. */
    fun appendAsync(line: String) {
        val ts = SimpleDateFormat("yyyy-MM-dd HH:mm:ss.SSS", Locale.US).format(Date())
        val full = "$ts $line"
        if (!channel.trySend(full).isSuccess) {
            // 풀 — drop 후 카운터 증가 (다음 라인에 같이 출력)
        }
    }

    private suspend fun writerLoop() {
        for (line in channel) {
            try {
                FileWriter(currentFile(), /*append=*/true).use { it.appendLine(line) }
            } catch (_: Throwable) { /* 무시 — 디스크 풀 등 */ }
        }
    }

    private fun currentFile(): File {
        val today = SimpleDateFormat("yyyy-MM-dd", Locale.US).format(Date())
        return File(logDir, "app-$today.log")
    }

    private fun rotateAndCleanup() {
        val files = logDir.listFiles { f -> f.name.startsWith("app-") && f.name.endsWith(".log") }
            ?.sortedBy { it.name } ?: return
        val excess = files.size - MAX_FILES
        if (excess > 0) files.take(excess).forEach { it.delete() }
    }

    /** 앱 종료/onTerminate에서 호출. */
    fun shutdown() {
        scope?.cancel()
    }
}
```

### MainActivity.kt 변경 (+10줄)
```kotlin
// MainActivity.onCreate 시작부 (super.onCreate 직후)
FileLogger.init(applicationContext)
```

### 단위 테스트 `FileLoggerTest.kt`
- `test_init_creates_log_dir`
- `test_appendAsync_does_not_block_caller` — 1만건 호출 후 caller thread 차단 시간 < 50ms
- `test_rotates_when_more_than_max_files`
- `test_drops_oldest_when_buffer_full` — Channel capacity 초과 시 정상 동작

---

## 7. 안드로이드: `data/model/BtMessage.kt` 수정 (+10줄)

### 변경
모든 `IncomingMessage` 서브클래스(`ConversationEntry`, `ChatResponse`, `PipelineStatus`, `SettingsResponse`, ...)에 옵셔널 필드 추가.

```kotlin
@Serializable
sealed class IncomingMessage {
    abstract val reqId: String?
    abstract val serverSendTs: Long?

    @Serializable
    @SerialName("conversation_entry")
    data class ConversationEntry(
        val id: String,
        val role: String,
        val source: String,
        val text: String,
        val emotion: String?,
        val timestamp: Long,
        @SerialName("req_id") override val reqId: String? = null,
        @SerialName("server_send_ts") override val serverSendTs: Long? = null,
    ) : IncomingMessage()

    // ... 다른 서브클래스도 동일 패턴
}
```

### MessageProtocol.kt 수정 (+25줄)
- `Json { ignoreUnknownKeys = true; encodeDefaults = false }` 명시적으로 설정 확인
- `deserialize`에서 `req_id`/`server_send_ts` 추출 후 모든 `IncomingMessage` 생성자에 전달
- 송신용 `OutgoingMessage`에도 `clientSendTs: Long?`, `reqId: String?` 옵션 필드 추가 (안드로이드 발신 메시지: chat, audio_chunk 등 — 응답 RTT 측정용)

---

## 8. requirements.txt / build.gradle 변경

### `emotional-chat/requirements.txt`
```diff
+python-json-logger>=2.0.7  # JSON 로그 옵션 (LOG_FORMAT=json)
```

### `android/app/build.gradle`
변경 없음 — `kotlinx.coroutines`, `kotlinx.serialization`, `androidx.lifecycle` 모두 기존 의존성에 포함.

---

## 9. Phase 1 완료 정의 (Definition of Done)

- [ ] 모든 신규 파일이 워크트리에 존재
- [ ] `cd emotional-chat && python3 -m pytest tests/test_perf_log.py -v` 전부 PASS (5건 테스트)
- [ ] `./gradlew :app:testDebugUnitTest --tests "*log.*"` 전부 PASS (안드로이드 단위 3건)
- [ ] `setup_logging`을 호출한 main.py로 서버 부팅 시 `app.log` 첫 라인이 새 포맷(`asctime.msecs req_id=- stage=- elapsed_ms=- ...`)으로 찍힘
- [ ] FileLogger 초기화 후 안드로이드 앱 launch → `/data/data/com.emotionalchat/files/logs/app-{today}.log` 생성 확인 (`adb shell run-as com.emotionalchat ls files/logs/`)
- [ ] BT로 임의 chat 1턴 송수신 → 페이로드에 `req_id`/`server_send_ts` 필드 존재 확인 (`adb logcat | grep BTMessageParser` 또는 서버 `bt_recv` 로그)
- [ ] 기존 안드로이드 앱(req_id 미인식 빌드)이 새 페이로드로 정상 동작 (호환성 회귀 테스트)

Phase 1 완료 후 → Phase 2/3 병렬 시작.
