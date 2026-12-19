"""서킷 브레이커 — LLM API 연속 실패 시 빠른 실패로 전환"""
import time
import logging
from enum import Enum

logger = logging.getLogger(__name__)


class CircuitState(Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    def __init__(self, failure_threshold: int = 5, recovery_timeout: float = 60.0,
                 half_open_successes: int = 3, name: str = "default"):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.half_open_success_threshold = half_open_successes
        self.name = name
        self._state = CircuitState.CLOSED
        self._failures = 0
        self._last_failure_time = 0.0
        self._half_open_successes = 0

    @property
    def state(self) -> CircuitState:
        return self._state

    def can_execute(self) -> bool:
        if self._state == CircuitState.CLOSED:
            return True
        if self._state == CircuitState.OPEN:
            if time.time() - self._last_failure_time > self.recovery_timeout:
                self._state = CircuitState.HALF_OPEN
                self._half_open_successes = 0
                logger.info("[%s] 서킷: OPEN → HALF_OPEN (복구 시도)", self.name)
                return True
            return False
        return True  # HALF_OPEN

    def record_success(self) -> None:
        if self._state == CircuitState.HALF_OPEN:
            self._half_open_successes += 1
            if self._half_open_successes >= self.half_open_success_threshold:
                self._state = CircuitState.CLOSED
                self._failures = 0
                logger.info("[%s] 서킷: HALF_OPEN → CLOSED (복구 완료)", self.name)
        elif self._state == CircuitState.CLOSED:
            self._failures = 0

    def record_failure(self) -> None:
        self._failures += 1
        self._last_failure_time = time.time()
        logger.warning("[%s] 실패 기록: %d/%d", self.name, self._failures, self.failure_threshold)
        if self._state == CircuitState.HALF_OPEN:
            self._state = CircuitState.OPEN
            logger.warning("[%s] 서킷: HALF_OPEN → OPEN (복구 실패)", self.name)
        elif self._failures >= self.failure_threshold:
            self._state = CircuitState.OPEN
            logger.warning("[%s] 서킷: CLOSED → OPEN (%d회 연속 실패)", self.name, self._failures)


class CircuitOpenError(Exception):
    """서킷이 OPEN 상태일 때 발생"""
    pass
