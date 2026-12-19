# 음성 파이프라인 방어 로직 분석 보고서

> **작성일:** 2026-03-11
> **분석 대상:** emotional-chat 서버 음성 녹음 → STT → LLM 파이프라인
> **결론:** 방어 로직이 심각하게 부족함. 무효한 녹음이 STT/LLM API를 호출하여 비용 낭비 및 대화 오염 발생.

---

## 1. 핵심 결론

### 방어 로직 현황 요약

| 방어 계층 | 검증 항목 | 상태 | 위치 |
|-----------|---------|------|------|
| **녹음** | 최소 녹음 길이 | ❌ 없음 | `recorder.py` |
| **녹음** | 음량/에너지 수준 | ❌ 없음 | `recorder.py` |
| **녹음** | 침묵 감지 (VAD) | ⚠️ VAD 의존 | `recorder.py:62-70` |
| **녹음** | VAD 미설치 시 폴백 | 🔴 심각 | `recorder.py:64` — 항상 True 반환 |
| **STT** | 입력 오디오 검증 | ⚠️ 빈 바이트만 체크 | `stt_whisper.py:44-46` |
| **STT** | 출력 텍스트 검증 | ⚠️ 빈 문자열만 체크 | `stt_whisper.py:75-76` |
| **STT** | Whisper 환각 필터 | ❌ 없음 | `stt_whisper.py` |
| **오케스트레이터** | 텍스트 길이 검증 | ❌ 없음 | `orchestrator.py:478` |
| **오케스트레이터** | 텍스트 내용 검증 | ❌ 없음 | `orchestrator.py:478` |
| **오케스트레이터** | 패턴 필터 | ❌ 없음 | `orchestrator.py` |

---

## 2. 실제 발생한 문제 (서버 로그 증거)

```
12:30:27 - 녹음 시작 (VAD 미설치 → 모든 프레임을 음성으로 간주)
12:30:57 - 녹음 완료: 1000 프레임, 30.0초 ← 항상 최대 시간 녹음
12:31:00 - STT 전사: "이 영상은 유료광고를 포함하고 있습니다." ← 배경 소음 환각
12:31:02 - LLM 호출 → TTS 재생 ← 무의미한 응답에 API 비용 발생

12:31:40 - 녹음 완료: 1000 프레임, 30.0초
12:31:42 - STT 전사: ". . ." ← 침묵 환각
12:31:44 - LLM 호출 → TTS 재생 ← 역시 비용 낭비
```

---

## 3. 상세 분석: 각 파일별 취약점

### 3-1. AudioRecorder (`src/audio/recorder.py`)

#### VAD 폴백 동작 (CRITICAL)

```python
# 라인 62-70
def _is_speech(self, frame: bytes) -> bool:
    if self._vad is None:
        return True  # ← 🔴 VAD 없으면 모든 프레임이 "음성"
    ...
```

**결과:**
- webrtcvad 미설치 시 `record_until_silence()`가 침묵을 감지하지 못함
- 항상 `max_recording_seconds=30`까지 녹음
- 30초 × 16kHz × 2bytes = 약 960KB의 (대부분 침묵인) WAV가 STT에 전달

#### 누락된 검증

- **최소 녹음 길이**: 0.03초(1 프레임)만 녹음되어도 WAV 반환
- **음량 검증 없음**: 모든 샘플이 0이어도 WAV 반환
- **침묵 비율 검증 없음**: 99% 침묵이어도 WAV 반환

### 3-2. WhisperSTT (`src/speech/stt_whisper.py`)

```python
# 라인 44-46: 입력 검증
if not wav_bytes:  # ← 빈 바이트만 체크
    return None

# 라인 75-76: 출력 검증
text = response.text.strip()
return text if text else None  # ← 빈 문자열만 체크
```

**누락된 검증:**
- **최소 오디오 길이**: 960KB(30초) 침묵도 API에 전송
- **음량 검증 없음**: 침묵 WAV도 API 호출
- **Whisper 환각 필터 없음**: "...", "이 영상은 유료광고를 포함하고 있습니다" 등 알려진 패턴 미필터링
- **신뢰도 검증 없음**: Whisper API의 temperature/confidence 미활용

### 3-3. 오케스트레이터 (`src/core/orchestrator.py`)

