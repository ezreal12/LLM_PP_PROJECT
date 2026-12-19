# 블루투스 통신 프로토콜 분석 문서

**분석 대상**: Android 앱 (Kotlin) ↔ emotional-chat 서버 (Python/Raspberry Pi)
**분석 일자**: 2026-03-09
**프로토콜 버전**: 계약서 v2.0 기반

---

## 1. 통신 아키텍처 개요

### 1.1 물리 계층

```
Android 앱 (Kotlin)
        ↕
  Bluetooth RFCOMM (SPP)
  UUID: 00001101-0000-1000-8000-00805F9B34FB
        ↕
emotional-chat 서버 (Python / Raspberry Pi)
```

- **프로토콜**: Bluetooth RFCOMM / SPP (Serial Port Profile)
- **UUID**: `00001101-0000-1000-8000-00805F9B34FB`
- **방향**: 양방향 전이중 통신

### 1.2 메시지 인코딩 계층

- **직렬화 형식**: JSON (UTF-8 인코딩)
- **메시지 구분자**: `\n` (줄바꿈 문자)
- **메시지 형식**: `{JSON 문자열}\n`
- **최대 메시지 크기**: 32KB (32,768 bytes)
- **최대 수신 버퍼**: 1MB (Android측), 서버측은 즉시 처리

### 1.3 스트림 파싱 방식

양측 모두 동일한 패턴을 사용한다.

```
수신 바이트 스트림 → 내부 버퍼에 누적 → \n 등장 시 줄 분리 → JSON 파싱 → 메시지 처리
```

- **Android**: `MessageParser.feed(data: String)` — Mutex 기반 동시성 안전 구현
- **Python 서버**: `MessageProtocol.feed(data: bytes)` — `_buffer` 문자열 누적

### 1.4 레이어 구조

```
[Android 앱]                          [RPi 서버]
┌─────────────────────┐               ┌──────────────────────┐
│  ChatViewModel      │               │  ConversationOrchestrator│
│  SettingsViewModel  │               │                      │
├─────────────────────┤               ├──────────────────────┤
│  BluetoothRepository│               │  MessageHandler      │
├─────────────────────┤               ├──────────────────────┤
│  BluetoothService   │               │  MessageProtocol     │
│  MessageProtocol    │               ├──────────────────────┤
│  MessageParser      │               │  BluetoothServer     │
├─────────────────────┤               │  (RFCOMM)            │
│ BluetoothConnection │               └──────────────────────┘
│ Manager             │
└─────────────────────┘
         ↕ RFCOMM/SPP Bluetooth
```

---

## 2. 메시지 형식 정의

### 2.1 공통 규칙

모든 메시지는 반드시 `"type"` 필드를 포함해야 한다.

```json
{ "type": "<메시지타입>", ...추가 필드들... }
```

메시지는 JSON을 한 줄로 직렬화한 뒤 `\n`을 붙여 전송한다.

```
{"type":"chat","text":"안녕하세요"}\n
```

### 2.2 Android → RPi 발신 메시지 (OutgoingMessage)

#### `setting` — 설정값 변경

```json
{
  "type": "setting",
  "key": "<설정 키>",
  "value": "<설정 값>"
}
```

**지원 설정 키 목록** (BT_KEY_MAP 기반):

