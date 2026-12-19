"""systemd sd_notify 프로토콜 구현 (외부 라이브러리 없이 소켓 직접 사용)"""
import os
import socket
import logging

logger = logging.getLogger(__name__)


def notify(state: str) -> bool:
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


def ready(status_msg: str = "Service is running") -> bool:
    result = notify(f"READY=1\nSTATUS={status_msg}")
    if result:
        logger.info("sd_notify: READY 전송 (status=%s)", status_msg)
    return result


def watchdog() -> bool:
    return notify("WATCHDOG=1")


def stopping() -> bool:
    result = notify("STOPPING=1")
    if result:
        logger.info("sd_notify: STOPPING 전송")
    return result


def status(msg: str) -> bool:
    return notify(f"STATUS={msg}")
