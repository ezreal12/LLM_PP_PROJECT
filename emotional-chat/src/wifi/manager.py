"""Wi-Fi Manager -- wpa_cli + iw asyncio subprocess 래핑

wpa_cli와 iw CLI를 asyncio.create_subprocess_exec으로 래핑한다.
모든 public 메서드는 async이며 논블로킹으로 동작한다.

시스템 전제:
- wlan0은 ifupdown + wpa_supplicant가 관리 (NetworkManager 아님)
- wpa_supplicant가 Wi-Fi 인증/연결 담당
- dhclient가 DHCP IP 할당 담당

설계 원칙:
- subprocess 호출은 모두 asyncio.create_subprocess_exec 사용
- Wi-Fi 비밀번호는 로그에 절대 출력하지 않음
- 각 명령어 실패 시 빈값/기본값으로 graceful degradation
- connect()는 asyncio.create_task()로 완전 비동기 실행
"""
import asyncio
import logging
import re
import socket
from typing import Callable, Awaitable

logger = logging.getLogger(__name__)

# 타임아웃 상수
_CMD_TIMEOUT = 10         # 일반 명령어 타임아웃 (초)
_SCAN_TIMEOUT = 15        # 스캔 명령어 타임아웃 (초)
_DHCP_TIMEOUT = 20        # DHCP 타임아웃 (초)
_INTERNET_TIMEOUT = 8     # 인터넷 테스트 타임아웃 (초)

# 스캔 결과 최대 개수
_MAX_SCAN_RESULTS = 30

# 인터넷 연결 테스트 URL
_INTERNET_CHECK_URL = "http://connectivity-check.ubuntu.com/"

# Wi-Fi 인터페이스 이름 (RPi 기본값)
_WIFI_IFACE = "wlan0"

# CLI 도구 절대 경로 (asyncio.create_subprocess_exec은 PATH 미사용)
_WPA_CLI = "/usr/sbin/wpa_cli"
_IW = "/usr/sbin/iw"
_IP = "/usr/bin/ip"
_DHCLIENT = "/usr/sbin/dhclient"


