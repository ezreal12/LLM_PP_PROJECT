"""Wi-Fi 핸들러 단위 테스트

테스트 대상: src/core/wifi_handlers.py (WifiHandlersMixin)
테스트 전략: unittest.mock.AsyncMock으로 WifiManager/BluetoothServer 모킹
             실제 BT/nmcli 호출 없이 핸들러 로직만 검증
"""
import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock

from src.core.wifi_handlers import WifiHandlersMixin


# ─── 헬퍼: 믹스인 테스트용 최소 타겟 클래스 ──────────────────────


class _MixinTarget(WifiHandlersMixin):
    """WifiHandlersMixin을 테스트하기 위한 최소 타겟 클래스"""

    def __init__(self, wifi_manager, bt_server):
        self._wifi_manager = wifi_manager
        self._bt_server = bt_server


def _make_wifi_manager(
    device_info=None, scan_result=None, connect_side_effect=None
):
    """AsyncMock 기반 WifiManager 생성"""
    wifi_manager = AsyncMock()
    wifi_manager.get_device_info.return_value = device_info or {
        "wifi_connected": True,
        "ssid": "TestNetwork",
        "ip": "192.168.1.100",
        "signal": -52,
        "security": "WPA2",
        "frequency": "5GHz",
        "hostname": "emotionalchat",
        "mac": "B8:27:EB:AA:BB:CC",
    }
    wifi_manager.scan.return_value = scan_result if scan_result is not None else [
        {
            "ssid": "HomeNetwork",
            "signal": -45,
            "signal_bars": 4,
            "security": "WPA2",
            "frequency": "5GHz",
            "connected": False,
        },
        {
            "ssid": "OfficeWifi",
            "signal": -72,
            "signal_bars": 2,
            "security": "WPA2",
            "frequency": "2.4GHz",
            "connected": True,
        },
    ]

    if connect_side_effect is not None:
        wifi_manager.connect.side_effect = connect_side_effect
    else:
        # 기본 성공 시나리오: status_callback을 순서대로 호출
        async def default_connect(ssid, password, status_callback):
            phases = [
                ("connecting", "연결 시도 중...", {}),
                ("authenticating", "인증 진행 중...", {}),
                ("obtaining_ip", "IP 주소 획득 중...", {}),
                ("testing_internet", "인터넷 연결 테스트 중...", {}),
                ("connected", "Wi-Fi 연결 성공", {"ip": "192.168.1.100", "internet": True}),
            ]
            for phase, message, extra in phases:
                await status_callback(phase, message, extra)
                await asyncio.sleep(0)

        wifi_manager.connect.side_effect = default_connect

    return wifi_manager


def _make_bt_server():
    """AsyncMock 기반 BluetoothServer 생성 (send만 필요)"""
    bt_server = AsyncMock()
    bt_server.send.return_value = True
    bt_server.sent_messages = []

    # send 호출 시 메시지를 기록
    async def send_and_record(msg):
        bt_server.sent_messages.append(msg)
        return True

    bt_server.send.side_effect = send_and_record
    return bt_server


def _get_sent(bt_server, msg_type):
    """특정 type의 전송된 메시지 목록 반환"""
    return [m for m in bt_server.sent_messages if m.get("type") == msg_type]


def _last_sent(bt_server, msg_type):
    """특정 type의 마지막 전송 메시지 반환"""
    msgs = _get_sent(bt_server, msg_type)
    return msgs[-1] if msgs else None


# ─── 픽스처 ────────────────────────────────────────────────


@pytest.fixture
def bt_server():
    return _make_bt_server()


@pytest.fixture
def wifi_manager():
    return _make_wifi_manager()


@pytest.fixture
def target_with_wifi(wifi_manager, bt_server):
    """WifiManager가 주입된 타겟"""
    return _MixinTarget(wifi_manager, bt_server), bt_server


@pytest.fixture
def target_no_wifi(bt_server):
    """WifiManager가 주입되지 않은 타겟"""
    return _MixinTarget(None, bt_server), bt_server


# ─── _send_wifi_device_info 테스트 ─────────────────────────