| 키 | 설명 | 타입 |
|----|------|------|
| `openrouter_api_key` | OpenRouter API 키 | string |
| `whisper_api_key` | Whisper STT API 키 | string |
| `supertone_api_key` | Supertone TTS API 키 | string |
| `llm_model` | LLM 모델명 | string |
| `llm_temperature` | LLM 온도 | float |
| `llm_max_tokens` | LLM 최대 토큰 수 | int |
| `character_name` | 캐릭터 이름 | string |
| `user_nickname` | 사용자 닉네임 | string |
| `supertone_voice_id` | TTS 음성 ID | string |
| `tts_model` | TTS 모델 | string |
| `tts_default_style` | TTS 기본 스타일 | string |
| `tts_speed` | TTS 속도 | float |
| `tts_pitch_shift` | TTS 피치 이동 | int |
| `tts_pitch_variance` | TTS 피치 분산 | float |
| `stt_language` | STT 언어 | string |
| `stt_vad_aggressiveness` | VAD 민감도 | int |
| `stt_silence_threshold_ms` | 침묵 임계값(ms) | int |
| `stt_max_recording_seconds` | 최대 녹음 시간(초) | int |
| `silence_timeout` | 선제대화 침묵 타임아웃 | int |
| `proactive_talk_enabled` | 선제대화 활성화 | bool |
| `proactive_talk_min_delay` | 선제대화 최소 딜레이 | int |
| `proactive_talk_max_delay` | 선제대화 최대 딜레이 | int |
| `context_window_size` | 대화 맥락 윈도우 크기 | int |
| `memory_extraction_interval` | 기억 추출 인터벌 | int |
| `evolution_interval` | 캐릭터 진화 인터벌 | int |

#### `mic_control` — 마이크 ON/OFF

```json
{
  "type": "mic_control",
  "enabled": true
}
```

#### `chat` — 텍스트 채팅 메시지

```json
{
  "type": "chat",
  "text": "오늘 기분이 어때?"
}
```

#### `wifi_config` — Wi-Fi 설정 전송

```json
{
  "type": "wifi_config",
  "ssid": "MyWifi",
  "password": "mypassword123"
}
```

#### `status_request` — 서버 상태 조회

```json
{
  "type": "status_request"
}
```

#### `settings_request` — 전체 설정 조회

```json
{
  "type": "settings_request"
}
```

#### `pong` — Heartbeat 응답 (ping에 대한 응답)

```json
{
  "type": "pong"
}
```

### 2.3 RPi → Android 수신 메시지 (IncomingMessage)

#### `status` — 서버 현재 상태

```json
{
  "type": "status",
  "state": "idle",
  "mic": false,
  "bt": true
}
```

**`state` 가능한 값**:

| 값 | 의미 |
|----|------|
| `idle` | 대기 중 |
| `listening` | 마이크 듣는 중 |
| `processing` | 오디오 처리 중 |
| `thinking` | LLM 응답 생성 중 |
| `speaking` | TTS 재생 중 |
| `error` | 오류 상태 |

#### `chat_response` — LLM 채팅 응답

```json
{
  "type": "chat_response",
  "text": "오늘은 정말 좋은 날씨네요! 기분이 어때요?",
  "emotion": "happy"
}
```

**`emotion` 가능한 값**: `neutral`, `happy`, `sad`, `angry`, `excited` 등 (서버 LLM이 결정)

#### `setting_ack` — 설정 변경 결과 응답

```json
{
  "type": "setting_ack",
  "key": "character_name",
  "success": true,
  "message": ""
}
```

Wi-Fi 설정의 경우 key가 `"wifi_config"`로 전송된다:
```json
{
  "type": "setting_ack",
  "key": "wifi_config",
  "success": true,
  "message": ""
}
```

#### `error` — 오류 알림

```json
{
  "type": "error",
  "code": "LLM_FAILED",
  "message": "오류 상세 메시지"
}
```

**알려진 에러 코드**:
- `LLM_FAILED`: LLM 응답 생성 실패 (`_on_chat` 핸들러의 예외 처리)
- `INIT_TIMEOUT`: 초기화 타임아웃 (15초 내 status 미수신, Android 내부)

#### `settings_response` — 전체 설정 응답

```json
{
  "type": "settings_response",
  "settings": {
    "llm_model": "anthropic/claude-3-haiku",
    "llm_temperature": "0.8",
    "character_name": "소라",
    "user_nickname": "철수",
    "tts_speed": "1.0"
  }
}
```

모든 값은 **문자열(string)** 로 직렬화되어 전송된다 (서버의 `get_settings_for_bt()` 참고).

#### `voice_transcript` — 음성 인식 결과

```json
{
  "type": "voice_transcript",
  "text": "안녕하세요 오늘 날씨가 어때요",
  "source": "user"
}
```

#### `ping` — Heartbeat 요청 (서버 → 앱)

```json
{
  "type": "ping"
}
```

---

## 3. 커맨드 타입 목록

