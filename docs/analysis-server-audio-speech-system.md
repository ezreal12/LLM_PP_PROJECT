# EmotionalChat 서버 오디오/음성 시스템 심층 분석

> 작성일: 2026-03-21
> 분석 대상: `emotional-chat/src/audio/`, `emotional-chat/src/speech/`, `emotional-chat/src/core/orchestrator.py`

---

## 목차

1. [시스템 아키텍처 개요](#1-시스템-아키텍처-개요)
2. [마이크 녹음 (AudioRecorder)](#2-마이크-녹음-audiorecorder)
3. [오디오 재생 (AudioPlayer)](#3-오디오-재생-audioplayer)
4. [볼륨 제어 (volume.py)](#4-볼륨-제어-volumepy)
5. [알림음 생성 (chime.py)](#5-알림음-생성-chimepy)
6. [STT 파이프라인 (WhisperSTT)](#6-stt-파이프라인-whisperstt)
7. [TTS 파이프라인 — GeminiTTS (주 엔진)](#7-tts-파이프라인--geminitts-주-엔진)
8. [TTS 파이프라인 — SupertoneTTS (대체 엔진)](#8-tts-파이프라인--supertonetts-대체-엔진)
9. [마이크 On/Off 제어 흐름](#9-마이크-onoff-제어-흐름)
10. [음성 파이프라인 (voice_loop) 전체 흐름](#10-음성-파이프라인-voice_loop-전체-흐름)
11. [오케스트레이터의 오디오 컴포넌트 통합](#11-오케스트레이터의-오디오-컴포넌트-통합)
12. [설정(config) 구조](#12-설정config-구조)
13. [이벤트 시스템과 오디오의 관계](#13-이벤트-시스템과-오디오의-관계)
14. [오디오 데이터 포맷 흐름도](#14-오디오-데이터-포맷-흐름도)
15. [Graceful Degradation 전략](#15-graceful-degradation-전략)

---

## 1. 시스템 아키텍처 개요

### 1.1 전체 구조도

```
┌─────────────────────────────────────────────────────────────────────┐
│                    ConversationOrchestrator                         │
│                 (src/core/orchestrator.py)                          │
│                                                                     │
│  ┌──────────┐  WAV   ┌──────────┐  text  ┌──────────┐             │
│  │ Audio    │──────→ │  STT     │──────→ │  LLM     │             │
│  │ Recorder │  bytes │ Whisper  │        │  Engine  │             │
│  └──────────┘        └──────────┘        └────┬─────┘             │
│       ↑                                       │                    │
│  [마이크]                              response (text+emotion)     │
│                                               │                    │
│                                               ↓                    │
│  ┌──────────┐  WAV   ┌──────────┐  text  ┌──────────┐             │
│  │ Audio    │←────── │  TTS     │←────── │ response │             │
│  │ Player   │  bytes │ Gemini   │        │          │             │
│  └──────────┘        └──────────┘        └──────────┘             │
│       ↓                                                            │
│  [스피커]                                                          │
│                                                                     │
│  ┌──────────┐        ┌──────────┐                                  │
│  │ Volume   │        │ Chime    │  ← STT 성공 시 알림음            │
│  │ Control  │        │ Generator│                                   │
│  └──────────┘        └──────────┘                                  │
└─────────────────────────────────────────────────────────────────────┘
```

### 1.2 모듈 구성

| 모듈 | 파일 경로 | 역할 |
|------|-----------|------|
| AudioRecorder | `src/audio/recorder.py` | USB 마이크 녹음 + VAD 기반 발화 감지 |
| AudioPlayer | `src/audio/player.py` | USB 스피커로 오디오 재생 |
| volume | `src/audio/volume.py` | ALSA 시스템 볼륨 제어 (amixer) |
| chime | `src/audio/chime.py` | STT 성공 알림음 생성 |
| WhisperSTT | `src/speech/stt_whisper.py` | OpenAI Whisper API 기반 STT |
| GeminiTTS | `src/speech/tts_gemini.py` | Google Gemini TTS (주 엔진) |
| SupertoneTTS | `src/speech/tts_supertone.py` | Supertone Play TTS (대체 엔진) |

### 1.3 사용 라이브러리

| 라이브러리 | 용도 | 사용 위치 |
|------------|------|-----------|
| `sounddevice` | 마이크 입력 / 스피커 출력 | recorder.py, player.py |
| `webrtcvad` | 음성 활동 감지 (VAD) | recorder.py |
| `numpy` | 오디오 데이터 처리 (RMS, PCM 변환) | recorder.py, player.py, chime.py |
| `wave` | WAV 포맷 인코딩/디코딩 | recorder.py, player.py, chime.py, tts_gemini.py |
| `openai` | Whisper STT API 호출 | stt_whisper.py |
| `google.genai` | Gemini TTS API 호출 | tts_gemini.py |
| `httpx` | Supertone REST API 호출 | tts_supertone.py |

---

## 2. 마이크 녹음 (AudioRecorder)

> 파일: `src/audio/recorder.py`

### 2.1 초기화

```python
# recorder.py:53-74
class AudioRecorder:
    def __init__(self, audio_config: dict, stt_config: dict) -> None:
        self.sample_rate = audio_config.get("sample_rate", 16000)   # 16kHz
        self.channels = audio_config.get("channels", 1)             # 모노
        self._input_device = audio_config.get("input_device", "default")
        self._vad_aggressiveness = stt_config.get("vad_aggressiveness", 2)
        self._silence_threshold_ms = stt_config.get("silence_threshold_ms", 800)
        self._max_recording_sec = stt_config.get("max_recording_seconds", 30)
        self._speech_rms_threshold = stt_config.get("min_rms_energy", 2000)
```

**오디오 포맷/설정:**

| 항목 | 값 | 설명 |
|------|-----|------|
| 샘플레이트 | 16,000 Hz | 음성 인식 표준 |
| 채널 | 1 (모노) | |
| 비트 깊이 | 16bit (int16) | `dtype="int16"` (recorder.py:127) |
| 프레임 크기 | 480 샘플 (30ms) | VAD 표준 프레임 (recorder.py:19) |
| 최대 녹음 | 30초 | `max_recording_seconds` |
| 침묵 임계 | 800ms | `silence_threshold_ms` |

### 2.2 마이크 스트림 관리

`sounddevice.InputStream`을 사용하여 마이크 입력을 캡처한다.

```python
# recorder.py:118-134
def start(self) -> None:
    device = None if self._input_device == "default" else self._input_device
    self._stream = sd.InputStream(
        samplerate=self.sample_rate,    # 16000
        channels=self.channels,          # 1
        dtype="int16",                   # 16bit PCM
        device=device,                   # 디바이스 지정 또는 기본값
        blocksize=VAD_FRAME_SAMPLES,     # 480 (30ms)
    )
    self._stream.start()
    self._is_recording = True
```

- `sd.InputStream`은 OS의 기본 오디오 백엔드(PortAudio)를 사용
- `blocksize=480`으로 30ms 단위 프레임을 읽음
- 디바이스는 `"default"` 또는 설정된 디바이스명 사용

### 2.3 프레임 읽기

```python
# recorder.py:148-159
def read_frame(self) -> Optional[bytes]:
    data, overflowed = self._stream.read(VAD_FRAME_SAMPLES)
    if overflowed:
        logger.warning("오디오 버퍼 오버플로우")
    return data.tobytes()
```

- `self._stream.read(480)` — blocking 방식으로 480 샘플(30ms) 읽기
- 반환값: `ndarray` → `.tobytes()`로 raw PCM bytes 변환
- 오버플로우 발생 시 경고만 남기고 계속 진행

### 2.4 VAD (Voice Activity Detection) — 하이브리드 방식

음성 판정은 **2단계 하이브리드** 방식으로 동작한다.

```python
# recorder.py:96-116
def _is_speech(self, frame: bytes) -> bool:
    frame_rms = self._frame_rms(frame)

    # 1차: RMS 에너지 필터 — 너무 작은 소리는 즉시 거부
    if frame_rms < self._speech_rms_threshold:
        return False

    # 2차: webrtcvad VAD 판정 — RMS 통과 후 최종 확인
    if self._vad is None:
        return True   # VAD 미설치 시 RMS만으로 판정
    return self._vad.is_speech(frame, self.sample_rate)
```

**1단계 — RMS 에너지 필터:**
- 프레임의 RMS(Root Mean Square) 에너지를 계산 (recorder.py:91-94)
- `_speech_rms_threshold` (설정: `min_rms_energy`, 기본값 2000) 미만이면 즉시 `False`
- 배경 노이즈가 높은 마이크에서도 정확한 음성 감지를 가능하게 함

**2단계 — webrtcvad:**
- Google의 WebRTC VAD 엔진 사용
- `vad_aggressiveness` (기본 2, 범위 0~3) — 높을수록 비음성 판정이 엄격
- VAD 미설치 시 RMS만으로 동작 (graceful degradation)

### 2.5 record_until_silence — 핵심 녹음 메서드

```python
# recorder.py:194-261
async def record_until_silence(self) -> Optional[bytes]:
```

**동작 흐름:**

```
1. start() — 마이크 스트림 열기
2. clear_frames() — 녹음 버퍼 초기화
3. 무한 루프 시작:
   ├─ read_frame() — 30ms 프레임 읽기 (blocking, run_in_executor로 비동기화)
   ├─ _is_speech(frame) — 음성 판정
   │   ├─ 음성 O → speech_detected=True, 프레임 저장, silence_count 리셋
   │   └─ 음성 X + 이미 발화 중 → silence_count++, 프레임 저장
   │       └─ silence_count >= threshold → 루프 탈출
   └─ total_frames >= max_frames → 시간 초과 탈출
4. frames_to_wav() — PCM 프레임들을 WAV 바이트로 변환
5. stop() — 마이크 스트림 닫기
6. WAV bytes 반환 (발화 미감지 시 None)
```

**침묵 판정 기준:**
- `silence_threshold_ms` (기본 800ms) 동안 연속 비음성이면 발화 종료로 판단
- 프레임 수로 환산: `800ms / 30ms = ~27 프레임` (recorder.py:189-192)

**최대 녹음 시간:**
- `max_recording_seconds` (기본 30초) 초과 시 강제 종료
- 프레임 수로 환산: `30 * (16000/480) = 1000 프레임` (recorder.py:184-187)

**비동기 처리:**
- `read_frame()`은 blocking 호출이므로 `loop.run_in_executor(None, ...)` 사용 (recorder.py:214)
- 기본 executor (ThreadPoolExecutor) 내에서 실행

### 2.6 오디오 메트릭 계산

```python
# recorder.py:23-36
def compute_audio_metrics(raw_pcm: bytes, sample_rate: int = 16000) -> dict:
    samples = np.frombuffer(raw_pcm, dtype=np.int16)
    rms = float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))
    peak = int(np.max(np.abs(samples)))
    duration_ms = len(samples) / sample_rate * 1000
    return {"rms": ..., "peak": ..., "duration_ms": ..., "sample_count": ...}
```

- 녹음 완료 후 전체 PCM 데이터에 대한 메트릭 계산
- `rms`: 평균 에너지 수준
- `peak`: 최대 진폭
- `duration_ms`: 녹음 시간 (밀리초)
- 이 메트릭은 STT 전 사전 필터링에 사용됨

### 2.7 WAV 변환

```python
# recorder.py:173-182
def frames_to_wav(self, frames: list[bytes]) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(self.channels)    # 1 (모노)
        wf.setsampwidth(2)                 # 16bit = 2bytes
        wf.setframerate(self.sample_rate)  # 16000
        for frame in frames:
            wf.writeframes(frame)
    return buf.getvalue()
```

- 출력 포맷: WAV (16kHz, 모노, 16bit PCM)

---

## 3. 오디오 재생 (AudioPlayer)

> 파일: `src/audio/player.py`

### 3.1 초기화

```python
# player.py:27-30
class AudioPlayer:
    def __init__(self, audio_config: dict) -> None:
        self._output_device = audio_config.get("output_device", "default")
        self._default_sample_rate = audio_config.get("sample_rate", 16000)
        self._is_playing = False
```

### 3.2 WAV 재생 (`play_wav`)

```python
# player.py:36-76
async def play_wav(self, wav_bytes: bytes) -> None:
```

**동작 흐름:**

```
1. io.BytesIO로 WAV 바이트 래핑
2. wave.open()으로 WAV 헤더 파싱 — sample_rate, sample_width, channels, frames 추출
3. sample_width에 따른 dtype 선택:
   - 1byte → uint8 (float32로 정규화: /128 - 1.0)
   - 2byte → int16
   - 4byte → int32
4. _play_blocking() — 별도 스레드에서 재생 (run_in_executor)
```

**핵심 재생 코드:**
```python
# player.py:109-116
def _play_blocking(self, audio_array, sample_rate, device):
    sd.play(audio_array, samplerate=sample_rate, device=device)
    sd.wait()   # 재생 완료까지 blocking
```

- `sounddevice.play()` + `sounddevice.wait()` 조합
- blocking 재생이므로 `run_in_executor`로 감싸서 이벤트 루프 차단 방지

### 3.3 Raw PCM 재생 (`play_raw`)

```python
# player.py:78-98
async def play_raw(self, raw_data: bytes, sample_rate: Optional[int] = None) -> None:
    sr = sample_rate or self._default_sample_rate
    audio_array = np.frombuffer(raw_data, dtype=np.int16)
    # ... _play_blocking 호출
```

- WAV 헤더 없는 raw PCM 16bit 데이터를 직접 재생
- 현재 코드에서 직접 호출되는 곳은 없지만 API로 제공

### 3.4 알림음 재생 (`play_chime`)

```python
# player.py:100-107
async def play_chime(self, volume: float = 0.2) -> None:
    wav_bytes = generate_chime(volume=volume)
    await self.play_wav(wav_bytes)
```

- `chime.py`의 `generate_chime()`으로 알림음 WAV 생성
- 이를 `play_wav()`로 재생
- STT 성공 시 호출됨 (orchestrator.py:591-593)

### 3.5 재생 중단

```python
# player.py:118-122
def stop(self) -> None:
    sd.stop()
    self._is_playing = False
```

- `sounddevice.stop()`으로 현재 재생 즉시 중단

---

## 4. 볼륨 제어 (volume.py)

> 파일: `src/audio/volume.py`

### 4.1 ALSA amixer 기반 시스템 볼륨

```python
# volume.py:11-12
_CARD = "Headphones"
_CONTROL = "PCM"
```

- Raspberry Pi의 bcm2835 Headphones 카드를 대상으로 함
- `amixer` CLI 도구를 `subprocess.run()`으로 실행

### 4.2 볼륨 설정

```python
# volume.py:21-38
def set_system_volume(volume_percent: int) -> bool:
    volume_percent = max(0, min(100, volume_percent))
    result = subprocess.run(
        ["amixer", "-c", _CARD, "sset", _CONTROL, f"{volume_percent}%"],
        capture_output=True, text=True, timeout=5,
    )
```

- 0~100% 범위로 클램핑
- `amixer -c Headphones sset PCM XX%` 명령 실행
- 5초 타임아웃

### 4.3 볼륨 조회

```python
# volume.py:41-53
def get_system_volume() -> int | None:
    result = subprocess.run(
        ["amixer", "-c", _CARD, "sget", _CONTROL],
        ...
    )
```

- `amixer sget` 출력에서 `[XX%]` 패턴을 정규식으로 파싱

### 4.4 호출 시점

- **서버 시작 시**: `orchestrator.py:213-215` — config의 `audio.volume` (기본 80%) 적용
- **설정 변경 시**: `orchestrator.py:659-661` — `volume` 키 변경 시 실시간 반영

---

## 5. 알림음 생성 (chime.py)

> 파일: `src/audio/chime.py`

### 5.1 알림음 사양

```python
# chime.py:13-18
_FREQ1 = 880       # A5 음계
_FREQ2 = 1109      # C#6 음계
_TONE_MS = 120     # 각 음 120ms
_GAP_MS = 60       # 음 사이 간격 60ms
_SAMPLE_RATE = 24000  # 24kHz
_DECAY = 10        # 지수 감쇠 계수
```

- **총 길이**: 120ms + 60ms + 120ms = 300ms
- **구조**: "띠롱" — 2음 상승 알림음 (A5 → C#6)
- **지수 감쇠**: 자연스러운 소리 감쇠 효과 (`np.exp(-t * 10)`)

### 5.2 생성 과정

```python
# chime.py:30-52
def generate_chime(volume: float = 0.2) -> bytes:
    tone1 = _generate_tone(_FREQ1, _TONE_MS, volume)   # A5 (120ms)
    gap = np.zeros(int(_SAMPLE_RATE * _GAP_MS / 1000))  # 무음 (60ms)
    tone2 = _generate_tone(_FREQ2, _TONE_MS, volume)   # C#6 (120ms)
    audio = np.concatenate([tone1, gap, tone2])
    # WAV 인코딩: 1ch, 16bit, 24kHz
```

- 출력 포맷: WAV (24kHz, 모노, 16bit)
- 볼륨 계수: 0.0~1.0 (기본 0.2, config: `audio.chime_volume`)
- 진폭: `sin * envelope * volume * 32767` → int16 변환

### 5.3 호출 시점

STT가 성공적으로 텍스트를 인식한 후, LLM 처리 전에 재생 (orchestrator.py:591-593):
```python
if self._player:
    chime_vol = self._config.get("audio", "chime_volume") or 0.2
    await self._player.play_chime(volume=chime_vol)
```

---

## 6. STT 파이프라인 (WhisperSTT)

> 파일: `src/speech/stt_whisper.py`

### 6.1 초기화

```python
# stt_whisper.py:37-59
class WhisperSTT:
    def __init__(self, api_config: dict, stt_config: dict) -> None:
        api_key = api_config.get("openai", "")
        self.language = stt_config.get("language", "ko")
        self.model = stt_config.get("model", "whisper-1")
        self._no_speech_prob_threshold = stt_config.get("no_speech_prob_threshold", 0.6)
        self._hallucination_blacklist = stt_config.get("hallucination_blacklist", [])
        self._min_rms_energy = stt_config.get("min_rms_energy", 300)
        self._min_audio_duration_ms = stt_config.get("min_audio_duration_ms", 500)

        import openai
        self._client = openai.OpenAI(api_key=api_key)
```

### 6.2 STT 처리 흐름 (`transcribe`)

```python
# stt_whisper.py:61-95
async def transcribe(self, wav_bytes: bytes, audio_metrics: dict = None) -> Optional[str]:
```

**처리 단계:**

```
입력: WAV bytes + audio_metrics (선택)
    │
    ├─ 사전 필터 1: RMS 에너지 부족 → None (rms < min_rms_energy [300])
    ├─ 사전 필터 2: 녹음 시간 부족 → None (duration_ms < min_audio_duration_ms [500ms])
    │
    ├─ Whisper API 호출 (run_in_executor → _transcribe_sync)
    │   ├─ response_format: "verbose_json" (세그먼트 정보 포함)
    │   ├─ language: "ko"
    │   └─ model: "whisper-1"
    │
    ├─ 후처리 필터 1: no_speech_prob 검사
    │   └─ 전체 세그먼트 평균 no_speech_prob > 0.6 → None
    │
    ├─ 후처리 필터 2: 빈 텍스트 → None
    │
    └─ 후처리 필터 3: 할루시네이션 블랙리스트 검사
        └─ 텍스트에 블랙리스트 패턴 포함 → None

출력: 텍스트 문자열 또는 None
```

### 6.3 사전 필터링 (API 호출 절약)

```python
# stt_whisper.py:76-84
if audio_metrics:
    if audio_metrics.get("rms", 0) < self._min_rms_energy:     # < 300
        return None   # RMS 에너지 부족
    if audio_metrics.get("duration_ms", 0) < self._min_audio_duration_ms:  # < 500ms
        return None   # 녹음 시간 부족
```

- AudioRecorder가 계산한 `audio_metrics`를 기반으로
- API 호출 전에 의미 없는 오디오를 걸러냄
- 비용 절감 효과

### 6.4 Whisper API 호출

```python
# stt_whisper.py:97-109
def _transcribe_sync(self, wav_bytes: bytes) -> Optional[str]:
    audio_file = io.BytesIO(wav_bytes)
    audio_file.name = "recording.wav"

    response = self._client.audio.transcriptions.create(
        model=self.model,          # "whisper-1"
        file=audio_file,
        language=self.language,    # "ko"
        response_format="verbose_json",
    )
```

- `verbose_json` 포맷으로 세그먼트별 `no_speech_prob` 정보 획득
- 동기 호출이므로 `run_in_executor`로 비동기화

### 6.5 후처리 필터 체계

**필터 1 — no_speech_prob:**
```python
# stt_whisper.py:112-123
avg_no_speech = sum(s.no_speech_prob for s in segments) / len(segments)
if avg_no_speech > 0.6:  # 임계값 초과 → 비음성으로 판정
    return None
```

**필터 2 — 할루시네이션 블랙리스트:**
```python
# stt_whisper.py:14-21
def is_hallucination(text: str, blacklist: list[str]) -> bool:
    for pattern in blacklist:
        if pattern in text:
            return True
```

블랙리스트 패턴 (config.py:31-44):
```
"시청해주셔서 감사합니다", "구독과 좋아요 부탁드립니다",
"다음 영상에서 만나요", "MBC 뉴스", "KBS 뉴스", "SBS 뉴스",
"자막 제공", "한국어 자막" 등 12개 패턴
```

- Whisper 모델이 무음/배경소음에서 흔히 생성하는 환각 텍스트를 차단

---

## 7. TTS 파이프라인 — GeminiTTS (주 엔진)

> 파일: `src/speech/tts_gemini.py`

### 7.1 초기화

```python
# tts_gemini.py:36-51
class GeminiTTS:
    def __init__(self, api_config: dict, tts_config: dict, language: str = "ko") -> None:
        self._client = genai.Client(api_key=api_key)
        self._model = tts_config.get("model", "gemini-2.5-flash-preview-tts")
        self._voice_name = tts_config.get("voice_name", "Aoede")
        self._default_style = tts_config.get("default_style", "neutral")
        self._speed = tts_config.get("speed", 1.0)
```

- **모델**: `gemini-2.5-flash-preview-tts`
- **음성**: `Aoede` (Google TTS 내장 음성)
- **언어**: STT의 language 설정 공유 (기본 "ko")

### 7.2 감정 기반 음성 합성

```python
# tts_gemini.py:17-24
EMOTION_TO_INSTRUCTION = {
    "neutral": "",
    "happy": "밝고 즐거운 톤으로",
    "sad": "슬프고 차분한 톤으로",
    "angry": "단호하고 강한 톤으로",
    "surprised": "놀란 듯 높은 톤으로",
    "worried": "걱정스럽고 조심스러운 톤으로",
}
```

- LLM 응답의 `emotion` 필드에 따라 TTS 프롬프트에 감정 지시어를 삽입
- 자연어 프롬프트 방식: `"{감정 지시어} 다음을 말하세요: {텍스트}"` (tts_gemini.py:74-79)

### 7.3 합성 흐름 (`synthesize`)

```python
# tts_gemini.py:53-117
async def synthesize(self, text, emotion="neutral", voice_settings=None) -> Optional[bytes]:
```

**처리 단계:**

```
입력: text + emotion
    │
    ├─ 감정 프롬프트 조합: "밝고 즐거운 톤으로 다음을 말하세요: {text}"
    │
    ├─ Gemini API 호출 (동기, 비동기 미지원)
    │   ├─ model: "gemini-2.5-flash-preview-tts"
    │   ├─ response_modalities: ["AUDIO"]
    │   ├─ voice_config: PrebuiltVoiceConfig(voice_name="Aoede")
    │   └─ contents: 감정 프롬프트
    │
    ├─ 응답 추출: response.candidates[0].content.parts[0].inline_data.data
    │   └─ Raw PCM 데이터
    │
    └─ _pcm_to_wav(): PCM → WAV 변환 (24kHz, 모노, 16bit)

출력: WAV bytes (24kHz) 또는 None
```

### 7.4 PCM → WAV 변환

```python
# tts_gemini.py:119-127
def _pcm_to_wav(self, pcm_data: bytes, sample_rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)           # 모노
        wf.setsampwidth(2)           # 16bit
        wf.setframerate(sample_rate) # 24000Hz
        wf.writeframes(pcm_data)
```

- Gemini API는 raw PCM을 반환하므로 WAV 헤더를 수동 추가
- 출력 샘플레이트: **24kHz** (녹음의 16kHz와 다름)

### 7.5 텍스트 분할

```python
# tts_gemini.py:129-156
def split_text(self, text: str, max_chars: int = 300) -> list[str]:
```

- 300자 이상의 긴 텍스트를 문장 단위 (`.`, `!`, `?`, `~`)로 분할
- 현재 오케스트레이터에서는 `split_text`를 호출하지 않고 전체 텍스트를 한 번에 전달

---

## 8. TTS 파이프라인 — SupertoneTTS (대체 엔진)

> 파일: `src/speech/tts_supertone.py`

### 8.1 개요

```python
# tts_supertone.py:13
SUPERTONE_API_URL = "https://api.supertone.ai/v1/text-to-speech"
```

- Supertone Play API를 REST로 호출하는 대체 TTS 엔진
- **현재 오케스트레이터에서 사용되지 않음** — GeminiTTS가 주 엔진

### 8.2 감정 매핑

```python
# tts_supertone.py:16-23
EMOTION_TO_STYLE = {
    "neutral": "neutral",
    "happy": "happy",
    "sad": "sad",
    "angry": "angry",
    "surprised": "surprised",
    "worried": "sad",        # worried → sad
}
```

- GeminiTTS의 자연어 프롬프트 방식과 달리, API 파라미터로 감정 스타일을 직접 지정

### 8.3 합성 방식

```python
# tts_supertone.py:57-124
async def synthesize(self, text, emotion="neutral", voice_settings=None) -> Optional[bytes]:
    payload = {
        "text": text,
        "language": self._language,
        "style": style,
        "model": self._model,          # "sona_speech_2"
        "voice_settings": {
            "pitch_shift": self._pitch_shift,
            "pitch_variance": pitch_variance,
            "speed": speed,
        },
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(url, json=payload, headers=headers)
```

- `httpx.AsyncClient`로 비동기 HTTP POST 요청
- 응답: 오디오 바이트 (WAV 또는 raw, API 스펙에 따름)
- 타임아웃: 30초

### 8.4 GeminiTTS와의 비교

| 항목 | GeminiTTS | SupertoneTTS |
|------|-----------|-------------|
| API 프로토콜 | Google genai SDK | REST (httpx) |
| 감정 제어 | 자연어 프롬프트 | API 파라미터 (style) |
| 음성 설정 | voice_name만 | pitch_shift, pitch_variance, speed |
| 출력 포맷 | PCM → WAV (24kHz) | API 직접 반환 |
| 비동기 지원 | 동기 API (executor 감싸기 필요) | 네이티브 비동기 |
| 현재 사용 | **주 엔진** (orchestrator.py:157) | 미사용 (speech/__init__.py에서 export만) |

---

## 9. 마이크 On/Off 제어 흐름

### 9.1 제어 경로

마이크 On/Off는 **3가지 경로**로 트리거된다:

```
경로 1: 블루투스 앱 → mic_control 메시지
  handler.py:112-117 → orchestrator._on_mic_control()

경로 2: 블루투스 앱 → setting 메시지 (key="mic_enabled")
  handler.py:106-110 → orchestrator._on_setting()
    → _apply_live_setting("mic_enabled", ...)
    → asyncio.create_task(_on_mic_control(enabled))

경로 3: 서버 시작 시 config 복원
  orchestrator.py:218-224 → config에서 mic_enabled 읽어서 자동 시작
```

### 9.2 `_on_mic_control` 처리 흐름

```python
# orchestrator.py:505-526
async def _on_mic_control(self, enabled: bool) -> None:
    # 1. config.json에 영속 저장
    self._config.update_setting("audio", "mic_enabled", enabled)

    # 2. AppState 업데이트 (이벤트 발행: MIC_ON/MIC_OFF)
    await self._app_state.set_mic(enabled)

    # 3. voice_loop 시작/중지
    if enabled:
        await self._ensure_voice_loop_running()
    else:
        await self._ensure_voice_loop_stopped()

    # 4. BT Status 전송 (앱 UI 동기화)
    status = self._app_state.to_status_dict()
    await self._bt_server.send(status)
```

### 9.3 voice_loop 시작/중지 관리

**시작 (`_ensure_voice_loop_running`):**
```python
# orchestrator.py:476-489
async def _ensure_voice_loop_running(self) -> None:
    # 전제 조건: recorder와 stt가 모두 초기화되어 있어야 함
    if not self._recorder or not self._stt:
        return  # 마이크/STT 없으면 시작 불가

    # 중복 방지: 이미 실행 중이면 건너뜀
    if self._voice_loop_task and not self._voice_loop_task.done():
        return

    self._voice_loop_task = asyncio.create_task(self._voice_loop())
```

**중지 (`_ensure_voice_loop_stopped`):**
```python
# orchestrator.py:491-503
async def _ensure_voice_loop_stopped(self) -> None:
    if self._voice_loop_task and not self._voice_loop_task.done():
        self._voice_loop_task.cancel()
        await self._voice_loop_task   # CancelledError 대기
    self._voice_loop_task = None
    if self._recorder:
        self._recorder.stop()         # 마이크 스트림도 닫기
```

### 9.4 마이크 상태 영속화

```python
# orchestrator.py:512
self._config.update_setting("audio", "mic_enabled", enabled)
```

- 마이크 On/Off 상태가 `settings.json`의 `audio.mic_enabled`에 저장됨
- 서버 재시작 시 이전 마이크 상태가 자동 복원됨 (orchestrator.py:218-224)

---

## 10. 음성 파이프라인 (voice_loop) 전체 흐름

### 10.1 voice_loop 상세 흐름

```python
# orchestrator.py:528-609
async def _voice_loop(self) -> None:
```

```
┌─────────────────────────────────────────────────────────────────┐
│                         voice_loop                              │
│                                                                  │
│  while mic_enabled:                                             │
│    │                                                            │
│    ├─ (1) AppState → LISTENING                                  │
│    │   BT → pipeline_status("listening", "음성 감지 대기 중")   │
│    │                                                            │
│    ├─ (2) recorder.record_until_silence()                       │
│    │   ├─ 마이크 → 30ms 프레임 읽기 (run_in_executor)          │
│    │   ├─ RMS + VAD 하이브리드 음성 판정                        │
│    │   ├─ 발화 감지 → 프레임 수집                               │
│    │   ├─ 800ms 침묵 → 녹음 종료                               │
│    │   └─ WAV bytes 반환 (또는 None → continue)                │
│    │                                                            │
│    ├─ (3) 사전 필터 — RMS/Duration 체크                        │
│    │   ├─ rms < min_rms_energy (1200) → continue               │
│    │   └─ duration_ms < min_audio_duration_ms (500) → continue │
│    │                                                            │
│    ├─ (4) STT → BT pipeline_status("transcribing")             │
│    │   └─ stt.transcribe(wav_bytes, audio_metrics)              │
│    │       ├─ Whisper API 호출                                  │
│    │       ├─ no_speech_prob 필터                               │
│    │       ├─ 블랙리스트 필터                                   │
│    │       └─ text 반환 (또는 None → continue)                  │
│    │                                                            │
│    ├─ (5) 알림음 재생 — player.play_chime()                     │
│    │   └─ "띠롱" (A5→C#6, 300ms)                               │
│    │                                                            │
│    ├─ (6) BT → pipeline_status("thinking")                     │
│    │                                                            │
│    └─ (7) _process_message(text, source="voice")               │
│        ├─ ConversationStore 저장                                │
│        ├─ 단기 기억 추가                                        │
│        ├─ 장기 기억 검색                                        │
│        ├─ 시스템 프롬프트 빌드                                  │
│        ├─ LLM 호출 → 응답 생성                                 │
│        ├─ TTS 합성 + 재생                                       │
│        │   ├─ AppState → SPEAKING                               │
│        │   ├─ BT → pipeline_status("speaking")                  │
│        │   ├─ tts.synthesize(text, emotion)                     │
│        │   └─ player.play_wav(audio_bytes)                      │
│        └─ 후처리 (감정, 진화, 기억 추출)                        │
│                                                                  │
│  ← CancelledError → 정상 종료                                   │
│  ← Exception → 오류 로그 + 종료                                │
│  finally: BT → pipeline_status("idle")                          │
└─────────────────────────────────────────────────────────────────┘
```

### 10.2 BT 연결 독립성

```python
# orchestrator.py:528-533
"""음성 파이프라인 무한 루프 (마이크 ON 동안).

BT 연결 여부와 무관하게 동작한다.
BT 미연결 시 send()가 조용히 스킵되지만 녹음→STT→LLM→TTS는 계속 진행.
"""
```

- voice_loop은 블루투스 연결 상태와 **독립적으로** 동작
- BT 미연결 시에도 녹음 → STT → LLM → TTS → 스피커 재생 전체 파이프라인이 정상 동작
- BT 미연결 시 `_bt_server.send()`는 조용히 무시됨

### 10.3 TTS 재생 판정 로직

```python
# orchestrator.py:399-404
should_speak = (
    self._tts is not None
    and self._player is not None
    and (source == "voice" or self._app_state.mic_enabled)
)
```

| source | mic_enabled | should_speak |
|--------|-------------|-------------|
| "voice" | - | True (항상) |
| "text" | True | True |
| "text" | False | False |

- 음성 입력(`source="voice"`)이면 항상 TTS로 응답
- 텍스트 입력(`source="text"`)은 마이크가 켜져 있을 때만 TTS로 응답

### 10.4 사전 필터의 2중 구조

voice_loop 내에서의 사전 필터 (orchestrator.py:557-577)와 WhisperSTT.transcribe() 내부의 사전 필터 (stt_whisper.py:76-84)는 **동일한 메트릭을 2중으로 체크**한다:

| 체크 포인트 | RMS 임계값 | Duration 임계값 |
|-------------|------------|-----------------|
| voice_loop (orchestrator.py:558-559) | `config.stt.min_rms_energy` (1200) | `config.stt.min_audio_duration_ms` (500) |
| WhisperSTT.transcribe (stt_whisper.py:77-84) | `stt_config.min_rms_energy` (300) | `stt_config.min_audio_duration_ms` (500) |

- voice_loop의 임계값이 더 높음 (1200 vs 300)
- voice_loop에서 걸러지지 않은 오디오도 STT 내부에서 한 번 더 체크

---

## 11. 오케스트레이터의 오디오 컴포넌트 통합

### 11.1 컴포넌트 초기화 (orchestrator.py:131-167)

```python
# 모두 Optional — 초기화 실패 시 None (graceful degradation)
self._recorder: Optional[AudioRecorder] = None
self._stt: Optional[WhisperSTT] = None
self._tts: Optional[GeminiTTS] = None
self._player: Optional[AudioPlayer] = None
self._voice_loop_task: Optional[asyncio.Task] = None
```

**초기화 순서:**
1. `AudioRecorder(audio_config, stt_config)` — 마이크 + VAD
2. `WhisperSTT(api_keys, stt_config)` — OpenAI API 키 필요
3. `GeminiTTS(api_keys, tts_config, language)` — Gemini API 키 필요
4. `AudioPlayer(audio_config)` — 출력 디바이스

각 컴포넌트는 **독립적으로** try-except 블록 안에서 초기화되며, 하나가 실패해도 다른 것은 정상 동작한다.

### 11.2 의존 관계

```
voice_loop 시작 전제:
  - self._recorder: 필수 (마이크 없으면 녹음 불가)
  - self._stt: 필수 (STT 없으면 인식 불가)
  - self._tts: 선택 (없으면 텍스트 응답만)
  - self._player: 선택 (없으면 음성 재생 불가)

텍스트 채팅에서 TTS:
  - self._tts: 필수
  - self._player: 필수
  - + mic_enabled == True 조건
```

### 11.3 TTS 엔진 선택

```python
# orchestrator.py:156-160
try:
    self._tts = GeminiTTS(api_keys, tts_config, language)
except Exception as e:
    logger.warning("GeminiTTS 초기화 실패 (API 키 미설정?): %s", e)
```

- **현재 GeminiTTS만 사용** — SupertoneTTS는 import되지만 오케스트레이터에서 인스턴스화되지 않음
- `speech/__init__.py`에서 SupertoneTTS를 export하고 있지만, `orchestrator.py`는 `from src.speech.tts_gemini import GeminiTTS`로 직접 import (orchestrator.py:37)

---

## 12. 설정(config) 구조

### 12.1 오디오 관련 설정 키

**`audio` 섹션** (config.py:64-71):
```json
{
    "input_device": "default",    // 마이크 디바이스
    "output_device": "default",   // 스피커 디바이스
    "sample_rate": 16000,         // 16kHz
    "channels": 1,                // 모노
    "mic_enabled": false,         // 마이크 On/Off (영속)
    "volume": 80,                 // ALSA 시스템 볼륨 (0~100%)
    "chime_volume": 0.2           // 알림음 상대 볼륨 (0.0~1.0)
}
```

**`stt` 섹션** (config.py:25-46):
```json
{
    "language": "ko",
    "vad_aggressiveness": 2,           // VAD 공격성 (0~3)
    "silence_threshold_ms": 800,       // 침묵 판정 시간
    "max_recording_seconds": 30,       // 최대 녹음 시간
    "model": "whisper-1",              // Whisper 모델
    "min_rms_energy": 1200,            // 최소 RMS 에너지
    "no_speech_prob_threshold": 0.6,   // 비음성 확률 임계값
    "hallucination_blacklist": [...],  // 할루시네이션 패턴 12개
    "min_audio_duration_ms": 500       // 최소 녹음 시간
}
```

**`tts` 섹션** (config.py:47-52):
```json
{
    "model": "gemini-2.5-flash-preview-tts",
    "voice_name": "Aoede",
    "default_style": "neutral",
    "speed": 1.0
}
```

### 12.2 BT 설정 키 매핑 (config.py:113-167)

앱에서 블루투스로 변경 가능한 오디오/음성 설정:

| BT 키 | 섹션.키 | 타입 |
|--------|---------|------|
| `mic_enabled` | audio.mic_enabled | bool |
| `volume` | audio.volume | int |
| `chime_volume` | audio.chime_volume | float |
| `stt_language` | stt.language | str |
| `stt_vad_aggressiveness` | stt.vad_aggressiveness | int |
| `stt_silence_threshold_ms` | stt.silence_threshold_ms | int |
| `stt_max_recording_seconds` | stt.max_recording_seconds | int |
| `whisper_model` | stt.model | str |
| `stt_min_rms_energy` | stt.min_rms_energy | int |
| `stt_no_speech_prob_threshold` | stt.no_speech_prob_threshold | float |
| `stt_min_audio_duration_ms` | stt.min_audio_duration_ms | int |
| `tts_voice_name` | tts.voice_name | str |
| `tts_model` | tts.model | str |
| `tts_default_style` | tts.default_style | str |
| `tts_speed` | tts.speed | float |

---

## 13. 이벤트 시스템과 오디오의 관계

### 13.1 관련 이벤트 (events.py)

| 이벤트 | 발행 시점 | 데이터 |
|--------|-----------|--------|
| `MIC_ON` | 마이크 활성화 시 | `{"enabled": True}` |
| `MIC_OFF` | 마이크 비활성화 시 | `{"enabled": False}` |
| `TTS_START` | TTS 합성 시작 | `{"text": str, "emotion": str}` |
| `TTS_DONE` | TTS 합성+재생 완료 | None |
| `STATE_CHANGED` | 상태 변경 시 | `{"state": "listening"/"speaking"/...}` |

### 13.2 상태 전이

```
voice_loop 상태 전이:

  IDLE ──mic ON──→ LISTENING ──녹음+STT──→ THINKING ──LLM──→ SPEAKING ──TTS──→ LISTENING
                      ↑                                                         │
                      └─────────────── 다음 녹음 대기 ──────────────────────────┘

  mic OFF → IDLE
```

### 13.3 BT 파이프라인 상태 메시지

voice_loop이 앱에 전송하는 pipeline_status 메시지:

| phase | message | 시점 |
|-------|---------|------|
| `listening` | "음성 감지 대기 중" | 녹음 시작 전 |
| `transcribing` | "음성 인식 중" | STT 호출 전 |
| `thinking` | "응답 생성 중" | LLM 호출 전 |
| `speaking` | "음성 응답 재생 중" | TTS 재생 전 |
| `idle` | "대기 중" | voice_loop 종료 시 |

---

## 14. 오디오 데이터 포맷 흐름도

```
[마이크 입력]
    │
    ▼ PCM int16, 16kHz, 모노, 30ms(480 샘플) 프레임
    │
[AudioRecorder.record_until_silence()]
    │
    ▼ WAV 16kHz, 모노, 16bit (헤더 포함)
    │
[WhisperSTT.transcribe()]
    │
    ▼ 텍스트 (str)
    │
[LLM 처리]
    │
    ▼ 응답 텍스트 + 감정 (str)
    │
[GeminiTTS.synthesize()]
    │
    ▼ WAV 24kHz, 모노, 16bit (Gemini API 반환 PCM → WAV 변환)
    │
[AudioPlayer.play_wav()]
    │
    ▼ numpy int16 배열 → sounddevice.play()
    │
[스피커 출력]
```

**주의: 녹음(16kHz)과 재생(24kHz) 샘플레이트가 다름**

- 녹음: 16kHz (Whisper API 권장)
- TTS 재생: 24kHz (Gemini TTS 출력)
- AudioPlayer는 WAV 헤더에서 sample_rate를 읽어서 자동 대응 (player.py:43)

---

## 15. Graceful Degradation 전략

### 15.1 컴포넌트별 실패 대응

| 컴포넌트 | 실패 조건 | 대응 |
|----------|-----------|------|
| AudioRecorder | 마이크 없음 / 디바이스 오류 | `self._recorder = None` — voice_loop 시작 불가 |
| WhisperSTT | OpenAI API 키 미설정 | `self._stt = None` — voice_loop 시작 불가 |
| GeminiTTS | Gemini API 키 미설정 | `self._tts = None` — 텍스트 응답만 (음성 응답 없음) |
| AudioPlayer | 스피커 없음 | `self._player = None` — 음성 재생 불가 |
| webrtcvad | 미설치 | RMS 에너지만으로 음성 판정 (recorder.py:110-111) |

### 15.2 조합별 가용 기능

| recorder | stt | tts | player | 가용 기능 |
|----------|-----|-----|--------|-----------|
| O | O | O | O | 음성 대화 (full) |
| O | O | O | X | STT만 동작, 음성 재생 불가 |
| O | O | X | O | STT 동작, 알림음만 재생 |
| O | O | X | X | STT만 동작 |
| X | - | O | O | 텍스트 입력 → TTS 응답 |
| X | - | X | - | 텍스트 전용 채팅 |

### 15.3 voice_loop 시작 전제 조건

```python
# orchestrator.py:478-484
async def _ensure_voice_loop_running(self) -> None:
    if not self._recorder or not self._stt:
        logger.warning(
            "음성 파이프라인 미준비 — voice_loop 시작 불가 "
            "(recorder=%s, stt=%s)", ...)
        return
```

- `recorder`와 `stt` 모두 필수 — 둘 중 하나라도 None이면 voice_loop 시작 불가
- `tts`와 `player`는 선택 — 없어도 voice_loop은 동작하되 음성 응답만 불가

---

## 부록: 주요 설정값 (현재 settings.json)

| 설정 | 현재 값 | 설명 |
|------|---------|------|
| `audio.sample_rate` | 16000 | 녹음 샘플레이트 |
| `audio.channels` | 1 | 모노 |
| `audio.mic_enabled` | true | 마이크 활성 |
| `audio.volume` | 80 (기본) | ALSA 시스템 볼륨 |
| `audio.chime_volume` | 0.2 (기본) | 알림음 볼륨 |
| `stt.language` | "ko" | 한국어 |
| `stt.vad_aggressiveness` | 3 | 높은 공격성 |
| `stt.silence_threshold_ms` | 800 | 침묵 판정 |
| `stt.max_recording_seconds` | 30 | 최대 녹음 |
| `stt.min_rms_energy` | 1200 | 최소 RMS |
| `stt.model` | "whisper-1" | Whisper 모델 |
| `tts.model` | "gemini-2.5-flash-preview-tts" | Gemini TTS |
| `tts.voice_name` | "Aoede" | 음성 이름 |
| `tts.speed` | 1.0 | 재생 속도 |
