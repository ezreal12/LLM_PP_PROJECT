# Emotional-Chat 블루투스 프로토콜 심층 분석

> 분석일: 2026-03-21
> 대상: emotional-chat 서버 `src/bluetooth/` 모듈 전체 + 안드로이드 앱 `bluetooth/` 레이어

---

## 1. 프로토콜 개요

### 1.1 전송 계층

| 항목 | 값 | 소스 |
|------|---|------|
| 프로파일 | SPP (Serial Port Profile) | `profile.py:18` — `SPP_UUID = "00001101-0000-1000-8000-00805F9B34FB"` |
| 전송 방식 | RFCOMM | `profile.py:20` — `RFCOMM_CHANNEL = 1` |
| 인코딩 | UTF-8 | `protocol.py:94` — `.encode("utf-8")` |
| 메시지 구분자 | 줄바꿈 `\n` | `protocol.py:3` — "JSON + 줄바꿈(\n) 구분자 기반" |
| 최대 메시지 크기 | 32KB (32768 bytes) | `protocol.py:12` — `MAX_MESSAGE_SIZE = 32768` |
| 수신 버퍼 최대 크기 | 1MB (1048576 bytes) | `server.py:32` — `MAX_BUFFER_SIZE = 1024 * 1024` |
| 수신 블록 크기 | 4096 bytes | `server.py:411` — `client_sock.recv, 4096` |

### 1.2 메시지 포맷

모든 메시지는 **JSON 문자열 + `\n`(줄바꿈)** 형식이다. 바이너리 데이터는 지원하지 않는다.

```
{"type": "메시지_타입", ...필드들...}\n
```

필수 필드: `type` (문자열) -- 모든 메시지에 반드시 포함 (`protocol.py:115-116`, `handler.py:91-93`)

### 1.3 핵심 클래스

| 클래스 | 파일 | 역할 |
|--------|------|------|
| `MessageType` | `protocol.py:15-68` | 모든 메시지 타입 상수 정의 |
| `MessageProtocol` | `protocol.py:71-460` | 인코딩/디코딩/버퍼링 + 메시지 팩토리 메서드 |
| `MessageHandler` | `handler.py:14-214` | 수신 메시지를 타입별로 라우팅하여 콜백 호출 |
| `BluetoothServer` | `server.py:48-623` | RFCOMM 서버 — 연결 관리, 송수신, Heartbeat |
| `Profile1Service` | `profile.py:25-135` | BlueZ D-Bus Profile1 SDP 등록/RFCOMM 리스닝 |
| `PairingAgent` | `agent.py:16-100` | BlueZ Agent1 — 자동 페어링 에이전트 |

---

## 2. 전체 메시지 타입 목록

### 2.1 Android -> RPi (17종)

| # | 메시지 타입 | 용도 | 정의 위치 |
|---|-----------|------|---------|
| 1 | `setting` | 설정 변경 | `protocol.py:19` |
| 2 | `mic_control` | 마이크 ON/OFF 제어 | `protocol.py:20` |
| 3 | `chat` | 텍스트 채팅 메시지 전송 | `protocol.py:21` |
| 4 | `wifi_config` | Wi-Fi SSID/비밀번호 설정 (레거시) | `protocol.py:22` |
| 5 | `status_request` | 현재 상태 요청 | `protocol.py:23` |
| 6 | `settings_request` | 전체 설정 조회 요청 | `protocol.py:24` |
| 7 | `pong` | Heartbeat 응답 | `protocol.py:40` |
| 8 | `wifi_scan_request` | Wi-Fi 네트워크 스캔 요청 | `protocol.py:44` |
| 9 | `wifi_connect_request` | Wi-Fi 네트워크 연결 요청 | `protocol.py:45` |
| 10 | `conversation_history_request` | 대화 이력 요청 | `protocol.py:36` |
| 11 | `memory_list_request` | 장기 기억 목록 조회 | `protocol.py:53` |
| 12 | `memory_delete_request` | 장기 기억 삭제 | `protocol.py:54` |
| 13 | `memory_clear_request` | 장기 기억 전체 삭제 | `protocol.py:55` |
| 14 | `memory_stats_request` | 기억 통계 조회 | `protocol.py:56` |
| 15 | `conversation_clear_request` | 대화 기록 전체 삭제 | `protocol.py:57` |
| 16 | `profile_request` | 사용자 프로필 조회 | `protocol.py:58` |
| 17 | `profile_fact_delete_request` | 프로필 팩트 삭제 | `protocol.py:59` |

### 2.2 RPi -> Android (18종)

