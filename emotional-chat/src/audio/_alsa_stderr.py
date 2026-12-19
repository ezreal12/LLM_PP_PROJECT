"""ALSA libasound stderr fd 캡처 헬퍼.

sounddevice/PortAudio가 ALSA 백엔드에서 발생시키는 경고/에러는 C 레이어에서
fd=2(stderr)에 직접 write되므로 Python `logging`으로 보이지 않는다.

`AlsaStderrCapture`는 with 블록 동안 fd 2를 파이프 write end로 redirect하고,
별도 daemon thread가 read end를 읽어 비어있지 않은 라인을 logger.warning으로
출력한다. 블록 종료 시 원래 stderr를 복원한다.

사용:
    with AlsaStderrCapture() as cap:
        sd.play(...)
        sd.wait()
    if cap.lines:
        logger.warning("ALSA %d lines", len(cap.lines))
"""
from __future__ import annotations

import logging
import os
import threading
from typing import List, Optional

logger = logging.getLogger(__name__)


class AlsaStderrCapture:
    """fd 2(stderr)를 임시로 파이프로 빼돌려 ALSA 경고를 logger로 라우팅."""

    STDERR_FD = 2

    def __init__(self) -> None:
        self._saved_fd: Optional[int] = None
        self._read_fd: Optional[int] = None
        self._write_fd: Optional[int] = None
        self._thread: Optional[threading.Thread] = None
        self._lines: List[str] = []
        self._lock = threading.Lock()

    @property
    def lines(self) -> List[str]:
        with self._lock:
            return list(self._lines)

    def _reader(self, read_fd: int) -> None:
        buf = b""
        try:
            while True:
                try:
                    chunk = os.read(read_fd, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    text = line.decode("utf-8", errors="replace").strip()
                    if text:
                        with self._lock:
                            self._lines.append(text)
                        logger.warning("[alsa-stderr] %s", text)
            # flush 잔여
            if buf:
                text = buf.decode("utf-8", errors="replace").strip()
                if text:
                    with self._lock:
                        self._lines.append(text)
                    logger.warning("[alsa-stderr] %s", text)
        except Exception as e:  # noqa: BLE001
            logger.debug("[alsa-stderr] reader thread 종료: %s", e)

    def __enter__(self) -> "AlsaStderrCapture":
        try:
            self._saved_fd = os.dup(self.STDERR_FD)
            self._read_fd, self._write_fd = os.pipe()
            os.dup2(self._write_fd, self.STDERR_FD)
            self._thread = threading.Thread(
                target=self._reader,
                args=(self._read_fd,),
                name="alsa_stderr_reader",
                daemon=True,
            )
            self._thread.start()
        except Exception as e:  # noqa: BLE001
            logger.warning("[alsa-stderr] 캡처 초기화 실패: %s — 원본 stderr 유지", e)
            self._restore_silently()
        return self

    def _restore_silently(self) -> None:
        # __enter__ 실패 경로용 안전 복원
        try:
            if self._saved_fd is not None:
                os.dup2(self._saved_fd, self.STDERR_FD)
                os.close(self._saved_fd)
                self._saved_fd = None
        except OSError:
            pass
        for fd_attr in ("_write_fd", "_read_fd"):
            fd = getattr(self, fd_attr)
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
                setattr(self, fd_attr, None)

    def __exit__(self, exc_type, exc, tb) -> None:
        # 1) stderr 복원 먼저 (이후 외부 stderr 출력은 정상 경로)
        try:
            if self._saved_fd is not None:
                os.dup2(self._saved_fd, self.STDERR_FD)
        except OSError as e:
            logger.debug("[alsa-stderr] dup2 복원 실패: %s", e)

        # 2) write end close → reader EOF 유도
        if self._write_fd is not None:
            try:
                os.close(self._write_fd)
            except OSError:
                pass
            self._write_fd = None

        # 3) thread join (타임아웃)
        if self._thread is not None:
            try:
                self._thread.join(timeout=0.5)
            except Exception:  # noqa: BLE001
                pass
            self._thread = None

        # 4) 나머지 fd 정리
        if self._read_fd is not None:
            try:
                os.close(self._read_fd)
            except OSError:
                pass
            self._read_fd = None
        if self._saved_fd is not None:
            try:
                os.close(self._saved_fd)
            except OSError:
                pass
            self._saved_fd = None
        # 예외 swallow 안 함 (외부 호출자에 전파)