class TestSendWifiDeviceInfo:

    @pytest.mark.asyncio
    async def test_전송_성공(self, target_with_wifi):
        """WifiManager가 있을 때 wifi_device_info 메시지 전송"""
        target, bt = target_with_wifi

        await target._send_wifi_device_info()

        sent = _last_sent(bt, "wifi_device_info")
        assert sent is not None
        assert sent["type"] == "wifi_device_info"
        assert sent["wifi_connected"] is True
        assert sent["ssid"] == "TestNetwork"
        assert sent["ip"] == "192.168.1.100"
        assert sent["signal"] == -52
        assert sent["security"] == "WPA2"
        assert sent["frequency"] == "5GHz"
        assert sent["hostname"] == "emotionalchat"
        assert sent["mac"] == "B8:27:EB:AA:BB:CC"

    @pytest.mark.asyncio
    async def test_wifi_미연결_상태(self, bt_server):
        """Wi-Fi 미연결 상태에서 wifi_connected=False, 나머지 빈값"""
        mgr = _make_wifi_manager(device_info={
            "wifi_connected": False,
            "ssid": "",
            "ip": "",
            "signal": 0,
            "security": "",
            "frequency": "",
            "hostname": "emotionalchat",
            "mac": "B8:27:EB:AA:BB:CC",
        })
        target = _MixinTarget(mgr, bt_server)

        await target._send_wifi_device_info()

        sent = _last_sent(bt_server, "wifi_device_info")
        assert sent is not None
        assert sent["wifi_connected"] is False
        assert sent["ssid"] == ""
        assert sent["ip"] == ""

    @pytest.mark.asyncio
    async def test_wifi_manager_없을_때_스킵(self, target_no_wifi):
        """WifiManager 미주입 시 메시지 전송 없음"""
        target, bt = target_no_wifi

        await target._send_wifi_device_info()

        assert len(_get_sent(bt, "wifi_device_info")) == 0

    @pytest.mark.asyncio
    async def test_get_device_info_예외_처리(self, bt_server):
        """WifiManager.get_device_info() 예외 시 에러 로그만 남기고 정상 종료"""
        mgr = _make_wifi_manager()
        mgr.get_device_info.side_effect = RuntimeError("nmcli 오류")
        target = _MixinTarget(mgr, bt_server)

        await target._send_wifi_device_info()  # 예외 전파 없어야 함

        assert len(_get_sent(bt_server, "wifi_device_info")) == 0


# ─── _on_wifi_scan_request 테스트 ──────────────────────────


class TestOnWifiScanRequest:

    @pytest.mark.asyncio
    async def test_스캔_성공(self, target_with_wifi):
        """스캔 성공 시 networks 배열이 포함된 wifi_scan_result 전송"""
        target, bt = target_with_wifi

        await target._on_wifi_scan_request()

        sent = _last_sent(bt, "wifi_scan_result")
        assert sent is not None
        assert sent["type"] == "wifi_scan_result"
        assert isinstance(sent["networks"], list)
        assert len(sent["networks"]) == 2
        assert sent["networks"][0]["ssid"] == "HomeNetwork"
        assert sent["networks"][0]["signal"] == -45
        assert sent["networks"][0]["signal_bars"] == 4
        assert sent["networks"][0]["security"] == "WPA2"
        assert sent["networks"][0]["frequency"] == "5GHz"

    @pytest.mark.asyncio
    async def test_wifi_manager_없을_때_빈_목록(self, target_no_wifi):
        """WifiManager 미주입 시 networks=[] 반환"""
        target, bt = target_no_wifi

        await target._on_wifi_scan_request()

        sent = _last_sent(bt, "wifi_scan_result")
        assert sent is not None
        assert sent["networks"] == []

    @pytest.mark.asyncio
    async def test_스캔_오류_시_빈_목록(self, bt_server):
        """WifiManager.scan()이 예외 발생 시 빈 목록 반환"""
        mgr = _make_wifi_manager()
        mgr.scan.side_effect = RuntimeError("nmcli 실행 실패")
        target = _MixinTarget(mgr, bt_server)

        await target._on_wifi_scan_request()

        sent = _last_sent(bt_server, "wifi_scan_result")
        assert sent is not None
        assert sent["networks"] == []


# ─── _on_wifi_connect_request 테스트 ───────────────────────


class TestOnWifiConnectRequest:

    @pytest.mark.asyncio
    async def test_즉시_ack_전송(self, target_with_wifi):
        """연결 요청 수신 즉시 wifi_connect_ack 전송"""
        target, bt = target_with_wifi

        await target._on_wifi_connect_request("HomeNetwork", "password123")
        # 태스크 실행 대기
        await asyncio.sleep(0.1)

        ack = _last_sent(bt, "wifi_connect_ack")
        assert ack is not None
        assert ack["ssid"] == "HomeNetwork"
        assert ack["accepted"] is True

    @pytest.mark.asyncio
    async def test_ssid_없을_때_거부(self, target_with_wifi):
        """ssid 빈값이면 accepted=False로 즉시 거부"""
        target, bt = target_with_wifi

        await target._on_wifi_connect_request("", "password")

        ack = _last_sent(bt, "wifi_connect_ack")
        assert ack is not None
        assert ack["accepted"] is False

    @pytest.mark.asyncio
    async def test_wifi_manager_없을_때_failed_전송(self, target_no_wifi):
        """WifiManager 미주입 시 ack(accepted=True) + failed status 전송"""
        target, bt = target_no_wifi

        await target._on_wifi_connect_request("HomeNetwork", "password")

        ack = _last_sent(bt, "wifi_connect_ack")
        assert ack is not None
        assert ack["accepted"] is True

        status = _last_sent(bt, "wifi_status")
        assert status is not None
        assert status["phase"] == "failed"
        assert status["error_code"] == "UNKNOWN"


# ─── _wifi_connect_task 테스트 ─────────────────────────────


