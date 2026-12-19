# 공유 인터페이스 계약서 (Shared Interface Contract)

> **목적**: RPi 메인 프로그램 팀과 Android 앱 팀이 **독립적으로 병렬 개발**할 수 있도록, 양 팀 간의 유일한 의존성인 블루투스 통신 프로토콜을 정의한다.
>
> 이 문서는 양 팀 모두의 "진실의 원천(Single Source of Truth)"이다.
> 이 문서에 정의된 메시지 형식/타입을 양 팀이 그대로 구현한다.

---

## 1. 통신 프로토콜

- **Bluetooth Classic** (BLE 아님)
- **RFCOMM/SPP** (Serial Port Profile)
- **SPP UUID**: `00001101-0000-1000-8000-00805F9B34FB`
- **메시지 포맷**: JSON 문자열 + `\n` (줄바꿈) 구분자
- **인코딩**: UTF-8
- **최대 메시지 크기**: 32KB (32768 bytes)

---

## 2. 메시지 스키마

### 2.1 공통 구조

모든 메시지는 반드시 `type` 필드를 포함한다:

```json
{"type": "<message_type>", ...추가 필드}
```

### 2.2 Android -> RPi 메시지

#### 2.2.1 설정 변경
```json
{
  "type": "setting",
  "key": "<설정 키>",
  "value": "<설정 값>"
}
```

**허용되는 key 목록** (24개, `config.py:BT_KEY_MAP` 기반):

| key | value 타입 | section.key | 설명 |
|-----|-----------|-------------|------|
| `openrouter_api_key` | string | api_keys.openrouter | OpenRouter API 키 |
| `whisper_api_key` | string | api_keys.whisper | Whisper API 키 |
| `supertone_api_key` | string | api_keys.supertone | Supertone API 키 |
| `supertone_voice_id` | string | tts.voice_id | TTS 음성 ID |
| `llm_model` | string | llm.model | LLM 모델명 |
| `llm_temperature` | float | llm.temperature | LLM 창의성 (0~1) |
| `llm_max_tokens` | int | llm.max_tokens | LLM 최대 토큰 |
| `character_name` | string | character.name | 캐릭터 이름 |
| `user_nickname` | string | character.user_nickname | 사용자 닉네임 |
| `tts_model` | string | tts.model | TTS 모델명 |
| `tts_default_style` | string | tts.default_style | TTS 기본 스타일 |
| `tts_speed` | float | tts.speed | TTS 속도 (0.5~2.0) |
| `tts_pitch_shift` | int | tts.pitch_shift | TTS 음높이 (-12~+12) |
| `tts_pitch_variance` | float | tts.pitch_variance | TTS 음정 변화폭 |
| `stt_language` | string | stt.language | STT 언어 |
| `stt_vad_aggressiveness` | int | stt.vad_aggressiveness | VAD 민감도 (0~3) |
| `stt_silence_threshold_ms` | int | stt.silence_threshold_ms | 무음 판단 (ms) |
| `stt_max_recording_seconds` | int | stt.max_recording_seconds | 최대 녹음 (초) |
| `silence_timeout` | int | conversation.silence_timeout_seconds | 침묵 타임아웃 (초) |
| `proactive_talk_enabled` | bool | conversation.proactive_talk_enabled | 선제 대화 ON/OFF |
| `proactive_talk_min_delay` | int | conversation.proactive_talk_min_delay | 선제 대화 최소 지연 |
| `proactive_talk_max_delay` | int | conversation.proactive_talk_max_delay | 선제 대화 최대 지연 |
| `context_window_size` | int | conversation.context_window_size | 단기 기억 크기 |
| `memory_extraction_interval` | int | conversation.memory_extraction_interval | 기억 추출 주기 |
| `evolution_interval` | int | conversation.evolution_interval | 캐릭터 진화 주기 |

> **참고**: `value`는 JSON에서 항상 문자열로 전송된다. RPi 서버가 `BT_KEY_MAP`의 타입 정보에 따라 적절히 변환한다.

#### 2.2.2 마이크 ON/OFF 제어
```json
{
  "type": "mic_control",
  "enabled": true
}
```
- `enabled`: boolean (true = ON, false = OFF)

#### 2.2.3 텍스트 채팅 메시지
```json
{
  "type": "chat",
  "text": "안녕!"
}
```
- `text`: string, 사용자가 입력한 텍스트

#### 2.2.4 Wi-Fi 설정
```json
{
  "type": "wifi_config",
  "ssid": "MyWiFi",
  "password": "xxx"
}
```
- Wi-Fi 설정은 반드시 `wifi_config` 타입으로만 전송한다.
- 개별 `setting` 메시지(`key: "wifi_ssid"` 등)로 전송하지 않는다.

#### 2.2.5 상태 요청
```json
{
  "type": "status_request"
}
```
- RPi의 현재 상태를 요청 (연결 직후 동기화 용도)

#### 2.2.6 설정 전체 요청
```json
{
  "type": "settings_request"
}
```
- 현재 저장된 설정값 전체를 요청 (앱 초기 로딩 시 사용)

#### 2.2.7 Heartbeat 응답
```json
{
  "type": "pong"
}
```
- RPi의 `ping`에 대한 응답 (7절 참조)

### 2.3 RPi -> Android 메시지

#### 2.3.1 상태 업데이트
```json
{
  "type": "status",
  "state": "idle",
  "mic": true,
  "bt": true
}
```

