"""안드로이드 마이크 스트리밍 버그 수정 테스트 (BUG-B, BUG-C)"""
import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock


def _make_config_mock(min_rms_energy=1200):
    config = MagicMock()
    def _get(section, key, *args):
        if key == "min_rms_energy":
            return min_rms_energy
        if key == "max_recording_seconds":
            return 30
        return None
    config.get.side_effect = _get
    config.get_section.return_value = {}
    config.get_all_settings.return_value = {}
    config._config_dir = "/tmp"
    return config


def _make_buf_mock(rms: float, duration_ms: float = 2000.0):
    buf = MagicMock()
    buf.get_metrics.return_value = {
        "duration_ms": duration_ms,
        "rms": rms,
        "peak": int(rms * 4),
        "chunk_count": int(duration_ms / 50),
    }
    buf.to_wav_bytes.return_value = b"RIFF" + b"\x00" * 44  # 최소 WAV
    return buf


def _make_orch(config, buf, stt_mock, process_mock=None):
    """최소 mock orchestrator 인스턴스 생성"""
    from src.core.orchestrator import ConversationOrchestrator
    orch = object.__new__(ConversationOrchestrator)
    orch._config = config
    orch._remote_audio_streaming = True
    orch._remote_audio_buffer = buf
    orch._stt = stt_mock
    orch._bt_server = AsyncMock()
    orch._process_message = process_mock or AsyncMock()
    orch._remote_processing_lock = asyncio.Lock()
    return orch


class TestBugB_RmsFilter:
    """BUG-B: _on_audio_stream_stop이 RMS 부족 오디오를 STT 호출 전에 필터링"""

    @pytest.mark.asyncio
    async def test_low_rms_audio_skips_stt(self):
        """RMS=320 (TTS 에코 수준)은 STT를 호출하지 않아야 한다"""
        config = _make_config_mock(min_rms_energy=1200)
        buf = _make_buf_mock(rms=320.0)
        stt_mock = AsyncMock()
        stt_mock.transcribe = AsyncMock(return_value="이 텍스트가 나오면 버그")

        orch = _make_orch(config, buf, stt_mock)
        await orch._on_audio_stream_stop()
        # ensure_future 태스크가 완료될 때까지 대기
        await asyncio.sleep(0.1)

        stt_mock.transcribe.assert_not_called()
        assert orch._remote_audio_streaming is False

    @pytest.mark.asyncio
    async def test_high_rms_audio_calls_stt(self):
        """RMS=2027 (실제 발화)는 STT를 호출해야 한다"""
        config = _make_config_mock(min_rms_energy=1200)
        buf = _make_buf_mock(rms=2027.0)
        stt_mock = AsyncMock()
        stt_mock.transcribe = AsyncMock(return_value="저녁 메뉴 추천")
        process_mock = AsyncMock()

        orch = _make_orch(config, buf, stt_mock, process_mock)
        await orch._on_audio_stream_stop()
        # ensure_future 태스크가 완료될 때까지 대기
        await asyncio.sleep(0.1)

        stt_mock.transcribe.assert_called_once()
        process_mock.assert_called_once_with("저녁 메뉴 추천", source="remote_voice")
        assert orch._remote_audio_streaming is False

    @pytest.mark.asyncio
    async def test_boundary_rms_equal_threshold_calls_stt(self):
        """RMS=1200 (경계값)은 STT를 호출해야 한다 (이상, 미만 아님)"""
        config = _make_config_mock(min_rms_energy=1200)
        buf = _make_buf_mock(rms=1200.0)
        stt_mock = AsyncMock()
        stt_mock.transcribe = AsyncMock(return_value=None)

        orch = _make_orch(config, buf, stt_mock)
        await orch._on_audio_stream_stop()
        # ensure_future 태스크가 완료될 때까지 대기
        await asyncio.sleep(0.1)

        stt_mock.transcribe.assert_called_once()

    @pytest.mark.asyncio
    async def test_short_duration_skips_stt_regardless_of_rms(self):
        """duration<500ms는 RMS와 무관하게 STT 건너뜀"""
        config = _make_config_mock()
        buf = _make_buf_mock(rms=5000.0, duration_ms=100.0)
        stt_mock = AsyncMock()

        orch = _make_orch(config, buf, stt_mock)
        await orch._on_audio_stream_stop()
        # ensure_future 태스크가 완료될 때까지 대기
        await asyncio.sleep(0.1)

        stt_mock.transcribe.assert_not_called()


class TestBugC_ImmediateReset:
    """BUG-C: _remote_audio_streaming이 STT 호출 전에 즉시 False가 되어야 한다"""

    @pytest.mark.asyncio
    async def test_streaming_flag_reset_before_stt(self):
        """STT 호출 시점에 _remote_audio_streaming이 이미 False여야 한다"""
        config = _make_config_mock()
        buf = _make_buf_mock(rms=2500.0)
        streaming_at_stt = []

        orch = _make_orch(config, buf, None)

        async def patched_transcribe(*args, **kwargs):
            streaming_at_stt.append(orch._remote_audio_streaming)
            return "테스트"

        stt_mock = AsyncMock()
        stt_mock.transcribe = patched_transcribe
        orch._stt = stt_mock

        await orch._on_audio_stream_stop()
        # ensure_future 태스크가 완료될 때까지 대기
        await asyncio.sleep(0.1)

        # STT 호출 시점에 이미 False여야 함
        assert len(streaming_at_stt) == 1
        assert streaming_at_stt[0] is False, (
            f"STT 호출 시점 _remote_audio_streaming={streaming_at_stt[0]} "
            f"(False여야 함 — BUG-C 미수정)"
        )

    @pytest.mark.asyncio
    async def test_streaming_flag_false_immediately_on_return(self):
        """_on_audio_stream_stop 반환 직후 _remote_audio_streaming이 False여야 한다"""
        config = _make_config_mock()
        buf = _make_buf_mock(rms=320.0)  # 낮은 RMS — 즉시 리턴
        stt_mock = AsyncMock()

        orch = _make_orch(config, buf, stt_mock)
        assert orch._remote_audio_streaming is True

        await orch._on_audio_stream_stop()

        assert orch._remote_audio_streaming is False

    @pytest.mark.asyncio
    async def test_no_session_guard_works(self):
        """streaming=False 상태에서 호출 시 무시되어야 한다"""
        config = _make_config_mock()
        stt_mock = AsyncMock()

        orch = _make_orch(config, None, stt_mock)
        orch._remote_audio_streaming = False

        await orch._on_audio_stream_stop()  # 예외 없이 종료

        stt_mock.transcribe.assert_not_called()
