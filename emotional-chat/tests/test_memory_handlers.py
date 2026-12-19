"""MemoryHandlersMixin 단위 테스트

mock 기반으로 7개 핸들러의 동작을 검증한다.
- _on_memory_list_request
- _on_memory_delete_request
- _on_memory_clear_request
- _on_memory_stats_request
- _on_conversation_clear_request
- _on_profile_request
- _on_profile_fact_delete_request
"""
import sys
import types
from unittest.mock import MagicMock, AsyncMock

import pytest

# dbus_next가 설치되어 있지 않은 환경에서도 테스트가 가능하도록
# import chain (src.core.__init__ -> orchestrator -> bluetooth/* -> dbus_next) 우회
_dbus_submodules = ("dbus_next", "dbus_next.aio", "dbus_next.signature", "dbus_next.service")
for mod_name in _dbus_submodules:
    if mod_name not in sys.modules:
        stub = types.ModuleType(mod_name)
        sys.modules[mod_name] = stub
# dbus_next 속성 stub
sys.modules["dbus_next"].BusType = MagicMock()
sys.modules["dbus_next.aio"].MessageBus = MagicMock()
sys.modules["dbus_next.signature"].Variant = MagicMock()
sys.modules["dbus_next.service"].ServiceInterface = MagicMock()
sys.modules["dbus_next.service"].method = MagicMock(side_effect=lambda *a, **kw: lambda f: f)

from src.core.memory_handlers import MemoryHandlersMixin  # noqa: E402


class MockOrchestrator(MemoryHandlersMixin):
    """테스트용 오케스트레이터 (Mixin 테스트를 위해 필요 속성 제공)."""

    def __init__(self):
        self._long_mem = MagicMock()
        self._conv_store = MagicMock()
        self._short_mem = MagicMock()
        self._user_profile = MagicMock()
        self._bt_server = MagicMock()
        self._bt_server.send = AsyncMock()


@pytest.fixture
def orch():
    """MockOrchestrator 인스턴스 생성"""
    return MockOrchestrator()


# ──────────────────────────────────────────────
# _on_memory_list_request 테스트
# ──────────────────────────────────────────────

class TestMemoryListRequest:
    """기억 목록 조회 핸들러 테스트"""

    async def test_memory_list_request_all(self, orch):
        """category=None일 때 get_all() 호출, 응답에 memories/total/has_more 포함"""
        fake_memories = [
            {"id": 1, "category": "fact", "content": "고양이를 좋아함", "importance": 0.8},
            {"id": 2, "category": "event", "content": "어제 산책함", "importance": 0.5},
        ]
        orch._long_mem.get_all.return_value = fake_memories
        orch._long_mem.get_stats.return_value = {
            "total": 5,
            "by_category": {"fact": 3, "event": 2},
            "avg_importance": 0.65,
        }

        await orch._on_memory_list_request(category=None, limit=20)

        orch._long_mem.get_all.assert_called_once_with(limit=20)
        orch._long_mem.get_by_category.assert_not_called()

        # bt_server.send에 전달된 메시지 검증
        sent_msg = orch._bt_server.send.call_args[0][0]
        assert sent_msg["type"] == "memory_list_result"
        assert sent_msg["total"] == 5
        assert sent_msg["has_more"] is True  # 2 < 5
        assert len(sent_msg["memories"]) == 2

    async def test_memory_list_request_by_category(self, orch):
        """category="fact"일 때 get_by_category() 호출"""
        fake_memories = [
            {"id": 1, "category": "fact", "content": "커피를 좋아함", "importance": 0.9},
        ]
        orch._long_mem.get_by_category.return_value = fake_memories
        orch._long_mem.get_stats.return_value = {
            "total": 3,
            "by_category": {"fact": 3},
            "avg_importance": 0.7,
        }

        await orch._on_memory_list_request(category="fact", limit=10)

        orch._long_mem.get_by_category.assert_called_once_with("fact", limit=10)
        orch._long_mem.get_all.assert_not_called()

        sent_msg = orch._bt_server.send.call_args[0][0]
        assert sent_msg["type"] == "memory_list_result"
        assert len(sent_msg["memories"]) == 1

    async def test_memory_list_removes_embedding(self, orch):
        """응답에서 embedding 필드가 제거되었는지 확인"""
        fake_memories = [
            {
                "id": 1,
                "category": "fact",
                "content": "테스트",
                "importance": 0.5,
                "embedding": b"\x00\x01\x02\x03",
            },
            {
                "id": 2,
                "category": "event",
                "content": "이벤트",
                "importance": 0.6,
                "embedding": b"\x04\x05\x06\x07",
            },
        ]
        orch._long_mem.get_all.return_value = fake_memories
        orch._long_mem.get_stats.return_value = {
            "total": 2,
            "by_category": {"fact": 1, "event": 1},
            "avg_importance": 0.55,
        }

        await orch._on_memory_list_request(category=None, limit=50)

        sent_msg = orch._bt_server.send.call_args[0][0]
        for mem in sent_msg["memories"]:
            assert "embedding" not in mem


# ──────────────────────────────────────────────
# _on_memory_delete_request 테스트
# ──────────────────────────────────────────────

