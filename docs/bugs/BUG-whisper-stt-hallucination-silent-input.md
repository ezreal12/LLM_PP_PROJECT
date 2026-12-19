# BUG: Whisper STT 할루시네이션 — 무음/노이즈 입력 시 허구 텍스트 생성

> **작성일**: 2026-03-18
> **발견 환경**: 프로덕션 (Android 앱 + emotional-chat 서버 실기기 연동)
> **대상 팀**: emotional-chat 서버 개발 담당
> **심각도**: Medium (사용자 경험 저하, 불필요한 LLM 호출 비용)

---

## 1. 버그 요약

앱에서 마이크 버튼을 ON한 뒤 **아무 말도 하지 않았는데** 서버가 "시청해주셔서 감사합니다"라는 텍스트를 STT 결과로 생성하고, 이를 LLM에 전달하여 의미 없는 대화가 시작되었다.

---

## 2. 재현 조건

| 항목 | 값 |
|------|-----|
| 앱 | EmotionalChat (Android) |
| 서버 | emotional-chat (RPi/Linux) |
| 연결 | Bluetooth RFCOMM SPP |
| 설정 | `vad_aggressiveness`: 2, `silence_threshold_ms`: 800, `max_recording_seconds`: 30 |

**재현 스텝:**
1. 앱과 서버가 BT로 연결된 상태
2. 앱에서 마이크 버튼 ON (🎤 탭)
3. **서버 디바이스 주변에서 아무 말도 하지 않음** (완전 무음 또는 미약한 환경 노이즈만 존재)
4. 수 초 후 앱 채팅 화면에 "시청해주셔서 감사합니다"가 사용자 음성 메시지(🎤)로 표시됨
5. LLM이 이에 대한 응답을 생성하여 AI 메시지로 표시됨

**핵심**: 사용자는 **스마트폰이 아닌 서버 디바이스의 마이크**를 통해 음성이 캡처된다. 스마트폰 앞에서 말해도 서버와 물리적으로 떨어져 있으면 서버 마이크에 도달하지 않는다.

---

## 3. 발생 과정 (단계별 코드 추적)

### Step 1: 앱에서 마이크 ON → BT 메시지 전송

```
[Android 앱]
ChatViewModel.toggleMic()
  → btRepo.sendMicControl(true)
    → BT 전송: {"type":"mic_control","enabled":true}
```

- `android/.../viewmodel/ChatViewModel.kt:158` — `btRepo.sendMicControl(!currentMicEnabled)`
- `android/.../bluetooth/BluetoothRepository.kt:493-494` — `sendMessageInternal(OutgoingMessage.MicControl(enabled=true), ...)`

### Step 2: 서버 `_on_mic_control()` 수신

```python
# orchestrator.py:482-495
async def _on_mic_control(self, enabled: bool) -> None:
    await self._app_state.set_mic(enabled)        # mic_enabled = True
    # ...
    if enabled:
        self._voice_loop_task = asyncio.create_task(self._voice_loop())
```

- `src/core/orchestrator.py:482` — `_on_mic_control(True)` 호출
- `src/core/orchestrator.py:495` — `_voice_loop()` 비동기 태스크 생성

### Step 3: `_voice_loop()` → 녹음 시작

```python
# orchestrator.py:507-517
async def _voice_loop(self) -> None:
    while self._app_state.mic_enabled:
        await self._app_state.set_status(AppStatus.LISTENING)
        await self._bt_server.send(
            MessageProtocol.make_pipeline_status("listening", "음성 감지 대기 중")
        )
        wav_bytes = await self._recorder.record_until_silence()  # ← 서버 마이크 녹음
```

- `src/core/orchestrator.py:517` — `recorder.record_until_silence()` 호출

### Step 4: `record_until_silence()` — 서버 디바이스 마이크에서 오디오 캡처