### 3.1 Android → RPi (OutgoingMessage)

| 타입 | 클래스 | 설명 | 재전송 지원 |
|------|--------|------|------------|
| `setting` | `OutgoingMessage.Setting` | 설정값 변경 | O |
| `mic_control` | `OutgoingMessage.MicControl` | 마이크 ON/OFF | O |
| `chat` | `OutgoingMessage.Chat` | 텍스트 채팅 | O |
| `wifi_config` | `OutgoingMessage.WifiConfig` | Wi-Fi 설정 | O |
| `status_request` | `OutgoingMessage.StatusRequest` | 상태 조회 | X |
| `settings_request` | `OutgoingMessage.SettingsRequest` | 전체 설정 조회 | X |
| `pong` | `OutgoingMessage.Pong` | Heartbeat 응답 | X |

**재전송 지원**: 전송 실패 시 `PendingMessageQueue`에 저장되어 재연결 후 자동 재전송됨. `status_request`, `settings_request`, `pong`은 재전송 불필요로 제외.

### 3.2 RPi → Android (IncomingMessage)

| 타입 | 클래스 | 설명 | 처리 흐름 |
|------|--------|------|----------|
| `status` | `IncomingMessage.Status` | 서버 상태 응답 | `_deviceStatus` StateFlow 업데이트 + 초기화 완료 |
| `chat_response` | `IncomingMessage.ChatResponse` | LLM 응답 | `_incomingMessages` SharedFlow emit |
| `setting_ack` | `IncomingMessage.SettingAck` | 설정 ACK | `_settingAcks` SharedFlow emit |
| `error` | `IncomingMessage.Error` | 오류 | `_errors` SharedFlow emit |
| `settings_response` | `IncomingMessage.SettingsResponse` | 전체 설정 | `_settingsResponse` SharedFlow emit |
| `voice_transcript` | `IncomingMessage.VoiceTranscript` | 음성인식 결과 | `_incomingMessages` SharedFlow emit |
| `ping` | `IncomingMessage.Ping` (object) | Heartbeat | `sendPong()` 자동 응답 |

---

## 4. Wi-Fi 관련 기존 프로토콜

### 4.1 현재 구현 상태

현재 구현된 Wi-Fi 관련 프로토콜은 **단방향 설정 전송**만 지원한다.

#### 앱 → 서버: `wifi_config`

```json
{
  "type": "wifi_config",
  "ssid": "MyNetwork",
  "password": "password123"
}
```

- `password`는 빈 문자열 허용 (오픈 네트워크)
- Android의 `IBluetoothRepository.sendWifiConfig(ssid, password)` 호출
- 전송 실패 시 `PendingMessageQueue`에 저장, 재연결 후 재전송

#### 서버 → 앱: `setting_ack` (wifi_config)

```json
{
  "type": "setting_ack",
  "key": "wifi_config",
  "success": true,
  "message": ""
}
```

서버의 `_on_wifi_config` 핸들러 처리 흐름:
```python
async def _on_wifi_config(self, ssid: str, password: str) -> None:
    self._config.update_setting("network", "wifi_ssid", ssid)
    self._config.update_setting("network", "wifi_password", password)
    await self._bt_server.send(
        MessageProtocol.make_setting_ack("wifi_config", True)
    )
```

### 4.2 한계점 (현재 구현)

- **Wi-Fi 스캔 기능 없음**: 주변 네트워크 목록을 앱에서 요청하거나 서버가 응답하는 메커니즘이 없다
- **연결 진행 상황 피드백 없음**: Wi-Fi 연결 시도 중 상태 업데이트를 앱에 전달하지 않는다
- **단순 저장만**: `settings.json`에 SSID/비밀번호를 저장할 뿐, 실제 Wi-Fi 연결 시도를 트리거하지 않는다
- **연결 결과 피드백 없음**: 연결 성공/실패를 앱에 알리는 메시지 타입이 없다

---

## 5. 실시간 피드백 패턴

### 5.1 Heartbeat (ping/pong)

연결 유지 확인을 위한 양방향 Heartbeat 메커니즘.

