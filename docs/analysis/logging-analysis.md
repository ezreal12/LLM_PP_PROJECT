# 로깅 현황 분석 및 개선 보고서

## 분석 날짜: 2026-03-05

---

## 1. 현황 요약

### 1.1 파일별 로그 포인트 현황

| 파일 | DEBUG | INFO | WARNING | ERROR | 총계 | 평가 |
|------|-------|------|---------|-------|------|------|
| `bluetooth/server.py` | 3 | 10 | 6 | 8 | 27 | 대체로 충분 (일부 누락) |
| `bluetooth/handler.py` | 0 | 0 | 5 | 1 | 6 | 부족 (핸들러 진입 로그 없음) |
| `bluetooth/protocol.py` | 0 | 0 | 2 | 2 | 4 | 부족 (encode/decode 성공 로그 없음) |
| `core/orchestrator.py` | 0 | 13 | 1 | 7 | 21 | 보통 (성능 추적 완전 누락) |
| `core/app.py` | 0 | 4 | 0 | 0 | 4 | 부족 (bt_connected 로그 없음) |
| `core/events.py` | 2 | 0 | 0 | 1 | 3 | 적절 (이벤트 버스 단순 구조) |
| `core/config.py` | 2 | 1 | 1 | 0 | 4 | 보통 (설정 적용 결과 로그 없음) |
| `character/proactive.py` | 0 | 5 | 0 | 1 | 6 | 보통 (트리거 조건 상세 누락) |
| `llm/engine.py` | 1 | 2 | 0 | 1 | 4 | **심각하게 부족** (응답 시간, 토큰 수 없음) |
| `memory/short_term.py` | 2 | 2 | 0 | 0 | 4 | 보통 (overflow 이관 로그 없음) |
| `memory/long_term.py` | 1 | 1 | 0 | 0 | 2 | 부족 (조회 결과 수 없음) |
| `main.py` | 0 | 7 | 0 | 3 | 10 | 적절 |

**총 계**: DEBUG 11 / INFO 45 / WARNING 15 / ERROR 24 = **95개 로그 포인트**

### 1.2 전체 평가

**전반적 수준: 보통 (6/10)**

긍정적 측면:
- `server.py`는 블루투스 핵심 흐름(연결, 수신, heartbeat)을 잘 커버함
- Connection ID 기반 추적이 일관되게 적용됨
- 오류 상황에서 컨텍스트 정보(conn_id, addr)를 포함함

개선 필요 측면:
- LLM 응답 시간(latency) 로그 **전혀 없음** — 가장 심각한 누락
- `handler.py`에 메시지 라우팅 성공/실패 INFO 로그 없음
- `app.py`의 `set_bt_connected()` 변경 시 로그 없음
- 구조화된 로깅(structured logging) 미적용 — 키-값 검색 불가
- 성능 추적(타이밍) 로그 전무

---

## 2. 로그 레벨 문제

### 2.1 레벨이 너무 낮은 로그 (심각한데 DEBUG/INFO)

| 파일 | 라인 | 현재 레벨 | 권장 레벨 | 이유 |
|------|------|-----------|-----------|------|
| `server.py:288` | `전송 실패: 연결 없음` | DEBUG | INFO | 메시지 전송 실패는 정상 흐름이 아님, 빈번하면 연결 문제 시그널 |
| `server.py:298` | `메시지 전송 (RFCOMM)` | DEBUG | DEBUG | 현재 적절 (빈번한 정상 동작) |
| `llm/engine.py:102` | `LLM 요청: '...'` | INFO | INFO | 현재 적절하나 소요시간 없는 것이 문제 |
| `orchestrator.py:262` | `채팅 수신: ...` | INFO | INFO | 현재 적절 |

### 2.2 레벨이 너무 높은 로그 (정상인데 WARNING/ERROR)

