"""이벤트 발행/구독 시스템 (EventBus)

모듈 간 결합도를 낮추기 위한 비동기 이벤트 버스.
각 모듈은 EventBus를 통해 이벤트를 발행하고 구독한다.
"""
import asyncio
import logging
from collections import defaultdict
from typing import Any, Callable, Coroutine

logger = logging.getLogger(__name__)

# 핸들러 타입: async def handler(data: Any) -> None
AsyncHandler = Callable[[Any], Coroutine[Any, Any, None]]


class Events:
    """이벤트 이름 상수

    모든 모듈이 동일한 이벤트 이름을 사용하도록 상수로 정의한다.
    """

    # 마이크 제어
    MIC_ON = "mic_on"
    MIC_OFF = "mic_off"

    # 대화 흐름
    USER_SPOKE = "user_spoke"        # data: {"text": str}
    AI_RESPONSE = "ai_response"      # data: {"text": str, "emotion": str}
    CHAT_MESSAGE = "chat_message"    # data: {"text": str, "source": "bt"}

    # TTS
    TTS_START = "tts_start"          # data: {"text": str, "emotion": str}
    TTS_DONE = "tts_done"            # data: None

    # 상태
    STATE_CHANGED = "state_changed"  # data: {"state": str}
    SETTING_CHANGED = "setting_changed"  # data: {"key": str, "value": Any}
    ERROR = "error"                  # data: {"code": str, "message": str}

    # 블루투스
    BT_CONNECTED = "bt_connected"    # data: {"address": str}
    BT_DISCONNECTED = "bt_disconnected"  # data: None
    BT_MESSAGE = "bt_message"        # data: dict (raw message)

    # 선제 대화
    PROACTIVE_TALK = "proactive_talk"  # data: None


class EventBus:
    """비동기 이벤트 버스

    사용 예시:
        bus = EventBus()
        bus.subscribe("user_spoke", my_handler)
        await bus.emit("user_spoke", {"text": "안녕"})
    """

    def __init__(self) -> None:
        self._handlers: dict[str, list[AsyncHandler]] = defaultdict(list)

    def subscribe(self, event_name: str, handler: AsyncHandler) -> None:
        """이벤트 구독 등록"""
        self._handlers[event_name].append(handler)
        logger.debug("구독 등록: %s -> %s", event_name, handler.__name__)

    def unsubscribe(self, event_name: str, handler: AsyncHandler) -> None:
        """이벤트 구독 해제"""
        handlers = self._handlers.get(event_name, [])
        if handler in handlers:
            handlers.remove(handler)
            logger.debug("구독 해제: %s -> %s", event_name, handler.__name__)

    async def emit(self, event_name: str, data: Any = None) -> None:
        """이벤트 발행 - 모든 구독 핸들러를 순차 실행"""
        handlers = self._handlers.get(event_name, [])
        if not handlers:
            return

        logger.debug("이벤트 발행: %s (핸들러 %d개)", event_name, len(handlers))
        for handler in handlers:
            try:
                await handler(data)
            except Exception as e:
                logger.error(
                    "이벤트 핸들러 에러: %s.%s - %s",
                    event_name,
                    handler.__name__,
                    e,
                )