class WifiManager:
    """wpa_cli + iw CLI를 asyncio subprocess로 래핑한 Wi-Fi 관리자

    모든 메서드는 async이며, wpa_cli/iw를 asyncio.create_subprocess_exec으로
    실행하여 이벤트 루프를 블로킹하지 않는다.
    """

    # -- 공개 인터페이스 (S3 팀 계약) --

    async def get_device_info(self) -> dict:
        """현재 Wi-Fi 상태 및 디바이스 정보 반환 (wpa_cli + ip 사용)

        Returns:
            dict: wifi_connected, ssid, ip, signal, security, frequency,
                  hostname, mac 필드를 포함하는 딕셔너리
        """
        result = {
            "wifi_connected": False,
            "ssid": "",
            "ip": "",
            "signal": 0,
            "security": "",
            "frequency": "",
            "hostname": "",
            "mac": "",
        }

        # 1. wpa_cli status로 연결 상태 확인 (최대 2회 재시도)
        status: dict[str, str] = {}
        for attempt in range(3):
            try:
                stdout, stderr = await _run_cmd(
                    [_WPA_CLI, "-i", _WIFI_IFACE, "status"],
                    timeout=_CMD_TIMEOUT,
                )
                status = _parse_wpa_status(stdout)
                if status.get("wpa_state"):
                    break  # 유효한 응답
                logger.warning(
                    "wpa_cli status 빈 응답 (시도 %d/3): stdout=%r, stderr=%r",
                    attempt + 1, stdout[:200], stderr[:200],
                )
            except Exception as e:
                logger.warning(
                    "wpa_cli status 조회 실패 (시도 %d/3): %s", attempt + 1, e,
                )
            if attempt < 2:
                await asyncio.sleep(1)

        is_connected = status.get("wpa_state") == "COMPLETED"
        result["wifi_connected"] = is_connected
        result["mac"] = status.get("address", "")

        if is_connected:
            result["ssid"] = status.get("ssid", "")
            result["ip"] = status.get("ip_address", "")
            result["security"] = _wpa_key_mgmt_to_security(
                status.get("key_mgmt", "")
            )
            freq = status.get("freq", "")
            if freq:
                try:
                    result["frequency"] = _freq_mhz_to_band(float(freq))
                except ValueError:
                    pass

        # 2. IP fallback: wpa_cli에 없으면 ip addr에서 조회 (최대 3회 재시도)
        if not result["ip"]:
            for ip_attempt in range(3):
                result["ip"] = await _get_ip_address()
                if result["ip"]:
                    break
                if ip_attempt < 2:
                    logger.debug("IP 조회 재시도 %d/3 (1초 대기)", ip_attempt + 1)
                    await asyncio.sleep(1)
        if not result["wifi_connected"] and result["ip"]:
            # wpa_cli 실패했지만 IP가 있으면 실제로는 연결 상태
            result["wifi_connected"] = True
            logger.info("wpa_cli 실패했으나 IP 존재 — 연결 상태로 보정: ip=%s", result["ip"])

        # 3. 연결 중이면 신호 강도 조회 (iw dev wlan0 link)
        if result["wifi_connected"]:
            try:
                stdout, _ = await _run_cmd(
                    [_IW, "dev", _WIFI_IFACE, "link"],
                    timeout=_CMD_TIMEOUT,
                )
                for line in stdout.splitlines():
                    line_s = line.strip()
                    if line_s.startswith("signal:"):
                        dbm_str = line_s.split(":")[1].strip().split()[0]
                        result["signal"] = int(float(dbm_str))
                        break
            except Exception as e:
                logger.warning("신호 강도 조회 실패: %s", e)

        # 4. hostname
        try:
            result["hostname"] = socket.gethostname()
        except Exception as e:
            logger.warning("hostname 조회 실패: %s", e)

        logger.info(
            "Wi-Fi 디바이스 정보: connected=%s, ssid=%s, ip=%s",
            result["wifi_connected"],
            result["ssid"] or "(없음)",
            result["ip"] or "(없음)",
        )
        return result

    async def scan(self) -> list[dict]:
        """Wi-Fi 네트워크 스캔 (iw 명령어 사용)

        Returns:
            list[dict]: ssid, signal, signal_bars, security, frequency, connected
            신호 강도 내림차순 정렬, 최대 30개

        Raises:
            RuntimeError: iw 실행 실패 시
        """
        logger.info("Wi-Fi 스캔 시작 (iw dev wlan0 scan)")
        try:
            stdout, stderr = await _run_cmd(
                [_IW, "dev", _WIFI_IFACE, "scan"],
                timeout=_SCAN_TIMEOUT,
            )
        except asyncio.TimeoutError:
            raise RuntimeError("Wi-Fi 스캔 타임아웃 (15초 초과)")
        except Exception as e:
            raise RuntimeError(f"Wi-Fi 스캔 실패: {e}") from e

        networks = _parse_iw_scan(stdout)

        # SSID 중복 제거 (같은 SSID의 여러 AP는 신호 강한 것 유지)
        seen: dict[str, dict] = {}
        for net in networks:
            ssid = net["ssid"]
            if not ssid:
                continue
            if ssid not in seen or net["signal"] > seen[ssid]["signal"]:
                seen[ssid] = net

        result = sorted(seen.values(), key=lambda x: x["signal"], reverse=True)
        result = result[:_MAX_SCAN_RESULTS]

        logger.info("Wi-Fi 스캔 완료: %d개 네트워크 발견", len(result))
        return result

    async def connect(
        self,
        ssid: str,
        password: str,
        status_callback: Callable[[str, str, dict], Awaitable[None]],
    ) -> None:
        """Wi-Fi 연결 (비동기, 논블로킹)

        asyncio.create_task()로 실제 연결 작업을 백그라운드에서 실행한다.
        진행 상황은 status_callback으로 실시간 전달된다.
        """
        if not ssid:
            await status_callback(
                "failed", "SSID가 비어있습니다",
                {"error_code": "SSID_NOT_FOUND"},
            )
            return

        asyncio.create_task(
            self._connect_task(ssid, password, status_callback)
        )
        logger.info("Wi-Fi 연결 태스크 시작: ssid=%s", ssid)

    # -- 내부 구현 --

    async def _connect_task(
        self,
        ssid: str,
        password: str,
        status_callback: Callable[[str, str, dict], Awaitable[None]],
    ) -> None:
        """Wi-Fi 연결 실제 작업 (wpa_cli 사용)

        연결 단계:
        1. connecting  -- 기존 네트워크 확인 또는 새 네트워크 추가
        2. authenticating -- wpa_cli select_network + 연결 대기
        3. obtaining_ip -- dhclient로 IP 할당
        4. testing_internet -- 인터넷 연결 테스트
        5. connected | failed -- 최종 결과
        """
        logger.info("Wi-Fi 연결 시작 (wpa_cli): ssid=%s", ssid)

        # Phase 1: connecting
        await status_callback("connecting", "연결 시도 중...", {})

        # 이미 해당 SSID에 연결 중인지 확인
        try:
            stdout, _ = await _run_cmd(
                [_WPA_CLI, "-i", _WIFI_IFACE, "status"],
                timeout=_CMD_TIMEOUT,
            )
            current = _parse_wpa_status(stdout)
            if (current.get("wpa_state") == "COMPLETED"
                    and current.get("ssid") == ssid):
                # 이미 연결됨 — IP 확보 후 바로 성공 반환
                ip = current.get("ip_address", "") or await _get_ip_address()
                if not ip:
                    ip = await _obtain_ip_via_dhcp()
                if ip:
                    logger.info("이미 연결됨: ssid=%s, ip=%s", ssid, ip)
                    await status_callback(
                        "authenticating", "인증 진행 중...", {},
                    )
                    await status_callback(
                        "obtaining_ip", "IP 주소 획득 중...", {},
                    )
                    await status_callback(
                        "testing_internet", "인터넷 연결 테스트 중...", {},
                    )
                    internet_ok = await _test_internet()
                    await status_callback(
                        "connected", "이미 연결된 네트워크입니다",
                        {"ip": ip, "internet": internet_ok},
                    )
                    return
        except Exception:
            pass

        added_new = False
        net_id = None
        try:
            # 기존 네트워크에 같은 SSID가 있는지 확인
            net_id = await _find_existing_network(ssid)

            if net_id is not None:
                # 기존 네트워크 — 비밀번호만 갱신
                if password:
                    await _wpa_set_network(net_id, "psk", f'"{password}"')
                logger.info("기존 네트워크 사용: net_id=%s, ssid=%s", net_id, ssid)
            else:
                # 새 네트워크 추가
                stdout, _ = await _run_cmd(
                    [_WPA_CLI, "-i", _WIFI_IFACE, "add_network"],
                    timeout=_CMD_TIMEOUT,
                )
                net_id = stdout.strip()
                if not net_id.isdigit():
                    raise RuntimeError(f"add_network 실패: {stdout.strip()}")
                added_new = True

                await _wpa_set_network(net_id, "ssid", f'"{ssid}"')
                if password:
                    await _wpa_set_network(net_id, "psk", f'"{password}"')
                else:
                    await _wpa_set_network(net_id, "key_mgmt", "NONE")
                logger.info("새 네트워크 추가: net_id=%s, ssid=%s", net_id, ssid)

            # Phase 2: authenticating
            await status_callback("authenticating", "인증 진행 중...", {})

            stdout, _ = await _run_cmd(
                [_WPA_CLI, "-i", _WIFI_IFACE, "select_network", str(net_id)],
                timeout=_CMD_TIMEOUT,
            )
            if "OK" not in stdout:
                raise RuntimeError(f"select_network 실패: {stdout.strip()}")

            # 연결 대기 (wpa_state=COMPLETED 폴링, 최대 30초)
            connected = False
            for i in range(30):
                await asyncio.sleep(1)
                stdout, _ = await _run_cmd(
                    [_WPA_CLI, "-i", _WIFI_IFACE, "status"],
                    timeout=_CMD_TIMEOUT,
                )
                st = _parse_wpa_status(stdout)
                wpa_state = st.get("wpa_state", "")
                logger.debug(
                    "wpa_cli 연결 대기 %d/30: wpa_state=%s", i + 1, wpa_state,
                )
                if wpa_state == "COMPLETED":
                    connected = True
                    break
                if wpa_state in ("DISCONNECTED", "INACTIVE") and i >= 5:
                    break

            if not connected:
                await _restore_previous_network(net_id, added_new)
                logger.warning("Wi-Fi 인증 실패: ssid=%s", ssid)
                await status_callback(
                    "failed", "인증 실패 -- 비밀번호를 확인해주세요",
                    {"error_code": "AUTH_FAIL"},
                )
                return

            # 설정 저장 (wpa_supplicant.conf에 영구 기록)
            await _run_cmd(
                [_WPA_CLI, "-i", _WIFI_IFACE, "save_config"],
                timeout=_CMD_TIMEOUT,
            )

        except Exception as e:
            logger.error("Wi-Fi 연결 오류 (wpa_cli): %s", e)
            if net_id is not None:
                await _restore_previous_network(net_id, added_new)
            await status_callback(
                "failed", f"연결 중 오류 발생: {e}",
                {"error_code": "UNKNOWN"},
            )
            return

        # Phase 3: obtaining_ip
        await status_callback("obtaining_ip", "IP 주소 획득 중...", {})

        ip_address = await _obtain_ip_via_dhcp()
        if not ip_address:
            logger.warning("IP 주소 획득 실패: ssid=%s", ssid)
            await status_callback(
                "failed", "IP 주소 획득 실패",
                {"error_code": "DHCP_FAIL"},
            )
            return

        # Phase 4: testing_internet
        await status_callback("testing_internet", "인터넷 연결 테스트 중...", {})

        internet_ok = await _test_internet()
        logger.info(
            "Wi-Fi 연결 완료: ssid=%s, ip=%s, internet=%s",
            ssid, ip_address, internet_ok,
        )

        msg = "Wi-Fi 연결 성공"
        if internet_ok:
            msg += ", 인터넷 사용 가능"
        else:
            msg += ", 인터넷 연결 없음"
        await status_callback(
            "connected", msg,
            {"ip": ip_address, "internet": internet_ok},
        )


