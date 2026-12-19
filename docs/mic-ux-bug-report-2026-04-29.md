# 마이크 ON/OFF 버튼 UX 버그 보고서

**작성일**: 2026-04-29  
**테스트 환경**: Android 디바이스 (Android 16), EmotionalChat APK, RPi DietPi 서버  
**테스트 방법**: Mobile MCP + 서버 로그 분석 병행  

---

## 📋 요약

EmotionalChat 앱의 마이크 ON/OFF 버튼은 **서버 마이크 모드**와 **안드로이드 마이크 모드** 두 가지를 지원합니다. 테스트 결과 **4개의 심각한 버그**와 **2개의 UX 구조 문제**가 발견되었습니다.

---

## 🔴 BUG-1: 서버 마이크 OFF 후 "듣는 중" 배너가 사라지지 않음

### 심각도: 높음 (High)

### 증상
- 서버 마이크가 ON 상태일 때 상단 TopAppBar에 `● 듣는 중` 표시됨
- 마이크 버튼을 클릭하여 OFF로 전환하면 **마이크 아이콘은 MicOff로 정상 변경**
- 그러나 `● 듣는 중` 배너는 **수 분 이상 지속적으로 표시**
- 서버 재연결 또는 앱 재시작 전까지 배너가 사라지지 않음

### 재현 절차
1. 앱 실행 → EmotionalChat BT 연결 (서버 마이크 모드)
2. 서버 마이크 자동 활성화 → 상단에 `● 듣는 중` 표시 확인
3. 하단 마이크 버튼 탭 (마이크 OFF)
4. 마이크 아이콘: MicOff로 변경됨 ✓
5. 상단 `● 듣는 중` 배너: **계속 표시됨** ✗ (5분 이상 대기해도 변경 없음)

### 근본 원인 분석

**서버 측 (Python orchestrator)**:
```python
# orchestrator.py - _on_mic_control(False) 흐름
async def _on_mic_control(self, enabled: bool) -> None:
    await self._app_state.set_mic(False)          # mic_enabled=False
    await self._ensure_voice_loop_stopped()        # 루프 취소 (finally: pipeline_status("idle") 전송)
    status = self._app_state.to_status_dict()     # ← 문제: state가 여전히 "listening"
    await self._bt_server.send(status)            # state="listening"인 status 전송
```

`_ensure_voice_loop_stopped()`가 voice_loop 취소 후 `AppState._status`를 IDLE로 리셋하지 않음.
`to_status_dict()`는 `self._status.value`(= "listening")를 그대로 반환.

**Android 측**:
```kotlin
// ConnectionStatus.kt
ConnectionState.CONNECTED -> StatusConnected to deviceStatus.state.toDisplayText()
// DeviceState.LISTENING.toDisplayText() → "듣는 중"
```

`status` 메시지를 수신한 Android가 `DeviceStatus.state = LISTENING`으로 업데이트 →
`ConnectionStatus`가 계속 "듣는 중" 표시.

**서버 로그 증거** (16:18:17):
```
mic_control 수신 (ON → OFF)
[voice-loop] 정상 취소됨 (iter=173)
[voice-loop] 종료 reason=cancelled
pipeline_status 전송 (type=idle, 70 bytes)  ← idle 전송됨
status 전송 (67 bytes)  ← state="listening" 포함 (버그)
```

### 수정 방법

```python
# orchestrator.py _on_mic_control() 수정
async def _on_mic_control(self, enabled: bool) -> None:
    await self._app_state.set_mic(enabled)
    if enabled:
        await self._ensure_voice_loop_running()
    else:
        await self._ensure_voice_loop_stopped()
        await self._app_state.set_status(AppStatus.IDLE)  # ← 추가 필요
    status = self._app_state.to_status_dict()   # 이제 state="idle" 반환
    await self._bt_server.send(status)
```

---

## 🔴 BUG-4: 안드로이드 마이크 모드에서 버튼 아이콘이 녹음 상태를 반영하지 않음

### 심각도: 심각 (Critical)

### 증상
- 마이크 소스를 "안드로이드 마이크"로 설정 후 마이크 버튼 탭
- RECORD_AUDIO 권한 요청 → 허용
- 안드로이드 마이크가 **실제로 녹음 중이지만** 버튼은 **"마이크 켜기"(OFF 아이콘) 그대로 유지**
- 사용자는 마이크가 작동 중인지 알 수 없음

