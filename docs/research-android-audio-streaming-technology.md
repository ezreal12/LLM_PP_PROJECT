# 안드로이드 마이크 → 블루투스 오디오 스트리밍 기술 조사

> 조사일: 2026-03-21
> 목적: 안드로이드 앱에서 마이크 입력을 캡처하여 블루투스 RFCOMM을 통해 서버로 전송, STT 처리하는 기술 방안 조사

---

## 1. 현재 프로젝트 구조 분석

### 1.1 서버 음성 파이프라인 (현재)

```
[RPi 마이크] → AudioRecorder (sounddevice, 16kHz/16bit/mono)
             → VAD (webrtcvad, 30ms 프레임)
             → 발화 감지 시 WAV 변환
             → WhisperSTT (OpenAI Whisper API)
             → LLM → TTS → 스피커
```

- **오디오 설정**: `sample_rate=16000`, `channels=1`, `dtype=int16` (PCM 16bit)
- **VAD 프레임**: 480 샘플 (30ms @ 16kHz)
- **침묵 임계값**: 800ms, **최대 녹음**: 30초
- **RMS 에너지 임계값**: 1200 (min_rms_energy)
- **STT 입력 형식**: WAV 바이트 (16kHz/16bit/mono)

### 1.2 블루투스 통신 (현재)

```
[Android] ←→ RFCOMM SPP (JSON + \n 구분자) ←→ [RPi 서버]
```

- **프로토콜**: JSON 텍스트 + 줄바꿈(`\n`) 구분자
- **UUID**: `00001101-0000-1000-8000-00805F9B34FB` (SPP)
- **최대 메시지 크기**: 32KB (32768 bytes)
- **수신 버퍼**: 4096 bytes per recv()
- **인코딩**: UTF-8

### 1.3 안드로이드 앱 (현재)

- **기술 스택**: Kotlin + Jetpack Compose
- **블루투스 권한**: BLUETOOTH, BLUETOOTH_ADMIN, BLUETOOTH_CONNECT, BLUETOOTH_SCAN
- **오디오 권한**: **미등록** (RECORD_AUDIO 없음 - 추가 필요)
- **마이크 제어**: `mic_control` 메시지로 서버의 마이크 ON/OFF 토글만 수행

---

## 2. 안드로이드 마이크 캡처 API 비교

### 2.1 AudioRecord vs MediaRecorder

| 비교 항목 | AudioRecord | MediaRecorder |
|-----------|-------------|---------------|
| **API 레벨** | API 3+ | API 1+ |
| **데이터 접근** | Raw PCM 직접 접근 | 파일 출력만 가능 |
| **실시간 처리** | 가능 (프레임 단위 읽기) | 불가능 |
| **오디오 포맷** | PCM 8/16/Float | AMR, AAC, MPEG4 등 압축 |
| **커스터마이징** | 높음 (버퍼 크기, 샘플레이트 등) | 낮음 |
| **VAD 적용** | 가능 (프레임별 분석) | 불가능 |
| **스트리밍 적합성** | **매우 적합** | 부적합 |
| **구현 복잡도** | 중간 | 낮음 |

**결론**: 실시간 오디오 스트리밍에는 **AudioRecord가 유일한 선택지**. MediaRecorder는 파일 녹음용이므로 이 용도에 부적합.

### 2.2 AudioRecord 적절한 설정

서버의 Whisper STT와 호환되려면 서버 측 설정과 일치시켜야 한다.

```kotlin
// 서버 호환 설정 (settings.json 기준)
val SAMPLE_RATE = 16000          // 서버: audio.sample_rate = 16000
val CHANNEL_CONFIG = AudioFormat.CHANNEL_IN_MONO  // 서버: audio.channels = 1
val AUDIO_FORMAT = AudioFormat.ENCODING_PCM_16BIT // 서버: dtype = int16
val BUFFER_SIZE = AudioRecord.getMinBufferSize(
    SAMPLE_RATE, CHANNEL_CONFIG, AUDIO_FORMAT
)

val audioRecord = AudioRecord(
    MediaRecorder.AudioSource.MIC,
    SAMPLE_RATE,
    CHANNEL_CONFIG,
    AUDIO_FORMAT,
    BUFFER_SIZE
)
```

### 2.3 필요한 권한

