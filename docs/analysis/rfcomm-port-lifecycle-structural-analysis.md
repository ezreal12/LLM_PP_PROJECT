# RFCOMM 동적 포트 할당 및 서버 라이프사이클 구조적 결함 분석

**분석일**: 2026-03-09
**분석 대상 파일**:
- `emotional-chat/src/bluetooth/server.py`
- `emotional-chat/src/core/orchestrator.py`
- `emotional-chat/main.py`
- `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothConnectionManager.kt`

---

## 1. 문제 요약

서버가 `bluetooth.PORT_ANY`로 RFCOMM 소켓을 바인딩하여 OS가 동적으로 포트를 할당한다. 이전 세션의 소켓이 완전히 정리되지 않은 상태에서 서버를 재시작하면, OS가 이전 포트를 "사용 중"으로 판단하여 다음 포트를 할당한다 (예: port=1 → port=2). Android 측 리플렉션 폴백은 채널 1을 하드코딩하고 있어, 서버 포트가 1이 아닌 경우 이 경로로는 연결이 불가능하다.

핵심 구조적 결함은 **3가지**로 요약된다:

1. **PORT_ANY에 의한 비결정적 포트 할당** — 서버 재시작마다 포트가 변할 수 있음
2. **서버 라이프사이클의 소켓 정리 불완전** — 비정상 종료 시 소켓이 OS에 반환되지 않음
3. **재시도 루프에서 이전 소켓 잔존** — `_bt_retry_loop()`가 실패한 소켓을 정리하지 않음

---

## 2. 코드 추적: RFCOMM 소켓 바인딩

### 2.1 PORT_ANY 사용 (`server.py:103-104`)

```python
self._bt_socket = bluetooth.BluetoothSocket(bluetooth.RFCOMM)
self._bt_socket.bind(("", bluetooth.PORT_ANY))
```

`bluetooth.PORT_ANY`는 PyBluez에서 값 `0`이며, Linux 커널의 RFCOMM 스택에 "사용 가능한 아무 채널을 할당하라"고 요청한다. 커널은 채널 1부터 순차 탐색하여 첫 번째 미사용 채널을 할당한다.

**포트 밀림 시나리오**:

```
세션 1: bind(PORT_ANY) → 커널이 채널 1 할당 → port=1
세션 1: 비정상 종료 (kill -9, 전원 차단 등) → 소켓이 커널에 남음
세션 2: bind(PORT_ANY) → 커널이 채널 1을 "사용 중"으로 판단 → port=2
세션 2: 비정상 종료
세션 3: bind(PORT_ANY) → port=3
... (계속 밀림)
```

커널의 RFCOMM 소켓은 프로세스 종료 시 일반적으로 자동 정리되지만, 다음 조건에서 지연될 수 있다:
- BlueZ 데몬이 소켓 참조를 유지하는 경우
- `sdptool`로 등록한 SDP 레코드가 채널을 점유하는 경우
- 클라이언트 측 소켓이 아직 열려 있어 RFCOMM 세션이 유지되는 경우

### 2.2 할당된 포트 확인 (`server.py:113-119`)

```python
port = self._bt_socket.getsockname()[1]
self._advertise_spp(port)
self._setup_discoverable()
self._actual_port = port
logger.info("RFCOMM 서버 시작: port=%d, name=%s", port, self._device_name)
```

포트 번호가 로그에 기록되지만, Android 클라이언트에게 이 정보를 전달하는 메커니즘이 없다. SDP 서비스 등록이 정상 동작하면 Android가 UUID로 채널을 조회할 수 있지만, BUG-4에서 분석된 대로 SDP 등록 자체가 실패할 수 있다.

---

## 3. 코드 추적: 서버 라이프사이클 정리

### 3.1 정상 종료 경로: `stop()` (`server.py:251-286`)

