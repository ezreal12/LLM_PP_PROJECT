"""비용 추적 핸들러 믹스인

ConversationOrchestrator에 비용 통계 BT 핸들러를 추가한다.
orchestrator.py의 600줄 제한을 지키기 위해 별도 파일로 분리.

선행 조건:
    - 클래스가 self._bt_server (BluetoothServer)를 가지고 있어야 함
    - self._cost_tracker는 Wave 3 A4에서 주입됨
      미주입 상태(None)에서도 안전하게 동작해야 함

사용법:
    class ConversationOrchestrator(..., CostHandlersMixin):
        ...
"""
import logging

from src.bluetooth.protocol import (
    make_cost_clear_ack,
    make_cost_history_response,
    make_cost_summary_response,
)

logger = logging.getLogger(__name__)


class CostHandlersMixin:
    """ConversationOrchestrator에 mixin으로 결합되는 비용 통계 BT 핸들러.

    선행 조건: 클래스가 self._bt_server (BluetoothServer)를 가지고 있어야 함.
    self._cost_tracker는 Wave 3 A4에서 주입. 미주입 시 안전한 에러 응답 반환.

    핸들러 메서드:
        _on_cost_summary_request()  — 비용 요약 조회 → cost_summary_response
        _on_cost_history_request()  — 비용 이력 페이지 조회 → cost_history_response
        _on_cost_clear_request()    — 비용 이력 전체 삭제 → cost_clear_ack
    """

    async def _on_cost_summary_request(self) -> None:
        """비용 요약 요청 처리

        수신: {"type": "cost_summary_request"}
        응답: {"type": "cost_summary_response", ...summary fields...}

        CostTracker 미주입 시: 무응답 + 경고 로그 (Wave 3 A4 주입 전 안전 가드)
        """
        tracker = getattr(self, "_cost_tracker", None)
        if tracker is None:
            logger.warning(
                "CostTracker 미주입 상태 — cost_summary_request 무시"
            )
            return
        try:
            summary = await tracker.get_summary()
            msg = make_cost_summary_response(summary)
            await self._bt_server.send(msg)
            logger.info("비용 요약 응답 전송 완료")
        except Exception as e:
            logger.error("비용 요약 조회 오류: %s", e, exc_info=True)

    async def _on_cost_history_request(self, page: int = 1, page_size: int = 50) -> None:
        """비용 이력 페이지 요청 처리

        수신: {"type": "cost_history_request", "page": N, "page_size": M}
        응답: {"type": "cost_history_response", "items": [...], "page": N, ...}

        CostTracker 미주입 시: 무응답 + 경고 로그
        """
        tracker = getattr(self, "_cost_tracker", None)
        if tracker is None:
            logger.warning(
                "CostTracker 미주입 상태 — cost_history_request 무시 (page=%s)",
                page,
            )
            return
        try:
            page_data = await tracker.get_history(page=page, page_size=page_size)
            msg = make_cost_history_response(page_data)
            await self._bt_server.send(msg)
            logger.info(
                "비용 이력 응답 전송 완료 (page=%d, page_size=%d)",
                page,
                page_size,
            )
        except Exception as e:
            logger.error(
                "비용 이력 조회 오류 (page=%s): %s", page, e, exc_info=True
            )

    async def _on_cost_clear_request(self) -> None:
        """비용 이력 전체 삭제 요청 처리

        수신: {"type": "cost_clear_request"}
        응답: {"type": "cost_clear_ack", "success": bool, "deleted_count": N}

        CostTracker 미주입 시: success=False, deleted_count=0 으로 ack 전송
        """
        tracker = getattr(self, "_cost_tracker", None)
        if tracker is None:
            logger.warning(
                "CostTracker 미주입 상태 — cost_clear_request 실패 ack 전송"
            )
            await self._bt_server.send(
                make_cost_clear_ack(success=False, deleted_count=0)
            )
            return
        try:
            deleted = await tracker.clear_all()
            try:
                deleted_int = int(deleted)
            except (TypeError, ValueError):
                deleted_int = 0
            await self._bt_server.send(
                make_cost_clear_ack(success=True, deleted_count=deleted_int)
            )
            logger.warning("비용 이력 전체 삭제 완료: %d건", deleted_int)
        except Exception as e:
            logger.error("비용 이력 삭제 오류: %s", e, exc_info=True)
            await self._bt_server.send(
                make_cost_clear_ack(success=False, deleted_count=0)
            )
