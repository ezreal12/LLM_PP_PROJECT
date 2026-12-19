# 서버 블루투스 프로토콜 심층 분석

> 분석 대상: `emotional-chat/src/bluetooth/` 패키지 전체 + `src/core/wifi_handlers.py`
> 분석 일자: 2026-03-21

---

## 1. 전체 통신 아키텍처

### 1.1 계층 구조

```
┌──────────────────────────────────────────────────────────────────┐
│                    Android App (클라이언트)                        │
└──────────────────────┬───────────────────────────────────────────┘
                       │ Bluetooth RFCOMM (SPP)
                       │ UUID: 00001101-0000-1000-8000-00805F9B34FB
                       │ Channel: 1 (고정)
┌──────────────────────▼───────────────────────────────────────────┐
│  BluetoothServer (server.py)                                     │
│  ┌─────────────────────────────────────────────────────────────┐ │
│  │ Profile1Service (profile.py) — BlueZ D-Bus Profile1 API     │ │
│  │   ├─ NewConnection(fd) → 소켓 수신                           │ │
│  │   ├─ RequestDisconnection → 연결 해제                        │ │
│  │   └─ Release → 프로필 해제                                   │ │
│  ├─────────────────────────────────────────────────────────────┤ │
│  │ PairingAgent (agent.py) — BlueZ Agent1 (자동 페어링)         │ │
│  │   └─ NoInputNoOutput → PIN 없이 자동 수락                   │ │
│  ├─────────────────────────────────────────────────────────────┤ │
│  │ MessageProtocol (protocol.py) — JSON + '\n' 직렬화           │ │
│  ├─────────────────────────────────────────────────────────────┤ │
│  │ Heartbeat 모듈 — ping/pong 30초 간격, 3회 미응답 시 끊김     │ │
│  └─────────────────────────────────────────────────────────────┘ │
│  _recv_loop() → on_message 콜백 호출                             │
└──────────────────────┬───────────────────────────────────────────┘
                       │ on_message = MessageHandler.handle
┌──────────────────────▼───────────────────────────────────────────┐
│  MessageHandler (handler.py) — 타입별 라우팅                      │
│  ├─ "setting"       → _on_setting(key, value)                    │
│  ├─ "mic_control"   → _on_mic_control(enabled)                   │
│  ├─ "chat"          → _on_chat(text)                             │
│  ├─ "wifi_config"   → _on_wifi_config(ssid, password)            │
│  ├─ "status_request"→ _on_status_request()                       │
│  ├─ "settings_request" → _on_settings_request()                  │
│  ├─ "pong"          → _on_pong()                                 │
│  ├─ "wifi_scan_request" → _on_wifi_scan_request()                │
│  ├─ "wifi_connect_request" → _on_wifi_connect_request(ssid, pw)  │
│  └─ "conversation_history_request" → _on_conversation_history_request(before_id, limit) │
└──────────────────────┬───────────────────────────────────────────┘
                       │ 콜백은 ConversationOrchestrator가 구현
┌──────────────────────▼───────────────────────────────────────────┐
│  ConversationOrchestrator (orchestrator.py + wifi_handlers.py)    │
│  ├─ 비즈니스 로직 처리                                            │
│  └─ BluetoothServer.send()로 응답 전송                            │
└──────────────────────────────────────────────────────────────────┘
```

### 1.2 연결 수립 과정

1. `BluetoothServer.start()` 호출 시 5단계 시작 시퀀스 실행:
   - **[1/5] Preflight 시스템 검사** (`system_check.py`): RFCOMM 모듈, BlueZ 데몬, HCI 어댑터, MAC 주소, D-Bus 접근 등 6개 항목 검증
   - **[2/5] D-Bus 시스템 버스 연결**: `negotiate_unix_fd=True` 옵션으로 fd 전달 활성화
   - **[3/5] 페어링 에이전트 등록** (`agent.py`): `NoInputNoOutput` capability로 자동 페어링
   - **[4/5] Profile1 서비스 등록** (`profile.py`): SDP 등록 + RFCOMM Channel 1 리스닝 시작
   - **[5/5] Discoverable 설정**: Alias, Pairable, DiscoverableTimeout=0

2. 안드로이드 앱이 SPP UUID로 RFCOMM 연결 시:
   - BlueZ가 `Profile1.NewConnection(device, fd, properties)` 호출
   - `fd`를 `os.dup()`으로 복제하여 Python `socket.socket` 생성
   - `BluetoothServer._on_new_connection()` → `_replace_connection()` 호출

3. 연결 직후 자동 전송:
   - **status 메시지**: 현재 서버 상태 (계약서 v2.0 3절)
   - **wifi_device_info 메시지**: RPi Wi-Fi + 디바이스 정보 (MASTER-PLAN Section 3.2)