```python
async def stop(self) -> None:
    self._running = False
    self._is_connected = False
    self._stop_pairing_agent()
    # Discoverable 해제 (busctl)
    await self._cancel_heartbeat()

    # 소켓 정리
    for attr in ("_rfcomm_client_sock", "_bt_socket"):
        sock = getattr(self, attr, None)
        if sock:
            try:
                sock.close()
            except Exception:
                pass
            setattr(self, attr, None)

    # 태스크 정리
    for attr in ("_client_handler_task", "_accept_task"):
        task = getattr(self, attr, None)
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            setattr(self, attr, None)
```

**결함 1: SDP 서비스 등록 해제 누락**

`_advertise_spp()`에서 `bluetooth.advertise_service()` 또는 `sdptool add`로 SDP 레코드를 등록하지만, `stop()`에서 `bluetooth.stop_advertising()` 또는 `sdptool del`을 호출하지 않는다. SDP 레코드가 BlueZ에 잔존하면, 해당 레코드가 참조하는 채널이 "사용 중"으로 표시될 수 있다.

- **관련 코드**: `server.py:229-249` (`_advertise_spp`)
- **누락 코드**: `stop()` 메서드에 SDP 해제 호출 없음 (`server.py:251-286`)

**결함 2: 소켓 닫기 순서의 잠재적 경쟁**

`stop()`에서 소켓을 먼저 닫고(`server.py:266-273`) 태스크를 취소한다(`server.py:275-284`). 이 순서는 의도된 것이다 (소켓을 닫아 블로킹 accept/recv를 해제). 그러나 `_recv_loop`의 `finally` 블록(`server.py:463-475`)에서도 `client_sock.close()`를 호출하므로, 같은 소켓에 대해 `close()`가 두 번 호출될 수 있다. Python의 `bluetooth.BluetoothSocket.close()`는 이미 닫힌 소켓에 대해 예외를 발생시킬 수 있으며, 이 예외는 `except Exception: pass`로 무시된다. 기능적 문제는 아니지만, 리소스 해제 순서가 불명확하다.

### 3.2 비정상 종료 경로 (프로세스 kill, 전원 차단)

서버 프로세스가 SIGKILL이나 전원 차단으로 즉시 종료되면:

1. `stop()`이 호출되지 않음
2. Python 소켓 객체의 `__del__`이 GC에 의해 호출되어 소켓을 닫을 수 있지만, SIGKILL에서는 GC가 동작하지 않음
3. **커널이 프로세스 종료를 감지하고 열린 파일 디스크립터를 회수** — 이것이 주된 정리 메커니즘
4. 그러나 BlueZ 데몬이 해당 RFCOMM 세션의 상태를 업데이트하는 데 시간이 걸릴 수 있음
5. 빠른 재시작(kill 직후 재시작)에서는 커널이 아직 이전 채널을 해제하지 않은 상태일 수 있음

**결론**: 비정상 종료 후 **즉시 재시작**하면 포트 밀림이 발생할 가능성이 높다.

### 3.3 `_recv_loop` 종료 시 클라이언트 소켓 정리 (`server.py:463-475`)

```python
finally:
    async with self._state_lock:
        if self._connection_id == conn_id:
            self._is_connected = False
            self._rfcomm_client_sock = None
    if self._connection_id == conn_id:
        if self._app_state:
            await self._app_state.set_bt_connected(False)
    try:
        client_sock.close()
    except Exception:
        pass
```

이 코드는 클라이언트 소켓(`_rfcomm_client_sock`)만 정리한다. 서버 소켓(`_bt_socket`)은 건드리지 않으므로, accept 루프가 계속 동작하며 새 연결을 대기한다. 이는 올바른 동작이다.

### 3.4 `_replace_connection`에서 이전 연결 정리 (`server.py:328-383`)

```python
async def _replace_connection(self, new_sock, addr) -> None:
    async with self._state_lock:
        # 1. 이전 heartbeat 태스크 취소
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
            self._heartbeat_task = None
        # 2. 이전 recv 루프 태스크 취소
        if self._client_handler_task:
            self._client_handler_task.cancel()
            self._client_handler_task = None
        # 3. 이전 소켓 닫기
        if self._rfcomm_client_sock:
            try:
                self._rfcomm_client_sock.close()
            except Exception:
                pass
        # 4-6. 새 연결 설정
```

