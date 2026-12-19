# Android EmotionalChat 앱 - 마이크/음성 파이프라인 이슈 분석 보고서

> **작성일:** 2026-03-11
> **분석 대상:** Android EmotionalChat 앱 + emotional-chat 서버
> **상황:** 마이크 버튼 탭 시 앱에서 아무 피드백 없음
> **결론:** 안드로이드 앱 + 서버 양쪽 모두 수정 필요

---

## 0. 핵심 결론: 앱과 서버 양쪽 모두 수정 필요

### 안드로이드 앱 측 문제 (3건)

| # | 이슈 | 심각도 | 설명 |
|---|------|--------|------|
| A-1 | **낙관적 UI 업데이트 없음** | 🔴 CRITICAL | `toggleMic()` 호출 시 로컬 `micEnabled` 즉시 변경하는 로직 자체가 없음. `BluetoothRepository`에 `updateMicEnabled()` 메서드도 존재하지 않음. 서버 Status에 100% 의존하는 구조. |
| A-2 | **녹음/처리 중 시각적 피드백 없음** | 🟠 HIGH | 마이크 ON 후 서버가 30초간 녹음→STT→LLM 처리하는 동안 앱에 "듣는 중", "처리 중" 등 어떤 표시도 없음. `DeviceState` enum에 LISTENING/THINKING 등이 정의되어 있으나 활용하는 UI 미구현. |
| A-3 | **마이크 상태 동기화 메서드 부재** | 🟠 HIGH | `DeviceStatus`가 data class여서 불변이고, `BluetoothRepository`에 마이크 상태만 개별 업데이트하는 메서드가 없음. 전체 Status 메시지 수신 시에만 갱신 가능. |

### 서버 측 문제 (2건)

| # | 이슈 | 심각도 | 설명 |
|---|------|--------|------|
| S-1 | **mic_control 후 Status 미전송** | 🔴 CRITICAL | `_on_mic_control()` 처리 후 앱에 변경된 상태를 알려주지 않음. 앱이 상태 동기화할 수 없음. |
| S-2 | **webrtcvad 미설치** | 🟡 MEDIUM | VAD 비활성으로 항상 30초 전체 녹음. 발화 종료 감지 불가. |

### 수정 순서 권장

1. **앱 A-1 + A-3**: `toggleMic()` 즉시 로컬 상태 변경 → 마이크 아이콘 즉시 토글
2. **서버 S-1**: `_on_mic_control()` 후 Status 전송 → 앱 상태 서버와 동기화
3. **앱 A-2**: 녹음/처리 중 시각적 표시 → ConnectionStatus 영역에 DeviceState 표시
4. **서버 S-2**: webrtcvad 설치 → 발화 종료 즉시 STT 전달 (30초 → ~3초)

---

## 1. 서버 로그 기반 사실 확인

### 서버는 정상 동작함

서버 로그(`logs/app.log`)에서 확인된 실제 동작 기록:

```
12:30:20 - mic_control ON 수신 (1회차)
12:30:20 - AudioRecorder 녹음 시작 (16kHz)
12:30:22 - mic_control ON 수신 (2회차) ← 사용자가 반복 탭
12:30:23 - mic_control ON 수신 (3회차)
12:30:24 - mic_control ON 수신 (4회차)
12:30:27 - mic_control ON 수신 (5회차)
12:30:57 - 녹음 완료: 1000 프레임, 30초
12:31:00 - Whisper STT 전사: "이 영상은 유료광고를 포함하고 있습니다."
12:31:00 - voice_transcript 전송 (115 bytes) ← 앱에 전사 결과 전송
12:31:02 - chat_response 전송 (135 bytes)   ← 앱에 LLM 응답 전송
12:31:02 - TTS 요청: "앗, 그렇군요!..." (happy)
12:31:06 - TTS 응답 수신 (192,570 bytes WAV)
12:31:06 - 오디오 재생 시작 (4.0초) ← 이어폰으로 음성 출력
12:31:10 - 음성 채팅 응답 완료
```

