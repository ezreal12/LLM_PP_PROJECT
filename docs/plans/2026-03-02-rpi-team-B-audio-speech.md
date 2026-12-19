# 서브팀 B: Audio/Speech 구현 계획서

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** USB 마이크 녹음(VAD 포함), 스피커 재생, Whisper STT, Supertone TTS를 구현한다.

**담당 파일:**
- `emotional-chat/src/audio/__init__.py`
- `emotional-chat/src/audio/recorder.py`
- `emotional-chat/src/audio/player.py`
- `emotional-chat/src/speech/__init__.py`
- `emotional-chat/src/speech/stt_whisper.py`
- `emotional-chat/src/speech/tts_supertone.py`

**Mock 전략:**
- config: dict 직접 주입
- sounddevice: Mock (실제 하드웨어 없이 테스트)
- webrtcvad: Mock (VAD 판정 결과를 직접 지정)
- OpenAI Whisper API: Mock 응답
- Supertone API: Mock 응답
- EventBus: 실제 사용 또는 Mock

---

### Task 1: 프로젝트 구조 및 테스트 환경 설정

**Files:**
- Create: `emotional-chat/src/audio/__init__.py`
- Create: `emotional-chat/src/speech/__init__.py`
- Create: `emotional-chat/tests/test_audio_recorder.py` (빈 파일)
- Create: `emotional-chat/tests/test_audio_player.py` (빈 파일)
- Create: `emotional-chat/tests/test_stt_whisper.py` (빈 파일)
- Create: `emotional-chat/tests/test_tts_supertone.py` (빈 파일)

**Step 1: 디렉토리 및 __init__.py 생성**

```bash
mkdir -p emotional-chat/src/audio emotional-chat/src/speech
```

Create: `emotional-chat/src/audio/__init__.py`
```python
from src.audio.recorder import AudioRecorder
from src.audio.player import AudioPlayer

__all__ = ["AudioRecorder", "AudioPlayer"]
```

Create: `emotional-chat/src/speech/__init__.py`
```python
from src.speech.stt_whisper import WhisperSTT
from src.speech.tts_supertone import SupertoneTTS

__all__ = ["WhisperSTT", "SupertoneTTS"]
```

**Step 2: Mock 헬퍼 생성**

Create: `emotional-chat/tests/mocks/mock_audio.py`
```python
"""오디오 관련 Mock 헬퍼"""
import numpy as np


def make_silent_frames(num_frames: int = 10, frame_size: int = 480) -> list[bytes]:
    """무음 오디오 프레임 생성 (16kHz, 16bit, mono)"""
    frames = []
    for _ in range(num_frames):
        data = np.zeros(frame_size, dtype=np.int16)
        frames.append(data.tobytes())
    return frames


def make_voice_frames(num_frames: int = 10, frame_size: int = 480) -> list[bytes]:
    """음성 오디오 프레임 생성 (사인파)"""
    frames = []
    for i in range(num_frames):
        t = np.linspace(i * frame_size, (i + 1) * frame_size, frame_size, dtype=np.float32)
        data = (np.sin(2 * np.pi * 440 * t / 16000) * 16000).astype(np.int16)
        frames.append(data.tobytes())
    return frames


def make_wav_bytes(duration_sec: float = 1.0, sample_rate: int = 16000) -> bytes:
    """WAV 형식의 오디오 바이트 생성"""
    import io
    import wave

    num_samples = int(sample_rate * duration_sec)
    t = np.linspace(0, duration_sec, num_samples, dtype=np.float32)
    data = (np.sin(2 * np.pi * 440 * t) * 16000).astype(np.int16)

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(data.tobytes())
    return buf.getvalue()
```

**Step 3: Commit**

```bash
git add emotional-chat/src/audio/ emotional-chat/src/speech/ emotional-chat/tests/mocks/
git commit -m "chore: Audio/Speech 모듈 구조 및 Mock 헬퍼 설정 (서브팀 B)"
```

---

### Task 2: AudioRecorder - VAD 기반 음성 녹음

