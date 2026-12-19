"""단기 기억 (대화 히스토리 관리)

현재 대화 세션의 메시지 히스토리를 관리한다.
컨텍스트 윈도우 크기를 초과하면 오래된 메시지를 제거한다.
"""
import logging
from collections import deque
from typing import Optional

logger = logging.getLogger(__name__)


class ShortTermMemory:
    """대화 히스토리 관리

    Args:
        conv_config: {"context_window_size": int}
    """

    def __init__(self, conv_config: dict) -> None:
        self._window_size = conv_config.get("context_window_size", 20)
        self._history: deque[dict] = deque(maxlen=self._window_size)
        self._turn_count = 0
        logger.info("[memory-short] init 완료 window_size=%d", self._window_size)

    @property
    def turn_count(self) -> int:
        return self._turn_count

    def add_user_message(self, content: str, source: str = "text") -> None:
        """사용자 메시지 추가

        Args:
            content: 메시지 내용
            source: 메시지 출처 ("text" | "voice" | "proactive")
        """
        self._history.append({"role": "user", "content": content, "source": source})
        logger.debug(
            "[memory-short] add user 완료 source=%s size=%d preview=%r",
            source, len(self._history), content[:30],
        )

    def add_assistant_message(self, content: str) -> None:
        """어시스턴트 메시지 추가 + 턴 카운트 증가"""
        self._history.append({"role": "assistant", "content": content})
        self._turn_count += 1
        logger.debug(
            "[memory-short] add assistant 완료 turn=%d size=%d preview=%r",
            self._turn_count, len(self._history), content[:30],
        )

    def get_history(self) -> list[dict]:
        """전체 히스토리 반환"""
        return list(self._history)

    def get_recent(self, n: int) -> list[dict]:
        """최근 N개 메시지 반환"""
        history = list(self._history)
        return history[-n:] if n < len(history) else history

    def clear(self) -> None:
        """히스토리 초기화"""
        prev_size = len(self._history)
        prev_turn = self._turn_count
        self._history.clear()
        self._turn_count = 0
        logger.info(
            "[memory-short] clear 완료 cleared_size=%d cleared_turn=%d",
            prev_size, prev_turn,
        )

    def get_overflow_messages(self) -> list[dict]:
        """deque 용량 90% 이상일 때 가장 오래된 메시지 5개 반환 (이관용)"""
        if len(self._history) >= self._window_size * 0.9:
            return list(self._history)[:5]  # 가장 오래된 5개
        return []

    def remove_oldest(self, count: int) -> None:
        """가장 오래된 메시지 N개 제거"""
        actual = min(count, len(self._history))
        for _ in range(actual):
            self._history.popleft()
        if actual > 0:
            logger.debug(
                "[memory-short] flush oldest 완료 removed=%d remaining=%d",
                actual, len(self._history),
            )

    def get_last_user_message(self) -> Optional[str]:
        """마지막 사용자 메시지 반환"""
        for msg in reversed(self._history):
            if msg["role"] == "user":
                return msg["content"]
        return None
