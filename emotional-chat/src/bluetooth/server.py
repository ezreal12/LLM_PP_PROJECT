"""블루투스 RFCOMM 서버 (D-Bus Profile1 패턴, Heartbeat 포함)

BlueZ D-Bus Profile1 API로 SDP 등록 + RFCOMM 리스닝을 처리한다.
BlueZ가 새 연결을 수락하면 Profile1.NewConnection 콜백으로 fd를 전달한다.
Heartbeat(ping/pong)으로 연결 상태를 모니터링한다.
Connection ID 기반 소유권 패턴으로 동시성 안전성을 보장한다.
"""
import asyncio
from asyncio import Lock
import errno
import json
import logging
import socket as _socket
from typing import Callable, Coroutine

from dbus_next.aio import MessageBus
from dbus_next import BusType
from dbus_next.signature import Variant

from src.bluetooth.agent import PairingAgent
from src.bluetooth.profile import Profile1Service
from src.bluetooth.protocol import MessageProtocol
from src.bluetooth.system_check import preflight_check

logger = logging.getLogger(__name__)

SPP_UUID = "00001101-0000-1000-8000-00805F9B34FB"
AsyncHandler = Callable[[dict], Coroutine]

HEARTBEAT_INTERVAL = 15  # T-S-07: 30 → 15s (총 45s 안에 끊김 감지)
HEARTBEAT_MAX_MISS = 3   # max missed pongs before disconnect (유지)

# Buffer overflow prevention
MAX_BUFFER_SIZE = 1024 * 1024  # 1MB
MAX_MESSAGE_SIZE = 32768        # 32KB (계약서 v2.0)


class BluetoothStartError(Exception):
    """블루투스 서버 시작 실패 시 발생하는 예외

    Attributes:
        issues: 발견된 문제 목록 (진단 메시지)
    """

    def __init__(self, message: str, issues: list[str] | None = None):
        super().__init__(message)
        self.issues = issues or []


