# BT Server 안정성 심층 분석 보고서

## 분석 날짜: 2026-03-05
## 분석 대상: `emotional-chat/src/bluetooth/server.py` (Connection ID 패턴 기반 v2)
## 분석자: Claude Code 자동 분석

---

## 요약 (Executive Summary)

발견된 잠재적 문제: **9개** (CRITICAL 1, HIGH 3, MEDIUM 3, LOW 2)
검증된 정상 동작: **6개 영역**
권장사항: **7개**

전반적으로 Connection ID 기반 소유권 패턴은 잘 설계되어 있으며, asyncio.Lock을 활용한 동시성 보호도 견고하다. 그러나 `asyncio.Lock` 내부에서 태스크를 생성하는 패턴, `accept()` 블로킹 해제 메커니즘 부재, heartbeat miss_count 카운팅 타이밍 문제 등 실제 운영 환경에서 문제를 일으킬 수 있는 엣지 케이스가 존재한다.

---

## 1. 검증된 정상 동작

### 1.1 Connection ID 소유권 패턴

`_replace_connection()` (라인 322~363)과 `_recv_loop()` (라인 365~455)는 `conn_id`를 캡처 변수로 사용하여 이전 루프 태스크가 새 연결의 상태를 오염시키지 않도록 보호한다.

핵심 검증:
- `_recv_loop()`의 루프 진입 시점(라인 378)과 데이터 수신 후(라인 390) 두 군데에서 `self._connection_id != conn_id` 체크가 이루어진다.
- `finally` 블록(라인 443~455)에서도 `conn_id`를 비교하여 공유 상태(`_is_connected`, `_rfcomm_client_sock`)를 변경하기 전 소유권을 확인한다.
- `test_recv_loop_respects_connection_id` 테스트가 이 동작을 검증한다.

**결론: 정상 동작 확인**

### 1.2 소켓 타임아웃 기반 스레드풀 관리

`_replace_connection()`의 라인 347에서 `new_sock.settimeout(2.0)`을 설정한다. 이로 인해 `run_in_executor(None, client_sock.recv, 4096)` 호출은 최대 2초 후 `OSError("timed out")`를 발생시키며, `_recv_loop()`의 라인 434에서 이를 `continue`로 처리하여 스레드를 반환한다.

`wait_for + run_in_executor` 패턴 대신 소켓 자체 타임아웃을 사용하는 것은 좀비 스레드 누적을 방지하는 올바른 선택이다. 스레드풀 기본 크기는 `min(32, os.cpu_count() + 4)` (Python 3.8+ 기준)이며, recv 스레드가 최대 2초 점유하므로 실질적인 고갈 위험은 낮다.

**결론: 정상 동작 확인**

### 1.3 Heartbeat 동시성 안전성

`_heartbeat_loop()`는 `conn_id`를 인자로 받아 `self._connection_id != conn_id` 체크(라인 485, 500)를 수행한다. 연결 교체 시 이전 heartbeat 루프는 Lock 획득 후 자신이 소유자가 아님을 감지하고 `break`한다.

`on_pong_received()`(라인 469~473)는 `_state_lock`을 통해 `_heartbeat_miss_count`를 0으로 리셋하며, Lock 보호하에 원자적으로 동작한다.

**결론: 정상 동작 확인**

### 1.4 Lock 데드락 방지 설계

`send()` 메서드는 Lock 내부(라인 286~290)에서 소켓 참조를 복사한 후 Lock을 해제하고, Lock 밖에서 실제 I/O를 수행한다. 이는 Lock 내부에서 블로킹 I/O가 발생하는 패턴을 방지한다.

`_heartbeat_loop()`의 라인 499에서 타임아웃 처리를 Lock 내부에서 직접 수행하여 별도의 메서드 호출로 인한 이중 Lock 획득(재진입 시도) 위험을 회피하였다.

**결론: 데드락 방지 설계 확인**

### 1.5 버퍼 오버플로우 방지

