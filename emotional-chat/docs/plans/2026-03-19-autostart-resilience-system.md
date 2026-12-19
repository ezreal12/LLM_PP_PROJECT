# emotional-chat 서버 자동 시작 및 장기 안정성 시스템 구현 계획

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 라즈베리파이4B DietPi에서 emotional-chat 서버가 부팅 시 자동 시작되고, 4단계 다중 방어선으로 65일+ 무중단 운영을 보장하는 시스템 구축

**Architecture:** systemd 서비스 기반 자동 시작 + 종료 코드별 복구 스크립트 + BT/WiFi 워치독 타이머 + 하드웨어 워치독. 앱 레벨에서 sd_notify 워치독 핑, InternalWatchdog 스레드(컴포넌트 헬스체크 + FD 모니터링 + 디스크 감시), CircuitBreaker(LLM API 보호)를 통합.

**Tech Stack:** systemd 257, Python 3.13, asyncio, psutil, sd_notify (소켓 직접 구현), bash

---

## Task 1: Python 종료 코드 상수 모듈 생성

**Files:**
- Create: `src/core/exit_codes.py`

**Step 1: 종료 코드 상수 파일 생성**

```python
"""서버 종료 코드 상수 정의

systemd ExecStopPost 스크립트에서 $EXIT_STATUS로 종료 원인을 구분한다.
- exit(0): 정상 종료 → 재시작 안 함
- exit(10): BT 시작 실패 → BT 복구 후 재시작
- exit(11): BT 펌웨어 실패 → UART 재바인드 후 재시작
- exit(20): 네트워크 실패 → NM 재시작 후 재시작
- exit(40): 설정 오류 → 재시작 방지 (수동 개입 필요)
"""

EXIT_NORMAL = 0
EXIT_BT_FAILURE = 10
EXIT_BT_FIRMWARE = 11
EXIT_NETWORK_FAILURE = 20
EXIT_CONFIG_ERROR = 40
```

---

## Task 2: sd_notify 유틸리티 모듈 생성

**Files:**
- Create: `src/core/sd_notify.py`

**Step 1: sd_notify 소켓 직접 구현 (외부 의존성 없음)**

```python
"""systemd sd_notify 프로토콜 구현 (외부 라이브러리 없이 소켓 직접 사용)

Type=notify 서비스에서 READY=1, WATCHDOG=1 등을 systemd에 전송한다.
systemd 환경이 아닌 경우 (수동 실행) 자동으로 무시된다.
"""
import os
import socket
import logging

logger = logging.getLogger(__name__)


def notify(state: str) -> bool:
    """systemd에 상태 알림 전송

    Args:
        state: 전송할 상태 문자열 (예: "READY=1", "WATCHDOG=1")

    Returns:
        True: 전송 성공, False: NOTIFY_SOCKET 없음 또는 전송 실패
    """
    notify_socket = os.environ.get("NOTIFY_SOCKET")
    if not notify_socket:
        return False

    if notify_socket.startswith("@"):
        notify_socket = "\0" + notify_socket[1:]

    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.connect(notify_socket)
            sock.sendall(state.encode())
        return True
    except Exception as e:
        logger.warning("sd_notify 전송 실패: %s", e)
        return False


def ready(status: str = "Service is running") -> bool:
    """서비스 초기화 완료 알림"""
    return notify(f"READY=1\nSTATUS={status}")


def watchdog() -> bool:
    """워치독 핑 전송"""
    return notify("WATCHDOG=1")


def stopping() -> bool:
    """서비스 종료 시작 알림"""
    return notify("STOPPING=1")


def status(msg: str) -> bool:
    """서비스 상태 메시지 업데이트"""
    return notify(f"STATUS={msg}")
```

---

## Task 3: InternalWatchdog 모듈 생성

**Files:**
- Create: `src/core/watchdog.py`

**Step 1: InternalWatchdog 구현**

컴포넌트 헬스체크 + FD 모니터링 + 디스크 감시 + sd_notify 워치독 핑을 하나의 스레드에서 수행.