| # | 메시지 타입 | 용도 | 정의 위치 |
|---|-----------|------|---------|
| 1 | `status` | 앱 상태 (state/mic/bt) | `protocol.py:27` |
| 2 | `setting_ack` | 설정 변경 확인 | `protocol.py:28` |
| 3 | `error` | 에러 통보 | `protocol.py:29` |
| 4 | `settings_response` | 전체 설정 응답 | `protocol.py:30` |
| 5 | `conversation_entry` | 대화 항목 (user/assistant) | `protocol.py:31` |
| 6 | `pipeline_status` | 음성 파이프라인 상태 | `protocol.py:32` |
| 7 | `conversation_history` | 대화 이력 응답 | `protocol.py:33` |
| 8 | `ping` | Heartbeat 요청 | `protocol.py:39` |
| 9 | `wifi_device_info` | RPi Wi-Fi/디바이스 정보 | `protocol.py:47` |
| 10 | `wifi_scan_result` | Wi-Fi 스캔 결과 | `protocol.py:48` |
| 11 | `wifi_connect_ack` | Wi-Fi 연결 요청 수락 확인 | `protocol.py:49` |
| 12 | `wifi_status` | Wi-Fi 실시간 연결 상태 | `protocol.py:50` |
| 13 | `memory_list_result` | 기억 목록 결과 | `protocol.py:62` |
| 14 | `memory_delete_ack` | 기억 삭제 확인 | `protocol.py:63` |
| 15 | `memory_clear_ack` | 기억 전체 삭제 확인 | `protocol.py:64` |
| 16 | `memory_stats_result` | 기억 통계 결과 | `protocol.py:65` |
| 17 | `conversation_clear_ack` | 대화 기록 전체 삭제 확인 | `protocol.py:66` |
| 18 | `profile_result` | 사용자 프로필 결과 | `protocol.py:67` |
| 19 | `profile_fact_delete_ack` | 프로필 팩트 삭제 확인 | `protocol.py:68` |

---

## 3. 모든 메시지의 JSON 구조

### 3.1 기본 기능 (채팅/상태/설정)

#### `chat` (Android -> RPi)
```json
{
  "type": "chat",
  "text": "안녕하세요"
}
```
- `text` (string, 필수): 채팅 메시지 내용
- 핸들러: `handler.py:119-124` -> `orchestrator.py:303-305` -> `_process_message(text, source="text")`

#### `status_request` (Android -> RPi)
```json
{
  "type": "status_request"
}
```
- 추가 필드 없음
- 핸들러: `handler.py:134-135` -> `orchestrator.py:618-620`

#### `status` (RPi -> Android)
```json
{
  "type": "status",
  "state": "idle",
  "mic": false,
  "bt": true
}
```
- `state` (string): 앱 상태 — `idle`, `listening`, `processing`, `thinking`, `speaking`, `error` (`app.py:14-22`)
- `mic` (boolean): 마이크 ON/OFF 상태
- `bt` (boolean): 블루투스 연결 상태
- 생성: `protocol.py:165-166`, `app.py:74-81`
- **연결 직후 자동 전송**: `server.py:369-372`

#### `setting` (Android -> RPi)
```json
{
  "type": "setting",
  "key": "llm_model",
  "value": "anthropic/claude-3.5-sonnet"
}
```
- `key` (string, 필수): 설정 키
- `value` (any, 필수): 설정 값
- 핸들러: `handler.py:104-110` -> `orchestrator.py:465-474`
- 지원 키 목록 (`orchestrator.py:627-666`): `llm_model`, `llm_temperature`, `llm_max_tokens`, `character_name`, `silence_timeout`, `proactive_talk_enabled`, `proactive_talk_min_delay`, `proactive_talk_max_delay`, `context_window_size`, `evolution_interval`, `memory_extraction_interval`, `openrouter_api_key`, `user_nickname`, `volume`, `chime_volume`, `mic_enabled`

#### `setting_ack` (RPi -> Android)
```json
{
  "type": "setting_ack",
  "key": "llm_model",
  "success": true,
  "message": ""
}
```
- `key` (string): 설정 키
- `success` (boolean): 변경 성공 여부
- `message` (string): 추가 메시지 (실패 시 사유)
- 생성: `protocol.py:169-170`

#### `settings_request` (Android -> RPi)
```json
{
  "type": "settings_request"
}
```
- 핸들러: `handler.py:137-138` -> `orchestrator.py:622-625`

#### `settings_response` (RPi -> Android)
```json
{
  "type": "settings_response",
  "settings": {
    "llm_model": "anthropic/claude-3.5-sonnet",
    "llm_temperature": "0.7",
    ...
  }
}
```
- `settings` (object): 키-값 쌍으로 된 전체 설정 맵
- 생성: `protocol.py:177-178`

#### `error` (RPi -> Android)
```json
{
  "type": "error",
  "code": "CHAT_FAILED",
  "message": "LLM API 호출 실패"
}
```
- `code` (string): 에러 코드 — `CHAT_FAILED`, `VOICE_CHAT_FAILED`, `MEMORY_LIST_ERROR`, `MEMORY_STATS_ERROR`, `PROFILE_ERROR`
- `message` (string): 에러 상세 메시지
- 생성: `protocol.py:173-174`

