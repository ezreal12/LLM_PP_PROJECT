# 프로토콜 계약서 v2.0 — Android 구현 가이드

> **원본**: `docs/plans/2026-03-02-shared-interface-contract.md` (v2.0)
> **이 문서**: Android 개발자 관점의 구현 가이드 (RPI 내부 내용 제외)

---

## 1. 기본 규칙

| 항목 | 값 |
|------|-----|
| 프로토콜 | Bluetooth Classic RFCOMM/SPP |
| UUID | `00001101-0000-1000-8000-00805F9B34FB` |
| 메시지 포맷 | JSON 문자열 + `\n` (줄바꿈) |
| 인코딩 | UTF-8 |
| **최대 메시지 크기** | **32KB (32768 bytes)** ← v1.0의 4KB에서 변경 |

---

## 2. 연결 직후 시퀀스

RPI 서버가 연결 직후 **자동으로** status를 전송합니다. Android는 이를 기다렸다가 settings_request를 보내면 됩니다.

```
Android                          RPI
   |                              |
   |--- RFCOMM connect ---------->|
   |                              |
   |<-- {"type":"status", ...} ---|  ← RPI가 자동 전송 (코드 수정으로 추가됨)
   |                              |
   |--- {"type":"settings_request"} -->|
   |                              |
   |<-- {"type":"settings_response", "settings":{...}} --|
   |                              |
   |  이후 양방향 통신              |
```

**현재 Android 코드에서 이미 구현됨**: `BluetoothRepository.startInitialization()`이 연결 후 15초 이내에 status 수신을 기다리고, 수신되면 settings_request 전송.

---

## 3. Android → RPI 메시지 (전송)

### 3.1 설정 변경 (setting)

```kotlin
// BluetoothRepository.sendSetting()
btRepo.sendSetting("llm_model", "anthropic/claude-3-haiku")
```

**24개 허용 키 전체 목록** (v2.0에서 11개 → 24개로 확대):

| key | 타입 | 설명 |
|-----|------|------|
| `openrouter_api_key` | string | OpenRouter API 키 |
| `whisper_api_key` | string | Whisper API 키 |
| `supertone_api_key` | string | Supertone API 키 |
| `supertone_voice_id` | string | TTS 음성 ID |
| `llm_model` | string | LLM 모델명 |
| `llm_temperature` | float (string으로 전송) | LLM 창의성 0~1 |
| `llm_max_tokens` | int (string으로 전송) | LLM 최대 토큰 |
| `character_name` | string | 캐릭터 이름 |
| `user_nickname` | string | 사용자 닉네임 |
| `tts_model` | string | TTS 모델명 |
| `tts_default_style` | string | TTS 기본 스타일 |
| `tts_speed` | float (string으로 전송) | TTS 속도 0.5~2.0 |
| `tts_pitch_shift` | int (string으로 전송) | TTS 음높이 -12~+12 |
| `tts_pitch_variance` | float (string으로 전송) | TTS 음정 변화폭 |
| `stt_language` | string | STT 언어 (예: "ko") |
| `stt_vad_aggressiveness` | int (string으로 전송) | VAD 민감도 0~3 |
| `stt_silence_threshold_ms` | int (string으로 전송) | 무음 판단 ms |
| `stt_max_recording_seconds` | int (string으로 전송) | 최대 녹음 초 |
| `silence_timeout` | int (string으로 전송) | 침묵 타임아웃 초 |
| `proactive_talk_enabled` | bool (string으로 전송) | 선제 대화 ON/OFF ("true"/"false") |
| `proactive_talk_min_delay` | int (string으로 전송) | 선제 대화 최소 지연 초 |
| `proactive_talk_max_delay` | int (string으로 전송) | 선제 대화 최대 지연 초 |
| `context_window_size` | int (string으로 전송) | 단기 기억 크기 |
| `memory_extraction_interval` | int (string으로 전송) | 기억 추출 주기 (턴 수) |
| `evolution_interval` | int (string으로 전송) | 캐릭터 진화 주기 (턴 수) |

> **중요**: 모든 value는 JSON에서 **문자열**로 전송합니다. 숫자라도 `"1.0"`, `"500"` 형태.

### 3.2 WiFi 설정 (wifi_config) ← v2.0 변경사항

**반드시 `wifi_config` 타입으로 묶어서 전송**해야 합니다. 개별 `setting` 메시지로 `wifi_ssid`, `wifi_password`를 따로 보내면 RPI가 무시합니다.

```kotlin
// 올바른 방법
btRepo.sendWifiConfig(ssid = "MyWiFi", password = "secret123")
// → {"type":"wifi_config","ssid":"MyWiFi","password":"secret123"} 전송

// 틀린 방법 (v1.0 방식, 더 이상 동작하지 않음)
btRepo.sendSetting("wifi_ssid", "MyWiFi")      // ❌ RPI가 무시함
btRepo.sendSetting("wifi_password", "secret123")  // ❌ RPI가 무시함
```