```python
# recorder.py:148-190
async def record_until_silence(self) -> Optional[bytes]:
    self.start()              # ← sounddevice.InputStream 오픈 (서버 마이크)
    self.clear_frames()

    silence_count = 0
    speech_detected = False
    silence_threshold = self.get_silence_frames_threshold()  # 800ms → ~27 프레임
    max_frames = self.get_max_frames()                       # 30초 → 1000 프레임

    while total_frames < max_frames:
        frame = await loop.run_in_executor(None, self.read_frame)
        is_speech = self._is_speech(frame)     # ← VAD 판정
        if is_speech:
            speech_detected = True             # ← 환경 노이즈가 여기서 음성으로 오판!
            silence_count = 0
            self.add_frame(frame)
        elif speech_detected:
            silence_count += 1
            self.add_frame(frame)
            if silence_count >= silence_threshold:
                break

    if not frames or not speech_detected:
        return None

    wav_bytes = self.frames_to_wav(frames)
    return wav_bytes
```

**마이크 소스 확인** (`recorder.py:72-85`):
```python
def start(self) -> None:
    device = None if self._input_device == "default" else self._input_device
    self._stream = sd.InputStream(
        samplerate=self.sample_rate,  # 16kHz
        channels=self.channels,       # 1 (mono)
        dtype="int16",
        device=device,                # ← 서버 디바이스의 마이크!
        blocksize=VAD_FRAME_SAMPLES,
    )
    self._stream.start()
```

**이 시점에서 VAD 오판 발생:**
- 서버 디바이스 주변의 미약한 환경 노이즈 (에어컨, 팬, 전자 간섭 등)
- `vad_aggressiveness=2` (0~3 범위, 2는 중간 감도)로 노이즈를 음성으로 판정
- `speech_detected = True` → 이후 800ms 침묵 감지 후 녹음 완료
- **거의 무음이거나 노이즈만 포함된 WAV 바이트**가 생성됨

### Step 5: Whisper STT API 호출 → 할루시네이션 발생

```python
# stt_whisper.py:64-76
def _transcribe_sync(self, wav_bytes: bytes) -> Optional[str]:
    audio_file = io.BytesIO(wav_bytes)
    audio_file.name = "recording.wav"

    response = self._client.audio.transcriptions.create(
        model=self.model,            # "whisper-1"
        file=audio_file,
        language=self.language,      # "ko"
        response_format="text",      # ← "verbose_json"이 아니므로 no_speech_prob 미반환!
    )
    text = response.text.strip() if hasattr(response, "text") else str(response).strip()
    return text if text else None    # ← 빈 문자열만 필터링, 할루시네이션 텍스트는 통과!
```

**⚠️ 핵심 문제점:**
1. `response_format="text"` — 텍스트만 반환받으므로 `no_speech_prob`(무음 확률)을 확인할 수 없음
2. 반환된 텍스트가 비어있지 않으면 무조건 유효한 STT 결과로 처리
3. **할루시네이션 필터링이 전혀 없음**

**Whisper가 "시청해주셔서 감사합니다"를 출력:**
- 입력: 거의 무음/노이즈 WAV
- 출력: "시청해주셔서 감사합니다" (할루시네이션)

### Step 6: `_process_message()` → 앱에 전달

```python
# orchestrator.py:526-536
text = await self._stt.transcribe(wav_bytes)
if not text:
    continue                            # ← None이면 스킵하지만, 할루시네이션 텍스트는 여기를 통과!

await self._bt_server.send(
    MessageProtocol.make_pipeline_status("thinking", "응답 생성 중")
)
await self._process_message(text, source="voice")  # ← "시청해주셔서 감사합니다" 전달
```

- `_process_message()`가 "시청해주셔서 감사합니다"를 정상 사용자 입력으로 처리
- ConversationStore에 저장 → conversation_entry로 앱에 전송
- LLM이 응답 생성 → 또 다른 conversation_entry로 앱에 전송

---

## 4. 근본 원인 분석

### 4.1 Whisper 할루시네이션(Hallucination)이란?

OpenAI Whisper STT 모델의 **알려진 문제**로, 무음·노이즈·매우 짧은 오디오를 입력받았을 때 **실제로 존재하지 않는 텍스트를 생성**하는 현상이다.

