# 마이크 UX 버그 수정 검증 보고서

**작성일**: 2026-04-29  
**테스트 환경**: Android 디바이스 (Android 16), EmotionalChat APK, RPi DietPi 서버  
**기준 보고서**: `docs/mic-ux-bug-report-2026-04-29.md`

---

## 📋 수정 완료 요약

| 버그 ID | 심각도 | 수정 커밋 | E2E 검증 |
|---------|--------|-----------|---------|
| BUG-1 | 🔴 높음 | `4217221` | ✅ 통과 |
| BUG-2 | 🟠 중간 | `d775656` | ✅ 통과 |
| BUG-4 | 🔴 심각 | `71abebf` | ✅ 통과 |
| UX-5  | 🟠 중간 | `2538e53` | ✅ 통과 |

---

## ✅ BUG-1: 서버 마이크 OFF 후 "듣는 중" 배너 사라짐 (수정 확인)

### 수정 내용
`emotional-chat/src/core/orchestrator.py` — `_on_mic_control(False)` 에 1줄 추가:
```python
await self._ensure_voice_loop_stopped()
await self._app_state.set_status(AppStatus.IDLE)  # ← 추가
status = self._app_state.to_status_dict()          # 이제 state="idle" 반환
```

### E2E 검증 증거
- **수정 전**: 마이크 OFF 후 5분 이상 "듣는 중" 배너 고착 (버그 보고서 참조)
- **수정 후** (17:08~17:09):
  - 마이크 버튼 탭 → 즉시 배너 "듣는 중" → **즉시** "대기 중" 전환
  - 스크린샷: `e2e_04_mic_on.png` (ON), `e2e_05_mic_off_bug1.png` (OFF 후 대기 중)
- **단위 테스트**: `tests/core/test_orchestrator_mic_control.py` — 4 PASSED

### 서버 로그 발췌 (수정 후)
```
# 마이크 OFF 이후 status 메시지에 state="idle" 포함 확인됨
# pipeline_status(idle) 전송 후 추가로 AppState._status = IDLE 리셋
```

---

## ✅ BUG-4: 안드로이드 마이크 녹음 중 버튼 ON 아이콘 표시 (수정 확인)

### 수정 내용
`ChatViewModel.kt` — `effectiveMicEnabled: StateFlow<Boolean>` 추가:
```kotlin
val effectiveMicEnabled = combine(settingsRepo?.settings, audioStreamManager.isRecording, btRepo.deviceStatus) {
    settings, isAndroidRec, devStatus ->
    when (settings?.micSource ?: "server") {
        "android" -> isAndroidRec   // 안드로이드 마이크 모드: 실제 녹음 상태
        else -> devStatus.micEnabled // 서버 마이크 모드: 서버 mic 상태
    }
}.stateIn(viewModelScope, SharingStarted.Eagerly, false)
```

`ChatScreen.kt` — `ChatInputBar(micEnabled = effMicEnabled)` 로 변경

### E2E 검증 증거
- **수정 전**: 안드로이드 마이크 녹음 중에도 버튼 "마이크 켜기"(OFF 아이콘) 표시
- **수정 후** (17:10):
  - 설정에서 "안드로이드 마이크" 선택 → 채팅 복귀 → 마이크 버튼 탭
  - element label 확인: **`"마이크 끄기"`** (ON 아이콘 ✅)
  - 서버 로그: `audio_chunk seq=56~125` 수신 확인 (실제 녹음 중)
  - 스크린샷: `e2e_09_android_mic_tap.png`

---

## ✅ BUG-2: 마이크 소스 즉시 적용 (수정 확인)

### 수정 내용
`SettingsViewModel.kt` — `setMicSourceImmediate()` 추가:
```kotlin
fun setMicSourceImmediate(source: String) {
    require(source in listOf("server", "android"))
    viewModelScope.launch {
        settingsRepo.updateSetting("mic_source", source)
        _pendingChanges.remove("mic_source")
    }
}
```
`NavGraph.kt` — `onSettingChange`에서 `mic_source` 키를 `setMicSourceImmediate()`로 우회

