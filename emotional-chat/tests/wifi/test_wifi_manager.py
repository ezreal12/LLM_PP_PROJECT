"""WifiManager 단위 테스트

nmcli subprocess를 Mock으로 대체하여 실제 Wi-Fi 환경 없이 테스트한다.
AsyncMock + patch('asyncio.create_subprocess_exec') 패턴 사용.
"""
import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from src.wifi.manager import (
    WifiManager,
    _parse_device_show,
    _parse_wifi_list,
    _signal_to_bars,
    _freq_to_band,
    _normalize_security,
    _parse_connect_error,
    _test_internet,
)


# ── 헬퍼 ──────────────────────────────────────────────────


def _make_proc_mock(stdout: str, stderr: str = "", returncode: int = 0):
    """subprocess Mock 생성 헬퍼

    asyncio.create_subprocess_exec이 반환하는 proc 객체를 Mock으로 생성.
    proc.communicate()는 (stdout_bytes, stderr_bytes) 튜플을 반환.
    """
    proc = AsyncMock()
    proc.returncode = returncode
    proc.communicate = AsyncMock(
        return_value=(
            stdout.encode("utf-8"),
            stderr.encode("utf-8"),
        )
    )
    proc.kill = MagicMock()
    return proc


# ── 파싱 함수 단위 테스트 ──────────────────────────────────


class TestParseDeviceShow:
    """_parse_device_show 파싱 함수 테스트"""

    def test_connected_device(self):
        """연결된 wlan0 디바이스 파싱"""
        output = (
            "GENERAL.HWADDR:B8:27:EB:12:34:56\n"
            "GENERAL.CONNECTION:HomeNetwork\n"
            "GENERAL.STATE:100 (connected)\n"
            "IP4.ADDRESS[1]:192.168.1.100/24\n"
        )
        result = _parse_device_show(output)
        assert result["GENERAL.HWADDR"] == "B8:27:EB:12:34:56"
        assert result["GENERAL.CONNECTION"] == "HomeNetwork"
        assert result["GENERAL.STATE"] == "100 (connected)"
        assert result["IP4.ADDRESS[1]"] == "192.168.1.100/24"

    def test_disconnected_device(self):
        """미연결 wlan0 디바이스 파싱"""
        output = (
            "GENERAL.HWADDR:B8:27:EB:12:34:56\n"
            "GENERAL.CONNECTION:--\n"
            "GENERAL.STATE:30 (disconnected)\n"
        )
        result = _parse_device_show(output)
        assert result["GENERAL.CONNECTION"] == "--"
        assert "100" not in result["GENERAL.STATE"]

    def test_empty_output(self):
        """빈 출력 처리"""
        result = _parse_device_show("")
        assert result == {}


