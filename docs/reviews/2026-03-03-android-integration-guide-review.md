# Android 앱 - Integration Guide 준수 리뷰

> **리뷰 일시**: 2026-03-03
> **기준 문서**: `emotional-chat/docs/android-integration-guide.md`
> **대상**: `android/` 디렉토리 전체 소스코드

---

## 종합 결과

| 영역 | 준수 ✅ | 부분 ⚠️ | 미준수 ❌ |
|------|--------|---------|----------|
| 프로토콜/직렬화 | 2 | 2 | 6 |
| UI/ViewModel/Navigation | 7 | 4 | 3 |
| **합계** | **9** | **6** | **9** |

### 심각도별 분류

| 심각도 | 내용 | 개수 |
|--------|------|------|
| 🔴 Critical | ping/pong Heartbeat 완전 부재, 재연결 로직 없음 | 2 |
| 🟠 Major | 설정 키 14개 누락 (25개 중 11개만 매핑), 스트림 버퍼 처리 없음 | 2 |
| 🟡 Minor | 캐릭터 아바타 영역 없음, 설정 섹션 구조 차이, 기타 | 5 |

---

## Part 1: 프로토콜/직렬화 계층 검토

### 1.1 OutgoingMessage (앱→서버) 메시지 타입

| 메시지 타입 | 규격 | 구현 | 판정 |
|------------|------|------|------|
| `chat` | `{"type":"chat","text":"..."}` | `Chat(type, text)` | ✅ |
| `setting` | `{"type":"setting","key":"...","value":"..."}` | `Setting(type, key, value)` | ✅ |
| `settings_request` | `{"type":"settings_request"}` | `SettingsRequest` (data object) | ✅ |
| `status_request` | `{"type":"status_request"}` | `StatusRequest` (data object) | ✅ |
| `mic_control` | `{"type":"mic_control","enabled":bool}` | `MicControl(type, enabled)` | ✅ |
| `wifi_config` | `{"type":"wifi_config","ssid":"...","password":"..."}` | `WifiConfig(type, ssid, password)` | ✅ |
| **`pong`** | **`{"type":"pong"}`** | **없음** | **❌ 누락** |

> **판정: ❌** — `pong` 타입이 `OutgoingMessage` sealed class에 없음. Heartbeat 응답 불가.

### 1.2 IncomingMessage (서버→앱) 메시지 타입

| 메시지 타입 | 규격 필드 | 구현 | 판정 |
|------------|----------|------|------|
| `chat_response` | `text, emotion` | `ChatResponse(text, emotion)` | ✅ |
| `setting_ack` | `key, success, message` | `SettingAck(key, success, message)` | ✅ |
| `settings_response` | `settings: Map` | `SettingsResponse(settings)` | ✅ |
| `status` | `state, mic, bt` | `Status(state, mic, bt)` | ✅ |
| `error` | `code, message` | `Error(code, message)` | ✅ |
| `voice_transcript` | `text, source` | `VoiceTranscript(text, source)` | ✅ |
| **`ping`** | **heartbeat 요청** | **없음** | **❌ 누락** |

> **판정: ❌** — `ping` 타입이 `IncomingMessage`에 없음. 수신해도 파싱 불가.

### 1.3 serialize() JSON 생성 정확성

| 타입 | 생성 JSON | 규격 일치 |
|------|----------|----------|
| `Chat` | `{"type":"chat","text":"..."}` | ✅ |
| `Setting` | `{"type":"setting","key":"...","value":"..."}` | ✅ |
| `MicControl` | `{"type":"mic_control","enabled":true}` | ✅ |
| `WifiConfig` | `{"type":"wifi_config","ssid":"...","password":"..."}` | ✅ |
| `StatusRequest` | `{"type":"status_request"}` | ✅ |
| `SettingsRequest` | `{"type":"settings_request"}` | ✅ |
| **`pong`** | **생성 불가** | **❌** |

> **판정: ⚠️** — 구현된 6개 타입의 JSON은 올바르나 pong 직렬화 불가.

### 1.4 deserialize() 서버 메시지 처리

**처리되는 타입**: `status`, `chat_response`, `setting_ack`, `error`, `settings_response`, `voice_transcript`
**누락**: `ping`

**추가 문제**: `else` 분기에서 `IllegalArgumentException`을 throw함.
- 규격: "알 수 없는 메시지 타입은 무시"
- 실제: 예외 발생 → `BluetoothService.parseReceivedLine()`에서 catch → `null` 반환
- 최종적으로 무시되지만, 예외 기반 흐름 제어는 비효율적