```python
# 라인 478: 유일한 텍스트 검증
text = await self._stt.transcribe(wav_bytes)
if not text:   # ← "..."은 non-empty이므로 통과!
    continue

# 라인 488: 무조건 LLM 호출
await self._on_voice_chat(text)
```

**누락된 검증:**
- `"..."`, `"."`, `"....."` → non-empty이므로 LLM 호출
- 1글자 텍스트 → LLM 호출
- 공백만 있는 텍스트 → `strip()` 후 체크 없음
- 알려진 환각 패턴 → 필터 없음

---

## 4. 연쇄 실패 시나리오 (VAD 미설치 시)

```
1. 마이크 ON
   ↓
2. _is_speech() 항상 True → 30초 전체 녹음 (침묵 포함)
   ↓
3. 30초 WAV → Whisper API 호출 ($0.006/분 × 0.5분 = $0.003)
   ↓
4. Whisper 환각 반환: "..." 또는 "이 영상은 유료광고를 포함하고 있습니다"
   ↓
5. `if not text:` 통과 → LLM 호출 ($0.01~0.05)
   ↓
6. LLM 응답 → TTS 호출 ($0.01~0.02)
   ↓
7. 무의미한 응답이 이어폰으로 재생
   ↓
8. 대화 기록에 쓰레기 데이터 추가
   ↓
9. 다시 1번으로 (30초마다 반복)
```

**추정 비용:** 마이크 ON 상태에서 시간당 약 $0.50 이상의 불필요한 API 호출

---

## 5. 추가해야 할 방어 메커니즘

### 5-1. 녹음 후 음량 검증 (recorder.py 또는 orchestrator.py)

```python
import numpy as np

def _is_valid_audio(self, wav_bytes: bytes) -> bool:
    """녹음된 오디오의 음량이 유효한지 검증"""
    # WAV 헤더 스킵 (44 bytes)
    raw = wav_bytes[44:]
    samples = np.frombuffer(raw, dtype=np.int16)

    rms = np.sqrt(np.mean(samples.astype(np.float64) ** 2))
    peak = np.max(np.abs(samples))

    # RMS 200 미만이면 침묵으로 간주
    if rms < 200:
        logger.info("녹음 폐기: 음량 부족 (RMS=%.1f, peak=%d)", rms, peak)
        return False
    return True
```

### 5-2. STT 결과 텍스트 검증 (orchestrator.py)

```python
# Whisper 환각 패턴
_WHISPER_HALLUCINATION_PATTERNS = {
    "이 영상은 유료광고를 포함하고 있습니다",
    "구독과 좋아요 부탁드립니다",
    "시청해주셔서 감사합니다",
    "MBC 뉴스",
}

def _is_valid_transcript(self, text: str) -> bool:
    """STT 결과가 유효한 사용자 발화인지 검증"""
    # 1. 최소 길이 (2자 이상, 공백 제외)
    cleaned = text.strip()
    if len(cleaned) < 2:
        return False

    # 2. 구두점/기호만으로 구성
    import re
    if re.fullmatch(r'[\s.…·,!?\-_~]+', cleaned):
        return False

    # 3. 알려진 환각 패턴
    for pattern in _WHISPER_HALLUCINATION_PATTERNS:
        if pattern in cleaned:
            return False

    return True
```

### 5-3. VAD 폴백 개선 (recorder.py)

```python
def _is_speech(self, frame: bytes) -> bool:
    if self._vad is None:
        # VAD 없을 때: 에너지 기반 간이 판정
        samples = np.frombuffer(frame, dtype=np.int16)
        energy = np.sqrt(np.mean(samples.astype(np.float64) ** 2))
        return energy > 300  # RMS 300 이상이면 음성으로 간주
    ...
```

---

## 6. 관련 파일

| 파일 | 역할 | 핵심 라인 |
|------|------|---------|
| `src/audio/recorder.py` | VAD 녹음 | 62-70 (폴백), 148-193 (녹음 루프) |
| `src/speech/stt_whisper.py` | Whisper API | 44-46 (입력), 75-76 (출력) |
| `src/core/orchestrator.py` | 파이프라인 | 478 (텍스트 검증), 488 (LLM 호출) |
| `src/core/config.py` | 설정값 | 23-28 (STT 설정) |

---

*이 보고서는 서버 소스코드 정적 분석 및 실제 서버 로그를 기반으로 작성되었습니다.*