| 파일 | 라인 | 현재 레벨 | 권장 레벨 | 이유 |
|------|------|-----------|-----------|------|
| `server.py:183` | `페어링 에이전트 등록 대기 중...` | WARNING | INFO | 최대 3회 시도 중 정상적인 대기 상태 |
| `server.py:239` | `PyBluez advertise_service 실패` | WARNING | INFO | sdptool 폴백으로 처리되는 정상 분기, fallback이므로 INFO 적절 |
| `server.py:493` | `Heartbeat ping 전송 실패 - 재시도 대기` | WARNING | WARNING | 현재 적절 (연결 불안정 신호) |

---

## 3. 누락된 로깅 포인트

### 3.1 블루투스 연결 관련 (CRITICAL)

**[누락 1] 연결 수립 시 MAC 주소 정보 불충분**

현재 `server.py:363`에 `addr`를 로깅하지만, addr 형식이 `(mac_address, port)` 튜플인데
단순히 `%s`로 출력함. 명시적 MAC 주소 파싱이 없음.

```python
# 현재 (server.py:363)
logger.info("RFCOMM 클라이언트 연결: %s (conn_id=%d)", addr, conn_id)

# 권장
mac = addr[0] if isinstance(addr, tuple) else str(addr)
logger.info(
    "RFCOMM 클라이언트 연결: mac=%s port=%s (conn_id=%d)",
    mac, addr[1] if isinstance(addr, tuple) else "?", conn_id
)
```

**[누락 2] recv_loop 종료 원인 코드**

`server.py:455`에서 recv 루프가 종료될 때 정상/비정상 종료를 구분하는 로그 없음.
현재 모든 종료가 동일한 메시지로 출력됨.

```python
# 현재 (server.py:455)
logger.info("RFCOMM recv 루프 종료: %s (conn_id=%d)", addr, conn_id)

# 권장
reason = "정상" if not self._running else "연결_끊김"
logger.info(
    "RFCOMM recv 루프 종료: addr=%s conn_id=%d reason=%s",
    addr, conn_id, reason
)
```

**[누락 3] heartbeat miss_count 현황**

`server.py:487` heartbeat miss_count가 증가할 때 현재 값을 로깅하지 않음.
HEARTBEAT_MAX_MISS에 도달 직전 상황을 추적할 수 없음.

```python
# 현재 (server.py:487) - miss_count 증가만 하고 현재값 로그 없음
self._heartbeat_miss_count += 1

# 권장
self._heartbeat_miss_count += 1
if self._heartbeat_miss_count > 1:
    logger.warning(
        "Heartbeat 미응답 %d/%d회 (conn_id=%d)",
        self._heartbeat_miss_count, HEARTBEAT_MAX_MISS, conn_id
    )
```

**[누락 4] 수신 메시지 크기 로그 없음**

`server.py:423~427`에서 메시지 수신 시 type만 로깅, bytes 크기 없음.

```python
# 현재
logger.debug("메시지 수신: type=%s, conn_id=%d", msg.get("type", "?"), conn_id)

# 권장
logger.debug(
    "메시지 수신: type=%s size=%d conn_id=%d",
    msg.get("type", "?"), len(line), conn_id
)
```

**[누락 5] `_disconnect_client()` 메서드 호출 시 이유 없음**

`server.py:522` `_disconnect_client()`가 호출될 때 왜 강제 해제하는지 이유가 없음.

### 3.2 채팅 흐름 관련 (HIGH)

**[누락 6] LLM 응답 소요 시간 — 가장 심각한 누락**

`llm/engine.py:103`에서 `await self._llm.ainvoke(messages)` 호출 시
소요 시간 측정 로그가 전혀 없음. LLM API가 느린지, 네트워크 문제인지 구분 불가.

```python
# 현재 (engine.py:91~113) - 시간 측정 없음
logger.info("LLM 요청: '%s' (히스토리 %d개)", user_message[:30], len(history))
response = await self._llm.ainvoke(messages)

# 권장
import time
logger.info("LLM 요청: '%s' (히스토리 %d개)", user_message[:30], len(history))
_start = time.monotonic()
response = await self._llm.ainvoke(messages)
_elapsed = time.monotonic() - _start
logger.info("LLM 응답 수신: elapsed=%.2fs model=%s", _elapsed, self._model)
```

