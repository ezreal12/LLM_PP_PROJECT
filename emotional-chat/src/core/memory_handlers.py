"""메모리 관리 핸들러 믹스인

ConversationOrchestrator에 기억/대화/프로필 관리 기능을 추가한다.
orchestrator.py의 600줄 제한을 지키기 위해 별도 파일로 분리.

사용법:
    class ConversationOrchestrator(MemoryHandlersMixin):
        ...
        # self._long_mem: LongTermMemory 인스턴스
        # self._conv_store: ConversationStore 인스턴스
        # self._short_mem: ShortTermMemory 인스턴스
        # self._user_profile: UserProfileManager 인스턴스
        # self._bt_server: BluetoothServer 인스턴스
"""
import logging

from src.bluetooth.protocol import MessageProtocol

logger = logging.getLogger(__name__)


class MemoryHandlersMixin:
    """메모리 관리 BT 핸들러 믹스인

    ConversationOrchestrator가 이 믹스인을 상속하여 아래 메서드를 사용한다:
        _on_memory_list_request()          — 기억 목록 조회
        _on_memory_delete_request()        — 기억 삭제
        _on_memory_clear_request()         — 장기 기억 전체 삭제
        _on_memory_stats_request()         — 기억 통계 조회
        _on_conversation_clear_request()   — 대화 기록 전체 삭제
        _on_profile_request()              — 사용자 프로필 조회
        _on_profile_fact_delete_request()  — 프로필 fact 삭제

    이 믹스인이 의존하는 속성 (orchestrator에 반드시 존재해야 함):
        self._long_mem: LongTermMemory
        self._conv_store: ConversationStore
        self._short_mem: ShortTermMemory
        self._user_profile: UserProfileManager
        self._bt_server: BluetoothServer
    """

    async def _on_memory_list_request(self, category: str, limit: int) -> None:
        """기억 목록 조회 요청 처리

        수신 메시지: {"type": "memory_list_request", "category": "...", "limit": N}
        응답 메시지: {"type": "memory_list_result", "memories": [...], "total": N, "has_more": bool}

        category가 지정되면 해당 카테고리만, 아니면 전체를 조회한다.
        embedding BLOB은 JSON 직렬화가 불가하므로 응답에서 제거한다.
        """
        logger.info("기억 목록 조회 요청: category=%s, limit=%d", category, limit)
        try:
            if category:
                memories = self._long_mem.get_by_category(category, limit=limit)
            else:
                memories = self._long_mem.get_all(limit=limit)

            # embedding BLOB 제거 (JSON 직렬화 불가)
            for m in memories:
                m.pop("embedding", None)

            stats = self._long_mem.get_stats()
            has_more = len(memories) < stats["total"]
            msg = MessageProtocol.make_memory_list_result(memories, stats["total"], has_more)
            await self._bt_server.send(msg)
            logger.info("기억 목록 조회 완료: %d건 (전체 %d건)", len(memories), stats["total"])
        except Exception as e:
            logger.error("기억 목록 조회 오류: %s", e, exc_info=True)
            await self._bt_server.send(
                MessageProtocol.make_error("MEMORY_LIST_ERROR", str(e))
            )

    async def _on_memory_delete_request(self, memory_id: int) -> None:
        """기억 삭제 요청 처리

        수신 메시지: {"type": "memory_delete_request", "memory_id": N}
        응답 메시지: {"type": "memory_delete_ack", "memory_id": N, "success": bool, "message": "..."}

        존재하지 않는 ID인 경우 success=False로 응답한다.
        """
        logger.info("기억 삭제 요청: memory_id=%s", memory_id)
        try:
            existing = self._long_mem.get_by_id(memory_id)
            if not existing:
                logger.warning("기억 삭제 실패: memory_id=%s 존재하지 않음", memory_id)
                await self._bt_server.send(
                    MessageProtocol.make_memory_delete_ack(
                        memory_id, False, "기억을 찾을 수 없습니다"
                    )
                )
                return

            self._long_mem.delete(memory_id)
            logger.info("기억 삭제 완료: id=%s", memory_id)
            await self._bt_server.send(
                MessageProtocol.make_memory_delete_ack(memory_id, True, "삭제 완료")
            )
        except Exception as e:
            logger.error("기억 삭제 오류 (memory_id=%s): %s", memory_id, e, exc_info=True)
            await self._bt_server.send(
                MessageProtocol.make_memory_delete_ack(memory_id, False, str(e))
            )

    async def _on_memory_clear_request(self) -> None:
        """장기 기억 전체 삭제 요청 처리

        수신 메시지: {"type": "memory_clear_request"}
        응답 메시지: {"type": "memory_clear_ack", "success": bool, "deleted_count": N}

        모든 장기 기억(memories, vec_memories, fts_memories)을 삭제한다.
        """
        logger.warning("장기 기억 전체 삭제 요청 수신")
        try:
            stats = self._long_mem.get_stats()
            count = stats["total"]
            self._long_mem.clear_all()
            logger.info("장기 기억 전체 삭제 완료: %d건", count)
            await self._bt_server.send(
                MessageProtocol.make_memory_clear_ack(True, count)
            )
        except Exception as e:
            logger.error("장기 기억 전체 삭제 오류: %s", e, exc_info=True)
            await self._bt_server.send(
                MessageProtocol.make_memory_clear_ack(False, 0)
            )

    async def _on_memory_stats_request(self) -> None:
        """기억 통계 요청 처리

        수신 메시지: {"type": "memory_stats_request"}
        응답 메시지: {"type": "memory_stats_result", "total": N, "by_category": {...}, "avg_importance": F}

        LongTermMemory.get_stats()의 결과를 그대로 전달한다.
        """
        logger.info("기억 통계 조회 요청 수신")
        try:
            stats = self._long_mem.get_stats()
            await self._bt_server.send(
                MessageProtocol.make_memory_stats_result(
                    stats["total"], stats["by_category"], stats["avg_importance"]
                )
            )
            logger.info("기억 통계 조회 완료: total=%d", stats["total"])
        except Exception as e:
            logger.error("기억 통계 조회 오류: %s", e, exc_info=True)
            await self._bt_server.send(
                MessageProtocol.make_error("MEMORY_STATS_ERROR", str(e))
            )

    async def _on_conversation_clear_request(self) -> None:
        """대화 기록 전체 삭제 요청 처리

        수신 메시지: {"type": "conversation_clear_request"}
        응답 메시지: {"type": "conversation_clear_ack", "success": bool, "deleted_count": N}

        ConversationStore(영구 저장소)와 ShortTermMemory(인메모리)를 모두 초기화한다.
        """
        logger.warning("대화 기록 전체 삭제 요청 수신")
        try:
            count = self._conv_store.clear_all()
            self._short_mem.clear()
            logger.info("대화 기록 전체 삭제 완료: %d건", count)
            await self._bt_server.send(
                MessageProtocol.make_conversation_clear_ack(True, count)
            )
        except Exception as e:
            logger.error("대화 기록 삭제 오류: %s", e, exc_info=True)
            await self._bt_server.send(
                MessageProtocol.make_conversation_clear_ack(False, 0)
            )

    async def _on_profile_request(self) -> None:
        """사용자 프로필 조회 요청 처리

        수신 메시지: {"type": "profile_request"}
        응답 메시지: {"type": "profile_result", "profile": {...}}

        UserProfileManager.get_profile()의 결과를 전달한다.
        """
        logger.info("프로필 조회 요청 수신")
        try:
            profile = self._user_profile.get_profile()
            await self._bt_server.send(
                MessageProtocol.make_profile_result(profile)
            )
            logger.info("프로필 조회 완료: nickname=%s", profile.get("nickname", ""))
        except Exception as e:
            logger.error("프로필 조회 오류: %s", e, exc_info=True)
            await self._bt_server.send(
                MessageProtocol.make_error("PROFILE_ERROR", str(e))
            )

    async def _on_profile_fact_delete_request(self, fact: str, category: str) -> None:
        """프로필 fact 삭제 요청 처리

        수신 메시지: {"type": "profile_fact_delete_request", "fact": "...", "category": "..."}
        응답 메시지: {"type": "profile_fact_delete_ack", "fact": "...", "success": bool, "message": "..."}

        UserProfileManager.remove_known_fact()으로 삭제를 시도한다.
        category는 "identity" 또는 "preference".
        """
        logger.info("프로필 fact 삭제 요청: fact='%s', category=%s", fact, category)
        try:
            success = self._user_profile.remove_known_fact(fact, category)
            msg_text = "삭제 완료" if success else "해당 사실을 찾을 수 없습니다"
            logger.info(
                "프로필 fact 삭제 %s: '%s' (%s)",
                "성공" if success else "실패",
                fact,
                category,
            )
            await self._bt_server.send(
                MessageProtocol.make_profile_fact_delete_ack(fact, success, msg_text)
            )
        except Exception as e:
            logger.error("프로필 fact 삭제 오류 (fact='%s', category=%s): %s", fact, category, e, exc_info=True)
            await self._bt_server.send(
                MessageProtocol.make_profile_fact_delete_ack(fact, False, str(e))
            )