Whisper는 Transformer 기반 시퀀스 생성 모델이므로, 입력 오디오에 유의미한 음성이 없더라도 디코더가 **훈련 데이터에서 자주 등장하는 패턴**을 출력한다.

### 4.2 왜 "시청해주셔서 감사합니다"인가?

Whisper의 한국어 훈련 데이터는 대량의 YouTube 자막을 포함한다. YouTube 영상의 엔딩에서 반복적으로 등장하는 문구들이 모델의 사전 확률(prior probability)이 높다:

| 할루시네이션 텍스트 | 출처 |
|-------------------|------|
| "시청해주셔서 감사합니다" | YouTube 엔딩 멘트 |
| "구독과 좋아요 부탁드립니다" | YouTube 엔딩 멘트 |
| "MBC 뉴스입니다" | 뉴스 방송 |
| "다음 시간에 만나요" | YouTube/방송 |
| "Thank you for watching" | 영어 YouTube |

무음 입력 시 모델이 "가장 그럴듯한 다음 토큰"을 계속 생성하면서 이런 고빈도 문구가 출력된다.

### 4.3 현재 코드의 필터링 부재 지점

**필터링이 누락된 3개 지점:**

| 지점 | 파일:라인 | 현재 동작 | 부재한 필터링 |
|------|----------|----------|-------------|
| **A. 오디오 에너지 체크** | `recorder.py:182-185` | 프레임 존재 + speech_detected만 확인 | 전체 오디오의 RMS 에너지 임계값 체크 없음 |
| **B. Whisper API 무음 확률** | `stt_whisper.py:69-73` | `response_format="text"` | `"verbose_json"` 미사용 → no_speech_prob 미확인 |
| **C. STT 결과 후처리** | `stt_whisper.py:75` | 빈 문자열만 필터링 | 알려진 할루시네이션 텍스트 블랙리스트 없음 |

---

## 5. 영향 범위

### 발생 가능 시나리오

| 시나리오 | 발생 빈도 | 영향 |
|---------|---------|------|
| 마이크 ON 후 사용자 미발화 | **높음** | 할루시네이션 텍스트가 채팅에 표시 |
| 서버 주변 환경 노이즈 (에어컨, 팬 등) | **중간** | VAD가 노이즈를 음성으로 오판 → 할루시네이션 |
| 매우 짧은 발화 (헛기침, 한숨 등) | **중간** | 비음성이 STT에 전달 → 할루시네이션 |
| 서버 마이크 감도가 높은 환경 | **높음** | 미약한 소리도 VAD 통과 → 할루시네이션 |

### 부수 영향

1. **불필요한 OpenAI API 비용**: 무의미한 WAV가 Whisper API에 전송
2. **불필요한 LLM API 비용**: 할루시네이션 텍스트로 LLM 호출
3. **대화 히스토리 오염**: ConversationStore에 허구 대화가 저장
4. **사용자 혼란**: 말하지 않은 내용이 채팅에 표시

---

## 6. 해결 방안 제안

### 우선순위별 5가지 방안

#### 방안 1: Whisper API `verbose_json` + `no_speech_prob` 필터링 ⭐ (권장, 최우선)

**난이도**: 낮음 | **효과**: 높음

`response_format`을 `"verbose_json"`으로 변경하여 `no_speech_prob`(무음 확률) 값을 받고, 임계값 이상이면 결과를 무시한다.

**수정 파일**: `src/speech/stt_whisper.py:64-76`

