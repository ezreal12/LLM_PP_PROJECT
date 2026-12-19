"""MessageProtocol 통합 메시지 타입 테스트

신규 메시지 타입(conversation_entry, pipeline_status, conversation_history)과
레거시 메시지 타입(chat_response, voice_transcript) 제거를 검증한다.
"""
import pytest

from src.bluetooth.protocol import MessageProtocol, MessageType


class TestMessageTypeConstants:
    """신규 상수 존재 + 레거시 제거 확인"""

    def test_conversation_entry_constant_exists(self):
        assert MessageType.CONVERSATION_ENTRY == "conversation_entry"

    def test_pipeline_status_constant_exists(self):
        assert MessageType.PIPELINE_STATUS == "pipeline_status"

    def test_conversation_history_constant_exists(self):
        assert MessageType.CONVERSATION_HISTORY == "conversation_history"

    def test_conversation_history_request_constant_exists(self):
        assert MessageType.CONVERSATION_HISTORY_REQUEST == "conversation_history_request"

    def test_chat_response_removed(self):
        assert not hasattr(MessageType, "CHAT_RESPONSE")

    def test_voice_transcript_removed(self):
        assert not hasattr(MessageType, "VOICE_TRANSCRIPT")

    def test_existing_constants_preserved(self):
        """기존 상수들이 그대로 유지되는지 확인"""
        assert MessageType.SETTING == "setting"
        assert MessageType.MIC_CONTROL == "mic_control"
        assert MessageType.CHAT == "chat"
        assert MessageType.STATUS == "status"
        assert MessageType.ERROR == "error"
        assert MessageType.PING == "ping"
        assert MessageType.PONG == "pong"


class TestConversationEntryMessage:
    """make_conversation_entry user/assistant 테스트"""

    def test_user_entry(self):
        entry = {
            "id": "msg-001",
            "role": "user",
            "source": "text",
            "text": "안녕하세요",
            "emotion": None,
            "timestamp": "2026-03-17T10:00:00Z",
        }
        result = MessageProtocol.make_conversation_entry(entry)

        assert result["type"] == "conversation_entry"
        assert result["id"] == "msg-001"
        assert result["role"] == "user"
        assert result["source"] == "text"
        assert result["text"] == "안녕하세요"
        assert result["emotion"] is None
        assert result["timestamp"] == "2026-03-17T10:00:00Z"

    def test_assistant_entry_with_emotion(self):
        entry = {
            "id": "msg-002",
            "role": "assistant",
            "source": "llm",
            "text": "반갑습니다!",
            "emotion": "happy",
            "timestamp": "2026-03-17T10:00:01Z",
        }
        result = MessageProtocol.make_conversation_entry(entry)

        assert result["type"] == "conversation_entry"
        assert result["id"] == "msg-002"
        assert result["role"] == "assistant"
        assert result["source"] == "llm"
        assert result["text"] == "반갑습니다!"
        assert result["emotion"] == "happy"
        assert result["timestamp"] == "2026-03-17T10:00:01Z"

    def test_voice_source_entry(self):
        entry = {
            "id": "msg-003",
            "role": "user",
            "source": "voice",
            "text": "음성 입력 테스트",
            "emotion": None,
            "timestamp": "2026-03-17T10:00:02Z",
        }
        result = MessageProtocol.make_conversation_entry(entry)

        assert result["source"] == "voice"
        assert result["role"] == "user"

    def test_emotion_field_optional(self):
        """emotion 키가 없는 entry에서 emotion은 None"""
        entry = {
            "id": "msg-004",
            "role": "user",
            "source": "text",
            "text": "감정 없음",
            "timestamp": "2026-03-17T10:00:03Z",
        }
        result = MessageProtocol.make_conversation_entry(entry)

        assert result["emotion"] is None

    def test_result_has_exactly_seven_keys(self):
        entry = {
            "id": "msg-005",
            "role": "user",
            "source": "text",
            "text": "키 수 확인",
            "emotion": "neutral",
            "timestamp": "2026-03-17T10:00:04Z",
        }
        result = MessageProtocol.make_conversation_entry(entry)

        assert len(result) == 7
        expected_keys = {"type", "id", "role", "source", "text", "emotion", "timestamp"}
        assert set(result.keys()) == expected_keys


class TestPipelineStatusMessage:
    """make_pipeline_status + 모든 phase 테스트"""

    @pytest.mark.parametrize(
        "phase",
        [
            "stt_start",
            "stt_done",
            "llm_start",
            "llm_done",
            "tts_start",
            "tts_done",
            "idle",
            "error",
        ],
    )
    def test_all_phases(self, phase: str):
        result = MessageProtocol.make_pipeline_status(phase, f"{phase} 메시지")

        assert result["type"] == "pipeline_status"
        assert result["phase"] == phase
        assert result["message"] == f"{phase} 메시지"

    def test_result_has_exactly_three_keys(self):
        result = MessageProtocol.make_pipeline_status("idle", "대기 중")

        assert len(result) == 3
        assert set(result.keys()) == {"type", "phase", "message"}

    def test_korean_message(self):
        result = MessageProtocol.make_pipeline_status("stt_start", "음성 인식 시작")

        assert result["message"] == "음성 인식 시작"

    def test_empty_message(self):
        result = MessageProtocol.make_pipeline_status("idle", "")

        assert result["message"] == ""


class TestConversationHistoryMessage:
    """make_conversation_history 테스트"""

    def test_with_entries(self):
        entries = [
            {"id": "msg-001", "role": "user", "source": "text", "text": "안녕", "emotion": None, "timestamp": "2026-03-17T10:00:00Z"},
            {"id": "msg-002", "role": "assistant", "source": "llm", "text": "반가워요", "emotion": "happy", "timestamp": "2026-03-17T10:00:01Z"},
        ]
        result = MessageProtocol.make_conversation_history(entries, total=10, has_more=True)

        assert result["type"] == "conversation_history"
        assert result["entries"] == entries
        assert result["total"] == 10
        assert result["has_more"] is True

    def test_empty_entries(self):
        result = MessageProtocol.make_conversation_history(entries=[], total=0, has_more=False)

        assert result["type"] == "conversation_history"
        assert result["entries"] == []
        assert result["total"] == 0
        assert result["has_more"] is False

    def test_no_more_entries(self):
        entries = [
            {"id": "msg-001", "role": "user", "source": "text", "text": "마지막", "emotion": None, "timestamp": "2026-03-17T10:00:00Z"},
        ]
        result = MessageProtocol.make_conversation_history(entries, total=1, has_more=False)

        assert result["has_more"] is False
        assert result["total"] == 1

    def test_result_has_exactly_four_keys(self):
        result = MessageProtocol.make_conversation_history([], total=0, has_more=False)

        assert len(result) == 4
        assert set(result.keys()) == {"type", "entries", "total", "has_more"}


class TestLegacyMethodsRemoved:
    """레거시 메서드 제거 확인"""

    def test_make_chat_response_removed(self):
        assert not hasattr(MessageProtocol, "make_chat_response")

    def test_make_voice_transcript_removed(self):
        assert not hasattr(MessageProtocol, "make_voice_transcript")