```
RPi 서버                         Android 앱
    |                                |
    |   <-- ping (30초마다) ------   |
    |                                |
    |   --- pong (즉시 응답) -->     |
    |                                |
    |  miss_count++ (pong 미도착시)  |
    |  3회 미응답 → 연결 끊김 처리  |
    |                                |
```

**서버 설정**:
- `HEARTBEAT_INTERVAL = 30` 초마다 ping 전송
- `HEARTBEAT_MAX_MISS = 3` 회 pong 미수신 시 연결 강제 해제

**앱 처리**:
- `IncomingMessage.Ping` 수신 → `sendPong()` 즉시 호출 (5초 타임아웃)
- Pong 실패 시 로그에 경고 기록

### 5.2 연결 직후 자동 초기화 (Connection Handshake)

연결 수립 직후 서버가 자동으로 `status` 메시지를 전송하고, 앱도 `status_request` + `settings_request`를 전송한다.

```
Android 앱                       RPi 서버
    |                                |
    | --- RFCOMM 연결 --------->     |
    |                                |
    |   <-- status (자동 전송) ---   | ← 계약서 v2.0 3절: 연결 직후 status 자동 전송
    |                                |
    | --- status_request ------>     | ← 앱 측 초기화 (startInitialization)
    |                                |
    | --- settings_request ---->     |
    |                                |
    |   <-- status ------------>     |
    |                                |
    |   <-- settings_response -->    |
    |                                |
    | (15초 타임아웃: 미수신 시 INIT_TIMEOUT 에러 발행)
```

**앱의 초기화 타임아웃**:
- 15초 내 `status` 미수신 시 `INIT_TIMEOUT` 에러 emit
- 재연결 시도 없이 수신 루프는 유지 (Heartbeat로 연결 상태 모니터링 계속)

### 5.3 LLM 응답 스트리밍

현재는 **스트리밍 없이 완성된 응답 전송** 방식이다.

```
Android 앱                       RPi 서버
    |                                |
    | --- chat (텍스트) -------->    |
    |                                |  LLM 전체 응답 생성 대기
    |   <-- chat_response ------     | (완성된 전체 응답 한 번에 전송)
    |                                |
```

실시간 스트리밍 (토큰 단위 전송)은 현재 구현되어 있지 않다.

### 5.4 상태 변화 알림

서버 상태가 변경될 때 자동으로 `status` 메시지를 발송하는 메커니즘은 **구현되어 있지 않다**. 앱이 `status_request`를 명시적으로 보내야 최신 상태를 받을 수 있다.

단, LLM 처리 시작/완료 시 `AppStatus`가 변경되어 내부 `EventBus`에는 이벤트가 발행된다. 하지만 이를 블루투스로 앱에 전달하는 코드는 없다.

---

## 6. 오류 처리 방식

### 6.1 메시지 파싱 오류

**Android 측**:
- `MessageParser.feed()`: JSON 파싱 실패 시 로그(`Log.e`) 기록 후 해당 메시지 무시, 처리 계속
- 알 수 없는 `type` → `IncomingMessage.Unknown` 반환 후 무시 (`Log.w`)
- `type` 필드 없음 → `IllegalArgumentException` throw (호출부에서 catch)

**Python 서버 측**:
- `MessageProtocol.feed()`: `JSONDecodeError` 발생 시 `logger.error` 기록 후 해당 라인 무시
- `MessageHandler.handle()`: 핸들러 예외 발생 시 `logger.error` 기록 후 계속 처리
- 알 수 없는 `type` → `logger.warning` 후 무시

### 6.2 전송 오류

**Android 측**:
- 5초 타임아웃 적용 (`sendSetting`, `sendMicControl`, `sendChat`, `sendWifiConfig`, `sendPong`)
- 실패 시 `PendingMessageQueue`에 저장 (단, `status_request`, `settings_request`, `pong` 제외)
- `PendingMessageQueue` 최대 100개, 초과 시 드롭

**Python 서버 측**:
- `BluetoothServer.send()`: 전송 실패 시 `logger.error` + `_is_connected = False` 처리
- Connection ID 소유권 패턴: 전송 실패가 현재 연결에 해당하는 경우에만 연결 해제