```python
# Before
def _transcribe_sync(self, wav_bytes: bytes) -> Optional[str]:
    audio_file = io.BytesIO(wav_bytes)
    audio_file.name = "recording.wav"
    response = self._client.audio.transcriptions.create(
        model=self.model,
        file=audio_file,
        language=self.language,
        response_format="text",
    )
    text = response.text.strip() if hasattr(response, "text") else str(response).strip()
    return text if text else None

# After
NO_SPEECH_PROB_THRESHOLD = 0.6  # 60% 이상이면 무음으로 판정

def _transcribe_sync(self, wav_bytes: bytes) -> Optional[str]:
    audio_file = io.BytesIO(wav_bytes)
    audio_file.name = "recording.wav"
    response = self._client.audio.transcriptions.create(
        model=self.model,
        file=audio_file,
        language=self.language,
        response_format="verbose_json",
    )
    # no_speech_prob 확인
    if hasattr(response, "segments") and response.segments:
        avg_no_speech = sum(s.get("no_speech_prob", 0) for s in response.segments) / len(response.segments)
        if avg_no_speech > NO_SPEECH_PROB_THRESHOLD:
            logger.info("무음 확률 높음 (%.2f > %.2f), STT 결과 무시", avg_no_speech, NO_SPEECH_PROB_THRESHOLD)
            return None

    text = response.text.strip() if hasattr(response, "text") else ""
    return text if text else None
```

---

#### 방안 2: 오디오 RMS 에너지 필터링 ⭐ (권장, 병행)

**난이도**: 낮음 | **효과**: 중간

녹음 완료 후 WAV 데이터의 RMS(Root Mean Square) 에너지를 계산하여, 임계값 이하면 무음으로 판정하고 STT 호출을 건너뛴다.

**수정 파일**: `src/audio/recorder.py:182-190`

```python
# record_until_silence() 마지막 부분에 추가
import struct

MIN_RMS_ENERGY = 300  # 16bit PCM 기준, 환경에 따라 조정

frames = self.get_frames()
if not frames or not speech_detected:
    logger.info("발화 감지 실패")
    return None

# RMS 에너지 체크
all_audio = b"".join(frames)
samples = struct.unpack(f"<{len(all_audio)//2}h", all_audio)
rms = (sum(s * s for s in samples) / len(samples)) ** 0.5
if rms < MIN_RMS_ENERGY:
    logger.info("오디오 에너지 부족 (RMS=%.1f < %d), 무음으로 판정", rms, MIN_RMS_ENERGY)
    return None

wav_bytes = self.frames_to_wav(frames)
logger.info("녹음 완료: %d 프레임, %.1f초, RMS=%.1f", len(frames), len(frames) * 0.03, rms)
return wav_bytes
```

---

#### 방안 3: 알려진 할루시네이션 텍스트 블랙리스트

**난이도**: 매우 낮음 | **효과**: 중간 (특정 패턴만 차단)

STT 결과를 알려진 할루시네이션 텍스트와 대조하여 필터링한다.

**수정 파일**: `src/speech/stt_whisper.py:35-58`

```python
HALLUCINATION_BLACKLIST = [
    "시청해주셔서 감사합니다",
    "구독과 좋아요 부탁드립니다",
    "좋아요와 구독 부탁드립니다",
    "다음 시간에 만나요",
    "MBC 뉴스입니다",
    "KBS 뉴스입니다",
    "SBS 뉴스입니다",
    "Thank you for watching",
    "Thanks for watching",
    "Please subscribe",
    "자막 제공",
    "한국어 자막",
]

async def transcribe(self, wav_bytes: bytes) -> Optional[str]:
    # ... 기존 코드 ...
    if result and any(h in result for h in HALLUCINATION_BLACKLIST):
        logger.warning("Whisper 할루시네이션 감지, 결과 무시: %s", result[:50])
        return None
    return result
```

---

#### 방안 4: VAD 공격성 상향 조정

**난이도**: 매우 낮음 | **효과**: 낮음~중간

`vad_aggressiveness`를 2 → 3으로 올려 노이즈 필터링을 강화한다.

**수정 파일**: `config/settings.json:19`

```json
"vad_aggressiveness": 3
```

**주의**: 실제 음성도 잘리는 부작용 가능성이 있으므로 실제 테스트 후 결정.

---

#### 방안 5: 최소 오디오 길이 체크

**난이도**: 매우 낮음 | **효과**: 낮음

녹음된 프레임 수가 최소 임계값(예: 0.5초 = ~17 프레임) 미만이면 무시한다.

**수정 파일**: `src/audio/recorder.py:182-185`