`SettingsViewModel.saveAllSettings()`에서 이미 올바르게 처리하도록 수정됨.

### 3.3 채팅 (chat)

```kotlin
btRepo.sendChat("안녕!")
// → {"type":"chat","text":"안녕!"} 전송
```

최대 4000자 (ChatViewModel.MAX_MESSAGE_LENGTH). 한글 4000자 = 최대 12KB < 32KB.

### 3.4 Heartbeat 응답 (pong)

RPI의 `ping`을 수신하면 자동으로 `pong`을 전송해야 합니다. `BluetoothRepository.processIncomingMessage()`에서 이미 자동 처리됨:

```kotlin
// BluetoothRepository.kt 내부 (이미 구현됨)
is IncomingMessage.Ping -> {
    sendPong()
}
```

---

## 4. RPI → Android 메시지 (수신)

### 4.1 status (상태 업데이트)

```json
{"type": "status", "state": "idle", "mic": false, "bt": true}
```

state 값: `idle` | `listening` | `processing` | `thinking` | `speaking` | `error`

### 4.2 chat_response (채팅 응답)

```json
{"type": "chat_response", "text": "안녕! 반가워~", "emotion": "happy"}
```

emotion 값: `neutral` | `happy` | `sad` | `angry` | `surprised` | `worried`

### 4.3 setting_ack (설정 ACK) ← v2.0 주요 변경사항

```json
{"type": "setting_ack", "key": "llm_model", "success": true, "message": ""}
```

실패 시 `success: false`, `message`에 실패 이유가 담겨 옴. `SettingsViewModel`에서 이제 이를 구독하여 UI에 에러 표시.

### 4.4 settings_response (전체 설정 응답)

24개 키 전체가 담겨 옴. `BluetoothRepository.settingsResponse`로 Flow 구독 가능.

### 4.5 error (에러 알림)

```json
{"type": "error", "code": "LLM_FAILED", "message": "..."}
```

**주의**: v1.0에서 `CHAT_ERROR`라는 코드가 잘못 사용되었으나, v2.0에서 `LLM_FAILED`로 통일됨. Android 코드에서 `CHAT_ERROR`를 핸들링하는 부분이 있다면 제거 또는 수정 필요.

에러 코드 목록:
- `API_KEY_INVALID`
- `NETWORK_ERROR`
- `STT_FAILED`
- `TTS_FAILED`
- `LLM_FAILED`
- `AUDIO_DEVICE_ERROR`
- `UNKNOWN_ERROR`

### 4.6 ping (Heartbeat)

```json
{"type": "ping"}
```

수신 시 즉시 `pong`으로 응답. 이미 자동 처리됨.

---

## 5. 새로 추가된 설정 키 UI 고려사항

v1.0에서 v2.0으로 설정 키가 11개 → 24개로 늘었습니다. 아래 13개 키에 대해 SettingsScreen UI에 항목을 추가할지 검토 필요합니다:

| key | 설명 | UI 필요 여부 |
|-----|------|-------------|
| `llm_temperature` | LLM 창의성 슬라이더 | 권장 |
| `llm_max_tokens` | LLM 최대 토큰 | 선택 |
| `tts_model` | TTS 모델 선택 | 권장 |
| `tts_default_style` | TTS 스타일 선택 | 권장 |
| `tts_pitch_variance` | TTS 음정 변화폭 | 선택 |
| `stt_language` | STT 언어 선택 | 권장 |
| `stt_vad_aggressiveness` | VAD 민감도 (0~3) | 선택 |
| `stt_silence_threshold_ms` | 무음 판단 시간 | 선택 |
| `stt_max_recording_seconds` | 최대 녹음 시간 | 선택 |
| `proactive_talk_min_delay` | 선제 대화 최소 지연 | 권장 |
| `proactive_talk_max_delay` | 선제 대화 최대 지연 | 권장 |
| `context_window_size` | 단기 기억 크기 | 선택 |
| `memory_extraction_interval` | 기억 추출 주기 | 선택 |

---

## 6. v1.0 → v2.0 Breaking Changes 요약

| 항목 | v1.0 | v2.0 | Android 영향 |
|------|------|------|-------------|
| 최대 메시지 크기 | 4096 bytes | 32768 bytes | `BluetoothService.MAX_MESSAGE_SIZE` 수정 완료 |
| WiFi 전송 방식 | 개별 `setting` 메시지 | `wifi_config` 타입 | `SettingsViewModel` 수정 완료 |
| 에러 코드 | `CHAT_ERROR` 사용 가능성 | `LLM_FAILED`만 사용 | Android에서 `CHAT_ERROR` 핸들링 제거 확인 필요 |
| setting_ack 구독 | 미구독 | 구독 필수 | `SettingsViewModel` 수정 완료 |
| Heartbeat | 문서에만 있음 | 명시 (30초, 3회) | 이미 구현됨 |
| 설정 키 수 | 11개 | 24개 | UI 추가 여부 별도 검토 |