class TestParseWifiList:
    """_parse_wifi_list 파싱 함수 테스트"""

    SAMPLE_OUTPUT = (
        "*:HomeNetwork:75:WPA2:5180 MHz\n"
        " :OfficeWifi:45:WPA2:2437 MHz\n"
        " :OpenHotspot:55::2412 MHz\n"
        " :WPA3Network:60:WPA3:5745 MHz\n"
    )

    def test_basic_parsing(self):
        """기본 파싱 결과 확인"""
        networks = _parse_wifi_list(self.SAMPLE_OUTPUT)
        assert len(networks) == 4

    def test_connected_network(self):
        """현재 연결된 네트워크 (IN-USE=*) 파싱"""
        networks = _parse_wifi_list(self.SAMPLE_OUTPUT)
        home = next(n for n in networks if n["ssid"] == "HomeNetwork")
        assert home["connected"] is True
        assert home["in_use"] is True

    def test_signal_conversion(self):
        """SIGNAL 퍼센트 → dBm 변환 확인"""
        # 75% → dBm = (75/2) - 100 = -62.5 → int = -62
        networks = _parse_wifi_list(self.SAMPLE_OUTPUT)
        home = next(n for n in networks if n["ssid"] == "HomeNetwork")
        assert home["signal"] == -62  # int((75/2) - 100)

    def test_signal_bars(self):
        """signal_bars 계산 확인"""
        # 75% → dBm -62 → bars 3 (>= -70 이상)
        networks = _parse_wifi_list(self.SAMPLE_OUTPUT)
        home = next(n for n in networks if n["ssid"] == "HomeNetwork")
        assert home["signal_bars"] == 3

    def test_open_network_security(self):
        """오픈 네트워크 보안 값 확인"""
        networks = _parse_wifi_list(self.SAMPLE_OUTPUT)
        open_net = next(n for n in networks if n["ssid"] == "OpenHotspot")
        assert open_net["security"] == "open"
        assert open_net["connected"] is False

    def test_wpa3_security(self):
        """WPA3 보안 파싱"""
        networks = _parse_wifi_list(self.SAMPLE_OUTPUT)
        wpa3 = next(n for n in networks if n["ssid"] == "WPA3Network")
        assert wpa3["security"] == "WPA3"

    def test_frequency_parsing_5ghz(self):
        """5GHz 주파수 파싱"""
        networks = _parse_wifi_list(self.SAMPLE_OUTPUT)
        home = next(n for n in networks if n["ssid"] == "HomeNetwork")
        assert home["frequency"] == "5GHz"

    def test_frequency_parsing_24ghz(self):
        """2.4GHz 주파수 파싱"""
        networks = _parse_wifi_list(self.SAMPLE_OUTPUT)
        office = next(n for n in networks if n["ssid"] == "OfficeWifi")
        assert office["frequency"] == "2.4GHz"

    def test_empty_ssid_skipped(self):
        """빈 SSID(숨겨진 네트워크) 처리 — 포함은 되지만 scan()에서 필터"""
        output = " ::30::2412 MHz\n"
        networks = _parse_wifi_list(output)
        # 파싱은 되지만 ssid가 빈 문자열
        assert networks[0]["ssid"] == ""


class TestSignalToBars:
    """_signal_to_bars 변환 함수 테스트"""

    def test_excellent_signal(self):
        """100% → dBm -50 → 4 bars"""
        assert _signal_to_bars(100) == 4

    def test_good_signal(self):
        """80% → dBm -60 → 4 bars (경계값)"""
        assert _signal_to_bars(80) == 4

    def test_medium_signal(self):
        """60% → dBm -70 → 3 bars (경계값)"""
        assert _signal_to_bars(60) == 3

    def test_weak_signal(self):
        """40% → dBm -80 → 2 bars (경계값)"""
        assert _signal_to_bars(40) == 2

    def test_very_weak_signal(self):
        """20% → dBm -90 → 1 bar"""
        assert _signal_to_bars(20) == 1

    def test_zero_signal(self):
        """0% → dBm -100 → 1 bar"""
        assert _signal_to_bars(0) == 1


class TestFreqToBand:
    """_freq_to_band 변환 함수 테스트"""

    def test_5ghz(self):
        assert _freq_to_band("5180 MHz") == "5GHz"

    def test_24ghz(self):
        assert _freq_to_band("2437 MHz") == "2.4GHz"

    def test_6ghz(self):
        assert _freq_to_band("6000 MHz") == "6GHz"

    def test_invalid(self):
        assert _freq_to_band("") == ""
        assert _freq_to_band("unknown") == ""


class TestNormalizeSecurity:
    """_normalize_security 함수 테스트"""

    def test_open(self):
        assert _normalize_security("") == "open"
        assert _normalize_security("--") == "open"

    def test_wpa2(self):
        assert _normalize_security("WPA2") == "WPA2"
        assert _normalize_security("WPA1 WPA2") == "WPA2"

    def test_wpa3_priority(self):
        """WPA2+WPA3 혼합 시 WPA3 우선"""
        assert _normalize_security("WPA2 WPA3") == "WPA3"

    def test_wpa(self):
        assert _normalize_security("WPA") == "WPA"


class TestParseConnectError:
    """_parse_connect_error 에러 파싱 테스트"""

    def test_success(self):
        assert _parse_connect_error("device 'wlan0' successfully activated") == ""

    def test_wrong_password(self):
        assert _parse_connect_error("secrets were required, but not provided") == "WRONG_PASSWORD"

    def test_ssid_not_found(self):
        assert _parse_connect_error("no network with ssid 'mywifi' found") == "SSID_NOT_FOUND"

    def test_dhcp_failed(self):
        assert _parse_connect_error("dhcp configuration failed") == "DHCP_FAILED"

    def test_timeout(self):
        assert _parse_connect_error("connection timeout exceeded") == "TIMEOUT"

    def test_auth_failed(self):
        assert _parse_connect_error("error: connection activation failed") == "AUTH_FAILED"


