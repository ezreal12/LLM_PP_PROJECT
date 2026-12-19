"""S2 팀 블루투스 Wi-Fi 프로토콜 확장 테스트

검증 항목:
1. MessageType 신규 상수 값 확인
2. make_wifi_device_info() 출력 형식 확인
3. make_wifi_scan_result() 출력 형식 확인
4. make_wifi_connect_ack() 출력 형식 확인
5. make_wifi_status() 기본 및 추가 필드 확인
6. MessageHandler — wifi_scan_request 라우팅 확인
7. MessageHandler — wifi_connect_request 라우팅 확인
8. MessageHandler — ssid 없는 wifi_connect_request 무시 확인
9. MessageHandler — 콜백 미등록 시 정상 처리 확인
"""
import pytest
from unittest.mock import AsyncMock

from src.bluetooth.protocol import MessageType, MessageProtocol
from src.bluetooth.handler import MessageHandler


# ── 헬퍼 ─────────────────────────────────────────────────────────────────────

def make_handler(
    on_wifi_scan_request=None,
    on_wifi_connect_request=None,
) -> MessageHandler:
    """최소 필수 콜백만 채운 MessageHandler 생성 헬퍼"""
    noop = AsyncMock()
    return MessageHandler(
        on_setting=noop,
        on_mic_control=noop,
        on_chat=noop,
        on_wifi_config=noop,
        on_status_request=noop,
        on_settings_request=noop,
        on_pong=noop,
        on_wifi_scan_request=on_wifi_scan_request,
        on_wifi_connect_request=on_wifi_connect_request,
    )


# ── 1. MessageType 상수 ───────────────────────────────────────────────────────

class TestMessageTypeConstants:
    def test_wifi_scan_request_value(self):
        assert MessageType.WIFI_SCAN_REQUEST == "wifi_scan_request"

    def test_wifi_connect_request_value(self):
        assert MessageType.WIFI_CONNECT_REQUEST == "wifi_connect_request"

    def test_wifi_device_info_value(self):
        assert MessageType.WIFI_DEVICE_INFO == "wifi_device_info"

    def test_wifi_scan_result_value(self):
        assert MessageType.WIFI_SCAN_RESULT == "wifi_scan_result"

    def test_wifi_connect_ack_value(self):
        assert MessageType.WIFI_CONNECT_ACK == "wifi_connect_ack"

    def test_wifi_status_value(self):
        assert MessageType.WIFI_STATUS == "wifi_status"

    def test_existing_constants_unchanged(self):
        """기존 상수가 변경되지 않았음을 확인"""
        assert MessageType.SETTING == "setting"
        assert MessageType.WIFI_CONFIG == "wifi_config"
        assert MessageType.PING == "ping"
        assert MessageType.PONG == "pong"


# ── 2. make_wifi_device_info ─────────────────────────────────────────────────

class TestMakeWifiDeviceInfo:
    def _full_info(self) -> dict:
        return {
            "wifi_connected": True,
            "ssid": "HomeNetwork",
            "ip": "192.168.1.100",
            "signal": -52,
            "security": "WPA2",
            "frequency": "5GHz",
            "hostname": "emotionalchat",
            "mac": "B8:27:EB:xx:xx:xx",
        }

    def test_type_field(self):
        result = MessageProtocol.make_wifi_device_info(self._full_info())
        assert result["type"] == "wifi_device_info"

    def test_all_fields_present(self):
        result = MessageProtocol.make_wifi_device_info(self._full_info())
        for key in ("wifi_connected", "ssid", "ip", "signal",
                    "security", "frequency", "hostname", "mac"):
            assert key in result

    def test_values_mapped_correctly(self):
        result = MessageProtocol.make_wifi_device_info(self._full_info())
        assert result["wifi_connected"] is True
        assert result["ssid"] == "HomeNetwork"
        assert result["ip"] == "192.168.1.100"
        assert result["signal"] == -52
        assert result["security"] == "WPA2"
        assert result["frequency"] == "5GHz"
        assert result["hostname"] == "emotionalchat"
        assert result["mac"] == "B8:27:EB:xx:xx:xx"

    def test_missing_fields_use_defaults(self):
        """빈 dict 입력 시 기본값 사용"""
        result = MessageProtocol.make_wifi_device_info({})
        assert result["wifi_connected"] is False
        assert result["ssid"] == ""
        assert result["ip"] == ""
        assert result["signal"] == 0
        assert result["security"] == ""
        assert result["frequency"] == ""
        assert result["hostname"] == ""
        assert result["mac"] == ""

    def test_wifi_disconnected_info(self):
        """Wi-Fi 미연결 상태 정보"""
        info = {
            "wifi_connected": False,
            "ssid": "",
            "ip": "",
            "signal": 0,
            "security": "",
            "frequency": "",
            "hostname": "emotionalchat",
            "mac": "B8:27:EB:xx:xx:xx",
        }
        result = MessageProtocol.make_wifi_device_info(info)
        assert result["wifi_connected"] is False
        assert result["ssid"] == ""