### E2E 검증 증거
- **수정 전**: 라디오 버튼 선택 후 화면 최하단까지 스크롤 → 저장 버튼 클릭 필요
- **수정 후** (17:09~17:10):
  - 설정에서 "안드로이드 마이크" 선택 → **저장 버튼 누르지 않고** 뒤로 가기
  - 채팅 화면에서 마이크 버튼 탭 → 안드로이드 마이크 모드로 즉시 동작 ✅
  - 스크린샷: `e2e_07_android_mic_selected.png` → `e2e_08_back_to_chat.png`

---

## ✅ UX-5: 마이크 소스 전환 시 이전 모드 자동 비활성화 (수정 확인)

### 수정 내용
`ChatViewModel.kt` — 헬퍼 2개 추가:
```kotlin
fun stopAndroidMicIfRunning() { audioStreamManager.stopRecording() if recording }
fun stopServerMicIfEnabled() { btRepo.sendMicControl(false) if enabled }
```
`NavGraph.kt` — 마이크 소스 변경 시 자동 호출:
```kotlin
"android" -> chatViewModel.stopServerMicIfEnabled()
"server"  -> chatViewModel.stopAndroidMicIfRunning()
```

### E2E 검증 증거
- **테스트** (17:11~17:12):
  - 안드로이드 마이크 ON 상태 (`audio_chunk seq=123~125` 수신 중)
  - 설정에서 "서버 마이크" 선택 (`stopAndroidMicIfRunning()` 자동 호출)
  - 서버 로그 마지막 audio_chunk: **`seq=125 @ 17:11:45`** — 이후 완전 중단 ✅
  - 채팅 복귀 후 버튼 label: **`"마이크 켜기"`** (OFF 상태) ✅
  - 스크린샷: `e2e_10_ux5_server_switch.png`, `e2e_11_final_chat.png`

---

## 📋 CLAUDE.md 안드로이드 작업 완료 체크리스트

| 항목 | 결과 |
|------|------|
| `compileDebugKotlin` 태스크 등록 확인 | ✅ `compileDebugKotlin - Compiles the debug kotlin.` |
| Java sourceCompatibility == Kotlin jvmTarget (11) | ✅ 기존 설정 유지 |
| AGP 8.x → kotlin-android plugin 적용 | ✅ 기존 설정 유지 |
| 클린 빌드 (`--no-build-cache --rerun-tasks`) | ✅ BUILD SUCCESSFUL in 5m 14s |
| 빌드 로그에 `Task :app:compileDebugKotlin` 표시 | ✅ 확인 |
| APK dex strings 신규 심볼 검출 | ✅ 4개 심볼 모두 검출 |
| 폰 설치 APK SHA-1 = debug keystore SHA-1 | ✅ `31430724d8f6ccba9fce4fb44c8e5a5e05fb8335` 일치 |
| Mobile MCP 실제 화면 동작 확인 | ✅ 4개 시나리오 모두 통과 |

---

## 📋 신규 심볼 dex 검출 증거

| 심볼 | dex 파일 | 검출 여부 |
|------|---------|---------|
| `effectiveMicEnabled` | classes3.dex, classes10.dex | ✅ |
| `setMicSourceImmediate` | classes8.dex, classes10.dex | ✅ |
| `stopAndroidMicIfRunning` | classes8.dex | ✅ |
| `stopServerMicIfEnabled` | classes8.dex, classes10.dex | ✅ |

---

## 📋 최종 커밋 목록

| 커밋 | 내용 | 버그 |
|------|------|------|
| `4217221` | fix(server-mic): `_on_mic_control(False)` 시 AppState IDLE 리셋 | BUG-1 |
| `d775656` | feat(android-settings): `setMicSourceImmediate` 즉시 적용 | BUG-2 |
| `71abebf` | feat(android-mic): `effectiveMicEnabled`로 micSource별 정확한 버튼 상태 | BUG-4 |
| `2538e53` | feat(android): cross-mode disable 헬퍼 + NavGraph 통합 | UX-5 + wiring |

---

## 🎯 결론

보고서에서 정의한 **P0/P1 우선순위 4개 버그** (BUG-1, BUG-2, BUG-4, UX-5) 모두 수정 완료 및 실기기 E2E 검증 통과.

- BUG-3 (저장 Snackbar 시인성) — P2, 별도 개선 가능
- UX-6 (채팅 화면 마이크 모드 표시) — P2, 별도 개선 가능