class TestMemoryDeleteRequest:
    """기억 삭제 핸들러 테스트"""

    async def test_memory_delete_success(self, orch):
        """존재하는 기억 삭제 시 success=True"""
        orch._long_mem.get_by_id.return_value = {
            "id": 42,
            "category": "fact",
            "content": "삭제할 기억",
            "importance": 0.5,
        }

        await orch._on_memory_delete_request(memory_id=42)

        orch._long_mem.get_by_id.assert_called_once_with(42)
        orch._long_mem.delete.assert_called_once_with(42)

        sent_msg = orch._bt_server.send.call_args[0][0]
        assert sent_msg["type"] == "memory_delete_ack"
        assert sent_msg["memory_id"] == 42
        assert sent_msg["success"] is True
        assert sent_msg["message"] == "삭제 완료"

    async def test_memory_delete_not_found(self, orch):
        """존재하지 않는 기억 삭제 시 success=False"""
        orch._long_mem.get_by_id.return_value = None

        await orch._on_memory_delete_request(memory_id=999)

        orch._long_mem.get_by_id.assert_called_once_with(999)
        orch._long_mem.delete.assert_not_called()

        sent_msg = orch._bt_server.send.call_args[0][0]
        assert sent_msg["type"] == "memory_delete_ack"
        assert sent_msg["memory_id"] == 999
        assert sent_msg["success"] is False
        assert "찾을 수 없습니다" in sent_msg["message"]


# ──────────────────────────────────────────────
# _on_memory_clear_request 테스트
# ──────────────────────────────────────────────

class TestMemoryClearRequest:
    """장기 기억 전체 삭제 핸들러 테스트"""

    async def test_memory_clear(self, orch):
        """전체 삭제 시 clear_all() 호출 + 삭제 개수 반환"""
        orch._long_mem.get_stats.return_value = {
            "total": 15,
            "by_category": {"fact": 10, "event": 5},
            "avg_importance": 0.6,
        }

        await orch._on_memory_clear_request()

        orch._long_mem.clear_all.assert_called_once()

        sent_msg = orch._bt_server.send.call_args[0][0]
        assert sent_msg["type"] == "memory_clear_ack"
        assert sent_msg["success"] is True
        assert sent_msg["deleted_count"] == 15


# ──────────────────────────────────────────────
# _on_memory_stats_request 테스트
# ──────────────────────────────────────────────

class TestMemoryStatsRequest:
    """기억 통계 핸들러 테스트"""

    async def test_memory_stats(self, orch):
        """통계 요청 시 total/by_category/avg_importance 반환"""
        orch._long_mem.get_stats.return_value = {
            "total": 25,
            "by_category": {"fact": 12, "preference": 8, "event": 5},
            "avg_importance": 0.712,
        }

        await orch._on_memory_stats_request()

        orch._long_mem.get_stats.assert_called_once()

        sent_msg = orch._bt_server.send.call_args[0][0]
        assert sent_msg["type"] == "memory_stats_result"
        assert sent_msg["total"] == 25
        assert sent_msg["by_category"] == {"fact": 12, "preference": 8, "event": 5}
        assert sent_msg["avg_importance"] == 0.712


# ──────────────────────────────────────────────
# _on_conversation_clear_request 테스트
# ──────────────────────────────────────────────

class TestConversationClearRequest:
    """대화 기록 전체 삭제 핸들러 테스트"""

    async def test_conversation_clear(self, orch):
        """대화 삭제 시 conv_store.clear_all() + short_mem.clear() 호출"""
        orch._conv_store.clear_all.return_value = 8

        await orch._on_conversation_clear_request()

        orch._conv_store.clear_all.assert_called_once()
        orch._short_mem.clear.assert_called_once()

        sent_msg = orch._bt_server.send.call_args[0][0]
        assert sent_msg["type"] == "conversation_clear_ack"
        assert sent_msg["success"] is True
        assert sent_msg["deleted_count"] == 8


# ──────────────────────────────────────────────
# _on_profile_request 테스트
# ──────────────────────────────────────────────

class TestProfileRequest:
    """사용자 프로필 조회 핸들러 테스트"""

    async def test_profile_request(self, orch):
        """프로필 조회 시 get_profile() 호출"""
        fake_profile = {
            "nickname": "홍길동",
            "identity": ["남성", "30대"],
            "preference": ["커피를 좋아함"],
        }
        orch._user_profile.get_profile.return_value = fake_profile

        await orch._on_profile_request()

        orch._user_profile.get_profile.assert_called_once()

        sent_msg = orch._bt_server.send.call_args[0][0]
        assert sent_msg["type"] == "profile_result"
        assert sent_msg["profile"] == fake_profile
        assert sent_msg["profile"]["nickname"] == "홍길동"


# ──────────────────────────────────────────────
# _on_profile_fact_delete_request 테스트
# ──────────────────────────────────────────────

class TestProfileFactDeleteRequest:
    """프로필 fact 삭제 핸들러 테스트"""

    async def test_profile_fact_delete_success(self, orch):
        """fact 삭제 성공"""
        orch._user_profile.remove_known_fact.return_value = True

        await orch._on_profile_fact_delete_request(
            fact="커피를 좋아함", category="preference"
        )

        orch._user_profile.remove_known_fact.assert_called_once_with(
            "커피를 좋아함", "preference"
        )

        sent_msg = orch._bt_server.send.call_args[0][0]
        assert sent_msg["type"] == "profile_fact_delete_ack"
        assert sent_msg["fact"] == "커피를 좋아함"
        assert sent_msg["success"] is True
        assert sent_msg["message"] == "삭제 완료"

    async def test_profile_fact_delete_not_found(self, orch):
        """존재하지 않는 fact 삭제 시 실패"""
        orch._user_profile.remove_known_fact.return_value = False

        await orch._on_profile_fact_delete_request(
            fact="존재하지 않는 사실", category="identity"
        )

        orch._user_profile.remove_known_fact.assert_called_once_with(
            "존재하지 않는 사실", "identity"
        )

        sent_msg = orch._bt_server.send.call_args[0][0]
        assert sent_msg["type"] == "profile_fact_delete_ack"
        assert sent_msg["fact"] == "존재하지 않는 사실"
        assert sent_msg["success"] is False
        assert "찾을 수 없습니다" in sent_msg["message"]
