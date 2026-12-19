# Android 설정 저장 및 서버 전송 흐름 분석

## 1. 설정 저장 → 서버 전송 흐름

### 1-1. 사용자 입력 → 로컬 저장 (pendingChanges)

```
SettingsScreen (UI)
  └─ onValueChange 콜백 호출 (예: "user_nickname" 입력)
       └─ onSettingChange("user_nickname", "홍길동")
            └─ SettingsViewModel.updateSetting("user_nickname", "홍길동")
                 ├─ SettingsRepository.updateSetting("user_nickname", "홍길동")
                 │    └─ _settings StateFlow 즉시 업데이트 (메모리)
                 └─ _pendingChanges["user_nickname"] = "홍길동"  ← 임시 보관
```

- **저장 위치**: 메모리(StateFlow)에만 저장. 이 시점에서는 서버 전송 없음.
- `pendingChanges`: 아직 서버로 보내지 않은 변경사항 임시 저장 Map.

### 1-2. "저장" 버튼 탭 → 서버 전송

```
SettingsScreen
  └─ "저장" 버튼 탭 → onSave()
       └─ SettingsViewModel.saveAllSettings()
            ├─ wifi_ssid / wifi_password → btRepo.sendWifiConfig(ssid, password)
            │    └─ Bluetooth JSON: {"type":"wifi_config","ssid":"...","password":"..."}
            └─ 나머지 설정 (character_name, user_nickname 포함) →
                 settingsRepo.saveSetting(key, value) (개별 순차 전송)
                      └─ btRepo.sendSetting(key, value)
                           └─ Bluetooth JSON: {"type":"setting","key":"user_nickname","value":"홍길동"}
```

- **전송 방식**: 각 설정값이 `{"type":"setting","key":"...","value":"..."}` 형태의 JSON으로 블루투스 전송.
- **Wi-Fi 전용**: `wifi_ssid`, `wifi_password`는 `{"type":"wifi_config",...}` 타입으로 별도 전송.
- **중요**: 저장 버튼을 눌러야만 서버로 전송됨. 입력 중 실시간 전송 없음.

### 1-3. 연결 시 자동 설정 요청

```
BluetoothRepository.connect(address)
  └─ reconnectionManager.onConnected()
       └─ startInitialization()
            ├─ sendStatusRequest()   → {"type":"status_request"}
            └─ sendSettingsRequest() → {"type":"settings_request"}
```

- **연결 즉시 자동**: 블루투스 연결 성공 시 초기화 단계에서 서버에 전체 설정을 요청함.
- 재연결 시에도 동일하게 자동 수행.

### 1-4. 서버 응답 → 앱 반영

```
서버 → {"type":"settings_response","settings":{...}}
  └─ BluetoothRepository.processIncomingMessage()
       └─ _settingsResponse.emit(Settings(values = message.settings))
            └─ SettingsViewModel.init { btRepo.settingsResponse.collect { ... } }
                 └─ settingsRepo.applyRemoteSettings(remoteSettings)
                      └─ _settings StateFlow 업데이트 → UI 자동 반영
```

---

## 2. 기본값 목록 (코드에서 발견된 값)

### Android AppSettings.kt 기본값

| 설정 키 | 기본값 |
|--------|--------|
| `openrouter_api_key` | `""` (빈 문자열) |
| `whisper_api_key` | `""` |
| `supertone_api_key` | `""` |
| `supertone_voice_id` | `""` |
| `llm_model` | `"anthropic/claude-3-haiku"` |
| `character_name` | `""` (빈 문자열) |
| `user_nickname` | `""` (빈 문자열) |
| `tts_speed` | `1.0f` |
| `tts_pitch_shift` | `0` |
| `silence_timeout` | `60` (초) |
| `proactive_talk_enabled` | `true` |
| `llm_temperature` | `0.8f` |
| `llm_max_tokens` | `500` (DEFAULT_LLM_MAX_TOKENS) |
| `tts_model` | `"sona_speech_2"` |
| `tts_default_style` | `"neutral"` |
| `tts_pitch_variance` | `1.0f` |
| `stt_language` | `"ko"` |
| `stt_vad_aggressiveness` | `2` |
| `stt_silence_threshold_ms` | `800` (DEFAULT_STT_SILENCE_THRESHOLD_MS) |
| `stt_max_recording_seconds` | `30` |
| `proactive_talk_min_delay` | `30` (DEFAULT_PROACTIVE_TALK_MIN_DELAY) |
| `proactive_talk_max_delay` | `120` |
| `context_window_size` | `20` |
| `memory_extraction_interval` | `5` |
| `evolution_interval` | `10` |

### 서버 config.py DEFAULT_SETTINGS 기본값 (주요 항목)