`_recv_loop()`의 라인 404~409에서 `MAX_BUFFER_SIZE`(1MB) 초과 시 `break`하여 루프를 종료한다. 라인 415~419에서 개별 메시지가 `MAX_MESSAGE_SIZE`(4KB) 초과 시 무시(continue)한다. 두 단계 방어선이 구축되어 있다.

**결론: 정상 동작 확인**

### 1.6 UTF-8 디코딩 오류 처리

`_recv_loop()`의 라인 393~400에서 `UnicodeDecodeError` 발생 시 해당 청크를 스킵하고 루프를 계속 진행한다. 손상된 바이트를 hex 로그로 남겨 디버깅을 돕는다.

**결론: 정상 동작 확인**

---

## 2. 발견된 잠재적 문제

---

### 문제 1: Lock 내부에서 asyncio.Task 생성 (이벤트 루프 차단 위험)

- **심각도**: HIGH
- **위치**: `server.py:353-358` (`_replace_connection` 내 `async with self._state_lock` 블록)
- **코드**:
  ```python
  async with self._state_lock:
      ...
      self._client_handler_task = asyncio.create_task(
          self._recv_loop(new_sock, addr, conn_id)
      )
      self._heartbeat_task = asyncio.create_task(
          self._heartbeat_loop(conn_id)
      )
  ```
- **재현 조건**: 새 클라이언트가 연결될 때마다 발생 (정상 경로)
- **영향**: `asyncio.create_task()`는 태스크를 이벤트 루프 큐에 등록하는 경량 연산이므로, 기술적으로 Lock을 들고 있어도 블로킹되지 않는다. 그러나 Lock을 보유한 채로 이벤트 루프에 스케줄링이 발생하므로, 새 태스크가 즉시 Lock을 획득하려 시도하면 `_replace_connection`이 Lock을 해제하기 전까지 새 태스크는 대기한다. 이는 설계 의도와 일치하지만, 코드 가독성과 유지보수성을 저하시킨다. 실질적 블로킹 위험은 낮다.
- **권장 수정**: 태스크 생성을 Lock 블록 밖으로 이동하고, Lock 내부에서는 태스크 참조 변수만 `None`으로 초기화한 뒤 Lock 해제 후 태스크를 생성하도록 리팩토링을 권장한다.

---

### 문제 2: `_rfcomm_accept_loop()`에서 stop() 호출 시 accept 블로킹 해제 불가

- **심각도**: CRITICAL
- **위치**: `server.py:308-320` (`_rfcomm_accept_loop`)와 `server.py:249-282` (`stop`)
- **재현 조건**: 연결이 없는 상태에서 `stop()`을 호출할 때
- **코드 흐름**:
  ```
  stop() 호출:
    1. self._running = False
    2. _accept_task.cancel()
    3. await _accept_task  ← CancelledError 전파 대기

  _rfcomm_accept_loop():
    while self._running:
      client_sock, addr = await loop.run_in_executor(
          None, self._bt_socket.accept   ← 스레드풀에서 블로킹 중
      )
  ```
- **영향**: `self._bt_socket.accept`는 스레드풀 스레드에서 실행 중이다. `_accept_task.cancel()`은 asyncio 태스크에 CancelledError를 전달하지만, `run_in_executor`로 제출된 스레드풀 작업은 취소되지 않는다. 블루투스 소켓이 `stop()`에서 `close()`되는 것은 `_accept_task`가 `await`된 이후(라인 267~270)이므로, 시퀀스 문제가 있다. `_accept_task` 취소 후 `await`할 때 태스크가 `run_in_executor`의 `Future`를 대기 중이라면 CancelledError는 asyncio 태스크를 취소하지만 스레드는 계속 `accept()`에서 블로킹된다. 소켓이 닫힐 때까지 스레드는 반환되지 않는다. `stop()` 라인 273~280에서 `_bt_socket.close()`를 수행하면 블로킹 중인 `accept()`가 해제되지만, 이는 `await _accept_task` 이후다. 따라서 `stop()` 완료까지 최대 소켓 accept 대기 시간만큼 지연이 발생할 수 있다.
- **실제 영향**: 서버 종료 시 `stop()`이 완전히 반환되기까지 수초~수십 초 지연 발생 가능. 단, `_bt_socket.close()`가 `accept()`를 unblock하는 것은 OS 소켓 구현에 의존적이며, 일부 환경에서는 정상 작동하지 않을 수 있다.
- **권장 수정**: `stop()` 메서드에서 `_accept_task.cancel()` 이전에 `_bt_socket.close()`를 먼저 호출하도록 순서를 변경한다. 또는 `_bt_socket.settimeout()`을 설정하여 `accept()`가 일정 시간마다 반환되도록 한다.