### 3.2 마이크 제어

#### `mic_control` (Android -> RPi)
```json
{
  "type": "mic_control",
  "enabled": true
}
```
- `enabled` (boolean, 필수): `true` = 마이크 ON, `false` = 마이크 OFF
- 핸들러: `handler.py:112-117` -> `orchestrator.py:505-526`

**마이크 제어 처리 흐름** (`orchestrator.py:505-526`):
1. `config.json`에 `audio.mic_enabled` 값을 영속 저장 (L512-513)
2. `AppState.set_mic(enabled)` 호출하여 앱 상태 업데이트 (L516)
3. `enabled=true`: `_ensure_voice_loop_running()` 호출 -- 음성 파이프라인(녹음->STT->LLM->TTS) 시작 (L519-520)
4. `enabled=false`: `_ensure_voice_loop_stopped()` 호출 -- 음성 파이프라인 중지 (L521-522)
5. `status` 메시지 전송으로 앱 UI 동기화 (L524-526)

**참고**: `setting` 메시지에서 `key="mic_enabled"`로도 동일한 제어가 가능하다 (`orchestrator.py:664-666`). 이 경우 `asyncio.create_task`로 `_on_mic_control(enabled)`를 호출한다.

### 3.3 대화 항목/이력

#### `conversation_entry` (RPi -> Android)
```json
{
  "type": "conversation_entry",
  "id": "uuid-string",
  "role": "user",
  "source": "text",
  "text": "안녕하세요",
  "emotion": null,
  "timestamp": 1711000000
}
```
- `id` (string): 대화 항목 고유 ID (UUID)
- `role` (string): `"user"` 또는 `"assistant"`
- `source` (string): `"text"`, `"voice"`, `"proactive"`
- `text` (string): 메시지 본문
- `emotion` (string|null): 감정 레이블 (assistant 응답 시). 예: `"happy"`, `"sad"`, `"neutral"` 등
- `timestamp` (long): Unix timestamp (밀리초)
- 생성: `protocol.py:191-210`
- 전송 시점: 사용자 메시지 수신 즉시 (`orchestrator.py:324-326`) + AI 응답 생성 후 (`orchestrator.py:384-386`)

#### `conversation_history_request` (Android -> RPi)
```json
{
  "type": "conversation_history_request",
  "before_id": "uuid-string-or-null",
  "limit": 50
}
```
- `before_id` (string|null, 선택): 이 ID 이전의 항목을 요청. null이면 최신부터
- `limit` (int, 기본 50): 요청할 최대 항목 수
- 핸들러: `handler.py:157-161` -> `orchestrator.py:697-701`

#### `conversation_history` (RPi -> Android)
```json
{
  "type": "conversation_history",
  "entries": [
    {
      "id": "uuid", "role": "user", "source": "text",
      "text": "안녕", "emotion": null, "timestamp": 1711000000
    },
    {
      "id": "uuid", "role": "assistant", "source": "text",
      "text": "안녕하세요!", "emotion": "happy", "timestamp": 1711000001
    }
  ],
  "total": 100,
  "has_more": true
}
```
- `entries` (array): 대화 항목 리스트 (각 항목은 conversation_entry와 동일한 구조)
- `total` (int): 전체 대화 항목 수
- `has_more` (boolean): 추가 항목 존재 여부 (페이지네이션)
- 생성: `protocol.py:231-247`
- **연결 직후 자동 전송**: `orchestrator.py:675` -- BT 연결 이벤트 발생 시 최근 50건 자동 전송

### 3.4 음성 파이프라인 상태

#### `pipeline_status` (RPi -> Android)
```json
{
  "type": "pipeline_status",
  "phase": "listening",
  "message": "음성 감지 대기 중"
}
```
- `phase` (string): 파이프라인 단계
- `message` (string): 사람이 읽기 좋은 상태 설명
- 생성: `protocol.py:213-228`

**phase 값 목록** (실제 사용 기준):

| phase | 의미 | 전송 시점 (파일:라인) |
|-------|------|---------------------|
| `listening` | 음성 감지 대기 중 | `orchestrator.py:546` |
| `transcribing` | 음성 인식(STT) 중 | `orchestrator.py:581` |
| `thinking` | AI 응답 생성 중 | `orchestrator.py:597` |
| `speaking` | 음성 응답 재생 중 | `orchestrator.py:410` |
| `idle` | 대기 중 (파이프라인 종료) | `orchestrator.py:608` |

### 3.5 Heartbeat (연결 유지)

#### `ping` (RPi -> Android)
```json
{
  "type": "ping"
}
```
- 생성: `protocol.py:181-182`
- 전송 주기: 30초마다 (`server.py:28` -- `HEARTBEAT_INTERVAL = 30`)

#### `pong` (Android -> RPi)
```json
{
  "type": "pong"
}
```
- 핸들러: `handler.py:140-142` -> `server.py:509-514`
- 수신 시 `heartbeat_miss_count`를 0으로 리셋