> **판정: ❌** — ping 미처리, 알 수 없는 타입에 예외 발생.

### 1.5 "\n" 구분자 + 최대 메시지 크기

| 항목 | 규격 | 구현 | 판정 |
|------|------|------|------|
| `prepareMessage()`에서 `"\n"` 추가 | JSON + `\n` | `json + "\n"` | ✅ |
| `MAX_MESSAGE_SIZE` | 4,096 bytes | `4096` | ✅ |

> **판정: ✅** — 단, `MAX_MESSAGE_SIZE` 상수는 정의만 되어 있고 런타임 검증 코드 없음.

### 1.6 🔴 Heartbeat (ping/pong) 메커니즘

**규격 요구사항:**
- 서버가 30초마다 `{"type":"ping"}\n` 전송
- 앱은 **즉시** `{"type":"pong"}\n` 응답
- 3회 연속 미응답(90초) → 서버가 연결 강제 해제

**현재 구현 상태: 완전 부재**

1. `IncomingMessage`에 `Ping` 타입 없음
2. `OutgoingMessage`에 `Pong` 타입 없음
3. `MessageProtocol.deserialize()`에서 `"ping"` 미처리 → 예외 발생
4. `BluetoothService.parseReceivedLine()`에서 예외 catch → `null` 반환
5. `BluetoothRepository.processReceivedLine()`에서 `null`이면 `return` → 완전 무시
6. **pong 응답을 전송하는 코드가 코드베이스 전체에 없음**

> **판정: ❌ Critical** — 실제 서버 연결 시 90초 후 무조건 연결 해제됨.

### 1.7 알 수 없는 메시지 타입 처리

| 경로 | 동작 | 규격 준수 |
|------|------|----------|
| `MessageProtocol.deserialize()` | `throw IllegalArgumentException` | ❌ |
| → `BluetoothService.parseReceivedLine()` | catch → `null` | - |
| → `BluetoothRepository.processReceivedLine()` | `null`이면 return | 결과적 무시 |
| `IncomingMessage.fromJson()` (사용되지 않음) | `Unknown(rawJson)` | ✅ |

> **판정: ⚠️** — 최종 결과는 무시이나, 내부적으로 예외 기반 흐름. `fromJson()`과 `deserialize()` 이중 구현 + 동작 불일치.

### 1.8 스트림 버퍼 누적/분리 (MessageParser)

**규격 요구사항:**
1. 수신 데이터를 버퍼에 누적
2. `\n`을 찾아 완성된 메시지 분리
3. 각 완성된 줄을 JSON 파싱
4. 나머지 데이터는 버퍼에 보관

**현재 구현: 없음**
- `MessageParser` 클래스가 코드베이스에 존재하지 않음
- `processReceivedLine()`은 이미 라인 단위로 분리된 문자열을 받는 것을 전제
- 실제 RFCOMM 소켓에서 바이트 스트림을 `\n` 기준으로 분리하는 로직 없음

> **판정: ❌** — 실제 블루투스 통신 시 메시지 분할/합쳐짐 문제 발생 가능.

### 1.9 prepareMessage() 반환값 미사용 문제

`BluetoothRepository`의 모든 `send*()` 메서드에서 `service.prepareMessage()`를 호출하지만, **반환된 문자열이 소켓에 전송되지 않음**:

```kotlin
override suspend fun sendSetting(key: String, value: String): Result<Unit> {
    return try {
        service.prepareMessage(
            OutgoingMessage.Setting(key = key, value = value)
        )  // 반환값 버려짐!
        Result.success(Unit)
    } catch (e: Exception) {
        Result.failure(e)
    }
}
```

> **판정: ❌** — 아직 실제 블루투스 소켓 전송이 미구현된 스텁 상태.

---

## Part 2: UI/ViewModel/Navigation 계층 검토

### 2.1 ChatScreen 기본 UI 구조

| 구성 요소 | 규격 | 구현 | 판정 |
|----------|------|------|------|
| Header Bar: 연결 상태 아이콘 | 필수 | `ConnectionStatus` 컴포넌트 (TopAppBar title) | ✅ |
| Header Bar: 설정 버튼 | 필수 | `Icons.Default.Settings` (TopAppBar actions) | ✅ |
| 채팅 메시지 영역 | 필수 | `LazyColumn` + `ChatBubble` + 자동 스크롤 | ✅ |
| 텍스트 입력 | 필수 | `OutlinedTextField` (placeholder: "메시지를 입력하세요") | ✅ |
| 전송 버튼 | 필수 | `Icons.Default.Send` (빈 텍스트 시 비활성화) | ✅ |
| 마이크 버튼 | 필수 | `Icons.Default.Mic` / `MicOff` 토글 | ✅ |