**[누락 7] LLM API 실패 시 오류 상세 정보**

`engine.py:110`의 except 블록에서 예외 타입과 상태 코드 없이 `str(e)`만 로깅.
Rate limit인지 네트워크 오류인지 구분 불가.

```python
# 현재
logger.error("LLM 대화 오류: %s", e)

# 권장
logger.error(
    "LLM 대화 오류: type=%s message=%s model=%s",
    type(e).__name__, str(e), self._model,
    exc_info=True  # 스택 트레이스 포함
)
```

**[누락 8] 채팅 처리 전체 소요 시간**

`orchestrator.py:260~343`의 `_on_chat()` 전체 처리 시간 없음.
사용자가 메시지를 보내고 응답 받기까지 총 시간을 알 수 없음.

```python
# 현재 (orchestrator.py:260)
async def _on_chat(self, text: str) -> None:
    logger.info("채팅 수신: %s", text[:50])

# 권장
async def _on_chat(self, text: str) -> None:
    _start = time.monotonic()
    logger.info("채팅 수신: %s", text[:50])
    # ... 처리 ...
    # 완료 시:
    logger.info(
        "채팅 응답 완료: elapsed=%.2fs emotion=%s text=%s",
        time.monotonic() - _start, response.emotion, response.text[:50]
    )
```

**[누락 9] 선제 대화 트리거 시 침묵 시간 상세 정보 부족**

`proactive.py:107`에서 트리거 로그가 있으나, 설정된 timeout 값과 실제 경과 시간을 함께 출력하지 않음.

```python
# 현재
logger.info("선제 대화 트리거 (침묵 %.0f초)", self.get_elapsed_seconds())

# 권장
logger.info(
    "선제 대화 트리거: elapsed=%.0fs timeout=%ds",
    self.get_elapsed_seconds(), self._timeout
)
```

**[누락 10] `_on_chat`에서 장기 메모리 조회 결과 없음**

`orchestrator.py:274`에서 `self._long_mem.get_by_importance(limit=5)` 호출 후
몇 개가 조회되었는지 로그 없음.

```python
# 현재
memories = self._long_mem.get_by_importance(limit=5)

# 권장
memories = self._long_mem.get_by_importance(limit=5)
logger.debug("장기 기억 조회: %d개 로드", len(memories))
```

### 3.3 성능 추적 관련 (MEDIUM)

**[누락 11] 기억 추출 소요 시간**

`orchestrator.py:471`의 LangMem `ainvoke()` 호출 시간 없음.

**[누락 12] SQLite 쿼리 성능**

`long_term.py:65~88` — `store()` 및 `get_by_importance()` 쿼리 시간 없음.
DB 파일이 커지면 느려지는 것을 감지할 수 없음.

**[누락 13] `app.py` BT 연결 상태 변경 로그 없음**

`app.py:67~71`의 `set_bt_connected()` 메서드에 로그가 없음.
EventBus를 통해 이벤트는 발행되나 상태 변경 로그 없음.

```python
# 현재 (app.py:67~71)
async def set_bt_connected(self, connected: bool) -> None:
    self._bt_connected = connected
    event = Events.BT_CONNECTED if connected else Events.BT_DISCONNECTED
    await self._bus.emit(event, {"connected": connected})

# 권장
async def set_bt_connected(self, connected: bool) -> None:
    self._bt_connected = connected
    logger.info("블루투스 연결 상태: %s", "연결됨" if connected else "연결 끊김")
    event = Events.BT_CONNECTED if connected else Events.BT_DISCONNECTED
    await self._bus.emit(event, {"connected": connected})
```

---

## 4. 로그 포맷 개선

### 4.1 현재 포맷 예시

