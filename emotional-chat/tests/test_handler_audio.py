# tests/test_handler_audio.py
"""오디오 스트리밍 핸들러 테스트"""
import base64
import pytest
from src.bluetooth.handler import MessageHandler


class TestAudioStreamHandlers:
    @pytest.fixture
    def captured_calls(self):
        return {"calls": []}

    @pytest.fixture
    def handler(self, captured_calls):
        calls = captured_calls["calls"]

        async def on_audio_stream_start(sample_rate, channels, encoding):
            calls.append(("start", sample_rate, channels, encoding))

        async def on_audio_chunk(data, seq):
            calls.append(("chunk", data, seq))

        async def on_audio_stream_stop():
            calls.append(("stop",))

        # 필수 콜백에 더미 제공
        async def noop(*a, **kw): pass

        return MessageHandler(
            on_setting=noop, on_mic_control=noop, on_chat=noop,
            on_wifi_config=noop, on_status_request=noop,
            on_settings_request=noop,
            on_audio_stream_start=on_audio_stream_start,
            on_audio_chunk=on_audio_chunk,
            on_audio_stream_stop=on_audio_stream_stop,
        )

    @pytest.mark.asyncio
    async def test_handle_audio_stream_start(self, handler, captured_calls):
        msg = {
            "type": "audio_stream_start",
            "sample_rate": 16000,
            "channels": 1,
            "encoding": "pcm_16bit",
        }
        await handler.handle(msg)
        assert captured_calls["calls"] == [("start", 16000, 1, "pcm_16bit")]

    @pytest.mark.asyncio
    async def test_handle_audio_chunk(self, handler, captured_calls):
        pcm = b"\x00\x01" * 160
        b64 = base64.b64encode(pcm).decode("ascii")
        msg = {"type": "audio_chunk", "data": b64, "seq": 5}
        await handler.handle(msg)
        assert captured_calls["calls"] == [("chunk", b64, 5)]

    @pytest.mark.asyncio
    async def test_handle_audio_stream_stop(self, handler, captured_calls):
        msg = {"type": "audio_stream_stop"}
        await handler.handle(msg)
        assert captured_calls["calls"] == [("stop",)]

    @pytest.mark.asyncio
    async def test_handler_without_audio_callbacks(self):
        """오디오 콜백 미등록 시 경고만 출력"""
        async def noop(*a, **kw): pass
        handler = MessageHandler(
            on_setting=noop, on_mic_control=noop, on_chat=noop,
            on_wifi_config=noop, on_status_request=noop,
            on_settings_request=noop,
        )
        # 에러 없이 처리됨
        await handler.handle({"type": "audio_stream_start", "sample_rate": 16000, "channels": 1, "encoding": "pcm_16bit"})
        await handler.handle({"type": "audio_chunk", "data": "AAAA", "seq": 0})
        await handler.handle({"type": "audio_stream_stop"})