> **판정: ✅**

### 2.2 캐릭터 이미지/아바타 영역

**규격 권장:** "캐릭터 이미지/아바타 영역 (감정에 따라 표정/색상 변화)"

**현재 구현: 없음** — ChatScreen에 아바타/이미지 영역이 존재하지 않음. 감정 표시는 ChatBubble의 이모지로만 처리됨.

> **판정: ❌** — 가이드 권장 사항 미구현. (단, "권장"이므로 필수는 아님)

### 2.3 ChatBubble 감정 6종 대응

| emotion | 이모지 | 판정 |
|---------|--------|------|
| `neutral` | 😐 | ✅ |
| `happy` | 😄 | ✅ |
| `sad` | 😢 | ✅ |
| `angry` | 😠 | ✅ |
| `surprised` | 😲 | ✅ |
| `worried` | 😟 | ✅ |
| 기타/unknown | 😐 (기본) | ✅ |

> **판정: ✅** — 6종 완벽 대응 + fallback 처리 양호.

### 2.4 ConnectionStatus 4가지 상태

| 상태 | 색상 | 텍스트 | 판정 |
|------|------|--------|------|
| `DISCONNECTED` | 빨간색 | "연결 안됨" | ✅ |
| `CONNECTING` | 노란색 | "연결 중..." | ✅ |
| `CONNECTED` | 초록색 | DeviceState 한국어 표시 | ✅ |
| `ERROR` | 빨간색 | "오류" | ✅ |

> **판정: ✅** — CONNECTED 시 DeviceState 한국어 표시 (idle→"대기 중" 등) 우수.

### 2.5 SettingsScreen: 설정 키 노출 현황

#### UI에 노출된 설정 키 (13개)

| 섹션 | 설정 키 | 입력 방식 |
|------|---------|----------|
| 네트워크 | `wifi_ssid`, `wifi_password` | TextField (마스킹) |
| 캐릭터 | `character_name`, `user_nickname` | TextField |
| API 설정 | `openrouter_api_key`, `llm_model`, `whisper_api_key`, `supertone_api_key`, `supertone_voice_id` | TextField (일부 마스킹) |
| 대화 설정 | `proactive_talk_enabled` (Switch), `silence_timeout` (Slider 10~300), `tts_speed` (Slider 0.5~2.0), `tts_pitch_shift` (Slider -12~12) | Switch/Slider |

#### 가이드 25개 중 누락된 설정 키 (14개)

| 누락 키 | 가이드 카테고리 | 타입 | 비고 |
|---------|--------------|------|------|
| `llm_temperature` | LLM | float (0.0~1.0) | AI 창의성 조절 |
| `llm_max_tokens` | LLM | int (100~4000) | 최대 응답 길이 |
| `tts_model` | TTS | string | TTS 모델 선택 |
| `tts_default_style` | TTS | string | 기본 음성 스타일 |
| `tts_pitch_variance` | TTS | float (0.0~2.0) | 음정 변화폭 |
| `stt_language` | STT | string | 인식 언어 |
| `stt_vad_aggressiveness` | STT | int (0~3) | VAD 민감도 |
| `stt_silence_threshold_ms` | STT | int (300~2000) | 무음 판단 시간 |
| `stt_max_recording_seconds` | STT | int (5~120) | 최대 녹음 시간 |
| `proactive_talk_min_delay` | 대화 | int (10~300) | 선제 대화 최소 대기 |
| `proactive_talk_max_delay` | 대화 | int (30~600) | 선제 대화 최대 대기 |
| `context_window_size` | 대화 | int (5~50) | 단기 기억 대화 수 |
| `memory_extraction_interval` | 대화 | int (3~20) | 기억 추출 주기 |
| `evolution_interval` | 대화 | int (5~50) | 캐릭터 진화 주기 |

> **판정: ⚠️** — 25개 중 11개만 매핑 (44%). 14개 키가 AppSettings에도, UI에도 없음.

### 2.6 설정 화면 섹션 구조 비교