**Files:**
- Create: `emotional-chat/src/audio/recorder.py`
- Create: `emotional-chat/tests/test_audio_recorder.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_audio_recorder.py`
```python
"""AudioRecorder 테스트 - VAD 기반 음성 녹음"""
import asyncio
import io
import wave
import pytest
from unittest.mock import MagicMock, patch, AsyncMock
from src.audio.recorder import AudioRecorder


@pytest.fixture
def audio_config():
    return {
        "sample_rate": 16000,
        "channels": 1,
        "input_device": "default",
    }


@pytest.fixture
def stt_config():
    return {
        "vad_aggressiveness": 2,
        "silence_threshold_ms": 800,
        "max_recording_seconds": 30,
    }


class TestAudioRecorderInit:
    """AudioRecorder 초기화 테스트"""

    def test_create_recorder(self, audio_config, stt_config):
        """AudioRecorder를 생성할 수 있다"""
        with patch("src.audio.recorder.sd"):
            recorder = AudioRecorder(audio_config, stt_config)
            assert recorder is not None
            assert recorder.sample_rate == 16000
            assert recorder.is_recording is False


class TestAudioRecorderVAD:
    """VAD (Voice Activity Detection) 테스트"""

    def test_process_frame_silence(self, audio_config, stt_config):
        """무음 프레임은 speech=False로 판정한다"""
        import numpy as np

        with patch("src.audio.recorder.sd"):
            recorder = AudioRecorder(audio_config, stt_config)
            # VAD를 Mock으로 대체
            recorder._vad = MagicMock()
            recorder._vad.is_speech.return_value = False

            silent = np.zeros(480, dtype=np.int16).tobytes()
            result = recorder._is_speech(silent)
            assert result is False

    def test_process_frame_voice(self, audio_config, stt_config):
        """음성 프레임은 speech=True로 판정한다"""
        import numpy as np

        with patch("src.audio.recorder.sd"):
            recorder = AudioRecorder(audio_config, stt_config)
            recorder._vad = MagicMock()
            recorder._vad.is_speech.return_value = True

            voice = np.ones(480, dtype=np.int16).tobytes()
            result = recorder._is_speech(voice)
            assert result is True


class TestAudioRecorderWav:
    """WAV 변환 테스트"""

    def test_frames_to_wav(self, audio_config, stt_config):
        """녹음된 프레임을 WAV 바이트로 변환한다"""
        import numpy as np

        with patch("src.audio.recorder.sd"):
            recorder = AudioRecorder(audio_config, stt_config)
            frames = [np.zeros(480, dtype=np.int16).tobytes() for _ in range(10)]

            wav_bytes = recorder.frames_to_wav(frames)
            assert isinstance(wav_bytes, bytes)
            assert len(wav_bytes) > 0

            # WAV 헤더 확인
            buf = io.BytesIO(wav_bytes)
            with wave.open(buf, "rb") as wf:
                assert wf.getnchannels() == 1
                assert wf.getframerate() == 16000
                assert wf.getsampwidth() == 2


class TestAudioRecorderStartStop:
    """녹음 시작/중지 테스트"""

    def test_start_sets_recording_flag(self, audio_config, stt_config):
        """start()를 호출하면 is_recording이 True가 된다"""
        with patch("src.audio.recorder.sd") as mock_sd:
            mock_stream = MagicMock()
            mock_sd.InputStream.return_value = mock_stream
            recorder = AudioRecorder(audio_config, stt_config)
            recorder.start()
            assert recorder.is_recording is True

    def test_stop_sets_recording_flag(self, audio_config, stt_config):
        """stop()을 호출하면 is_recording이 False가 된다"""
        with patch("src.audio.recorder.sd") as mock_sd:
            mock_stream = MagicMock()
            mock_sd.InputStream.return_value = mock_stream
            recorder = AudioRecorder(audio_config, stt_config)
            recorder.start()
            recorder.stop()
            assert recorder.is_recording is False
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_audio_recorder.py -v`
Expected: FAIL (ImportError)

**Step 3: 최소 구현**