```
2026-03-05 10:30:15,123 [INFO] src.bluetooth.server: RFCOMM 클라이언트 연결: ('AA:BB:CC:DD:EE:FF', 1) (conn_id=1)
2026-03-05 10:30:15,200 [INFO] src.core.orchestrator: 채팅 수신: 안녕하세요
2026-03-05 10:30:16,800 [INFO] src.llm.engine: LLM 요청: '안녕하세요' (히스토리 0개)
2026-03-05 10:30:19,500 [INFO] src.core.orchestrator: 채팅 응답 완료: [happy] 안녕! 오늘 어떻게
```

문제점:
- LLM 응답 시간 3.3초인데 로그에서 알 수 없음
- 총 처리 시간 4.3초인데 어느 단계에서 지연인지 알 수 없음
- 구조화되지 않아 grep으로는 분석 가능하나 로그 집계 도구 활용 불가

### 4.2 권장 포맷 예시 (개선 후)

```
2026-03-05 10:30:15,123 [INFO] src.bluetooth.server: RFCOMM 클라이언트 연결: mac=AA:BB:CC:DD:EE:FF port=1 conn_id=1
2026-03-05 10:30:15,200 [INFO] src.core.orchestrator: 채팅 수신: text=안녕하세요 turn=1
2026-03-05 10:30:15,201 [DEBUG] src.core.orchestrator: 장기 기억 조회: 3개 로드
2026-03-05 10:30:15,210 [INFO] src.llm.engine: LLM 요청: text=안녕하세요 history=0 model=anthropic/claude-3-haiku
2026-03-05 10:30:18,510 [INFO] src.llm.engine: LLM 응답 수신: elapsed=3.30s model=anthropic/claude-3-haiku
2026-03-05 10:30:18,550 [INFO] src.core.orchestrator: 채팅 응답 완료: elapsed=3.35s emotion=happy text=안녕!
```

### 4.3 구조화된 로깅(Structured Logging) 도입 가능성

**현재 상태**: 모든 로그가 포맷 문자열 기반 — grep으로는 분석 가능하나 로그 집계 도구(Grafana, Kibana, Datadog) 활용 불가.

**권장 방향**: `python-json-logger` 라이브러리를 통한 JSON 로깅 선택적 적용

```python
# main.py에서 JSON 핸들러를 선택적으로 추가
# (파일 핸들러는 현재 포맷 유지, 별도 JSON 스트림 추가 가능)
from pythonjsonlogger import jsonlogger

json_handler = logging.StreamHandler()
json_handler.setFormatter(jsonlogger.JsonFormatter(
    "%(asctime)s %(name)s %(levelname)s %(message)s"
))
```

**단기적으로는** 현재 포맷 유지하며 키=값 패턴을 일관되게 적용하는 것이 가장 현실적.

### 4.4 한국어/영어 혼용 현황

현재 상태: **혼용이 존재하나 일관된 패턴으로 정리되어 있음**

- 로그 메시지: 주로 한국어
- 키 이름(conn_id, addr, type): 영어
- 값: 문맥에 따라 혼용

권장: 현재 방식 유지 (한국어 메시지 + 영어 키 이름). 일관성 있음.

---

## 5. 보안 검토

### 5.1 민감 정보 노출 위험

**[낮은 위험] Wi-Fi 비밀번호 — 현재 안전**

`orchestrator.py:364~371`의 `_on_wifi_config()`에서 ssid는 로깅하지만
password는 로깅하지 않음. 현재 안전.

```python
logger.info("Wi-Fi 설정 저장: %s", ssid)  # password 미포함 — OK
```

**[낮은 위험] API 키 — 현재 안전**

`llm/engine.py:28`에서 API 키를 `_api_key`에 저장하지만 로깅하지 않음. 현재 안전.

**[중간 위험] 설정 변경 로그에서 API 키 노출 가능성**

`orchestrator.py:354`의 `_on_setting()`에서 `key`와 `value`를 로깅:

```python
logger.info("설정 변경: %s = %s", key, value)
```

