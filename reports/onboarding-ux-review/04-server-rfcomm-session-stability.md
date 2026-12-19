# 04. 서버 RFCOMM 세션/I-O/프로토콜 안정성 리뷰

> 시점: 2026-04-28
> 시나리오: "안드로이드 앱이 처음 페어링 후 RFCOMM 연결을 맺고 메시지를 주고받는 순간부터 며칠간 사용까지"
> 작성자 관점: 시니어 백엔드/네트워크 엔지니어 (RFCOMM 세션 수락/유지·프로토콜·핸들러 안정성에 한정)
> 페어링/Agent/Profile 등록은 관점 3 담당이므로 본 보고서는 *수락된 fd 이후*에 집중함.

---

## 1. 사전 점검 결과

### 1-A. 사용한 스킬
- `using-superpowers` 개념으로 다음 스킬 적용 의도 확인:
  - `systematic-debugging`: 로그 흐름과 코드의 시퀀스 정합성 점검
  - `root-cause-tracing`: 동기화/lifecycle 결함을 호출 체인 따라 추적
  - `verification-before-completion`: 메모리 인용을 그대로 신뢰하지 않고 *현재 코드*와 대조 (메모리 노트는 55일 전 시점, server.py가 그 이후 D-Bus Profile1 패턴으로 재작성됨)

### 1-B. 메모리 사전 조회 결과 (`/home/ubuntu/.claude/projects/-home-ubuntu-first/memory/`)
| 파일 | 활용 결과 |
|---|---|
| `bluetooth-protocol-flow-analysis.md` | 프로토콜 흐름 일반론 |
| `emotional-chat-bluetooth-mic-tts-integration-analysis.md` | 핸들러-오디오 통합 시 좀비 스레드/audio_buffer 누수 패턴 인지 |
| `rpi4-bluetooth-service-reliability-fault-recovery-comprehensive-guide.md` | 무선 단절·재연결 회복 시 일반 패턴 인지 |
| `rpi-rfcomm-implementation-analysis-detailed.md` | **유효성 제한**: PyBluez `bluetooth.BluetoothSocket` 기반 `_rfcomm_accept_loop()` 가정. 현재 코드(`server.py:135`)는 D-Bus Profile1 + `_on_new_connection` 콜백으로 *완전히 재구조화*됨. 라인 인용은 무효, 패턴 관찰만 참조. |
| `bluetooth-rfcomm-connection-reset-error-analysis.md` | Errno 104/107 대칭/비대칭 send/recv 패턴 인지 |

### 1-C. 웹 검색
- 본 검토는 코드 정독으로 결론이 충분히 도출되어 Tavily 검색을 수행하지 않음. (memory-first 원칙에 따라 메모리만 활용)

### 1-D. 검토 대상 파일·라인
- `emotional-chat/src/bluetooth/server.py` 1–623 (전부)
- `emotional-chat/src/bluetooth/handler.py` 1–429 (전부)
- `emotional-chat/src/bluetooth/protocol.py` 1–650 (전부)
- `emotional-chat/src/bluetooth/image_buffer.py` 1–95 (전부)
- `emotional-chat/src/core/orchestrator.py`: 핸들러/송신 통합 표면 (`140–228`, `905–907`, `354–390`)

### 1-E. 추측 vs 사실 분리 표기
본 보고서에서 **(추정)** 라벨이 붙은 항목은 코드만으로는 단정할 수 없는 부분이며, 그 외는 파일:라인 인용으로 검증 가능합니다.

---

## 2. 세션 수락 → I/O → 종료 시퀀스 다이어그램