**결함 3: 취소된 태스크의 await 누락**

`_replace_connection()`에서 `self._heartbeat_task.cancel()`과 `self._client_handler_task.cancel()`을 호출하지만, `await`하지 않는다. `asyncio.Task.cancel()`은 태스크에 `CancelledError`를 예약할 뿐, 즉시 종료시키지 않는다. 따라서:

- 이전 `_recv_loop`의 `finally` 블록이 아직 실행되지 않은 상태에서 새 `_recv_loop`가 시작될 수 있다
- 이전 `_recv_loop`의 `finally`에서 `client_sock.close()`가 호출되지만, 이미 `_replace_connection`에서 `close()`를 호출했으므로 이중 close가 발생한다
- 기능적으로는 Connection ID 소유권 패턴이 이를 보호하지만, 리소스 정리 타이밍이 비결정적이다

---

## 4. 코드 추적: 오케스트레이터의 BT 라이프사이클 관리

### 4.1 `_try_start_bluetooth()` 실패 시 리소스 정리 (`orchestrator.py:192-208`)

```python
async def _try_start_bluetooth(self) -> bool:
    try:
        await self._bt_server.start()
        return True
    except BluetoothStartError as e:
        logger.error("블루투스 서버 시작 실패: %s", e)
        # ... 로그 출력
        return False
    except Exception as e:
        logger.error("블루투스 서버 시작 중 예기치 않은 오류: %s", e)
        return False
```

**결함 4: 실패 시 부분 생성된 소켓 정리 누락**

`BluetoothServer.start()` (`server.py:85-124`)의 흐름:

```python
# 1단계: 소켓 생성 + 바인드 + 리슨 (server.py:103-105)
self._bt_socket = bluetooth.BluetoothSocket(bluetooth.RFCOMM)
self._bt_socket.bind(("", bluetooth.PORT_ANY))
self._bt_socket.listen(1)

# 2단계: running 플래그 설정 (server.py:112)
self._running = True

# 3단계: SDP 등록 (server.py:114)
self._advertise_spp(port)

# 4단계: Discoverable 설정 (server.py:115)
self._setup_discoverable()
```

소켓 생성(1단계)은 성공했지만, `_advertise_spp()`(3단계)이나 `_setup_discoverable()`(4단계)에서 예외가 발생하면:
- `_bt_socket`은 이미 바인딩된 상태로 열려 있음
- `_running = True`가 설정된 상태
- 예외가 `start()`를 벗어나 `_try_start_bluetooth()`의 `except Exception`에서 잡힘
- **`_bt_socket.close()`가 호출되지 않음** → 소켓이 OS에 반환되지 않아 채널이 점유됨

그러나 실제로 `_advertise_spp()`는 내부에서 모든 예외를 `try-except`로 처리하고, `_setup_discoverable()`의 `busctl` 실패도 `logger.warning`으로 처리되므로, 이 경로에서 예외가 전파될 가능성은 낮다. 다만 `_start_pairing_agent()` (`server.py:150-193`)에서 `subprocess.Popen` 실패 시 예외가 발생할 수 있으며, 이 경우 소켓 누수가 발생한다.

`start()` 메서드의 소켓 생성 블록(`server.py:102-110`)에서만 예외를 잡고, 그 이후에 발생하는 예외에 대한 정리(cleanup) 코드가 없다.

### 4.2 `_bt_retry_loop()`에서 이전 실패 세션의 리소스 잔존 (`orchestrator.py:210-234`)

```python
async def _bt_retry_loop(self) -> None:
    for attempt in range(1, self._BT_MAX_RETRIES + 1):
        await asyncio.sleep(self._BT_RETRY_INTERVAL)
        if await self._try_start_bluetooth():
            return
    self._on_bt_fatal_failure()
```

**결함 5: 재시도 간 소켓 정리 없음**