**핵심:** 서버의 전체 파이프라인(마이크→STT→LLM→TTS→스피커)은 정상 동작하며, `voice_transcript`와 `chat_response` 모두 앱으로 전송 완료됨.

---

## 2. 발견된 이슈 목록

### Issue #1: 마이크 버튼 상태가 영원히 업데이트되지 않음 (CRITICAL)

**심각도:** 🔴 CRITICAL
**영향:** 사용자가 마이크 ON/OFF 상태를 전혀 알 수 없음

#### 현상

사용자가 마이크 버튼을 5회 연속 탭했지만 **서버 로그에는 모두 `enabled: true`로 수신됨**.
이는 앱의 `micEnabled` 상태가 한 번도 `true`로 변경되지 않았음을 의미함.

```
12:30:20 - mic_control: enabled=true  (1회차: !false = true)
12:30:22 - mic_control: enabled=true  (2회차: !false = true ← 여전히 false)
12:30:23 - mic_control: enabled=true  (3회차: !false = true ← 여전히 false)
12:30:24 - mic_control: enabled=true  (4회차: !false = true ← 여전히 false)
12:30:27 - mic_control: enabled=true  (5회차: !false = true ← 여전히 false)
```

toggle이 아니라 **항상 true만 전송**된다는 것은, `deviceStatus.micEnabled`가 절대 `true`로 변하지 않는다는 증거.

#### 근본 원인

마이크 상태(`DeviceStatus.micEnabled`)는 **서버의 `status` 타입 메시지**에 의해서만 업데이트됨.
그러나 서버의 `_on_mic_control()` 핸들러는 마이크 상태 변경 후 **`status` 메시지를 전송하지 않음**.

**결과:** 앱은 영원히 `micEnabled = false` 상태에 머무름.

#### 관련 코드

**앱 - ChatViewModel.kt (라인 116-128):**
```kotlin
fun toggleMic() {
    val currentMicEnabled = btRepo.deviceStatus.value.micEnabled  // ← 항상 false
    viewModelScope.launch {
        val result = btRepo.sendMicControl(!currentMicEnabled)  // ← 항상 true 전송
        // ❌ 여기서 UI 상태를 변경하지 않음
        // ❌ 서버의 Status 메시지가 올 때까지 무한 대기
    }
}
```

**앱 - BluetoothRepository.kt (라인 529-533):**
```kotlin
is IncomingMessage.Status -> {
    _deviceStatus.value = DeviceStatus.fromStatusMessage(msg)
    // ← micEnabled는 여기서만 업데이트됨
    // ← 서버가 Status 메시지를 보내야만 동작
}
```

**서버 - orchestrator.py (라인 439-458):**
```python
async def _on_mic_control(self, enabled: bool) -> None:
    await self._app_state.set_mic(enabled)
    logger.info("마이크 상태 변경: %s", "ON" if enabled else "OFF")
    if enabled:
        # 음성 루프 시작...
    else:
        # 음성 루프 중지...
    # ❌ Status 메시지 전송 없음!
```

#### 해결 방안

**방안 A (권장 - 앱 측 수정):** `toggleMic()` 직후 낙관적 UI 업데이트
```kotlin
fun toggleMic() {
    val currentMicEnabled = btRepo.deviceStatus.value.micEnabled
    // 즉시 UI 업데이트 (낙관적)
    btRepo.updateMicEnabled(!currentMicEnabled)
    viewModelScope.launch {
        val result = btRepo.sendMicControl(!currentMicEnabled)
        if (result.isFailure) {
            // 실패 시 롤백
            btRepo.updateMicEnabled(currentMicEnabled)
        }
    }
}
```

**방안 B (서버 측 수정):** `_on_mic_control()` 후 Status 메시지 즉시 전송
```python
async def _on_mic_control(self, enabled: bool) -> None:
    await self._app_state.set_mic(enabled)
    # ... 파이프라인 시작/중지 ...
    # Status 메시지 즉시 전송
    status = self._app_state.to_status_dict()
    await self._bt_server.send(status)
```