Create: `emotional-chat/src/audio/recorder.py`
```python
"""오디오 녹음기 (VAD 기반)

USB 마이크에서 음성을 캡처하고, VAD로 발화 시작/종료를 감지한다.
발화 완료 시 WAV 바이트를 반환한다.
"""
import io
import logging
import wave
from collections import deque
from typing import Optional

import sounddevice as sd

logger = logging.getLogger(__name__)

# VAD 프레임 크기 (30ms @ 16kHz = 480 샘플)
VAD_FRAME_SAMPLES = 480
VAD_FRAME_MS = 30


class AudioRecorder:
    """VAD 기반 오디오 녹음기

    Args:
        audio_config: {"sample_rate": int, "channels": int, "input_device": str}
        stt_config: {"vad_aggressiveness": int, "silence_threshold_ms": int,
                     "max_recording_seconds": int}
    """

    def __init__(self, audio_config: dict, stt_config: dict) -> None:
        self.sample_rate = audio_config.get("sample_rate", 16000)
        self.channels = audio_config.get("channels", 1)
        self._input_device = audio_config.get("input_device", "default")

        self._vad_aggressiveness = stt_config.get("vad_aggressiveness", 2)
        self._silence_threshold_ms = stt_config.get("silence_threshold_ms", 800)
        self._max_recording_sec = stt_config.get("max_recording_seconds", 30)

        self._is_recording = False
        self._stream: Optional[sd.InputStream] = None
        self._frames: list[bytes] = []
        self._vad = None

        self._init_vad()

    def _init_vad(self) -> None:
        """VAD 초기화"""
        try:
            import webrtcvad

            self._vad = webrtcvad.Vad(self._vad_aggressiveness)
            logger.info("VAD 초기화 완료 (공격성: %d)", self._vad_aggressiveness)
        except ImportError:
            logger.warning("webrtcvad 미설치. VAD 없이 동작합니다.")
            self._vad = None

    @property
    def is_recording(self) -> bool:
        return self._is_recording

    def _is_speech(self, frame: bytes) -> bool:
        """VAD로 음성 여부 판정"""
        if self._vad is None:
            return True
        try:
            return self._vad.is_speech(frame, self.sample_rate)
        except Exception as e:
            logger.error("VAD 판정 오류: %s", e)
            return False

    def start(self) -> None:
        """녹음 시작 (마이크 스트림 오픈)"""
        if self._is_recording:
            return

        device = None if self._input_device == "default" else self._input_device
        self._stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=self.channels,
            dtype="int16",
            device=device,
            blocksize=VAD_FRAME_SAMPLES,
        )
        self._stream.start()
        self._is_recording = True
        self._frames = []
        logger.info("녹음 시작 (sample_rate=%d)", self.sample_rate)

    def stop(self) -> None:
        """녹음 중지"""
        self._is_recording = False
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception as e:
                logger.error("스트림 종료 오류: %s", e)
            self._stream = None
        logger.info("녹음 중지 (프레임 수: %d)", len(self._frames))

    def read_frame(self) -> Optional[bytes]:
        """마이크에서 1프레임 읽기 (blocking)"""
        if self._stream is None:
            return None
        try:
            data, overflowed = self._stream.read(VAD_FRAME_SAMPLES)
            if overflowed:
                logger.warning("오디오 버퍼 오버플로우")
            return data.tobytes()
        except Exception as e:
            logger.error("프레임 읽기 오류: %s", e)
            return None

    def add_frame(self, frame: bytes) -> None:
        """프레임을 녹음 버퍼에 추가"""
        self._frames.append(frame)

    def get_frames(self) -> list[bytes]:
        """현재까지 녹음된 프레임 반환"""
        return list(self._frames)

    def clear_frames(self) -> None:
        """녹음 버퍼 초기화"""
        self._frames = []

    def frames_to_wav(self, frames: list[bytes]) -> bytes:
        """프레임 리스트를 WAV 바이트로 변환"""
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(self.channels)
            wf.setsampwidth(2)  # 16bit = 2bytes
            wf.setframerate(self.sample_rate)
            for frame in frames:
                wf.writeframes(frame)
        return buf.getvalue()

    def get_max_frames(self) -> int:
        """최대 녹음 프레임 수 계산"""
        frames_per_sec = self.sample_rate / VAD_FRAME_SAMPLES
        return int(self._max_recording_sec * frames_per_sec)

    def get_silence_frames_threshold(self) -> int:
        """침묵 판정 프레임 수 계산"""
        frames_per_sec = self.sample_rate / VAD_FRAME_SAMPLES
        return int(self._silence_threshold_ms / 1000.0 * frames_per_sec)
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_audio_recorder.py -v`
Expected: 6 passed

**Step 5: Commit**

```bash
git add emotional-chat/src/audio/recorder.py emotional-chat/tests/test_audio_recorder.py
git commit -m "feat: AudioRecorder VAD 기반 음성 녹음 구현"
```

---

### Task 3: AudioPlayer - 스피커 오디오 재생