**Heartbeat 동작**:
- 서버가 30초마다 `ping` 전송 (`server.py:516-567`)
- 클라이언트가 `pong`으로 응답해야 함
- 최대 미응답 횟수: 3회 (`server.py:29` -- `HEARTBEAT_MAX_MISS = 3`)
- 3회 연속 미응답 시 연결 강제 해제 (소켓 닫기 + 앱 상태 업데이트)

### 3.6 Wi-Fi 관련

#### `wifi_config` (Android -> RPi) -- 레거시
```json
{
  "type": "wifi_config",
  "ssid": "MyNetwork",
  "password": "mypassword"
}
```
- `ssid` (string, 필수): Wi-Fi SSID
- `password` (string, 선택): Wi-Fi 비밀번호
- 핸들러: `handler.py:126-132` -> `orchestrator.py:611-616`
- 이 메시지는 config에 저장만 하고 실제 연결은 수행하지 않음 (레거시)

#### `wifi_device_info` (RPi -> Android)
```json
{
  "type": "wifi_device_info",
  "wifi_connected": true,
  "ssid": "HomeNetwork",
  "ip": "192.168.1.100",
  "signal": -55,
  "security": "WPA2",
  "frequency": "2.4 GHz",
  "hostname": "raspberrypi",
  "mac": "B8:27:EB:XX:XX:XX"
}
```
- `wifi_connected` (boolean): Wi-Fi 연결 상태
- `ssid` (string): 연결된 SSID (미연결 시 빈 문자열)
- `ip` (string): IP 주소
- `signal` (int): 신호 강도 (dBm)
- `security` (string): 보안 방식
- `frequency` (string): 주파수 대역
- `hostname` (string): RPi 호스트명
- `mac` (string): RPi Wi-Fi MAC 주소
- 생성: `protocol.py:252-273`
- **연결 직후 자동 전송**: `server.py:374-382` -- status 메시지 다음에 전송
- 전송 시점: `wifi_handlers.py:34-56`

#### `wifi_scan_request` (Android -> RPi)
```json
{
  "type": "wifi_scan_request"
}
```
- 핸들러: `handler.py:144-146` -> `wifi_handlers.py:58-86`

#### `wifi_scan_result` (RPi -> Android)
```json
{
  "type": "wifi_scan_result",
  "networks": [
    {
      "ssid": "HomeNetwork",
      "signal": -45,
      "signal_bars": 3,
      "security": "WPA2",
      "frequency": "2.4 GHz",
      "connected": true
    },
    {
      "ssid": "OtherNetwork",
      "signal": -70,
      "signal_bars": 1,
      "security": "WPA2",
      "frequency": "5 GHz",
      "connected": false
    }
  ]
}
```
- `networks` (array): Wi-Fi 네트워크 목록
  - `ssid` (string): 네트워크 이름
  - `signal` (int): 신호 강도 (dBm)
  - `signal_bars` (int): 신호 강도 바 수 (0-4)
  - `security` (string): 보안 방식
  - `frequency` (string): 주파수
  - `connected` (boolean): 현재 연결 여부
- 생성: `protocol.py:276-290`

#### `wifi_connect_request` (Android -> RPi)
```json
{
  "type": "wifi_connect_request",
  "ssid": "TargetNetwork",
  "password": "password123"
}
```
- `ssid` (string, 필수): 연결할 네트워크 SSID
- `password` (string, 기본 ""): 비밀번호
- 핸들러: `handler.py:148-155` -> `wifi_handlers.py:88-127`
- **보안**: 비밀번호는 로그에 출력하지 않음 (`wifi_handlers.py:97`)

#### `wifi_connect_ack` (RPi -> Android)
```json
{
  "type": "wifi_connect_ack",
  "ssid": "TargetNetwork",
  "accepted": true
}
```
- `ssid` (string): 요청된 SSID
- `accepted` (boolean): 요청 수락 여부 (연결 완료가 아님, 요청 접수만)
- 생성: `protocol.py:293-307`
- 전송 시점: 연결 요청 즉시 (비동기 연결 시작 전)

#### `wifi_status` (RPi -> Android)
```json
{
  "type": "wifi_status",
  "ssid": "TargetNetwork",
  "phase": "connecting",
  "message": "연결 시도 중..."
}
```
connected phase 추가 필드:
```json
{
  "type": "wifi_status",
  "ssid": "TargetNetwork",
  "phase": "connected",
  "message": "연결 완료",
  "ip": "192.168.1.150",
  "internet": true
}
```
failed phase 추가 필드:
```json
{
  "type": "wifi_status",
  "ssid": "TargetNetwork",
  "phase": "failed",
  "message": "인증 실패",
  "error_code": "AUTH_FAIL"
}
```
- `ssid` (string): 대상 네트워크 SSID
- `phase` (string): 진행 단계
- `message` (string): 상태 설명
- `ip` (string, connected 시): 할당된 IP 주소
- `internet` (boolean, connected 시): 인터넷 연결 여부
- `error_code` (string, failed 시): 에러 코드
- 생성: `protocol.py:310-333`

