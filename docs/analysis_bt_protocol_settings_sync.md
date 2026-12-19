# BluetoothProtocol 설정 동기화 분석 보고서

**작성일**: 2026-03-11
**분석 대상**: EmotionalChat 서버(RPi) ↔ 안드로이드 앱 간 블루투스 설정 동기화

---

## 1. 프로토콜 메시지 타입 목록 (설정 관련)

### Android → RPi (앱이 서버로 보내는 메시지)

| 메시지 타입 | 파일 위치 | 용도 |
|-----------|---------|------|
| `setting` | `protocol.py:19`, `MessageProtocol.kt:42-46` | 개별 설정 변경 (key, value) |
| `settings_request` | `protocol.py:24`, `MessageProtocol.kt:63-65` | 서버에서 전체 설정 조회 요청 |
| `wifi_config` | `protocol.py:22`, `MessageProtocol.kt:55-59` | Wi-Fi SSID/비밀번호 설정 |

### RPi → Android (서버가 앱으로 보내는 메시지)

| 메시지 타입 | 파일 위치 | 용도 |
|-----------|---------|------|
| `setting_ack` | `protocol.py:29`, `MessageProtocol.kt:114-118` | 개별 설정 변경 확인 응답 (success 포함) |
| `settings_response` | `protocol.py:31`, `MessageProtocol.kt:123-127` | 전체 설정 응답 (flat dict) |

### 설정 관련 키 목록 (BT_KEY_MAP, config.py:96-128)

서버에 정의된 BT 설정 키:

```
API 키: openrouter_api_key, whisper_api_key, supertone_api_key
LLM: llm_model, llm_temperature, llm_max_tokens
캐릭터: character_name, user_nickname
TTS: supertone_voice_id, tts_model, tts_default_style, tts_speed, tts_pitch_shift, tts_pitch_variance
STT: stt_language, stt_vad_aggressiveness, stt_silence_threshold_ms, stt_max_recording_seconds, whisper_model
대화: silence_timeout, proactive_talk_enabled, proactive_talk_min_delay, proactive_talk_max_delay,
      context_window_size, memory_extraction_interval, evolution_interval
```

**서버 BT_KEY_MAP에는 있지만 AppSettings.fromMap()에서 매핑 없는 키**:
- `whisper_model` (서버: `stt.model`) → AppSettings에 없음

**AppSettings.toMap()에 있지만 서버 BT_KEY_MAP에 없는 키**:
- `wifi_ssid`, `wifi_password` → `wifi_config` 타입으로 별도 전송됨 (정상)

---

## 2. 설정 동기화 흐름

### 2-1. 연결 시 설정 로드 (앱 → 서버 요청)

```
[앱: BluetoothRepository.startInitialization()]
  └→ sendStatusRequest()      # status_request 전송
  └→ sendSettingsRequest()    # settings_request 전송 (즉시)

[서버: ConversationOrchestrator._on_settings_request()]
  └→ config.get_settings_for_bt()    # BT_KEY_MAP 기반 flat dict 생성
  └→ bt_server.send(settings_response)  # 앱에 전송

[앱: BluetoothRepository.processIncomingMessage()]
  └→ SettingsResponse 수신 → _settingsResponse.emit()
  └→ SettingsViewModel.init { btRepo.settingsResponse.collect }
       └→ settingsRepo.applyRemoteSettings(remoteSettings)
            └→ _settings.value = AppSettings.fromMap(settings.values)
```

**핵심**: 연결 직후 앱은 항상 서버에 `settings_request`를 전송하고, 서버 응답으로 로컬 설정을 전체 교체(`applyRemoteSettings`)한다.

### 2-2. 앱에서 설정 변경 시 (앱 → 서버 전송)

```
[사용자: SettingsScreen에서 값 변경]
  └→ SettingsViewModel.updateSetting(key, value)
       └→ settingsRepo.updateSetting()  # 로컬 즉시 반영
       └→ _pendingChanges[key] = value  # 변경 큐에 추가만 (서버 미전송)

[사용자: "저장" 버튼 클릭]
  └→ SettingsViewModel.saveAllSettings()
       └→ wifi_ssid/wifi_password → btRepo.sendWifiConfig()
       └→ 나머지 키 → settingsRepo.saveSetting(key, value)
            └→ btRepo.sendSetting(key, value)
                 └→ {"type": "setting", "key": key, "value": value} 전송

[서버: ConversationOrchestrator._on_setting()]
  └→ config.apply_bt_setting(key, value)  # settings.json 저장
  └→ bt_server.send(setting_ack)           # 성공/실패 응답
  └→ _apply_live_setting(key, value)       # 실행 중인 모듈 즉시 반영
```

**핵심**: 앱에서 설정 변경 시 **즉시 전송이 아님**. `pendingChanges`에 누적되었다가 명시적으로 저장 버튼을 눌러야 전송된다.

### 2-3. 서버에서 설정 변경 시 (서버 → 앱 알림)

**서버는 설정 변경 시 앱에 Push 알림을 보내지 않는다.**

`ConversationOrchestrator._on_setting()`에서 앱이 설정을 변경하면 `setting_ack`로 성공 여부만 응답할 뿐, 서버가 독자적으로 설정을 바꿨을 때 앱에 알리는 메커니즘이 없다.

---

## 3. 서버-앱 간 설정 불일치 원인

### 문제 1: `applyRemoteSettings`가 로컬 변경사항을 전체 덮어씀

**파일**: `SettingsRepository.kt:77-79`

```kotlin
fun applyRemoteSettings(settings: Settings) {
    _settings.value = AppSettings.fromMap(settings.values)  // 전체 교체!
}
```