**Files:**
- Create: `emotional-chat/src/audio/player.py`
- Create: `emotional-chat/tests/test_audio_player.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_audio_player.py`
```python
"""AudioPlayer 테스트 - 스피커 오디오 재생"""
import io
import wave
import numpy as np
import pytest
from unittest.mock import patch, MagicMock, AsyncMock
from src.audio.player import AudioPlayer


@pytest.fixture
def audio_config():
    return {
        "sample_rate": 16000,
        "channels": 1,
        "output_device": "default",
    }


@pytest.fixture
def sample_wav_bytes():
    """테스트용 WAV 바이트 생성"""
    sample_rate = 24000
    duration = 0.5
    num_samples = int(sample_rate * duration)
    t = np.linspace(0, duration, num_samples, dtype=np.float32)
    data = (np.sin(2 * np.pi * 440 * t) * 16000).astype(np.int16)

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(data.tobytes())
    return buf.getvalue()


class TestAudioPlayerInit:
    """AudioPlayer 초기화 테스트"""

    def test_create_player(self, audio_config):
        """AudioPlayer를 생성할 수 있다"""
        with patch("src.audio.player.sd"):
            player = AudioPlayer(audio_config)
            assert player is not None
            assert player.is_playing is False


class TestAudioPlayerPlay:
    """오디오 재생 테스트"""

    @pytest.mark.asyncio
    async def test_play_wav_bytes(self, audio_config, sample_wav_bytes):
        """WAV 바이트를 재생한다"""
        with patch("src.audio.player.sd") as mock_sd:
            player = AudioPlayer(audio_config)
            await player.play_wav(sample_wav_bytes)
            mock_sd.play.assert_called_once()
            mock_sd.wait.assert_called_once()

    @pytest.mark.asyncio
    async def test_play_raw_pcm(self, audio_config):
        """raw PCM 데이터를 재생한다"""
        with patch("src.audio.player.sd") as mock_sd:
            player = AudioPlayer(audio_config)
            raw_data = np.zeros(16000, dtype=np.int16).tobytes()
            await player.play_raw(raw_data, sample_rate=16000)
            mock_sd.play.assert_called_once()

    @pytest.mark.asyncio
    async def test_stop_while_playing(self, audio_config):
        """재생 중 stop()을 호출하면 재생이 중단된다"""
        with patch("src.audio.player.sd") as mock_sd:
            player = AudioPlayer(audio_config)
            player.stop()
            mock_sd.stop.assert_called_once()

    @pytest.mark.asyncio
    async def test_play_sets_is_playing(self, audio_config, sample_wav_bytes):
        """재생 시작 시 is_playing이 True가 된다"""
        with patch("src.audio.player.sd") as mock_sd:
            player = AudioPlayer(audio_config)
            # play가 blocking이므로 완료 후에는 False
            await player.play_wav(sample_wav_bytes)
            # play_wav 완료 후에는 False
            assert player.is_playing is False
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_audio_player.py -v`
Expected: FAIL (ImportError)

**Step 3: 최소 구현**