### 재현 절차
1. 설정 → 마이크 소스: "안드로이드 마이크" 선택 → 저장
2. 채팅 화면으로 복귀
3. 마이크 버튼 탭 → 권한 다이얼로그 → "앱 사용 중에만 허용"
4. **기대**: 마이크 ON 아이콘 (파란색 마이크) 표시
5. **실제**: 버튼 여전히 MicOff 아이콘 표시 ✗

### 증거
서버 로그에서 오디오 스트림이 실제로 수신됨:
```
type=audio_chunk, seq=14, size=4268 bytes
type=audio_chunk, seq=15, size=4268 bytes
type=audio_chunk, seq=16, size=4268 bytes  ← 녹음 중임이 확인됨
```
그러나 Android UI 버튼은 "마이크 켜기"(OFF 상태) 표시.

### 근본 원인 분석

```kotlin
// ChatScreen.kt - ChatInputBar
IconButton(onClick = onMicToggle) {
    Icon(
        imageVector = if (micEnabled) Icons.Default.Mic else Icons.Default.MicOff,
        contentDescription = if (micEnabled) "마이크 끄기" else "마이크 켜기",
        tint = if (micEnabled) MaterialTheme.colorScheme.primary else Color.Gray
    )
}
// micEnabled = devStatus.micEnabled ← 서버 마이크 상태 (android 모드와 무관)
```

`micEnabled`는 항상 `devStatus.micEnabled`(서버의 마이크 상태)를 사용.
안드로이드 마이크 모드에서 실제 녹음 상태는 `chatViewModel.isAndroidMicRecording`이지만 이를 사용하지 않음.

### 수정 방법

```kotlin
// NavGraph.kt 또는 ChatScreen.kt에서 micSource에 따라 분기
val micSource = chatViewModel.getCurrentMicSource()
val isAndroidRecording by chatViewModel.isAndroidMicRecording.collectAsState()
val serverMicEnabled = devStatus.micEnabled

val effectiveMicEnabled = when (micSource) {
    "android" -> isAndroidRecording
    else -> serverMicEnabled
}

// ChatInputBar에 effectiveMicEnabled 전달
ChatInputBar(
    micEnabled = effectiveMicEnabled,
    ...
)
```

---

## 🟠 BUG-2: 마이크 소스 변경 후 즉각 적용이 안 되고 저장 버튼 클릭 필요

### 심각도: 중간 (Medium)

### 증상
- 설정 화면 최상단에 "마이크 소스" 라디오 버튼 (서버/안드로이드)
- 라디오 버튼을 클릭하면 UI는 즉시 바뀌지만 **실제 동작은 변경되지 않음**
- 설정 화면 **맨 아래까지 스크롤(약 4번)** 해서 "저장" 버튼을 눌러야만 적용됨

### 현재 구조의 문제
```
마이크 소스 라디오 버튼 (화면 최상단)
↓ 스크롤 3~4번
저장 버튼 (화면 최하단)
```

사용자는 라디오 버튼을 선택하면 즉시 반영된다고 생각하지만, 실제로는 2단계 과정이 필요함.

### 수정 방법 (둘 중 하나)
**Option A**: 마이크 소스 변경 시 즉시 로컬 설정에 저장 (별도 저장 불필요)
```kotlin
// 마이크 소스는 서버 전송이 필요 없는 로컬 설정이므로 즉시 저장 가능
onMicSourceChange = { source ->
    settingsRepo.setMicSourceImmediate(source)  // 즉시 반영
}
```

**Option B**: "마이크 소스" 섹션 내에 전용 적용 버튼 추가
```
마이크 소스
  ○ 서버 마이크
  ● 안드로이드 마이크
  [적용]  ← 섹션 내 버튼
```

---

## 🟡 BUG-3: 저장 성공 피드백 시인성 문제

### 심각도: 낮음 (Low)

### 증상
- "저장" 버튼 클릭 후 Snackbar가 코드상 구현되어 있으나 실제 테스트에서 확인이 어려움
- Snackbar가 화면 하단에서 순간적으로 표시되다 사라지는 것으로 추정

### 코드 확인
```kotlin
// SettingsScreen.kt
SaveStatus.SUCCESS -> {
    snackbarHostState.showSnackbar("설정이 저장되었습니다")
    onResetSaveStatus()
}
```