`key`가 `openrouter_api_key`이고 `value`가 실제 API 키인 경우 로그 파일에 기록됨.

```python
# 권장: 민감 키 마스킹
SENSITIVE_KEYS = {"openrouter_api_key", "whisper_api_key", "supertone_api_key", "wifi_password"}
display_value = "***" if key in SENSITIVE_KEYS else value
logger.info("설정 변경: %s = %s", key, display_value)
```

**[낮은 위험] 블루투스 메시지 내용 — 현재 안전**

`server.py:423`에서 메시지 type만 로깅, 내용은 로깅하지 않음. 현재 안전.

---

## 6. 파일별 상세 개선 권장사항

### 6.1 `bluetooth/server.py`

**현재 로그 목록** (27개):
- `BT Preflight 실패: %s` (ERROR)
- `RFCOMM 서버 시작: port=%d, name=%s` (INFO)
- `busctl %s 설정 실패: %s` (WARNING)
- `블루투스 검색 모드 활성화` (INFO)
- `페어링 에이전트 등록 성공 (시도 %d)` (INFO)
- `페어링 에이전트 등록 대기 중... (시도 %d/3)` (WARNING) — 레벨 낮춰야 함
- `페어링 에이전트 등록 확인 실패` (WARNING)
- `[bluetoothctl] %s` (DEBUG)
- `페어링 에이전트 등록 감지` (INFO)
- `[bluetoothctl] 에이전트 등록 실패 감지` (WARNING)
- `에이전트 출력 읽기 오류: %s` (ERROR)
- `SDP 서비스 등록 완료 (PyBluez API)` (INFO)
- `PyBluez advertise_service 실패` (WARNING)
- `SDP 서비스 등록 완료 (sdptool)` (INFO)
- `sdptool 등록 실패: %s` (ERROR)
- `서버 중지됨` (INFO)
- `전송 실패: 연결 없음` (DEBUG) — WARNING으로 검토 필요
- `메시지 전송 (RFCOMM): %s` (DEBUG)
- `RFCOMM 메시지 전송 오류: %s` (ERROR)
- `RFCOMM accept 오류: %s` (ERROR)
- `UTF-8 디코딩 실패: %s` (WARNING)
- `수신 버퍼 오버플로우 감지: %d bytes > %d bytes` (ERROR)
- `메시지 크기 초과: %d bytes > %d bytes` (WARNING)
- `메시지 수신: type=%s, conn_id=%d` (DEBUG)
- `잘못된 JSON: %s` (WARNING)
- `RFCOMM 수신 오류: %s (conn_id=%d)` (ERROR)
- `Heartbeat pong 수신` (DEBUG)
- `Heartbeat ping 전송 실패 - 재시도 대기` (WARNING)
- `Heartbeat ping 전송 예외: %s` (ERROR)
- `Heartbeat 타임아웃 (%d회 미응답)` (WARNING)
- `클라이언트 연결 강제 해제 완료` (INFO)
- `RFCOMM recv 루프 종료: %s` (INFO)
- `RFCOMM 클라이언트 연결: %s (conn_id=%d)` (INFO)

**추가해야 할 로그**:
```python
# 1. heartbeat miss_count 단계별 경고 (server.py ~487 주변)
# miss_count가 증가할 때마다 현재 상태 로깅
logger.warning(
    "Heartbeat 미응답 %d/%d회 (conn_id=%d)",
    self._heartbeat_miss_count, HEARTBEAT_MAX_MISS, conn_id
)

# 2. recv_loop 종료 원인 구분 (server.py ~443 finally 블록)
reason = "server_stop" if not self._running else "connection_lost"
logger.info(
    "RFCOMM recv 루프 종료: addr=%s conn_id=%d reason=%s",
    addr, conn_id, reason
)

# 3. 수신 메시지 크기 (server.py ~423)
logger.debug(
    "메시지 수신: type=%s size=%d conn_id=%d",
    msg.get("type", "?"), len(line), conn_id
)
```

