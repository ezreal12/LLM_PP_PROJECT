"""ConversationStore 단위 테스트

SQLite 기반 영구 대화 저장소의 핵심 기능을 검증한다.
TDD 방식: 테스트 먼저 작성 → 실패 확인 → 구현 → 통과
"""
import os
import tempfile
import time

import pytest

from src.memory.conversation_store import ConversationStore


@pytest.fixture
def store(tmp_path):
    """임시 디렉토리에 ConversationStore 생성 후 종료 시 close"""
    db_path = str(tmp_path / "test_conv.db")
    s = ConversationStore(db_path)
    yield s
    s.close()


class TestAddAndGetRecent:
    """add() 후 get_recent()로 조회"""

    def test_add_and_get_recent(self, store: ConversationStore):
        store.add(role="user", source="text", text="안녕하세요")
        store.add(role="assistant", source="llm", text="반갑습니다")

        entries = store.get_recent(limit=50)
        assert len(entries) == 2
        assert entries[0]["role"] == "user"
        assert entries[0]["source"] == "text"
        assert entries[0]["text"] == "안녕하세요"
        assert entries[1]["role"] == "assistant"
        assert entries[1]["source"] == "llm"
        assert entries[1]["text"] == "반갑습니다"

    def test_add_generates_monotonic_id(self, store: ConversationStore):
        e1 = store.add(role="user", source="text", text="첫 번째")
        e2 = store.add(role="user", source="text", text="두 번째")
        e3 = store.add(role="assistant", source="llm", text="세 번째")

        assert e1["id"] == "msg_1"
        assert e2["id"] == "msg_2"
        assert e3["id"] == "msg_3"

    def test_add_includes_timestamp(self, store: ConversationStore):
        before_ms = int(time.time() * 1000)
        entry = store.add(role="user", source="text", text="타임스탬프 테스트")
        after_ms = int(time.time() * 1000)

        assert "timestamp" in entry
        assert isinstance(entry["timestamp"], int)
        assert before_ms <= entry["timestamp"] <= after_ms

    def test_add_returns_complete_dict(self, store: ConversationStore):
        entry = store.add(role="user", source="voice", text="음성 입력", emotion="happy")

        assert entry["id"] == "msg_1"
        assert entry["role"] == "user"
        assert entry["source"] == "voice"
        assert entry["text"] == "음성 입력"
        assert entry["emotion"] == "happy"
        assert isinstance(entry["timestamp"], int)

    def test_add_emotion_default_none(self, store: ConversationStore):
        entry = store.add(role="user", source="text", text="감정 없음")
        assert entry["emotion"] is None


class TestGetRecentLimit:
    """get_recent의 limit 동작"""

    def test_get_recent_limit(self, store: ConversationStore):
        for i in range(10):
            store.add(role="user", source="text", text=f"메시지 {i}")

        entries = store.get_recent(limit=3)
        assert len(entries) == 3
        # 최신 3개가 시간순 (오래된→최신)
        assert entries[0]["text"] == "메시지 7"
        assert entries[1]["text"] == "메시지 8"
        assert entries[2]["text"] == "메시지 9"

    def test_get_recent_limit_exceeds_total(self, store: ConversationStore):
        store.add(role="user", source="text", text="유일한 메시지")

        entries = store.get_recent(limit=100)
        assert len(entries) == 1


class TestGetBefore:
    """get_before 페이지네이션"""

    def test_get_before(self, store: ConversationStore):
        for i in range(10):
            store.add(role="user", source="text", text=f"메시지 {i}")

        # msg_8 이전 3개: msg_5, msg_6, msg_7
        entries = store.get_before(before_id="msg_8", limit=3)
        assert len(entries) == 3
        assert entries[0]["id"] == "msg_5"
        assert entries[1]["id"] == "msg_6"
        assert entries[2]["id"] == "msg_7"

    def test_get_before_none_returns_recent(self, store: ConversationStore):
        for i in range(5):
            store.add(role="user", source="text", text=f"메시지 {i}")

        entries_before_none = store.get_before(before_id=None, limit=3)
        entries_recent = store.get_recent(limit=3)

        assert entries_before_none == entries_recent

    def test_get_before_first_messages(self, store: ConversationStore):
        for i in range(5):
            store.add(role="user", source="text", text=f"메시지 {i}")

        # msg_2 이전 → msg_1만 존재
        entries = store.get_before(before_id="msg_2", limit=50)
        assert len(entries) == 1
        assert entries[0]["id"] == "msg_1"