```
┌──────────────────────────────────────────────────────────────────────┐
│ T0  BlueZ가 RFCOMM 채널 1로 연결을 수락                              │
│ T1  Profile1.NewConnection 콜백으로 fd가 dbus-next 경유 전달         │
│        → server.py:282 _on_new_connection(conn_sock, device)         │
│ T2  _replace_connection() (server.py:307)                            │
│       state_lock 획득                                                │
│       prev heartbeat_task.cancel()                                   │
│       prev client_handler_task.cancel()                              │
│       prev _rfcomm_client_sock.close()  ← 이전 좀비 정리             │
│       _connection_id += 1     (monotonic 소유권 토큰)                │
│       new_sock.settimeout(2.0)                                       │
│       _rfcomm_client_sock = new_sock                                 │
│       _is_connected = True                                           │
│       _heartbeat_miss_count = 0                                      │
│       create_task(_recv_loop(new_sock, addr, conn_id))               │
│       create_task(_heartbeat_loop(conn_id))                          │
│     state_lock 해제                                                  │
│       app_state.set_bt_connected(True)                               │
│       send(status_dict)               ← 연결 직후 자동 status        │
│       on_wifi_device_info()           ← Wi-Fi 정보 자동 전송         │
│ T3  _recv_loop(new_sock, addr, conn_id) 진입 (server.py:384)         │
│       while _running:                                                │
│         if connection_id != conn_id: return  (소유권 가드)           │
│         data = run_in_executor(sock.recv, 4096)  (소켓 timeout=2s)   │
│         data.decode('utf-8') → buffer 누적                            │
│         while '\n' in buffer:                                        │
│           line = buffer.split('\n', 1)                               │
│           json.loads(line)                                           │
│           await self._on_message(msg)  ← MessageHandler.handle       │
│ T4  MessageHandler.handle (handler.py:124)                           │
│       _handlers[type] dispatch                                       │
│       try: await handler(msg)                                        │
│       except Exception: 로그만 (다음 메시지 계속)                    │
│ T5  Heartbeat: 30s마다 send(make_ping())                             │
│       miss_count += 1, MAX_MISS=3 미만이면 계속                      │
│       MAX_MISS 도달 → sock.close() + _is_connected=False            │
│ T6a 정상 종료: recv가 b"" 반환 → break → finally:                    │
│       state_lock: if conn_id == self._connection_id:                 │
│         _is_connected = False                                        │
│         _rfcomm_client_sock = None                                   │
│       app_state.set_bt_connected(False)                              │
│       sock.close()                                                   │
│ T6b 비정상: OSError → break, 새 연결 오면 T2로 이전 정리             │
└──────────────────────────────────────────────────────────────────────┘
```

종합 평가: **메모리 노트(55일 전)에서 지적한 race-condition·strong assumptions 상당수가 이미 해결**되어 있다. `Connection ID` 토큰 + `asyncio.Lock` 도입이 큰 진전. 그러나 며칠간 무중단 운영을 가정하면 아래에서 지적하는 **9개의 구조적 결함**이 남아있다.

---

## 3. 발견한 문제

### F-01. 송신 큐 부재 — slow client에 대한 backpressure 없음
- **심각도**: 🔴 High
- **분류**: I/O 모델 · backpressure
- **근거 파일:라인**:
  - `server.py:243-278` `BluetoothServer.send` — 매 호출이 `loop.run_in_executor(None, sock.send, …)`로 직결
  - `core/orchestrator.py:1000`, `1061` `_stream_llm_and_send` — partial 토큰을 *루프에서 직접 send*
  - `core/memory_handlers.py`/`wifi_handlers.py`/`cost_handlers.py` 다수에서 `await self._bt_server.send(...)` 직접 호출
- **영향**:
  - 안드 클라이언트가 일시적으로 느려지면(wifi 간섭, 화면 sleep 직후 등) RFCOMM `send()`가 default thread pool 워커에서 블록된다. asyncio 기본 executor는 기본 max_workers ≈ `min(32, cpu+4)` (현 RPi4에서 ~8)이고 **send마다 워커 1개를 점유**.
  - LLM streaming partial 메시지는 토큰당 1회 send → 동시 호출 폭증 시 executor pool 고갈로 *오디오/STT 등 다른 run_in_executor 호출까지 멈춤*.
  - 명시적 큐가 없으므로 송신 압력을 측정·로깅·드롭할 수단도 없다.
- **재현 가정**: 폰 화면을 잠근 상태에서 LLM streaming 응답이 길게(>500 토큰) 흐르면 RFCOMM TX 윈도우가 좁아지며 N개 코루틴이 executor를 동시에 점유 → 백엔드 latency 급등. (추정, 실측 필요)

### F-02. send에서 lock 보유 중 close된 socket을 잠재적으로 재사용
- **심각도**: 🟠 Medium
- **분류**: 동기화 · use-after-close 가능성
- **근거 파일:라인**: `server.py:246-263`
  ```
  async with self._state_lock:
      if not self._is_connected or not self._rfcomm_client_sock:
          return False
      sock_ref = self._rfcomm_client_sock     # ← 캡처
      conn_id_at_send = self._connection_id
  # lock 해제 ↓
  data_bytes = ...
  await loop.run_in_executor(None, sock_ref.send, data_bytes)  # ← 이 사이에 close 가능
  ```
