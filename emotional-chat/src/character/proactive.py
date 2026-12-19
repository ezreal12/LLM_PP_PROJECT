"""선제 대화 엔진 (ProactiveEngine)

일정 시간 침묵하면 캐릭터가 먼저 말을 건다.
타임아웃 + 랜덤 지연으로 자연스러운 타이밍을 구현한다.
"""
import asyncio
import logging
import random
import time
from typing import Callable, Coroutine

logger = logging.getLogger(__name__)

AsyncCallback = Callable[[], Coroutine]


class ProactiveEngine:
    """선제 대화 엔진

    Args:
        conv_config: {"silence_timeout_seconds": int,
                      "proactive_talk_min_delay": int,
                      "proactive_talk_max_delay": int}
        on_trigger: 트리거 시 호출할 async 콜백
    """

    def __init__(self, conv_config: dict, on_trigger: AsyncCallback) -> None:
        self._timeout = conv_config.get("silence_timeout_seconds", 60)
        self._min_delay = conv_config.get("proactive_talk_min_delay", 30)
        self._max_delay = conv_config.get("proactive_talk_max_delay", 120)
        self._on_trigger = on_trigger

        self._last_activity = time.time()
        self._enabled = False
        self._running = False
        self._task: asyncio.Task | None = None

        logger.info(
            "선제 대화 엔진 초기화 (timeout=%ds, delay=%d~%ds)",
            self._timeout, self._min_delay, self._max_delay,
        )

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = value
        logger.info("선제 대화: %s", "활성화" if value else "비활성화")

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def last_activity_time(self) -> float:
        return self._last_activity

    def record_activity(self) -> None:
        """활동 기록 (타이머 리셋)"""
        self._last_activity = time.time()

    def get_elapsed_seconds(self) -> float:
        """마지막 활동 이후 경과 시간 (초)"""
        return time.time() - self._last_activity

    def should_trigger(self) -> bool:
        """트리거 조건 판정"""
        if not self._enabled:
            return False
        return self.get_elapsed_seconds() >= self._timeout

    async def start(self) -> None:
        """모니터링 루프 시작"""
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._monitor_loop())
        logger.info("선제 대화 모니터링 시작")

    async def stop(self) -> None:
        """모니터링 루프 중지"""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("선제 대화 모니터링 중지")

    async def _monitor_loop(self) -> None:
        """침묵 모니터링 루프"""
        while self._running:
            try:
                await asyncio.sleep(1)
                if self.should_trigger():
                    # 랜덤 지연
                    delay = random.uniform(self._min_delay, self._max_delay)
                    remaining = delay - self.get_elapsed_seconds() + self._timeout
                    if remaining > 0:
                        await asyncio.sleep(remaining)

                    # 트리거 조건 재확인 (지연 중 활동 있었을 수 있음)
                    if self.should_trigger():
                        logger.info("선제 대화 트리거 (침묵 %.0f초)", self.get_elapsed_seconds())
                        await self._on_trigger()
                        self.record_activity()  # 선제 대화 후 타이머 리셋

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("선제 대화 모니터링 오류: %s", e)
                await asyncio.sleep(5)