```python
MIN_SPEECH_FRAMES = 17  # 최소 0.5초 이상의 음성

frames = self.get_frames()
if not frames or not speech_detected or len(frames) < MIN_SPEECH_FRAMES:
    logger.info("발화 감지 실패 또는 너무 짧음 (frames=%d)", len(frames))
    return None
```

---

### 해결 방안 비교 매트릭스

| 방안 | 난이도 | 효과 | 부작용 | 비용 절감 | 권장 |
|------|-------|------|--------|---------|------|
| 1. `no_speech_prob` 필터링 | 낮음 | ⭐⭐⭐ 높음 | 없음 | ✅ API 응답 파싱만 변경 | ⭐ **최우선** |
| 2. RMS 에너지 필터링 | 낮음 | ⭐⭐ 중간 | 없음 | ✅ API 호출 자체 방지 | ⭐ **병행 권장** |
| 3. 블랙리스트 필터링 | 매우 낮음 | ⭐⭐ 중간 | 새 패턴 미감지 | ❌ API 호출은 발생 | 보조 수단 |
| 4. VAD 공격성 상향 | 매우 낮음 | ⭐ 낮음 | 실제 음성 잘릴 수 있음 | ✅ | 테스트 후 결정 |
| 5. 최소 길이 체크 | 매우 낮음 | ⭐ 낮음 | 짧은 실제 발화 무시 | ✅ | 보조 수단 |

**권장 조합**: 방안 1 + 방안 2 + 방안 3 (세 겹 필터링)

---

## 7. 권장 수정 파일 및 위치

| 우선순위 | 파일 | 수정 위치 | 내용 |
|---------|------|----------|------|
| **1** | `src/speech/stt_whisper.py` | `:69` `response_format` | `"text"` → `"verbose_json"` + `no_speech_prob` 필터 |
| **1** | `src/speech/stt_whisper.py` | `:35` 클래스 상단 | `HALLUCINATION_BLACKLIST` 상수 추가 |
| **2** | `src/audio/recorder.py` | `:182-190` `record_until_silence()` 반환 직전 | RMS 에너지 체크 추가 |
| **3** | `src/audio/recorder.py` | `:182-185` | 최소 프레임 수 체크 추가 |
| **4** | `config/settings.json` | `:19` | `vad_aggressiveness` 2 → 3 (테스트 후) |

---

## 8. 참고 자료

- **OpenAI Whisper 할루시네이션 공식 이슈**: GitHub openai/whisper — Issues #1045, #679, #1380
  - "Whisper can generate hallucinated text when given silent or near-silent audio"
- **OpenAI API 문서 — `no_speech_prob`**: Whisper API verbose_json 응답에 포함되는 필드로, 각 세그먼트에 음성이 없을 확률 (0.0~1.0)
- **Whisper 할루시네이션 완화 연구**: "Detecting and Mitigating Hallucinations in Machine Transcription" (2023)
- **관련 프로젝트 설정 파일**: `config/settings.json` (VAD, STT, 오디오 설정)

---

## 9. 마이크 사용 아키텍처 참고

```
┌─────────────────────────┐     Bluetooth RFCOMM     ┌──────────────────────────┐
│   Android 앱 (스마트폰)   │ ◄───── JSON+\n ──────► │  emotional-chat 서버 (RPi) │
│                         │                          │                          │
│  마이크 버튼 ON          │ ─── mic_control ──────► │  _on_mic_control(True)    │
│  (BT 메시지만 전송)      │                          │  _voice_loop() 시작       │
│                         │                          │                          │
│  ❌ 스마트폰 마이크       │                          │  ✅ 서버 마이크 녹음       │
│     사용하지 않음        │                          │  sounddevice.InputStream  │
│                         │                          │  → VAD → WAV             │
│  채팅 화면에 결과 표시    │ ◄── conversation_entry ─ │  → Whisper STT            │
│  (conversation_entry)   │                          │  → LLM → 응답 생성        │
└─────────────────────────┘                          └──────────────────────────┘
```