- **영향**:
  - lock을 일찍 해제하므로, 그 사이 `_replace_connection`(server.py:327-331)이나 `_disconnect_client`(server.py:592-599), heartbeat timeout(server.py:557)이 *동일 sock_ref*를 close할 수 있다.
  - close된 fd에 대한 `send()`는 보통 `OSError(Errno 9 EBADF)` 또는 `Errno 107 ENOTCONN`. except에서 잡히긴 하지만, **OS가 그 fd 번호를 재할당했다면 *완전히 다른 파일 디스크립터*에 우리 페이로드를 써버릴 위험**이 이론상 존재. (Linux fd 재사용은 같은 프로세스 내에서 흔함)
- **재현 가정**: heartbeat timeout 경계와 send가 겹치는 짧은 윈도우. 며칠 운영 중 1회 발생할 수 있는 희귀한 경합.

### F-03. recv 데이터 *바이트 경계*에서 UTF-8을 디코딩 — 한글 등 멀티바이트 문자 깨짐
- **심각도**: 🔴 High
- **분류**: 프로토콜 파싱
- **근거 파일:라인**: `server.py:425` `decoded_data = data.decode("utf-8")`
- **영향**:
  - 안드가 한국어가 들어간 chat 메시지를 보내면(예: "안녕하세요" = 15B) RFCOMM MTU/TX 분할이나 BT chip-level 분할로 한 글자가 두 recv()에 걸쳐 도착할 수 있다. 첫 recv가 UTF-8 멀티바이트 시퀀스의 *중간*을 잘라서 끝내면 그 recv는 `UnicodeDecodeError` → `continue` (server.py:426-431) → **그 청크는 영원히 버려진다.**
  - 다음 recv에 도착한 후속 바이트도 시작 바이트가 아니므로 또 디코딩 실패. 결과적으로 **줄 단위 JSON 메시지가 영구히 깨진 상태**가 되어 클라이언트가 보낸 message 1건이 통째로 누락. 기존 버퍼는 buffer="" 초기화도 안 되므로 다음 정상 라인까지 같이 깨질 수 있음.
- **올바른 패턴**: `protocol.py`에 이미 `feed()`(line 147-180)가 있고 거기에는 *바이트 → 문자열 누적* 후 줄 분할 로직이 있는데, **server.py가 이걸 사용하지 않고 인라인 디코딩을 직접 함**. 그것마저 동일한 결함이지만 protocol.feed도 동일 이슈가 있으니 두 곳 다 수정 필요.
- **재현**: `client.send("안녕\n".encode("utf-8")[:2]); time.sleep(0.05); client.send("안녕\n".encode("utf-8")[2:])` 시나리오.

### F-04. 라인 길이가 MAX_MESSAGE_SIZE(32KB)를 초과하면 *조용히 폐기* (handler 체인 단절)
- **심각도**: 🟠 Medium
- **분류**: 프로토콜 파싱 · 가시성
- **근거 파일:라인**: `server.py:450-455`
  ```
  if len(line) > MAX_MESSAGE_SIZE:
      logger.warning("메시지 크기 초과: ...")
      continue
  ```
- **영향**:
  - 안드가 32KB 초과 메시지를 보내면 클라이언트는 ACK/오류 응답을 못 받아 무한 대기에 빠질 수 있다. 명시적 `MessageProtocol.make_error("MSG_TOO_LARGE", ...)` 회신 없음.
  - MAX_BUFFER_SIZE(1MB) 도달 시(`server.py:439-444`)는 break하지만 *원인 통보도 없이 연결만 끊김* → 안드는 갑자기 disconnect → 재연결 루프.

### F-05. 채널 단일화·이전 사용자 상태 누수 가능성
- **심각도**: 🟠 Medium
- **분류**: 세션 라이프사이클
- **근거 파일:라인**:
  - `handler.py:114-115` `self._image_buffer: Optional[ImageBuffer] = None` (인스턴스 단일)
  - `handler.py:315-321` 새 START 도착 시 *기존 미완료 image_buffer*를 폐기하고 덮어씀
  - `core/orchestrator.py` audio 스트리밍 상태(`_remote_audio_buffer`, `_remote_audio_streaming`, `core/orchestrator.py:171-172`)도 disconnect 시 명시적 리셋 코드가 없음