**수정해야 할 로그**:

| 변경 전 | 변경 후 |
|---------|---------|
| `logger.warning("페어링 에이전트 등록 대기 중... (시도 %d/3)", attempt + 1)` | `logger.info("페어링 에이전트 등록 중 (시도 %d/3)", attempt + 1)` |
| `logger.info("RFCOMM 클라이언트 연결: %s (conn_id=%d)", addr, conn_id)` | `logger.info("RFCOMM 클라이언트 연결: mac=%s conn_id=%d", addr[0] if isinstance(addr,tuple) else addr, conn_id)` |

---

### 6.2 `bluetooth/handler.py`

**현재 로그 목록** (6개):
- `type 없는 메시지: %s` (WARNING)
- `메시지 처리 오류 [%s]: %s` (ERROR)
- `알 수 없는 메시지 타입: %s` (WARNING)
- `setting 메시지에 key/value 없음` (WARNING)
- `mic_control 메시지에 enabled 없음` (WARNING)
- `chat 메시지에 text 없음` (WARNING)

**추가해야 할 로그**:
```python
# 1. handle() 진입 시 라우팅 시작 (DEBUG)
async def handle(self, msg: dict) -> None:
    msg_type = msg.get("type")
    logger.debug("메시지 라우팅: type=%s", msg_type)  # 추가
    ...

# 2. 각 핸들러 성공 처리 결과 (DEBUG)
async def _handle_chat(self, msg: dict) -> None:
    text = msg.get("text")
    if not text:
        logger.warning("chat 메시지에 text 없음")
        return
    logger.debug("채팅 메시지 핸들러 실행: text_len=%d", len(text))  # 추가
    await self._on_chat(text)

# 3. pong 수신 로그 없음
async def _handle_pong(self, msg: dict) -> None:
    logger.debug("Pong 수신, heartbeat 카운터 리셋")  # 추가
    if self._on_pong:
        await self._on_pong()
```

---

### 6.3 `bluetooth/protocol.py`

**현재 로그 목록** (4개):
- `type 필드 없는 메시지: %s` (WARNING)
- `메시지 디코딩 오류: %s` (ERROR)
- `type 없는 메시지 무시: %s` (WARNING)
- `JSON 파싱 실패: %s` (ERROR)

**추가해야 할 로그**:
```python
# 1. encode() 크기 초과 예외 전 로그
def encode(self, msg: dict) -> bytes:
    data = json.dumps(msg, ensure_ascii=False) + "\n"
    encoded = data.encode("utf-8")
    if len(encoded) > MAX_MESSAGE_SIZE:
        logger.error(  # 추가
            "메시지 인코딩 크기 초과: %d > %d bytes, type=%s",
            len(encoded), MAX_MESSAGE_SIZE, msg.get("type")
        )
        raise ValueError(...)
    return encoded

# 2. feed() 버퍼 누적 상태 로그
def feed(self, data: bytes) -> list[dict]:
    # 버퍼가 과도하게 커지는 경우 경고
    if len(self._buffer) > MAX_MESSAGE_SIZE * 2:
        logger.warning("프로토콜 버퍼 과다 누적: %d bytes", len(self._buffer))  # 추가
    ...
```

---

### 6.4 `core/orchestrator.py`

**현재 로그 목록** (21개): 전반적으로 주요 흐름 커버.