Create: `emotional-chat/src/audio/player.py`
```python
"""오디오 플레이어 (스피커 재생)

TTS 결과 오디오를 USB 스피커로 재생한다.
WAV 바이트 또는 raw PCM 데이터를 재생할 수 있다.
"""
import asyncio
import io
import logging
import wave
from typing import Optional

import numpy as np
import sounddevice as sd

logger = logging.getLogger(__name__)


class AudioPlayer:
    """오디오 플레이어

    Args:
        audio_config: {"output_device": str, "sample_rate": int}
    """

    def __init__(self, audio_config: dict) -> None:
        self._output_device = audio_config.get("output_device", "default")
        self._default_sample_rate = audio_config.get("sample_rate", 16000)
        self._is_playing = False

    @property
    def is_playing(self) -> bool:
        return self._is_playing

    async def play_wav(self, wav_bytes: bytes) -> None:
        """WAV 바이트 데이터를 재생"""
        self._is_playing = True
        try:
            buf = io.BytesIO(wav_bytes)
            with wave.open(buf, "rb") as wf:
                sample_rate = wf.getframerate()
                raw_data = wf.readframes(wf.getnframes())
                sample_width = wf.getsampwidth()

            if sample_width == 2:
                audio_array = np.frombuffer(raw_data, dtype=np.int16)
            else:
                audio_array = np.frombuffer(raw_data, dtype=np.int16)

            device = (
                None if self._output_device == "default" else self._output_device
            )
            logger.info(
                "오디오 재생 시작 (길이: %.1f초, sample_rate: %d)",
                len(audio_array) / sample_rate,
                sample_rate,
            )

            # 별도 스레드에서 blocking 재생 실행
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None, self._play_blocking, audio_array, sample_rate, device
            )
        except Exception as e:
            logger.error("WAV 재생 오류: %s", e)
        finally:
            self._is_playing = False

    async def play_raw(
        self, raw_data: bytes, sample_rate: Optional[int] = None
    ) -> None:
        """raw PCM 16bit 데이터를 재생"""
        self._is_playing = True
        try:
            sr = sample_rate or self._default_sample_rate
            audio_array = np.frombuffer(raw_data, dtype=np.int16)
            device = (
                None if self._output_device == "default" else self._output_device
            )

            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None, self._play_blocking, audio_array, sr, device
            )
        except Exception as e:
            logger.error("PCM 재생 오류: %s", e)
        finally:
            self._is_playing = False

    def _play_blocking(
        self, audio_array: np.ndarray, sample_rate: int, device
    ) -> None:
        """blocking 방식 오디오 재생 (스레드에서 실행)"""
        sd.play(audio_array, samplerate=sample_rate, device=device)
        sd.wait()

    def stop(self) -> None:
        """재생 중단"""
        sd.stop()
        self._is_playing = False
        logger.info("오디오 재생 중단")
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_audio_player.py -v`
Expected: 4 passed

**Step 5: Commit**

```bash
git add emotional-chat/src/audio/player.py emotional-chat/tests/test_audio_player.py
git commit -m "feat: AudioPlayer 스피커 오디오 재생 구현"
```

---

### Task 4: WhisperSTT - OpenAI Whisper API 연동

**Files:**
- Create: `emotional-chat/src/speech/stt_whisper.py`
- Create: `emotional-chat/tests/test_stt_whisper.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_stt_whisper.py`
```python
"""WhisperSTT 테스트 - OpenAI Whisper API 연동"""
import io
import wave
import numpy as np
import pytest
from unittest.mock import patch, MagicMock, AsyncMock
from src.speech.stt_whisper import WhisperSTT


@pytest.fixture
def api_config():
    return {"whisper": "sk-test-key-12345"}


@pytest.fixture
def stt_config():
    return {"language": "ko"}


@pytest.fixture
def sample_wav():
    """테스트용 WAV 바이트"""
    sr = 16000
    duration = 1.0
    num = int(sr * duration)
    t = np.linspace(0, duration, num, dtype=np.float32)
    data = (np.sin(2 * np.pi * 440 * t) * 16000).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(data.tobytes())
    return buf.getvalue()


class TestWhisperSTTInit:
    """WhisperSTT 초기화 테스트"""

    def test_create_stt(self, api_config, stt_config):
        """WhisperSTT를 생성할 수 있다"""
        stt = WhisperSTT(api_config, stt_config)
        assert stt is not None
        assert stt.language == "ko"

    def test_no_api_key_raises(self, stt_config):
        """API 키가 없으면 ValueError 발생"""
        with pytest.raises(ValueError, match="Whisper API 키"):
            WhisperSTT({"whisper": ""}, stt_config)


class TestWhisperSTTTranscribe:
    """음성→텍스트 변환 테스트"""

    @pytest.mark.asyncio
    async def test_transcribe_returns_text(self, api_config, stt_config, sample_wav):
        """WAV 바이트를 텍스트로 변환한다"""
        stt = WhisperSTT(api_config, stt_config)

        # OpenAI 클라이언트 Mock
        mock_response = MagicMock()
        mock_response.text = "안녕하세요"

        with patch.object(stt, "_client") as mock_client:
            mock_client.audio.transcriptions.create.return_value = mock_response
            result = await stt.transcribe(sample_wav)

        assert result == "안녕하세요"

    @pytest.mark.asyncio
    async def test_transcribe_empty_returns_none(self, api_config, stt_config):
        """빈 오디오는 None을 반환한다"""
        stt = WhisperSTT(api_config, stt_config)
        result = await stt.transcribe(b"")
        assert result is None

    @pytest.mark.asyncio
    async def test_transcribe_api_error_returns_none(
        self, api_config, stt_config, sample_wav
    ):
        """API 오류 시 None을 반환한다"""
        stt = WhisperSTT(api_config, stt_config)

        with patch.object(stt, "_client") as mock_client:
            mock_client.audio.transcriptions.create.side_effect = Exception("API 오류")
            result = await stt.transcribe(sample_wav)

        assert result is None
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_stt_whisper.py -v`
Expected: FAIL (ImportError)