```xml
<!-- AndroidManifest.xml에 추가 필요 -->
<uses-permission android:name="android.permission.RECORD_AUDIO" />
```

런타임 권한 요청도 필수 (Android 6.0+).

---

## 3. 오디오 데이터 전송 방식 비교

### 3.1 대역폭 기초 계산

| 항목 | 값 |
|------|-----|
| PCM 16kHz / 16bit / mono 비트레이트 | **256 kbps** (32 KB/s) |
| RFCOMM BR (Bluetooth 1.x) 실측 처리량 | 450-500 kbps |
| RFCOMM EDR (Bluetooth 2.0+) 실측 처리량 | 1.2-1.5 Mbps |
| Opus 압축 (음성, 16kbps) 비트레이트 | **16 kbps** (2 KB/s) |
| Opus 압축 (음성, 32kbps) 비트레이트 | **32 kbps** (4 KB/s) |
| 현재 RFCOMM 수신 버퍼 | 4096 bytes/recv |
| 현재 프로토콜 최대 메시지 크기 | 32KB |

### 3.2 방식 A: Raw PCM 청크 전송 (기존 JSON 프로토콜 확장)

**개념**: 기존 JSON 프로토콜에 오디오 타입 메시지를 추가하여 PCM 데이터를 Base64 인코딩 후 전송.

```
Android:
  AudioRecord → PCM 프레임 수집 → Base64 인코딩
  → {"type": "audio_chunk", "data": "<base64>", "seq": N}
  → RFCOMM 전송

Server:
  JSON 파싱 → Base64 디코딩 → PCM 버퍼 축적
  → VAD 판정 → WAV 변환 → Whisper STT
```

| 장점 | 단점 |
|------|------|
| 기존 프로토콜과 완전 호환 | Base64로 33% 오버헤드 (256→341 kbps) |
| 서버 측 코드 변경 최소 | RFCOMM BR에서 대역폭 여유 줄어듦 |
| JSON 파싱 로직 재사용 | 텍스트 메시지와 오디오가 같은 채널 공유 |
| 구현 가장 단순 | 지연시간 증가 (인코딩/디코딩 오버헤드) |

**대역폭 요구**: ~341 kbps (Base64 오버헤드 포함) → RFCOMM BR(450kbps)에서 가능하나 여유 적음
**구현 복잡도**: ★☆☆☆☆ (매우 낮음)
**지연시간**: 중간 (Base64 + JSON 파싱 오버헤드)

### 3.3 방식 B: Opus 압축 후 RFCOMM 전송

**개념**: 안드로이드에서 PCM을 Opus로 압축한 뒤, 바이너리 또는 Base64로 전송.

```
Android:
  AudioRecord → PCM 프레임 → Opus 인코더 (16kbps)
  → {"type": "audio_chunk", "codec": "opus", "data": "<base64>", "seq": N}
  → RFCOMM 전송

Server:
  JSON 파싱 → Base64 디코딩 → Opus 디코더 (PyOgg)
  → PCM 16kHz → VAD/WAV → Whisper STT
```

| 장점 | 단점 |
|------|------|
| 대역폭 극적 감소 (256→16-32 kbps) | Opus 라이브러리 의존성 추가 (양쪽) |
| RFCOMM 대역폭 여유 매우 큼 | 인코딩/디코딩 CPU 부하 |
| 패킷 손실 내성 (Opus PLC) | 구현 복잡도 증가 |
| 기존 프로토콜 호환 유지 가능 | 추가 지연 (인코딩 프레임 크기만큼) |

**사용 가능한 라이브러리**:
- Android: `kopus` (Kotlin Multiplatform, MIT, Opus 공식 바인딩)
- Android: `android-opus-codec` (JNI/C++, libopus 1.3.1)
- Server (Python): `PyOgg` (OpusEncoder/OpusDecoder, 16kHz 지원)

**대역폭 요구**: ~21-43 kbps (Base64 오버헤드 포함) → RFCOMM에서 매우 여유
**구현 복잡도**: ★★★☆☆ (중간)
**지연시간**: 낮음 (Opus 프레임 20ms + 전송)

### 3.4 방식 C: 전체 발화 녹음 후 WAV 파일 전송

**개념**: 안드로이드에서 VAD로 발화를 감지하고, 완전한 발화를 WAV로 만들어 한 번에 전송.

