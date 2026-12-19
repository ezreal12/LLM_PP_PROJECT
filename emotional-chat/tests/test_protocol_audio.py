# tests/test_protocol_audio.py
"""오디오 스트리밍 프로토콜 메시지 테스트"""
import pytest
from src.bluetooth.protocol import MessageType, MessageProtocol


class TestAudioMessageTypes:
    """오디오 스트리밍 메시지 타입 상수 확인"""

    def test_audio_stream_start_constant(self):
        assert MessageType.AUDIO_STREAM_START == "audio_stream_start"

    def test_audio_chunk_constant(self):
        assert MessageType.AUDIO_CHUNK == "audio_chunk"

    def test_audio_stream_stop_constant(self):
        assert MessageType.AUDIO_STREAM_STOP == "audio_stream_stop"

    def test_audio_stream_ack_constant(self):
        assert MessageType.AUDIO_STREAM_ACK == "audio_stream_ack"


class TestAudioMessageProtocol:
    """오디오 스트리밍 편의 메서드 테스트"""

    def test_make_audio_stream_ack_accepted(self):
        msg = MessageProtocol.make_audio_stream_ack(True)
        assert msg == {"type": "audio_stream_ack", "accepted": True}

    def test_make_audio_stream_ack_rejected(self):
        msg = MessageProtocol.make_audio_stream_ack(False, "이미 스트리밍 중")
        assert msg == {
            "type": "audio_stream_ack",
            "accepted": False,
            "reason": "이미 스트리밍 중",
        }

    def test_audio_chunk_within_size_limit(self):
        """Base64 인코딩된 오디오 청크가 32KB 이내인지 확인"""
        import base64
        # 100ms @ 16kHz/16bit/mono = 3200 bytes PCM
        pcm_data = b"\x00" * 3200
        b64_data = base64.b64encode(pcm_data).decode("ascii")
        msg = {"type": "audio_chunk", "data": b64_data, "seq": 0}
        proto = MessageProtocol()
        encoded = proto.encode(msg)
        assert len(encoded) < 32768