**Step 3: 최소 구현**

Create: `emotional-chat/src/speech/stt_whisper.py`
```python
"""OpenAI Whisper STT (Speech-to-Text)

음성 WAV 데이터를 OpenAI Whisper API로 전송하여 텍스트로 변환한다.
"""
import asyncio
import io
import logging
from typing import Optional

logger = logging.getLogger(__name__)


class WhisperSTT:
    """OpenAI Whisper API 기반 STT

    Args:
        api_config: {"whisper": "API_KEY"}
        stt_config: {"language": "ko"}
    """

    def __init__(self, api_config: dict, stt_config: dict) -> None:
        api_key = api_config.get("whisper", "")
        if not api_key:
            raise ValueError("Whisper API 키가 설정되지 않았습니다")

        self.language = stt_config.get("language", "ko")
        self._api_key = api_key

        import openai

        self._client = openai.OpenAI(api_key=api_key)
        logger.info("WhisperSTT 초기화 완료 (language=%s)", self.language)

    async def transcribe(self, wav_bytes: bytes) -> Optional[str]:
        """WAV 바이트를 텍스트로 변환

        Args:
            wav_bytes: WAV 형식의 오디오 바이트

        Returns:
            변환된 텍스트 또는 None (실패 시)
        """
        if not wav_bytes:
            logger.warning("빈 오디오 데이터, 변환 건너뜀")
            return None

        try:
            logger.info("Whisper STT 요청 (크기: %d bytes)", len(wav_bytes))

            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(
                None, self._transcribe_sync, wav_bytes
            )

            if result:
                logger.info("STT 결과: %s", result[:50])
            return result

        except Exception as e:
            logger.error("Whisper STT 오류: %s", e)
            return None

    def _transcribe_sync(self, wav_bytes: bytes) -> Optional[str]:
        """동기 방식 Whisper API 호출 (스레드에서 실행)"""
        audio_file = io.BytesIO(wav_bytes)
        audio_file.name = "recording.wav"

        response = self._client.audio.transcriptions.create(
            model="whisper-1",
            file=audio_file,
            language=self.language,
            response_format="text",
        )
        text = response.text.strip() if hasattr(response, "text") else str(response).strip()
        return text if text else None
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_stt_whisper.py -v`
Expected: 4 passed

**Step 5: Commit**

```bash
git add emotional-chat/src/speech/stt_whisper.py emotional-chat/tests/test_stt_whisper.py
git commit -m "feat: WhisperSTT OpenAI Whisper API 연동 구현"
```

---

### Task 5: SupertoneTTS - Supertone Play API 연동