**방안 C (둘 다):** A + B 병행 (최적)

---

### Issue #2: mic_control 반복 전송으로 voice_loop 충돌 (HIGH)

**심각도:** 🟠 HIGH
**영향:** 음성 녹음이 비정상적으로 중단/재시작됨

#### 현상

사용자가 버튼을 5회 탭하는 동안 서버에서:
```
12:30:20 - 녹음 시작 (1회차)
12:30:22 - 녹음 중지 (63 프레임) → 녹음 시작 (2회차)
12:30:23 - 녹음 중지 (41 프레임) → 녹음 시작 (3회차)
12:30:24 - 녹음 중지 (35 프레임) → 녹음 시작 (4회차)
12:30:27 - 녹음 중지 (95 프레임) → 녹음 시작 (5회차)
```

5개의 mic_control ON이 연속으로 도착하면서, 매번 기존 voice_loop를 취소하고 새로 시작함.
짧은 녹음(35~95 프레임 = 1~3초)이 반복되어 STT에 의미 있는 오디오가 전달되지 않음.

#### 근본 원인

Issue #1로 인해 앱은 `micEnabled`가 항상 `false`이므로, 버튼을 누를 때마다 `mic_control: true`를 전송.
서버는 매번 voice_loop를 취소하고 재시작.

#### 해결

Issue #1이 해결되면 자연스럽게 해결됨 (toggle이 정상 동작하면 ON/OFF가 번갈아 전송).

---

### Issue #3: webrtcvad 미설치로 VAD 비활성 (MEDIUM)

**심각도:** 🟡 MEDIUM
**영향:** 마이크 ON 시 항상 30초 전체 녹음 후 STT 전송

#### 현상

```
12:30:27 - 녹음 시작
12:30:57 - 녹음 완료: 1000 프레임, 30.0초  ← 항상 최대 시간(30초)까지 녹음
```

VAD(Voice Activity Detection)가 없으므로, 모든 프레임을 음성으로 간주하여 `max_recording_seconds=30`까지 녹음 후 STT에 전달.

#### 근본 원인

```
12:28:47 [WARNING] src.audio.recorder: webrtcvad 미설치. VAD 없이 동작합니다.
```

`webrtcvad` 패키지가 서버에 설치되지 않음.

#### 해결

```bash
sudo pip install webrtcvad-wheels  # 또는 webrtcvad
```

설치 후 서버 재시작하면 VAD가 활성화되어, 발화 종료 감지 시(800ms 침묵) 즉시 STT로 전달.

---

### Issue #4: STT가 배경 소음을 전사함 (LOW)

**심각도:** 🟢 LOW
**영향:** 의도하지 않은 텍스트가 채팅에 추가됨

#### 현상

```
12:31:00 - 음성 전사: "이 영상은 유료광고를 포함하고 있습니다."
12:31:42 - 음성 전사: ". . ."
```

