"""BlueZ D-Bus Profile1 서비스 — RFCOMM/SPP 프로필

BlueZ가 SDP 등록, RFCOMM 리스닝, 연결 수락을 처리하고,
연결 성립 시 NewConnection 콜백으로 fd를 전달한다.
PyBluez의 advertise_service + accept 루프를 완전히 대체한다.
"""
import asyncio
import logging
import os
import socket
from typing import Callable, Coroutine

from dbus_next.service import ServiceInterface, method
from dbus_next.signature import Variant

logger = logging.getLogger(__name__)

SPP_UUID = "00001101-0000-1000-8000-00805F9B34FB"
PROFILE_PATH = "/com/emotionalchat/rfcomm_profile"
RFCOMM_CHANNEL = 1  # 안드로이드 reflection fallback 호환 (채널 1 고정)

AsyncCallback = Callable[..., Coroutine]


class Profile1Service(ServiceInterface):
    """BlueZ Profile1 D-Bus 서비스 — RFCOMM/SPP 연결 수신

    BlueZ가 RFCOMM 리스닝과 SDP 등록을 담당하고,
    새 연결이 성립되면 NewConnection()으로 fd를 전달한다.

    Args:
        on_connect: 새 연결 시 콜백 — async def(sock: socket.socket, device: str)
        on_disconnect: 연결 해제 시 콜백 — async def(device: str)
    """

    def __init__(self, on_connect: AsyncCallback, on_disconnect: AsyncCallback):
        super().__init__("org.bluez.Profile1")
        self._on_connect = on_connect
        self._on_disconnect = on_disconnect

    @method()
    def NewConnection(self, device: "o", fd: "h", fd_properties: "a{sv}"):
        """BlueZ가 새 RFCOMM 연결을 전달할 때 호출.

        dbus-next 버전에 따라 fd가 int 또는 Unixfd 객체로 들어올 수 있어
        양쪽을 호환 처리한다. 점유권은 socket.socket(fileno=...)에 단일 이전.

        'h' 타입 어노테이션은 dbus-next 0.2.x 호환성을 위해 유지.
        런타임에서 int / Unixfd 객체 양쪽을 분기 처리한다.

        Args:
            device: 연결된 디바이스의 D-Bus 경로 (예: /org/bluez/hci0/dev_XX_XX_XX_XX_XX_XX)
            fd: RFCOMM 소켓 fd — int (dbus-next 0.2.x) 또는 Unixfd 객체 (최신)
            fd_properties: 추가 속성 (Version 등)
        """
        logger.critical(
            "=== [NEWCONNECTION-ENTRY] device=%s, fd_type=%s, fd=%r ===",
            device, type(fd).__name__, fd,
        )
        # fd_properties 로깅 (Version, Features 등)
        props_str = {k: str(v.value) for k, v in fd_properties.items()} if fd_properties else {}

        # dbus-next 호환 처리:
        #  - 0.2.x 일부: fd가 int (이미 ownership 보유 — dbus-next가 close 안 함)
        #    → dbus-next가 message dispatch 후 close하므로 dup 필요
        #  - 최신: fd가 Unixfd 객체 — .take()로 점유권 이전 (dup 불필요)
        try:
            if hasattr(fd, 'take'):
                raw_fd = fd.take()
                logger.info(
                    "=== Profile1 NewConnection === device=%s, fd_type=Unixfd, raw_fd=%d, properties=%s",
                    device, raw_fd, props_str,
                )
            else:
                raw_fd = os.dup(int(fd))
                logger.info(
                    "=== Profile1 NewConnection === device=%s, fd_type=int, original=%s, duped=%d, properties=%s",
                    device, fd, raw_fd, props_str,
                )
        except Exception as e:
            logger.error("NewConnection fd 처리 실패: %s (device=%s, fd=%r)", e, device, fd, exc_info=True)
            return

        try:
            conn_sock = socket.socket(fileno=raw_fd)
            logger.info(
                "RFCOMM 소켓 생성 완료: fd=%d, family=%s, type=%s",
                raw_fd, conn_sock.family, conn_sock.type,
            )
            loop = asyncio.get_running_loop()
            loop.create_task(self._on_connect(conn_sock, device))
            logger.info("on_connect 콜백 태스크 생성 완료: device=%s", device)
        except Exception as e:
            logger.error("NewConnection 소켓 생성 실패: %s (device=%s, raw_fd=%d)", e, device, raw_fd, exc_info=True)
            # 점유권을 받았으나 소켓 생성 실패 → fd 누수 방지
            try:
                os.close(raw_fd)
            except Exception:
                pass

    @method()
    def RequestDisconnection(self, device: "o"):
        """BlueZ가 연결 해제를 요청할 때 호출"""
        logger.info("=== Profile1 RequestDisconnection === device=%s", device)
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._on_disconnect(device))
            logger.info("on_disconnect 콜백 태스크 생성 완료: device=%s", device)
        except Exception as e:
            logger.error("RequestDisconnection 처리 오류: %s (device=%s)", e, device, exc_info=True)

    @method()
    def Release(self):
        """BlueZ가 프로필을 해제할 때 호출"""
        logger.info("=== Profile1 Release 호출 === 프로필 해제됨")

    async def register(self, bus) -> None:
        """D-Bus에 프로필 등록 — BlueZ가 SDP + RFCOMM 리스닝 시작

        Args:
            bus: dbus_next.aio.MessageBus 인스턴스

        Raises:
            Exception: RegisterProfile 실패 시 (SDP 등록 실패 등)
        """
        logger.info("Profile1 D-Bus export 시작: path=%s", PROFILE_PATH)
        # 같은 process 내 self-export 충돌 자동 복구
        # (서버 비정상 종료 후 재시작 시 같은 D-Bus connection에서 path 충돌 발생 가능)
        try:
            bus.export(PROFILE_PATH, self)
        except Exception as e:
            msg = str(e)
            if "already exported" in msg.lower():
                logger.warning("Profile1 path가 이미 export됨 — unexport 후 재export 시도: %s", msg)
                try:
                    bus.unexport(PROFILE_PATH)
                except Exception as ue:
                    logger.warning("unexport 실패 (무시): %s", ue)
                await asyncio.sleep(0.05)
                bus.export(PROFILE_PATH, self)
                logger.info("Profile1 path 재export 성공: %s", PROFILE_PATH)
            else:
                raise

        logger.debug("ProfileManager1 introspect 시작")
        introspection = await bus.introspect("org.bluez", "/org/bluez")
        proxy = bus.get_proxy_object("org.bluez", "/org/bluez", introspection)
        profile_mgr = proxy.get_interface("org.bluez.ProfileManager1")

        options = {
            "Channel": Variant("q", RFCOMM_CHANNEL),
            "AutoConnect": Variant("b", True),
            "Name": Variant("s", "EmotionalChat SPP"),
            "Role": Variant("s", "server"),
            "RequireAuthentication": Variant("b", False),
        }

        logger.info(
            "RegisterProfile 호출: path=%s, UUID=%s, Channel=%d, Role=server, RequireAuth=False",
            PROFILE_PATH, SPP_UUID, RFCOMM_CHANNEL,
        )
        await profile_mgr.call_register_profile(PROFILE_PATH, SPP_UUID, options)
        logger.info(
            "D-Bus Profile1 등록 완료: UUID=%s, Channel=%d, path=%s",
            SPP_UUID, RFCOMM_CHANNEL, PROFILE_PATH,
        )

    async def unregister(self, bus) -> None:
        """D-Bus에서 프로필 등록 해제 — BlueZ가 SDP 해제 + RFCOMM 리스닝 종료

        Args:
            bus: dbus_next.aio.MessageBus 인스턴스
        """
        logger.info("Profile1 등록 해제 시작: path=%s", PROFILE_PATH)
        try:
            introspection = await bus.introspect("org.bluez", "/org/bluez")
            proxy = bus.get_proxy_object("org.bluez", "/org/bluez", introspection)
            profile_mgr = proxy.get_interface("org.bluez.ProfileManager1")
            await profile_mgr.call_unregister_profile(PROFILE_PATH)
            logger.info("D-Bus Profile1 등록 해제 완료: path=%s, UUID=%s", PROFILE_PATH, SPP_UUID)
        except Exception as e:
            logger.warning("프로필 등록 해제 실패 (무시): %s (path=%s)", e, PROFILE_PATH)