# ── WifiManager 통합 테스트 ──────────────────────────────


class TestGetDeviceInfo:
    """WifiManager.get_device_info() 테스트"""

    @pytest.mark.asyncio
    async def test_connected_wifi(self):
        """Wi-Fi 연결된 상태 정보 반환"""
        device_show_output = (
            "GENERAL.HWADDR:B8:27:EB:12:34:56\n"
            "GENERAL.CONNECTION:HomeNetwork\n"
            "GENERAL.STATE:100 (connected)\n"
            "IP4.ADDRESS[1]:192.168.1.100/24\n"
        )
        wifi_list_output = (
            "*:HomeNetwork:75:WPA2:5180 MHz\n"
        )

        async def fake_create_subprocess(*args, **kwargs):
            cmd = list(args)
            if "show" in cmd:
                if "IP4.ADDRESS" in cmd:
                    # _get_ip_address 호출 시 (IP만 조회)
                    return _make_proc_mock(
                        "IP4.ADDRESS[1]:192.168.1.100/24\n"
                    )
                return _make_proc_mock(device_show_output)
            elif "list" in cmd:
                return _make_proc_mock(wifi_list_output)
            return _make_proc_mock("")

        with patch("asyncio.create_subprocess_exec", side_effect=fake_create_subprocess):
            with patch("socket.gethostname", return_value="emotionalchat"):
                wm = WifiManager()
                info = await wm.get_device_info()

        assert info["wifi_connected"] is True
        assert info["ssid"] == "HomeNetwork"
        assert info["ip"] == "192.168.1.100"
        assert info["mac"] == "B8:27:EB:12:34:56"
        assert info["hostname"] == "emotionalchat"
        assert info["security"] == "WPA2"
        assert info["frequency"] == "5GHz"
        assert info["signal"] < 0  # dBm 값은 음수

    @pytest.mark.asyncio
    async def test_disconnected_wifi(self):
        """Wi-Fi 미연결 상태 — 빈값 반환"""
        device_show_output = (
            "GENERAL.HWADDR:B8:27:EB:12:34:56\n"
            "GENERAL.CONNECTION:--\n"
            "GENERAL.STATE:30 (disconnected)\n"
        )

        async def fake_create_subprocess(*args, **kwargs):
            return _make_proc_mock(device_show_output)

        with patch("asyncio.create_subprocess_exec", side_effect=fake_create_subprocess):
            with patch("socket.gethostname", return_value="emotionalchat"):
                wm = WifiManager()
                info = await wm.get_device_info()

        assert info["wifi_connected"] is False
        assert info["ssid"] == ""
        assert info["ip"] == ""
        assert info["signal"] == 0
        assert info["mac"] == "B8:27:EB:12:34:56"

    @pytest.mark.asyncio
    async def test_nmcli_failure_graceful(self):
        """nmcli 실패 시 graceful degradation"""
        async def fake_create_subprocess(*args, **kwargs):
            raise OSError("nmcli not found")

        with patch("asyncio.create_subprocess_exec", side_effect=fake_create_subprocess):
            with patch("socket.gethostname", return_value=""):
                wm = WifiManager()
                info = await wm.get_device_info()

        # 예외 없이 기본값 반환
        assert info["wifi_connected"] is False
        assert info["ssid"] == ""