# ── 3. make_wifi_scan_result ──────────────────────────────────────────────────

class TestMakeWifiScanResult:
    def _sample_networks(self) -> list:
        return [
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

    def test_type_field(self):
        result = MessageProtocol.make_wifi_scan_result(self._sample_networks())
        assert result["type"] == "wifi_scan_result"

    def test_networks_field_is_list(self):
        result = MessageProtocol.make_wifi_scan_result(self._sample_networks())
        assert isinstance(result["networks"], list)

    def test_networks_count(self):
        result = MessageProtocol.make_wifi_scan_result(self._sample_networks())
        assert len(result["networks"]) == 2

    def test_network_item_structure(self):
        result = MessageProtocol.make_wifi_scan_result(self._sample_networks())
        item = result["networks"][0]
        for key in ("ssid", "signal", "signal_bars", "security", "frequency", "connected"):
            assert key in item

    def test_empty_networks(self):
        """스캔 결과 없을 때 빈 리스트"""
        result = MessageProtocol.make_wifi_scan_result([])
        assert result["networks"] == []

    def test_open_network_security(self):
        networks = [{"ssid": "OpenSpot", "signal": -60, "signal_bars": 3,
                     "security": "open", "frequency": "2.4GHz", "connected": False}]
        result = MessageProtocol.make_wifi_scan_result(networks)
        assert result["networks"][0]["security"] == "open"


# ── 4. make_wifi_connect_ack ──────────────────────────────────────────────────

class TestMakeWifiConnectAck:
    def test_type_field(self):
        result = MessageProtocol.make_wifi_connect_ack("HomeNetwork", True)
        assert result["type"] == "wifi_connect_ack"

    def test_ssid_field(self):
        result = MessageProtocol.make_wifi_connect_ack("HomeNetwork", True)
        assert result["ssid"] == "HomeNetwork"

    def test_accepted_true(self):
        result = MessageProtocol.make_wifi_connect_ack("HomeNetwork", True)
        assert result["accepted"] is True

    def test_accepted_false(self):
        result = MessageProtocol.make_wifi_connect_ack("", False)
        assert result["accepted"] is False


# ── 5. make_wifi_status ───────────────────────────────────────────────────────

class TestMakeWifiStatus:
    def test_type_field(self):
        result = MessageProtocol.make_wifi_status("Net", "connecting", "연결 중")
        assert result["type"] == "wifi_status"

    def test_base_fields(self):
        result = MessageProtocol.make_wifi_status("Net", "connecting", "연결 중")
        assert result["ssid"] == "Net"
        assert result["phase"] == "connecting"
        assert result["message"] == "연결 중"

    def test_connected_phase_with_extra(self):
        result = MessageProtocol.make_wifi_status(
            "Net", "connected", "연결 성공",
            ip="192.168.1.100", internet=True
        )
        assert result["phase"] == "connected"
        assert result["ip"] == "192.168.1.100"
        assert result["internet"] is True

    def test_failed_phase_with_error_code(self):
        result = MessageProtocol.make_wifi_status(
            "Net", "failed", "비밀번호 오류",
            error_code="WRONG_PASSWORD"
        )
        assert result["phase"] == "failed"
        assert result["error_code"] == "WRONG_PASSWORD"

    def test_no_extra_fields_in_base_phases(self):
        """추가 필드 없는 단계에서는 extra 키가 없어야 함"""
        result = MessageProtocol.make_wifi_status("Net", "scanning", "스캔 중")
        assert "ip" not in result
        assert "internet" not in result
        assert "error_code" not in result

    @pytest.mark.parametrize("phase", [
        "scanning", "connecting", "authenticating",
        "obtaining_ip", "testing_internet", "connected", "failed", "disconnected"
    ])
    def test_all_valid_phases(self, phase):
        """MASTER-PLAN에 정의된 모든 phase 값 생성 가능"""
        result = MessageProtocol.make_wifi_status("Net", phase, "메시지")
        assert result["phase"] == phase


# ── 6-9. MessageHandler 라우팅 ────────────────────────────────────────────────

class TestMessageHandlerWifiRouting:
    @pytest.mark.asyncio
    async def test_wifi_scan_request_routes_to_callback(self):
        """wifi_scan_request 수신 시 on_wifi_scan_request 콜백 호출"""
        mock_cb = AsyncMock()
        handler = make_handler(on_wifi_scan_request=mock_cb)

        await handler.handle({"type": "wifi_scan_request"})

        mock_cb.assert_awaited_once_with()

    @pytest.mark.asyncio
    async def test_wifi_connect_request_routes_to_callback(self):
        """wifi_connect_request 수신 시 on_wifi_connect_request 콜백 호출"""
        mock_cb = AsyncMock()
        handler = make_handler(on_wifi_connect_request=mock_cb)

        await handler.handle({
            "type": "wifi_connect_request",
            "ssid": "HomeNetwork",
            "password": "secret123",
        })

        mock_cb.assert_awaited_once_with("HomeNetwork", "secret123")

    @pytest.mark.asyncio
    async def test_wifi_connect_request_empty_password(self):
        """오픈 네트워크 — password 필드 생략 시 빈 문자열로 전달"""
        mock_cb = AsyncMock()
        handler = make_handler(on_wifi_connect_request=mock_cb)

        await handler.handle({
            "type": "wifi_connect_request",
            "ssid": "OpenHotspot",
        })

        mock_cb.assert_awaited_once_with("OpenHotspot", "")

    @pytest.mark.asyncio
    async def test_wifi_connect_request_missing_ssid_ignored(self):
        """ssid 없는 wifi_connect_request는 콜백 미호출"""
        mock_cb = AsyncMock()
        handler = make_handler(on_wifi_connect_request=mock_cb)

        await handler.handle({"type": "wifi_connect_request", "password": "pw"})

        mock_cb.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_wifi_scan_request_no_callback_no_error(self):
        """on_wifi_scan_request 미등록 시 예외 없이 처리"""
        handler = make_handler(on_wifi_scan_request=None)
        # 예외가 발생하지 않으면 테스트 통과
        await handler.handle({"type": "wifi_scan_request"})

    @pytest.mark.asyncio
    async def test_wifi_connect_request_no_callback_no_error(self):
        """on_wifi_connect_request 미등록 시 예외 없이 처리"""
        handler = make_handler(on_wifi_connect_request=None)
        await handler.handle({
            "type": "wifi_connect_request",
            "ssid": "Net",
            "password": "pw",
        })

    @pytest.mark.asyncio
    async def test_existing_handlers_still_work(self):
        """기존 wifi_config 핸들러가 영향받지 않음"""
        wifi_config_cb = AsyncMock()
        noop = AsyncMock()
        handler = MessageHandler(
            on_setting=noop,
            on_mic_control=noop,
            on_chat=noop,
            on_wifi_config=wifi_config_cb,
            on_status_request=noop,
            on_settings_request=noop,
        )

        await handler.handle({
            "type": "wifi_config",
            "ssid": "MyWifi",
            "password": "pw",
        })

        wifi_config_cb.assert_awaited_once_with("MyWifi", "pw")

    @pytest.mark.asyncio
    async def test_encode_decode_roundtrip_wifi_device_info(self):
        """make_wifi_device_info 결과를 encode/decode 해도 동일한 구조 유지"""
        proto = MessageProtocol()
        info = {
            "wifi_connected": True,
            "ssid": "TestNet",
            "ip": "10.0.0.1",
            "signal": -60,
            "security": "WPA3",
            "frequency": "5GHz",
            "hostname": "rpi",
            "mac": "AA:BB:CC:DD:EE:FF",
        }
        msg = MessageProtocol.make_wifi_device_info(info)
        encoded = proto.encode(msg)
        decoded = proto.decode(encoded)

        assert decoded is not None
        assert decoded["type"] == "wifi_device_info"
        assert decoded["ssid"] == "TestNet"
        assert decoded["wifi_connected"] is True

    @pytest.mark.asyncio
    async def test_encode_decode_roundtrip_wifi_status_failed(self):
        """make_wifi_status(failed) 결과를 encode/decode 해도 error_code 유지"""
        proto = MessageProtocol()
        msg = MessageProtocol.make_wifi_status(
            "Net", "failed", "비밀번호 오류", error_code="WRONG_PASSWORD"
        )
        encoded = proto.encode(msg)
        decoded = proto.decode(encoded)

        assert decoded is not None
        assert decoded["phase"] == "failed"
        assert decoded["error_code"] == "WRONG_PASSWORD"
