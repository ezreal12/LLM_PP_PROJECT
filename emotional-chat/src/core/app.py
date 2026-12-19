"""앱 상태 관리 (AppState)

앱의 현재 상태(idle, listening, thinking 등)와
마이크/블루투스 연결 상태를 관리한다.
"""
import logging
from enum import StrEnum

from src.core.events import EventBus, Events

logger = logging.getLogger(__name__)


class AppStatus(StrEnum):
    """앱 상태"""

    IDLE = "idle"
    LISTENING = "listening"
    PROCESSING = "processing"
    THINKING = "thinking"
    SPEAKING = "speaking"
    ERROR = "error"


class AppState:
    """앱 전체 상태 관리

    상태 변경 시 EventBus를 통해 이벤트를 발행한다.
    """

    def __init__(self, event_bus: EventBus) -> None:
        self._bus = event_bus
        self._status = AppStatus.IDLE
        self._mic_enabled = False
        self._bt_connected = False

    @property
    def status(self) -> AppStatus:
        return self._status

    @property
    def mic_enabled(self) -> bool:
        return self._mic_enabled

    @property
    def bt_connected(self) -> bool:
        return self._bt_connected

    async def set_status(self, new_status: AppStatus) -> None:
        """상태 변경 + STATE_CHANGED 이벤트 발행"""
        if self._status == new_status:
            return
        old = self._status
        self._status = new_status
        logger.info("상태 변경: %s -> %s", old, new_status)
        await self._bus.emit(
            Events.STATE_CHANGED, {"state": new_status.value}
        )

    async def set_mic(self, enabled: bool) -> None:
        """마이크 상태 변경 + MIC_ON/MIC_OFF 이벤트 발행"""
        self._mic_enabled = enabled
        event = Events.MIC_ON if enabled else Events.MIC_OFF
        logger.info("마이크: %s", "ON" if enabled else "OFF")
        await self._bus.emit(event, {"enabled": enabled})

    async def set_bt_connected(self, connected: bool) -> None:
        """블루투스 연결 상태 변경"""
        self._bt_connected = connected
        logger.info("블루투스 연결: %s", "연결됨" if connected else "끊김")
        event = Events.BT_CONNECTED if connected else Events.BT_DISCONNECTED
        await self._bus.emit(event, {"connected": connected})

    def to_status_dict(self) -> dict:
        """BT status 메시지용 dict 반환"""
        return {
            "type": "status",
            "state": self._status.value,
            "mic": self._mic_enabled,
            "bt": self._bt_connected,
        }