class TestScan:
    """WifiManager.scan() 테스트"""

    SCAN_OUTPUT = (
        "*:HomeNetwork:75:WPA2:5180 MHz\n"
        " :OfficeWifi:45:WPA2:2437 MHz\n"
        " :OpenHotspot:55::2412 MHz\n"
        " :WeakSignal:15:WPA2:2462 MHz\n"
    )

    @pytest.mark.asyncio
    async def test_scan_returns_sorted_networks(self):
        """스캔 결과가 신호 강도 내림차순으로 정렬됨"""
        async def fake_create_subprocess(*args, **kwargs):
            return _make_proc_mock(self.SCAN_OUTPUT)

        with patch("asyncio.create_subprocess_exec", side_effect=fake_create_subprocess):
            wm = WifiManager()
            networks = await wm.scan()

        assert len(networks) == 4
        # 신호 강도 내림차순 확인
        signals = [n["signal"] for n in networks]
        assert signals == sorted(signals, reverse=True)

    @pytest.mark.asyncio
    async def test_scan_deduplicates_ssid(self):
        """같은 SSID의 중복 AP는 신호 강한 것만 유지"""
        output = (
            " :HomeNetwork:75:WPA2:5180 MHz\n"
            " :HomeNetwork:40:WPA2:2437 MHz\n"  # 동일 SSID, 약한 신호
        )

        async def fake_create_subprocess(*args, **kwargs):
            return _make_proc_mock(output)

        with patch("asyncio.create_subprocess_exec", side_effect=fake_create_subprocess):
            wm = WifiManager()
            networks = await wm.scan()

        assert len(networks) == 1
        # 강한 신호(75%) 유지
        assert networks[0]["ssid"] == "HomeNetwork"
        assert networks[0]["signal"] == int((75 / 2) - 100)

    @pytest.mark.asyncio
    async def test_scan_excludes_empty_ssid(self):
        """빈 SSID(숨겨진 네트워크) 제외"""
        output = (
            " :HomeNetwork:75:WPA2:5180 MHz\n"
            " ::30::2412 MHz\n"  # 숨겨진 네트워크
        )

        async def fake_create_subprocess(*args, **kwargs):
            return _make_proc_mock(output)

        with patch("asyncio.create_subprocess_exec", side_effect=fake_create_subprocess):
            wm = WifiManager()
            networks = await wm.scan()

        assert len(networks) == 1
        assert networks[0]["ssid"] == "HomeNetwork"

    @pytest.mark.asyncio
    async def test_scan_max_30_results(self):
        """최대 30개 결과 제한"""
        # 35개 네트워크 생성
        lines = [f" :Network{i}:{70 - i}:WPA2:2437 MHz\n" for i in range(35)]
        output = "".join(lines)

        async def fake_create_subprocess(*args, **kwargs):
            return _make_proc_mock(output)

        with patch("asyncio.create_subprocess_exec", side_effect=fake_create_subprocess):
            wm = WifiManager()
            networks = await wm.scan()

        assert len(networks) == 30

    @pytest.mark.asyncio
    async def test_scan_timeout_raises(self):
        """스캔 타임아웃 시 RuntimeError"""
        async def fake_create_subprocess(*args, **kwargs):
            proc = AsyncMock()
            proc.communicate = AsyncMock(side_effect=asyncio.TimeoutError())
            proc.kill = MagicMock()
            return proc

        # wait_for가 TimeoutError를 발생시키도록 mock
        with patch("asyncio.create_subprocess_exec") as mock_exec:
            with patch("asyncio.wait_for", side_effect=asyncio.TimeoutError()):
                wm = WifiManager()
                with pytest.raises(RuntimeError, match="타임아웃"):
                    await wm.scan()

    @pytest.mark.asyncio
    async def test_scan_result_fields(self):
        """스캔 결과 각 항목의 필드 구조 확인"""
        async def fake_create_subprocess(*args, **kwargs):
            return _make_proc_mock(self.SCAN_OUTPUT)

        with patch("asyncio.create_subprocess_exec", side_effect=fake_create_subprocess):
            wm = WifiManager()
            networks = await wm.scan()

        required_fields = {"ssid", "signal", "signal_bars", "security", "frequency", "connected"}
        for net in networks:
            assert required_fields.issubset(net.keys()), f"필드 누락: {net}"
            assert isinstance(net["signal"], int)
            assert 1 <= net["signal_bars"] <= 4
            assert net["security"] in ("open", "WPA", "WPA2", "WPA3")
            assert net["frequency"] in ("2.4GHz", "5GHz", "6GHz", "")
            assert isinstance(net["connected"], bool)