### 1.3 Connection ID 기반 소유권 패턴

서버는 단조 증가하는 `_connection_id`로 동시성 안전성을 보장한다:

```python
self._connection_id: int = 0  # monotonic 증가
```

- 새 연결 시 `_connection_id += 1`
- `_recv_loop()`, `_heartbeat_loop()`, `send()` 모두 현재 `conn_id`를 캡처하여 소유권 확인
- conn_id 불일치 시 즉시 루프 종료 또는 상태 변경 스킵 → 좀비 연결 방지

---

## 2. 프로토콜 메시지 포맷

### 2.1 와이어 포맷

```
┌──────────────────────────────────────────┐
│         JSON 문자열 (UTF-8)               │
│  {"type":"chat","text":"안녕하세요"}       │
├──────────────────────────────────────────┤
│              '\n' (0x0A)                  │
└──────────────────────────────────────────┘
```

- **인코딩**: UTF-8
- **구분자**: 줄바꿈 문자 `\n` (newline-delimited JSON, NDJSON 방식)
- **최대 크기**: 32KB (32,768 bytes) — `MAX_MESSAGE_SIZE` 상수
- **필수 필드**: 모든 메시지에 `"type"` 필드 필수

### 2.2 버퍼링 전략

`MessageProtocol.feed()` 메서드와 `BluetoothServer._recv_loop()`가 각각 스트림 버퍼링을 구현한다. 실제 운영에서는 `_recv_loop()`의 직접 버퍼링이 사용된다:

```python
# _recv_loop() 내부 버퍼링 (server.py)
buffer += decoded_data
while "\n" in buffer:
    line, buffer = buffer.split("\n", 1)
    if not line.strip():
        continue
    if len(line) > MAX_MESSAGE_SIZE:  # 32KB 초과 메시지 무시
        continue
    msg = json.loads(line)
    await self._on_message(msg)
```

- **버퍼 오버플로우 방지**: `MAX_BUFFER_SIZE = 1MB` 초과 시 연결 종료
- **개별 메시지 크기 제한**: `MAX_MESSAGE_SIZE = 32KB` 초과 시 해당 메시지 무시
- **소켓 타임아웃**: 2.0초 — recv가 항상 반환되도록 보장 (스레드풀 고갈 방지)

### 2.3 메시지 공통 구조

모든 메시지는 최상위에 `"type"` 필드를 가진 flat JSON 객체이다:

```json
{
  "type": "<메시지_타입>",
  ... (타입별 추가 필드)
}
```

---

## 3. 메시지 타입 전체 목록

`MessageType` 클래스 (`protocol.py:15-50`)에 정의된 모든 상수:

### 3.1 클라이언트→서버 메시지 (Android → RPi)

| 타입 | 상수명 | 페이로드 | 설명 |
|------|--------|---------|------|
| `"setting"` | `SETTING` | `key: str`, `value: any` | 개별 설정 변경 (예: LLM 모델, 온도, 캐릭터명 등) |
| `"mic_control"` | `MIC_CONTROL` | `enabled: bool` | 마이크 ON/OFF 제어 |
| `"chat"` | `CHAT` | `text: str` | 텍스트 채팅 메시지 (최대 4000자) |
| `"wifi_config"` | `WIFI_CONFIG` | `ssid: str`, `password: str` | Wi-Fi 설정 저장 (레거시) |
| `"status_request"` | `STATUS_REQUEST` | *(없음)* | 현재 서버 상태 요청 |
| `"settings_request"` | `SETTINGS_REQUEST` | *(없음)* | 전체 설정값 요청 |
| `"conversation_history_request"` | `CONVERSATION_HISTORY_REQUEST` | `before_id: str?`, `limit: int (기본 50)` | 대화 이력 페이지네이션 요청 |
| `"wifi_scan_request"` | `WIFI_SCAN_REQUEST` | *(없음)* | Wi-Fi 네트워크 스캔 요청 |
| `"wifi_connect_request"` | `WIFI_CONNECT_REQUEST` | `ssid: str`, `password: str` | Wi-Fi 네트워크 연결 요청 |

### 3.2 서버→클라이언트 메시지 (RPi → Android)