- **영향**:
  - 같은 폰이 끊어졌다가 재연결한 경우는 START 도착 시 덮어쓰여 안전. 그러나 **다른 폰 A가 image_chunk 절반까지 보낸 상태에서 끊기고 폰 B가 곧바로 연결**하면 폰 B의 *첫 START 직전까지* 폰 A의 부분 image_buffer가 남아있다 (작은 윈도우). 또한 audio buffer는 disconnect 핸들러가 명시적으로 리셋하지 않음 → 장기간 끊긴 후 재연결 시 *낡은 streaming 상태*에 의해 chunk 처리 분기가 달라질 가능성. (추정, audio_handlers 코드를 확인 필요)
- **결정적 영향이 아니므로 Medium**: 본 프로젝트는 BT 페어링이 사실상 1:1 사용을 가정.

### F-06. 연결 종료 시 진행 중 LLM/TTS 작업 취소되지 않음 — 자원 낭비 + 비용 발생
- **심각도**: 🔴 High (비용·UX)
- **분류**: 세션 라이프사이클 · 비용
- **근거 파일:라인**:
  - 연결 해제 시퀀스: `server.py:478-489` finally, `server.py:571-604` `_disconnect_client`
  - 그러나 `_recv_loop` 내부에서 dispatch된 `await self._on_message(msg)`(server.py:462)는 **handler가 LLM streaming/TTS 합성을 trigger 한 뒤 *별도 태스크가 아닌 호출 체인*에서 동기적으로 실행**됨. 만약 dispatch 측이 `asyncio.create_task` 없이 호출하면 disconnect → recv_loop break 시점에 in-flight LLM 호출은 취소 신호를 못 받음.
  - `core/orchestrator.py:946 _stream_llm_and_send`는 disconnect 검출용 cancellation을 받지 않음(`_bt_server.is_connected` 폴링도 없음). LLM partial을 계속 생성·send 시도(send는 silently fail) → **OpenRouter 토큰 비용은 그대로 청구.**
- **영향**:
  - 며칠 사용 시나리오에서 폰을 잠깐씩 자주 끊겼다 붙는데, 그때마다 백엔드는 응답 끝까지 LLM/TTS를 돌림. 비용·전력 낭비.
- **재현**: 스트리밍 도중 폰 BT off → 서버 로그에서 partial send 실패가 N번 보이지만 LLM은 끝까지 흐름.

### F-07. heartbeat ping 자체가 miss_count를 *전송 직전* 증가 → 첫 ping부터 miss=1
- **심각도**: 🟡 Low
- **분류**: 하트비트 의미 모호
- **근거 파일:라인**: `server.py:530-531`, `509-514`
  ```
  self._heartbeat_miss_count += 1     # ← ping을 *보내기 전에* 증가
  current_miss = self._heartbeat_miss_count
  ...
  await self.send(MessageProtocol.make_ping())
  ```
- **영향**:
  - "보낸 ping에 대해 pong이 없으면 miss"가 의미상 옳음. 현 구현은 ping 발사 직전에 +1이라 *첫 30초 후 ping = miss=1*로 시작. pong이 도착하면 0으로 리셋되니 정상 케이스에서 동작은 OK지만, heartbeat가 발사 자체에 실패(`send` False 반환, server.py:536) → 다음 30초 라운드에 또 +1. 즉 *"송신 실패=상대방 응답 누락"*과 동일하게 처리됨. 90초만에 close되긴 하나, 송신 실패의 원인은 다양(앱 일시 슬립 등)하므로 너무 공격적일 수 있음.
- **권장**: ping이 실패하면 별도로 `_send_failure_count`로 분리하거나, 한 라운드 grace 추가.

### F-08. heartbeat과 recv 간 disconnect 경합 — `_disconnect_client` finally가 사용되지 않는 경로
- **심각도**: 🟠 Medium
- **분류**: 세션 종료 cleanup
- **근거 파일:라인**:
  - heartbeat 타임아웃: `server.py:548-563` *직접* `_is_connected=False`, `sock.close()` 후 break. recv_loop의 `_client_handler_task` cancel은 *하지 않음*.
  - recv_loop는 close된 fd에 다시 recv() 시 OSError → break (server.py:466-473)로 자기 자신은 빠져나옴. 그러나 *connection_id 비교*(server.py:480, 483)에서 `self._connection_id == conn_id`이므로 finally에서 다시 `_is_connected=False`, `app_state.set_bt_connected(False)`까지 두 번 호출됨.