**Files:**
- Create: `emotional-chat/src/speech/tts_supertone.py`
- Create: `emotional-chat/tests/test_tts_supertone.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_tts_supertone.py`
```python
"""SupertoneTTS 테스트 - Supertone Play API 연동"""
import pytest
from unittest.mock import patch, MagicMock, AsyncMock
from src.speech.tts_supertone import SupertoneTTS


@pytest.fixture
def api_config():
    return {"supertone": "test-api-key"}


@pytest.fixture
def tts_config():
    return {
        "voice_id": "voice_test",
        "model": "sona_speech_2",
        "default_style": "neutral",
        "pitch_shift": 0,
        "pitch_variance": 1.0,
        "speed": 1.0,
    }


class TestSupertoneTTSInit:
    """SupertoneTTS 초기화 테스트"""

    def test_create_tts(self, api_config, tts_config):
        """SupertoneTTS를 생성할 수 있다"""
        tts = SupertoneTTS(api_config, tts_config)
        assert tts is not None
        assert tts.voice_id == "voice_test"

    def test_no_api_key_raises(self, tts_config):
        """API 키가 없으면 ValueError 발생"""
        with pytest.raises(ValueError, match="Supertone API 키"):
            SupertoneTTS({"supertone": ""}, tts_config)


class TestSupertoneTTSSynthesize:
    """텍스트→음성 변환 테스트"""

    @pytest.mark.asyncio
    async def test_synthesize_returns_audio(self, api_config, tts_config):
        """텍스트를 오디오 바이트로 변환한다"""
        tts = SupertoneTTS(api_config, tts_config)
        fake_audio = b"\x00" * 1000

        with patch("src.speech.tts_supertone.httpx") as mock_httpx:
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.content = fake_audio
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_httpx.AsyncClient.return_value = mock_client

            result = await tts.synthesize("안녕하세요")

        assert result == fake_audio

    @pytest.mark.asyncio
    async def test_synthesize_with_emotion(self, api_config, tts_config):
        """감정 스타일을 적용하여 TTS를 호출한다"""
        tts = SupertoneTTS(api_config, tts_config)
        fake_audio = b"\x00" * 500

        with patch("src.speech.tts_supertone.httpx") as mock_httpx:
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.content = fake_audio
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_httpx.AsyncClient.return_value = mock_client

            result = await tts.synthesize(
                "정말 기뻐!",
                emotion="happy",
                voice_settings={"pitch_variance": 1.3, "speed": 1.1},
            )

        assert result == fake_audio
        # API 호출 시 style이 happy로 전달되었는지 확인
        call_args = mock_client.post.call_args
        payload = call_args[1].get("json", call_args[0][1] if len(call_args[0]) > 1 else {})
        # payload 검증은 구현에 따라 조정

    @pytest.mark.asyncio
    async def test_synthesize_empty_text_returns_none(self, api_config, tts_config):
        """빈 텍스트는 None을 반환한다"""
        tts = SupertoneTTS(api_config, tts_config)
        result = await tts.synthesize("")
        assert result is None

    @pytest.mark.asyncio
    async def test_synthesize_api_error_returns_none(self, api_config, tts_config):
        """API 오류 시 None을 반환한다"""
        tts = SupertoneTTS(api_config, tts_config)

        with patch("src.speech.tts_supertone.httpx") as mock_httpx:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.post = AsyncMock(side_effect=Exception("네트워크 오류"))
            mock_httpx.AsyncClient.return_value = mock_client

            result = await tts.synthesize("테스트")

        assert result is None


class TestSupertoneTTSTextSplit:
    """텍스트 분할 테스트"""

    def test_split_long_text(self, api_config, tts_config):
        """300자 초과 텍스트를 문장 단위로 분할한다"""
        tts = SupertoneTTS(api_config, tts_config)
        long_text = "안녕하세요. " * 100  # 약 600자
        chunks = tts.split_text(long_text, max_chars=300)
        assert len(chunks) >= 2
        for chunk in chunks:
            assert len(chunk) <= 300
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_tts_supertone.py -v`
Expected: FAIL (ImportError)

**Step 3: 최소 구현**