**Wi-Fi 연결 phase 순서**:
```
connecting -> authenticating -> obtaining_ip -> testing_internet -> connected
                                                                 -> failed
```

**Wi-Fi 에러 코드 7종**:
`AUTH_FAIL`, `TIMEOUT`, `DHCP_FAIL`, `NO_INTERNET`, `AP_NOT_FOUND`, `ALREADY_CONNECTED`, `UNKNOWN`

### 3.7 메모리 관리

#### `memory_list_request` (Android -> RPi)
```json
{
  "type": "memory_list_request",
  "category": "personal",
  "limit": 50
}
```
- `category` (string|null, 선택): 카테고리 필터. null이면 전체 조회
- `limit` (int, 기본 50): 최대 조회 수
- 핸들러: `handler.py:163-168` -> `memory_handlers.py:42-71`

#### `memory_list_result` (RPi -> Android)
```json
{
  "type": "memory_list_result",
  "memories": [
    {
      "id": 1,
      "category": "personal",
      "content": "사용자가 고양이를 좋아한다고 말함",
      "importance": 0.8,
      "created_at": "2026-03-20T10:30:00",
      "last_accessed": "2026-03-21T14:00:00",
      "access_count": 5
    }
  ],
  "total": 42,
  "has_more": true
}
```
- `memories` (array): 기억 항목 리스트 (embedding BLOB은 제거됨 -- `memory_handlers.py:59-60`)
  - `id` (int): 기억 고유 ID
  - `category` (string): 카테고리
  - `content` (string): 기억 내용
  - `importance` (float): 중요도 (0.0~1.0)
  - `created_at` (string): 생성 시각
  - `last_accessed` (string|null): 마지막 접근 시각
  - `access_count` (int): 접근 횟수
- `total` (int): 전체 기억 수
- `has_more` (boolean): 추가 항목 존재 여부
- 생성: `protocol.py:338-354`

#### `memory_delete_request` (Android -> RPi)
```json
{
  "type": "memory_delete_request",
  "memory_id": 42
}
```
- `memory_id` (int, 필수): 삭제할 기억 ID
- 핸들러: `handler.py:171-178` -> `memory_handlers.py:73-102`

#### `memory_delete_ack` (RPi -> Android)
```json
{
  "type": "memory_delete_ack",
  "memory_id": 42,
  "success": true,
  "message": "삭제 완료"
}
```
- `memory_id` (int): 삭제 대상 기억 ID
- `success` (boolean): 삭제 성공 여부
- `message` (string): 추가 메시지
- 생성: `protocol.py:357-373`

#### `memory_clear_request` (Android -> RPi)
```json
{
  "type": "memory_clear_request"
}
```
- 핸들러: `handler.py:181-184` -> `memory_handlers.py:104-125`
- 모든 장기 기억(memories, vec_memories, fts_memories)을 삭제

#### `memory_clear_ack` (RPi -> Android)
```json
{
  "type": "memory_clear_ack",
  "success": true,
  "deleted_count": 42
}
```
- `success` (boolean): 삭제 성공 여부
- `deleted_count` (int): 삭제된 기억 수
- 생성: `protocol.py:376-390`

#### `memory_stats_request` (Android -> RPi)
```json
{
  "type": "memory_stats_request"
}
```
- 핸들러: `handler.py:187-190` -> `memory_handlers.py:127-148`

#### `memory_stats_result` (RPi -> Android)
```json
{
  "type": "memory_stats_result",
  "total": 42,
  "by_category": {
    "personal": 15,
    "event": 10,
    "preference": 17
  },
  "avg_importance": 0.72
}
```
- `total` (int): 전체 기억 수
- `by_category` (object): 카테고리별 기억 수
- `avg_importance` (float): 평균 중요도
- 생성: `protocol.py:393-409`

#### `conversation_clear_request` (Android -> RPi)
```json
{
  "type": "conversation_clear_request"
}
```
- 핸들러: `handler.py:193-196` -> `memory_handlers.py:150-170`
- ConversationStore(영구) + ShortTermMemory(인메모리)를 모두 초기화

#### `conversation_clear_ack` (RPi -> Android)
```json
{
  "type": "conversation_clear_ack",
  "success": true,
  "deleted_count": 128
}
```
- `success` (boolean): 삭제 성공 여부
- `deleted_count` (int): 삭제된 대화 항목 수
- 생성: `protocol.py:412-426`

#### `profile_request` (Android -> RPi)
```json
{
  "type": "profile_request"
}
```
- 핸들러: `handler.py:199-202` -> `memory_handlers.py:172-191`