| 타입 | 상수명 | 페이로드 | 설명 |
|------|--------|---------|------|
| `"status"` | `STATUS` | `state: str`, `mic: bool`, `bt: bool` | 서버 상태 (연결 직후 자동 전송) |
| `"setting_ack"` | `SETTING_ACK` | `key: str`, `success: bool`, `message: str` | 설정 변경 응답 |
| `"error"` | `ERROR` | `code: str`, `message: str` | 에러 통보 |
| `"settings_response"` | `SETTINGS_RESPONSE` | `settings: dict` | 전체 설정값 응답 |
| `"conversation_entry"` | `CONVERSATION_ENTRY` | `id: str`, `role: str`, `source: str`, `text: str`, `emotion: str?`, `timestamp: str` | 실시간 대화 항목 (user/assistant 공통) |
| `"pipeline_status"` | `PIPELINE_STATUS` | `phase: str`, `message: str` | 음성 파이프라인 진행 상태 |
| `"conversation_history"` | `CONVERSATION_HISTORY` | `entries: list[dict]`, `total: int`, `has_more: bool` | 대화 이력 응답 (페이지네이션) |
| `"wifi_device_info"` | `WIFI_DEVICE_INFO` | `wifi_connected: bool`, `ssid: str`, `ip: str`, `signal: int`, `security: str`, `frequency: str`, `hostname: str`, `mac: str` | RPi Wi-Fi + 디바이스 정보 (연결 직후 자동 전송) |
| `"wifi_scan_result"` | `WIFI_SCAN_RESULT` | `networks: list` | Wi-Fi 스캔 결과 (각 항목: `ssid`, `signal`, `signal_bars`, `security`, `frequency`, `connected`) |
| `"wifi_connect_ack"` | `WIFI_CONNECT_ACK` | `ssid: str`, `accepted: bool` | Wi-Fi 연결 요청 수락 확인 (연결 완료가 아님) |
| `"wifi_status"` | `WIFI_STATUS` | `ssid: str`, `phase: str`, `message: str`, +α | Wi-Fi 연결 실시간 진행 상태 |

### 3.3 양방향 메시지 (Heartbeat)

| 타입 | 상수명 | 페이로드 | 방향 | 설명 |
|------|--------|---------|------|------|
| `"ping"` | `PING` | *(없음)* | RPi → Android | Heartbeat ping (30초 간격) |
| `"pong"` | `PONG` | *(없음)* | Android → RPi | Heartbeat pong 응답 |

---

## 4. 핸들러 구조 분석

### 4.1 MessageHandler 라우팅 테이블

`handler.py`의 `MessageHandler` 클래스는 `_handlers` 딕셔너리로 메시지 타입별 내부 핸들러를 매핑한다:

```python
# handler.py:43-54
self._handlers = {
    "setting":                      self._handle_setting,
    "mic_control":                  self._handle_mic_control,
    "chat":                         self._handle_chat,
    "wifi_config":                  self._handle_wifi_config,
    "status_request":               self._handle_status_request,
    "settings_request":             self._handle_settings_request,
    "pong":                         self._handle_pong,
    "wifi_scan_request":            self._handle_wifi_scan_request,
    "wifi_connect_request":         self._handle_wifi_connect_request,
    "conversation_history_request": self._handle_conversation_history_request,
}
```

### 4.2 내부 핸들러 → 외부 콜백 매핑

각 내부 핸들러(`_handle_*`)는 메시지에서 필요한 필드를 추출/검증한 후, 생성자에 전달된 외부 콜백(`_on_*`)을 호출한다:

| 메시지 타입 | 내부 핸들러 | 필드 추출 | 외부 콜백 시그니처 |
|------------|-----------|----------|-----------------|
| `setting` | `_handle_setting` | `key`, `value` (둘 다 필수) | `on_setting(key, value)` |
| `mic_control` | `_handle_mic_control` | `enabled` (필수) | `on_mic_control(enabled)` |
| `chat` | `_handle_chat` | `text` (필수, 비어있으면 무시) | `on_chat(text)` |
| `wifi_config` | `_handle_wifi_config` | `ssid` (필수), `password` (기본 `""`) | `on_wifi_config(ssid, password)` |
| `status_request` | `_handle_status_request` | *(추가 필드 없음)* | `on_status_request()` |
| `settings_request` | `_handle_settings_request` | *(추가 필드 없음)* | `on_settings_request()` |
| `pong` | `_handle_pong` | *(추가 필드 없음)* | `on_pong()` (Optional) |
| `wifi_scan_request` | `_handle_wifi_scan_request` | *(추가 필드 없음)* | `on_wifi_scan_request()` (Optional) |
| `wifi_connect_request` | `_handle_wifi_connect_request` | `ssid` (필수), `password` (기본 `""`) | `on_wifi_connect_request(ssid, password)` (Optional) |
| `conversation_history_request` | `_handle_conversation_history_request` | `before_id` (optional), `limit` (기본 50) | `on_conversation_history_request(before_id, limit)` (Optional) |

### 4.3 Orchestrator 콜백 구현