**추가해야 할 로그**:
```python
# 1. _on_chat() 전체 처리 시간
import time
async def _on_chat(self, text: str) -> None:
    _start = time.monotonic()
    logger.info("채팅 수신: %s", text[:50])
    try:
        ...
        logger.info(
            "채팅 응답 완료: elapsed=%.2fs emotion=%s text=%s",
            time.monotonic() - _start, response.emotion, response.text[:50]
        )
    except Exception as e:
        logger.error(
            "채팅 처리 오류: elapsed=%.2fs error=%s",
            time.monotonic() - _start, e
        )

# 2. 장기 기억 조회 결과
memories = self._long_mem.get_by_importance(limit=5)
logger.debug("장기 기억 조회: %d개", len(memories))  # 추가

# 3. 기억 추출 시작 로그
async def _extract_and_store_memories(self) -> None:
    logger.debug("기억 추출 시작 (turn=%d)", self._short_mem.turn_count)  # 추가
    ...

# 4. 단기->장기 이관 시작 로그
async def _migrate_to_long_term(self, messages: list[dict]) -> None:
    logger.info("단기->장기 이관 시작: %d개 메시지", len(messages))  # 추가
    ...

# 5. 설정 변경 시 API 키 마스킹 (보안)
SENSITIVE_KEYS = {"openrouter_api_key", "whisper_api_key", "supertone_api_key"}
display_value = "***" if key in SENSITIVE_KEYS else value
logger.info("설정 변경: %s = %s", key, display_value)  # 수정
```

---

### 6.5 `core/app.py`

**현재 로그 목록** (4개):
- `상태 변경: %s -> %s` (INFO)
- `마이크: %s` (INFO)
- (set_bt_connected에 로그 없음)

**추가해야 할 로그**:
```python
# 1. set_bt_connected() 로그 (app.py:67)
async def set_bt_connected(self, connected: bool) -> None:
    self._bt_connected = connected
    logger.info("블루투스 연결 상태: %s", "연결됨" if connected else "연결 끊김")  # 추가
    event = Events.BT_CONNECTED if connected else Events.BT_DISCONNECTED
    await self._bus.emit(event, {"connected": connected})
```

---

### 6.6 `llm/engine.py`

**현재 로그 목록** (4개):
- `LLMEngine 초기화 완료 (model=%s)` (INFO)
- `LLM 요청: '...' (히스토리 %d개)` (INFO)
- `LLM 응답 원본: %s` (DEBUG)
- `LLM 대화 오류: %s` (ERROR)
- `LLM 모델 변경: %s` (INFO)

**추가해야 할 로그** (가장 중요):
```python
import time

async def chat(self, user_message, system_prompt, history):
    try:
        ...
        logger.info(
            "LLM 요청: text=%s history=%d model=%s",
            user_message[:30], len(history), self._model
        )
        _start = time.monotonic()
        response = await self._llm.ainvoke(messages)
        _elapsed = time.monotonic() - _start
        logger.info(
            "LLM 응답 수신: elapsed=%.2fs model=%s",
            _elapsed, self._model
        )
        # 느린 응답 경고 (5초 이상)
        if _elapsed > 5.0:
            logger.warning(
                "LLM 응답 지연: elapsed=%.2fs model=%s",
                _elapsed, self._model
            )
        raw = response.content
        logger.debug("LLM 응답 원본: %s", raw[:100])
        return self._parser.parse(raw)

    except Exception as e:
        logger.error(
            "LLM 대화 오류: type=%s message=%s model=%s",
            type(e).__name__, str(e), self._model,
            exc_info=True
        )
        return LLMResponse(text="잠깐, 생각이 잘 안 나...", emotion="neutral")
```

---

### 6.7 `memory/short_term.py`

**현재 로그 목록** (4개): 기본적 동작은 커버됨.

**추가해야 할 로그**:
```python
# 1. get_overflow_messages() — overflow 발생 시 경고
def get_overflow_messages(self) -> list[dict]:
    if len(self._history) >= self._window_size * 0.9:
        logger.info(  # 추가
            "단기 기억 90%% 도달: %d/%d, 이관 준비",
            len(self._history), self._window_size
        )
        return list(self._history)[:5]
    return []
```

---

### 6.8 `memory/long_term.py`

**현재 로그 목록** (2개):
- `장기 기억 DB 초기화: %s` (INFO)
- `기억 저장: [%s] %s (중요도: %.1f)` (DEBUG)