class TestCount:
    """count() 총 메시지 수"""

    def test_count(self, store: ConversationStore):
        assert store.count() == 0

        store.add(role="user", source="text", text="하나")
        assert store.count() == 1

        store.add(role="assistant", source="llm", text="둘")
        assert store.count() == 2

        store.add(role="user", source="voice", text="셋")
        assert store.count() == 3


class TestHasMore:
    """has_more() 더 있는지 판단"""

    def test_has_more(self, store: ConversationStore):
        store.add(role="user", source="text", text="첫 번째")
        store.add(role="user", source="text", text="두 번째")
        store.add(role="user", source="text", text="세 번째")

        # msg_1 이전에는 없음
        assert store.has_more("msg_1") is False

        # msg_2 이전에 msg_1이 있음
        assert store.has_more("msg_2") is True

        # msg_3 이전에 msg_1, msg_2가 있음
        assert store.has_more("msg_3") is True


class TestEmpty:
    """빈 저장소 동작"""

    def test_get_recent_empty(self, store: ConversationStore):
        entries = store.get_recent(limit=50)
        assert entries == []

    def test_count_empty(self, store: ConversationStore):
        assert store.count() == 0

    def test_has_more_empty_with_nonexistent_id(self, store: ConversationStore):
        assert store.has_more("msg_999") is False


class TestDelete:
    """delete() 개별 엔트리 삭제"""

    def test_delete_entry(self, store: ConversationStore):
        """추가 후 삭제하면 조회되지 않는다."""
        e1 = store.add(role="user", source="text", text="삭제 대상")
        store.add(role="assistant", source="llm", text="남을 메시지")

        assert store.count() == 2

        result = store.delete(e1["id"])
        assert result is True
        assert store.count() == 1

        entries = store.get_recent(limit=50)
        assert len(entries) == 1
        assert entries[0]["text"] == "남을 메시지"

    def test_delete_nonexistent(self, store: ConversationStore):
        """존재하지 않는 ID 삭제 시 False를 반환한다."""
        store.add(role="user", source="text", text="존재하는 메시지")

        assert store.delete("msg_999") is False
        assert store.count() == 1

    def test_delete_invalid_id_format(self, store: ConversationStore):
        """잘못된 형식의 ID 삭제 시 False를 반환한다."""
        store.add(role="user", source="text", text="메시지")

        assert store.delete("invalid_id") is False
        assert store.delete("") is False
        assert store.count() == 1


class TestClearAll:
    """clear_all() 전체 삭제"""

    def test_clear_all(self, store: ConversationStore):
        """여러 개 추가 후 전체 삭제하면 0개가 된다."""
        store.add(role="user", source="text", text="첫 번째")
        store.add(role="assistant", source="llm", text="두 번째")
        store.add(role="user", source="voice", text="세 번째")

        assert store.count() == 3

        deleted = store.clear_all()
        assert deleted == 3
        assert store.count() == 0
        assert store.get_recent(limit=50) == []

    def test_clear_all_empty(self, store: ConversationStore):
        """빈 저장소에서 clear_all은 0을 반환한다."""
        deleted = store.clear_all()
        assert deleted == 0
        assert store.count() == 0

    def test_clear_all_then_add(self, store: ConversationStore):
        """전체 삭제 후 다시 추가할 수 있다."""
        store.add(role="user", source="text", text="삭제될 메시지")
        store.clear_all()

        new_entry = store.add(role="user", source="text", text="새 메시지")
        assert store.count() == 1
        entries = store.get_recent(limit=50)
        assert len(entries) == 1
        assert entries[0]["text"] == "새 메시지"


class TestVoiceAndProactiveSource:
    """다양한 source 타입 (voice, proactive 등)"""

    def test_voice_and_proactive_source(self, store: ConversationStore):
        store.add(role="user", source="voice", text="음성 메시지", emotion="neutral")
        store.add(role="assistant", source="proactive", text="선제적 메시지")
        store.add(role="user", source="text", text="텍스트 메시지", emotion="happy")

        entries = store.get_recent(limit=50)
        assert len(entries) == 3

        assert entries[0]["source"] == "voice"
        assert entries[0]["emotion"] == "neutral"

        assert entries[1]["source"] == "proactive"
        assert entries[1]["emotion"] is None

        assert entries[2]["source"] == "text"
        assert entries[2]["emotion"] == "happy"