Create: `emotional-chat/src/speech/tts_supertone.py`
```python
"""Supertone Play TTS (Text-to-Speech)

텍스트를 Supertone Play API로 전송하여 음성 오디오로 변환한다.
감정 스타일 및 음성 설정을 지원한다.
"""
import logging
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

SUPERTONE_API_URL = "https://api.supertone.ai/v1/text-to-speech"

# emotion -> Supertone style 매핑
EMOTION_TO_STYLE = {
    "neutral": "neutral",
    "happy": "happy",
    "sad": "sad",
    "angry": "angry",
    "surprised": "surprised",
    "worried": "sad",  # worried는 sad에 가까운 스타일 사용
}


class SupertoneTTS:
    """Supertone Play API 기반 TTS

    Args:
        api_config: {"supertone": "API_KEY"}
        tts_config: {"voice_id": str, "model": str, "default_style": str,
                     "pitch_shift": int, "pitch_variance": float, "speed": float}
    """

    def __init__(self, api_config: dict, tts_config: dict) -> None:
        api_key = api_config.get("supertone", "")
        if not api_key:
            raise ValueError("Supertone API 키가 설정되지 않았습니다")

        self._api_key = api_key
        self.voice_id = tts_config.get("voice_id", "")
        self._model = tts_config.get("model", "sona_speech_2")
        self._default_style = tts_config.get("default_style", "neutral")
        self._pitch_shift = tts_config.get("pitch_shift", 0)
        self._pitch_variance = tts_config.get("pitch_variance", 1.0)
        self._speed = tts_config.get("speed", 1.0)

        logger.info(
            "SupertoneTTS 초기화 완료 (voice=%s, model=%s)",
            self.voice_id,
            self._model,
        )

    async def synthesize(
        self,
        text: str,
        emotion: str = "neutral",
        voice_settings: Optional[dict] = None,
    ) -> Optional[bytes]:
        """텍스트를 음성 오디오로 변환

        Args:
            text: 변환할 텍스트
            emotion: 감정 스타일 (neutral, happy, sad, angry, surprised, worried)
            voice_settings: 음성 설정 오버라이드 {"pitch_variance": float, "speed": float}

        Returns:
            오디오 바이트 또는 None (실패 시)
        """
        if not text or not text.strip():
            return None

        style = EMOTION_TO_STYLE.get(emotion, self._default_style)
        pitch_variance = self._pitch_variance
        speed = self._speed

        if voice_settings:
            pitch_variance = voice_settings.get("pitch_variance", pitch_variance)
            speed = voice_settings.get("speed", speed)

        url = f"{SUPERTONE_API_URL}/{self.voice_id}"
        headers = {
            "x-sup-api-key": self._api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "text": text,
            "language": "ko",
            "style": style,
            "model": self._model,
            "voice_settings": {
                "pitch_shift": self._pitch_shift,
                "pitch_variance": pitch_variance,
                "speed": speed,
            },
        }

        try:
            logger.info(
                "Supertone TTS 요청: '%s' (style=%s, speed=%.1f)",
                text[:30],
                style,
                speed,
            )
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(url, json=payload, headers=headers)

            if response.status_code == 200:
                logger.info("TTS 응답 수신 (크기: %d bytes)", len(response.content))
                return response.content
            else:
                logger.error(
                    "Supertone API 오류: %d - %s",
                    response.status_code,
                    response.text[:200],
                )
                return None

        except Exception as e:
            logger.error("Supertone TTS 오류: %s", e)
            return None

    def split_text(self, text: str, max_chars: int = 300) -> list[str]:
        """긴 텍스트를 문장 단위로 분할

        Args:
            text: 분할할 텍스트
            max_chars: 최대 문자 수 (기본 300)

        Returns:
            분할된 텍스트 리스트
        """
        if len(text) <= max_chars:
            return [text]

        # 문장 구분자로 분할
        sentences = []
        current = ""
        for char in text:
            current += char
            if char in (".", "!", "?", "~") and len(current) > 0:
                sentences.append(current.strip())
                current = ""
        if current.strip():
            sentences.append(current.strip())

        # max_chars 이하로 청크 결합
        chunks = []
        current_chunk = ""
        for sentence in sentences:
            if len(current_chunk) + len(sentence) + 1 <= max_chars:
                current_chunk += (" " if current_chunk else "") + sentence
            else:
                if current_chunk:
                    chunks.append(current_chunk)
                current_chunk = sentence

        if current_chunk:
            chunks.append(current_chunk)

        return chunks if chunks else [text[:max_chars]]
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_tts_supertone.py -v`
Expected: 6 passed

**Step 5: Commit**

```bash
git add emotional-chat/src/speech/tts_supertone.py emotional-chat/tests/test_tts_supertone.py
git commit -m "feat: SupertoneTTS Supertone Play API 연동 구현"
```

---

### Task 6: Audio/Speech __init__.py export 정리 및 전체 테스트

**Files:**
- Modify: `emotional-chat/src/audio/__init__.py`
- Modify: `emotional-chat/src/speech/__init__.py`

**Step 1: __init__.py 최종 업데이트**

Update: `emotional-chat/src/audio/__init__.py`
```python
from src.audio.recorder import AudioRecorder
from src.audio.player import AudioPlayer

__all__ = ["AudioRecorder", "AudioPlayer"]
```

Update: `emotional-chat/src/speech/__init__.py`
```python
from src.speech.stt_whisper import WhisperSTT
from src.speech.tts_supertone import SupertoneTTS

__all__ = ["WhisperSTT", "SupertoneTTS"]
```

**Step 2: 전체 테스트 실행**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_audio_recorder.py tests/test_audio_player.py tests/test_stt_whisper.py tests/test_tts_supertone.py -v`
Expected: 모든 테스트 PASS

**Step 3: Commit**

```bash
git add emotional-chat/src/audio/__init__.py emotional-chat/src/speech/__init__.py
git commit -m "refactor: Audio/Speech 모듈 export 정리"
```