`ConversationOrchestrator`(`orchestrator.py`)가 모든 외부 콜백을 구현한다:

```python
# orchestrator.py:163-176
def _setup_message_handler(self) -> MessageHandler:
    return MessageHandler(
        on_setting=self._on_setting,
        on_mic_control=self._on_mic_control,
        on_chat=self._on_chat,
        on_wifi_config=self._on_wifi_config,
        on_status_request=self._on_status_request,
        on_settings_request=self._on_settings_request,
        on_pong=self._on_pong,
        on_wifi_scan_request=self._on_wifi_scan_request,        # WifiHandlersMixin
        on_wifi_connect_request=self._on_wifi_connect_request,  # WifiHandlersMixin
        on_conversation_history_request=self._on_conversation_history_request,
    )
```

Wi-Fi 관련 핸들러는 `WifiHandlersMixin`(`wifi_handlers.py`)에서 제공된다.

### 4.4 메시지 흐름도

```
Android App                    BluetoothServer              MessageHandler            Orchestrator
    │                               │                            │                        │
    │──── JSON+\n ────────────────▶│                            │                        │
    │                               │ _recv_loop()               │                        │
    │                               │  ├─ buffer += data         │                        │
    │                               │  ├─ json.loads(line)       │                        │
    │                               │  └─ on_message(msg) ─────▶│                        │
    │                               │                            │ handle(msg)            │
    │                               │                            │  ├─ type 추출          │
    │                               │                            │  ├─ 핸들러 조회        │
    │                               │                            │  └─ callback() ──────▶│
    │                               │                            │                        │ 비즈니스 로직 처리
    │                               │◀──────────────── send(response_msg) ───────────────│
    │◀─── JSON+\n ─────────────────│                            │                        │
```

---

## 5. Wi-Fi 프로토콜 사례 분석 (참고용)

Wi-Fi 프로토콜은 새로운 메시지 타입을 추가할 때 참고할 수 있는 가장 완성된 사례이다.

### 5.1 Wi-Fi 메시지 흐름

```
Android                                RPi Server
  │                                      │
  │ ── [BT 연결 성립] ─────────────────▶ │
  │                                      │ ① status 자동 전송
  │ ◀── status ──────────────────────── │
  │                                      │ ② wifi_device_info 자동 전송
  │ ◀── wifi_device_info ───────────── │
  │                                      │
  │ ── wifi_scan_request ──────────────▶ │ ③ 사용자가 스캔 버튼 탭
  │ ◀── wifi_scan_result ──────────── │
  │                                      │
  │ ── wifi_connect_request ───────────▶ │ ④ 사용자가 네트워크 선택 + 비밀번호 입력
  │ ◀── wifi_connect_ack ─────────── │   (즉시 응답: 요청 수락)
  │ ◀── wifi_status(scanning) ────── │   (비동기 진행 상태)
  │ ◀── wifi_status(connecting) ──── │
  │ ◀── wifi_status(authenticating) ─ │
  │ ◀── wifi_status(obtaining_ip) ─── │
  │ ◀── wifi_status(testing_internet)  │
  │ ◀── wifi_status(connected) ────── │   (완료: ip, internet 포함)
  │                                      │
  │    [또는]                             │
  │ ◀── wifi_status(failed) ────────── │   (실패: error_code 포함)
```

### 5.2 Wi-Fi 프로토콜 구현 구조 (4개 파일에 걸친 패턴)

#### 파일 1: `protocol.py` — 메시지 타입 상수 + 생성 메서드

```python
# 1. MessageType에 상수 추가
class MessageType:
    WIFI_SCAN_REQUEST = "wifi_scan_request"      # Android → RPi
    WIFI_CONNECT_REQUEST = "wifi_connect_request" # Android → RPi
    WIFI_DEVICE_INFO = "wifi_device_info"         # RPi → Android
    WIFI_SCAN_RESULT = "wifi_scan_result"         # RPi → Android
    WIFI_CONNECT_ACK = "wifi_connect_ack"         # RPi → Android
    WIFI_STATUS = "wifi_status"                   # RPi → Android

# 2. MessageProtocol에 팩토리 메서드 추가
class MessageProtocol:
    @staticmethod
    def make_wifi_device_info(info: dict) -> dict: ...
    @staticmethod
    def make_wifi_scan_result(networks: list) -> dict: ...
    @staticmethod
    def make_wifi_connect_ack(ssid: str, accepted: bool) -> dict: ...
    @staticmethod
    def make_wifi_status(ssid: str, phase: str, message: str, **extra) -> dict: ...
```

#### 파일 2: `handler.py` — 수신 메시지 라우팅