---

### 문제 3: Heartbeat miss_count 카운팅 타이밍 문제 (ping 전송 전 증가)

- **심각도**: MEDIUM
- **위치**: `server.py:484-515` (`_heartbeat_loop`)
- **코드 흐름**:
  ```python
  await asyncio.sleep(HEARTBEAT_INTERVAL)  # 30초 대기

  async with self._state_lock:
      ...
      self._heartbeat_miss_count += 1  # ← ping 전송 전에 먼저 증가

  result = await self.send(MessageProtocol.make_ping())  # 그 다음 ping 전송

  async with self._state_lock:
      if self._heartbeat_miss_count >= HEARTBEAT_MAX_MISS:  # 체크
          ...
  ```
- **재현 조건**: 정상적인 heartbeat 루프 실행 중 항상 발생
- **영향 1 (초과 카운팅)**: ping을 보내기 전에 miss_count를 1 증가시킨다. 즉, 1회차 ping 전송 직후 Android가 즉시 pong을 보내도, `on_pong_received()`가 호출되기 전에 miss_count는 이미 1이 된다. 만약 `on_pong_received()`가 Lock 경쟁으로 지연되면, ping 2회차 루프에서 miss_count가 2가 되고 pong이 도달해도 시간 순서에 따라 0으로 리셋되거나 2가 유지된다. 이는 의도한 동작("N회 미응답")과 완벽히 일치하지 않는다. 실제로는 "N회 ping 전송 후 miss_count가 N 이상"이므로, 첫 번째 pong이 약간 지연되는 경우에도 연결이 끊길 수 있다.
- **영향 2 (pong이 ping보다 먼저 도착하는 경우)**: 이론적으로는 발생하기 어렵지만, pong이 ping보다 먼저 도착하면 `on_pong_received()`에서 miss_count를 0으로 리셋한 뒤 heartbeat 루프에서 1로 증가시키므로 이 경우 음수가 될 가능성은 없다. 순서가 보장된다.
- **실제 miss_count 누적 시간**: 30초(sleep) × 3회(MAX_MISS) = 90초. Android가 90초 동안 한 번도 pong을 보내지 않아야 연결 끊김이 발생한다. 과도하게 관대하거나 적절한 수준이다.
- **권장 수정**: ping을 먼저 전송하고, 다음 루프 시작 시 miss_count를 증가시키는 패턴이 더 직관적이다. 또는 명칭을 "ping_sent_count"로 변경하여 의미를 명확히 한다.

---

### 문제 4: `send()` 메서드의 Lock 해제 후 소켓 무효화 위험

- **심각도**: HIGH
- **위치**: `server.py:284-304` (`send`)
- **코드**:
  ```python
  async with self._state_lock:
      if not self._is_connected or not self._rfcomm_client_sock:
          return False
      sock_ref = self._rfcomm_client_sock  # Lock 내에서 복사

  # Lock 해제 후 I/O 시작
  await loop.run_in_executor(None, sock_ref.send, data.encode("utf-8"))
  ```