시나리오:
```
재시도 1: start() → 소켓 생성 성공 → SDP 등록 중 예외 → 실패 반환
          → _bt_socket이 열린 채로 남음 (채널 N 점유)
재시도 2: start() → _running이 False이므로 통과
          → 새 소켓 생성 → bind(PORT_ANY) → 채널 N은 점유 중 → 채널 N+1 할당
          → 또 실패 시 채널 N+1도 점유
재시도 3: 채널 N+2 할당
... (재시도마다 채널이 1씩 밀림)
```

그러나 `start()` 첫 줄(`server.py:91-92`)에서:
```python
if self._running:
    return
```

이전 시도에서 `self._running = True`가 설정된 경우, 두 번째 시도에서 즉시 `return`되어 재시도가 무의미해진다. 이전 시도에서 예외가 `self._running = True` **이후**에 발생한 경우가 이에 해당한다.

**실제 발생 가능한 시나리오**:

1. `start()` → 소켓 생성 성공 (1단계) → `self._running = True` (2단계) → 3단계에서 예외 발생
2. `_try_start_bluetooth()` → `False` 반환
3. `_bt_retry_loop()` 시작
4. 재시도 1: `start()` 호출 → `self._running == True` → 즉시 return → `start()` 성공으로 보임
5. `_try_start_bluetooth()` → `True` 반환 (잘못된 성공)
6. 하지만 `_accept_task`가 없으므로 실제로는 연결 대기를 하지 않음

이것은 **상태 불일치 버그**이다. `_running` 플래그가 `True`이지만 accept 루프가 동작하지 않는 "좀비" 상태가 된다.

### 4.3 오케스트레이터 `stop()` (`orchestrator.py:174-188`)

```python
async def stop(self) -> None:
    if self._bt_retry_task:
        self._bt_retry_task.cancel()
        try:
            await self._bt_retry_task
        except asyncio.CancelledError:
            pass
        self._bt_retry_task = None
    await self._proactive.stop()
    await self._bt_server.stop()
    self._long_mem.close()
```

이 코드는 올바르게:
1. 재시도 태스크를 취소하고 await
2. BluetoothServer.stop()을 호출

그러나 `_bt_retry_loop()` 중간에 취소되면, 마지막 `_try_start_bluetooth()`에서 생성된 부분적 소켓이 정리되지 않을 수 있다. `_bt_server.stop()`이 이를 커버하기는 하지만, `_bt_retry_loop()` 내부에서 `_try_start_bluetooth()` 실패 시 중간 상태의 소켓은 여전히 문제이다.

---

## 5. 구조적 결함 목록

| # | 결함 | 위치 | 심각도 | 설명 |
|---|------|------|--------|------|
| **F1** | PORT_ANY 비결정적 할당 | `server.py:104` | **높음** | 서버 재시작마다 포트가 변하여 Android 리플렉션 폴백이 실패 |
| **F2** | SDP 등록 해제 누락 | `server.py:251-286` (`stop()`) | **중간** | `stop()`에서 `bluetooth.stop_advertising()` 또는 `sdptool del`을 호출하지 않아 SDP 레코드가 잔존 |
| **F3** | `_replace_connection()`에서 취소 태스크 미대기 | `server.py:332-339` | **낮음** | 취소된 태스크의 `finally` 블록 실행 전에 새 태스크가 시작될 수 있음 (Connection ID 패턴이 보호하므로 기능적 영향은 낮음) |
| **F4** | `start()` 중간 실패 시 소켓 정리 누락 | `server.py:102-124` | **중간** | 소켓 생성 후 다른 단계에서 예외 발생 시 소켓이 열린 채 남음 |
| **F5** | `_running` 플래그 상태 불일치 | `server.py:91-92`, `112` | **높음** | `start()` 중간 실패 시 `_running=True`가 남아 재시도가 무의미한 `return`으로 빠짐 |
| **F6** | 재시도 루프에서 이전 소켓 미정리 | `orchestrator.py:210-234` | **중간** | `_bt_retry_loop()`가 실패한 세션의 소켓을 정리하지 않아 채널 점유 누적 |
| **F7** | 프로세스 비정상 종료 후 빠른 재시작 시 포트 밀림 | (시스템 수준) | **높음** | 커널이 이전 세션의 RFCOMM 채널을 해제하기 전에 새 세션이 시작되면 포트가 밀림 |