```python
# 1. __init__에 새 콜백 파라미터 추가 (Optional)
def __init__(self, ..., on_wifi_scan_request=None, on_wifi_connect_request=None):

# 2. _handlers 딕셔너리에 매핑 추가
self._handlers["wifi_scan_request"] = self._handle_wifi_scan_request
self._handlers["wifi_connect_request"] = self._handle_wifi_connect_request

# 3. 내부 핸들러 메서드 구현 (필드 추출 + 콜백 호출)
async def _handle_wifi_scan_request(self, msg): ...
async def _handle_wifi_connect_request(self, msg): ...
```

#### 파일 3: `wifi_handlers.py` — 비즈니스 로직 (Mixin)

```python
class WifiHandlersMixin:
    async def _send_wifi_device_info(self) -> None: ...       # 자동 전송
    async def _on_wifi_scan_request(self) -> None: ...         # 스캔 처리
    async def _on_wifi_connect_request(self, ssid, pw): ...    # 연결 요청 수락 + 비동기 태스크 시작
    async def _wifi_connect_task(self, ssid, pw): ...          # 백그라운드 연결 + status_callback
```

#### 파일 4: `orchestrator.py` — 콜백 연결

```python
# _setup_message_handler()에서 Wi-Fi 콜백 등록
return MessageHandler(
    ...,
    on_wifi_scan_request=self._on_wifi_scan_request,
    on_wifi_connect_request=self._on_wifi_connect_request,
)
```

### 5.3 Wi-Fi 프로토콜의 핵심 패턴

1. **즉시 ACK + 비동기 처리**: `wifi_connect_request` 수신 → 즉시 `wifi_connect_ack` 전송 → `asyncio.create_task()`로 백그라운드 처리 → 진행 상태를 `wifi_status`로 실시간 스트리밍
2. **상태 콜백 브릿지**: `WifiManager.connect(status_callback=...)` → 콜백에서 `MessageProtocol.make_wifi_status()` 생성 → `BluetoothServer.send()` 전송
3. **에러 코드 체계**: `phase="failed"` + `error_code="AUTH_FAIL|TIMEOUT|DHCP_FAIL|NO_INTERNET|AP_NOT_FOUND|ALREADY_CONNECTED|UNKNOWN"` — 7종
4. **성공 시 추가 필드**: `phase="connected"` + `ip="..."` + `internet=true/false`
5. **보안**: 비밀번호는 로그에 출력하지 않음 (MASTER-PLAN Section 7.3)

---

## 6. 직렬화/역직렬화 방식

### 6.1 인코딩 (dict → bytes)

`MessageProtocol.encode()` 메서드가 제공되지만, 실제 전송에서는 `BluetoothServer.send()`가 직접 직렬화를 수행한다:

```python
# server.py:254 — BluetoothServer.send() 내부
data = json.dumps(msg, ensure_ascii=False) + "\n"
data_bytes = data.encode("utf-8")
```

- `json.dumps(msg, ensure_ascii=False)`: 한글 등 비ASCII 문자를 escape하지 않고 직접 포함
- `+ "\n"`: 줄바꿈 구분자 추가
- `.encode("utf-8")`: UTF-8 바이트로 인코딩

`MessageProtocol.encode()`도 동일한 로직이며, 추가로 32KB 크기 검증을 수행한다:

```python
# protocol.py:64-82
def encode(self, msg: dict) -> bytes:
    data = json.dumps(msg, ensure_ascii=False) + "\n"
    encoded = data.encode("utf-8")
    if len(encoded) > MAX_MESSAGE_SIZE:
        raise ValueError(f"메시지 크기 {len(encoded)} bytes가 32KB 제한을 초과합니다")
    return encoded
```

### 6.2 디코딩 (bytes → dict)

두 가지 디코딩 경로가 존재한다:

**경로 A: 단발성 디코딩** (`MessageProtocol.decode()`)
```python
# protocol.py:84-102
def decode(self, raw: bytes) -> Optional[dict]:
    text = raw.decode("utf-8").strip()
    msg = json.loads(text)
    if "type" not in msg:
        return None
    return msg
```

**경로 B: 스트림 버퍼링** (`_recv_loop()` 내 직접 구현 — 실제 운영에서 사용)
```python
# server.py:424-464
decoded_data = data.decode("utf-8")
buffer += decoded_data
while "\n" in buffer:
    line, buffer = buffer.split("\n", 1)
    msg = json.loads(line)
    await self._on_message(msg)
```

### 6.3 메시지 팩토리 메서드

`MessageProtocol` 클래스는 RPi→Android 방향 메시지를 생성하는 정적 팩토리 메서드를 제공한다:

| 메서드 | 반환 메시지 타입 | 주요 파라미터 |
|--------|----------------|-------------|
| `make_status()` | `status` | `state, mic, bt` |
| `make_setting_ack()` | `setting_ack` | `key, success, message` |
| `make_error()` | `error` | `code, message` |
| `make_settings_response()` | `settings_response` | `settings (dict)` |
| `make_ping()` | `ping` | *(없음)* |
| `make_pong()` | `pong` | *(없음)* |
| `make_conversation_entry()` | `conversation_entry` | `entry (dict)` |
| `make_pipeline_status()` | `pipeline_status` | `phase, message` |
| `make_conversation_history()` | `conversation_history` | `entries, total, has_more` |
| `make_wifi_device_info()` | `wifi_device_info` | `info (dict)` |
| `make_wifi_scan_result()` | `wifi_scan_result` | `networks (list)` |
| `make_wifi_connect_ack()` | `wifi_connect_ack` | `ssid, accepted` |
| `make_wifi_status()` | `wifi_status` | `ssid, phase, message, **extra` |

---

## 7. 에러 처리 패턴

### 7.1 프로토콜 수준 에러

**타입 없는 메시지**:
```python
# protocol.py:96-98 — decode()
if "type" not in msg:
    logger.warning("type 필드 없는 메시지: %s", text[:50])
    return None

# handler.py:69-71 — handle()
if not msg_type:
    logger.warning("type 없는 메시지: %s", msg)
    return
```

**알 수 없는 메시지 타입**:
```python
# handler.py:79-80
else:
    logger.warning("알 수 없는 메시지 타입: %s", msg_type)
```

**JSON 파싱 실패**:
```python
# server.py:463-464 — _recv_loop()
except json.JSONDecodeError:
    logger.warning("잘못된 JSON (conn_id=%d): %s", conn_id, line[:100])
```

**UTF-8 디코딩 실패**:
```python
# server.py:426-431 — _recv_loop()
except UnicodeDecodeError as e:
    hex_bytes = ' '.join(f'{b:02x}' for b in data[:50])
    logger.warning("UTF-8 디코딩 실패: %s, 손상된 바이트(hex): %s", e, hex_bytes, conn_id)
    continue  # 해당 청크 무시, 루프 계속
```

### 7.2 핸들러 수준 에러

**필수 필드 누락**:
```python
# handler.py 각 _handle_* 메서드
# 예: _handle_setting (key 또는 value 없음)
if key is None or value is None:
    logger.warning("setting 메시지에 key/value 없음: %s", msg)
    return
```

**콜백 실행 오류**:
```python
# handler.py:75-78
try:
    await handler(msg)
except Exception as e:
    logger.error("메시지 처리 오류 [%s]: %s", msg_type, e)
```

### 7.3 전송 수준 에러

```python
# server.py:269-278 — send()
except Exception as e:
    logger.error("RFCOMM 메시지 전송 오류: %s (type=%s, conn_id=%d)", ...)
    async with self._state_lock:
        if self._connection_id == conn_id_at_send:  # 소유권 확인 후 상태 변경
            self._is_connected = False
```

### 7.4 연결 수준 에러

**버퍼 오버플로우**:
```python
# server.py:439-444
if len(buffer) > MAX_BUFFER_SIZE:  # 1MB
    logger.error("수신 버퍼 오버플로우 감지: %d bytes > %d bytes")
    break  # 연결 종료
```

**메시지 크기 초과**:
```python
# server.py:450-455
if len(line) > MAX_MESSAGE_SIZE:  # 32KB
    logger.warning("메시지 크기 초과: %d bytes > %d bytes, 무시됨")
    continue  # 해당 메시지만 무시
```

**Heartbeat 타임아웃**:
```python
# server.py:548-563
if self._heartbeat_miss_count >= HEARTBEAT_MAX_MISS:  # 3회
    logger.warning("Heartbeat 타임아웃 — %d회 미응답 → 연결 끊김")
    self._is_connected = False
    self._rfcomm_client_sock.close()
```

### 7.5 에러 메시지 전송

`MessageProtocol.make_error(code, message)` 팩토리를 통해 클라이언트에 에러를 통보할 수 있다:

```json
{"type": "error", "code": "SOME_ERROR_CODE", "message": "사람이 읽을 수 있는 설명"}
```

---

## 8. 메모리 관리 프로토콜 추가 가이드

### 8.1 필요한 새 메시지 타입 제안

Wi-Fi 프로토콜 패턴을 참고하여, 메모리 관리를 위한 메시지 타입 제안:

**Android → RPi (요청)**:

| 타입 제안 | 설명 | 페이로드 제안 |
|----------|------|-------------|
| `"memory_search_request"` | 기억 검색 요청 | `query: str`, `limit: int?`, `filter: dict?` |
| `"memory_list_request"` | 기억 목록 요청 | `category: str?`, `before_id: str?`, `limit: int?` |
| `"memory_detail_request"` | 기억 상세 조회 | `memory_id: str` |
| `"memory_delete_request"` | 기억 삭제 요청 | `memory_id: str` |

**RPi → Android (응답)**:

| 타입 제안 | 설명 | 페이로드 제안 |
|----------|------|-------------|
| `"memory_search_result"` | 기억 검색 결과 | `results: list[dict]`, `total: int`, `query: str` |
| `"memory_list_result"` | 기억 목록 결과 | `memories: list[dict]`, `total: int`, `has_more: bool` |
| `"memory_detail_result"` | 기억 상세 결과 | `memory: dict` |
| `"memory_delete_ack"` | 기억 삭제 확인 | `memory_id: str`, `success: bool`, `message: str` |

### 8.2 수정이 필요한 파일 목록

새로운 메모리 관리 메시지 타입을 추가하기 위해 수정해야 하는 파일은 4개이다:

| 순서 | 파일 | 수정 내용 | 난이도 |
|------|------|----------|-------|
| 1 | `src/bluetooth/protocol.py` | `MessageType` 상수 추가 + `MessageProtocol.make_*()` 팩토리 메서드 추가 | 낮음 |
| 2 | `src/bluetooth/handler.py` | `__init__` 콜백 파라미터 추가 + `_handlers` 딕셔너리 매핑 추가 + `_handle_*` 메서드 추가 | 낮음 |
| 3 | `src/core/memory_handlers.py` *(신규)* | `MemoryHandlersMixin` 클래스 — 비즈니스 로직 구현 (Wi-Fi의 `wifi_handlers.py`와 동일 패턴) | 중간 |
| 4 | `src/core/orchestrator.py` | Mixin 상속 추가 + `_setup_message_handler()`에 콜백 등록 | 낮음 |

### 8.3 핸들러 추가 방법

Wi-Fi 프로토콜의 구현 패턴을 따르는 단계별 가이드:

#### Step 1: `protocol.py` — 메시지 타입 상수 추가

```python
class MessageType:
    # ... 기존 상수 ...

    # 메모리 관리 기능 (신규)
    # Android -> RPi
    MEMORY_SEARCH_REQUEST = "memory_search_request"
    MEMORY_LIST_REQUEST = "memory_list_request"
    MEMORY_DETAIL_REQUEST = "memory_detail_request"
    MEMORY_DELETE_REQUEST = "memory_delete_request"
    # RPi -> Android
    MEMORY_SEARCH_RESULT = "memory_search_result"
    MEMORY_LIST_RESULT = "memory_list_result"
    MEMORY_DETAIL_RESULT = "memory_detail_result"
    MEMORY_DELETE_ACK = "memory_delete_ack"
```

#### Step 2: `protocol.py` — 팩토리 메서드 추가

```python
class MessageProtocol:
    # ... 기존 메서드 ...

    # --- 메모리 관리 메시지 생성 ---

    @staticmethod
    def make_memory_search_result(results: list, total: int, query: str) -> dict:
        return {
            "type": MessageType.MEMORY_SEARCH_RESULT,
            "results": results,
            "total": total,
            "query": query,
        }

    @staticmethod
    def make_memory_list_result(memories: list, total: int, has_more: bool) -> dict:
        return {
            "type": MessageType.MEMORY_LIST_RESULT,
            "memories": memories,
            "total": total,
            "has_more": has_more,
        }

    @staticmethod
    def make_memory_detail_result(memory: dict) -> dict:
        return {
            "type": MessageType.MEMORY_DETAIL_RESULT,
            "memory": memory,
        }

    @staticmethod
    def make_memory_delete_ack(memory_id: str, success: bool, message: str = "") -> dict:
        return {
            "type": MessageType.MEMORY_DELETE_ACK,
            "memory_id": memory_id,
            "success": success,
            "message": message,
        }
```

#### Step 3: `handler.py` — 라우팅 추가