- **재현 조건**: Lock 해제 직후 `_replace_connection()`이 호출되어 이전 소켓을 `close()`한 경우
- **영향**: Lock을 해제한 뒤 `run_in_executor`로 `sock_ref.send()`를 호출하는 시점에, `_replace_connection()`이 동시에 호출되어 `self._rfcomm_client_sock.close()`를 실행할 수 있다. 이 경우 `sock_ref.send()`는 닫힌 소켓에 데이터를 쓰려 시도하여 `OSError`를 발생시킨다. 현재 코드는 라인 300~303에서 이 예외를 잡아 `_is_connected = False`로 설정하고 `False`를 반환하므로, 기능적으로는 안전하게 처리된다.
- **추가 고려**: 예외 처리 블록(라인 302~303)에서 `async with self._state_lock`을 사용해 `_is_connected = False`로 설정하는데, 이 시점에는 이미 새 연결로 `_is_connected = True`가 설정되어 있을 수 있다. 이로 인해 새 연결의 `_is_connected`가 오래된 예외에 의해 `False`로 잘못 설정되는 **상태 오염이 발생한다**.
- **구체적 시나리오**:
  1. 연결 A로 `send()` 시작 → Lock 해제 → I/O 시작
  2. Android가 즉시 재연결 → `_replace_connection()` 실행 → 연결 B 설정 (`_is_connected = True`)
  3. 연결 A의 `sock_ref.send()` OSError 발생
  4. 예외 처리에서 `_is_connected = False` 설정 (연결 B의 상태가 오염됨)
- **권장 수정**: `send()`의 예외 처리 블록에서 `_is_connected = False`를 설정하기 전, 현재 `_rfcomm_client_sock`이 `sock_ref`와 동일한지 확인하는 소유권 체크가 필요하다.

---

### 문제 5: `_recv_loop` finally 블록에서 취소된 태스크의 Lock 획득

- **심각도**: MEDIUM
- **위치**: `server.py:443-454` (`_recv_loop` finally 블록)
- **재현 조건**: `_replace_connection()`이 이전 태스크를 `cancel()`한 직후 해당 태스크의 finally 블록 실행 시
- **코드**:
  ```python
  finally:
      async with self._state_lock:  # CancelledError 전파 중에 Lock 획득 시도
          if self._connection_id == conn_id:
              self._is_connected = False
              self._rfcomm_client_sock = None
  ```
- **영향**: Python asyncio에서 취소된 태스크는 `CancelledError`가 발생한 지점에서 예외를 전파하지만, `finally` 블록은 정상 실행된다. 그러나 `async with self._state_lock`이 포함된 `finally` 블록 내에서 `await`가 발생한다. 이 `await` 포인트에서 또다시 `CancelledError`가 전파될 수 있어, Lock을 획득하지 못한 채 finally 블록이 불완전하게 실행될 위험이 있다. `_replace_connection()`은 Lock을 보유한 채로 태스크를 `cancel()`하므로, 해당 Lock이 해제될 때까지 finally 블록의 `async with self._state_lock`은 대기해야 한다. 이 대기 도중 재차 `CancelledError`가 발생하면 최종 정리(`_is_connected = False`)가 실행되지 않는다.
- **실제 영향 평가**: Python 3.9+에서 asyncio는 취소된 태스크의 `finally`에서 발생하는 추가 `CancelledError`를 일반적으로 억제하지 않으므로 이론적 위험은 존재한다. 그러나 `_replace_connection()`이 Lock을 해제한 직후 `conn_id` 체크에서 False가 되어 상태 변경이 스킵되므로, 실제 영향은 제한적이다.
- **권장 수정**: finally 블록에서 Lock 내 상태 정리를 `asyncio.shield()`로 보호하거나, 동기적 Flag 변수를 사용하는 방식을 고려한다.

---

### 문제 6: `_start_pairing_agent()`에서 동기 블로킹 (`time.sleep`) 호출