# -- 모듈 수준 헬퍼 함수 --


async def _run_cmd(
    cmd: list[str],
    timeout: float,
) -> tuple[str, str]:
    """일반 subprocess 비동기 실행

    Args:
        cmd: 실행할 명령어 리스트 (절대 경로 사용)
        timeout: 타임아웃 초

    Returns:
        (stdout, stderr) 튜플

    Raises:
        asyncio.TimeoutError: 타임아웃 초과
    """
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            proc.communicate(),
            timeout=timeout,
        )
    except asyncio.TimeoutError:
        proc.kill()
        await proc.communicate()
        raise

    stdout = stdout_bytes.decode("utf-8", errors="replace")
    stderr = stderr_bytes.decode("utf-8", errors="replace")

    logger.debug(
        "명령 실행: cmd=%s, returncode=%d",
        " ".join(cmd[:3]),
        proc.returncode or 0,
    )
    return stdout, stderr


# -- wpa_cli 헬퍼 --


def _parse_wpa_status(output: str) -> dict[str, str]:
    """wpa_cli status 출력 파싱 (key=value 형식)"""
    result: dict[str, str] = {}
    for line in output.splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            result[key.strip()] = value.strip()
    return result


def _wpa_key_mgmt_to_security(key_mgmt: str) -> str:
    """wpa_cli key_mgmt 값 -> 보안 문자열 (WPA2, WPA3, WPA, open)"""
    km = key_mgmt.upper()
    if "SAE" in km:
        return "WPA3"
    if "WPA2" in km or "WPA-PSK" in km:
        return "WPA2"
    if "WPA" in km:
        return "WPA"
    if "NONE" in km or not km:
        return "open"
    return km