### 6.3 연결 끊김 복구

**Android 측 재연결 정책** (`ReconnectionManager`):
```
지수 백오프:
  1회: 2초 후 재시도
  2회: 4초 후 재시도
  3회: 8초 후 재시도
  4회: 16초 후 재시도
  5회+: 30초 (최대 지연) 후 재시도
  최대 10회 → 초과 시 ConnectionState.ERROR
```

재연결 성공 시:
1. `MessageParser.reset()` — 수신 버퍼 초기화
2. `startReceiveLoop()` — 새 수신 루프 시작
3. `startInitialization()` — status_request + settings_request 재전송
4. `PendingMessageQueue.drainAll()` — 미전송 메시지 순차 재전송 (100ms 간격)

**Python 서버 측 재연결 처리**:
- `BluetoothServer._rfcomm_accept_loop()`: 새 연결이 들어오면 이전 연결 강제 해제 후 새 연결 수락
- Connection ID 증가(monotonic)로 이전 연결의 좀비 루프 자동 무효화
- 소켓 타임아웃 2초 설정으로 `recv()` 블로킹 방지

### 6.4 버퍼 오버플로우 방지

**Python 서버**: 수신 버퍼 1MB 초과 시 연결 강제 종료

```python
if len(buffer) > MAX_BUFFER_SIZE:  # 1MB
    logger.error("수신 버퍼 오버플로우 감지...")
    break
```

**메시지 크기 제한**: 단일 메시지 32KB 초과 시 서버에서 무시

---

## 7. 새로운 Wi-Fi 기능을 위한 프로토콜 설계 제안

현재 `wifi_config`는 단순 저장 기능만 있다. 실제로 RPi의 Wi-Fi를 앱에서 제어하려면 아래 프로토콜이 필요하다.

### 7.1 Wi-Fi 스캔 요청/응답

#### 앱 → 서버: `wifi_scan_request`

```json
{
  "type": "wifi_scan_request"
}
```

#### 서버 → 앱: `wifi_scan_result`

```json
{
  "type": "wifi_scan_result",
  "networks": [
    {
      "ssid": "HomeNetwork",
      "signal": -45,
      "security": "WPA2",
      "connected": false
    },
    {
      "ssid": "OfficeWifi",
      "signal": -72,
      "security": "WPA2",
      "connected": true
    }
  ]
}
```

필드 설명:
- `signal`: dBm 단위 신호 강도 (낮을수록 강함, 예: -45 > -72)
- `security`: `"open"`, `"WPA2"`, `"WPA3"` 등
- `connected`: 현재 연결된 네트워크 여부

### 7.2 Wi-Fi 연결 요청/응답

#### 앱 → 서버: `wifi_connect_request`

```json
{
  "type": "wifi_connect_request",
  "ssid": "HomeNetwork",
  "password": "mypassword"
}
```

- `password`는 오픈 네트워크의 경우 빈 문자열 또는 생략

#### 서버 → 앱: `wifi_connect_ack` (즉시 응답 — 연결 시작 확인)

```json
{
  "type": "wifi_connect_ack",
  "ssid": "HomeNetwork",
  "accepted": true
}
```

### 7.3 실시간 연결 진행 상황 피드백

#### 서버 → 앱: `wifi_status`

```json
{
  "type": "wifi_status",
  "ssid": "HomeNetwork",
  "phase": "connecting",
  "message": "WPA2 인증 중..."
}
```

**`phase` 가능한 값**:

| 값 | 설명 |
|----|------|
| `scanning` | Wi-Fi 스캔 중 |
| `connecting` | 연결 시도 중 |
| `authenticating` | 인증 진행 중 |
| `obtaining_ip` | IP 주소 획득 중 |
| `connected` | 연결 완료 |
| `failed` | 연결 실패 |
| `disconnected` | 연결 해제됨 |

### 7.4 연결 완료/실패 알림

#### 서버 → 앱: 연결 완료

```json
{
  "type": "wifi_status",
  "ssid": "HomeNetwork",
  "phase": "connected",
  "ip": "192.168.1.42",
  "message": "Wi-Fi 연결 성공"
}
```