---

## 6. 영향 범위

### 6.1 Android 연결 실패 시나리오

```
[서버] PORT_ANY → port=2 할당
[서버] SDP 등록 실패 (BUG-4: bluetoothd -C 미설정)
[Android] 1단계 Secure RFCOMM: UUID로 SDP 조회 → SDP 없음 → 실패
[Android] 2단계 Insecure RFCOMM: UUID로 SDP 조회 → SDP 없음 → 실패
[Android] 3단계 리플렉션: createRfcommSocket(1) → 채널 1 연결 시도 → 서버는 채널 2에서 대기 → 실패
[결과] 모든 연결 경로 차단
```

이 시나리오에서 3개의 버그가 동시에 작용한다:
- **BUG-4**: SDP 등록 실패 → 1, 2단계 실패
- **BUG-5**: 리플렉션 채널 1 하드코딩 → 3단계 실패
- **본 분석의 F1**: PORT_ANY가 채널 2를 할당하여 BUG-5의 영향을 결정적으로 만듦

### 6.2 서버 안정성 영향

- **F5** (상태 불일치): 서버가 "시작됨" 상태이지만 실제로 연결을 수락하지 못하는 좀비 상태. 10회 재시도가 모두 "성공"으로 판단되어 `_on_bt_fatal_failure()`가 호출되지 않음
- **F4 + F6**: 재시도마다 소켓이 누적되어 RFCOMM 채널이 점진적으로 고갈됨 (이론적, 실제로는 F5가 먼저 발생)

---

## 7. 포트 고정 vs 동적 할당 트레이드오프 분석

### 7.1 고정 포트 방식 (예: `bind(("", 1))`)

| 장점 | 단점 |
|------|------|
| Android 리플렉션 폴백이 항상 성공 (채널 1 매칭) | "Address already in use" 오류 발생 가능 |
| 서버 재시작 시에도 포트 일관성 | 다른 서비스가 채널 1을 사용 중이면 시작 불가 |
| SDP 없이도 연결 가능 (채널 번호 합의) | 유연성 부족 |

### 7.2 "Address already in use" 대응 방안

고정 포트 사용 시 이전 세션의 소켓이 남아있으면 `bind()` 시 `OSError: [Errno 98] Address already in use`가 발생한다.

**대응 방법 1: SO_REUSEADDR 설정**
```python
sock = bluetooth.BluetoothSocket(bluetooth.RFCOMM)
sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
sock.bind(("", 1))
```
RFCOMM 소켓에서 `SO_REUSEADDR`이 동작하는지는 커널 버전에 따라 다르다. BlueZ/RFCOMM에서는 일반적으로 지원되지 않을 수 있다.

**대응 방법 2: 재시도 + 지연**
```python
for attempt in range(5):
    try:
        sock.bind(("", 1))
        break
    except OSError as e:
        if "Address already in use" in str(e):
            time.sleep(2)
            continue
        raise
```

**대응 방법 3: 하이브리드 (권장)**
```python
PREFERRED_PORT = 1
try:
    sock.bind(("", PREFERRED_PORT))
except OSError:
    logger.warning("채널 %d 사용 불가, PORT_ANY로 대체", PREFERRED_PORT)
    sock.bind(("", bluetooth.PORT_ANY))
```

### 7.3 권장 방식: 고정 포트 우선 + PORT_ANY 폴백

가장 안정적인 조합:
1. 서버: 채널 1 우선 → 실패 시 PORT_ANY → 할당된 포트를 SDP에 등록
2. Android: SDP 조회 우선 → 실패 시 채널 1 → 채널 2 → ... 순차 시도

---

## 8. 권장 수정 방향

### 8.1 서버 측 (우선순위 순)