async def _find_existing_network(ssid: str) -> str | None:
    """wpa_cli list_networks에서 SSID로 네트워크 ID 찾기

    Returns:
        네트워크 ID 문자열 또는 None (미발견)
    """
    stdout, _ = await _run_cmd(
        [_WPA_CLI, "-i", _WIFI_IFACE, "list_networks"],
        timeout=_CMD_TIMEOUT,
    )
    for line in stdout.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2 and parts[0].isdigit() and parts[1] == ssid:
            return parts[0]
    return None


async def _wpa_set_network(net_id: str, key: str, value: str) -> None:
    """wpa_cli set_network 래퍼

    Raises:
        RuntimeError: set_network 실패
    """
    stdout, _ = await _run_cmd(
        [_WPA_CLI, "-i", _WIFI_IFACE, "set_network", str(net_id), key, value],
        timeout=_CMD_TIMEOUT,
    )
    if "OK" not in stdout:
        raise RuntimeError(f"set_network {key} 실패: {stdout.strip()}")


async def _restore_previous_network(
    failed_net_id: str, was_newly_added: bool,
) -> None:
    """연결 실패 시 이전 네트워크 복원

    Args:
        failed_net_id: 실패한 네트워크 ID
        was_newly_added: True면 새로 추가된 네트워크이므로 삭제
    """
    try:
        if was_newly_added:
            await _run_cmd(
                [_WPA_CLI, "-i", _WIFI_IFACE,
                 "remove_network", str(failed_net_id)],
                timeout=_CMD_TIMEOUT,
            )
            logger.info("실패한 새 네트워크 제거: net_id=%s", failed_net_id)

        # 모든 네트워크 재활성화 후 재연결
        stdout, _ = await _run_cmd(
            [_WPA_CLI, "-i", _WIFI_IFACE, "list_networks"],
            timeout=_CMD_TIMEOUT,
        )
        for line in stdout.splitlines():
            parts = line.split("\t")
            if parts and parts[0].isdigit():
                await _run_cmd(
                    [_WPA_CLI, "-i", _WIFI_IFACE,
                     "enable_network", parts[0]],
                    timeout=_CMD_TIMEOUT,
                )

        await _run_cmd(
            [_WPA_CLI, "-i", _WIFI_IFACE, "reassociate"],
            timeout=_CMD_TIMEOUT,
        )
        await _run_cmd(
            [_WPA_CLI, "-i", _WIFI_IFACE, "save_config"],
            timeout=_CMD_TIMEOUT,
        )
        logger.info("이전 네트워크 복원 완료")
    except Exception as e:
        logger.warning("이전 네트워크 복원 실패: %s", e)