```python
class MessageHandler:
    def __init__(
        self,
        # ... 기존 콜백 ...
        on_memory_search_request: Optional[AsyncCallback] = None,
        on_memory_list_request: Optional[AsyncCallback] = None,
        on_memory_detail_request: Optional[AsyncCallback] = None,
        on_memory_delete_request: Optional[AsyncCallback] = None,
    ) -> None:
        self._handlers = {
            # ... 기존 매핑 ...
            "memory_search_request": self._handle_memory_search_request,
            "memory_list_request": self._handle_memory_list_request,
            "memory_detail_request": self._handle_memory_detail_request,
            "memory_delete_request": self._handle_memory_delete_request,
        }
        # ... 콜백 저장 ...
        self._on_memory_search_request = on_memory_search_request
        self._on_memory_list_request = on_memory_list_request
        self._on_memory_detail_request = on_memory_detail_request
        self._on_memory_delete_request = on_memory_delete_request

    async def _handle_memory_search_request(self, msg: dict) -> None:
        query = msg.get("query")
        if not query:
            logger.warning("memory_search_request: query 없음")
            return
        limit = msg.get("limit", 10)
        filter_dict = msg.get("filter")
        if self._on_memory_search_request:
            await self._on_memory_search_request(query, limit, filter_dict)

    async def _handle_memory_list_request(self, msg: dict) -> None:
        category = msg.get("category")
        before_id = msg.get("before_id")
        limit = msg.get("limit", 20)
        if self._on_memory_list_request:
            await self._on_memory_list_request(category, before_id, limit)

    async def _handle_memory_detail_request(self, msg: dict) -> None:
        memory_id = msg.get("memory_id")
        if not memory_id:
            logger.warning("memory_detail_request: memory_id 없음")
            return
        if self._on_memory_detail_request:
            await self._on_memory_detail_request(memory_id)

    async def _handle_memory_delete_request(self, msg: dict) -> None:
        memory_id = msg.get("memory_id")
        if not memory_id:
            logger.warning("memory_delete_request: memory_id 없음")
            return
        if self._on_memory_delete_request:
            await self._on_memory_delete_request(memory_id)
```

#### Step 4: `src/core/memory_handlers.py` — Mixin 구현 (신규 파일)

`wifi_handlers.py`의 `WifiHandlersMixin` 패턴을 그대로 따른다:

```python
"""메모리 관리 핸들러 믹스인

ConversationOrchestrator에 기억 검색/목록/상세/삭제 기능을 추가한다.
orchestrator.py의 600줄 제한을 지키기 위해 별도 파일로 분리한다.

사용법:
    class ConversationOrchestrator(MemoryHandlersMixin):
        ...
        # self._memory_store: MemoryStore 인스턴스 (또는 None)
        # self._bt_server: BluetoothServer 인스턴스
"""
import logging
from src.bluetooth.protocol import MessageProtocol

logger = logging.getLogger(__name__)


class MemoryHandlersMixin:
    async def _on_memory_search_request(self, query, limit, filter_dict):
        # 검색 로직 → make_memory_search_result() → send()
        ...

    async def _on_memory_list_request(self, category, before_id, limit):
        # 목록 조회 → make_memory_list_result() → send()
        ...

    async def _on_memory_detail_request(self, memory_id):
        # 상세 조회 → make_memory_detail_result() → send()
        ...

    async def _on_memory_delete_request(self, memory_id):
        # 삭제 처리 → make_memory_delete_ack() → send()
        ...
```

#### Step 5: `orchestrator.py` — Mixin 연결

```python
from src.core.memory_handlers import MemoryHandlersMixin

class ConversationOrchestrator(WifiHandlersMixin, MemoryHandlersMixin):
    ...

    def _setup_message_handler(self) -> MessageHandler:
        return MessageHandler(
            # ... 기존 콜백 ...
            on_memory_search_request=self._on_memory_search_request,
            on_memory_list_request=self._on_memory_list_request,
            on_memory_detail_request=self._on_memory_detail_request,
            on_memory_delete_request=self._on_memory_delete_request,
        )
```

### 8.4 체크리스트

새로운 메시지 타입 추가 시 확인 사항:

- [ ] `protocol.py` `MessageType`에 상수 추가 (Android→RPi / RPi→Android 구분 주석)
- [ ] `protocol.py` `MessageProtocol`에 `make_*()` 정적 팩토리 메서드 추가 (RPi→Android 방향만)
- [ ] `handler.py` `__init__`에 새 콜백 파라미터 추가 (`Optional[AsyncCallback]`)
- [ ] `handler.py` `_handlers` 딕셔너리에 타입-핸들러 매핑 추가
- [ ] `handler.py` `_handle_*` 내부 핸들러 메서드 구현 (필드 추출 + 유효성 검증 + 콜백 호출)
- [ ] 비즈니스 로직 Mixin 파일 생성 (`*_handlers.py`)
- [ ] `orchestrator.py` Mixin 상속 추가
- [ ] `orchestrator.py` `_setup_message_handler()`에 콜백 등록
- [ ] 32KB 메시지 크기 제한 고려 (대량 데이터는 페이지네이션)
- [ ] 에러 시 `make_error()` 또는 전용 ACK 메시지로 클라이언트에 통보
- [ ] 비밀번호/API키 등 민감 데이터는 로그에 마스킹