**P0: `start()` 중간 실패 시 정리 + `_running` 플래그 일관성 (F4, F5)**

```python
async def start(self) -> None:
    if self._running:
        return
    # ... preflight_check ...
    try:
        self._bt_socket = bluetooth.BluetoothSocket(bluetooth.RFCOMM)
        self._bt_socket.bind(("", bluetooth.PORT_ANY))
        self._bt_socket.listen(1)
    except Exception as e:
        raise BluetoothStartError(...) from e

    # ★ _running을 소켓 바인딩 성공 후, accept 루프 시작 직전에 설정
    # ★ 이후 단계 실패 시 정리 코드 추가
    try:
        port = self._bt_socket.getsockname()[1]
        self._advertise_spp(port)
        self._setup_discoverable()
        self._actual_port = port
        self._running = True  # ← 모든 초기화 성공 후에 설정
        self._accept_task = asyncio.create_task(self._rfcomm_accept_loop())
    except Exception as e:
        # 정리: 소켓 닫기
        try:
            self._bt_socket.close()
        except Exception:
            pass
        self._bt_socket = None
        raise BluetoothStartError(...) from e
```

**P0: 고정 포트 우선 바인딩 (F1)**

```python
PREFERRED_RFCOMM_PORT = 1

try:
    self._bt_socket.bind(("", PREFERRED_RFCOMM_PORT))
except OSError:
    logger.warning("RFCOMM 채널 %d 사용 불가 → PORT_ANY 사용", PREFERRED_RFCOMM_PORT)
    self._bt_socket.bind(("", bluetooth.PORT_ANY))
```

**P1: `stop()`에서 SDP 등록 해제 (F2)**

```python
async def stop(self) -> None:
    # ... 기존 코드 ...
    # SDP 서비스 해제
    try:
        if self._bt_socket:
            bluetooth.stop_advertising(self._bt_socket)
    except Exception:
        pass
```

**P1: 재시도 전 명시적 정리 (F6)**

`_bt_retry_loop()`에서 각 재시도 전에 `self._bt_server.stop()`을 호출하거나, `_try_start_bluetooth()` 실패 시 소켓을 명시적으로 정리:

```python
async def _bt_retry_loop(self) -> None:
    for attempt in range(1, self._BT_MAX_RETRIES + 1):
        await asyncio.sleep(self._BT_RETRY_INTERVAL)
        # ★ 이전 실패 세션 정리
        await self._bt_server.stop()
        if await self._try_start_bluetooth():
            return
    self._on_bt_fatal_failure()
```

### 8.2 Android 측

**P0: 리플렉션 폴백 다중 채널 시도 (BUG-5의 수정 방안 참조)**

`BluetoothConnectionManager.kt:302-318`에서 채널 1 하드코딩을 `intArrayOf(1, 2, 3, 4, 5)` 순차 시도로 변경. 서버가 고정 포트 1을 사용하게 되면 채널 1을 최우선으로 배치.

---

## 9. 결론

RFCOMM 동적 포트 할당 문제는 단독으로는 심각하지 않지만, SDP 등록 실패(BUG-4)와 Android 리플렉션 채널 하드코딩(BUG-5)이 결합되면 **모든 연결 경로가 차단**되는 치명적 상태를 만든다.

서버 라이프사이클에서는 `_running` 플래그 상태 불일치(F5)가 가장 심각하다. `start()` 중간 실패 시 `_running=True`가 남아 재시도가 의미 없는 `return`으로 빠지며, 서버가 "정상 시작됨"으로 보고되지만 실제로는 연결을 수락할 수 없는 좀비 상태가 된다.

권장 수정 우선순위:
1. **F5**: `_running` 플래그를 모든 초기화 완료 후에 설정
2. **F1**: 고정 포트(채널 1) 우선 바인딩 + PORT_ANY 폴백
3. **F4**: `start()` 중간 실패 시 소켓 정리
4. **F6**: 재시도 루프에서 이전 세션 정리
5. **F2**: `stop()`에서 SDP 등록 해제