- **심각도**: HIGH
- **위치**: `server.py:164-186` (`_start_pairing_agent`)
- **재현 조건**: `start()` → `_setup_discoverable()` → `_start_pairing_agent()` 호출 시
- **코드**:
  ```python
  time.sleep(1)          # 라인 164
  time.sleep(0.5)        # 라인 169
  time.sleep(0.5)        # 라인 174
  time.sleep(1)          # 라인 186
  ```
  (최대 3회 시도 시 최대: 1 + (0.5 + 0.5 + 1) × 3 = 7초)
- **영향**: `_start_pairing_agent()`는 `start()` 메서드 내에서 직접 호출된다. `start()`는 `async` 메서드이지만, `_start_pairing_agent()`는 동기 메서드로 내부에서 `time.sleep()`을 사용한다. 이는 asyncio 이벤트 루프를 최대 7초간 완전히 블로킹한다. 이 기간 동안 다른 모든 asyncio 태스크(기존 연결 처리, 메시지 수신 등)가 정지된다.
- **실제 영향**: `start()`는 서버 초기화 시 1회만 호출되므로 런타임 영향은 제한적이다. 그러나 블루투스 에이전트 등록이 3회 모두 실패하는 환경에서는 초기화가 7초 지연된다.
- **권장 수정**: `_start_pairing_agent()`를 `async` 메서드로 변환하고 `time.sleep`을 `await asyncio.sleep`으로 교체하거나, 별도 스레드에서 실행한다.

---

### 문제 7: 선제 채팅(Proactive) 전송 시 연결 없음 상태 처리

- **심각도**: LOW
- **위치**: `orchestrator.py:553-557` (`_on_proactive_trigger`)와 `server.py:284-304` (`send`)
- **재현 조건**: `ProactiveEngine`이 트리거되었지만 BT 클라이언트가 연결되지 않은 상태
- **코드** (`orchestrator.py`):
  ```python
  await self._bt_server.send(
      MessageProtocol.make_chat_response(response.text, response.emotion)
  )
  ```
- **영향**: `send()`는 연결이 없으면 즉시 `False`를 반환하고 LLM 응답이 사라진다. 에러 처리나 큐잉 없이 응답이 조용히 버려진다. 선제 채팅을 위해 이미 LLM 호출 비용이 발생했음에도 불구하고 아무런 추적 없이 폐기된다.
- **권장 수정**: `_on_proactive_trigger()`에서 `send()` 결과를 확인하고, 실패 시 WARNING 로그 및 선택적으로 메시지를 큐에 저장하는 메커니즘 추가를 권장한다.

---

### 문제 8: `_disconnect_client()`와 `_heartbeat_loop()` 간 소켓 close 충돌

- **심각도**: MEDIUM
- **위치**: `server.py:522-548` (`_disconnect_client`)와 `server.py:506-513` (`_heartbeat_loop`)
- **재현 조건**: heartbeat 타임아웃이 발생하는 동시에 외부에서 `_disconnect_client()` 호출 시
- **영향**: 두 메서드 모두 `_state_lock` 보호 하에 `_rfcomm_client_sock.close()`를 호출한다. Lock으로 보호되므로 동시에 실행되지 않는다. 첫 번째 진입자가 소켓을 닫고 `None`으로 설정하면, 두 번째 진입자는 `if self._is_connected` 또는 `if self._rfcomm_client_sock` 체크에서 조기 반환한다. 기능적으로 안전하지만, `_heartbeat_loop`가 `_rfcomm_client_sock = None`으로 설정한 후 `_disconnect_client()`가 Lock을 획득해 `if not self._is_connected: return`으로 빠져나가도 `_client_handler_task.cancel()`이 실행되지 않는 경우가 있다. heartbeat 타임아웃 시 `_client_handler_task`를 취소하지 않는다.
- **추가 발견**: `_heartbeat_loop()` (라인 506~514)에서 소켓을 닫고 `_is_connected = False`로 설정하지만, `_client_handler_task`나 `_heartbeat_task` 자체는 취소하지 않는다. heartbeat 루프는 `break`로 자연 종료되지만, `_client_handler_task` (recv 루프)는 소켓이 닫혀 OSError가 발생할 때까지 계속 실행된다. 소켓 타임아웃(2초)으로 인해 recv 루프는 최대 2초 내에 `OSError`를 받아 종료된다. 실질적 문제는 없지만, 명시적인 태스크 취소가 없어 코드 의도가 불명확하다.
- **권장 수정**: `_heartbeat_loop()`에서 heartbeat 타임아웃 처리 시 `_client_handler_task`도 명시적으로 취소하도록 추가한다.

