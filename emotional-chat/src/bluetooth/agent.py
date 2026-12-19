"""BlueZ D-Bus Agent1 페어링 에이전트

NoInputNoOutput capability로 PIN 없이 자동 페어링을 처리한다.
bluetoothctl CLI 프로세스를 완전히 대체한다.
"""
import logging

from dbus_next.service import ServiceInterface, method

logger = logging.getLogger(__name__)

AGENT_PATH = "/com/emotionalchat/agent"
AGENT_CAPABILITY = "DisplayYesNo"


class PairingAgent(ServiceInterface):
    """BlueZ Agent1 D-Bus 서비스 — 자동 페어링 에이전트

    NoInputNoOutput capability로 등록하여 PIN 입력 없이
    모든 페어링 요청을 자동으로 수락한다.
    """

    def __init__(self):
        super().__init__("org.bluez.Agent1")

    @method()
    def Release(self):
        """BlueZ가 에이전트를 해제할 때 호출"""
        logger.info("=== Agent1 Release === 페어링 에이전트 해제됨")

    @method()
    def RequestConfirmation(self, device: "o", passkey: "u"):
        """페어링 확인 요청 — 자동 수락 (빈 return = 수락)"""
        addr = device.split("/")[-1].replace("_", ":").replace("dev:", "")
        logger.info(
            "=== Agent1 RequestConfirmation === device=%s, addr=%s, passkey=%06d → 자동 수락",
            device, addr, passkey,
        )

    @method()
    def AuthorizeService(self, device: "o", uuid: "s"):
        """서비스 인가 요청 — 자동 수락"""
        addr = device.split("/")[-1].replace("_", ":").replace("dev:", "")
        logger.info(
            "=== Agent1 AuthorizeService === device=%s, addr=%s, uuid=%s → 자동 수락",
            device, addr, uuid,
        )

    @method()
    def RequestAuthorization(self, device: "o"):
        """인가 요청 — 자동 수락"""
        addr = device.split("/")[-1].replace("_", ":").replace("dev:", "")
        logger.info(
            "=== Agent1 RequestAuthorization === device=%s, addr=%s → 자동 수락",
            device, addr,
        )

    @method()
    def Cancel(self):
        """진행 중인 요청 취소"""
        logger.info("=== Agent1 Cancel === 페어링 요청 취소됨")

    async def register(self, bus) -> None:
        """D-Bus에 에이전트 등록 및 기본 에이전트로 설정

        Args:
            bus: dbus_next.aio.MessageBus 인스턴스
        """
        import asyncio
        logger.info("Agent1 D-Bus export 시작: path=%s", AGENT_PATH)
        # 같은 process 내 self-export 충돌 자동 복구
        try:
            bus.export(AGENT_PATH, self)
        except Exception as e:
            msg = str(e)
            if "already exported" in msg.lower():
                logger.warning("Agent1 path가 이미 export됨 — unexport 후 재export 시도: %s", msg)
                try:
                    bus.unexport(AGENT_PATH)
                except Exception as ue:
                    logger.warning("unexport 실패 (무시): %s", ue)
                await asyncio.sleep(0.05)
                bus.export(AGENT_PATH, self)
                logger.info("Agent1 path 재export 성공: %s", AGENT_PATH)
            else:
                raise

        logger.debug("AgentManager1 introspect 시작")
        introspection = await bus.introspect("org.bluez", "/org/bluez")
        proxy = bus.get_proxy_object("org.bluez", "/org/bluez", introspection)
        agent_mgr = proxy.get_interface("org.bluez.AgentManager1")

        logger.info("RegisterAgent 호출: path=%s, capability=%s", AGENT_PATH, AGENT_CAPABILITY)
        await agent_mgr.call_register_agent(AGENT_PATH, AGENT_CAPABILITY)
        logger.info("RequestDefaultAgent 호출: path=%s", AGENT_PATH)
        await agent_mgr.call_request_default_agent(AGENT_PATH)
        logger.info(
            "D-Bus 페어링 에이전트 등록 완료: path=%s, capability=%s",
            AGENT_PATH, AGENT_CAPABILITY,
        )

    async def unregister(self, bus) -> None:
        """D-Bus에서 에이전트 등록 해제

        Args:
            bus: dbus_next.aio.MessageBus 인스턴스
        """
        logger.info("Agent1 등록 해제 시작: path=%s", AGENT_PATH)
        try:
            introspection = await bus.introspect("org.bluez", "/org/bluez")
            proxy = bus.get_proxy_object("org.bluez", "/org/bluez", introspection)
            agent_mgr = proxy.get_interface("org.bluez.AgentManager1")
            await agent_mgr.call_unregister_agent(AGENT_PATH)
            logger.info("D-Bus 페어링 에이전트 등록 해제 완료: path=%s", AGENT_PATH)
        except Exception as e:
            logger.warning("에이전트 등록 해제 실패 (무시): %s (path=%s)", e, AGENT_PATH)