```
Android:
  AudioRecord → VAD로 발화 시작/종료 감지
  → 발화 구간 PCM 수집 → WAV 변환
  → 바이너리 전송 프로토콜 (헤더 + WAV 데이터)
  → RFCOMM 전송

Server:
  바이너리 수신 → WAV 파일 → Whisper STT
```

| 장점 | 단점 |
|------|------|
| 서버 STT 파이프라인 변경 최소 | 발화 끝날 때까지 대기 (높은 지연) |
| WAV를 그대로 Whisper에 전달 | 바이너리 전송 프로토콜 별도 필요 |
| 안드로이드에서 VAD 처리 | 30초 발화 시 WAV = 960KB (전송 1.9초@BR) |
| 네트워크 효율적 (필요한 것만 전송) | 기존 JSON 프로토콜과 혼용 복잡 |

**대역폭 요구**: 발화 시에만 burst (예: 5초 발화 = 160KB, 전송 0.32초@BR)
**구현 복잡도**: ★★★☆☆ (중간)
**지연시간**: 높음 (발화 종료 + 전송 + STT)

### 3.5 방식 D: 별도 오디오 채널 (WebRTC 등)

**개념**: 블루투스 RFCOMM은 제어 채널로만 사용하고, Wi-Fi/WebRTC로 오디오 전송.

```
Android:
  AudioRecord → WebRTC/UDP → Wi-Fi → Server
  블루투스 RFCOMM은 기존 JSON 메시지만

Server:
  WebRTC/UDP 수신 → PCM → Whisper STT
```

| 장점 | 단점 |
|------|------|
| 대역폭 제한 없음 | Wi-Fi 연결 필수 (항상 가용하지 않음) |
| 오디오와 제어 채널 분리 | 아키텍처 복잡도 급증 |
| 낮은 지연시간 (UDP) | WebRTC 서버 구현 필요 |
| 고품질 오디오 전송 가능 | 두 개의 통신 채널 관리 |

**대역폭 요구**: Wi-Fi 사용 시 무제한
**구현 복잡도**: ★★★★★ (매우 높음)
**지연시간**: 매우 낮음 (UDP 기반)

### 3.6 전송 방식 종합 비교표

| 비교 항목 | A: Raw PCM | B: Opus 압축 | C: WAV 배치 | D: WebRTC |
|-----------|:----------:|:------------:|:-----------:|:---------:|
| **대역폭 요구** | 341 kbps | 21-43 kbps | burst | 무제한 |
| **RFCOMM BR 가능** | 가능 (여유 적음) | **매우 여유** | 가능 | N/A |
| **구현 복잡도** | **매우 낮음** | 중간 | 중간 | 매우 높음 |
| **지연시간** | 중간 | **낮음** | 높음 | 매우 낮음 |
| **프로토콜 호환성** | **완전 호환** | 호환 | 별도 필요 | 별도 채널 |
| **서버 변경량** | 적음 | 중간 | 적음 | 많음 |
| **안드로이드 변경량** | 적음 | 중간 | 중간 | 많음 |
| **오디오 품질** | 원본 | 매우 좋음 | 원본 | 원본 |
| **패킷 손실 대응** | 없음 | PLC 지원 | 재전송 필요 | 내장 |
| **추가 의존성** | 없음 | Opus 라이브러리 | 없음 | WebRTC |
| **Wi-Fi 필요** | 아니오 | 아니오 | 아니오 | **필수** |

---

## 4. 서버 측 수신 및 STT 통합

### 4.1 현재 STT 파이프라인

```python
# orchestrator.py voice_loop:
wav_bytes = await self._recorder.record_until_silence()  # AudioRecorder
text = await self._stt.transcribe(wav_bytes, audio_metrics)  # WhisperSTT

# WhisperSTT.transcribe():
# wav_bytes (WAV 형식) → OpenAI Whisper API → 텍스트
```

**핵심**: `WhisperSTT.transcribe()`는 **WAV 바이트**를 입력으로 받음.

### 4.2 안드로이드 오디오 주입 방법

안드로이드에서 받은 오디오를 기존 STT 파이프라인에 주입하려면:

1. **PCM 데이터 수집**: RFCOMM으로 수신한 오디오 청크를 PCM 버퍼에 축적
2. **WAV 변환**: `AudioRecorder.frames_to_wav()` 방식 그대로 활용 가능
   ```python
   # recorder.py의 frames_to_wav 메서드와 동일한 로직
   buf = io.BytesIO()
   with wave.open(buf, "wb") as wf:
       wf.setnchannels(1)        # mono
       wf.setsampwidth(2)        # 16bit
       wf.setframerate(16000)    # 16kHz
       wf.writeframes(pcm_data)
   wav_bytes = buf.getvalue()
   ```
3. **STT 호출**: `stt.transcribe(wav_bytes)` 직접 호출

### 4.3 오디오 포맷 변환 필요 여부

| 시나리오 | 변환 필요 | 설명 |
|----------|----------|------|
| 안드로이드 16kHz/16bit/mono PCM | **불필요** | 서버와 동일 설정 |
| 안드로이드 44.1kHz PCM | **필요** | 리샘플링 (scipy/librosa) |
| Opus 압축 전송 | **필요** | Opus 디코딩 → PCM → WAV |
| WAV 파일 전송 | **불필요** | 그대로 Whisper에 전달 |

**권장**: 안드로이드에서 **16kHz/16bit/mono**로 녹음하면 서버 측 변환 불필요.

---

## 5. VAD (Voice Activity Detection) 고려사항

### 5.1 VAD 위치 선택지

| VAD 위치 | 장점 | 단점 |
|----------|------|------|
| **안드로이드 측** | 대역폭 절약 (음성만 전송), 서버 부하 감소 | 안드로이드 CPU/배터리 사용, 추가 라이브러리 |
| **서버 측** | 기존 VAD 로직 재사용, 구현 단순 | 모든 오디오 전송 필요, 대역폭 낭비 |
| **하이브리드** | 최적 효율 | 구현 복잡도 최고 |

### 5.2 안드로이드 VAD 라이브러리

**`android-vad`** (GitHub: gkonovalov/android-vad)
- **WebRTC VAD**: GMM 기반, 초경량, API 21+
  ```kotlin
  val vad = Vad.builder()
      .setSampleRate(SampleRate.SAMPLE_RATE_16K)
      .setFrameSize(FrameSize.FRAME_SIZE_480)  // 30ms @ 16kHz (서버와 동일)
      .setMode(Mode.VERY_AGGRESSIVE)
      .setSilenceDurationMs(800)  // 서버 설정과 동일
      .setSpeechDurationMs(50)
      .build()

  val isSpeech = vad.isSpeech(audioData)
  ```
- **Silero VAD**: 딥러닝 기반, 높은 정확도, API 24+
- **Yamnet VAD**: Google AudioSet 기반, API 23+

### 5.3 권장 전략

**단계별 접근**:

1. **1단계 (초기 구현)**: 서버 측 VAD 사용
   - 안드로이드는 마이크 ON 시 계속 PCM 전송
   - 서버의 기존 `AudioRecorder._is_speech()` 로직에 RFCOMM 수신 PCM 주입
   - 구현 단순, 빠른 프로토타이핑

2. **2단계 (최적화)**: 안드로이드 측 VAD 추가
   - `android-vad` WebRTC VAD 사용 (서버와 동일한 webrtcvad 알고리즘)
   - 음성 구간만 전송하여 대역폭 절약
   - 배터리 최적화

---

## 6. 실시간 vs 배치 처리

### 6.1 비교

| 비교 항목 | 실시간 스트리밍 | 배치 처리 (발화 단위) |
|-----------|:---------------:|:--------------------:|
| **지연시간** | 낮음 (프레임 단위) | 높음 (발화 종료 대기) |
| **대역폭 효율** | 낮음 (침묵도 전송) | 높음 (음성만 전송) |
| **서버 부하** | 높음 (상시 처리) | 낮음 (발화 시만) |
| **구현 복잡도** | 중간 | 중간 |
| **Whisper 호환** | 버퍼링 후 전송 필요 | **자연스럽게 호환** |
| **VAD 위치** | 서버 또는 양쪽 | 안드로이드 |

### 6.2 Whisper STT 특성 고려

Whisper API는 **전체 발화 단위**로 처리하도록 설계되어 있다:
- 입력: 완전한 WAV 파일
- 최대 입력: 30초 (서버의 max_recording_seconds와 동일)
- 실시간 스트리밍 STT가 아님

따라서 **발화 단위 배치 처리가 Whisper와 가장 자연스럽게 호환**된다.

