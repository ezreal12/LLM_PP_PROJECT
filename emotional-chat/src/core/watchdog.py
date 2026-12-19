"""내부 워치독 — 컴포넌트 헬스체크, FD 모니터링, 디스크 감시, sd_notify 핑

별도 스레드에서 실행되어 asyncio 이벤트 루프 행(hang)도 감지할 수 있다.
"""
import os
import glob
import time
import threading
import logging
from typing import Callable, Optional

from src.core import sd_notify

logger = logging.getLogger(__name__)

try:
    import psutil
    _HAS_PSUTIL = True
except ImportError:
    _HAS_PSUTIL = False
    logger.info("psutil 미설치 — FD 모니터링 비활성")


class InternalWatchdog:
    WATCHDOG_INTERVAL = 30
    HEALTH_CHECK_INTERVAL = 60
    DISK_CHECK_INTERVAL = 3600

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

    def register(self, name: str, check_fn: Callable[[], bool],
                 recovery_fn: Optional[Callable] = None) -> None:
        self._health_checks[name] = check_fn
        if recovery_fn:
            self._recovery_actions[name] = recovery_fn

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, name="internal-watchdog", daemon=True)
        self._thread.start()
        logger.info("InternalWatchdog 시작")

    def stop(self) -> None:
        self._running = False
        logger.info("InternalWatchdog 중지")

    def _run(self) -> None:
        last_health = 0.0
        last_disk = 0.0
        while self._running:
            now = time.time()
            sd_notify.watchdog()
            if now - last_health >= self.HEALTH_CHECK_INTERVAL:
                self._run_health_checks()
                self._check_fd()
                last_health = now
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
        cleaned = 0
        crash_dir = os.path.join(os.path.dirname(self._log_dir), "crash-dumps") if self._log_dir else ""
        if crash_dir and os.path.isdir(crash_dir):
            cutoff = time.time() - 7 * 86400
            for f in glob.glob(os.path.join(crash_dir, "crash_*.log")):
                if os.path.getmtime(f) < cutoff:
                    os.remove(f)
                    cleaned += 1
        if self._data_dir and os.path.isdir(self._data_dir):
            cutoff = time.time() - 3 * 86400
            for f in glob.glob(os.path.join(self._data_dir, "*.wav")):
                if os.path.getmtime(f) < cutoff:
                    os.remove(f)
                    cleaned += 1
        if cleaned:
            logger.info("자동 정리: %d개 파일 삭제", cleaned)