사용자가 "테스트"라고 말했지만, Whisper API는 주변 소음(TV/유튜브)을 전사.
이는 VAD 미활성(Issue #3)으로 30초간 녹음된 오디오에 배경 소음이 포함되었기 때문.

#### 해결

Issue #3(webrtcvad 설치)이 해결되면 발화 구간만 캡처하므로 크게 개선됨.

---

## 3. 정상 동작 확인된 항목

| 항목 | 파일 | 상태 |
|------|------|------|
| mic_control 메시지 전송 | `ChatViewModel.kt:116-128` | ✅ 정상 |
| mic_control 메시지 형식 | `MessageProtocol.kt` | ✅ 정상 |
| voice_transcript 파싱 | `MessageProtocol.kt:128-131` | ✅ 정상 |
| voice_transcript 핸들러 | `BluetoothRepository.kt:575-583` | ✅ 정상 |
| chat_response 파싱 | `MessageProtocol.kt:110-113` | ✅ 정상 |
| chat_response 핸들러 | `BluetoothRepository.kt:536-545` | ✅ 정상 |
| ChatMessage 변환 | `ChatMessage.kt:21-30` | ✅ 정상 |
| ChatScreen 렌더링 | `ChatScreen.kt:117-122` | ✅ 정상 |
| 모든 메시지 핸들러 존재 | `BluetoothRepository.kt:520-619` | ✅ 11종 완비 |
| 서버 STT 파이프라인 | `orchestrator.py` | ✅ 정상 |
| 서버 TTS 파이프라인 | `orchestrator.py` | ✅ 정상 |
| 서버 오디오 재생 | `player.py` | ✅ 정상 |

---

## 4. 수정 우선순위

### 안드로이드 앱 수정 (개발 담당자 액션 필요)

| 순위 | 이슈 ID | 이슈 | 수정 파일 | 수정 내용 |
|------|---------|------|---------|----------|
| **1** | A-1, A-3 | 마이크 버튼 즉시 토글 | `ChatViewModel.kt`, `BluetoothRepository.kt` | `toggleMic()` 호출 시 `deviceStatus.micEnabled`를 즉시 로컬 변경. `BluetoothRepository`에 `updateMicEnabled(Boolean)` 메서드 추가 필요. |
| **2** | A-2 | 녹음/처리 중 시각적 피드백 | `ChatScreen.kt` 또는 `ConnectionStatus.kt` | 마이크 ON 상태에서 "듣는 중..." 등 애니메이션/텍스트 표시. `DeviceState.LISTENING/THINKING/SPEAKING` 활용. |

**A-1 구현 가이드:**

```kotlin
// BluetoothRepository.kt에 추가
fun updateMicEnabled(enabled: Boolean) {
    _deviceStatus.value = _deviceStatus.value.copy(micEnabled = enabled)
}

// ChatViewModel.kt toggleMic() 수정
fun toggleMic() {
    val currentMicEnabled = btRepo.deviceStatus.value.micEnabled
    // 즉시 UI 반영 (낙관적 업데이트)
    btRepo.updateMicEnabled(!currentMicEnabled)
    viewModelScope.launch {
        val result = btRepo.sendMicControl(!currentMicEnabled)
        if (result.isFailure) {
            // 전송 실패 시 롤백
            btRepo.updateMicEnabled(currentMicEnabled)
        }
    }
}
```

### 서버 수정 (즉시 적용 가능)

| 순위 | 이슈 ID | 이슈 | 수정 파일 | 수정 내용 |
|------|---------|------|---------|----------|
| **1** | S-1 | mic_control 후 Status 전송 | `orchestrator.py` | `_on_mic_control()` 끝에 `await self._bt_server.send(self._app_state.to_status_dict())` 추가 |
| **2** | S-2 | webrtcvad 설치 | 시스템 | `sudo pip install webrtcvad-wheels` |

---

## 5. 관련 파일 전체 목록

### 안드로이드 앱

| 파일 | 역할 |
|------|------|
| `android/.../ui/screens/ChatScreen.kt` | 마이크 버튼 UI, 채팅 목록 렌더링 |
| `android/.../viewmodel/ChatViewModel.kt` | `toggleMic()`, 메시지 수집/표시 로직 |
| `android/.../bluetooth/BluetoothRepository.kt` | BT 메시지 송수신, `processIncomingMessage()` |
| `android/.../bluetooth/MessageProtocol.kt` | 메시지 직렬화/역직렬화 |
| `android/.../data/model/DeviceStatus.kt` | `micEnabled` 상태 모델 |
| `android/.../data/model/ChatMessage.kt` | 채팅 메시지 데이터 모델 |
| `android/.../data/model/BtMessage.kt` | BT 메시지 sealed class |

### 서버

| 파일 | 역할 |
|------|------|
| `emotional-chat/src/core/orchestrator.py` | `_on_mic_control()`, `_voice_loop()`, `_on_voice_chat()` |
| `emotional-chat/src/bluetooth/protocol.py` | `make_voice_transcript()`, `make_chat_response()` |
| `emotional-chat/src/bluetooth/handler.py` | 수신 메시지 라우팅 |
| `emotional-chat/src/audio/recorder.py` | VAD 기반 녹음 |
| `emotional-chat/src/speech/stt_whisper.py` | Whisper STT |
| `emotional-chat/src/speech/tts_gemini.py` | Gemini TTS |

---

## 6. 메시지 흐름도

### 정상 동작 시 예상 흐름

```
[앱] 마이크 버튼 탭
  │
  ├─→ UI: 마이크 아이콘 ON (즉시 변경) ← ❌ 현재 미동작
  │
  └─→ BT: {"type":"mic_control","enabled":true}
         │
         ▼
[서버] _on_mic_control(true)
  │
  ├─→ _voice_loop() 시작
  │     │
  │     ├─→ record_until_silence() → WAV bytes
  │     │
  │     ├─→ WhisperSTT.transcribe() → "테스트"
  │     │
  │     ├─→ BT: {"type":"voice_transcript","text":"테스트","source":"user"}
  │     │     │
  │     │     ▼
  │     │   [앱] 채팅창에 "테스트" 표시 (사용자 말풍선)
  │     │
  │     ├─→ LLM 호출 → 응답 생성
  │     │
  │     ├─→ BT: {"type":"chat_response","text":"...","emotion":"happy"}
  │     │     │
  │     │     ▼
  │     │   [앱] 채팅창에 AI 응답 표시 (캐릭터 말풍선)
  │     │
  │     └─→ TTS → AudioPlayer.play_wav() → 이어폰으로 음성 출력
  │
  └─→ BT: {"type":"status","state":"listening","mic":true,"bt":true} ← ❌ 현재 미전송
         │
         ▼
       [앱] deviceStatus.micEnabled = true ← ❌ 현재 수신 안 됨
```

### 현재 실제 흐름 (문제점 표시)

```
[앱] 마이크 버튼 탭
  │
  ├─→ UI: ❌ 변화 없음 (micEnabled = false 유지)
  │
  └─→ BT: {"type":"mic_control","enabled":true} ← 매번 true만 전송
         │
         ▼
[서버] _on_mic_control(true) → 음성 루프 시작
  │
  ├─→ ❌ Status 메시지 미전송 → 앱 micEnabled 영원히 false
  │
  └─→ 30초간 녹음 (VAD 없음) → STT → voice_transcript + chat_response 전송
       │
       ▼
     [앱] 메시지는 수신되지만... 사용자는 이미 "피드백 없음"으로 판단하고 다시 탭
```

---

## 7. 서버 측 즉시 적용 가능한 수정 (참고용)

서버 `orchestrator.py`의 `_on_mic_control()` 끝에 Status 전송 추가:

```python
async def _on_mic_control(self, enabled: bool) -> None:
    """마이크 제어 — 음성 파이프라인 시작/중지"""
    await self._app_state.set_mic(enabled)
    logger.info("마이크 상태 변경: %s", "ON" if enabled else "OFF")

    if enabled:
        if not self._recorder or not self._stt:
            logger.warning("음성 파이프라인 미준비")
            return
        if self._voice_loop_task and not self._voice_loop_task.done():
            self._voice_loop_task.cancel()
        self._voice_loop_task = asyncio.create_task(self._voice_loop())
    else:
        if self._voice_loop_task and not self._voice_loop_task.done():
            self._voice_loop_task.cancel()
            self._voice_loop_task = None
        if self._recorder:
            self._recorder.stop()

    # ★ 추가: 마이크 상태 변경 후 즉시 Status 메시지 전송
    status = self._app_state.to_status_dict()
    await self._bt_server.send(status)
```

이 수정만으로도 앱의 마이크 아이콘이 정상적으로 토글됩니다.

---

*이 보고서는 서버 로그 분석 + 안드로이드 소스코드 정적 분석을 기반으로 작성되었습니다.*