### 6.3 권장 조합

```
[실시간 스트리밍 + 서버 VAD]
  Android: 마이크 ON → PCM 프레임 지속 전송
  Server:  수신 → VAD → 발화 감지 → WAV → Whisper
  장점: 서버의 기존 voice_loop 로직 최대한 재사용
  단점: 대역폭 비효율

[배치 처리 + 안드로이드 VAD]
  Android: 마이크 ON → VAD → 발화 감지 → WAV 생성 → 전송
  Server:  WAV 수신 → Whisper
  장점: 대역폭 효율, 서버 부하 최소
  단점: 안드로이드 VAD 구현 필요
```

---

## 7. 권장 접근법

### 7.1 최종 권장: 방식 A (Raw PCM) + 서버 VAD → 이후 방식 B (Opus) + 안드로이드 VAD로 진화

#### Phase 1: MVP (방식 A - Raw PCM 청크 전송)

```
구현 난이도: ★☆☆☆☆
예상 소요: 2-3일
```

**선택 이유**:
- 기존 JSON 프로토콜 완전 호환
- 추가 라이브러리 의존성 없음
- 서버의 기존 VAD + STT 파이프라인 최대한 재사용
- RFCOMM BR 대역폭(450kbps)으로 PCM(256kbps) 충분히 수용 가능

**프로토콜 확장**:
```json
// Android → Server: 오디오 청크
{"type": "audio_chunk", "data": "<base64 PCM>", "seq": 0, "sample_rate": 16000}

// Android → Server: 오디오 스트리밍 시작/종료
{"type": "audio_stream_start"}
{"type": "audio_stream_stop"}

// Server → Android: STT 결과 (기존 conversation_entry 재사용)
{"type": "conversation_entry", "role": "user", "source": "remote_voice", ...}
```

**안드로이드 변경**:
1. `RECORD_AUDIO` 권한 추가
2. `AudioRecord` 기반 녹음 서비스 구현 (16kHz/16bit/mono)
3. PCM 프레임을 Base64 인코딩하여 `audio_chunk` 메시지로 전송
4. UI에 마이크 입력 소스 선택 (서버 마이크 / 폰 마이크)

**서버 변경**:
1. `handler.py`에 `audio_chunk`, `audio_stream_start/stop` 핸들러 추가
2. PCM 버퍼 관리 클래스 신규 (Base64 디코딩 → PCM 축적)
3. 기존 VAD 로직으로 발화 감지 → WAV 변환 → `WhisperSTT.transcribe()` 호출
4. `protocol.py`에 새 메시지 타입 상수 추가

#### Phase 2: 최적화 (방식 B - Opus 압축)

```
구현 난이도: ★★★☆☆
예상 소요: 3-5일 (Phase 1 완료 후)
```

**Phase 1에서의 개선점**:
- 대역폭 256kbps → 16-32kbps (90% 이상 절약)
- RFCOMM 채널 여유 확보 (텍스트 메시지 지연 방지)
- 패킷 손실 내성 향상 (Opus PLC)

**추가 의존성**:
- Android: `kopus` 또는 `android-opus-codec`
- Server: `PyOgg` (pip install pyogg)

#### Phase 3: 고도화 (안드로이드 VAD)

```
구현 난이도: ★★☆☆☆
예상 소요: 1-2일 (Phase 1 또는 2 완료 후)
```

**추가 의존성**:
- Android: `android-vad` WebRTC VAD 모듈

**효과**:
- 음성 구간만 전송 → 추가 대역폭 절약
- 서버 부하 감소
- 배터리 최적화

### 7.2 구현 난이도 평가

| Phase | 작업 | 안드로이드 | 서버 | 총 난이도 |
|-------|------|-----------|------|----------|
| **Phase 1** | AudioRecord + Base64 PCM | 중 | 하 | ★★☆☆☆ |
| **Phase 2** | Opus 인코딩/디코딩 | 중 | 중 | ★★★☆☆ |
| **Phase 3** | 안드로이드 VAD | 하 | - | ★★☆☆☆ |
| **Phase 1+2+3** | 전체 | - | - | ★★★☆☆ |

---

## 8. 기술 세부사항

### 8.1 AudioRecord 핵심 설정 (Kotlin)