#### `profile_result` (RPi -> Android)
```json
{
  "type": "profile_result",
  "profile": {
    "nickname": "사용자닉네임",
    "identity_facts": ["28세 남성", "서울 거주"],
    "preference_facts": ["고양이를 좋아함", "커피를 즐겨 마심"],
    "preferences": {
      "tone": "casual"
    },
    "last_interaction": "2026-03-21T14:00:00"
  }
}
```
- `profile` (object): 사용자 프로필 데이터
  - `nickname` (string): 사용자 닉네임
  - `identity_facts` (array<string>): 신원 관련 사실 리스트
  - `preference_facts` (array<string>): 선호도 관련 사실 리스트
  - `preferences` (object): 선호도 키-값 맵
  - `last_interaction` (string|null): 마지막 상호작용 시각
- 생성: `protocol.py:429-441`

#### `profile_fact_delete_request` (Android -> RPi)
```json
{
  "type": "profile_fact_delete_request",
  "fact": "고양이를 좋아함",
  "category": "preference"
}
```
- `fact` (string, 필수): 삭제할 팩트 문자열
- `category` (string, 기본 "identity"): `"identity"` 또는 `"preference"`
- 핸들러: `handler.py:205-213` -> `memory_handlers.py:193-219`

#### `profile_fact_delete_ack` (RPi -> Android)
```json
{
  "type": "profile_fact_delete_ack",
  "fact": "고양이를 좋아함",
  "success": true,
  "message": "삭제 완료"
}
```
- `fact` (string): 삭제 대상 팩트
- `success` (boolean): 삭제 성공 여부
- `message` (string): 추가 메시지
- 생성: `protocol.py:444-460`

---

## 4. 연결 생명주기

### 4.1 서버 시작 시퀀스 (`server.py:85-156`)

```
[1/5] Preflight 시스템 검사 (system_check.py)
  ├── dbus-next 패키지 확인
  ├── BCM4345C0 블루투스 펌웨어 확인
  ├── RFCOMM 커널 모듈 확인 (자동 로드 시도)
  ├── BlueZ 데몬 실행 확인 (자동 시작 시도)
  ├── HCI 어댑터 활성 확인 (자동 활성화 시도)
  ├── MAC 주소 유효성 확인 (더미 MAC 감지)
  └── D-Bus BlueZ 접근 확인
[2/5] D-Bus 시스템 버스 연결 (negotiate_unix_fd=True)
[3/5] 페어링 에이전트 등록 (Agent1, NoInputNoOutput, 자동 수락)
[4/5] Profile1 등록 (SDP + RFCOMM Channel 1 리스닝)
[5/5] Discoverable 설정 (Alias, Pairable, DiscoverableTimeout=0)
```

### 4.2 연결 수립 흐름

```
Android 앱                          RPi 서버 (BluetoothServer)
  │                                    │
  │ ── RFCOMM connect ──────────────> │
  │                                    │ BlueZ Profile1.NewConnection(fd, device)
  │                                    │   → profile.py:42-66
  │                                    │   → os.dup(fd) + socket 생성
  │                                    │   → server._on_new_connection()
  │                                    │   → server._replace_connection()
  │                                    │     1. 이전 연결 정리 (있으면)
  │                                    │     2. connection_id 증가
  │                                    │     3. 소켓 타임아웃 2.0s 설정
  │                                    │     4. recv_loop 태스크 시작
  │                                    │     5. heartbeat_loop 태스크 시작
  │                                    │
  │ <── {"type":"status",...} ──────── │ 연결 직후 status 자동 전송
  │ <── {"type":"wifi_device_info"}── │ 연결 직후 wifi_device_info 자동 전송
  │ <── {"type":"conversation_history"}│ 연결 직후 대화 이력 자동 전송 (최근 50건)
  │                                    │
  │ ── 메시지 교환 시작 ──────────────> │
```

### 4.3 연결 유지 (Heartbeat)

```
RPi 서버                              Android 앱
  │                                    │
  │ ── 30초 대기 ──                    │
  │ ── {"type":"ping"} ──────────────>│
  │ <── {"type":"pong"} ──────────────│  miss_count = 0으로 리셋
  │                                    │
  │ ── 30초 대기 ──                    │
  │ ── {"type":"ping"} ──────────────>│
  │    (pong 미수신)                   │  miss_count = 1
  │ ── 30초 대기 ──                    │
  │ ── {"type":"ping"} ──────────────>│
  │    (pong 미수신)                   │  miss_count = 2
  │ ── 30초 대기 ──                    │
  │ ── {"type":"ping"} ──────────────>│
  │    (pong 미수신)                   │  miss_count = 3 → 연결 끊김!
  │                                    │
  │ === Heartbeat 타임아웃 ===         │
  │ 소켓 닫기 + is_connected=false    │
```

### 4.4 연결 해제

연결 해제는 다음 경우에 발생한다:

1. **상대방 연결 종료**: recv에서 빈 데이터(EOF) 수신 (`server.py:413-415`)
2. **Heartbeat 타임아웃**: 3회 연속 pong 미수신 (`server.py:548-563`)
3. **RFCOMM 수신 오류**: OSError 발생 (`server.py:466-473`)
4. **수신 버퍼 오버플로우**: 1MB 초과 (`server.py:439-444`)
5. **BlueZ RequestDisconnection**: `profile.py:72-80`
6. **서버 중지**: `server.stop()` 호출 (`server.py:184-241`)
7. **새 연결 교체**: 이전 연결이 있는 상태에서 새 연결 수신 (`server.py:307-362`)

연결 해제 시 처리:
- `is_connected = False` 설정
- `rfcomm_client_sock = None` 설정
- `AppState.set_bt_connected(False)` 호출 → BT_DISCONNECTED 이벤트 발행
- 소켓 닫기

### 4.5 Connection ID 기반 소유권 패턴 (`server.py:72-73`)

동시성 안전성을 위해 monotonic connection_id를 사용한다:
- 새 연결마다 `_connection_id += 1` (`server.py:336-337`)
- recv_loop와 heartbeat_loop는 시작 시 conn_id를 캡처하고, 루프마다 현재 conn_id와 비교
- conn_id 불일치 시 루프를 자동 종료하여 좀비 태스크를 방지
- send() 실패 시에도 conn_id 확인 후 연결 상태 해제 여부 결정 (`server.py:275`)

---

## 5. 오디오 데이터 전송 가능성 분석

### 5.1 현재 상태: 오디오 바이너리 전송 불가

현재 프로토콜은 **JSON + UTF-8 텍스트** 기반이며, 바이너리 데이터를 직접 전송할 수 없다.

근거:
- `protocol.py:94`: `json.dumps(msg, ensure_ascii=False) + "\n"` -- JSON 직렬화만 지원
- `protocol.py:113`: `raw.decode("utf-8")` -- UTF-8 디코딩만 시도
- `server.py:424-425`: 수신 데이터를 `data.decode("utf-8")`로 디코딩
- 32KB 메시지 크기 제한 -- 오디오 데이터에는 매우 작음

### 5.2 오디오 처리 현황

오디오는 **서버 로컬에서** 처리된다:
- **녹음**: `AudioRecorder` -- RPi 마이크로 로컬 녹음 (`orchestrator.py:550`)
- **STT**: `WhisperSTT` -- 녹음된 WAV를 API로 텍스트 변환 (`orchestrator.py:583`)
- **TTS**: `GeminiTTS` -- 텍스트를 API로 음성 합성 (`orchestrator.py:417-418`)
- **재생**: `AudioPlayer` -- RPi 스피커로 로컬 재생 (`orchestrator.py:423`)

앱과 서버 간에는 **텍스트만** 교환되며, 오디오 스트림은 전혀 전송되지 않는다.

### 5.3 오디오 전송이 필요하다면

Base64 인코딩으로 JSON 내에 포함할 수 있으나 비효율적이다:
- 32KB 제한으로는 약 0.75초분의 16kHz 16bit 모노 오디오밖에 담을 수 없음
- MAX_MESSAGE_SIZE 증가 + 청크 분할 프로토콜 필요
- 또는 별도의 바이너리 채널(L2CAP, A2DP 등) 고려 필요

---

## 6. 에러 핸들링

### 6.1 프로토콜 수준 에러

| 상황 | 처리 | 소스 |
|------|------|------|
| type 필드 없는 메시지 | 무시 (경고 로그) | `handler.py:91-93`, `protocol.py:115-116` |
| 알 수 없는 메시지 타입 | 무시 (경고 로그) | `handler.py:101-102` |
| JSON 파싱 실패 | 무시 (에러 로그) | `server.py:463-464`, `protocol.py:153-154` |
| UTF-8 디코딩 실패 | 무시 후 계속 (경고 로그) | `server.py:426-431` |
| 메시지 크기 초과 (32KB) | 해당 메시지 무시 | `server.py:450-455` |
| 버퍼 오버플로우 (1MB) | 연결 종료 | `server.py:439-444` |

### 6.2 핸들러 수준 에러

| 상황 | 처리 | 소스 |
|------|------|------|
| 핸들러 콜백 예외 | 에러 로그 (연결은 유지) | `handler.py:99-100` |
| 필수 필드 누락 | 무시 (경고 로그) | 각 핸들러 메서드 |
| LLM API 호출 실패 | `error` 메시지 전송 | `orchestrator.py:451-454` |
| 메모리 관련 오류 | `error` 메시지 전송 | `memory_handlers.py` 각 핸들러 |

### 6.3 전송 수준 에러