- **영향**:
  - `app_state.set_bt_connected(False)`가 idempotent인지 미확인(추정). 만약 dashboard event를 두 번 emit하면 UI flicker나 `Events.BT_DISCONNECTED` subscriber가 두 번 실행될 수 있음 (orchestrator.py:238-239가 구독).
- **재현**: heartbeat timeout 직후 recv_loop가 break되며 동일 conn_id로 finally 재진입.

### F-09. recv_loop의 OSError 폴백에서 timeout만 무시 — `errno`가 아닌 *문자열 매칭*으로 판별
- **심각도**: 🟡 Low
- **분류**: 에러 처리 견고성
- **근거 파일:라인**: `server.py:467-470`
  ```
  err_msg = str(e).lower()
  if 'timed out' in err_msg or 'temporarily unavailable' in err_msg:
      continue
  ```
- **영향**:
  - 로케일/Python 버전이 바뀌면 `socket.timeout`의 메시지 문구가 달라질 수 있어 *false negative*로 timeout이 break를 유발할 수 있음. `socket.timeout` 클래스 매칭(또는 `e.errno in (EAGAIN, EWOULDBLOCK, ETIMEDOUT)`)이 견고함.
  - 또한 `socket.timeout`은 Python 3.10+에서 `TimeoutError`의 alias라 except 분기를 더 단순화 가능.

### F-10. `_disconnect_client`가 사용되지 않는 코드 가능성 — 사용 흐름 미확인
- **심각도**: 🟡 Low (확인 필요)
- **분류**: dead code / API 일관성
- **근거 파일:라인**: `server.py:571 _disconnect_client`. grep 결과 호출처가 보이지 않음(코드 내 self-reference 외).
- **확인 필요**: 외부에서 `bt_server._disconnect_client()`를 호출하는 곳이 있는지 — 없다면 dead code이며, 있다면 **lock 보유 중 두 task 모두 cancel하지만 await하지 않아** task가 즉시 정리되지 않는 리스크 (server.py:583-590).

### F-11. JSON 처리 시 dict가 아닌 값(`{"type":"...","data":"..."}` 외 형태)에 대한 방어 부족
- **심각도**: 🟡 Low
- **분류**: 악성 입력 방어
- **근거 파일:라인**: `server.py:457` `msg = json.loads(line)`
- **영향**:
  - 클라이언트가 `null`, `42`, `[1,2]`, `"hello"` 같은 *유효 JSON이지만 dict가 아닌* 값을 보내면 다음 단계 `msg.get(...)` (handler.py:126)가 AttributeError를 일으킨다. handler는 `try/except Exception`(handler.py:134)으로 잡지만 매 메시지마다 stack trace가 로그에 쌓일 수 있음.
- **권장**: line 458 직전에 `if not isinstance(msg, dict): logger.warning(...); continue`.

### F-12. image_chunk가 `add_chunk` 도중 던지는 `binascii.Error`가 외부로 새지 않지만, 한 청크 깨짐이 *전체 이미지 폐기*는 안 됨
- **심각도**: 🟡 Low
- **분류**: 이미지 버퍼 정합성
- **근거 파일:라인**: `image_buffer.py:42-51`, `handler.py:362-365`
- **영향**:
  - 잘못된 base64 청크가 들어오면 `add_chunk`가 예외 → handler에서 except로 잡고 **계속 진행**. 결과적으로 STOP 시 `chunks` 개수가 부족 → `is_complete()=False` → 폐기. 즉 결과적으로는 잘 폐기되지만, *부분 디코딩에 성공한 청크가 메모리에 남아있다가 다음 START에서 덮어쓰여야*만 해제된다 (`handler.py:323`). 안드가 STOP 자체를 보내지 않은 채 disconnect되면 buffer가 남는다 (`finally`에서 명시 cleanup 없음).
- **재현**: `image_stream_start` 후 일부 chunk만 보내고 RFCOMM disconnect → 재연결까지 *수십 MB의 image bytes가 메모리에 잔존*. F-05와 결합 시 multi-image 누적 가능.

### F-13. `_on_request_disconnection` 콜백이 *no-op* — BlueZ가 명시적으로 disconnect를 통보해도 정리 작업 없음
- **심각도**: 🟠 Medium
- **분류**: 라이프사이클 통합
- **근거 파일:라인**: `server.py:297-303`
  ```
  async def _on_request_disconnection(self, device: str) -> None:
      ...
      logger.info("=== BlueZ 연결 해제 요청 === ...")
  ```
  로그만 찍고 종료.