class TestWifiConnectTask:

    @pytest.mark.asyncio
    async def test_연결_성공_전체_흐름(self, target_with_wifi):
        """연결 성공 시 모든 phase 순서대로 wifi_status 전송"""
        target, bt = target_with_wifi

        await target._wifi_connect_task("HomeNetwork", "password123")

        statuses = _get_sent(bt, "wifi_status")
        phases = [s["phase"] for s in statuses]

        assert "connecting" in phases
        assert "authenticating" in phases
        assert "obtaining_ip" in phases
        assert "testing_internet" in phases
        assert "connected" in phases

        # 순서 확인 (connected가 마지막)
        assert phases.index("connected") == len(phases) - 1

    @pytest.mark.asyncio
    async def test_connected_phase_추가_필드(self, target_with_wifi):
        """connected phase에 ip, internet 필드 포함"""
        target, bt = target_with_wifi

        await target._wifi_connect_task("HomeNetwork", "password123")

        connected_msg = next(
            (s for s in _get_sent(bt, "wifi_status") if s["phase"] == "connected"),
            None,
        )
        assert connected_msg is not None
        assert connected_msg["ip"] == "192.168.1.100"
        assert connected_msg["internet"] is True

    @pytest.mark.asyncio
    async def test_연결_실패_시나리오(self, bt_server):
        """연결 실패 시 failed phase + error_code 전송"""
        async def fail_connect(ssid, password, status_callback):
            await status_callback("connecting", "연결 시도 중...", {})
            await status_callback("authenticating", "인증 진행 중...", {})
            await status_callback(
                "failed",
                "비밀번호가 올바르지 않습니다",
                {"error_code": "WRONG_PASSWORD"},
            )

        mgr = _make_wifi_manager(connect_side_effect=fail_connect)
        target = _MixinTarget(mgr, bt_server)

        await target._wifi_connect_task("HomeNetwork", "wrongpassword")

        failed_msg = next(
            (s for s in _get_sent(bt_server, "wifi_status") if s["phase"] == "failed"),
            None,
        )
        assert failed_msg is not None
        assert failed_msg["error_code"] == "WRONG_PASSWORD"

    @pytest.mark.asyncio
    async def test_wifi_manager_예외_처리(self, bt_server):
        """WifiManager.connect()가 예외 발생 시 failed status 전송"""
        mgr = _make_wifi_manager(
            connect_side_effect=RuntimeError("시스템 오류")
        )
        target = _MixinTarget(mgr, bt_server)

        await target._wifi_connect_task("HomeNetwork", "password")

        failed_msg = _last_sent(bt_server, "wifi_status")
        assert failed_msg is not None
        assert failed_msg["phase"] == "failed"
        assert failed_msg["error_code"] == "UNKNOWN"
        assert "시스템 오류" in failed_msg["message"]

    @pytest.mark.asyncio
    async def test_모든_status에_ssid_포함(self, target_with_wifi):
        """모든 wifi_status 메시지에 ssid 필드 포함"""
        target, bt = target_with_wifi

        await target._wifi_connect_task("HomeNetwork", "password")

        for status in _get_sent(bt, "wifi_status"):
            assert status["ssid"] == "HomeNetwork"

    @pytest.mark.asyncio
    async def test_오픈_네트워크_빈_패스워드(self, bt_server):
        """오픈 네트워크 연결 (password 빈 문자열)"""
        async def open_connect(ssid, password, status_callback):
            await status_callback("connecting", "연결 시도 중...", {})
            await status_callback("obtaining_ip", "IP 주소 획득 중...", {})
            await status_callback(
                "connected", "연결 성공", {"ip": "10.0.0.5", "internet": True}
            )

        mgr = _make_wifi_manager(connect_side_effect=open_connect)
        target = _MixinTarget(mgr, bt_server)

        await target._wifi_connect_task("OpenHotspot", "")

        connected_msg = next(
            (s for s in _get_sent(bt_server, "wifi_status") if s["phase"] == "connected"),
            None,
        )
        assert connected_msg is not None
        assert connected_msg["ip"] == "10.0.0.5"


# ─── 통합: _on_wifi_connect_request → _wifi_connect_task ───


class TestConnectRequestIntegration:

    @pytest.mark.asyncio
    async def test_요청_수신_후_전체_흐름(self, wifi_manager, bt_server):
        """연결 요청 수신부터 최종 connected status까지 전체 흐름 검증"""
        target = _MixinTarget(wifi_manager, bt_server)

        # 연결 요청
        await target._on_wifi_connect_request("HomeNetwork", "password123")

        # create_task가 실행되도록 이벤트 루프 양보
        await asyncio.sleep(0.1)

        # 1. ack 메시지 확인
        ack = _last_sent(bt_server, "wifi_connect_ack")
        assert ack is not None
        assert ack["accepted"] is True

        # 2. status 메시지들 확인
        statuses = _get_sent(bt_server, "wifi_status")
        phases = [s["phase"] for s in statuses]
        assert "connecting" in phases
        assert "connected" in phases
