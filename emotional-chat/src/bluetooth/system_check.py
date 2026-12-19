"""블루투스 시스템 전제조건 검증 모듈

RFCOMM 커널 모듈, BlueZ 데몬, HCI 어댑터 등
블루투스 서버 시작 전 필요한 시스템 진단을 수행한다.
"""
import logging
import os
import re
import subprocess
import time

logger = logging.getLogger(__name__)

FIRMWARE_PATH = "/lib/firmware/brcm/BCM4345C0.hcd"
FIRMWARE_SYMLINK_PATH = "/lib/firmware/brcm/BCM4345C0.raspberrypi,4-model-b.hcd"
DUMMY_MAC = "AA:AA:AA:AA:AA:AA"


def preflight_check() -> tuple[bool, list[str]]:
    """블루투스 시스템 전제조건 검증

    Returns:
        (all_passed, issues): 전체 통과 여부와 발견된 문제 목록
    """
    issues = []

    # 0. dbus-next 패키지 확인
    if not check_dbus_next_installed():
        issues.append(
            "dbus-next 패키지 미설치. "
            "설치하세요: pip3 install dbus-next"
        )

    # 1. 펌웨어 파일 확인
    if not check_firmware_exists():
        issues.append(
            f"블루투스 펌웨어 파일 없음: {FIRMWARE_PATH}. "
            "설치: sudo curl -sL -o /lib/firmware/brcm/BCM4345C0.hcd "
            "https://raw.githubusercontent.com/RPi-Distro/bluez-firmware/"
            "bookworm/debian/firmware/broadcom/BCM4345C0.hcd"
        )

    # 2. RFCOMM 커널 모듈 확인
    if not check_rfcomm_module():
        if _try_load_rfcomm():
            if check_rfcomm_module():
                logger.info("RFCOMM 모듈 자동 로드 성공")
            else:
                issues.append(
                    "RFCOMM 커널 모듈 로드 실패. "
                    "프로그램을 root 권한으로 실행하세요: sudo python3 main.py"
                )
        else:
            issues.append(
                "RFCOMM 커널 모듈 로드 실패. "
                "프로그램을 root 권한으로 실행하세요: sudo python3 main.py"
            )

    # 3. BlueZ 데몬 실행 확인
    if not check_bluetoothd():
        if _try_start_bluetoothd():
            time.sleep(1)
            if check_bluetoothd():
                logger.info("BlueZ 데몬 자동 시작 성공")
            else:
                issues.append(
                    "BlueZ 데몬(bluetoothd) 시작 실패. "
                    "프로그램을 root 권한으로 실행하세요: sudo python3 main.py"
                )
        else:
            issues.append(
                "BlueZ 데몬(bluetoothd) 시작 실패. "
                "프로그램을 root 권한으로 실행하세요: sudo python3 main.py"
            )

    # 4. HCI 어댑터 확인
    if not check_hci_adapter():
        if _try_hci_up():
            if check_hci_adapter():
                logger.info("HCI 어댑터 자동 활성화 성공")
            else:
                issues.append(
                    "블루투스 어댑터(hci0) 활성화 실패. "
                    "프로그램을 root 권한으로 실행하세요: sudo python3 main.py"
                )
        else:
            issues.append(
                "블루투스 어댑터(hci0) 활성화 실패. "
                "프로그램을 root 권한으로 실행하세요: sudo python3 main.py"
            )

    # 5. MAC 주소 유효성 확인
    if not check_mac_address():
        issues.append(
            "블루투스 MAC 주소 이상 (더미 MAC AA:AA:AA:AA:AA:AA 감지). "
            "펌웨어 로드 실패 가능성. HCI UART 디바이스 리바인드 필요: "
            "sudo bash -c 'echo serial0-0 > /sys/bus/serial/drivers/hci_uart_bcm/unbind' && "
            "sleep 2 && sudo bash -c 'echo serial0-0 > /sys/bus/serial/drivers/hci_uart_bcm/bind'"
        )

    # 6. D-Bus BlueZ 접근 확인
    if not check_dbus_available():
        issues.append(
            "D-Bus로 BlueZ 접근 불가. "
            "BlueZ 데몬이 실행 중인지 확인하세요: systemctl status bluetooth"
        )

    return (len(issues) == 0, issues)


def check_rfcomm_module() -> bool:
    """RFCOMM 커널 모듈 로드 여부 확인"""
    try:
        with open("/proc/modules", "r") as f:
            for line in f:
                if line.startswith("rfcomm "):
                    return True
        return False
    except OSError:
        return False


def _try_load_rfcomm() -> bool:
    """RFCOMM 모듈 로드 시도 (root 권한으로 실행)"""
    try:
        result = subprocess.run(
            ["modprobe", "rfcomm"],
            capture_output=True, text=True, timeout=10,
        )
        return result.returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


def _try_start_bluetoothd() -> bool:
    """BlueZ 데몬(bluetooth 서비스) 시작 시도 (root 권한으로 실행)"""
    try:
        result = subprocess.run(
            ["systemctl", "start", "bluetooth"],
            capture_output=True, text=True, timeout=10,
        )
        return result.returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


def _try_hci_up() -> bool:
    """HCI 어댑터 활성화 시도 (root 권한으로 실행)"""
    try:
        result = subprocess.run(
            ["hciconfig", "hci0", "up"],
            capture_output=True, text=True, timeout=10,
        )
        return result.returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


def check_bluetoothd() -> bool:
    """BlueZ 데몬 실행 여부 확인"""
    try:
        result = subprocess.run(
            ["systemctl", "is-active", "--quiet", "bluetooth"],
            capture_output=True, timeout=5,
        )
        return result.returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


def check_hci_adapter() -> bool:
    """HCI 블루투스 어댑터 활성 여부 확인"""
    try:
        result = subprocess.run(
            ["hciconfig", "hci0"],
            capture_output=True, text=True, timeout=5,
        )
        return result.returncode == 0 and "UP RUNNING" in result.stdout
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


def check_dbus_next_installed() -> bool:
    """dbus-next 패키지 설치 여부 확인"""
    try:
        import dbus_next  # noqa: F401
        return True
    except ImportError:
        return False


def check_dbus_available() -> bool:
    """D-Bus 시스템 버스 접근 가능 여부 확인"""
    try:
        result = subprocess.run(
            ["busctl", "status", "org.bluez"],
            capture_output=True, text=True, timeout=5,
        )
        return result.returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


def check_firmware_exists() -> bool:
    """BCM4345C0 블루투스 펌웨어 파일 존재 여부 확인"""
    return os.path.isfile(FIRMWARE_PATH)


def check_mac_address() -> bool:
    """HCI 어댑터 MAC 주소가 유효한지 확인 (더미 MAC 감지)

    hciconfig hci0 출력에서 BD Address를 파싱하여
    더미 MAC(AA:AA:AA:AA:AA:AA)이 아닌지 검증한다.

    Returns:
        True: 유효한 MAC 주소
        False: 더미 MAC, hciconfig 실패, 또는 MAC 파싱 불가
    """
    try:
        result = subprocess.run(
            ["hciconfig", "hci0"],
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode != 0:
            return False
        match = re.search(r"BD Address:\s+([0-9A-Fa-f:]{17})", result.stdout)
        if not match:
            return False
        mac = match.group(1).upper()
        if mac == DUMMY_MAC:
            logger.error(
                "더미 MAC 감지: %s — 펌웨어 미로드 상태. "
                "/lib/firmware/brcm/BCM4345C0.hcd 확인 필요",
                mac,
            )
            return False
        return True
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False
