# 서버 블루투스 프로토콜 심층 분석 보고서

> **작성일**: 2026-03-17
> **목적**: 음성 채팅 + 텍스트 채팅 통합 실시간 동기화 시스템 설계를 위한 현행 BT 프로토콜 분석
> **분석 대상**: `emotional-chat/src/bluetooth/`, `emotional-chat/src/core/orchestrator.py`, `emotional-chat/src/core/wifi_handlers.py`

---

## 목차

1. [BT 프로토콜 메시지 포맷](#1-bt-프로토콜-메시지-포맷)
2. [메시지 송수신 흐름](#2-메시지-송수신-흐름)
3. [현재 지원하는 메시지 타입 전체 목록](#3-현재-지원하는-메시지-타입-전체-목록)
4. [서버→앱 응답 메시지 구조](#4-서버앱-응답-메시지-구조)
5. [실시간 통신 메커니즘](#5-실시간-통신-메커니즘)
6. [현재 프로토콜의 한계점](#6-현재-프로토콜의-한계점)
7. [프로토콜 확장 제안](#7-프로토콜-확장-제안)
8. [데이터 흐름 다이어그램](#8-데이터-흐름-다이어그램)

---

## 1. BT 프로토콜 메시지 포맷

### 1.1 전송 프로토콜 기본 사양

| 항목 | 값 | 정의 위치 |
|------|-----|----------|
| 전송 계층 | Bluetooth RFCOMM (SPP) | `profile.py:18` |
| 프로필 UUID | `00001101-0000-1000-8000-00805F9B34FB` | `profile.py:18` |
| RFCOMM 채널 | 1 (고정, Android reflection fallback 호환) | `profile.py:20` |
| 메시지 인코딩 | UTF-8 | `protocol.py:72` |
| 메시지 구분자 | `\n` (줄바꿈, newline-delimited JSON) | `protocol.py:72` |
| 최대 메시지 크기 | 32KB (32768 bytes) | `protocol.py:12` |
| 최대 수신 버퍼 크기 | 1MB (1048576 bytes) | `server.py:32` |

### 1.2 메시지 기본 구조

모든 메시지는 반드시 `type` 필드를 포함하는 JSON 객체이다:

```json
{"type": "<메시지_타입>", ...추가 필드}\n
```

- `type` 필드가 없으면 메시지가 무시됨 (`protocol.py:92-94`, `protocol.py:122-123`)
- JSON 파싱 실패 시 로그 기록 후 스킵 (`server.py:463-464`)
- UTF-8 디코딩 실패 시 해당 수신분만 건너뜀 (`server.py:426-431`)

### 1.3 MessageType 상수 (전체)

**정의 위치**: `protocol.py:15-46` (`MessageType` 클래스)

#### Android → RPi (클라이언트 → 서버)

| 상수명 | type 값 | 용도 |
|--------|---------|------|
| `SETTING` | `"setting"` | 설정 변경 요청 |
| `MIC_CONTROL` | `"mic_control"` | 마이크 ON/OFF 제어 |
| `CHAT` | `"chat"` | 텍스트 채팅 메시지 |
| `WIFI_CONFIG` | `"wifi_config"` | Wi-Fi SSID/비밀번호 저장 (레거시) |
| `STATUS_REQUEST` | `"status_request"` | 현재 상태 요청 |
| `SETTINGS_REQUEST` | `"settings_request"` | 전체 설정 요청 |
| `PONG` | `"pong"` | Heartbeat 응답 |
| `WIFI_SCAN_REQUEST` | `"wifi_scan_request"` | Wi-Fi 스캔 요청 |
| `WIFI_CONNECT_REQUEST` | `"wifi_connect_request"` | Wi-Fi 연결 요청 |

#### RPi → Android (서버 → 클라이언트)

| 상수명 | type 값 | 용도 |
|--------|---------|------|
| `STATUS` | `"status"` | 서버 상태 정보 |
| `CHAT_RESPONSE` | `"chat_response"` | LLM 응답 (텍스트 + 감정) |
| `SETTING_ACK` | `"setting_ack"` | 설정 변경 확인 |
| `ERROR` | `"error"` | 에러 통지 |
| `SETTINGS_RESPONSE` | `"settings_response"` | 전체 설정 응답 |
| `VOICE_TRANSCRIPT` | `"voice_transcript"` | 음성 전사 결과 |
| `PING` | `"ping"` | Heartbeat 요청 |
| `WIFI_DEVICE_INFO` | `"wifi_device_info"` | RPi Wi-Fi/디바이스 정보 |
| `WIFI_SCAN_RESULT` | `"wifi_scan_result"` | Wi-Fi 스캔 결과 |
| `WIFI_CONNECT_ACK` | `"wifi_connect_ack"` | Wi-Fi 연결 요청 수락 확인 |
| `WIFI_STATUS` | `"wifi_status"` | Wi-Fi 연결 진행 상황 |

---

## 2. 메시지 송수신 흐름

### 2.1 수신 흐름 (Android → RPi)

```
Android 앱
   │
   │ RFCOMM 소켓으로 JSON+\n 전송
   ▼
BluetoothServer._recv_loop()          [server.py:384-493]
   │  - 소켓.recv(4096) 으로 바이트 수신
   │  - UTF-8 디코딩 → 버퍼 누적
   │  - \n 기준 줄 분리 → json.loads()
   │  - 버퍼 오버플로우 검사 (>1MB → break)
   │  - 메시지 크기 검사 (>32KB → skip)
   ▼
BluetoothServer._on_message(msg)      [server.py:462]
   │  = MessageHandler.handle(msg)     [handler.py:62-76]
   │
   ├─ "setting"            → handler._handle_setting()     [handler.py:78-84]
   │                         → orchestrator._on_setting()   [orchestrator.py:426-437]
   │
   ├─ "mic_control"        → handler._handle_mic_control() [handler.py:86-91]
   │                         → orchestrator._on_mic_control() [orchestrator.py:439-462]
   │
   ├─ "chat"               → handler._handle_chat()        [handler.py:93-98]
   │                         → orchestrator._on_chat()      [orchestrator.py:324-422]
   │
   ├─ "wifi_config"        → handler._handle_wifi_config() [handler.py:100-106]
   │                         → orchestrator._on_wifi_config() [orchestrator.py:583-590]
   │
   ├─ "status_request"     → handler._handle_status_request() [handler.py:108-109]
   │                         → orchestrator._on_status_request() [orchestrator.py:592-595]
   │
   ├─ "settings_request"   → handler._handle_settings_request() [handler.py:111-112]
   │                         → orchestrator._on_settings_request() [orchestrator.py:597-602]
   │
   ├─ "pong"               → handler._handle_pong()        [handler.py:114-116]
   │                         → orchestrator._on_pong()      [orchestrator.py:637-639]
   │                         → server.on_pong_received()    [server.py:509-514]
   │
   ├─ "wifi_scan_request"  → handler._handle_wifi_scan_request() [handler.py:118-120]
   │                         → WifiHandlersMixin._on_wifi_scan_request() [wifi_handlers.py:58-86]
   │
   └─ "wifi_connect_request" → handler._handle_wifi_connect_request() [handler.py:122-129]
                               → WifiHandlersMixin._on_wifi_connect_request() [wifi_handlers.py:88-127]
```

### 2.2 송신 흐름 (RPi → Android)

```
오케스트레이터 / Wi-Fi 핸들러
   │
   │ MessageProtocol.make_xxx() 로 dict 생성
   ▼
BluetoothServer.send(msg: dict)       [server.py:243-278]
   │  1. _state_lock 획득 → _is_connected & 소켓 확인
   │  2. json.dumps(msg, ensure_ascii=False) + "\n"
   │  3. UTF-8 인코딩 → bytes
   │  4. run_in_executor(None, sock.send, data_bytes)
   │  5. 전송 실패 시 → _is_connected = False 설정
   ▼
Android RFCOMM 소켓 수신
```

### 2.3 연결 수립 시퀀스

```
[서버 시작]
BluetoothServer.start()               [server.py:85-156]
  1. preflight_check()                 [system_check.py:19-108]
     - dbus-next 설치 확인
     - 펌웨어 파일 확인
     - RFCOMM 커널 모듈 확인 (없으면 modprobe 시도)
     - BlueZ 데몬 확인 (없으면 systemctl start 시도)
     - HCI 어댑터 확인 (없으면 hciconfig up 시도)
     - MAC 주소 유효성 (더미 MAC 감지)
     - D-Bus BlueZ 접근 가능 확인
  2. D-Bus 시스템 버스 연결 (negotiate_unix_fd=True)
  3. PairingAgent 등록 (NoInputNoOutput, 자동 수락)
  4. Profile1Service 등록 (SDP + RFCOMM Channel 1 리스닝)
  5. Discoverable 설정 (Alias, Pairable, DiscoverableTimeout=0)

[클라이언트 연결 시]
Profile1Service.NewConnection()        [profile.py:42-69]
  │  BlueZ가 fd를 전달 → os.dup(fd) → socket 생성
  ▼
BluetoothServer._on_new_connection()   [server.py:282-295]
  ▼
BluetoothServer._replace_connection()  [server.py:307-382]
  1. 이전 heartbeat/recv 태스크 취소
  2. 이전 소켓 닫기
  3. connection_id 증가 (monotonic)
  4. 새 소켓 settimeout(2.0)
  5. 새 _recv_loop + _heartbeat_loop 태스크 생성
  6. app_state.set_bt_connected(True)
  7. ★ status 메시지 자동 전송 (연결 직후)
  8. ★ wifi_device_info 메시지 자동 전송
```

---

## 3. 현재 지원하는 메시지 타입 전체 목록

### 3.1 Android → RPi (수신 메시지) — 9종

| # | type | 필드 | 설명 | 핸들러 |
|---|------|------|------|--------|
| 1 | `setting` | `key`, `value` | 설정 변경 | `_on_setting(key, value)` |
| 2 | `mic_control` | `enabled` (bool) | 마이크 ON/OFF | `_on_mic_control(enabled)` |
| 3 | `chat` | `text` (string) | 텍스트 채팅 | `_on_chat(text)` |
| 4 | `wifi_config` | `ssid`, `password` | Wi-Fi 설정 저장 (레거시) | `_on_wifi_config(ssid, password)` |
| 5 | `status_request` | (없음) | 현재 상태 요청 | `_on_status_request()` |
| 6 | `settings_request` | (없음) | 전체 설정 요청 | `_on_settings_request()` |
| 7 | `pong` | (없음) | Heartbeat 응답 | `_on_pong()` |
| 8 | `wifi_scan_request` | (없음) | Wi-Fi 스캔 요청 | `_on_wifi_scan_request()` |
| 9 | `wifi_connect_request` | `ssid`, `password` (선택) | Wi-Fi 연결 요청 | `_on_wifi_connect_request(ssid, password)` |

### 3.2 RPi → Android (송신 메시지) — 11종

| # | type | 필드 | 설명 | 생성 메서드 |
|---|------|------|------|------------|
| 1 | `status` | `state`, `mic`, `bt` | 서버 상태 | `AppState.to_status_dict()` |
| 2 | `chat_response` | `text`, `emotion` | LLM 응답 | `make_chat_response()` |
| 3 | `setting_ack` | `key`, `success`, `message` | 설정 변경 확인 | `make_setting_ack()` |
| 4 | `error` | `code`, `message` | 에러 통지 | `make_error()` |
| 5 | `settings_response` | `settings` (dict) | 전체 설정 | `make_settings_response()` |
| 6 | `voice_transcript` | `text`, `source` | 음성 전사 결과 | `make_voice_transcript()` |
| 7 | `ping` | (없음) | Heartbeat 요청 | `make_ping()` |
| 8 | `wifi_device_info` | `wifi_connected`, `ssid`, `ip`, `signal`, `security`, `frequency`, `hostname`, `mac` | RPi Wi-Fi 정보 | `make_wifi_device_info()` |
| 9 | `wifi_scan_result` | `networks` (list) | Wi-Fi 스캔 결과 | `make_wifi_scan_result()` |
| 10 | `wifi_connect_ack` | `ssid`, `accepted` | Wi-Fi 연결 수락 확인 | `make_wifi_connect_ack()` |
| 11 | `wifi_status` | `ssid`, `phase`, `message` + (phase별 추가 필드) | Wi-Fi 연결 진행 | `make_wifi_status()` |

---

## 4. 서버→앱 응답 메시지 구조

### 4.1 status (연결 직후 자동 전송 + status_request 응답)

```json
{
  "type": "status",
  "state": "idle",       // "idle" | "listening" | "processing" | "thinking" | "speaking" | "error"
  "mic": false,          // 마이크 활성화 여부
  "bt": true             // BT 연결 여부
}
```

- **전송 시점**: 연결 직후 자동 (`server.py:370-372`), `status_request` 수신 시 (`orchestrator.py:592-595`), `mic_control` 처리 후 (`orchestrator.py:461-462`)
- **생성**: `AppState.to_status_dict()` (`app.py:74-81`)

### 4.2 chat_response (텍스트 채팅 LLM 응답)

```json
{
  "type": "chat_response",
  "text": "안녕하세요! 오늘 하루는 어떠셨어요?",
  "emotion": "happy"
}
```

- **전송 시점**: `_on_chat()` 에서 LLM 응답 후 (`orchestrator.py:359-363`), `_on_voice_chat()` 에서 LLM 응답 후 (`orchestrator.py:530-532`), 선제 대화 트리거 시 (`orchestrator.py:776-780`)
- **생성**: `MessageProtocol.make_chat_response(text, emotion)` (`protocol.py:142-143`)

### 4.3 voice_transcript (음성 전사 결과)

```json
{
  "type": "voice_transcript",
  "text": "오늘 날씨가 좋네요",
  "source": "user"
}
```

- **전송 시점**: `_voice_loop()` 에서 STT 완료 후 (`orchestrator.py:482-484`)
- **생성**: `MessageProtocol.make_voice_transcript(text)` (`protocol.py:158-159`)
- **핵심 제한**: `source`가 항상 `"user"` — AI 음성 응답의 텍스트는 `voice_transcript`로 전송되지 않음

### 4.4 setting_ack (설정 변경 확인)

```json
{
  "type": "setting_ack",
  "key": "llm_model",
  "success": true,
  "message": ""
}
```

### 4.5 error (에러 통지)

```json
{
  "type": "error",
  "code": "LLM_FAILED",
  "message": "API 호출 실패: timeout"
}
```

- **에러 코드**: `LLM_FAILED` (텍스트 채팅 실패), `VOICE_CHAT_FAILED` (음성 채팅 실패)

### 4.6 settings_response (전체 설정)

```json
{
  "type": "settings_response",
  "settings": {
    "llm_model": "...",
    "llm_temperature": 0.7,
    ...
  }
}
```

### 4.7 Wi-Fi 관련 메시지 (4종)

#### wifi_device_info (연결 직후 자동 전송)

```json
{
  "type": "wifi_device_info",
  "wifi_connected": true,
  "ssid": "HomeNetwork",
  "ip": "192.168.1.100",
  "signal": -52,
  "security": "WPA2",
  "frequency": "5GHz",
  "hostname": "emotionalchat",
  "mac": "B8:27:EB:xx:xx:xx"
}
```

#### wifi_scan_result

```json
{
  "type": "wifi_scan_result",
  "networks": [
    {
      "ssid": "HomeNetwork",
      "signal": -45,
      "signal_bars": 4,
      "security": "WPA2",
      "frequency": "5GHz",
      "connected": false
    }
  ]
}
```

#### wifi_connect_ack (즉시 응답)

```json
{
  "type": "wifi_connect_ack",
  "ssid": "HomeNetwork",
  "accepted": true
}
```

#### wifi_status (실시간 진행 상황, 여러 번 전송)

```json
// 진행 중
{
  "type": "wifi_status",
  "ssid": "HomeNetwork",
  "phase": "connecting",
  "message": "연결 중..."
}

// 성공 (추가 필드: ip, internet)
{
  "type": "wifi_status",
  "ssid": "HomeNetwork",
  "phase": "connected",
  "message": "연결 성공",
  "ip": "192.168.1.100",
  "internet": true
}

// 실패 (추가 필드: error_code)
{
  "type": "wifi_status",
  "ssid": "HomeNetwork",
  "phase": "failed",
  "message": "인증 실패",
  "error_code": "AUTH_FAIL"
}
```

**phase 단계**: `scanning` → `connecting` → `authenticating` → `obtaining_ip` → `testing_internet` → `connected` | `failed` | `disconnected`

### 4.8 ping (Heartbeat)

```json
{"type": "ping"}
```

---

## 5. 실시간 통신 메커니즘

### 5.1 Heartbeat (ping/pong)

| 항목 | 값 | 정의 위치 |
|------|-----|----------|
| ping 전송 간격 | 30초 | `server.py:28` `HEARTBEAT_INTERVAL` |
| 최대 미응답 횟수 | 3회 | `server.py:29` `HEARTBEAT_MAX_MISS` |
| 타임아웃까지 최대 시간 | ~90초 (30초 x 3회) | |

**동작 흐름** (`server.py:516-567`):

1. 서버가 30초마다 `{"type": "ping"}` 전송
2. 전송 직전 `_heartbeat_miss_count` 1 증가
3. Android가 `{"type": "pong"}` 으로 응답
4. pong 수신 시 `_heartbeat_miss_count` 를 0으로 리셋 (`server.py:509-514`)
5. miss_count >= 3 이면 연결 끊김으로 판단 → 소켓 닫기 + `_is_connected = False`

**복원력**:
- ping 전송 실패(`send()` False 반환)해도 루프 계속 진행 (`server.py:536-540`)
- ping 전송 중 예외 발생해도 루프 계속 진행 (`server.py:541-542`)
- heartbeat 타임아웃 시 Lock 내에서 직접 소켓 닫기 수행 (데드락 방지) (`server.py:545-563`)

### 5.2 연결 상태 관리

**Connection ID 기반 소유권 패턴** (`server.py:73`):

- `_connection_id`: 단조 증가 정수 (monotonic)
- 새 연결마다 +1 증가
- recv 루프와 heartbeat 루프가 자신의 conn_id를 캡처하여, 불일치 시 즉시 종료
- 동시성 문제 방지: 이전 연결의 recv 루프가 새 연결의 상태를 오염시키지 않음

**asyncio.Lock 보호 (`server.py:65` `_state_lock`)**:
- `_is_connected`, `_rfcomm_client_sock`, `_heartbeat_miss_count` 변경 시 Lock 획득
- `send()`, `on_pong_received()`, `_replace_connection()`, `_disconnect_client()`, `_heartbeat_loop()` 에서 사용

### 5.3 재연결 로직

**서버측**:
- 서버 시작 실패 시 10초 간격 최대 10회 재시도 (`orchestrator.py:260-283`)
- Profile1Service가 항상 리스닝 상태 → Android가 재연결하면 `_replace_connection()` 으로 자동 수락
- 이전 연결이 있으면 원자적으로 교체 (이전 소켓 닫기 → 새 소켓 설정)

**클라이언트측** (서버 관점에서 관찰):
- Android가 다시 RFCOMM 연결을 시도하면 BlueZ가 NewConnection 콜백 호출
- 서버는 항상 새 연결을 수락하고 이전 연결을 교체

### 5.4 연결 직후 자동 전송 시퀀스

```
[BT 연결 성립]
  │
  ├─ 1. status 메시지 전송       [server.py:369-372]
  │     {"type": "status", "state": "idle", "mic": false, "bt": true}
  │
  └─ 2. wifi_device_info 전송    [server.py:376-382]
        {"type": "wifi_device_info", "wifi_connected": true, "ssid": "...", ...}
```

---

## 6. 현재 프로토콜의 한계점

### 6.1 음성 채팅 내역이 앱으로 완전히 전송되지 않는 문제

**현재 동작 분석**:

음성 파이프라인 (`orchestrator.py:464-498` `_voice_loop()`):

1. 마이크로 녹음 → WAV 바이트
2. STT → 텍스트
3. **`voice_transcript` 전송** (`orchestrator.py:482-484`) — 사용자 음성 전사 결과만 전송
4. `_on_voice_chat(text)` 호출 (`orchestrator.py:488`)

음성 채팅 처리 (`orchestrator.py:500-581` `_on_voice_chat()`):

5. LLM 호출 → 응답 생성
6. **`chat_response` 전송** (`orchestrator.py:530-532`) — AI 응답 텍스트 + 감정 전송
7. TTS → 오디오 바이트 → 스피커 재생

**문제점**:

| 전송되는 것 | 전송되지 않는 것 |
|-------------|-----------------|
| 사용자 음성 전사 (`voice_transcript`, source="user") | - |
| AI 텍스트 응답 (`chat_response`) | - |
| - | **AI 응답이 음성인지 텍스트인지 구분 불가** |
| - | **대화 소스(음성/텍스트) 구분 메타데이터 없음** |
| - | **대화 히스토리 동기화 (과거 음성 대화)** |
| - | **TTS 재생 상태 (시작/완료)** |
| - | **STT 진행 상태 (녹음 중/처리 중)** |

### 6.2 chat_response 메시지의 출처 모호성

`chat_response`는 세 곳에서 동일한 구조로 전송:

1. **텍스트 채팅 응답** (`orchestrator.py:359-363`) — `_on_chat()` 에서
2. **음성 채팅 응답** (`orchestrator.py:530-532`) — `_on_voice_chat()` 에서
3. **선제 대화** (`orchestrator.py:776-780`) — `_on_proactive_trigger()` 에서

앱 입장에서 이 세 가지를 구분할 수 없음. 특히:
- 음성 채팅의 AI 응답인지, 텍스트 채팅의 응답인지 알 수 없음
- 선제 대화(서버가 먼저 말 건 것)인지 사용자 요청에 대한 응답인지 알 수 없음

### 6.3 voice_transcript의 단방향성

`make_voice_transcript()` (`protocol.py:158-159`):
```python
def make_voice_transcript(text: str) -> dict:
    return {"type": "voice_transcript", "text": text, "source": "user"}
```

- `source`가 항상 `"user"`로 하드코딩됨
- AI가 TTS로 말한 내용은 `voice_transcript`로 전송되지 않음
- 앱에서 음성 대화의 전체 맥락을 재구성할 수 없음

### 6.4 상태 전이 알림 부재

`AppStatus`에 정의된 상태 (`app.py:14-22`):
- `idle`, `listening`, `processing`, `thinking`, `speaking`, `error`

이 상태 전이가 앱에 실시간으로 전달되지 않음:
- `status` 메시지는 연결 직후/요청 시/mic_control 후에만 전송
- `listening` → `thinking` → `speaking` → `idle` 전이가 자동 push되지 않음
- 앱이 현재 음성 파이프라인 단계를 알 수 없음

### 6.5 대화 히스토리 동기화 메커니즘 부재

- 서버 단기 기억(`ShortTermMemory`)에 쌓인 대화 히스토리를 앱에 일괄 전송하는 메시지 타입 없음
- 앱이 재연결했을 때 이전 대화 내역을 복구할 수 없음
- 음성 대화로 진행된 히스토리가 앱에 없어서 채팅 화면이 텅 비게 됨

### 6.6 메시지 순서 보장 및 확인 메커니즘 부재

- 메시지에 `id`나 `seq` 필드 없음
- 전송 실패 시 재전송 로직 없음 (서버측)
- 메시지 수신 확인(ACK) 패턴이 setting_ack에만 적용됨

---

## 7. 프로토콜 확장 제안

### 7.1 신규 메시지 타입 제안

#### (1) `conversation_entry` — 통합 대화 엔트리 (핵심)

음성/텍스트 구분 없이 모든 대화를 통합 스트리밍하는 메시지:

```json
{
  "type": "conversation_entry",
  "id": "msg_001",                    // 고유 메시지 ID
  "role": "user",                     // "user" | "assistant" | "system"
  "source": "voice",                  // "text" | "voice" | "proactive"
  "text": "오늘 날씨가 좋네요",
  "emotion": null,                    // role=assistant일 때만 사용
  "timestamp": 1710662400000          // Unix ms
}
```

**사용 시나리오**:
- 사용자 텍스트 입력 → `{role: "user", source: "text", text: "안녕"}`
- 사용자 음성 전사 → `{role: "user", source: "voice", text: "안녕"}`
- AI 텍스트 응답 → `{role: "assistant", source: "text", text: "네!", emotion: "happy"}`
- AI 음성 응답 → `{role: "assistant", source: "voice", text: "네!", emotion: "happy"}`
- 선제 대화 → `{role: "assistant", source: "proactive", text: "뭐해?", emotion: "curious"}`

#### (2) `pipeline_status` — 음성 파이프라인 상태 스트리밍

```json
{
  "type": "pipeline_status",
  "phase": "listening",              // "listening" | "transcribing" | "thinking" | "speaking" | "idle"
  "detail": "VAD 활성 — 음성 감지 대기 중",
  "timestamp": 1710662400000
}
```

#### (3) `conversation_history` — 대화 히스토리 동기화

재연결 시 이전 대화를 앱에 전달:

```json
{
  "type": "conversation_history",
  "entries": [
    {"id": "msg_001", "role": "user", "source": "voice", "text": "...", "timestamp": ...},
    {"id": "msg_002", "role": "assistant", "source": "voice", "text": "...", "emotion": "happy", "timestamp": ...}
  ],
  "total_turns": 15,
  "has_more": false
}
```

#### (4) `conversation_history_request` — 히스토리 요청 (Android → RPi)

```json
{
  "type": "conversation_history_request",
  "since_id": "msg_010",            // 이 ID 이후의 메시지만 요청 (null이면 전체)
  "limit": 50
}
```

#### (5) `tts_event` — TTS 재생 이벤트 (선택)

```json
{
  "type": "tts_event",
  "event": "start",                  // "start" | "done" | "error"
  "message_id": "msg_002",          // 어떤 메시지의 TTS인지
  "duration_ms": 3500               // event=done일 때만
}
```

### 7.2 기존 메시지 타입 변경 제안

#### `chat_response` 확장 (하위 호환)

기존 필드를 유지하면서 메타데이터 추가:

```json
{
  "type": "chat_response",
  "text": "네, 오늘 날씨 좋죠!",
  "emotion": "happy",
  // ---- 신규 필드 (선택) ----
  "id": "msg_002",
  "source": "voice",                // "text" | "voice" | "proactive"
  "in_reply_to": "msg_001",        // 어떤 사용자 메시지에 대한 응답인지
  "timestamp": 1710662400000
}
```

#### `voice_transcript` 확장 (하위 호환)

```json
{
  "type": "voice_transcript",
  "text": "오늘 날씨가 좋네요",
  "source": "user",
  // ---- 신규 필드 (선택) ----
  "id": "msg_001",
  "timestamp": 1710662400000
}
```

### 7.3 확장 전략: 단계적 마이그레이션

#### Phase 1: 하위 호환 확장 (기존 앱 동작 유지)

1. 기존 `chat_response`에 `id`, `source`, `timestamp` 필드 추가
2. 기존 `voice_transcript`에 `id`, `timestamp` 필드 추가
3. 앱이 새 필드를 무시하면 기존 동작 유지

#### Phase 2: 통합 메시지 추가

4. `conversation_entry` 메시지 타입 추가
5. 서버가 기존 메시지 + 신규 메시지 모두 전송 (이중 전송 기간)
6. `conversation_history` / `conversation_history_request` 추가
7. 앱이 새 메시지 타입을 우선 처리하도록 업데이트

#### Phase 3: 실시간 상태 스트리밍

8. `pipeline_status` 메시지 추가
9. 앱에서 음성 파이프라인 상태 UI 표시
10. `tts_event` 추가 (선택)

#### Phase 4: 레거시 제거

11. 이중 전송 기간 종료
12. 앱이 `conversation_entry`만 사용하도록 전환
13. 기존 `chat_response`, `voice_transcript` 유지하되 deprecated 표시

### 7.4 서버측 변경 포인트

| 파일 | 변경 내용 |
|------|----------|
| `protocol.py` `MessageType` | 신규 상수 추가: `CONVERSATION_ENTRY`, `PIPELINE_STATUS`, `CONVERSATION_HISTORY`, `CONVERSATION_HISTORY_REQUEST`, `TTS_EVENT` |
| `protocol.py` `MessageProtocol` | `make_conversation_entry()`, `make_pipeline_status()`, `make_conversation_history()` 팩토리 메서드 추가 |
| `handler.py` `MessageHandler` | `conversation_history_request` 핸들러 등록 |
| `orchestrator.py` `_on_chat()` | `chat_response` 전송 시 `conversation_entry` 도 동시 전송 |
| `orchestrator.py` `_on_voice_chat()` | 사용자 음성 + AI 응답 모두 `conversation_entry` 로 전송 |
| `orchestrator.py` `_voice_loop()` | 각 단계마다 `pipeline_status` 전송 |
| `orchestrator.py` `_on_proactive_trigger()` | `source: "proactive"` 로 `conversation_entry` 전송 |
| `server.py` `_replace_connection()` | 연결 직후 `conversation_history` 자동 전송 (최근 N턴) |

---

## 8. 데이터 흐름 다이어그램

### 8.1 현재 아키텍처 (Current State)

```
┌─────────────────────────────────────────────────────────────────┐
│                         Android App                             │
│                                                                 │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐  │
│  │ ChatScreen   │  │ SettingsScreen│  │ DeviceSelectionScreen│  │
│  │              │  │              │  │                      │  │
│  │ 텍스트 채팅  │  │  Wi-Fi 설정  │  │   BT 연결 관리       │  │
│  │ 음성 전사 표시│  │  기기 설정   │  │                      │  │
│  └──────┬───────┘  └──────┬───────┘  └──────────┬───────────┘  │
│         │                  │                      │              │
│  ═══════╪══════════════════╪══════════════════════╪══════════    │
│         │    RFCOMM (Bluetooth SPP, Channel 1)    │              │
│  ═══════╪══════════════════╪══════════════════════╪══════════    │
└─────────┼──────────────────┼──────────────────────┼──────────────┘
          │                  │                      │
          ▼                  ▼                      ▼
┌─────────────────────────────────────────────────────────────────┐
│                    BluetoothServer (server.py)                   │
│                                                                 │
│  Profile1Service ─── NewConnection() ──→ _replace_connection()  │
│  PairingAgent ─── NoInputNoOutput 자동 수락                      │
│  _recv_loop() ─── JSON+\n 파싱 ──→ MessageHandler.handle()     │
│  _heartbeat_loop() ─── ping/pong 30초 간격                       │
│  send() ─── dict → JSON+\n → RFCOMM                             │
│                                                                 │
│  Connection ID 소유권 패턴 + asyncio.Lock 보호                    │
└────────────────────────────┬────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│               ConversationOrchestrator (orchestrator.py)         │
│               + WifiHandlersMixin (wifi_handlers.py)             │
│                                                                 │
│  ┌─────────────┐  ┌─────────────┐  ┌────────────────────────┐  │
│  │ 텍스트 채팅  │  │ 음성 파이프  │  │ Wi-Fi / 설정 관리       │  │
│  │ _on_chat()  │  │ _voice_loop │  │ _on_wifi_scan_request  │  │
│  │             │  │ _on_voice   │  │ _on_wifi_connect       │  │
│  │ ┌─────┐    │  │  _chat()    │  │ _on_setting            │  │
│  │ │ LLM │    │  │ ┌───┐ ┌───┐│  │                        │  │
│  │ └──┬──┘    │  │ │STT│ │TTS││  └────────────────────────┘  │
│  │    │       │  │ └───┘ └───┘│                               │
│  │    ▼       │  │    │    │  │                               │
│  │chat_resp───│──│────┼────┘  │  ← 앱에 chat_response 전송    │
│  │(text+emot.)│  │    │       │                               │
│  └────────────┘  │    ▼       │                               │
│                  │ voice_     │  ← 앱에 voice_transcript      │
│                  │ transcript │    전송 (source="user"만!)      │
│                  └────────────┘                                │
│                                                                 │
│  ★ 문제: 음성 대화의 AI 응답은 chat_response로만 전송            │
│    → 앱에서 텍스트 vs 음성 응답 구분 불가                        │
│    → 앱에서 음성 대화 히스토리 재구성 불가                        │
└─────────────────────────────────────────────────────────────────┘
```

#### 현재 메시지 흐름 상세

```
[텍스트 채팅]
  Android ──chat──→ RPi
  Android ←─chat_response── RPi         (text + emotion)

[음성 채팅]
  RPi: 마이크 녹음 → STT → text
  Android ←─voice_transcript── RPi      (source="user", text만)
  RPi: LLM 호출 → response
  Android ←─chat_response── RPi         (text + emotion, ← 텍스트와 동일!)
  RPi: TTS → 스피커 재생                 (앱은 재생 사실을 모름)

[선제 대화]
  RPi: ProactiveEngine 트리거 → LLM
  Android ←─chat_response── RPi         (← 선제 대화도 동일한 메시지!)

[연결 직후]
  Android ←─status── RPi
  Android ←─wifi_device_info── RPi

[Heartbeat]
  Android ←─ping── RPi  (30초마다)
  Android ──pong──→ RPi
```

### 8.2 제안 아키텍처 (Proposed State)

```
┌─────────────────────────────────────────────────────────────────┐
│                         Android App                             │
│                                                                 │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │                 통합 ChatScreen (제안)                      │ │
│  │                                                            │ │
│  │  ┌──── 대화 목록 ────────────────────────────────────────┐ │ │
│  │  │ 🎤 [user/voice] "오늘 날씨가 좋네요" 10:01           │ │ │
│  │  │ 🤖 [assistant/voice] "네, 산책하기 좋겠어요!" 10:01   │ │ │
│  │  │ 💬 [user/text] "근처에 공원 있어?" 10:05              │ │ │
│  │  │ 🤖 [assistant/text] "네, 한강공원이..." 10:05          │ │ │
│  │  │ 💡 [assistant/proactive] "참, 점심은 드셨어요?" 10:15  │ │ │
│  │  └──────────────────────────────────────────────────────┘ │ │
│  │                                                            │ │
│  │  파이프라인 상태: 🎧 듣는 중... | 🧠 생각 중... | 🗣 말하는 중...│ │
│  └────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ═══════════════════ RFCOMM ════════════════════════════════     │
└─────────┬───────────────────────────────────────────────────────┘
          │
          ▼
┌─────────────────────────────────────────────────────────────────┐
│                    BluetoothServer (확장)                        │
│                                                                 │
│  기존 기능 유지 +                                                │
│  ★ conversation_entry 메시지 타입 추가                           │
│  ★ pipeline_status 메시지 타입 추가                              │
│  ★ conversation_history 동기화 메시지 추가                       │
└────────────────────────────┬────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│               ConversationOrchestrator (확장)                    │
│                                                                 │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │              통합 대화 엔진 (제안)                         │   │
│  │                                                         │   │
│  │  _on_chat():                                            │   │
│  │    → conversation_entry(role=user, source=text)          │   │
│  │    → LLM → conversation_entry(role=assistant, source=text)│   │
│  │    → chat_response (하위호환)                             │   │
│  │                                                         │   │
│  │  _voice_loop():                                         │   │
│  │    → pipeline_status(phase=listening)                    │   │
│  │    → STT → conversation_entry(role=user, source=voice)   │   │
│  │    → pipeline_status(phase=thinking)                     │   │
│  │    → LLM → conversation_entry(role=assistant, source=voice)│  │
│  │    → pipeline_status(phase=speaking)                     │   │
│  │    → TTS 재생 → pipeline_status(phase=idle)              │   │
│  │    → voice_transcript (하위호환)                          │   │
│  │    → chat_response (하위호환)                             │   │
│  │                                                         │   │
│  │  _on_proactive_trigger():                               │   │
│  │    → conversation_entry(role=assistant, source=proactive) │   │
│  │    → chat_response (하위호환)                             │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
│  [연결 직후 자동 전송 시퀀스 확장]                                │
│  1. status                                                     │
│  2. wifi_device_info                                           │
│  3. ★ conversation_history (최근 N턴 일괄 전송)                 │
└─────────────────────────────────────────────────────────────────┘
```

#### 제안 메시지 흐름 상세

```
[텍스트 채팅]
  Android ──chat──→ RPi
  Android ←─conversation_entry── RPi  (role=user, source=text, id=msg_001)
  Android ←─conversation_entry── RPi  (role=assistant, source=text, id=msg_002)
  Android ←─chat_response── RPi       (하위호환, 기존 앱 지원)

[음성 채팅]
  Android ←─pipeline_status── RPi     (phase=listening)
  RPi: 마이크 녹음 → STT → text
  Android ←─pipeline_status── RPi     (phase=transcribing)
  Android ←─conversation_entry── RPi  (role=user, source=voice, id=msg_003)
  Android ←─voice_transcript── RPi    (하위호환)
  Android ←─pipeline_status── RPi     (phase=thinking)
  RPi: LLM 호출 → response
  Android ←─conversation_entry── RPi  (role=assistant, source=voice, id=msg_004)
  Android ←─chat_response── RPi       (하위호환)
  Android ←─pipeline_status── RPi     (phase=speaking)
  RPi: TTS → 스피커 재생
  Android ←─pipeline_status── RPi     (phase=idle)

[선제 대화]
  Android ←─conversation_entry── RPi  (role=assistant, source=proactive, id=msg_005)
  Android ←─chat_response── RPi       (하위호환)

[재연결 시]
  Android ←─status── RPi
  Android ←─wifi_device_info── RPi
  Android ←─conversation_history── RPi (최근 대화 일괄 동기화)
  → 앱이 즉시 이전 대화 표시 가능

[히스토리 동기화 (앱 요청)]
  Android ──conversation_history_request──→ RPi (since_id, limit)
  Android ←─conversation_history── RPi (요청된 범위의 대화)
```

---

## 부록: 파일별 역할 요약

| 파일 | 줄 수 | 역할 |
|------|-------|------|
| `bluetooth/server.py` | 624 | RFCOMM 서버 (D-Bus Profile1, Heartbeat, Connection ID 패턴) |
| `bluetooth/protocol.py` | 254 | 메시지 프로토콜 (JSON+\n, MessageType 상수, 팩토리 메서드) |
| `bluetooth/handler.py` | 130 | 메시지 타입별 라우팅 핸들러 (9개 타입) |
| `bluetooth/profile.py` | 136 | BlueZ Profile1 D-Bus 서비스 (SDP+RFCOMM) |
| `bluetooth/agent.py` | 101 | BlueZ Agent1 페어링 에이전트 (NoInputNoOutput) |
| `bluetooth/system_check.py` | 240 | BT 시스템 전제조건 검증 (7개 항목) |
| `core/wifi_handlers.py` | 182 | Wi-Fi 스캔/연결/디바이스 정보 믹스인 |
| `core/orchestrator.py` | 786 | 전체 통합 오케스트레이터 (텍스트+음성+설정+Wi-Fi) |
| `core/app.py` | 82 | 앱 상태 관리 (AppStatus, to_status_dict) |

| 테스트 파일 | 검증 대상 |
|------------|----------|
| `test_wifi_protocol.py` | Wi-Fi 프로토콜 확장 (6종 메시지 + 핸들러 라우팅) |
| `test_e2e_resilience.py` | E2E 통합 (Race Condition, 버퍼, Heartbeat, Locale) |
| `test_heartbeat_resilience.py` | Heartbeat 복원력 (실패 후 계속, 타임아웃 연결 해제) |
| `test_connection_replacement.py` | 연결 교체 (Connection ID, 빠른 교체, 데드락 방지) |
| `test_buffer_overflow.py` | 버퍼 오버플로우 (1MB/32KB 제한, 경계값) |
| `test_server_race_condition.py` | 동시성 안전성 (Lock 보호, 원자적 상태 변경) |
| `test_utf8_decoding.py` | UTF-8 디코딩 (손상 바이트, 부분 시퀀스, 이모지) |
| `test_server_dbus_fd.py` | D-Bus FD 협상 (negotiate_unix_fd=True) |
| `test_profile.py` | Profile1 서비스 (NewConnection, fd 복제, register/unregister) |
| `test_agent.py` | Agent1 에이전트 (자동 수락, register/unregister) |
| `test_system_check.py` | 시스템 검증 (펌웨어, MAC, D-Bus, preflight) |