- **영향**:
  - BlueZ가 사용자가 폰의 BT 토글을 껐을 때 등 명시적 RequestDisconnection을 호출하지만, 서버는 *recv가 b""로 회수될 때까지 대기*. socket의 send는 이미 실패할 텐데 in-flight LLM/TTS 작업은 계속 흐름. F-06과 결합 효과.
- **권장**: 이 콜백에서 `_disconnect_client()`를 명시적으로 호출하거나 최소한 `_is_connected=False`로 빠르게 전환.

### F-14. send 송신 실패 카운터·서킷 부재
- **심각도**: 🟡 Low
- **분류**: 관찰성
- **근거 파일:라인**: `server.py:269-278` 매 실패 시 `_is_connected=False`로 전환 후 그대로 두고 다음 메시지에 `return False`만 반복.
- **영향**:
  - 디버깅 시 "어디서 얼마나 실패했는가"를 추적할 수 없다. 또한 `circuit_breaker.py`가 코어에 있는데 send에는 적용되지 않은 듯 (확인 필요, 추정).

### F-15. recv 시 `client_sock.recv(4096)`로 *고정 크기 4KB*를 읽지만 줄 단위 메시지 크기는 32KB까지 허용
- **심각도**: 🟢 Info
- **근거**: `server.py:411` `recv, 4096`, `protocol.py:12` MAX_MESSAGE_SIZE=32768
- **영향**: 큰 메시지는 자연스럽게 8회 분할로 도착 → buffer 누적 후 처리. 다만 **chunk 사이에 timeout(2s)이 끼면 처리 지연**이 누적될 수 있다. recv 사이즈를 32KB로 늘리면 syscall 수 감소.

---

## 4. 수정 제안 (함수 단위 구체 변경)

> 코드 수정은 본 보고서 단계에서 하지 않고, 구현 시 적용할 *구체적 변경안*을 제시.

### 제안 R-01. (F-01) RFCOMM 송신 큐 + 단일 송신 워커
- 대상: `server.py BluetoothServer.__init__`, `start`, `send`
- 변경:
  1. `__init__`에 `self._tx_queue: asyncio.Queue[tuple[int, bytes]] | None = None`, `self._tx_worker_task: asyncio.Task | None = None`.
  2. `_replace_connection`에서 새 conn_id마다 *신규 큐와 워커를 만든다* (이전 큐는 cancel + drain 폐기).
  3. `send(msg)`는 (a) lock 안에서 `self._is_connected`만 확인하고, (b) `self._tx_queue.put_nowait((conn_id, encoded_bytes))`로 enqueue. 큐가 N(예: 256) 이상이면 메시지 종류별 정책(예: `pipeline_status`/partial은 drop, `conversation_entry`/`*_ack`는 보존) 으로 drop하고 카운터 로깅.
  4. 워커는 큐에서 꺼내 `run_in_executor(None, sock.send, data)` 하나만 실행 — **executor 동시 점유를 1개로 고정**.
  5. send() 시그니처는 그대로 bool로 유지(enqueue 성공/실패).
- 효과: F-01, F-02 동시 해결 (워커가 단일 fd 소유자가 되어 use-after-close 윈도우 사라짐).

### 제안 R-02. (F-03) `MessageProtocol.feed()`로 버퍼링하고 *바이트* 누적 → 줄 분리 후 디코딩
- 대상: `server.py _recv_loop`, `protocol.py MessageProtocol.feed`
- 변경:
  1. `MessageProtocol`에 `feed_bytes(data: bytes) -> list[dict]` 추가: `self._byte_buffer += data`로 누적, `b"\n"` 기준 split 후 *각 줄 단위에서* `decode("utf-8")` 시도. 줄 단위 디코딩 실패만 그 줄을 버린다(문자 경계 깨짐 방지).
  2. `_recv_loop`는 `data = sock.recv(...)` 결과를 그대로 `feed_bytes`에 넣고 반환된 dict 리스트를 dispatch.
  3. 기존 `feed`(문자열 누적)는 deprecate.
- 효과: F-03 해결 + protocol layer 단일화.