---

### 문제 9: accept 루프에서 예외 발생 시 루프 영구 종료

- **심각도**: LOW
- **위치**: `server.py:308-320` (`_rfcomm_accept_loop`)
- **코드**:
  ```python
  while self._running:
      try:
          client_sock, addr = await loop.run_in_executor(...)
          await self._replace_connection(client_sock, addr)
      except Exception as e:
          if self._running:
              logger.error("RFCOMM accept 오류: %s", e)
          break  # ← 루프 영구 종료
  ```
- **재현 조건**: `_replace_connection()` 내부에서 예외가 발생하거나 `accept()`가 일시적 오류로 실패할 때
- **영향**: `break`로 accept 루프가 영구 종료된다. 이후 새 연결을 수락할 수 없게 된다. 일시적 오류(예: 블루투스 스택 일시 장애)가 발생하면 서버 재시작 없이는 복구 불가능하다.
- **실제 영향**: `_running = True`인 상태에서 accept 루프가 종료되면 서버는 실행 중이나 새 연결을 받지 못한다. `orchestrator.py`의 `_bt_retry_loop`는 `BluetoothServer.start()` 실패만 감지하므로, accept 루프 종료는 감지하지 못한다.
- **권장 수정**: 일시적 오류에 대해 재시도 로직을 추가하거나, `_running` 상태에서 루프 종료 시 `orchestrator`에 알림을 보내는 콜백을 제공한다.

---

## 3. Accept Loop 블로킹 분석

### 3.1 정상 상태 (연결 있음)
`self._bt_socket.accept`는 클라이언트 연결 요청이 오면 즉시 반환된다. `_replace_connection()`이 호출되어 새 연결을 설정한 후 다시 `accept()`로 돌아간다.

### 3.2 stop() 호출 시 블로킹 해제 분석

`stop()` 실행 순서:
1. `self._running = False`
2. `await self._cancel_heartbeat()`
3. `_client_handler_task.cancel()` + `await`
4. `_accept_task.cancel()` + `await`  ← accept()가 블로킹 중이면 여기서 대기
5. `_rfcomm_client_sock.close()`
6. `_bt_socket.close()`  ← 이것이 accept()를 unblock

**문제**: `_bt_socket.close()`는 `_accept_task` await 이후에 실행된다. `_accept_task`는 `run_in_executor`로 제출된 `accept()`가 완료될 때까지 실제로 취소되지 않는다. 따라서:
- `_accept_task.cancel()` → asyncio 태스크에 CancelledError 요청
- 하지만 `run_in_executor`로 실행 중인 스레드 작업은 취소 불가
- `await _accept_task`에서 실제로 스레드가 반환될 때까지 대기
- 스레드는 `accept()`에서 블로킹 중
- `_bt_socket.close()`가 호출되지 않으므로 `accept()`가 반환되지 않음 (데드락)

**실제 동작**: `_accept_task` 취소 시 asyncio 런타임이 `await run_in_executor(...)` 지점에 CancelledError를 주입한다. 이렇게 되면 asyncio Future는 취소되어 `await _accept_task`가 반환되지만, 스레드풀 스레드는 여전히 `accept()`에서 블로킹된다. 이후 `_bt_socket.close()`가 실행되어 스레드를 unblock한다. 결과적으로 스레드풀에는 좀비 스레드가 잠시 존재한다.