# -- IP / DHCP 헬퍼 --


async def _obtain_ip_via_dhcp() -> str:
    """DHCP로 IP 할당 받기 (기존 IP 있으면 재사용)

    주의: dhclient -r (릴리스)는 사용하지 않는다.
    릴리스가 시스템 ifupdown 체인을 건드려 wpa_supplicant를 불안정하게 만든다.

    Returns:
        IP 주소 문자열 또는 "" (실패)
    """
    # 이미 IP가 있으면 바로 반환 (dhclient 호출 불필요)
    existing_ip = await _get_ip_address()
    if existing_ip:
        logger.info("기존 IP 재사용: %s", existing_ip)
        return existing_ip

    # IP가 없을 때만 dhclient 실행 (릴리스 없이 요청만)
    try:
        await _run_cmd([_DHCLIENT, _WIFI_IFACE], timeout=_DHCP_TIMEOUT)
    except Exception as e:
        logger.warning("dhclient 실행 오류: %s", e)

    # IP 확인 (최대 5초 대기)
    for _ in range(5):
        ip = await _get_ip_address()
        if ip:
            return ip
        await asyncio.sleep(1)
    return ""


async def _get_ip_address() -> str:
    """ip addr show wlan0에서 IP 주소 추출

    Returns:
        IP 주소 문자열 또는 "" (실패)
    """
    try:
        stdout, _ = await _run_cmd(
            [_IP, "addr", "show", _WIFI_IFACE],
            timeout=_CMD_TIMEOUT,
        )
        match = re.search(r"inet (\d+\.\d+\.\d+\.\d+)/", stdout)
        if match:
            return match.group(1)
    except Exception as e:
        logger.warning("IP 주소 조회 실패: %s", e)
    return ""