```python
"""내부 워치독 — 컴포넌트 헬스체크, FD 모니터링, 디스크 감시, sd_notify 핑

별도 스레드에서 실행되어 asyncio 이벤트 루프 행(hang)도 감지할 수 있다.
"""
import os
import time
import signal
import threading
import logging
from typing import Callable, Optional

from src.core import sd_notify

logger = logging.getLogger(__name__)

# psutil은 선택적 의존성 (없으면 FD 모니터링 비활성)
try:
    import psutil
    _HAS_PSUTIL = True
except ImportError:
    _HAS_PSUTIL = False
    logger.info("psutil 미설치 — FD 모니터링 비활성")


class InternalWatchdog:
    """내부 워치독 스레드

    - sd_notify 워치독 핑 (30초 간격)
    - 등록된 컴포넌트 헬스체크 (60초 간격)
    - FD 수 모니터링 (60초 간격)
    - 디스크 사용률 감시 (1시간 간격)
    """

    WATCHDOG_INTERVAL = 30     # sd_notify 핑 간격 (초)
    HEALTH_CHECK_INTERVAL = 60  # 헬스체크 간격 (초)
    DISK_CHECK_INTERVAL = 3600  # 디스크 체크 간격 (초)

    FD_WARN_THRESHOLD = 200
    FD_CRITICAL_THRESHOLD = 500
    DISK_WARN_PERCENT = 85
    DISK_CLEANUP_PERCENT = 90
    DISK_CRITICAL_PERCENT = 95

    def __init__(self, log_dir: str = "", data_dir: str = ""):
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._health_checks: dict[str, Callable[[], bool]] = {}
        self._recovery_actions: dict[str, Callable] = {}
        self._log_dir = log_dir
        self._data_dir = data_dir
        self._process: Optional["psutil.Process"] = None
        if _HAS_PSUTIL:
            self._process = psutil.Process(os.getpid())

    def register(
        self,
        name: str,
        check_fn: Callable[[], bool],
        recovery_fn: Optional[Callable] = None,
    ) -> None:
        """헬스체크 함수 등록"""
        self._health_checks[name] = check_fn
        if recovery_fn:
            self._recovery_actions[name] = recovery_fn

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(
            target=self._run, name="internal-watchdog", daemon=True
        )
        self._thread.start()
        logger.info("InternalWatchdog 시작")

    def stop(self) -> None:
        self._running = False
        logger.info("InternalWatchdog 중지")

    # ------------------------------------------------------------------

    def _run(self) -> None:
        last_health = 0.0
        last_disk = 0.0

        while self._running:
            now = time.time()

            # 1) sd_notify 워치독 핑
            sd_notify.watchdog()

            # 2) 헬스체크 (60초마다)
            if now - last_health >= self.HEALTH_CHECK_INTERVAL:
                self._run_health_checks()
                self._check_fd()
                last_health = now

            # 3) 디스크 감시 (1시간마다)
            if now - last_disk >= self.DISK_CHECK_INTERVAL:
                self._check_disk()
                last_disk = now

            time.sleep(self.WATCHDOG_INTERVAL)

    def _run_health_checks(self) -> None:
        for name, check_fn in self._health_checks.items():
            try:
                healthy = check_fn()
                if not healthy:
                    logger.warning("헬스체크 실패: %s", name)
                    if name in self._recovery_actions:
                        logger.info("자동 복구 시도: %s", name)
                        try:
                            self._recovery_actions[name]()
                        except Exception as e:
                            logger.error("복구 실패 (%s): %s", name, e)
            except Exception as e:
                logger.error("헬스체크 오류 (%s): %s", name, e)

    def _check_fd(self) -> None:
        if not self._process:
            return
        try:
            num_fds = self._process.num_fds()
            if num_fds >= self.FD_CRITICAL_THRESHOLD:
                logger.critical("FD 누수 위험: %d개 (임계: %d)", num_fds, self.FD_CRITICAL_THRESHOLD)
            elif num_fds >= self.FD_WARN_THRESHOLD:
                logger.warning("FD 수 증가: %d개", num_fds)
        except Exception as e:
            logger.debug("FD 체크 실패: %s", e)

    def _check_disk(self) -> None:
        try:
            st = os.statvfs("/")
            used_pct = 100.0 - (st.f_bavail / st.f_blocks * 100.0)

            if used_pct >= self.DISK_CRITICAL_PERCENT:
                logger.critical("디스크 사용률 %.1f%% — 서비스 불안정 가능", used_pct)
            elif used_pct >= self.DISK_CLEANUP_PERCENT:
                logger.warning("디스크 사용률 %.1f%% — 자동 정리 수행", used_pct)
                self._auto_cleanup()
            elif used_pct >= self.DISK_WARN_PERCENT:
                logger.warning("디스크 사용률 %.1f%%", used_pct)
            else:
                logger.debug("디스크 사용률 %.1f%%", used_pct)
        except Exception as e:
            logger.error("디스크 체크 실패: %s", e)

    def _auto_cleanup(self) -> None:
        """디스크 90% 이상 시 자동 정리"""
        import glob
        import shutil

        cleaned = 0
        # 1) 크래시 덤프 7일 이상 삭제
        crash_dir = os.path.join(os.path.dirname(self._log_dir), "crash-dumps")
        if os.path.isdir(crash_dir):
            cutoff = time.time() - 7 * 86400
            for f in glob.glob(os.path.join(crash_dir, "crash_*.log")):
                if os.path.getmtime(f) < cutoff:
                    os.remove(f)
                    cleaned += 1

        # 2) WAV 파일 3일 이상 삭제
        if self._data_dir and os.path.isdir(self._data_dir):
            cutoff = time.time() - 3 * 86400
            for f in glob.glob(os.path.join(self._data_dir, "*.wav")):
                if os.path.getmtime(f) < cutoff:
                    os.remove(f)
                    cleaned += 1

        if cleaned:
            logger.info("자동 정리: %d개 파일 삭제", cleaned)
```