class BluetoothServer:
    """RFCOMM 서버 (D-Bus Profile1 패턴, Heartbeat 지원, Connection ID 기반 소유권 패턴)"""

    def __init__(
        self,
        bt_config: dict,
        on_message: AsyncHandler,
        app_state=None,
        on_wifi_device_info: AsyncHandler | None = None,
    ) -> None:
        self._device_name = bt_config.get("device_name", "EmotionalChat")
        # auto_accept 옵션은 M3에서 실제 화이트리스트 정책과 함께 재도입 예정.
        # 현재 PairingAgent는 NoInputNoOutput으로 모든 페어링을 자동 수락한다.
        # bt_config.get("auto_accept", True)는 사용되지 않음 — 혼동 방지를 위해 제거.
        self._on_message = on_message
        self._app_state = app_state
        self._on_wifi_device_info = on_wifi_device_info

        self._protocol = MessageProtocol()
        self._state_lock = Lock()
        self._is_connected = False
        self._running = False
        self._rfcomm_client_sock = None
        self._heartbeat_miss_count = 0
        self._heartbeat_task = None

        # Connection ID 기반 소유권 패턴
        self._connection_id: int = 0
        self._client_handler_task: asyncio.Task | None = None

        # D-Bus 컴포넌트
        self._bus: MessageBus | None = None
        self._agent: PairingAgent | None = None
        self._profile: Profile1Service | None = None

        # 현재 연결된 클라이언트 BD_ADDR (페어링 리셋 대상 추적)
        self._current_addr: str | None = None

    @property
    def is_connected(self) -> bool:
        return self._is_connected

    async def start(self) -> None:
        """RFCOMM 서버 시작 — D-Bus Profile1 패턴

        Raises:
            BluetoothStartError: 블루투스 시스템 전제조건 미충족 또는 D-Bus 등록 실패
        """
        if self._running:
            logger.debug("start() 호출되었으나 이미 실행 중 — 무시")
            return

        logger.info("=== RFCOMM 서버 시작 시퀀스 ===")

        logger.info("[1/5] Preflight 시스템 검사 시작")
        passed, issues = preflight_check()
        if not passed:
            for issue in issues:
                logger.error("BT Preflight 실패: %s", issue)
            raise BluetoothStartError(
                "블루투스 시스템 전제조건 미충족", issues=issues
            )
        logger.info("[1/5] Preflight 통과")

        # 1. D-Bus 시스템 버스 연결
        try:
            logger.info("[2/5] D-Bus 시스템 버스 연결 (negotiate_unix_fd=True)")
            self._bus = await MessageBus(
                bus_type=BusType.SYSTEM, negotiate_unix_fd=True
            ).connect()
            logger.info("[2/5] D-Bus 연결 성공: unique_name=%s", self._bus.unique_name)
        except Exception as e:
            logger.error("[2/5] D-Bus 연결 실패: %s", e, exc_info=True)
            raise BluetoothStartError(
                f"D-Bus 시스템 버스 연결 실패: {e}", issues=[str(e)]
            ) from e

        # 2. 페어링 에이전트 등록
        try:
            logger.info("[3/5] 페어링 에이전트 등록 시작")
            self._agent = PairingAgent()
            await self._agent.register(self._bus)
        except Exception as e:
            logger.error("[3/5] 페어링 에이전트 등록 실패: %s", e, exc_info=True)
            await self._cleanup_bus()
            raise BluetoothStartError(
                f"페어링 에이전트 등록 실패: {e}", issues=[str(e)]
            ) from e

        # 3. Profile1 서비스 등록 (SDP + RFCOMM 리스닝 시작)
        try:
            logger.info("[4/5] Profile1 등록 시작 (SDP + RFCOMM)")
            self._profile = Profile1Service(
                on_connect=self._on_new_connection,
                on_disconnect=self._on_request_disconnection,
            )
            await self._register_profile_with_retry()
        except Exception as e:
            logger.error("[4/5] Profile1 등록 실패: %s", e, exc_info=True)
            await self._cleanup_agent()
            await self._cleanup_bus()
            raise BluetoothStartError(
                f"Profile1 등록 실패 (SDP/RFCOMM): {e}", issues=[str(e)]
            ) from e

        # 4. Discoverable 설정
        logger.info("[5/5] Discoverable 설정")
        await self._setup_discoverable()

        self._running = True
        logger.info(
            "=== RFCOMM 서버 시작 완료 === name=%s, channel=%d, bus=%s",
            self._device_name, 1, self._bus.unique_name,
        )
        logger.critical(
            "=== [BT-WAITING-NEWCONNECTION] BlueZ NewConnection 콜백 대기 중 ==="
            " — 안드로이드 앱이 연결하면 profile.py NewConnection이 호출됩니다."
            " (bus=%s, profile_path=/com/emotionalchat/rfcomm_profile)",
            self._bus.unique_name,
        )

    # ── Profile1 idempotent 등록 (W1-E) ───────────────────────────────
    _PROFILE_REGISTER_MAX_ATTEMPTS = 5
    _PROFILE_REGISTER_RETRY_DELAY = 0.5  # seconds

    async def _try_unregister_profile_silently(self) -> None:
        """이전 등록이 dbus에 남아있는 경우 정리하기 위한 best-effort UnregisterProfile.

        예외는 swallow하고 DEBUG 로그만 남긴다. dbus가 없거나, 등록되지 않은 상태여도
        아무런 부작용 없이 통과해야 한다. (idempotent 등록 보장의 핵심)
        """
        if not self._profile or not self._bus:
            logger.debug("[bt-profile] unregister(silent): no profile/bus — skip")
            return
        try:
            await self._profile.unregister(self._bus)
            logger.debug("[bt-profile] unregister(silent): ok")
        except Exception as exc:  # noqa: BLE001 — swallow는 의도된 동작
            logger.debug("[bt-profile] unregister(silent): swallowed %s", exc)

    async def _register_profile_with_retry(self) -> None:
        """RegisterProfile 호출을 idempotent하게 수행 + 5회 retry + 결론 로그.

        실 환경 evidence: 이전 RegisterProfile 등록이 dbus에 남아있을 때
        'UUID already registered' 로 실패하던 회귀를 idempotent unregister 선행 호출로 해결.
        retry 종료 후 SUCCESS/GAVE_UP 결론 로그를 명시적으로 남겨 이전 사고 재현 시 흔적 보장.
        """
        # 첫 시도 직전: best-effort 이전 등록 정리
        await self._try_unregister_profile_silently()

        last_exc: Exception | None = None
        for attempt in range(1, self._PROFILE_REGISTER_MAX_ATTEMPTS + 1):
            try:
                await self._profile.register(self._bus)
                logger.info(
                    "[bt-profile] register: SUCCESS after %d attempts (path=%s)",
                    attempt, getattr(self._profile, "_path", "/com/emotionalchat/rfcomm_profile"),
                )
                return
            except Exception as exc:  # noqa: BLE001 — 모든 실패를 retry 대상으로
                last_exc = exc
                logger.warning(
                    "[bt-profile] register attempt %d/%d failed: %s",
                    attempt, self._PROFILE_REGISTER_MAX_ATTEMPTS, exc,
                )
                # 다음 시도 전 idempotent 회복: 이전 시도가 부분 등록을 남겼을 수 있음
                if attempt < self._PROFILE_REGISTER_MAX_ATTEMPTS:
                    await self._try_unregister_profile_silently()
                    await asyncio.sleep(self._PROFILE_REGISTER_RETRY_DELAY)

        logger.error(
            "[bt-profile] register: GAVE_UP after %d attempts (path=%s) — BT 서버 동작 불가",
            self._PROFILE_REGISTER_MAX_ATTEMPTS,
            "/com/emotionalchat/rfcomm_profile",
        )
        assert last_exc is not None
        raise last_exc

    async def _setup_discoverable(self) -> None:
        """블루투스 기기명/검색 모드 설정 (런타임 동적 속성만).

        Pairable=True와 DiscoverableTimeout=0은 /etc/bluetooth/main.conf의
        AlwaysPairable=true / PairableTimeout=0 / DiscoverableTimeout=0 정책으로
        영구화되었으므로 런타임 D-Bus 호출에서 제거됨. 여기서는 디바이스명(Alias)과
        Discoverable=True만 동적 설정한다 (BlueZ는 부팅 시 Discoverable을 자동
        활성화하지 않으므로 명시적 호출 필요).
        """
        try:
            logger.debug("Adapter1 introspect 시작: /org/bluez/hci0")
            introspection = await self._bus.introspect(
                "org.bluez", "/org/bluez/hci0"
            )
            proxy = self._bus.get_proxy_object(
                "org.bluez", "/org/bluez/hci0", introspection
            )
            props = proxy.get_interface("org.freedesktop.DBus.Properties")

            iface = "org.bluez.Adapter1"
            await props.call_set(iface, "Alias", Variant("s", self._device_name))
            await props.call_set(iface, "Discoverable", Variant("b", True))

            logger.info(
                "블루투스 검색 모드 활성화: name=%s (Pairable/Timeouts는 main.conf 정책)",
                self._device_name,
            )
        except Exception as e:
            logger.warning("Discoverable 설정 실패: %s", e, exc_info=True)

    async def stop(self) -> None:
        """서버 중지 — D-Bus 자원 정리"""
        logger.info("=== RFCOMM 서버 중지 시퀀스 시작 ===")
        self._running = False
        self._is_connected = False

        await self._cancel_heartbeat()

        # 1. 클라이언트 소켓 닫기
        if self._rfcomm_client_sock:
            logger.info("클라이언트 소켓 닫기: fd=%d", self._rfcomm_client_sock.fileno())
            try:
                self._rfcomm_client_sock.close()
            except Exception:
                pass
            self._rfcomm_client_sock = None

        # 2. recv 루프 태스크 취소 및 대기
        if self._client_handler_task:
            logger.debug("recv 루프 태스크 취소")
            self._client_handler_task.cancel()
            try:
                await self._client_handler_task
            except asyncio.CancelledError:
                pass
            self._client_handler_task = None

        # 3. Profile1 등록 해제 (SDP 해제 + RFCOMM 리스닝 종료)
        if self._profile and self._bus:
            logger.info("Profile1 등록 해제")
            await self._profile.unregister(self._bus)
            self._profile = None

        # 4. Agent 등록 해제
        logger.info("Agent 등록 해제")
        await self._cleanup_agent()

        # 5. Discoverable OFF
        if self._bus:
            try:
                introspection = await self._bus.introspect(
                    "org.bluez", "/org/bluez/hci0"
                )
                proxy = self._bus.get_proxy_object(
                    "org.bluez", "/org/bluez/hci0", introspection
                )
                props = proxy.get_interface("org.freedesktop.DBus.Properties")
                await props.call_set(
                    "org.bluez.Adapter1", "Discoverable", Variant("b", False)
                )
                logger.info("Discoverable OFF 설정 완료")
            except Exception as e:
                logger.debug("Discoverable OFF 실패 (무시): %s", e)

        # 6. D-Bus 연결 해제
        await self._cleanup_bus()

        logger.info("=== RFCOMM 서버 중지 완료 ===")

    async def send(self, msg: dict) -> bool:
        """연결된 클라이언트에 메시지 전송 (성공 여부 반환)"""
        msg_type = msg.get("type", "unknown")
        async with self._state_lock:
            if not self._is_connected or not self._rfcomm_client_sock:
                logger.debug("전송 스킵: 연결 없음 (msg_type=%s)", msg_type)
                return False
            sock_ref = self._rfcomm_client_sock
            conn_id_at_send = self._connection_id  # 소유권 캡처

        try:
            data = json.dumps(msg, ensure_ascii=False) + "\n"
            data_bytes = data.encode("utf-8")
            logger.debug(
                "전송 시작: type=%s, size=%d bytes, conn_id=%d, fd=%d",
                msg_type, len(data_bytes), conn_id_at_send, sock_ref.fileno(),
            )
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(
                None, sock_ref.send, data_bytes
            )
            logger.info(
                "메시지 전송 완료 (RFCOMM): type=%s, size=%d bytes, conn_id=%d",
                msg_type, len(data_bytes), conn_id_at_send,
            )
            return True
        except Exception as e:
            logger.error(
                "RFCOMM 메시지 전송 오류: %s (type=%s, conn_id=%d)",
                e, msg_type, conn_id_at_send, exc_info=True,
            )
            async with self._state_lock:
                if self._connection_id == conn_id_at_send:  # 소유권 확인
                    self._is_connected = False
                    logger.warning("전송 실패로 연결 상태 해제 (conn_id=%d)", conn_id_at_send)
            return False

    # ── 페어링 리셋 (비대칭 페어링 비상 회복) ──────────────

    async def remove_pairing(self, addr: str | None = None) -> bool:
        """현재 또는 지정 디바이스의 BlueZ 페어링 정보를 삭제.

        안드로이드 앱의 reset_pairing_request에 응답하여 비대칭 페어링을 해소한다.
        ACK를 먼저 송신하고 ~300ms 대기한 뒤 BlueZ Adapter1.RemoveDevice를
        호출한다. RemoveDevice는 ACL 연결을 끊으므로 RFCOMM 세션도 자동 종료된다.

        다른 BD_ADDR의 페어링 정보는 영향받지 않으므로 다중 폰 시나리오에 안전하다.

        Args:
            addr: 삭제할 디바이스의 BD_ADDR (None이면 현재 연결된 디바이스)

        Returns:
            True if RemoveDevice 성공, False 실패 (예외는 던지지 않음)
        """
        target_addr = addr or self._current_addr
        if not target_addr:
            logger.warning("[bt-reset] remove_pairing: 대상 addr 없음 (현재 연결도 없음)")
            return False

        if not self._bus:
            logger.error("[bt-reset] D-Bus 미연결 — RemoveDevice 호출 불가")
            return False

        device_path = f"/org/bluez/hci0/dev_{target_addr.replace(':', '_')}"
        logger.info(
            "[bt-reset] 페어링 삭제 요청: addr=%s, path=%s",
            target_addr, device_path,
        )

        # 1. ACK 송신 (폰이 자기 측 removeBond를 진행할 수 있도록)
        try:
            ack = {"type": "reset_pairing_ack", "addr": target_addr, "status": "ok"}
            await self.send(ack)
            logger.info("[bt-reset] ACK 송신 완료: addr=%s", target_addr)
        except Exception as e:
            logger.warning("[bt-reset] ACK 송신 실패 (무시하고 계속): %s", e)

        # 2. ACK가 폰에 도달할 시간 (TX 큐 flush + RFCOMM ACK)
        await asyncio.sleep(0.3)

        # 3. BlueZ Adapter1.RemoveDevice 호출
        try:
            introspection = await self._bus.introspect(
                "org.bluez", "/org/bluez/hci0"
            )
            proxy = self._bus.get_proxy_object(
                "org.bluez", "/org/bluez/hci0", introspection
            )
            adapter = proxy.get_interface("org.bluez.Adapter1")
            await adapter.call_remove_device(device_path)
            logger.info("[bt-reset] RemoveDevice 성공: path=%s", device_path)
            return True
        except Exception as e:
            logger.error(
                "[bt-reset] RemoveDevice 실패: %s (path=%s)",
                e, device_path, exc_info=True,
            )
            return False

    # ── Profile1 콜백 ──────────────────────────────────────

    async def _on_new_connection(self, conn_sock, device: str) -> None:
        """Profile1.NewConnection 콜백 — 새 RFCOMM 연결 처리

        Args:
            conn_sock: BlueZ가 전달한 fd로 생성된 소켓
            device: D-Bus 디바이스 경로 (예: /org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF)
        """
        # device path에서 MAC 주소 추출
        addr = device.split("/")[-1].replace("_", ":").replace("dev:", "")
        logger.info(
            "=== 새 RFCOMM 연결 수신 === device=%s, addr=%s, fd=%d",
            device, addr, conn_sock.fileno(),
        )
        await self._replace_connection(conn_sock, addr)

    async def _on_request_disconnection(self, device: str) -> None:
        """Profile1.RequestDisconnection 콜백"""
        addr = device.split("/")[-1].replace("_", ":").replace("dev:", "")
        logger.info(
            "=== BlueZ 연결 해제 요청 === device=%s, addr=%s, current_conn_id=%d",
            device, addr, self._connection_id,
        )

    # ── 연결 관리 ──────────────────────────────────────────

    async def _replace_connection(self, new_sock, addr) -> None:
        """원자적 연결 교체 - 이전 연결 정리 후 새 연결 설정"""
        logger.info("연결 교체 시작: addr=%s, new_fd=%d", addr, new_sock.fileno())
        self._current_addr = addr
        async with self._state_lock:
            prev_conn_id = self._connection_id
            had_previous = self._rfcomm_client_sock is not None

            # 1. 이전 heartbeat 태스크 취소
            if self._heartbeat_task:
                logger.debug("이전 heartbeat 태스크 취소 (conn_id=%d)", prev_conn_id)
                self._heartbeat_task.cancel()
                self._heartbeat_task = None

            # 2. 이전 recv 루프 태스크 취소
            if self._client_handler_task:
                logger.debug("이전 recv 루프 태스크 취소 (conn_id=%d)", prev_conn_id)
                self._client_handler_task.cancel()
                self._client_handler_task = None

            # 3. 이전 소켓 닫기 (이전 핸들러의 블로킹 recv 해제)
            if self._rfcomm_client_sock:
                old_fd = self._rfcomm_client_sock.fileno()
                try:
                    self._rfcomm_client_sock.close()
                    logger.info("이전 소켓 닫기 완료: fd=%d (conn_id=%d)", old_fd, prev_conn_id)
                except Exception as e:
                    logger.warning("이전 소켓 닫기 실패: fd=%d, err=%s", old_fd, e)

            # 4. Connection ID 증가 (monotonic)
            self._connection_id += 1
            conn_id = self._connection_id

            # 5. 새 연결 상태 설정 (소켓 타임아웃 설정 → recv 블로킹 방지)
            new_sock.settimeout(2.0)
            self._rfcomm_client_sock = new_sock
            self._is_connected = True
            self._heartbeat_miss_count = 0

            # 6. 새 recv 루프 + heartbeat 태스크 시작
            self._client_handler_task = asyncio.create_task(
                self._recv_loop(new_sock, addr, conn_id)
            )
            self._heartbeat_task = asyncio.create_task(
                self._heartbeat_loop(conn_id)
            )

        if had_previous:
            logger.info(
                "연결 교체 완료: %s (prev_conn_id=%d → new_conn_id=%d, fd=%d)",
                addr, prev_conn_id, conn_id, new_sock.fileno(),
            )
        else:
            logger.info(
                "새 연결 설정 완료: %s (conn_id=%d, fd=%d, timeout=2.0s)",
                addr, conn_id, new_sock.fileno(),
            )

        # Lock 밖에서 앱 상태 업데이트
        if self._app_state:
            await self._app_state.set_bt_connected(True)

        # 계약서 v2.0 3절: 연결 직후 status 자동 전송
        if self._app_state:
            status_msg = self._app_state.to_status_dict()
            logger.info("연결 직후 status 자동 전송 시작: state=%s, conn_id=%d", status_msg.get("state"), conn_id)
            await self.send(status_msg)

        # Wi-Fi 기능 확장: 연결 직후 wifi_device_info 자동 전송
        # MASTER-PLAN Section 3.2: status 메시지 다음에 전송
        if self._on_wifi_device_info:
            try:
                logger.debug("wifi_device_info 자동 전송 시작 (conn_id=%d)", conn_id)
                await self._on_wifi_device_info()
                logger.debug("wifi_device_info 자동 전송 완료 (conn_id=%d)", conn_id)
            except Exception as e:
                logger.warning("wifi_device_info 자동 전송 실패: %s (conn_id=%d)", e, conn_id)

    async def _recv_loop(
        self, client_sock, addr: str, conn_id: int
    ) -> None:
        """RFCOMM 클라이언트 메시지 수신 루프

        소켓 타임아웃(2초)으로 recv가 항상 반환되도록 보장한다.
        wait_for + run_in_executor 패턴은 좀비 스레드를 누적시켜
        스레드풀을 고갈시키므로 사용하지 않는다.

        T-S-01: bytes 그대로 protocol.feed_bytes()에 위임하여
        멀티바이트 UTF-8 문자가 recv 경계에서 잘려도 올바르게 누적/디코딩.
        """
        loop = asyncio.get_running_loop()
        recv_count = 0
        total_bytes = 0
        logger.info(
            "recv 루프 시작: addr=%s, conn_id=%d, fd=%d",
            addr, conn_id, client_sock.fileno(),
        )
        try:
            while self._running:
                if self._connection_id != conn_id:
                    logger.info("recv 루프 종료 (conn_id 불일치): expected=%d, current=%d", conn_id, self._connection_id)
                    return

                try:
                    # 소켓 타임아웃(2초)이 설정되어 있어 recv는 항상 반환됨
                    # → 스레드가 점유되지 않아 스레드풀 고갈 방지
                    data = await loop.run_in_executor(
                        None, client_sock.recv, 4096
                    )
                    if not data:
                        logger.info("recv 루프: 빈 데이터 수신 (상대방 연결 종료), addr=%s, conn_id=%d", addr, conn_id)
                        break

                    if self._connection_id != conn_id:
                        logger.info("recv 루프 종료 (conn_id 불일치 after recv): expected=%d, current=%d", conn_id, self._connection_id)
                        return

                    recv_count += 1
                    total_bytes += len(data)
                    logger.debug(
                        "데이터 수신: %d bytes, recv_count=%d, conn_id=%d",
                        len(data), recv_count, conn_id,
                    )

                    # T-S-01: bytes 그대로 위임 — UTF-8 분할 누적 + 줄 단위 decode
                    new_msgs = self._protocol.feed_bytes(data)
                    for msg in new_msgs:
                        if self._connection_id != conn_id:
                            return
                        msg_type = msg.get("type", "?")
                        logger.info(
                            "메시지 수신 (RFCOMM): type=%s, conn_id=%d",
                            msg_type, conn_id,
                        )
                        await self._on_message(msg)

                except (TimeoutError, _socket.timeout):
                    # T-S-08: socket.timeout 클래스 명시 매칭 (문자열 비교 불필요)
                    # 소켓 타임아웃: 정상적인 폴링 주기, 무시하고 계속
                    continue
                except OSError as e:
                    if e.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                        # EAGAIN/EWOULDBLOCK: 비차단 소켓 폴링 주기, 무시하고 계속
                        continue
                    if self._running and self._connection_id == conn_id:
                        logger.error("RFCOMM 수신 OSError: %s (errno=%s, conn_id=%d, addr=%s)", e, e.errno, conn_id, addr)
                    break
                except Exception as e:
                    if self._running and self._connection_id == conn_id:
                        logger.error("RFCOMM 수신 예외: %s (conn_id=%d, addr=%s)", e, conn_id, addr, exc_info=True)
                    break
        finally:
            async with self._state_lock:
                if self._connection_id == conn_id:
                    self._is_connected = False
                    self._rfcomm_client_sock = None
            if self._connection_id == conn_id:
                if self._app_state:
                    await self._app_state.set_bt_connected(False)
            try:
                client_sock.close()
            except Exception:
                pass
            logger.info(
                "=== recv 루프 종료 === addr=%s, conn_id=%d, total_recv=%d회, total_bytes=%d",
                addr, conn_id, recv_count, total_bytes,
            )

    # ── Heartbeat ──────────────────────────────────────────

    async def _cancel_heartbeat(self) -> None:
        """Heartbeat 태스크 취소"""
        if self._heartbeat_task:
            logger.debug("Heartbeat 태스크 취소 중")
            self._heartbeat_task.cancel()
            try:
                await self._heartbeat_task
            except asyncio.CancelledError:
                pass
            self._heartbeat_task = None
            logger.debug("Heartbeat 태스크 취소 완료")

    async def on_pong_received(self) -> None:
        """pong 수신 시 heartbeat 카운터 리셋"""
        async with self._state_lock:
            prev_miss = self._heartbeat_miss_count
            self._heartbeat_miss_count = 0
            logger.info("Heartbeat pong 수신: miss_count %d → 0, conn_id=%d", prev_miss, self._connection_id)

    async def _heartbeat_loop(self, conn_id: int) -> None:
        """Heartbeat 모니터링 루프 (Connection ID 기반 소유권 확인)"""
        from src.bluetooth.protocol import MessageProtocol

        need_app_state_update = False
        logger.info("Heartbeat 루프 시작: conn_id=%d, interval=%ds, max_miss=%d", conn_id, HEARTBEAT_INTERVAL, HEARTBEAT_MAX_MISS)

        while self._running:
            await asyncio.sleep(HEARTBEAT_INTERVAL)

            async with self._state_lock:
                if not self._is_connected or self._connection_id != conn_id:
                    logger.debug("Heartbeat 루프 종료 (연결 해제 또는 conn_id 불일치): conn_id=%d", conn_id)
                    break
                self._heartbeat_miss_count += 1
                current_miss = self._heartbeat_miss_count

            logger.debug("Heartbeat ping 전송: conn_id=%d, miss_count=%d/%d", conn_id, current_miss, HEARTBEAT_MAX_MISS)
            try:
                result = await self.send(MessageProtocol.make_ping())
                if not result:
                    logger.warning(
                        "Heartbeat ping 전송 실패 (conn_id=%d, miss=%d/%d)",
                        conn_id, current_miss, HEARTBEAT_MAX_MISS,
                    )
            except Exception as e:
                logger.error("Heartbeat ping 전송 예외: %s (conn_id=%d)", e, conn_id)

            # 타임아웃 체크 - Lock 내에서 직접 처리 (데드락 방지)
            async with self._state_lock:
                if self._connection_id != conn_id:
                    break
                if self._heartbeat_miss_count >= HEARTBEAT_MAX_MISS:
                    logger.warning(
                        "=== Heartbeat 타임아웃 === %d회 미응답 → 연결 끊김 (conn_id=%d)",
                        HEARTBEAT_MAX_MISS, conn_id
                    )
                    self._is_connected = False
                    if self._rfcomm_client_sock:
                        fd = self._rfcomm_client_sock.fileno()
                        try:
                            self._rfcomm_client_sock.close()
                            logger.info("Heartbeat 타임아웃으로 소켓 닫기: fd=%d", fd)
                        except Exception as e:
                            logger.warning("소켓 닫기 실패: fd=%d, err=%s", fd, e)
                        self._rfcomm_client_sock = None
                    need_app_state_update = True
                    break

        if need_app_state_update and self._app_state:
            await self._app_state.set_bt_connected(False)
        logger.info("Heartbeat 루프 종료: conn_id=%d", conn_id)

    # ── 연결 해제 ──────────────────────────────────────────

    async def _disconnect_client(self) -> None:
        """클라이언트 연결 강제 해제"""
        async with self._state_lock:
            if not self._is_connected:
                logger.debug("_disconnect_client: 이미 연결 해제 상태")
                return

            conn_id = self._connection_id
            logger.info("=== 클라이언트 강제 연결 해제 시작 === conn_id=%d", conn_id)
            self._is_connected = False

            if self._heartbeat_task:
                self._heartbeat_task.cancel()
                self._heartbeat_task = None
                logger.debug("heartbeat 태스크 취소 (conn_id=%d)", conn_id)

            if self._client_handler_task:
                self._client_handler_task.cancel()
                self._client_handler_task = None
                logger.debug("recv 루프 태스크 취소 (conn_id=%d)", conn_id)

            if self._rfcomm_client_sock:
                fd = self._rfcomm_client_sock.fileno()
                try:
                    self._rfcomm_client_sock.close()
                    logger.info("소켓 닫기 완료: fd=%d (conn_id=%d)", fd, conn_id)
                except Exception as e:
                    logger.warning("소켓 닫기 실패: fd=%d, err=%s", fd, e)
                self._rfcomm_client_sock = None

        if self._app_state:
            await self._app_state.set_bt_connected(False)

        logger.info("=== 클라이언트 강제 연결 해제 완료 === conn_id=%d", conn_id)

    # ── D-Bus 정리 헬퍼 ────────────────────────────────────

    async def _cleanup_agent(self) -> None:
        """에이전트 등록 해제"""
        if self._agent and self._bus:
            logger.debug("D-Bus 에이전트 등록 해제 시작")
            await self._agent.unregister(self._bus)
            self._agent = None
            logger.debug("D-Bus 에이전트 등록 해제 완료")

    async def _cleanup_bus(self) -> None:
        """D-Bus 연결 해제"""
        if self._bus:
            bus_name = self._bus.unique_name
            logger.info("D-Bus 연결 해제: unique_name=%s", bus_name)
            self._bus.disconnect()
            self._bus = None
            logger.info("D-Bus 연결 해제 완료")
