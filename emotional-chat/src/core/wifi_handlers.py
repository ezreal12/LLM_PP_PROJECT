"""Wi-Fi 핸들러 믹스인

ConversationOrchestrator에 Wi-Fi 스캔/연결/디바이스 정보 기능을 추가한다.
orchestrator.py의 600줄 제한을 지키기 위해 별도 파일로 분리한다.

사용법:
    class ConversationOrchestrator(WifiHandlersMixin):
        ...
        # self._wifi_manager: WifiManager 인스턴스 (또는 None)
        # self._bt_server: BluetoothServer 인스턴스
"""
import asyncio
import logging

from src.bluetooth.protocol import MessageType, MessageProtocol

logger = logging.getLogger(__name__)


class WifiHandlersMixin:
    """Wi-Fi 스캔·연결·디바이스 정보 핸들러 믹스인

    ConversationOrchestrator가 이 믹스인을 상속하여 아래 메서드를 사용한다:
        _send_wifi_device_info()   — 연결 직후 자동 전송 (server.py가 호출)
        _on_wifi_scan_request()    — 스캔 요청 처리
        _on_wifi_connect_request() — 연결 요청 처리 (비동기 시작)
        _wifi_connect_task()       — 실제 연결 처리 (백그라운드 태스크)

    이 믹스인이 의존하는 속성 (orchestrator에 반드시 존재해야 함):
        self._wifi_manager: WifiManager | None
        self._bt_server: BluetoothServer
    """

    async def _send_wifi_device_info(self) -> None:
        """블루투스 연결 직후 RPi Wi-Fi + 디바이스 정보 자동 전송

        BluetoothServer._replace_connection()에서 status 전송 후 호출된다.
        WifiManager.get_device_info() 결과를 wifi_device_info 형식으로 전송한다.

        MASTER-PLAN Section 3.2: wifi_device_info 포맷
        """
        if self._wifi_manager is None:
            logger.debug("WifiManager 미주입 — wifi_device_info 전송 생략")
            return

        try:
            info = await self._wifi_manager.get_device_info()
            msg = MessageProtocol.make_wifi_device_info(info)
            await self._bt_server.send(msg)
            logger.info(
                "wifi_device_info 전송: connected=%s ssid=%s",
                msg["wifi_connected"],
                msg["ssid"],
            )
        except Exception as e:
            logger.error("wifi_device_info 전송 오류: %s", e)

    async def _on_wifi_scan_request(self) -> None:
        """Wi-Fi 스캔 요청 처리

        수신 메시지: {"type": "wifi_scan_request"}
        응답 메시지: {"type": "wifi_scan_result", "networks": [...]}

        WifiManager.scan()이 반환하는 networks 배열을 그대로 전송한다.
        WifiManager가 주입되지 않은 경우 빈 목록을 반환한다.
        """
        logger.info("Wi-Fi 스캔 요청 수신")

        if self._wifi_manager is None:
            logger.warning("WifiManager 미주입 — 빈 스캔 결과 반환")
            await self._bt_server.send(
                MessageProtocol.make_wifi_scan_result([])
            )
            return

        try:
            networks = await self._wifi_manager.scan()
            logger.info("Wi-Fi 스캔 완료: %d개 네트워크 발견", len(networks))
            await self._bt_server.send(
                MessageProtocol.make_wifi_scan_result(networks)
            )
        except Exception as e:
            logger.error("Wi-Fi 스캔 오류: %s", e)
            await self._bt_server.send(
                MessageProtocol.make_wifi_scan_result([])
            )

    async def _on_wifi_connect_request(self, ssid: str, password: str) -> None:
        """Wi-Fi 연결 요청 처리 (비동기, 논블로킹)

        수신 메시지: {"type": "wifi_connect_request", "ssid": "...", "password": "..."}
        즉시 응답: {"type": "wifi_connect_ack", "ssid": "...", "accepted": true}
        이후 비동기: _wifi_connect_task()에서 실시간 wifi_status 전송

        MASTER-PLAN Section 7.2: Wi-Fi 연결은 최대 30초 소요 가능.
        asyncio.create_task()로 백그라운드 실행하여 BT 수신 루프를 차단하지 않는다.
        MASTER-PLAN Section 7.3: password는 로그에 출력하지 않는다.
        """
        logger.info("Wi-Fi 연결 요청: ssid=%s", ssid)

        # 유효성 검사
        if not ssid:
            logger.warning("wifi_connect_request: ssid 없음 — 거부")
            await self._bt_server.send(
                MessageProtocol.make_wifi_connect_ack("", False)
            )
            return

        # 즉시 수락 확인 전송 (연결 완료가 아님)
        await self._bt_server.send(
            MessageProtocol.make_wifi_connect_ack(ssid, True)
        )

        if self._wifi_manager is None:
            logger.warning("WifiManager 미주입 — 연결 시도 불가")
            await self._bt_server.send(
                MessageProtocol.make_wifi_status(
                    ssid=ssid,
                    phase="failed",
                    message="Wi-Fi 관리 모듈이 초기화되지 않았습니다",
                    error_code="UNKNOWN",
                )
            )
            return

        # 비동기 연결 태스크 시작 (BT 수신 루프를 차단하지 않음)
        asyncio.create_task(self._wifi_connect_task(ssid, password))

    async def _wifi_connect_task(self, ssid: str, password: str) -> None:
        """Wi-Fi 연결 처리 태스크 (백그라운드)

        WifiManager.connect()가 status_callback을 통해 진행 상황을 전달하면
        각 단계마다 wifi_status 메시지를 BT로 전송한다.

        phase 목록 (MASTER-PLAN Section 3.2):
            connecting, authenticating, obtaining_ip,
            testing_internet, connected, failed

        connected phase의 추가 필드: ip, internet
        failed phase의 추가 필드: error_code

        보안: password는 로그에 출력하지 않는다 (MASTER-PLAN Section 7.3).
        """

        async def status_callback(
            phase: str, message: str, extra: dict
        ) -> None:
            """WifiManager → BT 브릿지 콜백"""
            kwargs = {}
            # connected: ip, internet 필드 추가
            if phase == "connected":
                kwargs["ip"] = extra.get("ip", "")
                kwargs["internet"] = extra.get("internet", False)
            # failed: error_code 필드 추가
            elif phase == "failed":
                kwargs["error_code"] = extra.get("error_code", "UNKNOWN")

            msg = MessageProtocol.make_wifi_status(
                ssid=ssid, phase=phase, message=message, **kwargs
            )
            await self._bt_server.send(msg)
            logger.info(
                "Wi-Fi 연결 진행: ssid=%s phase=%s", ssid, phase
            )

        try:
            await self._wifi_manager.connect(
                ssid=ssid,
                password=password,
                status_callback=status_callback,
            )
        except Exception as e:
            logger.error("Wi-Fi 연결 태스크 오류: ssid=%s error=%s", ssid, e)
            await self._bt_server.send(
                MessageProtocol.make_wifi_status(
                    ssid=ssid,
                    phase="failed",
                    message=f"연결 처리 중 오류 발생: {e}",
                    error_code="UNKNOWN",
                )
            )