`AppSettings.fromMap()`은 전달된 map에 없는 키는 기본값으로 설정한다 (`AppSettings.kt:103-135`). 서버가 특정 키를 누락한 `settings_response`를 보내면 해당 설정은 기본값으로 리셋된다.

서버의 `config.get_settings_for_bt()`는 `BT_KEY_MAP`에 정의된 키만 포함하며, `wifi_ssid`, `wifi_password`는 포함하지 않는다. 따라서 연결 시마다 앱의 `wifiSsid`, `wifiPassword`는 기본값(빈 문자열)으로 리셋될 수 있다.

### 문제 2: `whisper_model` 키 불일치

**서버 파일**: `config.py:120`
```python
"whisper_model": ("stt", "model"),
```

**앱 파일**: `AppSettings.kt` (없음)

서버 `settings_response`에 `whisper_model` 값이 포함되어 전송되지만, 앱 `AppSettings.fromMap()`에서 해당 키가 없어 무시된다. 서버에서 이 설정을 변경해도 앱에 표시되지 않는다.

### 문제 3: 설정 저장 시 지연 동기화 (pending 방식)

**파일**: `SettingsViewModel.kt:134-138`

```kotlin
fun updateSetting(key: String, value: String) {
    settingsRepo.updateSetting(key, value)   // 로컬만 반영
    _pendingChanges[key] = value             // 큐에 추가
    // 서버 전송 없음! saveAllSettings() 호출 시 전송됨
}
```

앱에서 설정을 변경해도 즉시 서버에 전달되지 않는다. 저장 버튼을 누르기 전에 앱이 종료되거나 연결이 끊기면 변경사항이 서버에 반영되지 않는다.

### 문제 4: 서버 단독 설정 파일(character.json, persona.json, user_profile.json)은 동기화 불가

**파일**: `config.py:164-171`

서버의 설정 구조는 4개 JSON 파일로 나뉜다:
- `settings.json` → `get_settings_for_bt()`로 앱과 동기화됨
- `character.json` → 앱과 동기화 불가 (BT_KEY_MAP에 없음)
- `persona.json` → 앱과 동기화 불가
- `user_profile.json` → 앱과 동기화 불가

`character_name` 설정은 `settings.json`의 `character.name`에 저장되지만, `character.json`의 동일 필드와는 별도로 관리된다. `_apply_live_setting()`에서 `character_name` 수신 시 `self._char_mgr._data["name"]`(character.json)을 업데이트하지만, `settings.json`과 중복 저장될 수 있다.

**파일**: `orchestrator.py:410-412`
```python
elif key == "character_name":
    self._char_mgr._data["name"] = str(value)
    self._char_mgr.save()  # character.json 저장
```

`apply_bt_setting()`도 동시에 호출되어 `settings.json`에도 저장 → 같은 값이 두 파일에 중복 기록됨.

### 문제 5: 연결 재시도 시 settings_request 재전송으로 인한 덮어쓰기

**파일**: `BluetoothRepository.kt:103-108` (onReconnected 콜백)

```kotlin
onReconnected = {
    scope.launch {
        messageParser.reset()
        startReceiveLoop()
        startInitialization()  // sendStatusRequest + sendSettingsRequest 재전송!
    }
}
```

재연결할 때마다 `startInitialization()`이 호출되어 `settings_request`를 재전송한다. 서버 응답으로 `applyRemoteSettings()`가 다시 호출되어 앱에서 변경하고 아직 저장 안 한 `pendingChanges`가 서버의 이전 값으로 덮어씌워진다.

---

## 4. 구체적 문제 코드 위치

| 문제 | 파일 | 라인 |
|-----|------|------|
| applyRemoteSettings 전체 덮어쓰기 | `android/.../data/repository/SettingsRepository.kt` | 77-79 |
| wifi_ssid/password가 settings_response에 미포함 | `emotional-chat/src/core/config.py` | 242-248 (BT_KEY_MAP에 network 섹션 없음) |
| whisper_model 키 앱 미지원 | `android/.../data/model/AppSettings.kt` | 전체 (fromMap에 없음) |
| updateSetting이 pending 방식 | `android/.../viewmodel/SettingsViewModel.kt` | 134-138 |
| 재연결 시 settings_request 재전송 | `android/.../bluetooth/BluetoothRepository.kt` | 103-108 |
| character_name 이중 저장 (settings.json + character.json) | `emotional-chat/src/core/orchestrator.py` | 363-372, 410-412 |
| 서버 push 알림 없음 (단방향 동기화) | `emotional-chat/src/core/orchestrator.py` | 393-398 (_on_settings_request만 존재) |

---

## 5. 요약

### 설계 철학

- **앱 → 서버**: 연결 시 `settings_request`, 변경 시 `setting` (저장 버튼 클릭 시)
- **서버 → 앱**: 연결 시 `settings_response` (요청에 대한 응답만, Push 없음)
- **단방향 동기화**: 서버가 설정을 독자적으로 변경해도 앱에 알리지 않음

### 현재 동작하는 기능

1. 연결 시 앱이 서버에 전체 설정 요청 → 서버 응답으로 앱 설정 초기화
2. 앱에서 설정 변경 후 저장 → 서버에 개별 `setting` 메시지 전송
3. 서버가 `setting_ack`로 성공/실패 응답
4. 서버가 즉시 런타임 설정 반영 (`_apply_live_setting`)

### 핵심 불일치 원인

1. `applyRemoteSettings()`가 현재 앱 설정을 전체 교체하므로, 서버가 누락한 키(wifi_ssid 등)는 기본값으로 리셋됨
2. `pendingChanges` 패턴으로 인해 재연결 시 서버 값으로 덮어쓰여 미저장 변경사항 소실
3. `whisper_model` 키가 서버-앱 간 불일치