# -- 인터넷 테스트 --


async def _test_internet() -> bool:
    """인터넷 연결 테스트 (curl로 Ubuntu connectivity check)"""
    try:
        proc = await asyncio.create_subprocess_exec(
            "curl", "-s",
            "--max-time", "5",
            "--connect-timeout", "3",
            "-o", "/dev/null",
            "-w", "%{http_code}",
            _INTERNET_CHECK_URL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout_bytes, _ = await asyncio.wait_for(
            proc.communicate(),
            timeout=_INTERNET_TIMEOUT,
        )
        http_code = stdout_bytes.decode("utf-8", errors="replace").strip()
        is_ok = http_code in ("200", "204")
        logger.info("인터넷 테스트: http_code=%s, result=%s", http_code, is_ok)
        return is_ok
    except asyncio.TimeoutError:
        logger.warning("인터넷 테스트 타임아웃")
        return False
    except Exception as e:
        logger.warning("인터넷 테스트 실패: %s", e)
        return False


# -- iw 스캔 파서 --


def _parse_iw_scan(output: str) -> list[dict]:
    """iw dev wlan0 scan 출력 파싱

    BSS 블록 단위로 파싱하여 SSID, 신호, 주파수, 보안 정보를 추출한다.
    """
    networks = []
    current_bss: dict = {}

    for line in output.splitlines():
        line_stripped = line.strip()

        if line_stripped.startswith("BSS"):
            if current_bss.get("ssid"):
                networks.append(current_bss)
            current_bss = {}
            continue

        if line_stripped.startswith("SSID:"):
            current_bss["ssid"] = line_stripped.split(":", 1)[1].strip()
            continue

        if line_stripped.startswith("signal:"):
            try:
                signal_part = line_stripped.split(":")[1].strip()
                signal_dbm = int(float(signal_part.split()[0]))
                current_bss["signal"] = signal_dbm
                current_bss["signal_bars"] = _dbm_to_bars(signal_dbm)
            except (ValueError, IndexError):
                current_bss["signal"] = -100
                current_bss["signal_bars"] = 1
            continue

        if line_stripped.startswith("freq:"):
            try:
                freq_mhz = float(line_stripped.split(":")[1].strip())
                current_bss["frequency"] = _freq_mhz_to_band(freq_mhz)
            except (ValueError, IndexError):
                current_bss["frequency"] = ""
            continue

        if line_stripped.startswith("capability:"):
            capability = line_stripped.lower()
            if "privacy" in capability:
                current_bss["security"] = "WPA2"
            else:
                current_bss["security"] = "open"
            continue

    if current_bss.get("ssid"):
        networks.append(current_bss)

    for net in networks:
        net.setdefault("ssid", "")
        net.setdefault("signal", -100)
        net.setdefault("signal_bars", 1)
        net.setdefault("security", "open")
        net.setdefault("frequency", "")
        net["connected"] = False
        net["in_use"] = False

    return networks


def _dbm_to_bars(dbm: int) -> int:
    """dBm 신호 강도 -> signal_bars (1~4)"""
    if dbm >= -60:
        return 4
    elif dbm >= -70:
        return 3
    elif dbm >= -80:
        return 2
    else:
        return 1


def _freq_mhz_to_band(mhz: float) -> str:
    """주파수(MHz) -> 대역 문자열 (2.4GHz / 5GHz / 6GHz)"""
    if mhz >= 5925:
        return "6GHz"
    elif mhz >= 4900:
        return "5GHz"
    elif mhz >= 2400:
        return "2.4GHz"
    return ""