**결론**: 기능적으로는 동작하지만 stop() 완료 후에도 스레드풀 스레드가 잠시 lingering된다. 서버가 빠르게 재시작되면 이전 accept 스레드와 새 accept 스레드가 동시에 존재할 수 있다.

---

## 4. 스레드풀 고갈 위험도 평가

### 4.1 스레드 사용 패턴

| 호출 위치 | 최대 블로킹 시간 | 상시 점유 여부 |
|-----------|-----------------|---------------|
| `_rfcomm_accept_loop`: `accept()` | 무제한 (연결 없으면) | 상시 1개 |
| `_recv_loop`: `recv(4096)` | 2초 (소켓 타임아웃) | 연결 당 1개 |
| `send()`: `sock.send()` | 소켓 write buffer 가득 찰 때까지 | 전송 당 1개 |

### 4.2 send() 블로킹 위험

`send()` 메서드는 소켓 타임아웃을 설정하지 않는다. 소켓의 send 버퍼가 가득 찬 경우(Android 앱이 데이터를 읽지 않을 때) `sock.send()`는 무기한 블로킹될 수 있다. 이 경우 해당 스레드풀 스레드는 반환되지 않는다.

여러 코루틴이 동시에 `send()`를 호출하는 경우(예: heartbeat ping + proactive 메시지 동시 전송) 복수의 스레드가 블로킹될 수 있다. 기본 스레드풀 크기(Python 기준 약 8~36개)를 고려하면 실제 고갈 가능성은 낮지만, 이론적 위험은 존재한다.

### 4.3 권장사항

`send()` 메서드에 `sock_ref.settimeout(5.0)` 또는 `SO_SNDTIMEO` 소켓 옵션을 적용하여 쓰기 블로킹 시간을 제한한다.

---

## 5. Android → RPI 설정 제어 안정성

### 5.1 정상 흐름

Android → (BT) → `_recv_loop` → `_on_message(msg)` → `orchestrator._handle_message(msg)` → 설정 적용 → `send(ack)`

### 5.2 검증된 안전성
- `_recv_loop`는 `conn_id` 기반으로 이전 연결의 메시지를 처리하지 않는다.
- 메시지 처리(`await self._on_message(msg)`)는 Lock 없이 수행되어 데드락 위험 없다.
- 메시지 처리 중 예외가 발생해도 `_recv_loop`가 종료되지 않는다(라인 439~442에서 일반 Exception은 `break`하지만, `_on_message` 예외는 해당 블록 밖에서 처리되지 않아 전파될 수 있다).

### 5.3 잠재적 문제
`await self._on_message(msg)` (라인 427)에서 발생하는 예외는 `try` 블록의 `except OSError` (라인 431) 또는 `except Exception` (라인 439)에서 포착된다. `except Exception`에서 `break`가 실행되어 recv 루프 전체가 종료된다. 즉, 메시지 핸들러 예외 하나가 연결을 끊는다. `orchestrator.py`의 `_handle_message()`는 내부적으로 예외를 잡지만, 핸들러가 교체되거나 불완전한 경우 이 위험이 존재한다.

---

## 6. RPI → Android 선제 채팅 전송 안정성

### 6.1 정상 흐름

`ProactiveEngine` 타이머 → `_on_proactive_trigger()` → LLM 호출 → `bt_server.send(response)` → Android 수신

### 6.2 연결 없음 상태 처리

`send()`는 `_is_connected = False`이면 즉시 `False` 반환한다 (라인 287~289). `_on_proactive_trigger()`는 반환값을 확인하지 않고 조용히 결과를 버린다. LLM 호출 비용은 발생했지만 응답은 전달되지 않는다.

### 6.3 ProactiveEngine과 BT 서버 연동 분석

`orchestrator.py`에서 ProactiveEngine은 BT 연결 상태와 독립적으로 동작한다:
```python
# 라인 141-142
self._proactive.enabled = True
await self._proactive.start()
```
BT가 연결되지 않아도 ProactiveEngine은 실행된다. 연결이 없는 상태에서 선제 채팅이 계속 트리거되어 불필요한 LLM API 호출이 발생할 수 있다.

