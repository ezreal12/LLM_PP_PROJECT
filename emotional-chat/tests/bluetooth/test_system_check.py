"""블루투스 시스템 전제조건 검증 테스트"""
import pytest
from unittest.mock import patch, MagicMock

from src.bluetooth.system_check import (
    check_dbus_available,
    check_dbus_next_installed,
    check_firmware_exists,
    check_mac_address,
    preflight_check,
    FIRMWARE_PATH,
    DUMMY_MAC,
)


def test_check_dbus_next_installed():
    """dbus-next 패키지가 설치되어 있으면 True"""
    result = check_dbus_next_installed()
    # 테스트 환경에서 dbus-next가 설치되어 있어야 함 (Task 1에서 설치)
    assert result is True


def test_check_dbus_next_not_installed():
    """dbus-next 패키지가 없으면 False"""
    with patch.dict("sys.modules", {"dbus_next": None}):
        # import 실패를 시뮬레이션
        with patch("builtins.__import__", side_effect=ImportError("No module")):
            result = check_dbus_next_installed()
            assert result is False


def test_check_dbus_available_success():
    """D-Bus 시스템 버스 접근 가능"""
    mock_result = MagicMock()
    mock_result.returncode = 0
    with patch("subprocess.run", return_value=mock_result):
        assert check_dbus_available() is True


def test_check_dbus_available_failure():
    """D-Bus 시스템 버스 접근 불가"""
    mock_result = MagicMock()
    mock_result.returncode = 1
    with patch("subprocess.run", return_value=mock_result):
        assert check_dbus_available() is False


def test_preflight_check_returns_tuple():
    """preflight_check이 (bool, list) 튜플 반환"""
    passed, issues = preflight_check()
    assert isinstance(passed, bool)
    assert isinstance(issues, list)


# ===== check_firmware_exists 테스트 =====


def test_check_firmware_exists_true():
    """펌웨어 파일이 존재하면 True"""
    with patch("os.path.isfile", return_value=True):
        assert check_firmware_exists() is True


def test_check_firmware_exists_false():
    """펌웨어 파일이 없으면 False"""
    with patch("os.path.isfile", return_value=False):
        assert check_firmware_exists() is False


def test_check_firmware_exists_checks_correct_path():
    """check_firmware_exists가 FIRMWARE_PATH를 확인하는지 검증"""
    with patch("os.path.isfile") as mock_isfile:
        mock_isfile.return_value = True
        check_firmware_exists()
        mock_isfile.assert_called_with(FIRMWARE_PATH)


# ===== check_mac_address 테스트 =====


def test_check_mac_valid():
    """실제 MAC 주소면 True"""
    mock_result = MagicMock()
    mock_result.returncode = 0
    mock_result.stdout = (
        "hci0:   Type: Primary  Bus: UART\n"
        "        BD Address: DC:A6:32:12:34:56  ACL MTU: 1021:8  SCO MTU: 64:1\n"
        "        UP RUNNING\n"
    )
    with patch("subprocess.run", return_value=mock_result):
        assert check_mac_address() is True


def test_check_mac_dummy():
    """더미 MAC(AA:AA:AA:AA:AA:AA)이면 False"""
    mock_result = MagicMock()
    mock_result.returncode = 0
    mock_result.stdout = (
        "hci0:   Type: Primary  Bus: UART\n"
        "        BD Address: AA:AA:AA:AA:AA:AA  ACL MTU: 1021:8  SCO MTU: 64:1\n"
        "        UP RUNNING\n"
    )
    with patch("subprocess.run", return_value=mock_result):
        assert check_mac_address() is False


def test_check_mac_hciconfig_fail():
    """hciconfig 실패 시 False"""
    mock_result = MagicMock()
    mock_result.returncode = 1
    mock_result.stdout = ""
    with patch("subprocess.run", return_value=mock_result):
        assert check_mac_address() is False


def test_check_mac_no_address_in_output():
    """hciconfig 출력에 MAC 주소가 없으면 False"""
    mock_result = MagicMock()
    mock_result.returncode = 0
    mock_result.stdout = "hci0:   Type: Primary  Bus: UART\n        UP RUNNING\n"
    with patch("subprocess.run", return_value=mock_result):
        assert check_mac_address() is False


def test_check_mac_timeout():
    """hciconfig 타임아웃 시 False"""
    import subprocess
    with patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="hciconfig", timeout=5)):
        assert check_mac_address() is False


def test_check_mac_hciconfig_not_found():
    """hciconfig 명령어가 없으면 False"""
    with patch("subprocess.run", side_effect=FileNotFoundError):
        assert check_mac_address() is False


# ===== preflight_check 통합 테스트: 펌웨어 + MAC =====


def test_preflight_check_detects_missing_firmware():
    """펌웨어 파일 없으면 이슈 목록에 포함"""
    with patch("src.bluetooth.system_check.check_firmware_exists", return_value=False), \
         patch("src.bluetooth.system_check.check_dbus_next_installed", return_value=True), \
         patch("src.bluetooth.system_check.check_rfcomm_module", return_value=True), \
         patch("src.bluetooth.system_check.check_bluetoothd", return_value=True), \
         patch("src.bluetooth.system_check.check_hci_adapter", return_value=True), \
         patch("src.bluetooth.system_check.check_mac_address", return_value=True), \
         patch("src.bluetooth.system_check.check_dbus_available", return_value=True):
        passed, issues = preflight_check()
        assert passed is False
        assert any("펌웨어" in i for i in issues)


def test_preflight_check_detects_dummy_mac():
    """더미 MAC이면 이슈 목록에 포함"""
    with patch("src.bluetooth.system_check.check_firmware_exists", return_value=True), \
         patch("src.bluetooth.system_check.check_dbus_next_installed", return_value=True), \
         patch("src.bluetooth.system_check.check_rfcomm_module", return_value=True), \
         patch("src.bluetooth.system_check.check_bluetoothd", return_value=True), \
         patch("src.bluetooth.system_check.check_hci_adapter", return_value=True), \
         patch("src.bluetooth.system_check.check_mac_address", return_value=False), \
         patch("src.bluetooth.system_check.check_dbus_available", return_value=True):
        passed, issues = preflight_check()
        assert passed is False
        assert any("MAC" in i for i in issues)