### 권고사항
- Snackbar 지속 시간 증가 (기본 SHORT → LONG)
- 또는 버튼 텍스트를 일시적으로 "저장됨 ✓"로 변경하여 더 명확한 피드백 제공

---

## 🟠 UX-5: 두 마이크 모드 전환 시 상태 충돌 위험

### 심각도: 중간 (Medium)

### 증상
- 서버 마이크가 ON 상태에서 설정에서 "안드로이드 마이크"로 전환 및 저장 후 채팅 복귀
- 서버 마이크: **여전히 ON 상태로 동작 중** (서버에서 voice_loop 실행 중)
- 안드로이드 마이크 버튼 탭 → 안드로이드 마이크도 ON
- **두 마이크 소스가 동시에 서버에 데이터를 전송**할 수 있음

### 권고사항
마이크 소스 전환 시 이전 소스 자동 비활성화:
```kotlin
// 서버 마이크가 켜진 상태에서 android 모드로 전환 시
if (newMicSource == "android" && devStatus.micEnabled) {
    btRepo.sendMicControl(false)  // 서버 마이크 끄기
}
```

---

## 🟡 UX-6: 채팅 화면에서 현재 활성 마이크 모드 표시 없음

### 심각도: 낮음 (Low)

### 증상
- 채팅 화면의 마이크 버튼이 "서버 마이크"와 "안드로이드 마이크" 중 어느 것을 제어하는지 표시하지 않음
- 사용자가 설정에서 바꾼 뒤 채팅으로 돌아와도 현재 마이크 모드를 알 수 없음

### 권고사항
- 마이크 버튼 옆에 소형 레이블 또는 툴팁으로 현재 모드 표시
  예: `🎙️ 서버` / `📱 폰`
- 또는 안드로이드 마이크 모드 시 버튼 색상/모양 변경으로 구분

---

## 📊 발견된 이슈 종합

| ID | 분류 | 심각도 | 영향 | 관련 파일 |
|----|------|--------|------|-----------|
| BUG-1 | 버그 | 🔴 높음 | 서버 마이크 OFF 후 UI 상태 고착 | `orchestrator.py`, `ConnectionStatus.kt` |
| BUG-2 | UX | 🟠 중간 | 마이크 소스 변경 즉시 미반영 | `SettingsViewModel.kt`, `SettingsScreen.kt` |
| BUG-3 | UX | 🟡 낮음 | 저장 성공 Snackbar 시인성 | `SettingsScreen.kt` |
| BUG-4 | 버그 | 🔴 심각 | 안드로이드 마이크 녹음 중 버튼 OFF 표시 | `ChatScreen.kt`, `ChatViewModel.kt`, `NavGraph.kt` |
| UX-5 | UX | 🟠 중간 | 두 마이크 모드 동시 활성화 위험 | `SettingsViewModel.kt`, `ChatViewModel.kt` |
| UX-6 | UX | 🟡 낮음 | 현재 활성 마이크 모드 미표시 | `ChatScreen.kt` |

---

## 🛠️ 수정 우선순위

### 즉시 수정 (P0)
1. **BUG-4**: 안드로이드 마이크 모드 버튼 아이콘 불일치 — 사용자가 녹음 중인지 알 수 없음
2. **BUG-1**: 서버 마이크 OFF 후 "듣는 중" 고착 — 가장 자주 마주치는 버그

### 단기 수정 (P1)
3. **BUG-2**: 마이크 소스 즉시 적용 또는 섹션별 저장 버튼 추가
4. **UX-5**: 마이크 소스 전환 시 이전 모드 자동 비활성화

### 장기 개선 (P2)
5. **BUG-3**: 저장 피드백 시인성 강화
6. **UX-6**: 채팅 화면에 현재 마이크 모드 표시

---

## 📸 테스트 증거 요약

| 상황 | 관찰 결과 |
|------|-----------|
| 서버 마이크 ON → OFF 클릭 | 버튼: MicOff ✓ / 배너: "듣는 중" 유지 ✗ |
| 서버 로그 (16:18:17) | `status(state="listening")` 전송 확인 — 서버가 IDLE 전 listening 상태 전송 |
| 안드로이드 마이크 모드 전환 후 버튼 클릭 | 버튼: 변화 없음 ✗ / 서버: audio_chunk seq=14~17 수신 확인 ✓ |
| 저장 버튼 클릭 | 즉각적 피드백 없음 (Snackbar 미확인) |