**state 값**:
| state | 설명 |
|-------|------|
| `idle` | 대기 중 |
| `listening` | 마이크로 듣는 중 |
| `processing` | STT 변환 중 |
| `thinking` | LLM 응답 생성 중 |
| `speaking` | TTS 재생 중 |
| `error` | 오류 상태 |

#### 2.3.2 채팅 응답
```json
{
  "type": "chat_response",
  "text": "안녕! 반가워~",
  "emotion": "happy"
}
```

**emotion 값**: `"neutral"` | `"happy"` | `"sad"` | `"angry"` | `"surprised"` | `"worried"`

#### 2.3.3 설정 변경 확인 (ACK)
```json
{
  "type": "setting_ack",
  "key": "llm_model",
  "success": true,
  "message": ""
}
```
- `success`: boolean
- `message`: 실패 시 사유 (성공 시 빈 문자열)

#### 2.3.4 오류 알림
```json
{
  "type": "error",
  "code": "API_KEY_INVALID",
  "message": "OpenRouter API 키가 유효하지 않습니다"
}
```

**error code 목록**:
| code | 설명 |
|------|------|
| `API_KEY_INVALID` | API 키 무효 |
| `NETWORK_ERROR` | 인터넷 연결 끊김 |
| `STT_FAILED` | STT 변환 실패 |
| `TTS_FAILED` | TTS 변환 실패 |
| `LLM_FAILED` | LLM 응답 실패 |
| `AUDIO_DEVICE_ERROR` | 오디오 장치 오류 |
| `UNKNOWN_ERROR` | 알 수 없는 오류 |

#### 2.3.5 설정값 전체 응답
```json
{
  "type": "settings_response",
  "settings": {
    "openrouter_api_key": "sk-or-xxx",
    "whisper_api_key": "sk-xxx",
    "supertone_api_key": "xxx",
    "supertone_voice_id": "voice_xxx",
    "llm_model": "anthropic/claude-3-haiku",
    "llm_temperature": "0.7",
    "llm_max_tokens": "1024",
    "character_name": "미유",
    "user_nickname": "철수",
    "tts_model": "supertone",
    "tts_default_style": "normal",
    "tts_speed": "1.0",
    "tts_pitch_shift": "0",
    "tts_pitch_variance": "0.0",
    "stt_language": "ko",
    "stt_vad_aggressiveness": "2",
    "stt_silence_threshold_ms": "700",
    "stt_max_recording_seconds": "30",
    "silence_timeout": "60",
    "proactive_talk_enabled": "true",
    "proactive_talk_min_delay": "30",
    "proactive_talk_max_delay": "120",
    "context_window_size": "20",
    "memory_extraction_interval": "10",
    "evolution_interval": "50"
  }
}
```

#### 2.3.6 음성 대화 텍스트 중계 (사용자 발화)
```json
{
  "type": "voice_transcript",
  "text": "오늘 날씨 좋다",
  "source": "user"
}
```
- 음성 대화 시 STT 결과를 앱 채팅 화면에도 표시하기 위해 전송

#### 2.3.7 Heartbeat 요청
```json
{
  "type": "ping"
}
```
- RPi가 30초마다 전송하는 연결 유지 확인 메시지 (7절 참조)

---

## 3. 연결 흐름

```
1. Android 앱에서 RPi 블루투스 장치 검색/선택
2. RFCOMM 연결 수립
3. RPi -> Android: {"type": "status", "state": "idle", "mic": false, "bt": true}  (자동 전송)
4. Android -> RPi: {"type": "settings_request"}
5. RPi -> Android: {"type": "settings_response", "settings": {...}}  (24개 키 전체)
6. 이후 양방향 메시지 교환 시작
```

---

## 4. 연결 끊김 처리

- **RPi 측**: 블루투스 끊어져도 마지막 설정으로 독립 동작 유지. 재연결 시 현재 상태 자동 전송.
- **Android 측**: 연결 끊김 감지 시 UI에 "연결 끊김" 표시. 주기적 재연결 시도 (5초 간격).

---

## 5. 테스트 Mock 가이드

### RPi 팀: Android 없이 블루투스 테스트
```python
# 블루투스 대신 TCP 소켓으로 mock
# tests/mocks/mock_bt_client.py
import socket
import json

def send_message(sock, msg: dict):
    data = json.dumps(msg, ensure_ascii=False) + "\n"
    sock.send(data.encode("utf-8"))

def receive_message(sock) -> dict:
    data = sock.recv(32768).decode("utf-8")
    return json.loads(data.strip())
```

### Android 팀: RPi 없이 블루투스 테스트
```kotlin
// 블루투스 대신 TCP 소켓으로 mock
// MockBluetoothServer.kt
class MockBluetoothServer(private val port: Int = 9999) {
    fun start() {
        val serverSocket = ServerSocket(port)
        val client = serverSocket.accept()
        // JSON 메시지 교환 mock
    }
}
```

---

## 6. 버전 관리

- 이 문서의 버전: **v2.0**
- 메시지 스키마 변경 시 양 팀 동시 합의 필요
- 새 필드 추가는 허용, 기존 필드 삭제/변경은 양 팀 합의 후 버전 업데이트 필수

---

## 7. Heartbeat (연결 유지 확인)

RPi가 30초마다 ping을 전송하고, Android는 pong으로 응답한다.
3회 연속 미응답 시 RPi가 연결 끊김으로 판단한다.

### RPi -> Android
```json
{"type": "ping"}
```

### Android -> RPi
```json
{"type": "pong"}
```