```kotlin
// 서버 호환 설정: 16kHz, mono, 16bit PCM
val SAMPLE_RATE = 16000; val FRAME_SIZE_BYTES = 960  // 30ms 프레임
val audioRecord = AudioRecord(
    MediaRecorder.AudioSource.MIC, SAMPLE_RATE,
    AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT,
    maxOf(AudioRecord.getMinBufferSize(SAMPLE_RATE,
        AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT),
        FRAME_SIZE_BYTES * 4))
// 녹음 스레드에서 audioRecord.read(buffer, 0, FRAME_SIZE_BYTES) 반복 호출
// 읽은 PCM을 Base64 인코딩 → audio_chunk JSON으로 RFCOMM 전송
```

### 8.2 서버 측 수신 핵심 로직 (Python)

```python
# RemoteAudioBuffer: Base64 디코딩 → PCM 축적 → VAD → WAV → WhisperSTT
# add_chunk(): base64.b64decode(data) → self._buffer.extend(pcm)
# to_wav(): wave.open() → setnchannels(1), setsampwidth(2),
#           setframerate(16000) → writeframes(pcm) → Whisper API에 전달
```

### 8.4 전송 빈도 및 패킷 크기 계산

| 프레임 크기 | 초당 프레임 수 | 프레임 PCM 크기 | Base64 크기 | JSON 패킷 크기 (약) |
|------------|:------------:|:-------------:|:----------:|:-----------------:|
| 20ms | 50 | 640 bytes | 856 bytes | ~920 bytes |
| 30ms | 33 | 960 bytes | 1280 bytes | ~1350 bytes |
| 60ms | 16 | 1920 bytes | 2560 bytes | ~2630 bytes |
| 100ms | 10 | 3200 bytes | 4267 bytes | ~4340 bytes |

**권장**: 100ms 프레임으로 전송하면 초당 10개 패킷, 각 ~4.3KB → 총 ~43KB/s (344kbps)
- 패킷 수 감소로 RFCOMM 오버헤드 최소화
- 32KB 메시지 제한 이내
- 지연시간 100ms 추가 (수용 가능)

---

## 9. 리스크 및 고려사항

### 9.1 기술적 리스크

| 리스크 | 영향 | 완화 방안 |
|--------|------|----------|
| RFCOMM 대역폭 부족 (BR) | PCM 전송 불가 | Opus 압축 (Phase 2)으로 전환 |
| 오디오-텍스트 메시지 경합 | 텍스트 응답 지연 | 우선순위 큐, 별도 RFCOMM 채널 |
| 안드로이드 배터리 소모 | 사용 시간 감소 | VAD로 불필요한 전송 제거 |
| 패킷 손실 | 오디오 끊김 | 시퀀스 번호로 감지, Opus PLC |
| Whisper API 지연 | 응답 느림 | 서버 자체 Whisper 모델 사용 고려 |

### 9.2 프로토콜 설계 고려사항

- **바이너리 vs 텍스트**: 초기에는 Base64(텍스트) 방식이 기존 프로토콜과 호환되어 안전. 향후 바이너리 프로토콜 도입 시 대역폭 33% 추가 절약 가능.
- **흐름 제어**: 서버가 처리 중일 때 안드로이드에 `audio_pause` 메시지를 보내 전송 일시 중지 가능.
- **소스 구분**: `conversation_entry`의 `source` 필드를 `"remote_voice"`로 설정하여 서버 마이크(`"voice"`)와 구분.

---

## 10. 결론

현재 프로젝트 구조에서 가장 현실적이고 단계적인 접근법은:

1. **Phase 1 (MVP)**: Raw PCM + Base64 + 기존 JSON 프로토콜 확장
   - 추가 라이브러리 없이 빠르게 구현
   - 서버의 기존 VAD/STT 파이프라인 재사용
   - RFCOMM 대역폭 충분 (PCM 256kbps < RFCOMM 450kbps)

2. **Phase 2 (최적화)**: Opus 압축 도입
   - 대역폭 90% 절약
   - 안정성 향상

3. **Phase 3 (고도화)**: 안드로이드 VAD 도입
   - 음성 구간만 전송
   - 배터리 최적화

**방식 D (WebRTC)는 현재 프로젝트에서 불필요**. 블루투스 RFCOMM만으로 음성 전송이 충분하며, Wi-Fi 의존성을 추가하는 것은 아키텍처 복잡도 대비 이점이 적다.