**추가해야 할 로그**:
```python
# 1. get_by_importance() 조회 결과
def get_by_importance(self, limit: int = 10) -> list[dict]:
    ...
    rows = cursor.fetchall()
    logger.debug("장기 기억 조회: %d/%d개 반환", len(rows), limit)  # 추가
    ...

# 2. DB 연결 종료
def close(self) -> None:
    self._conn.close()
    logger.info("장기 기억 DB 연결 종료")  # 추가
```

---

## 7. 최우선 로깅 개선 항목 (Top 10)

바로 적용해야 하는 중요 로그 개선점:

### #1 [CRITICAL] LLM 응답 시간 측정 — `llm/engine.py`
- 영향: 성능 디버깅 불가, 사용자 응답 지연 원인 파악 불가
- 조치: `time.monotonic()` 기반 elapsed 측정 후 INFO 로깅

### #2 [CRITICAL] API 키 설정 변경 시 마스킹 — `core/orchestrator.py`
- 영향: 로그 파일에 API 키 평문 기록 가능
- 조치: SENSITIVE_KEYS 목록으로 `***` 마스킹

### #3 [HIGH] `app.py` BT 연결 상태 변경 로그 추가
- 영향: BT 연결/해제 시점을 로그로 추적 불가 (이벤트만 발행됨)
- 조치: `set_bt_connected()`에 `logger.info()` 추가

### #4 [HIGH] LLM API 오류 상세화 — `llm/engine.py`
- 영향: Rate limit, 네트워크 오류, 인증 오류 구분 불가
- 조치: `type(e).__name__`, `exc_info=True` 추가

### #5 [HIGH] `_on_chat()` 전체 처리 시간 — `core/orchestrator.py`
- 영향: 사용자 응답 E2E 지연 측정 불가
- 조치: 함수 시작/완료 시 `time.monotonic()` elapsed 기록

### #6 [HIGH] heartbeat miss_count 단계별 경고 — `bluetooth/server.py`
- 영향: 연결이 끊기기 직전 상태를 로그로 추적 불가
- 조치: `_heartbeat_loop()`에서 miss_count 증가 시마다 WARNING 로그

### #7 [MEDIUM] recv_loop 종료 원인 구분 — `bluetooth/server.py`
- 영향: 정상 종료 vs 비정상 연결 끊김 구분 불가
- 조치: finally 블록에서 `reason` 변수로 원인 코드 추가

### #8 [MEDIUM] 장기 기억 조회 결과 수 — `core/orchestrator.py`
- 영향: 기억이 로드되지 않는 상황(빈 DB 등) 감지 불가
- 조치: `memories = ...` 이후 `len(memories)` DEBUG 로깅

### #9 [MEDIUM] `handler.py` 메시지 라우팅 진입 로그
- 영향: 어떤 메시지가 핸들러에 도달했는지 DEBUG 레벨 추적 불가
- 조치: `handle()` 메서드 첫 줄에 DEBUG 로그 추가

### #10 [MEDIUM] LLM 느린 응답 자동 감지 경고
- 영향: 5초 이상 응답 지연을 수동으로 로그를 파싱해야만 알 수 있음
- 조치: `elapsed > 5.0` 조건으로 WARNING 로그 추가

---

## 부록: 로깅 레벨 기준 가이드

이 프로젝트에서 적용할 로그 레벨 기준:

| 레벨 | 기준 | 예시 |
|------|------|------|
| DEBUG | 개발/디버깅 시에만 필요, 정상 반복 동작 | 메시지 수신 each, heartbeat pong, LLM 응답 원본 |
| INFO | 중요한 상태 변화, 작업 완료, 서비스 시작/중지 | BT 연결, 채팅 완료, 기억 저장, 서버 시작 |
| WARNING | 예상은 가능하나 주의가 필요한 상태 | heartbeat miss, JSON 파싱 실패, 버퍼 크기 경고 |
| ERROR | 즉각 대응이 필요한 오류, 기능 비정상 | LLM API 실패, RFCOMM 오류, 소켓 오류 |
| CRITICAL | (미사용) 시스템 전체 종료가 필요한 상황 | — |
