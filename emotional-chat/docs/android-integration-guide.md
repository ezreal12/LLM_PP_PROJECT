# 안드로이드 앱 연동 가이드

감성형 캐릭터 채팅 서비스 라즈베리파이 서버와 연동하는 안드로이드 앱 개발을 위한 종합 문서입니다.

---

## 목차

1. [시스템 개요](#1-시스템-개요)
2. [블루투스 연결](#2-블루투스-연결)
3. [메시지 프로토콜 규격](#3-메시지-프로토콜-규격)
4. [메시지 타입별 상세 명세](#4-메시지-타입별-상세-명세)
5. [Heartbeat (연결 유지)](#5-heartbeat-연결-유지)
6. [설정 제어](#6-설정-제어)
7. [감정(Emotion) 시스템](#7-감정emotion-시스템)
8. [캐릭터 진화 시스템](#8-캐릭터-진화-시스템)
9. [에러 처리](#9-에러-처리)
10. [재연결 로직](#10-재연결-로직)
11. [앱 UI 권장 구조](#11-앱-ui-권장-구조)
12. [Android 코드 예제](#12-android-코드-예제)
13. [FAQ 및 트러블슈팅](#13-faq-및-트러블슈팅)

---

## 1. 시스템 개요

### 1.1 아키텍처

```
┌─────────────────────┐         ┌──────────────────────────────┐
│   Android App       │         │   Raspberry Pi 4 (서버)      │
│                     │         │                              │
│  ┌───────────────┐  │  BT     │  ┌────────────────────────┐  │
│  │ BluetoothChat │◄─┼─RFCOMM─┼─►│ BluetoothServer        │  │
│  │ Service       │  │  SPP    │  │  (RFCOMM)              │  │
│  └───────┬───────┘  │         │  └──────────┬─────────────┘  │
│          │          │         │             │                │
│  ┌───────▼───────┐  │         │  ┌──────────▼─────────────┐  │
│  │ MessageParser │  │         │  │ MessageHandler          │  │
│  │ (JSON+\n)     │  │         │  │  (타입별 라우팅)        │  │
│  └───────┬───────┘  │         │  └──────────┬─────────────┘  │
│          │          │         │             │                │
│  ┌───────▼───────┐  │         │  ┌──────────▼─────────────┐  │
│  │ ChatActivity  │  │         │  │ ConversationOrchestrator│  │
│  │ SettingsUI    │  │         │  │  ├ LLMEngine            │  │
│  │ StatusUI      │  │         │  │  ├ ShortTermMemory      │  │
│  └───────────────┘  │         │  │  ├ LongTermMemory       │  │
│                     │         │  │  ├ CharacterManager     │  │
│                     │         │  │  └ ProactiveEngine      │  │
│                     │         │  └────────────────────────┘  │
└─────────────────────┘         └──────────────────────────────┘
```

### 1.2 통신 방식

| 항목 | 값 |
|------|-----|
| **프로토콜** | Bluetooth Classic RFCOMM (SPP) |
| **프로파일** | Serial Port Profile (SPP) |
| **UUID** | `00001101-0000-1000-8000-00805F9B34FB` |
| **인코딩** | UTF-8 |
| **메시지 형식** | JSON 객체 + `\n` (줄바꿈 구분자) |
| **최대 메시지 크기** | 4,096 bytes (4KB) |
| **서버 장치 이름** | `EmotionalChat` (설정 변경 가능) |
| **통신 방향** | 양방향 (Full-duplex) |

### 1.3 서버 기능 요약

- **AI 감성 대화**: OpenRouter LLM을 통한 감정 포함 응답
- **캐릭터 진화**: 대화 누적에 따라 캐릭터 성격이 점진적 변화
- **장기 기억**: 사용자 정보를 영구 저장하여 맥락 유지
- **선제 대화**: 일정 시간 침묵 시 캐릭터가 먼저 말을 건다
- **Heartbeat**: 30초 간격 ping/pong으로 연결 상태 모니터링
- **앱 설정 제어**: 블루투스를 통해 25개 설정을 실시간 변경

---

## 2. 블루투스 연결

### 2.1 연결 절차

```
┌──────────┐                          ┌──────────┐
│ Android  │                          │   RPi    │
│   App    │                          │  서버    │
└────┬─────┘                          └────┬─────┘
     │                                     │
     │  1. 블루투스 장치 검색               │
     │ ──────────────────────────────────►  │  "EmotionalChat" 발견
     │                                     │
     │  2. 페어링 요청                      │
     │ ──────────────────────────────────►  │  auto_accept: true
     │  ◄──────────────────────────────────│  페어링 수락
     │                                     │
     │  3. RFCOMM SPP 연결                  │
     │ ──────────────────────────────────►  │  UUID: 00001101-...
     │  ◄──────────────────────────────────│  연결 수립
     │                                     │
     │  4. 서버가 Heartbeat 시작            │
     │  ◄──────── {"type":"ping"}\n ───────│  30초마다
     │ ────────── {"type":"pong"}\n ───────►│  즉시 응답
     │                                     │
     │  5. 양방향 메시지 교환 시작          │
     │ ◄──────────────────────────────────►│
     │                                     │
```

### 2.2 Android Bluetooth 연결 코드 (핵심)

```kotlin
// 1. BluetoothAdapter 획득
val bluetoothAdapter = BluetoothAdapter.getDefaultAdapter()

// 2. 페어링된 기기에서 "EmotionalChat" 찾기
val device = bluetoothAdapter.bondedDevices.find {
    it.name == "EmotionalChat"
}

// 3. SPP UUID로 RFCOMM 소켓 생성
val SPP_UUID = UUID.fromString("00001101-0000-1000-8000-00805F9B34FB")
val socket = device?.createRfcommSocketToServiceRecord(SPP_UUID)

// 4. 연결
socket?.connect()

// 5. 입출력 스트림 획득
val inputStream = socket?.inputStream
val outputStream = socket?.outputStream
```

### 2.3 필수 Android 권한

```xml
<!-- AndroidManifest.xml -->
<uses-permission android:name="android.permission.BLUETOOTH" />
<uses-permission android:name="android.permission.BLUETOOTH_ADMIN" />
<uses-permission android:name="android.permission.BLUETOOTH_CONNECT" />
<uses-permission android:name="android.permission.BLUETOOTH_SCAN" />
<uses-permission android:name="android.permission.ACCESS_FINE_LOCATION" />

<!-- Android 12+ (API 31+) 에서는 아래 추가 -->
<uses-permission android:name="android.permission.BLUETOOTH_ADVERTISE" />
```

### 2.4 페어링

- 서버는 `auto_accept: true` 설정으로 페어링 요청을 자동 수락합니다.
- 최초 연결 시 사용자에게 페어링 확인 다이얼로그가 표시됩니다.
- 한번 페어링하면 이후 재연결 시 페어링 과정이 생략됩니다.

---

## 3. 메시지 프로토콜 규격

### 3.1 메시지 포맷

모든 메시지는 **JSON 객체 + 줄바꿈(`\n`)** 형식입니다.

```
{"type":"chat","text":"안녕하세요"}\n
```

- 모든 메시지에는 반드시 `"type"` 필드가 있어야 합니다.
- `type`이 없는 메시지는 서버에서 무시합니다.
- 메시지 인코딩은 **UTF-8**입니다.
- 메시지 최대 크기는 **4,096 bytes (4KB)**입니다. 초과 시 서버에서 에러가 발생합니다.

### 3.2 스트림 처리 (중요)

RFCOMM은 TCP와 유사한 스트림 기반이므로, 하나의 `read()` 호출에서 여러 메시지가 함께 오거나 메시지가 잘려서 올 수 있습니다.

**필수 구현 사항:**
1. 수신 데이터를 버퍼에 누적합니다.
2. 버퍼에서 `\n`을 찾아 완성된 메시지를 분리합니다.
3. 각 완성된 줄을 JSON으로 파싱합니다.
4. 아직 `\n`이 없는 나머지 데이터는 버퍼에 보관합니다.

```kotlin
// Android 버퍼 처리 예제
class MessageParser {
    private val buffer = StringBuilder()

    fun feed(data: String): List<JSONObject> {
        buffer.append(data)
        val messages = mutableListOf<JSONObject>()

        while (true) {
            val idx = buffer.indexOf('\n')
            if (idx < 0) break

            val line = buffer.substring(0, idx).trim()
            buffer.delete(0, idx + 1)

            if (line.isNotEmpty()) {
                try {
                    messages.add(JSONObject(line))
                } catch (e: JSONException) {
                    Log.w("MessageParser", "JSON 파싱 실패: $line")
                }
            }
        }
        return messages
    }

    fun reset() { buffer.clear() }
}
```

### 3.3 메시지 방향 요약

| 방향 | 메시지 타입 | 설명 |
|------|-----------|------|
| **앱 → 서버** | `chat` | 텍스트 채팅 전송 |
| **앱 → 서버** | `setting` | 설정 변경 요청 |
| **앱 → 서버** | `settings_request` | 전체 설정 조회 |
| **앱 → 서버** | `status_request` | 현재 상태 조회 |
| **앱 → 서버** | `mic_control` | 마이크 on/off |
| **앱 → 서버** | `wifi_config` | Wi-Fi 설정 변경 |
| **앱 → 서버** | `pong` | heartbeat 응답 |
| **서버 → 앱** | `chat_response` | AI 응답 (감정 포함) |
| **서버 → 앱** | `setting_ack` | 설정 변경 결과 |
| **서버 → 앱** | `settings_response` | 전체 설정 응답 |
| **서버 → 앱** | `status` | 현재 상태 응답 |
| **서버 → 앱** | `error` | 에러 알림 |
| **서버 → 앱** | `voice_transcript` | 음성 인식 결과 (미래 기능) |
| **서버 → 앱** | `ping` | heartbeat 요청 |

---

## 4. 메시지 타입별 상세 명세

### 4.1 `chat` — 텍스트 채팅 전송 (앱 → 서버)

사용자의 텍스트 메시지를 서버에 전송합니다.

```json
{
  "type": "chat",
  "text": "안녕! 나는 홍길동이야, 20살이야."
}
```

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `type` | string | O | `"chat"` 고정 |
| `text` | string | O | 사용자 입력 텍스트 (빈 문자열 불가) |

**주의:**
- `text`가 비어있으면 서버에서 무시합니다.
- 서버는 AI 응답을 처리한 후 `chat_response`를 반환합니다.
- 응답 시간은 LLM API 호출에 따라 1~10초 소요될 수 있습니다.

---

### 4.2 `chat_response` — AI 응답 (서버 → 앱)

AI가 생성한 응답과 감정 정보입니다.

```json
{
  "type": "chat_response",
  "text": "안녕 홍길동아! 만나서 반가워~ 20살이면 청춘이네!",
  "emotion": "happy"
}
```

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `type` | string | O | `"chat_response"` 고정 |
| `text` | string | O | AI 응답 텍스트 |
| `emotion` | string | O | 감정 상태 (6종, 아래 참조) |

**emotion 값 (6종):**

| emotion | 설명 | 권장 UI 표현 |
|---------|------|-------------|
| `neutral` | 보통 | 기본 표정, 파란색 계열 |
| `happy` | 기쁨 | 웃는 표정, 노란색/주황색 |
| `sad` | 슬픔 | 슬픈 표정, 파란색/보라색 |
| `angry` | 화남 | 화난 표정, 빨간색 |
| `surprised` | 놀람 | 놀란 표정, 연두색/하늘색 |
| `worried` | 걱정 | 걱정 표정, 회색/보라색 |

**이 메시지는 두 가지 상황에서 수신됩니다:**
1. `chat` 메시지에 대한 응답
2. 서버의 선제 대화 (사용자 입력 없이 서버가 먼저 보냄)

---

### 4.3 `setting` — 설정 변경 요청 (앱 → 서버)

서비스의 설정 값을 변경합니다.

```json
{
  "type": "setting",
  "key": "character_name",
  "value": "루나"
}
```

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `type` | string | O | `"setting"` 고정 |
| `key` | string | O | 설정 키 (아래 25개 키 목록 참조) |
| `value` | string | O | 설정 값 (문자열로 전송, 서버에서 타입 변환) |

**중요:** 모든 `value`는 **문자열로 전송**합니다. 서버가 키에 맞는 타입으로 자동 변환합니다.

```json
// 숫자 설정도 문자열로 전송
{"type": "setting", "key": "llm_temperature", "value": "0.9"}
{"type": "setting", "key": "llm_max_tokens", "value": "800"}

// 불리언 설정도 문자열로 전송
{"type": "setting", "key": "proactive_talk_enabled", "value": "true"}
```

---

### 4.4 `setting_ack` — 설정 변경 결과 (서버 → 앱)

설정 변경 요청에 대한 결과입니다.

```json
{
  "type": "setting_ack",
  "key": "character_name",
  "success": true,
  "message": ""
}
```

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `type` | string | O | `"setting_ack"` 고정 |
| `key` | string | O | 변경 요청한 설정 키 |
| `success` | boolean | O | 성공 여부 |
| `message` | string | O | 실패 시 에러 메시지 (성공 시 빈 문자열) |

**실패 원인:**
- 존재하지 않는 `key`
- 타입 변환 실패 (예: 숫자 키에 문자열 값)

---

### 4.5 `settings_request` — 전체 설정 조회 (앱 → 서버)

현재 설정된 모든 설정값을 조회합니다.

```json
{
  "type": "settings_request"
}
```

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `type` | string | O | `"settings_request"` 고정 |

---

### 4.6 `settings_response` — 전체 설정 응답 (서버 → 앱)

현재 모든 설정값을 반환합니다.

```json
{
  "type": "settings_response",
  "settings": {
    "openrouter_api_key": "sk-or-v1-...",
    "llm_model": "google/gemini-2.5-flash-lite",
    "llm_temperature": "0.8",
    "llm_max_tokens": "500",
    "character_name": "미유",
    "user_nickname": "사용자",
    "tts_speed": "1.0",
    "tts_pitch_shift": "0",
    "tts_pitch_variance": "1.0",
    "tts_model": "sona_speech_2",
    "tts_default_style": "neutral",
    "supertone_voice_id": "",
    "stt_language": "ko",
    "stt_vad_aggressiveness": "2",
    "stt_silence_threshold_ms": "800",
    "stt_max_recording_seconds": "30",
    "silence_timeout": "60",
    "proactive_talk_enabled": "",
    "proactive_talk_min_delay": "30",
    "proactive_talk_max_delay": "120",
    "context_window_size": "20",
    "memory_extraction_interval": "5",
    "evolution_interval": "10",
    "whisper_api_key": "",
    "supertone_api_key": ""
  }
}
```

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `type` | string | O | `"settings_response"` 고정 |
| `settings` | object | O | key-value 쌍 (모든 값은 문자열) |

**참고:** 응답의 모든 값은 문자열입니다. 앱에서 UI에 표시할 때 적절한 타입으로 변환하세요.

---

### 4.7 `status_request` — 상태 조회 (앱 → 서버)

서버의 현재 상태를 조회합니다.

```json
{
  "type": "status_request"
}
```

---

### 4.8 `status` — 상태 응답 (서버 → 앱)

서버의 현재 상태 정보입니다.

```json
{
  "type": "status",
  "state": "idle",
  "mic": false,
  "bt": true
}
```

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `type` | string | O | `"status"` 고정 |
| `state` | string | O | 서버 상태 (아래 참조) |
| `mic` | boolean | O | 마이크 활성화 여부 |
| `bt` | boolean | O | 블루투스 연결 상태 |

**state 값:**

| state | 설명 | 앱 권장 동작 |
|-------|------|-------------|
| `idle` | 대기 중 | 채팅 입력 가능 |
| `listening` | 음성 인식 중 | 마이크 아이콘 활성화 |
| `processing` | 음성 처리 중 | 로딩 표시 |
| `thinking` | AI 응답 생성 중 | 로딩/타이핑 애니메이션 |
| `speaking` | TTS 재생 중 | 스피커 아이콘 활성화 |
| `error` | 에러 상태 | 에러 알림 표시 |

---

### 4.9 `mic_control` — 마이크 제어 (앱 → 서버)

라즈베리파이의 마이크(음성 인식)를 on/off 합니다.

```json
{
  "type": "mic_control",
  "enabled": true
}
```

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `type` | string | O | `"mic_control"` 고정 |
| `enabled` | boolean | O | `true`: 마이크 켜기, `false`: 끄기 |

**참고:** 현재 버전에서는 USB 마이크가 연결되지 않아 상태만 변경됩니다. 향후 음성 채팅 기능 구현 시 실제 동작합니다.

---

### 4.10 `wifi_config` — Wi-Fi 설정 (앱 → 서버)

라즈베리파이의 Wi-Fi 연결을 설정합니다.

```json
{
  "type": "wifi_config",
  "ssid": "MyHomeWiFi",
  "password": "wifi_password_123"
}
```

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `type` | string | O | `"wifi_config"` 고정 |
| `ssid` | string | O | Wi-Fi SSID (빈 문자열 불가) |
| `password` | string | X | Wi-Fi 비밀번호 (없으면 빈 문자열) |

**응답:** `setting_ack` (key: `"wifi_config"`)

---

### 4.11 `ping` / `pong` — Heartbeat (양방향)

연결 상태 모니터링용 메시지입니다. (상세는 섹션 5 참조)

```json
// 서버 → 앱 (30초마다)
{"type": "ping"}

// 앱 → 서버 (ping 수신 즉시)
{"type": "pong"}
```

---

### 4.12 `error` — 에러 알림 (서버 → 앱)

서버에서 오류가 발생했을 때 전송됩니다.

```json
{
  "type": "error",
  "code": "CHAT_ERROR",
  "message": "LLM API 호출 실패: rate limit exceeded"
}
```

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `type` | string | O | `"error"` 고정 |
| `code` | string | O | 에러 코드 |
| `message` | string | O | 사람이 읽을 수 있는 에러 메시지 |

**에러 코드 목록:**

| 코드 | 설명 |
|------|------|
| `CHAT_ERROR` | 채팅 처리 중 오류 (LLM 호출 실패 등) |

---

### 4.13 `voice_transcript` — 음성 인식 결과 (서버 → 앱)

서버에서 음성 인식한 결과를 앱에 전송합니다. (미래 기능)

```json
{
  "type": "voice_transcript",
  "text": "오늘 날씨 어때?",
  "source": "user"
}
```

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `type` | string | O | `"voice_transcript"` 고정 |
| `text` | string | O | 인식된 텍스트 |
| `source` | string | O | `"user"` 고정 |

---

## 5. Heartbeat (연결 유지)

### 5.1 동작 방식

```
┌──────────┐                    ┌──────────┐
│ Android  │                    │   RPi    │
│   App    │                    │  서버    │
└────┬─────┘                    └────┬─────┘
     │                               │
     │   ◄── {"type":"ping"}\n ───── │  t=0s (연결 직후)
     │   ──── {"type":"pong"}\n ──►  │  즉시 응답 → miss=0
     │                               │
     │          (30초 경과)           │
     │                               │
     │   ◄── {"type":"ping"}\n ───── │  t=30s
     │   ──── {"type":"pong"}\n ──►  │  즉시 응답 → miss=0
     │                               │
     │          (30초 경과)           │
     │                               │
     │   ◄── {"type":"ping"}\n ───── │  t=60s
     │   (pong 미응답)               │  miss=1
     │                               │
     │          (30초 경과)           │
     │                               │
     │   ◄── {"type":"ping"}\n ───── │  t=90s
     │   (pong 미응답)               │  miss=2
     │                               │
     │          (30초 경과)           │
     │                               │
     │   ◄── {"type":"ping"}\n ───── │  t=120s
     │   (pong 미응답)               │  miss=3 → 연결 끊김!
     │                               │
     │   ✗ 서버가 연결 강제 해제     │
     │                               │
```

### 5.2 파라미터

| 파라미터 | 값 | 설명 |
|---------|-----|------|
| `HEARTBEAT_INTERVAL` | 30초 | ping 전송 간격 |
| `HEARTBEAT_MAX_MISS` | 3회 | 최대 미응답 허용 횟수 |
| **타임아웃** | **90초** | 3회 × 30초 = 90초 미응답 시 연결 끊김 |

### 5.3 앱 필수 구현 사항

```kotlin
// ping 수신 시 즉시 pong 응답
fun onMessageReceived(msg: JSONObject) {
    when (msg.getString("type")) {
        "ping" -> {
            // 반드시 즉시 응답!
            sendMessage(JSONObject().apply {
                put("type", "pong")
            })
        }
        // ... 다른 메시지 처리
    }
}
```

**중요:**
- `ping`을 수신하면 **즉시** `pong`을 응답해야 합니다.
- pong 응답이 없으면 서버는 연결이 끊긴 것으로 판단합니다.
- 3회 연속 미응답(90초) 시 서버가 소켓을 강제 닫습니다.
- 연결이 끊기면 서버는 새 연결 대기 상태로 돌아갑니다.
- pong을 성공적으로 보내면 miss 카운터가 0으로 리셋됩니다.

---

## 6. 설정 제어

### 6.1 변경 가능한 설정 키 목록 (25개)

#### API 키

| 키 | 서버 내부 경로 | 타입 | 설명 | 예시 |
|----|--------------|------|------|------|
| `openrouter_api_key` | `api_keys.openrouter` | string | OpenRouter API 키 | `"sk-or-v1-..."` |
| `whisper_api_key` | `api_keys.whisper` | string | Whisper API 키 | `""` |
| `supertone_api_key` | `api_keys.supertone` | string | Supertone API 키 | `""` |

#### LLM (AI 모델)

| 키 | 서버 내부 경로 | 타입 | 설명 | 범위/예시 |
|----|--------------|------|------|---------|
| `llm_model` | `llm.model` | string | LLM 모델명 | `"google/gemini-2.5-flash-lite"` |
| `llm_temperature` | `llm.temperature` | float | 창의성 (높을수록 다양한 응답) | `0.0` ~ `1.0` (기본 `0.8`) |
| `llm_max_tokens` | `llm.max_tokens` | int | 최대 응답 토큰 수 | `100` ~ `4000` (기본 `500`) |

#### 캐릭터

| 키 | 서버 내부 경로 | 타입 | 설명 | 예시 |
|----|--------------|------|------|------|
| `character_name` | `character.name` | string | 캐릭터 이름 | `"미유"` |
| `user_nickname` | `character.user_nickname` | string | 사용자 호칭 | `"홍길동"` |

#### TTS (음성 합성)

| 키 | 서버 내부 경로 | 타입 | 설명 | 범위/예시 |
|----|--------------|------|------|---------|
| `supertone_voice_id` | `tts.voice_id` | string | 음성 ID | `""` |
| `tts_model` | `tts.model` | string | TTS 모델 | `"sona_speech_2"` |
| `tts_default_style` | `tts.default_style` | string | 기본 음성 스타일 | `"neutral"` |
| `tts_speed` | `tts.speed` | float | 음성 재생 속도 | `0.5` ~ `2.0` (기본 `1.0`) |
| `tts_pitch_shift` | `tts.pitch_shift` | int | 음정 조절 | `-12` ~ `12` (기본 `0`) |
| `tts_pitch_variance` | `tts.pitch_variance` | float | 음정 변화폭 | `0.0` ~ `2.0` (기본 `1.0`) |

#### STT (음성 인식)

| 키 | 서버 내부 경로 | 타입 | 설명 | 범위/예시 |
|----|--------------|------|------|---------|
| `stt_language` | `stt.language` | string | 인식 언어 | `"ko"`, `"en"`, `"ja"` |
| `stt_vad_aggressiveness` | `stt.vad_aggressiveness` | int | VAD 민감도 | `0` ~ `3` (기본 `2`) |
| `stt_silence_threshold_ms` | `stt.silence_threshold_ms` | int | 무음 판단 시간(ms) | `300` ~ `2000` (기본 `800`) |
| `stt_max_recording_seconds` | `stt.max_recording_seconds` | int | 최대 녹음 시간(초) | `5` ~ `120` (기본 `30`) |

#### 대화 설정

| 키 | 서버 내부 경로 | 타입 | 설명 | 범위/예시 |
|----|--------------|------|------|---------|
| `silence_timeout` | `conversation.silence_timeout_seconds` | int | 선제 대화 침묵 시간(초) | `10` ~ `600` (기본 `60`) |
| `proactive_talk_enabled` | `conversation.proactive_talk_enabled` | bool | 선제 대화 활성화 | `"true"` / `"false"` |
| `proactive_talk_min_delay` | `conversation.proactive_talk_min_delay` | int | 선제 대화 최소 지연(초) | `10` ~ `300` (기본 `30`) |
| `proactive_talk_max_delay` | `conversation.proactive_talk_max_delay` | int | 선제 대화 최대 지연(초) | `30` ~ `600` (기본 `120`) |
| `context_window_size` | `conversation.context_window_size` | int | 단기 기억 대화 수 | `5` ~ `50` (기본 `20`) |
| `memory_extraction_interval` | `conversation.memory_extraction_interval` | int | 기억 추출 주기(턴) | `3` ~ `20` (기본 `5`) |
| `evolution_interval` | `conversation.evolution_interval` | int | 캐릭터 진화 주기(턴) | `5` ~ `50` (기본 `10`) |

### 6.2 타입 변환 규칙

서버는 앱에서 받은 문자열 `value`를 키에 따라 자동 변환합니다:

| 타입 | 대상 키 | 변환 방법 |
|------|--------|---------|
| **float** | `tts_speed`, `tts_pitch_variance`, `llm_temperature` | `float("0.8")` → `0.8` |
| **int** | `tts_pitch_shift`, `silence_timeout`, `llm_max_tokens`, `stt_vad_aggressiveness`, `stt_silence_threshold_ms`, `stt_max_recording_seconds`, `proactive_talk_min_delay`, `proactive_talk_max_delay`, `context_window_size`, `memory_extraction_interval`, `evolution_interval` | `int("500")` → `500` |
| **bool** | `proactive_talk_enabled` | `"true"`, `"1"`, `"yes"` → `True`, 나머지 → `False` |
| **string** | 위에 해당하지 않는 모든 키 | 그대로 저장 |

### 6.3 실시간 반영되는 설정

아래 설정은 변경 즉시 실행 중인 모듈에 반영됩니다:

| 키 | 즉시 반영 동작 |
|----|-------------|
| `llm_model` | LLM 엔진의 모델 변경 |
| `llm_temperature` | LLM 응답 창의성 변경 |
| `llm_max_tokens` | LLM 최대 응답 길이 변경 |
| `character_name` | 캐릭터 이름 변경 + 파일 저장 |
| `silence_timeout` | 선제 대화 침묵 판단 시간 변경 |
| `proactive_talk_enabled` | 선제 대화 기능 켜기/끄기 |
| `proactive_talk_min_delay` | 선제 대화 최소 대기 시간 변경 |
| `proactive_talk_max_delay` | 선제 대화 최대 대기 시간 변경 |
| `context_window_size` | 단기 기억 보관 대화 수 변경 |
| `evolution_interval` | 캐릭터 진화 주기 변경 |
| `memory_extraction_interval` | 기억 추출 주기 변경 |

---

## 7. 감정(Emotion) 시스템

### 7.1 감정 값

서버의 LLM은 응답과 함께 6가지 감정 중 하나를 반환합니다:

| emotion | 한국어 | 설명 |
|---------|-------|------|
| `neutral` | 보통 | 기본 상태, 특별한 감정 없음 |
| `happy` | 기쁨 | 즐거움, 반가움, 만족 |
| `sad` | 슬픔 | 안타까움, 아쉬움, 우울 |
| `angry` | 화남 | 분노, 짜증, 불만 |
| `surprised` | 놀람 | 의외, 깜짝, 신기함 |
| `worried` | 걱정 | 불안, 염려, 걱정 |

### 7.2 앱에서의 감정 활용

감정 정보를 활용하여 풍부한 UI/UX를 제공할 수 있습니다:

```kotlin
// 감정별 UI 처리 예제
fun applyEmotion(emotion: String) {
    when (emotion) {
        "happy" -> {
            // 캐릭터 표정: 웃는 얼굴
            // 배경색: 따뜻한 노란색/주황색
            // 말풍선: 밝은 색상
            // 효과: 반짝이는 파티클
        }
        "sad" -> {
            // 캐릭터 표정: 슬픈 얼굴
            // 배경색: 차가운 파란색
            // 말풍선: 어두운 색상
            // 효과: 비 오는 효과
        }
        "angry" -> {
            // 캐릭터 표정: 화난 얼굴
            // 배경색: 빨간색 계열
            // 말풍선: 강조 테두리
            // 효과: 진동 효과
        }
        "surprised" -> {
            // 캐릭터 표정: 놀란 얼굴
            // 배경색: 밝은 하늘색
            // 말풍선: 느낌표 효과
        }
        "worried" -> {
            // 캐릭터 표정: 걱정하는 얼굴
            // 배경색: 회색/보라색
            // 효과: 물결 효과
        }
        else -> { // "neutral"
            // 캐릭터 표정: 기본
            // 배경색: 기본
        }
    }
}
```

---

## 8. 캐릭터 진화 시스템

### 8.1 개요

캐릭터는 대화가 누적됨에 따라 자동으로 성격이 변화합니다. 이 과정은 서버에서 자동으로 처리되며, 앱에서는 특별히 구현할 것이 없습니다.

### 8.2 진화 조건

- **기본 주기**: 10턴마다 (설정 키: `evolution_interval`)
- **진화 메커니즘**: LLM이 최근 20개 대화를 분석하여 성격 traits를 조정
- **변화량**: 각 trait는 한 번에 ±0.05 이내로 미세 변화

### 8.3 캐릭터 속성 (참고용)

```json
{
  "name": "미유",
  "traits": {
    "warmth": 0.7,        // 따뜻함 (0.0~1.0)
    "energy": 0.6,         // 활기 (0.0~1.0)
    "humor": 0.5,          // 유머 (0.0~1.0)
    "empathy": 0.8,        // 공감 (0.0~1.0)
    "curiosity": 0.7,      // 호기심 (0.0~1.0)
    "assertiveness": 0.4   // 자기주장 (0.0~1.0)
  },
  "speech_style": {
    "formality": 0.3,      // 격식 (0=반말, 1=존댓말)
    "verbosity": 0.5,      // 말 많음 (0=간결, 1=장황)
    "emotionality": 0.7    // 감정 표현 (0=무덤덤, 1=감정적)
  }
}
```

### 8.4 선제 대화 시스템

사용자가 일정 시간 침묵하면 캐릭터가 먼저 말을 겁니다.

- **조건**: `silence_timeout_seconds` 초 동안 사용자 입력 없음 (기본 60초)
- **대기 시간**: `proactive_talk_min_delay` ~ `proactive_talk_max_delay` 사이 랜덤 (기본 30~120초)
- **활성화/비활성화**: `proactive_talk_enabled` 설정으로 제어

**앱 구현 주의사항:**
- 선제 대화는 `chat_response` 타입으로 수신됩니다.
- 사용자가 `chat`을 보내지 않았는데 `chat_response`가 온다면 선제 대화입니다.
- 일반 응답과 동일하게 UI에 표시하면 됩니다.

---

## 9. 에러 처리

### 9.1 에러 메시지 수신

```json
{
  "type": "error",
  "code": "CHAT_ERROR",
  "message": "LLM API 호출 실패: ..."
}
```

### 9.2 앱 측 에러 처리 권장사항

| 에러 상황 | 앱 동작 |
|----------|--------|
| `CHAT_ERROR` 수신 | "응답을 생성하지 못했어요. 다시 시도해 주세요" 표시 |
| JSON 파싱 실패 | 해당 메시지 무시, 로그 기록 |
| 연결 끊김 (소켓 에러) | 재연결 시도 (섹션 10 참조) |
| `setting_ack` 실패 | "설정 변경에 실패했습니다" 토스트 메시지 |
| 응답 타임아웃 (10초 초과) | "응답이 늦어지고 있어요..." 표시 |

### 9.3 알 수 없는 메시지 타입

앱이 인식하지 못하는 `type`의 메시지를 수신할 수 있습니다. 이 경우 해당 메시지를 무시하세요. 서버가 업데이트되면서 새로운 메시지 타입이 추가될 수 있으므로, 알 수 없는 타입에 대한 에러를 발생시키지 마세요.

```kotlin
fun onMessageReceived(msg: JSONObject) {
    when (msg.getString("type")) {
        "chat_response" -> handleChatResponse(msg)
        "setting_ack" -> handleSettingAck(msg)
        "settings_response" -> handleSettingsResponse(msg)
        "status" -> handleStatus(msg)
        "ping" -> sendPong()
        "error" -> handleError(msg)
        "voice_transcript" -> handleVoiceTranscript(msg)
        else -> {
            // 알 수 없는 타입 → 무시 (로그만 기록)
            Log.d("BT", "알 수 없는 메시지 타입: ${msg.getString("type")}")
        }
    }
}
```

---

## 10. 재연결 로직

### 10.1 연결 끊김 원인

| 원인 | 설명 |
|------|------|
| Heartbeat 타임아웃 | 3회 연속 pong 미응답 (90초) |
| 블루투스 범위 이탈 | 물리적 거리 초과 |
| 서버 재시작 | 서버 프로세스 재시작 |
| 앱 백그라운드 전환 | Android 시스템이 소켓 닫음 |
| 배터리 절전 모드 | 시스템이 블루투스 비활성화 |

### 10.2 재연결 전략 (권장)

```kotlin
class ReconnectionManager {
    private var retryCount = 0
    private val maxRetries = 10
    private val baseDelay = 2000L  // 2초

    fun scheduleReconnect() {
        if (retryCount >= maxRetries) {
            showError("연결 재시도 횟수 초과")
            return
        }

        // 지수 백오프: 2초, 4초, 8초, 16초, 최대 30초
        val delay = min(baseDelay * (1 shl retryCount), 30000L)
        retryCount++

        handler.postDelayed({
            tryConnect()
        }, delay)
    }

    fun onConnected() {
        retryCount = 0  // 성공 시 카운터 리셋
    }
}
```

### 10.3 재연결 시 주의사항

1. **버퍼 초기화**: 재연결 시 MessageParser의 버퍼를 반드시 초기화합니다.
2. **상태 동기화**: 재연결 후 즉시 `status_request`와 `settings_request`를 전송하여 서버 상태를 동기화합니다.
3. **기존 소켓 정리**: 새 연결 전에 기존 소켓의 `close()`를 호출합니다.
4. **UI 상태**: 재연결 시도 중 UI에 "재연결 중..." 표시를 합니다.

```kotlin
fun onReconnected() {
    // 1. 버퍼 초기화
    messageParser.reset()

    // 2. 서버 상태 동기화
    sendMessage(JSONObject().put("type", "status_request"))
    sendMessage(JSONObject().put("type", "settings_request"))

    // 3. UI 업데이트
    updateUI(connected = true)
}
```

---

## 11. 앱 UI 권장 구조

### 11.1 화면 구성

```
┌─────────────────────────────────────────┐
│              Header Bar                  │
│  [연결 상태 아이콘]    [설정 버튼]       │
├─────────────────────────────────────────┤
│                                         │
│        캐릭터 이미지/아바타 영역         │
│     (감정에 따라 표정/색상 변화)         │
│                                         │
├─────────────────────────────────────────┤
│                                         │
│           채팅 메시지 영역               │
│                                         │
│  ┌─────────────────────┐                │
│  │ 안녕! 나는 홍길동이야 │  ← 사용자      │
│  └─────────────────────┘                │
│                                         │
│        ┌─────────────────────┐          │
│        │ [😊] 안녕 홍길동아! │ ← AI     │
│        │ 반가워~             │          │
│        └─────────────────────┘          │
│                                         │
├─────────────────────────────────────────┤
│  ┌──────────────────┐  ┌────┐  ┌────┐  │
│  │ 텍스트 입력       │  │전송│  │🎤 │  │
│  └──────────────────┘  └────┘  └────┘  │
└─────────────────────────────────────────┘
```

### 11.2 설정 화면

```
┌─────────────────────────────────────────┐
│            ← 설정                        │
├─────────────────────────────────────────┤
│                                         │
│  ── AI 모델 ──                          │
│  모델          [google/gemini-2.5-...]▼ │
│  창의성        ────●──── 0.8            │
│  최대 토큰     [500            ]        │
│                                         │
│  ── 캐릭터 ──                           │
│  캐릭터 이름   [미유            ]        │
│  사용자 호칭   [홍길동          ]        │
│                                         │
│  ── 대화 ──                             │
│  선제 대화     [ON  ◉ / ○ OFF ]         │
│  침묵 시간     ────●──── 60초           │
│  최소 대기     ────●──── 30초           │
│  최대 대기     ────●──── 120초          │
│                                         │
│  ── 음성 ──                             │
│  TTS 속도      ────●──── 1.0            │
│  음정 조절     ────●──── 0              │
│  STT 언어      [한국어          ]▼      │
│                                         │
│  ── API 키 ──                           │
│  OpenRouter    [sk-or-v1-...   ]        │
│                                         │
└─────────────────────────────────────────┘
```

---

## 12. Android 코드 예제

### 12.1 전체 통신 서비스 (Kotlin)

```kotlin
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothSocket
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.io.OutputStream
import java.util.UUID
import kotlin.concurrent.thread

class BluetoothChatService(
    private val listener: ChatServiceListener
) {
    companion object {
        val SPP_UUID: UUID = UUID.fromString("00001101-0000-1000-8000-00805F9B34FB")
        const val DEVICE_NAME = "EmotionalChat"
    }

    interface ChatServiceListener {
        fun onConnected()
        fun onDisconnected()
        fun onChatResponse(text: String, emotion: String)
        fun onSettingAck(key: String, success: Boolean, message: String)
        fun onSettingsResponse(settings: Map<String, String>)
        fun onStatusResponse(state: String, mic: Boolean, bt: Boolean)
        fun onError(code: String, message: String)
        fun onVoiceTranscript(text: String)
    }

    private var socket: BluetoothSocket? = null
    private var outputStream: OutputStream? = null
    private var isRunning = false
    private val messageParser = MessageParser()

    // --- 연결 ---

    fun connect() {
        thread {
            try {
                val adapter = BluetoothAdapter.getDefaultAdapter()
                val device = adapter.bondedDevices.find { it.name == DEVICE_NAME }
                    ?: throw Exception("$DEVICE_NAME 장치를 찾을 수 없습니다")

                socket = device.createRfcommSocketToServiceRecord(SPP_UUID)
                socket?.connect()
                outputStream = socket?.outputStream
                isRunning = true
                messageParser.reset()

                listener.onConnected()
                startReadLoop()

            } catch (e: Exception) {
                listener.onDisconnected()
            }
        }
    }

    fun disconnect() {
        isRunning = false
        try { socket?.close() } catch (_: Exception) {}
        socket = null
        outputStream = null
        listener.onDisconnected()
    }

    // --- 메시지 수신 루프 ---

    private fun startReadLoop() {
        val reader = BufferedReader(
            InputStreamReader(socket?.inputStream, "UTF-8")
        )

        try {
            val buffer = CharArray(4096)
            while (isRunning) {
                val bytesRead = reader.read(buffer)
                if (bytesRead < 0) break

                val data = String(buffer, 0, bytesRead)
                val messages = messageParser.feed(data)

                for (msg in messages) {
                    handleMessage(msg)
                }
            }
        } catch (e: Exception) {
            if (isRunning) {
                listener.onDisconnected()
            }
        }
    }

    // --- 메시지 처리 ---

    private fun handleMessage(msg: JSONObject) {
        when (msg.optString("type")) {
            "ping" -> sendPong()

            "chat_response" -> {
                val text = msg.optString("text", "")
                val emotion = msg.optString("emotion", "neutral")
                listener.onChatResponse(text, emotion)
            }

            "setting_ack" -> {
                val key = msg.optString("key", "")
                val success = msg.optBoolean("success", false)
                val message = msg.optString("message", "")
                listener.onSettingAck(key, success, message)
            }

            "settings_response" -> {
                val settingsObj = msg.optJSONObject("settings") ?: return
                val settings = mutableMapOf<String, String>()
                for (key in settingsObj.keys()) {
                    settings[key] = settingsObj.optString(key, "")
                }
                listener.onSettingsResponse(settings)
            }

            "status" -> {
                val state = msg.optString("state", "idle")
                val mic = msg.optBoolean("mic", false)
                val bt = msg.optBoolean("bt", false)
                listener.onStatusResponse(state, mic, bt)
            }

            "error" -> {
                val code = msg.optString("code", "")
                val message = msg.optString("message", "")
                listener.onError(code, message)
            }

            "voice_transcript" -> {
                val text = msg.optString("text", "")
                listener.onVoiceTranscript(text)
            }

            else -> {
                // 알 수 없는 메시지 타입 → 무시
            }
        }
    }

    // --- 메시지 전송 ---

    private fun sendMessage(msg: JSONObject) {
        try {
            val data = msg.toString() + "\n"
            outputStream?.write(data.toByteArray(Charsets.UTF_8))
            outputStream?.flush()
        } catch (e: Exception) {
            disconnect()
        }
    }

    private fun sendPong() {
        sendMessage(JSONObject().apply { put("type", "pong") })
    }

    fun sendChat(text: String) {
        sendMessage(JSONObject().apply {
            put("type", "chat")
            put("text", text)
        })
    }

    fun sendSetting(key: String, value: String) {
        sendMessage(JSONObject().apply {
            put("type", "setting")
            put("key", key)
            put("value", value)
        })
    }

    fun requestSettings() {
        sendMessage(JSONObject().apply { put("type", "settings_request") })
    }

    fun requestStatus() {
        sendMessage(JSONObject().apply { put("type", "status_request") })
    }

    fun sendMicControl(enabled: Boolean) {
        sendMessage(JSONObject().apply {
            put("type", "mic_control")
            put("enabled", enabled)
        })
    }

    fun sendWifiConfig(ssid: String, password: String) {
        sendMessage(JSONObject().apply {
            put("type", "wifi_config")
            put("ssid", ssid)
            put("password", password)
        })
    }
}

// --- 메시지 파서 ---

class MessageParser {
    private val buffer = StringBuilder()

    fun feed(data: String): List<JSONObject> {
        buffer.append(data)
        val messages = mutableListOf<JSONObject>()

        while (true) {
            val idx = buffer.indexOf('\n')
            if (idx < 0) break

            val line = buffer.substring(0, idx).trim()
            buffer.delete(0, idx + 1)

            if (line.isNotEmpty()) {
                try {
                    messages.add(JSONObject(line))
                } catch (_: Exception) {}
            }
        }
        return messages
    }

    fun reset() { buffer.clear() }
}
```

### 12.2 사용 예제

```kotlin
class ChatActivity : AppCompatActivity(), BluetoothChatService.ChatServiceListener {

    private lateinit var service: BluetoothChatService

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        service = BluetoothChatService(this)
        service.connect()
    }

    // 채팅 전송
    fun onSendButtonClick(text: String) {
        service.sendChat(text)
        addMessageToUI("user", text, "neutral")
    }

    // AI 응답 수신
    override fun onChatResponse(text: String, emotion: String) {
        runOnUiThread {
            addMessageToUI("assistant", text, emotion)
            applyEmotion(emotion)  // 캐릭터 표정 변경
        }
    }

    // 설정 변경
    fun changeCharacterName(name: String) {
        service.sendSetting("character_name", name)
    }

    override fun onSettingAck(key: String, success: Boolean, message: String) {
        runOnUiThread {
            if (success) {
                Toast.makeText(this, "설정 변경 성공: $key", Toast.LENGTH_SHORT).show()
            } else {
                Toast.makeText(this, "설정 변경 실패: $message", Toast.LENGTH_SHORT).show()
            }
        }
    }

    // ... 나머지 콜백 구현
}
```

---

## 13. FAQ 및 트러블슈팅

### Q1. 블루투스 연결이 안 됩니다.

**확인 사항:**
1. 라즈베리파이 블루투스 서비스가 실행 중인지 확인: `sudo systemctl status bluetooth`
2. 서버가 실행 중인지 확인: `ps aux | grep main.py`
3. 페어링이 완료되었는지 확인
4. SPP UUID가 정확한지 확인: `00001101-0000-1000-8000-00805F9B34FB`
5. Android 12+ 에서는 `BLUETOOTH_CONNECT` 권한이 필요

### Q2. 메시지를 보냈는데 응답이 오지 않습니다.

**확인 사항:**
1. 메시지 끝에 `\n`(줄바꿈)을 추가했는지 확인
2. JSON 형식이 올바른지 확인 (`"type"` 필드 필수)
3. 서버 로그 확인: `tail -f logs/app.log`
4. OpenRouter API 키가 유효한지 확인

### Q3. 연결이 자꾸 끊깁니다.

**확인 사항:**
1. `ping` 수신 시 `pong`을 즉시 응답하고 있는지 확인
2. 앱이 백그라운드로 전환될 때 소켓이 닫히지 않도록 Foreground Service 사용
3. 배터리 절전 모드에서 블루투스가 비활성화되지 않도록 설정

### Q4. 메시지가 잘립니다.

**원인:** RFCOMM은 스트림 기반이므로 메시지가 분할되어 도착할 수 있습니다.
**해결:** 섹션 3.2의 스트림 처리 (MessageParser)를 반드시 구현하세요. `\n`으로 완성된 메시지만 파싱합니다.

### Q5. 앱에서 보내지 않은 `chat_response`가 옵니다.

**원인:** 서버의 **선제 대화** 기능입니다.
**설명:** 사용자가 일정 시간(기본 60초) 침묵하면 캐릭터가 먼저 말을 겁니다.
**비활성화:** `{"type":"setting","key":"proactive_talk_enabled","value":"false"}` 전송

### Q6. 설정을 변경했는데 반영이 안 됩니다.

**확인 사항:**
1. `setting_ack`의 `success`가 `true`인지 확인
2. `key` 값이 정확한지 확인 (섹션 6.1의 키 목록 참조)
3. `value`가 문자열로 전송되고 있는지 확인

### Q7. 한글이 깨져서 표시됩니다.

**원인:** 인코딩 문제
**해결:** 모든 전송/수신에 UTF-8 인코딩을 명시적으로 사용하세요.

```kotlin
// 전송
outputStream.write(message.toByteArray(Charsets.UTF_8))

// 수신
BufferedReader(InputStreamReader(inputStream, "UTF-8"))
```

### Q8. 서버가 어떤 LLM 모델을 지원하나요?

서버는 [OpenRouter](https://openrouter.ai) API를 사용하므로, OpenRouter에서 지원하는 모든 모델을 사용할 수 있습니다. 주요 모델:

| 모델 ID | 설명 |
|---------|------|
| `google/gemini-2.5-flash-lite` | 빠르고 경제적 (기본값) |
| `anthropic/claude-3-haiku` | 빠르고 정확 |
| `anthropic/claude-3.5-sonnet` | 고품질 |
| `openai/gpt-4o-mini` | 범용적 |
| `meta-llama/llama-3-8b-instruct` | 오픈소스 |

모델 변경: `{"type":"setting","key":"llm_model","value":"모델ID"}`

---

## 부록: 메시지 프로토콜 빠른 참조 카드

### 앱 → 서버

```json
// 텍스트 채팅
{"type":"chat","text":"안녕하세요"}\n

// 설정 변경
{"type":"setting","key":"character_name","value":"루나"}\n

// 전체 설정 조회
{"type":"settings_request"}\n

// 상태 조회
{"type":"status_request"}\n

// 마이크 제어
{"type":"mic_control","enabled":true}\n

// Wi-Fi 설정
{"type":"wifi_config","ssid":"MyWiFi","password":"pass123"}\n

// Heartbeat 응답
{"type":"pong"}\n
```

### 서버 → 앱

```json
// AI 응답
{"type":"chat_response","text":"반가워!","emotion":"happy"}\n

// 설정 변경 결과
{"type":"setting_ack","key":"character_name","success":true,"message":""}\n

// 전체 설정
{"type":"settings_response","settings":{...}}\n

// 서버 상태
{"type":"status","state":"idle","mic":false,"bt":true}\n

// 에러
{"type":"error","code":"CHAT_ERROR","message":"API 호출 실패"}\n

// 음성 인식 결과
{"type":"voice_transcript","text":"안녕하세요","source":"user"}\n

// Heartbeat 요청
{"type":"ping"}\n
```