#### 서버 → 앱: 연결 실패

```json
{
  "type": "wifi_status",
  "ssid": "HomeNetwork",
  "phase": "failed",
  "error_code": "WRONG_PASSWORD",
  "message": "비밀번호가 올바르지 않습니다"
}
```

**`error_code` 제안 목록**:

| 코드 | 설명 |
|------|------|
| `WRONG_PASSWORD` | 비밀번호 오류 |
| `SSID_NOT_FOUND` | SSID를 찾을 수 없음 |
| `TIMEOUT` | 연결 타임아웃 |
| `DHCP_FAILED` | IP 획득 실패 |
| `UNKNOWN` | 알 수 없는 오류 |

### 7.5 전체 Wi-Fi 제어 흐름

```
Android 앱                            RPi 서버
    |                                     |
    | --- wifi_scan_request ---------->   |  (1) 스캔 요청
    |                                     |  스캔 실행 (nmcli, iwlist 등)
    |   <-- wifi_scan_result ----------   |  (2) 스캔 결과 (네트워크 목록)
    |                                     |
    | --- wifi_connect_request ------->   |  (3) 연결 요청 (SSID + 비밀번호)
    |                                     |
    |   <-- wifi_connect_ack -----------  |  (4) 연결 시작 확인
    |                                     |
    |   <-- wifi_status (connecting) --   |  (5) 진행 상황 피드백
    |   <-- wifi_status (authenticating)  |
    |   <-- wifi_status (obtaining_ip)    |
    |                                     |
    |   <-- wifi_status (connected) ---   |  (6) 연결 완료 (IP 포함)
    |  또는                               |
    |   <-- wifi_status (failed) ------   |  (6') 연결 실패 (에러코드 포함)
    |                                     |
```

### 7.6 기존 코드와의 통합 방법

**Python 서버 측**:
1. `MessageType` 클래스에 새 상수 추가:
   ```python
   WIFI_SCAN_REQUEST = "wifi_scan_request"
   WIFI_CONNECT_REQUEST = "wifi_connect_request"
   WIFI_CONNECT_ACK = "wifi_connect_ack"
   WIFI_STATUS = "wifi_status"
   WIFI_SCAN_RESULT = "wifi_scan_result"
   ```
2. `MessageHandler`에 `on_wifi_scan_request`, `on_wifi_connect_request` 콜백 추가
3. `MessageProtocol`에 새 `make_*` 정적 메서드 추가
4. `ConversationOrchestrator`에 `_on_wifi_scan_request()`, `_on_wifi_connect_request()` 핸들러 구현

**Android 앱 측**:
1. `OutgoingMessage`에 `WifiScanRequest`, `WifiConnectRequest` 서브클래스 추가
2. `IncomingMessage`에 `WifiScanResult`, `WifiConnectAck`, `WifiStatus` 서브클래스 추가
3. `MessageProtocol`의 `serialize()`, `deserialize()`에 새 타입 처리 추가
4. `IBluetoothRepository`에 `sendWifiScanRequest()`, `sendWifiConnectRequest()` 메서드 추가
5. `BluetoothRepository`에 `_wifiScanResult`, `_wifiStatus` Flow 추가

---

## 부록: 메시지 타입 총 목록

### Android → RPi

| 타입 | 설명 |
|------|------|
| `setting` | 설정값 변경 |
| `mic_control` | 마이크 ON/OFF |
| `chat` | 텍스트 채팅 |
| `wifi_config` | Wi-Fi 설정 저장 (기존) |
| `status_request` | 상태 조회 |
| `settings_request` | 전체 설정 조회 |
| `pong` | Heartbeat 응답 |

### RPi → Android

| 타입 | 설명 |
|------|------|
| `status` | 서버 상태 응답 |
| `chat_response` | LLM 채팅 응답 |
| `setting_ack` | 설정 변경 ACK |
| `error` | 오류 알림 |
| `settings_response` | 전체 설정 응답 |
| `voice_transcript` | 음성인식 결과 |
| `ping` | Heartbeat 요청 |