| 가이드 권장 섹션 | 현재 구현 | 차이 |
|----------------|----------|------|
| AI 모델 (모델명, 창의성, 최대 토큰) | API 설정에 모델명만 포함 | ⚠️ 독립 섹션 없음, temperature/max_tokens 누락 |
| 캐릭터 (이름, 사용자 호칭) | 캐릭터 (이름, 닉네임) | ✅ 일치 |
| 대화 (선제 대화, 침묵, 최소/최대 대기) | 대화 설정 (선제 대화, 침묵만) | ⚠️ 최소/최대 대기 누락 |
| 음성 (TTS 속도, 음정, STT 언어) | 대화 설정에 TTS만 합쳐짐 | ⚠️ 독립 섹션 없음, STT 누락 |
| API 키 (OpenRouter 등) | API 설정 | ✅ 일치 |
| (가이드에 없음) | 네트워크 (Wi-Fi) | 추가 구현 |

> **판정: ⚠️** — AI 모델/음성 섹션 미분리, 일부 설정 누락.

### 2.7 빈 텍스트 전송 방지

```kotlin
// ChatViewModel.sendMessage()
val text = _inputText.value.trim()
if (text.isEmpty()) return

// ChatInputBar (UI)
enabled = inputText.isNotBlank()  // 전송 버튼 비활성화
```

> **판정: ✅** — ViewModel + UI 이중 방어 적용.

### 2.8 🔴 재연결 로직

**규격 요구사항:**
- 지수 백오프: 2초 → 4초 → 8초 → 16초 → 최대 30초
- 최대 10회 시도
- 재연결 시: 버퍼 초기화, status_request + settings_request 전송, 기존 소켓 정리, "재연결 중..." UI 표시

**현재 구현: 완전 부재**
- `ChatViewModel`에 `connect(address)`, `disconnect()`만 존재
- 자동 재연결 타이머/코루틴 없음
- `ReconnectionManager` 클래스 없음
- 연결 끊김 감지 → 재연결 시도 흐름 없음

> **판정: ❌ Critical** — 연결 끊김 시 수동 복구만 가능.

### 2.9 재연결 시 status_request + settings_request 전송

재연결 로직 자체가 없으므로 자동 전송도 없음.
`IBluetoothRepository`에 `sendStatusRequest()`, `sendSettingsRequest()` 메서드는 정의되어 있으나, 재연결 흐름에서 호출하는 코드 없음.

> **판정: ❌**

### 2.10 설정 전송 방식

현재 방식: **일괄 저장 → 개별 순차 전송**
1. UI 변경 시 `updateSetting()` → 로컬 반영 + `pendingChanges` 축적
2. "저장" 버튼 → `saveAllSettings()` → `for (key, value) in pendingChanges { sendSetting(key, value) }`

> **판정: ⚠️** — 가이드의 `{"type":"setting","key":"...","value":"..."}` 개별 전송 형식에 부합하나, 부분 실패 시 롤백/재시도 처리 없음.

### 2.11 MainActivity 의존성 체인

```
MessageProtocol()
  → BluetoothService(protocol)
    → BluetoothRepository(service)  [implements IBluetoothRepository]
      ├── ChatViewModel(btRepo)
      └── SettingsRepository(btRepo)
            └── SettingsViewModel(settingsRepo, btRepo)
```

> **판정: ✅** — 레이어 구조 올바름. DI 프레임워크 미사용은 현재 규모에서 적절.
> **참고**: `ViewModelProvider.Factory` 미사용으로 구성 변경(화면 회전) 시 ViewModel 재생성 가능성 있음.

### 2.12 NavGraph 네비게이션

- 시작 화면: `"chat"`
- Chat → Settings: `navController.navigate("settings")`
- Settings → Chat: `navController.popBackStack()`
- SettingsScreen에 실제 SettingsViewModel 연결 완료 (placeholder 제거됨)

> **판정: ✅**

---

## Part 3: 추가 발견 사항

### 3.1 파싱 로직 이중 구현

| 위치 | 알 수 없는 타입 처리 | 실제 사용 |
|------|-------------------|----------|
| `MessageProtocol.deserialize()` | `throw IllegalArgumentException` | ✅ 사용됨 |
| `IncomingMessage.fromJson()` | `Unknown(rawJson)` 반환 | ❌ 미사용 (dead code) |

`IncomingMessage.fromJson()`과 `fromJsonOrNull()`이 존재하지만 실제로 호출되지 않음.

### 3.2 AppSettings 기본값 불일치