| 상황 | 처리 | 소스 |
|------|------|------|
| send() 중 소켓 예외 | `is_connected=False` + 에러 로그 | `server.py:269-278` |
| recv() 중 OSError (타임아웃 아닌) | recv_loop 종료 → 연결 해제 | `server.py:466-473` |
| recv() 빈 데이터 | recv_loop 종료 → 연결 해제 | `server.py:413-415` |
| Heartbeat ping 전송 실패 | 경고 로그 (연결 해제는 miss count 기준) | `server.py:536-542` |

---

## 7. 서버 시작 전 시스템 전제조건 (`system_check.py`)

`preflight_check()`가 확인하는 6가지 항목:

| # | 검사 항목 | 자동 복구 | 소스 |
|---|----------|---------|------|
| 0 | `dbus-next` 파이썬 패키지 | 불가 | `system_check.py:28-32` |
| 1 | BCM4345C0 BT 펌웨어 파일 | 불가 | `system_check.py:35-41` |
| 2 | RFCOMM 커널 모듈 | `modprobe rfcomm` 시도 | `system_check.py:43-57` |
| 3 | BlueZ 데몬 (bluetoothd) | `systemctl start bluetooth` 시도 | `system_check.py:59-74` |
| 4 | HCI 어댑터 (hci0) | `hciconfig hci0 up` 시도 | `system_check.py:76-90` |
| 5 | MAC 주소 유효성 (더미 MAC 감지) | 불가 | `system_check.py:93-99` |
| 6 | D-Bus BlueZ 접근 | 불가 | `system_check.py:101-106` |

모두 통과해야 서버가 시작된다. 실패 시 `BluetoothStartError` 예외가 발생한다 (`server.py:36-45`).

---

## 8. 페어링 에이전트 (`agent.py`)

- D-Bus 인터페이스: `org.bluez.Agent1`
- D-Bus 경로: `/com/emotionalchat/agent`
- Capability: `NoInputNoOutput` -- PIN 입력 없이 모든 페어링 자동 수락
- 등록 방식: `AgentManager1.RegisterAgent()` + `RequestDefaultAgent()`

자동 수락하는 콜백:
- `RequestConfirmation(device, passkey)` -- `agent.py:32-38`
- `AuthorizeService(device, uuid)` -- `agent.py:41-47`
- `RequestAuthorization(device)` -- `agent.py:50-56`

---

## 9. 메시지 흐름 요약 (시퀀스)

### 9.1 연결 시 자동 전송 메시지

```
[연결 수립] → status → wifi_device_info → conversation_history (최근 50건)
```

### 9.2 텍스트 채팅 흐름

```
App → chat(text) → Server
Server → conversation_entry(user) → App
Server: LLM 호출
Server → conversation_entry(assistant, emotion) → App
Server: TTS 재생 (mic_enabled일 때)
```

### 9.3 음성 파이프라인 흐름

```
App → mic_control(enabled=true) → Server
Server → status(mic=true) → App
Server: voice_loop 시작

[반복]
Server → pipeline_status(listening) → App
Server: 마이크 녹음 → 발화 감지
Server → pipeline_status(transcribing) → App
Server: STT (Whisper)
Server → conversation_entry(user, source=voice) → App
Server → pipeline_status(thinking) → App
Server: LLM 호출
Server → conversation_entry(assistant, emotion) → App
Server → pipeline_status(speaking) → App
Server: TTS (Gemini) → 재생
Server → pipeline_status(idle) → App

App → mic_control(enabled=false) → Server
Server → status(mic=false) → App
Server: voice_loop 중지
```

### 9.4 Wi-Fi 연결 흐름

```
App → wifi_scan_request → Server
Server → wifi_scan_result(networks) → App

App → wifi_connect_request(ssid, password) → Server
Server → wifi_connect_ack(accepted=true) → App (즉시 응답)

[백그라운드 태스크]
Server → wifi_status(phase=connecting) → App
Server → wifi_status(phase=authenticating) → App
Server → wifi_status(phase=obtaining_ip) → App
Server → wifi_status(phase=testing_internet) → App
Server → wifi_status(phase=connected, ip, internet) → App
  또는
Server → wifi_status(phase=failed, error_code) → App
```

---

## 10. 참고: 코드 이슈

### 10.1 `make_chat_response` 참조 오류

`orchestrator.py:354`에서 `MessageProtocol.make_chat_response(error_msg, "neutral")`을 호출하지만, `protocol.py`에 `make_chat_response` 메서드가 정의되어 있지 않다. 이는 프로토콜 v2로의 마이그레이션 과정에서 남은 것으로 보이며, 서킷 브레이커 오픈 시 에러 경로에서 `AttributeError`가 발생할 수 있다.

### 10.2 앱 측 `ping` → `pong` 매핑

Android 앱의 `MessageProtocol.kt:197`에서 `"ping"` 메시지를 `IncomingMessage.Ping`으로 역직렬화하고, `OutgoingMessage.Pong`(`MessageProtocol.kt:72-74`)으로 직렬화하여 응답한다. Heartbeat 흐름이 양쪽 모두 올바르게 구현되어 있다.