---

## Task 4: CircuitBreaker 모듈 생성

**Files:**
- Create: `src/core/circuit_breaker.py`

**Step 1: CircuitBreaker 구현**

```python
"""서킷 브레이커 — LLM API 연속 실패 시 빠른 실패로 전환

CLOSED (정상) → 연속 실패 5회 → OPEN (차단, 60초)
OPEN → 60초 경과 → HALF_OPEN (테스트)
HALF_OPEN → 성공 3회 → CLOSED / 실패 → OPEN
"""
import time
import logging
from enum import Enum

logger = logging.getLogger(__name__)


class CircuitState(Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    """서킷 브레이커"""

    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout: float = 60.0,
        half_open_successes: int = 3,
        name: str = "default",
    ):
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

        if self._state == CircuitState.HALF_OPEN:
            self._state = CircuitState.OPEN
            logger.warning("[%s] 서킷: HALF_OPEN → OPEN (복구 실패)", self.name)
        elif self._failures >= self.failure_threshold:
            self._state = CircuitState.OPEN
            logger.warning(
                "[%s] 서킷: CLOSED → OPEN (%d회 연속 실패)",
                self.name, self._failures,
            )


class CircuitOpenError(Exception):
    """서킷이 OPEN 상태일 때 발생"""
    pass
```

---

## Task 5: main.py 수정 — sd_notify + 종료 코드 + 워치독 통합

**Files:**
- Modify: `main.py`

**변경 사항:**
1. sd_notify READY=1 전송 (서버 초기화 완료 후)
2. sd_notify STOPPING=1 전송 (종료 시)
3. 워치독 핑 asyncio 태스크 시작
4. InternalWatchdog 시작/종료
5. API 키 없을 시 sys.exit(EXIT_CONFIG_ERROR)
6. 오케스트레이터 시작 실패 시 적절한 exit code

---

## Task 6: orchestrator.py 수정 — BT 치명적 실패 시 sys.exit(10)

**Files:**
- Modify: `src/core/orchestrator.py`

**변경 사항:**
1. `_on_bt_fatal_failure()`에서 `stop_event.set()` 대신 `sys.exit(EXIT_BT_FAILURE)` 호출
2. CircuitBreaker를 LLM 호출에 적용

---

## Task 7: 셸 스크립트 4개 생성

**Files:**
- Create: `tools/systemd/emotional-chat-prestart.sh`
- Create: `tools/systemd/emotional-chat-recovery.sh`
- Create: `tools/systemd/bluetooth-recovery.sh`
- Create: `tools/systemd/wifi-watchdog.sh`

---

## Task 8: systemd 유닛 파일 7개 + 시스템 설정 2개

**Files:**
- Create: `tools/systemd/emotional-chat.service`
- Create: `tools/systemd/emotional-chat-restart.service`
- Create: `tools/systemd/emotional-chat-restart.timer`
- Create: `tools/systemd/bluetooth-recovery.service`
- Create: `tools/systemd/bluetooth-recovery.timer`
- Create: `tools/systemd/wifi-watchdog.service`
- Create: `tools/systemd/wifi-watchdog.timer`
- Create: `tools/systemd/system.conf.d-watchdog.conf`
- Create: `tools/systemd/journald.conf.d-emotional-chat.conf`

---

## Task 9: 배포 스크립트 생성

**Files:**
- Create: `tools/install_service.sh`

하나의 스크립트로 모든 systemd 파일 설치, 활성화, 시스템 설정 적용.

---

## Task 10: 검증 테스트

Phase 1-5 테스트 시나리오 순서대로 실행.