**권장 수정**: `_on_proactive_trigger()`에서 `bt_server.is_connected`를 먼저 확인하고, 연결이 없으면 LLM 호출을 생략한다.

---

## 7. 종합 권장사항

### P1 (즉시 수정 권장)

**7.1 stop() 소켓 close 순서 수정**

현재 `_bt_socket.close()`는 `_accept_task` await 이후에 실행된다. accept()가 블로킹 중이면 stop()이 지연된다. `_bt_socket`을 먼저 닫아 accept()를 unblock해야 한다.

```python
# 권장 순서
async def stop(self):
    self._running = False
    self._is_connected = False
    self._stop_pairing_agent()
    ...
    # 1. bt_socket 먼저 닫아 accept() unblock
    if self._bt_socket:
        try:
            self._bt_socket.close()
        except Exception:
            pass
        self._bt_socket = None

    # 2. 그 다음 태스크 취소
    for attr in ("_client_handler_task", "_accept_task"):
        ...
```

**7.2 send() 예외 처리 시 소유권 확인**

```python
except Exception as e:
    logger.error("RFCOMM 메시지 전송 오류: %s", e)
    async with self._state_lock:
        # 소유권 확인 후에만 상태 변경
        if self._rfcomm_client_sock is sock_ref:
            self._is_connected = False
    return False
```

### P2 (권장)

**7.3 Lock 외부에서 태스크 생성**

`_replace_connection()`에서 Lock 내부의 `asyncio.create_task()` 호출을 Lock 블록 밖으로 이동하여 코드 의도를 명확히 한다.

**7.4 Heartbeat 타임아웃 시 recv 태스크 명시적 취소**

`_heartbeat_loop()`의 타임아웃 처리 시 `self._client_handler_task`도 취소한다.

**7.5 ProactiveEngine 연결 상태 사전 확인**

```python
async def _on_proactive_trigger(self) -> None:
    if not self._bt_server.is_connected:
        logger.debug("선제 채팅 스킵: BT 미연결")
        return
    ...
```

### P3 (개선 권장)

**7.6 `_start_pairing_agent()` 비동기화**

`time.sleep()`을 `await asyncio.sleep()`으로 교체하여 이벤트 루프 블로킹을 방지한다.

**7.7 accept 루프 재시도 로직 추가**

일시적 오류 발생 시 루프를 영구 종료하는 대신 재시도 메커니즘을 구현한다.

---

## 부록: 문제 심각도 요약표

| # | 문제 | 심각도 | 파일:라인 | 즉시 수정 필요 |
|---|------|--------|-----------|--------------|
| 1 | Lock 내부 태스크 생성 | HIGH | server.py:353-358 | 권장 |
| 2 | stop() 시 accept 블로킹 해제 순서 | CRITICAL | server.py:249-282, 308-320 | 필수 |
| 3 | miss_count ping 전 증가 타이밍 | MEDIUM | server.py:484-515 | 권장 |
| 4 | send() 예외 시 새 연결 상태 오염 | HIGH | server.py:300-303 | 필수 |
| 5 | finally 블록에서 취소 태스크 Lock 재획득 | MEDIUM | server.py:443-454 | 검토 |
| 6 | 동기 time.sleep으로 이벤트 루프 블로킹 | HIGH | server.py:164-186 | 권장 |
| 7 | 선제 채팅 - 연결 없음 시 LLM 비용 낭비 | LOW | orchestrator.py:529-562 | 선택 |
| 8 | heartbeat 타임아웃 시 recv 태스크 미취소 | MEDIUM | server.py:506-515 | 권장 |
| 9 | accept 루프 예외 시 영구 종료 | LOW | server.py:317-320 | 선택 |

---

*분석 완료: 2026-03-05*
*총 코드 분석 범위: server.py (549줄), protocol.py (158줄), orchestrator.py (관련 부분), 테스트 파일 7개*