### 제안 R-03. (F-04, F-11) 엄격한 메시지 검증 + 클라이언트로 에러 회신
- 대상: `server.py _recv_loop` 내 dispatch 직전
- 변경:
  ```
  if len(line) > MAX_MESSAGE_SIZE:
      await self.send(MessageProtocol.make_error("MSG_TOO_LARGE", f"max={MAX_MESSAGE_SIZE}"))
      continue
  msg = json.loads(line)
  if not isinstance(msg, dict) or "type" not in msg:
      await self.send(MessageProtocol.make_error("MALFORMED_MSG", ""))
      continue
  ```

### 제안 R-04. (F-05, F-12) 연결 끊김 시 미완료 image/audio buffer 명시적 폐기
- 대상: `core/orchestrator.py _on_bt_event_disconnected`, `bluetooth/handler.py`
- 변경:
  1. `MessageHandler`에 `def reset_streaming_state(self) -> None: self._image_buffer = None` 추가.
  2. orchestrator의 `_on_bt_event_disconnected`(현재 line 238-239 subscribe만 있음, 본체 미확인)에서 `self._msg_handler.reset_streaming_state()` + `self._remote_audio_buffer = None` + `self._remote_audio_streaming = False` 호출.
- 효과: F-05, F-12 해결.

### 제안 R-05. (F-06) in-flight LLM/TTS 작업의 cancellation
- 대상: `core/orchestrator.py _stream_llm_and_send`, `_process_message`
- 변경:
  1. `BluetoothServer`에 `self._cancel_inflight: Optional[Callable[[], None]] = None` 등록 인터페이스 또는 `_app_state`에 `inflight_cancel_event: asyncio.Event` 추가.
  2. `_stream_llm_and_send` 안에서 `async for chunk in self._llm.astream(...)` 루프 사이에 `if self._cancel_inflight_event.is_set(): break` 체크. send가 False를 반환하는 *연속 횟수*가 N(예: 3) 이상이면 break하는 fallback도.
  3. disconnect 시(`_disconnect_client`, recv finally, request_disconnection) `_cancel_inflight_event.set()`.
- 효과: F-06, F-13 해결, OpenRouter 비용 절감.

### 제안 R-06. (F-07) heartbeat 의미 수정 — 송신 직후 +1, send 실패는 별도 카운터
- 대상: `server.py _heartbeat_loop`
- 변경:
  ```
  ok = await self.send(MessageProtocol.make_ping())
  if not ok:
      self._heartbeat_send_failure += 1
      if self._heartbeat_send_failure >= HEARTBEAT_MAX_MISS:
          ...timeout path
      continue
  async with self._state_lock:
      self._heartbeat_miss_count += 1
  ```
  pong 수신 시 두 카운터 모두 0으로 리셋.

### 제안 R-07. (F-08) heartbeat timeout과 recv finally의 *단일 disconnect 경로* 통일
- 대상: `server.py _heartbeat_loop`(548-563)
- 변경: timeout 도달 시 inline cleanup 대신 `await self._disconnect_client()`만 호출. `_disconnect_client`에 idempotency 가드(`if not self._is_connected and not self._rfcomm_client_sock: return`) 추가.

### 제안 R-08. (F-09) `socket.timeout`/`TimeoutError` 클래스 매칭으로 교체
- 대상: `server.py _recv_loop` OSError 처리
- 변경:
  ```
  except (TimeoutError, socket.timeout):
      continue
  except OSError as e:
      if e.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
          continue
      logger.error(...); break
  ```

### 제안 R-09. (F-13) `_on_request_disconnection`에서 `_disconnect_client` 호출
- 대상: `server.py:297-303`
- 변경:
  ```
  async def _on_request_disconnection(self, device: str) -> None:
      addr = ...
      logger.info("=== BlueZ 연결 해제 요청 === ...")
      await self._disconnect_client()
  ```

### 제안 R-10. (F-14) 송신 통계 + circuit
- 대상: `server.py BluetoothServer`, `core/circuit_breaker.py`
- 변경: `_tx_total`, `_tx_failures`, `_tx_dropped_by_type` 카운터 + 1분마다 INFO 요약 로그. 5분간 send 100% 실패면 `_disconnect_client()`로 재연결 유도.

### 제안 R-11. (F-15) recv 사이즈 32KB로 확대
- 대상: `server.py:411`
- 변경: `client_sock.recv, MAX_MESSAGE_SIZE`. recv 호출 수 1/8로 감소.

---

## 5. 우선순위 매트릭스