class TestConnect:
    """WifiManager.connect() 테스트"""

    @pytest.mark.asyncio
    async def test_connect_success(self):
        """정상 연결 성공 시나리오"""
        connect_output = "Device 'wlan0' successfully activated with '...'"
        ip_output = "IP4.ADDRESS[1]:192.168.1.100/24\n"

        async def fake_create_subprocess(*args, **kwargs):
            cmd = list(args)
            if "connect" in cmd:
                return _make_proc_mock(connect_output)
            elif "curl" in cmd:
                return _make_proc_mock("200")
            else:
                return _make_proc_mock(ip_output)

        callbacks = []

        async def mock_callback(phase: str, message: str, extra: dict):
            callbacks.append({"phase": phase, "message": message, "extra": extra})

        with patch("asyncio.create_subprocess_exec", side_effect=fake_create_subprocess):
            wm = WifiManager()
            await wm.connect("HomeNetwork", "password123", mock_callback)
            # create_task가 완료될 때까지 대기
            await asyncio.sleep(0.1)

        # 콜백 phase 순서 확인
        phases = [c["phase"] for c in callbacks]
        assert "connecting" in phases
        assert "authenticating" in phases
        assert "obtaining_ip" in phases
        assert "testing_internet" in phases
        assert "connected" in phases

        # 최종 connected 콜백 확인
        final = next(c for c in callbacks if c["phase"] == "connected")
        assert final["extra"]["ip"] == "192.168.1.100"
        assert final["extra"]["internet"] is True

    @pytest.mark.asyncio
    async def test_connect_wrong_password(self):
        """잘못된 비밀번호 시나리오"""
        connect_output = "Error: Secrets were required, but not provided."

        async def fake_create_subprocess(*args, **kwargs):
            return _make_proc_mock("", connect_output)

        callbacks = []

        async def mock_callback(phase: str, message: str, extra: dict):
            callbacks.append({"phase": phase, "message": message, "extra": extra})

        with patch("asyncio.create_subprocess_exec", side_effect=fake_create_subprocess):
            wm = WifiManager()
            await wm.connect("HomeNetwork", "wrongpassword", mock_callback)
            await asyncio.sleep(0.1)

        final = next(c for c in callbacks if c["phase"] == "failed")
        assert final["extra"]["error_code"] == "WRONG_PASSWORD"

    @pytest.mark.asyncio
    async def test_connect_open_network(self):
        """오픈 네트워크 (비밀번호 없음) 연결"""
        connect_output = "Device 'wlan0' successfully activated with '...'"
        ip_output = "IP4.ADDRESS[1]:10.0.0.50/24\n"

        async def fake_create_subprocess(*args, **kwargs):
            cmd = list(args)
            if "connect" in cmd:
                # 비밀번호 파라미터가 없어야 함
                assert "password" not in cmd
                return _make_proc_mock(connect_output)
            elif "curl" in cmd:
                return _make_proc_mock("204")
            else:
                return _make_proc_mock(ip_output)

        callbacks = []

        async def mock_callback(phase, message, extra):
            callbacks.append({"phase": phase, "extra": extra})

        with patch("asyncio.create_subprocess_exec", side_effect=fake_create_subprocess):
            wm = WifiManager()
            await wm.connect("OpenHotspot", "", mock_callback)
            await asyncio.sleep(0.1)

        final = next(c for c in callbacks if c["phase"] == "connected")
        assert final["extra"]["ip"] == "10.0.0.50"

    @pytest.mark.asyncio
    async def test_connect_ssid_not_found(self):
        """존재하지 않는 SSID 연결 시도"""
        connect_output = "Error: No network with SSID 'NonExistentNetwork' found."

        async def fake_create_subprocess(*args, **kwargs):
            return _make_proc_mock("", connect_output)

        callbacks = []

        async def mock_callback(phase, message, extra):
            callbacks.append({"phase": phase, "extra": extra})

        with patch("asyncio.create_subprocess_exec", side_effect=fake_create_subprocess):
            wm = WifiManager()
            await wm.connect("NonExistentNetwork", "", mock_callback)
            await asyncio.sleep(0.1)

        final = next(c for c in callbacks if c["phase"] == "failed")
        assert final["extra"]["error_code"] == "SSID_NOT_FOUND"

    @pytest.mark.asyncio
    async def test_connect_timeout(self):
        """연결 타임아웃 시나리오"""
        callbacks = []

        async def mock_callback(phase, message, extra):
            callbacks.append({"phase": phase, "extra": extra})

        with patch("asyncio.create_subprocess_exec"):
            with patch("asyncio.wait_for", side_effect=asyncio.TimeoutError()):
                wm = WifiManager()
                await wm.connect("HomeNetwork", "password123", mock_callback)
                await asyncio.sleep(0.1)

        final = next(c for c in callbacks if c["phase"] == "failed")
        assert final["extra"]["error_code"] == "TIMEOUT"

    @pytest.mark.asyncio
    async def test_connect_empty_ssid(self):
        """빈 SSID로 연결 시도 — 즉시 실패"""
        callbacks = []

        async def mock_callback(phase, message, extra):
            callbacks.append({"phase": phase, "extra": extra})

        wm = WifiManager()
        await wm.connect("", "password", mock_callback)

        # nmcli 호출 없이 즉시 실패
        assert len(callbacks) == 1
        assert callbacks[0]["phase"] == "failed"
        assert callbacks[0]["extra"]["error_code"] == "SSID_NOT_FOUND"

    @pytest.mark.asyncio
    async def test_connect_internet_unavailable(self):
        """Wi-Fi 연결 성공이나 인터넷 불가 시나리오"""
        connect_output = "Device 'wlan0' successfully activated with '...'"
        ip_output = "IP4.ADDRESS[1]:192.168.1.100/24\n"

        async def fake_create_subprocess(*args, **kwargs):
            cmd = list(args)
            if "connect" in cmd:
                return _make_proc_mock(connect_output)
            elif "curl" in cmd:
                return _make_proc_mock("000")  # 연결 실패
            else:
                return _make_proc_mock(ip_output)

        callbacks = []

        async def mock_callback(phase, message, extra):
            callbacks.append({"phase": phase, "extra": extra})

        with patch("asyncio.create_subprocess_exec", side_effect=fake_create_subprocess):
            wm = WifiManager()
            await wm.connect("HomeNetwork", "password123", mock_callback)
            await asyncio.sleep(0.1)

        final = next(c for c in callbacks if c["phase"] == "connected")
        assert final["extra"]["internet"] is False
        assert final["extra"]["ip"] == "192.168.1.100"

    @pytest.mark.asyncio
    async def test_connect_nonblocking(self):
        """connect()는 즉시 반환 (논블로킹 확인)"""
        slow_proc = AsyncMock()
        slow_proc.communicate = AsyncMock(
            side_effect=lambda: asyncio.sleep(5)  # 5초 지연
        )
        slow_proc.kill = MagicMock()

        async def mock_callback(phase, message, extra):
            pass

        with patch("asyncio.create_subprocess_exec", return_value=slow_proc):
            wm = WifiManager()
            import time
            start = time.monotonic()
            await wm.connect("HomeNetwork", "password", mock_callback)
            elapsed = time.monotonic() - start

        # connect()는 즉시 반환되어야 함 (0.1초 미만)
        assert elapsed < 0.1