| 설정 키 | 가이드 기본값 | AppSettings 기본값 | 일치 |
|---------|-------------|-------------------|------|
| `llm_model` | `"google/gemini-2.5-flash-lite"` | `"anthropic/claude-3-haiku"` | ❌ |
| `silence_timeout` | `60` | `60` | ✅ |
| `tts_speed` | `1.0` | `1.0f` | ✅ |
| `tts_pitch_shift` | `0` | `0` | ✅ |
| `proactive_talk_enabled` | `true`(가이드는 빈 문자열) | `true` | ⚠️ |

### 3.3 `BLUETOOTH_ADVERTISE` 권한 누락

가이드에서 Android 12+에 필요하다고 명시한 `BLUETOOTH_ADVERTISE` 권한이 AndroidManifest.xml에 없음.

### 3.4 SettingsScreen 침묵 타임아웃 범위 불일치

| 항목 | 가이드 | 구현 |
|------|-------|------|
| `silence_timeout` 범위 | 10~600초 | 10~300초 (Slider) |

---

## 우선순위별 개선 권고

### 🔴 Critical (서버 연결 시 즉시 문제 발생)

| # | 항목 | 상세 |
|---|------|------|
| C1 | **ping/pong Heartbeat 구현** | `OutgoingMessage.Pong`, `IncomingMessage.Ping` 타입 추가. `MessageProtocol`에 serialize/deserialize 추가. `BluetoothRepository.processReceivedLine()`에서 ping 수신 시 즉시 pong 자동 응답. **미구현 시 서버가 90초 후 연결 강제 해제** |
| C2 | **재연결 로직 구현** | `ReconnectionManager` 또는 ViewModel 내부에 지수 백오프(2s→4s→8s→...→30s max, 10회 max) 구현. 재연결 성공 시 `status_request` + `settings_request` 자동 전송, 버퍼 초기화, 기존 소켓 정리 |
| C3 | **실제 소켓 전송 구현** | `BluetoothRepository.send*()` 메서드에서 `prepareMessage()` 반환값을 실제 블루투스 소켓 `OutputStream`에 write. 현재는 반환값이 버려지는 스텁 상태 |

### 🟠 Major (기능 완성도에 영향)

| # | 항목 | 상세 |
|---|------|------|
| M1 | **설정 키 14개 추가** | `AppSettings`에 `llmTemperature`, `llmMaxTokens`, `ttsModel`, `ttsDefaultStyle`, `ttsPitchVariance`, `sttLanguage`, `sttVadAggressiveness`, `sttSilenceThresholdMs`, `sttMaxRecordingSeconds`, `proactiveTalkMinDelay`, `proactiveTalkMaxDelay`, `contextWindowSize`, `memoryExtractionInterval`, `evolutionInterval` 필드 추가 + `SettingsScreen` UI에 반영 |
| M2 | **스트림 버퍼 처리 (MessageParser) 구현** | RFCOMM 바이트 스트림에서 `\n` 기준 라인 분리. 가이드의 `MessageParser` 패턴 적용 |
| M3 | **`MessageProtocol.deserialize()` 예외 처리 개선** | 알 수 없는 타입에 예외 대신 `IncomingMessage.Unknown` 반환. `IncomingMessage.fromJson()` 재활용 또는 통합 |

### 🟡 Minor (UI/UX 개선)

| # | 항목 | 상세 |
|---|------|------|
| m1 | 캐릭터 아바타 영역 추가 | ChatScreen에 감정 기반 표정/색상 변화 아바타 |
| m2 | 설정 섹션 구조 재편 | 가이드 권장: AI 모델 / 캐릭터 / 대화 / 음성 / API 키 |
| m3 | `BLUETOOTH_ADVERTISE` 권한 추가 | AndroidManifest.xml |
| m4 | `silence_timeout` 범위 수정 | 10~300 → 10~600 |
| m5 | `llm_model` 기본값 수정 | `"anthropic/claude-3-haiku"` → `"google/gemini-2.5-flash-lite"` |

---

## 결론

현재 Android 앱은 **UI 렌더링과 로컬 동작**(채팅 메시지 표시, 설정 화면, 네비게이션)은 잘 구현되어 있으나, **실제 서버 통신에 필수적인 3가지 핵심 기능**(Heartbeat, 재연결, 소켓 전송)이 미구현 상태입니다.

4개 서브팀 병렬 개발의 결과물이 독립적으로는 127개 유닛 테스트를 통과하나, 통합 후 실제 라즈베리파이 서버와 연결하려면 Critical 항목 3건을 반드시 해결해야 합니다.

설정 키는 가이드 25개 중 11개(44%)만 매핑되어 있어, 서버의 모든 설정을 앱에서 제어하려면 14개 키를 추가 구현해야 합니다.