| ID | 심각도 | 영향(가용성/UX/비용/디버깅) | 수정 비용 | 우선 |
|---|---|---|---|---|
| F-03 | High | UX(한국어 메시지 누락) | 중 | **P0** |
| F-06 | High | 비용·UX·자원 | 중 | **P0** |
| F-01 | High | 가용성(executor 고갈) | 중-상 | **P0** |
| F-13 | Medium | UX(disconnect 지연) | 저 | **P1** |
| F-04 | Medium | UX·디버깅 | 저 | **P1** |
| F-08 | Medium | UI 안정성 | 저 | **P1** |
| F-02 | Medium | 안정성(희귀) | 중 | **P1** (R-01과 함께 해결) |
| F-05 | Medium | 멀티유저(현 시나리오 영향 적음) | 저 | **P2** |
| F-12 | Low | 메모리 누수(작은 윈도우) | 저 | **P2** (R-04와 함께) |
| F-09 | Low | 견고성 | 저 | **P2** |
| F-11 | Low | 견고성 | 저 | **P2** |
| F-07 | Low | 의미적 정합성 | 저 | **P3** |
| F-10 | Low | 코드 위생 | 저 | **P3** |
| F-14 | Low | 관찰성 | 중 | **P3** |
| F-15 | Info | 성능 미세 | 저 | **P3** |

권장 진행 순서: **R-01 → R-02 → R-04 → R-05 → R-09 → R-07 → R-03 → R-08 → R-06**.

---

## 6. 관점 1/2/3과의 겹침 핸드오프

| 항목 | 본 관점(4) 결론 | 다른 관점에 위임 |
|---|---|---|
| RFCOMM 채널 1 SDP 광고, Profile1 등록 자체 실패 처리 | preflight·관계 외 | **관점 3(페어링/Agent/Profile)**에 위임 |
| `PairingAgent` 등록 실패 시 `start()`에서 abort하는 시퀀스(`server.py:120-130`) | 검토하지 않음 | **관점 3** |
| Discoverable timeout=0 무한 검색 모드의 보안 함의(`server.py:174`) | 검토하지 않음 | **관점 3** |
| LLM streaming partial 메시지 cadence·비용 | F-06로 신호만 | **관점 1(코어/오케스트레이터)** + **관점 2(LLM/캐릭터)** 와 공동 — `_stream_llm_and_send`의 cancel/drop 정책은 LLM 측 partial throttling과 합쳐서 결정 |
| `image_buffer` 메모리 상한·동시 업로드 | F-12 + R-04로 신호 | **관점 1(코어)** — orchestrator의 `_on_image` LLM 호출 비용·비전 모델 가드와 결합 |
| `app_state.set_bt_connected` idempotency, `Events.BT_DISCONNECTED` 다중 emit | F-08로 신호 | **관점 1(코어)** — event_bus subscriber 체인 검토 |
| `circuit_breaker` 적용 부재 | F-14로 신호 | **관점 1(코어)** — circuit 정책을 어디까지 쓸지 결정 |
| Heartbeat 30s/3miss 정책의 *모바일 친화성* | F-07로 신호 | **관점 1 또는 product 결정** — 폰 doze mode/screen-off 시 30s가 너무 짧을 수 있음 |
| 안드 측 RFCOMM 클라이언트의 partial-write/UTF-8 분할 가능성 검증 | F-03로 서버 측 결함 명시 | **관점 1(안드 BT 클라이언트)** — 안드 측이 항상 단일 write로 보내는지 확인 필요 |

---

## 부록 A. 참고 메모리 인용 정합성

- `memory/rpi-rfcomm-implementation-analysis-detailed.md` (2026-03-04 작성, 55일 전)는 PyBluez 기반 `_rfcomm_accept_loop()` / `_handle_rfcomm_client()` 가정. **현 코드는 D-Bus Profile1 + `_on_new_connection` 콜백 구조로 재작성**되어 라인 인용 자체는 무효. 그러나 그 노트가 지적했던 race-condition·UTF-8 디코딩·heartbeat send 실패 정책 결함은 *상당 부분 해결되었고 일부(F-03, F-07, F-08)는 여전히 잔존*함을 본 검토에서 재확인.
- `memory/bluetooth-rfcomm-connection-reset-error-analysis.md`의 "수신/송신 비대칭" 분석은 *연결 직후 status 자동 전송*(현 server.py:368-372)으로 일부 완화됨.