| 항목 | 기본값 |
|------|--------|
| `character.name` | `""` |
| `character.user_nickname` | `""` |
| `llm.model` | `"anthropic/claude-3-haiku"` |
| `llm.temperature` | `0.8` |
| `llm.max_tokens` | `500` |
| `tts.speed` | `1.0` |
| `tts.pitch_shift` | `0` |
| `tts.model` | `"sona_speech_2"` |
| `tts.default_style` | `"neutral"` |
| `stt.language` | `"ko"` |
| `stt.vad_aggressiveness` | `2` |
| `stt.silence_threshold_ms` | `800` |
| `conversation.silence_timeout_seconds` | `60` |
| `conversation.proactive_talk_enabled` | `true` |
| `conversation.proactive_talk_min_delay` | `30` |

---

## 3. 서버와의 설정 동기화 방식

### 동기화 흐름 요약

| 시점 | 방향 | 메커니즘 |
|------|------|---------|
| 블루투스 연결 직후 | 앱 → 서버 | `settings_request` 자동 전송 |
| 연결 직후 | 서버 → 앱 | `settings_response`로 전체 설정 반환 |
| 사용자 설정 저장 | 앱 → 서버 | `setting` 타입 개별 메시지 전송 |
| 서버 적용 결과 | 서버 → 앱 | `setting_ack` 응답 (success/failure) |
| "디바이스에서 로드" 버튼 | 앱 → 서버 | `settings_request` 수동 전송 |

### 서버 측 설정 처리 (orchestrator.py)

1. `setting` 메시지 수신 시:
   - `config.apply_bt_setting(key, value)` 로 `settings.json` 파일에 영구 저장
   - `_apply_live_setting(key, value)` 로 실행 중인 모듈에 즉시 반영
   - `setting_ack` 응답 전송

2. `settings_request` 수신 시:
   - `config.get_settings_for_bt()` 로 flat dict 생성
   - `settings_response` 메시지로 전체 설정 전송

3. `character_name` 변경 시: `char_mgr._data["name"]` 업데이트 후 `char_mgr.save()` (character.json 저장)
4. `user_nickname` 변경 시: `user_profile.update_nickname(value)` (user_profile.json 저장)

---

## 4. 발견된 문제점

### 문제 1: 설정이 앱 로컬에만 저장되며 영구 보존 없음

- `SettingsRepository`는 메모리(`MutableStateFlow`)만 사용.
- **SharedPreferences나 Room DB가 전혀 없음.**
- 앱을 재시작하면 모든 설정이 초기화(`AppSettings()` 기본값)되고, 블루투스 연결 후 `settings_request`를 통해 서버에서 다시 받아옴.
- 즉, 앱이 오프라인(서버 미연결) 상태로 종료되면 로컬 설정 복원 불가.

### 문제 2: toSettingPairs()와 toMap()의 불일치

- `AppSettings.toSettingPairs()`는 wifi 관련 키(`wifi_ssid`, `wifi_password`)를 포함하지 않음.
- `AppSettings.toMap()`은 wifi 관련 키를 포함함.
- `SettingsRepository.updateSetting()`은 `toMap()`을 사용하므로 wifi 키 변환 가능.
- 그러나 `toSettingPairs()`는 현재 사용되지 않는 것으로 보이며, 둘의 목적이 분리되어 있어 혼동 가능.

### 문제 3: saveAllSettings()의 중복 업데이트

- `saveAllSettings()` 내부에서 `settingsRepo.saveSetting(key, value)` 호출.
- `saveSetting()`은 내부적으로 `updateSetting()`을 먼저 호출 → 이미 `updateSetting()`이 호출된 상태이므로 같은 값을 두 번 설정.
- 기능상 문제는 없으나 불필요한 StateFlow emit 발생.

### 문제 4: character_name 서버 적용 시 settings.json과 character.json 이중 저장

- `_on_setting("character_name", ...)` 처리 시:
  - `config.apply_bt_setting()` → `settings.json`의 `character.name` 저장
  - `_apply_live_setting()` → `char_mgr._data["name"]` + `char_mgr.save()` → `character.json`에도 저장
- `settings.json`과 `character.json`이 모두 `character_name`을 관리하여 소스가 중복됨.
- 재시작 시 `character.json`이 우선 사용되는지 `settings.json`이 우선인지 명확하지 않아 불일치 위험 있음.

### 문제 5: settings_request 응답에 wifi_ssid/wifi_password 미포함

- `config.get_settings_for_bt()`는 `BT_KEY_MAP`에 있는 키만 반환.
- `BT_KEY_MAP`에는 `wifi_ssid`, `wifi_password`가 없음.
- 따라서 앱이 연결 후 서버로부터 받는 `settings_response`에는 Wi-Fi 정보가 포함되지 않음.
- 이는 의도된 설계일 수 있으나(보안상 비밀번호 전송 방지), `AppSettings.fromMap()`에서 wifi 필드가 기본값(`""`)으로 남게 됨.