class TestInternetTest:
    """_test_internet() 함수 테스트"""

    @pytest.mark.asyncio
    async def test_internet_available_200(self):
        """HTTP 200 응답 시 인터넷 사용 가능"""
        async def fake_create_subprocess(*args, **kwargs):
            return _make_proc_mock("200")

        with patch("asyncio.create_subprocess_exec", side_effect=fake_create_subprocess):
            result = await _test_internet()

        assert result is True

    @pytest.mark.asyncio
    async def test_internet_available_204(self):
        """HTTP 204 응답 시 인터넷 사용 가능 (Ubuntu connectivity check 정상 응답)"""
        async def fake_create_subprocess(*args, **kwargs):
            return _make_proc_mock("204")

        with patch("asyncio.create_subprocess_exec", side_effect=fake_create_subprocess):
            result = await _test_internet()

        assert result is True

    @pytest.mark.asyncio
    async def test_internet_unavailable(self):
        """HTTP 000 응답 시 인터넷 사용 불가"""
        async def fake_create_subprocess(*args, **kwargs):
            return _make_proc_mock("000")

        with patch("asyncio.create_subprocess_exec", side_effect=fake_create_subprocess):
            result = await _test_internet()

        assert result is False

    @pytest.mark.asyncio
    async def test_internet_timeout(self):
        """curl 타임아웃 시 False 반환"""
        with patch("asyncio.create_subprocess_exec"):
            with patch("asyncio.wait_for", side_effect=asyncio.TimeoutError()):
                result = await _test_internet()

        assert result is False
