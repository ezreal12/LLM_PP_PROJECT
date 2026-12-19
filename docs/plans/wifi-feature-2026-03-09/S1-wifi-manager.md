# S1 팀 구현 플랜 — Wi-Fi Manager 모듈

> **작성일**: 2026-03-09
> **팀**: S1 (emotional-chat Wi-Fi Manager)
> **기준 문서**: `MASTER-PLAN.md` v1.0
> **담당자**: emotional-chat 서버 개발

---

## 1. 구현 목표 및 범위

### 1.1 목표

nmcli CLI를 `asyncio.create_subprocess_exec`으로 래핑한 `WifiManager` 클래스를 독립적으로 구현한다. 이 클래스는 S3 팀(Orchestrator 통합)이 사용할 유일한 Wi-Fi 인터페이스다.

### 1.2 담당 파일

| 파일 | 상태 | 역할 |
|------|------|------|
| `emotional-chat/src/wifi/__init__.py` | 신규 생성 | 패키지 공개 인터페이스 |
| `emotional-chat/src/wifi/manager.py` | 신규 생성 | WifiManager 핵심 구현체 |
| `emotional-chat/tests/wifi/test_wifi_manager.py` | 신규 생성 | 단위 테스트 |

### 1.3 구현 기능

| 메서드 | MASTER-PLAN 요구사항 | 설명 |
|--------|---------------------|------|
| `get_device_info()` | R1 | 현재 Wi-Fi 상태 + MAC + hostname 반환 |
| `scan()` | R2 | nmcli로 주변 네트워크 스캔, 최대 30개 반환 |
| `connect()` | R3, R4, R5 | 비동기 연결 + 실시간 콜백 + 인터넷 테스트 |

### 1.4 범위 외

- 블루투스 프로토콜 메시지 처리 (S2 팀 담당)
- Orchestrator 통합 (S3 팀 담당)
- 실제 BT 전송 (`BluetoothServer.send()` 호출)

---

## 2. 독립 개발 전략

S1 팀은 **시스템 subprocess(nmcli)에만 의존**하며, 다른 팀의 코드 없이 완전히 독립적으로 작업할 수 있다.

### 2.1 의존성 구조

```
S1 팀 의존성:
  WifiManager
    ├── asyncio (Python 표준 라이브러리)
    ├── subprocess (asyncio.create_subprocess_exec)
    ├── logging (Python 표준 라이브러리)
    └── nmcli (시스템 CLI — RPi에 기본 설치됨)

다른 팀 코드와 의존 관계 없음:
  ✅ S2 팀 (protocol.py) 필요 없음
  ✅ S3 팀 (orchestrator.py) 필요 없음
  ✅ Android 팀 코드 필요 없음
```

### 2.2 S3 팀과의 인터페이스 계약

S3 팀은 아래 인터페이스를 `MockWifiManager`로 구현하여 S1 팀 없이 독립 작업한다. S1 팀은 이 계약을 정확히 준수해야 한다.

```python
# S3 팀이 사용하는 인터페이스 (이 시그니처를 반드시 준수)
class WifiManager:
    async def get_device_info(self) -> dict: ...
    async def scan(self) -> list[dict]: ...
    async def connect(
        self,
        ssid: str,
        password: str,
        status_callback: Callable[[str, str, dict], Awaitable[None]]
    ) -> None: ...
```

### 2.3 독립 테스트 방법

```bash
# 테스트 환경에서 nmcli가 없어도 Mock으로 완전 테스트 가능
cd emotional-chat
python -m pytest tests/wifi/test_wifi_manager.py -v

# 실제 RPi에서 nmcli 통합 테스트 (선택적)
python -c "
import asyncio
from src.wifi.manager import WifiManager
async def test():
    wm = WifiManager()
    info = await wm.get_device_info()
    print(info)
asyncio.run(test())
"
```

---

## 3. 사용할 nmcli 명령어 목록

### 3.1 현재 Wi-Fi 상태 조회

```bash
# 명령어
nmcli -t -f GENERAL.CONNECTION,GENERAL.STATE,IP4.ADDRESS,IP6.ADDRESS,GENERAL.HWADDR device show wlan0

# 예상 출력 (연결된 경우)
GENERAL.HWADDR:B8:27:EB:12:34:56
GENERAL.CONNECTION:HomeNetwork
GENERAL.STATE:100 (connected)
IP4.ADDRESS[1]:192.168.1.100/24
IP6.ADDRESS[1]:fe80::ba27:ebff:fe12:3456/64

# 예상 출력 (미연결 경우)
GENERAL.HWADDR:B8:27:EB:12:34:56
GENERAL.CONNECTION:--
GENERAL.STATE:30 (disconnected)
```

```bash
# 연결된 네트워크의 보안/주파수/신호 정보 조회
nmcli -t -f IN-USE,SSID,SIGNAL,SECURITY,FREQ dev wifi list

# 예상 출력
*:HomeNetwork:75:WPA2:5180 MHz
 :OfficeWifi:45:WPA2:2437 MHz
 :OpenHotspot:55::2412 MHz
```

```bash
# hostname 조회
hostname

# 예상 출력
emotionalchat
```

### 3.2 Wi-Fi 스캔

```bash
# 명령어 (강제 재스캔 포함)
nmcli -t -f IN-USE,SSID,BSSID,SIGNAL,SECURITY,FREQ dev wifi list --rescan yes

# 예상 출력 (-t 옵션으로 콜론 구분자)
*:HomeNetwork:B8:27:EB:AA:BB:CC:75:WPA2:5180 MHz
 :OfficeWifi:11:22:33:44:55:66:45:WPA2:2437 MHz
 :OpenHotspot:AA:BB:CC:DD:EE:FF:55::2412 MHz
 :HiddenNetwork:::30:WPA3:5745 MHz
 :AnotherWifi:12:34:56:78:9A:BC:20:WPA2:2462 MHz

# 파싱 방법:
# 필드 순서: IN-USE, SSID, BSSID, SIGNAL, SECURITY, FREQ
# -t 옵션: 콜론(:)으로 구분, BSSID 내부 콜론은 이스케이프 처리 필요
# --rescan yes: 캐시 사용 안 하고 실제 스캔 강제 실행 (약 3~5초 소요)
```

**파싱 주의사항:**
- `-t` 옵션 사용 시 BSSID(`AA:BB:CC:DD:EE:FF`) 내부 콜론이 구분자와 충돌함
- 해결: 필드 순서에서 BSSID를 제외하거나 `--escape yes` 옵션 사용
- **권장**: BSSID를 필드 목록에서 제외하고 `SSID,SIGNAL,SECURITY,FREQ`만 사용

```bash
# BSSID 제외 버전 (파싱 단순화)
nmcli -t -f IN-USE,SSID,SIGNAL,SECURITY,FREQ dev wifi list --rescan yes

# 예상 출력
*:HomeNetwork:75:WPA2:5180 MHz
 :OfficeWifi:45:WPA2:2437 MHz
 :OpenHotspot:55::2412 MHz
```

### 3.3 Wi-Fi 연결

```bash
# 신규 연결 (비밀번호 있음)
nmcli device wifi connect "HomeNetwork" password "mypassword123" ifname wlan0

# 신규 연결 (오픈 네트워크)
nmcli device wifi connect "OpenHotspot" ifname wlan0

# 기존 저장된 프로파일로 재연결
nmcli connection up "HomeNetwork"

# 예상 출력 (성공)
Device 'wlan0' successfully activated with '...'

# 예상 출력 (실패 - 비밀번호 오류)
Error: Connection activation failed: Secrets were required, but not provided.

# 예상 출력 (실패 - SSID 없음)
Error: No network with SSID 'NonExistentNetwork' found.

# 연결 타임아웃 설정 (--wait 옵션)
nmcli --wait 30 device wifi connect "HomeNetwork" password "mypassword123" ifname wlan0
```

### 3.4 인터넷 연결 테스트

```bash
# ping 방식 (ICMP 허용 환경)
ping -c 1 -W 5 8.8.8.8

# curl 방식 (더 신뢰성 높음, HTTP 레벨 테스트)
curl -s --max-time 5 --connect-timeout 3 -o /dev/null -w "%{http_code}" http://connectivity-check.ubuntu.com/

# 예상 출력 (성공): 200 또는 204
# 예상 출력 (실패): 000 또는 curl 에러
```

**권장**: `curl` 방식 사용 (ping이 방화벽에서 차단될 수 있음)

### 3.5 연결 상태 파싱 로직

**SIGNAL → signal_bars 변환:**

```python
def _signal_to_bars(signal_percent: int) -> int:
    """nmcli SIGNAL(0~100 퍼센트) → signal_bars(1~4)

    nmcli의 SIGNAL은 0~100 퍼센트 값임 (dBm이 아님).
    MASTER-PLAN의 dBm 기준으로 변환하려면 dBm으로 먼저 역산해야 함.

    nmcli percent → dBm 근사 공식: dBm = (percent / 2) - 100
      100% → -50 dBm (매우 강함)
       80% → -60 dBm
       60% → -70 dBm
       40% → -80 dBm
       20% → -90 dBm
    """
    dbm = (signal_percent / 2) - 100
    if dbm >= -60:
        return 4
    elif dbm >= -70:
        return 3
    elif dbm >= -80:
        return 2
    else:
        return 1
```

**FREQ → frequency 변환:**

```python
def _freq_to_band(freq_str: str) -> str:
    """'5180 MHz' → '5GHz', '2437 MHz' → '2.4GHz'"""
    try:
        mhz = int(freq_str.split()[0])
        if mhz >= 5925:
            return "6GHz"
        elif mhz >= 4900:
            return "5GHz"
        else:
            return "2.4GHz"
    except (ValueError, IndexError):
        return ""
```

**SECURITY → security 정규화:**

```python
def _normalize_security(raw: str) -> str:
    """'WPA2 WPA3' → 'WPA3', '' → 'open'"""
    raw = raw.strip()
    if not raw or raw == "--":
        return "open"
    if "WPA3" in raw:
        return "WPA3"
    if "WPA2" in raw:
        return "WPA2"
    if "WPA" in raw:
        return "WPA"
    return "open"
```

---

## 4. 상세 구현 스펙

### 4.1 `src/wifi/__init__.py`

```python
"""Wi-Fi 관리 모듈

nmcli CLI를 asyncio subprocess로 래핑하여 Wi-Fi 스캔, 연결, 상태 조회를 제공한다.
S3 팀(Orchestrator)에서 WifiManager를 임포트하여 사용한다.

사용 예시:
    from src.wifi import WifiManager

    wifi = WifiManager()
    info = await wifi.get_device_info()
    networks = await wifi.scan()
    await wifi.connect("HomeNetwork", "password123", my_callback)
"""

from src.wifi.manager import WifiManager

__all__ = ["WifiManager"]
```

### 4.2 `src/wifi/manager.py` — 전체 구현 코드

```python
"""Wi-Fi Manager — nmcli asyncio subprocess 래핑

nmcli CLI를 asyncio.create_subprocess_exec으로 래핑한다.
모든 public 메서드는 async이며 논블로킹으로 동작한다.

설계 원칙:
- nmcli subprocess 호출은 모두 asyncio.create_subprocess_exec 사용
- Wi-Fi 비밀번호는 로그에 절대 출력하지 않음
- 각 명령어 실패 시 빈값/기본값으로 graceful degradation
- connect()는 asyncio.create_task()로 완전 비동기 실행
"""
import asyncio
import logging
import socket
from typing import Callable, Awaitable

logger = logging.getLogger(__name__)

# nmcli 타임아웃 상수
_NMCLI_TIMEOUT = 10       # 일반 명령어 타임아웃 (초)
_SCAN_TIMEOUT = 15        # 스캔 명령어 타임아웃 (초, --rescan yes 포함)
_CONNECT_TIMEOUT = 35     # 연결 명령어 타임아웃 (초, nmcli --wait 30)
_INTERNET_TIMEOUT = 8     # 인터넷 테스트 타임아웃 (초)

# 스캔 결과 최대 개수
_MAX_SCAN_RESULTS = 30

# 인터넷 연결 테스트 URL
_INTERNET_CHECK_URL = "http://connectivity-check.ubuntu.com/"

# Wi-Fi 인터페이스 이름 (RPi 기본값)
_WIFI_IFACE = "wlan0"


class WifiManager:
    """nmcli CLI를 asyncio subprocess로 래핑한 Wi-Fi 관리자

    모든 메서드는 async이며, nmcli를 asyncio.create_subprocess_exec으로
    실행하여 이벤트 루프를 블로킹하지 않는다.
    """

    # ── 공개 인터페이스 (S3 팀 계약) ──────────────────────

    async def get_device_info(self) -> dict:
        """현재 Wi-Fi 상태 및 디바이스 정보 반환

        Returns:
            dict: {
                "wifi_connected": bool,
                "ssid": str,       # 미연결 시 ""
                "ip": str,         # 미연결 시 ""
                "signal": int,     # dBm, 미연결 시 0
                "security": str,   # 미연결 시 ""
                "frequency": str,  # "2.4GHz" | "5GHz" | "6GHz" | ""
                "hostname": str,   # 실패 시 ""
                "mac": str         # 실패 시 ""
            }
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

        # 1. device show로 기본 정보 조회
        try:
            stdout, _ = await _run_nmcli(
                [
                    "nmcli", "-t",
                    "-f", "GENERAL.CONNECTION,GENERAL.STATE,IP4.ADDRESS,GENERAL.HWADDR",
                    "device", "show", _WIFI_IFACE,
                ],
                timeout=_NMCLI_TIMEOUT,
            )
            device_data = _parse_device_show(stdout)

            mac = device_data.get("GENERAL.HWADDR", "")
            if mac and mac != "--":
                result["mac"] = mac

            connection_name = device_data.get("GENERAL.CONNECTION", "")
            state_raw = device_data.get("GENERAL.STATE", "")
            ip_raw = device_data.get("IP4.ADDRESS[1]", "")

            is_connected = "100" in state_raw or "connected" in state_raw.lower()
            result["wifi_connected"] = is_connected

            if is_connected and connection_name and connection_name != "--":
                result["ssid"] = connection_name
                if ip_raw and ip_raw != "--":
                    # "192.168.1.100/24" → "192.168.1.100"
                    result["ip"] = ip_raw.split("/")[0]

        except Exception as e:
            logger.warning("device show 조회 실패: %s", e)

        # 2. 연결된 경우 신호/보안/주파수 정보 추가 조회
        if result["wifi_connected"] and result["ssid"]:
            try:
                stdout, _ = await _run_nmcli(
                    [
                        "nmcli", "-t",
                        "-f", "IN-USE,SSID,SIGNAL,SECURITY,FREQ",
                        "dev", "wifi", "list",
                    ],
                    timeout=_NMCLI_TIMEOUT,
                )
                networks = _parse_wifi_list(stdout)
                for net in networks:
                    if net.get("in_use") and net.get("ssid") == result["ssid"]:
                        result["signal"] = net.get("signal", 0)
                        result["security"] = net.get("security", "")
                        result["frequency"] = net.get("frequency", "")
                        break
            except Exception as e:
                logger.warning("Wi-Fi 신호/주파수 조회 실패: %s", e)

        # 3. hostname 조회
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
        """Wi-Fi 네트워크 스캔

        Returns:
            list[dict]: [
                {
                    "ssid": str,
                    "signal": int,       # dBm
                    "signal_bars": int,  # 1~4
                    "security": str,     # "open" | "WPA" | "WPA2" | "WPA3"
                    "frequency": str,    # "2.4GHz" | "5GHz" | "6GHz"
                    "connected": bool,
                }
            ]
            신호 강도 내림차순 정렬, 최대 30개

        Raises:
            RuntimeError: nmcli 실행 실패 시
        """
        logger.info("Wi-Fi 스캔 시작 (--rescan yes)")
        try:
            stdout, stderr = await _run_nmcli(
                [
                    "nmcli", "-t",
                    "-f", "IN-USE,SSID,SIGNAL,SECURITY,FREQ",
                    "dev", "wifi", "list", "--rescan", "yes",
                ],
                timeout=_SCAN_TIMEOUT,
            )
        except asyncio.TimeoutError:
            raise RuntimeError("Wi-Fi 스캔 타임아웃 (15초 초과)")
        except Exception as e:
            raise RuntimeError(f"Wi-Fi 스캔 실패: {e}") from e

        networks = _parse_wifi_list(stdout)

        # SSID 중복 제거 (같은 SSID의 여러 AP는 신호 강한 것 유지)
        seen: dict[str, dict] = {}
        for net in networks:
            ssid = net["ssid"]
            if not ssid:
                continue  # 숨겨진 네트워크 제외
            if ssid not in seen or net["signal"] > seen[ssid]["signal"]:
                seen[ssid] = net

        # 신호 강도 내림차순 정렬, 최대 30개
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

        Args:
            ssid: 연결할 Wi-Fi SSID
            password: 비밀번호 (오픈 네트워크는 빈 문자열)
            status_callback: async 콜백 (phase: str, message: str, extra: dict)
                - phase: MASTER-PLAN 3.2 wifi_status.phase 값
                - extra: phase별 추가 데이터 (ip, internet, error_code 등)

        Note:
            이 메서드는 즉시 반환된다. 연결 결과는 callback으로 전달된다.
        """
        if not ssid:
            await status_callback(
                "failed",
                "SSID가 비어있습니다",
                {"error_code": "SSID_NOT_FOUND"},
            )
            return

        # 백그라운드 태스크로 연결 실행 (이 메서드는 즉시 반환)
        asyncio.create_task(
            self._connect_task(ssid, password, status_callback)
        )
        logger.info("Wi-Fi 연결 태스크 시작: ssid=%s", ssid)

    # ── 내부 구현 ──────────────────────────────────────────

    async def _connect_task(
        self,
        ssid: str,
        password: str,
        status_callback: Callable[[str, str, dict], Awaitable[None]],
    ) -> None:
        """Wi-Fi 연결 실제 작업 (백그라운드 태스크)

        연결 단계:
        1. connecting → 연결 시도
        2. authenticating → nmcli 실행 (비밀번호 검증)
        3. obtaining_ip → IP 할당 대기 (nmcli 완료 후 확인)
        4. testing_internet → 인터넷 연결 테스트
        5. connected | failed → 최종 결과
        """
        logger.info("Wi-Fi 연결 시작: ssid=%s", ssid)

        # Phase 1: connecting
        await status_callback("connecting", "연결 시도 중...", {})

        # Phase 2: authenticating
        await status_callback("authenticating", "인증 진행 중...", {})

        # nmcli 명령 구성
        cmd = ["nmcli", "--wait", "30", "device", "wifi", "connect", ssid]
        if password:
            cmd += ["password", password]
        cmd += ["ifname", _WIFI_IFACE]

        # nmcli 실행
        try:
            stdout, stderr = await _run_nmcli(cmd, timeout=_CONNECT_TIMEOUT)
        except asyncio.TimeoutError:
            logger.warning("Wi-Fi 연결 타임아웃: ssid=%s", ssid)
            await status_callback(
                "failed",
                "연결 타임아웃 (30초 초과)",
                {"error_code": "TIMEOUT"},
            )
            return
        except Exception as e:
            logger.error("Wi-Fi 연결 subprocess 오류: %s", e)
            await status_callback(
                "failed",
                f"연결 중 오류 발생: {e}",
                {"error_code": "UNKNOWN"},
            )
            return

        # nmcli 종료 코드 / 출력으로 결과 판단
        combined_output = (stdout + " " + stderr).lower()
        error_code = _parse_connect_error(combined_output)

        if error_code:
            msg = _error_code_to_message(error_code)
            logger.warning("Wi-Fi 연결 실패: ssid=%s, error=%s", ssid, error_code)
            await status_callback("failed", msg, {"error_code": error_code})
            return

        # Phase 3: obtaining_ip (nmcli 성공 후 IP 확인)
        await status_callback("obtaining_ip", "IP 주소 획득 중...", {})

        # IP 주소 확인 (nmcli 성공 시 이미 할당됨)
        ip_address = await _get_ip_address()
        if not ip_address:
            logger.warning("IP 주소 획득 실패: ssid=%s", ssid)
            await status_callback(
                "failed",
                "IP 주소 획득 실패",
                {"error_code": "DHCP_FAILED"},
            )
            return

        # Phase 4: testing_internet
        await status_callback("testing_internet", "인터넷 연결 테스트 중...", {})

        internet_ok = await _test_internet()
        logger.info(
            "Wi-Fi 연결 완료: ssid=%s, ip=%s, internet=%s",
            ssid, ip_address, internet_ok,
        )

        if internet_ok:
            await status_callback(
                "connected",
                "Wi-Fi 연결 성공, 인터넷 사용 가능",
                {"ip": ip_address, "internet": True},
            )
        else:
            # Wi-Fi 연결은 성공했지만 인터넷 불가
            await status_callback(
                "connected",
                "Wi-Fi 연결 성공, 인터넷 연결 없음",
                {"ip": ip_address, "internet": False},
            )


# ── 모듈 수준 헬퍼 함수 ──────────────────────────────────


async def _run_nmcli(
    cmd: list[str],
    timeout: float,
) -> tuple[str, str]:
    """nmcli subprocess 비동기 실행

    Args:
        cmd: 실행할 명령어 리스트 (예: ["nmcli", "-t", ...])
        timeout: 타임아웃 초

    Returns:
        (stdout, stderr) 튜플

    Raises:
        asyncio.TimeoutError: 타임아웃 초과
        RuntimeError: 프로세스 생성 실패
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
        await proc.communicate()  # 프로세스 정리
        raise

    stdout = stdout_bytes.decode("utf-8", errors="replace")
    stderr = stderr_bytes.decode("utf-8", errors="replace")

    logger.debug(
        "nmcli 실행: cmd=%s, returncode=%d",
        " ".join(cmd[:4]),  # 비밀번호 노출 방지: 앞 4개 인자만 로깅
        proc.returncode or 0,
    )
    return stdout, stderr


def _parse_device_show(output: str) -> dict[str, str]:
    """nmcli device show 출력 파싱

    Args:
        output: nmcli -t device show 출력 (줄바꿈 구분)

    Returns:
        {"GENERAL.HWADDR": "B8:27:EB:...", "GENERAL.STATE": "100 (connected)", ...}
    """
    result: dict[str, str] = {}
    for line in output.splitlines():
        line = line.strip()
        if ":" not in line:
            continue
        # 첫 번째 콜론만 구분자로 사용 (값에 콜론 포함 가능)
        key, _, value = line.partition(":")
        result[key.strip()] = value.strip()
    return result


def _parse_wifi_list(output: str) -> list[dict]:
    """nmcli dev wifi list -t 출력 파싱

    필드 순서: IN-USE, SSID, SIGNAL, SECURITY, FREQ
    -t 옵션 사용 시 콜론(:) 구분자

    Args:
        output: nmcli -t -f IN-USE,SSID,SIGNAL,SECURITY,FREQ dev wifi list 출력

    Returns:
        [{"ssid": str, "signal": int, "signal_bars": int,
          "security": str, "frequency": str, "connected": bool, "in_use": bool}]
    """
    networks = []
    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue

        # -t 옵션: 콜론 구분자 (IN-USE 필드는 '*' 또는 공백)
        # 형식: "*:HomeNetwork:75:WPA2:5180 MHz" 또는 " :OfficeWifi:45:WPA2:2437 MHz"
        parts = line.split(":")
        if len(parts) < 5:
            continue

        in_use_raw = parts[0].strip()
        ssid = parts[1].strip()
        signal_raw = parts[2].strip()
        security_raw = parts[3].strip()
        # 주파수는 남은 부분 전체 (콜론이 없지만 안전하게 처리)
        freq_raw = ":".join(parts[4:]).strip()

        # SIGNAL: nmcli는 0~100 퍼센트 값 반환
        try:
            signal_pct = int(signal_raw)
        except ValueError:
            signal_pct = 0

        # dBm 변환 (근사값)
        signal_dbm = int((signal_pct / 2) - 100)

        networks.append({
            "in_use": in_use_raw == "*",
            "ssid": ssid,
            "signal": signal_dbm,
            "signal_bars": _signal_to_bars(signal_pct),
            "security": _normalize_security(security_raw),
            "frequency": _freq_to_band(freq_raw),
            "connected": in_use_raw == "*",
        })

    return networks


def _signal_to_bars(signal_percent: int) -> int:
    """nmcli SIGNAL(0~100 퍼센트) → signal_bars(1~4)

    nmcli percent → dBm 근사 공식: dBm = (percent / 2) - 100
      100% → -50 dBm → 4 bars
       80% → -60 dBm → 4 bars
       60% → -70 dBm → 3 bars
       40% → -80 dBm → 2 bars
       20% → -90 dBm → 1 bar
    """
    dbm = (signal_percent / 2) - 100
    if dbm >= -60:
        return 4
    elif dbm >= -70:
        return 3
    elif dbm >= -80:
        return 2
    else:
        return 1


def _freq_to_band(freq_str: str) -> str:
    """'5180 MHz' → '5GHz', '2437 MHz' → '2.4GHz', '6GHz 대역' → '6GHz'"""
    try:
        mhz = int(freq_str.split()[0])
        if mhz >= 5925:
            return "6GHz"
        elif mhz >= 4900:
            return "5GHz"
        else:
            return "2.4GHz"
    except (ValueError, IndexError):
        return ""


def _normalize_security(raw: str) -> str:
    """보안 문자열 정규화

    nmcli 출력 예: 'WPA2', 'WPA1 WPA2', 'WPA2 WPA3', '', '--'
    """
    raw = raw.strip()
    if not raw or raw == "--":
        return "open"
    if "WPA3" in raw:
        return "WPA3"
    if "WPA2" in raw:
        return "WPA2"
    if "WPA" in raw:
        return "WPA"
    return "open"


def _parse_connect_error(output_lower: str) -> str:
    """nmcli connect 출력에서 에러 코드 추출

    Args:
        output_lower: stdout + stderr를 합친 소문자 문자열

    Returns:
        에러 코드 문자열 또는 "" (성공)
    """
    if "successfully activated" in output_lower:
        return ""
    if "secrets were required" in output_lower or "wrong password" in output_lower:
        return "WRONG_PASSWORD"
    if "no network with ssid" in output_lower or "not found" in output_lower:
        return "SSID_NOT_FOUND"
    if "dhcp" in output_lower and "fail" in output_lower:
        return "DHCP_FAILED"
    if "timeout" in output_lower or "timed out" in output_lower:
        return "TIMEOUT"
    if "error" in output_lower or "fail" in output_lower:
        return "AUTH_FAILED"
    return ""


def _error_code_to_message(error_code: str) -> str:
    """에러 코드 → 사용자 메시지"""
    messages = {
        "WRONG_PASSWORD": "비밀번호가 올바르지 않습니다",
        "SSID_NOT_FOUND": "해당 Wi-Fi 네트워크를 찾을 수 없습니다",
        "TIMEOUT": "연결 타임아웃 (30초 초과)",
        "DHCP_FAILED": "IP 주소 획득 실패",
        "AUTH_FAILED": "인증 실패",
        "INTERNET_UNAVAILABLE": "Wi-Fi 연결 성공이나 인터넷 사용 불가",
        "UNKNOWN": "알 수 없는 오류가 발생했습니다",
    }
    return messages.get(error_code, "연결 실패")


async def _get_ip_address() -> str:
    """wlan0 IP 주소 조회

    Returns:
        IP 주소 문자열 또는 "" (실패)
    """
    try:
        stdout, _ = await _run_nmcli(
            [
                "nmcli", "-t",
                "-f", "IP4.ADDRESS",
                "device", "show", _WIFI_IFACE,
            ],
            timeout=_NMCLI_TIMEOUT,
        )
        for line in stdout.splitlines():
            if "IP4.ADDRESS" in line:
                # "IP4.ADDRESS[1]:192.168.1.100/24"
                _, _, value = line.partition(":")
                return value.strip().split("/")[0]
    except Exception as e:
        logger.warning("IP 주소 조회 실패: %s", e)
    return ""


async def _test_internet() -> bool:
    """인터넷 연결 테스트 (curl로 Ubuntu connectivity check)

    Returns:
        True: 인터넷 연결 가능
        False: 인터넷 연결 불가
    """
    try:
        proc = await asyncio.create_subprocess_exec(
            "curl",
            "-s",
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
```

---

## 5. 테스트 구현 스펙

### 5.1 `tests/wifi/test_wifi_manager.py` — 전체 코드

```python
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
        # 75% → dBm -62 → bars 4 (>= -60 아님, -70 이상 → 3)
        # 실제: dBm = int((75/2) - 100) = int(37.5 - 100) = int(-62.5) = -62
        # -70 <= -62 < -60 → bars = 3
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
        hostname_output = "emotionalchat\n"

        call_count = 0

        async def fake_create_subprocess(*args, **kwargs):
            nonlocal call_count
            call_count += 1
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

        import socket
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

        call_count = 0

        async def fake_create_subprocess(*args, **kwargs):
            nonlocal call_count
            call_count += 1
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
```

---

## 6. 파일별 구현 최종본

S1 팀이 실제로 생성해야 할 파일과 코드는 **Section 4 (상세 구현 스펙)**과 **Section 5 (테스트 구현 스펙)**에 명시된 그대로다. 추가 작업 없이 해당 코드를 그대로 사용한다.

### 6.1 디렉토리 구조

```
emotional-chat/
├── src/
│   └── wifi/
│       ├── __init__.py    ← Section 4.1 코드 사용
│       └── manager.py     ← Section 4.2 코드 사용
└── tests/
    └── wifi/
        ├── __init__.py    ← 빈 파일 (pytest 패키지 인식용)
        └── test_wifi_manager.py  ← Section 5.1 코드 사용
```

### 6.2 `tests/wifi/__init__.py`

```python
# pytest 패키지 인식용 빈 파일
```

---

## 7. 완료 기준 체크리스트

### 7.1 구현 완료 기준

- [ ] `src/wifi/__init__.py` 생성 완료
- [ ] `src/wifi/manager.py` 생성 완료 (600줄 이하)
- [ ] `tests/wifi/__init__.py` 생성 완료
- [ ] `tests/wifi/test_wifi_manager.py` 생성 완료

### 7.2 테스트 통과 기준

- [ ] `python -m pytest tests/wifi/ -v` 전체 통과
- [ ] 파싱 함수 단위 테스트 통과:
  - [ ] `TestParseDeviceShow` (3개 테스트)
  - [ ] `TestParseWifiList` (9개 테스트)
  - [ ] `TestSignalToBars` (6개 테스트)
  - [ ] `TestFreqToBand` (4개 테스트)
  - [ ] `TestNormalizeSecurity` (4개 테스트)
  - [ ] `TestParseConnectError` (6개 테스트)
- [ ] 통합 테스트 통과:
  - [ ] `TestGetDeviceInfo` (3개 테스트)
  - [ ] `TestScan` (6개 테스트)
  - [ ] `TestConnect` (8개 테스트)
  - [ ] `TestInternetTest` (4개 테스트)

### 7.3 인터페이스 계약 준수 기준

- [ ] `get_device_info()` 반환 딕셔너리에 8개 필드 모두 포함
  - [ ] `wifi_connected` (bool)
  - [ ] `ssid` (str, 미연결 시 "")
  - [ ] `ip` (str, 미연결 시 "")
  - [ ] `signal` (int, 미연결 시 0)
  - [ ] `security` (str, 미연결 시 "")
  - [ ] `frequency` (str, 미연결 시 "")
  - [ ] `hostname` (str, 실패 시 "")
  - [ ] `mac` (str, 실패 시 "")
- [ ] `scan()` 반환 항목에 6개 필드 모두 포함
  - [ ] `ssid`, `signal`, `signal_bars`, `security`, `frequency`, `connected`
  - [ ] `signal_bars` 범위: 1~4
  - [ ] `security` 값: "open" | "WPA" | "WPA2" | "WPA3"
  - [ ] 최대 30개, 신호 강도 내림차순 정렬
- [ ] `connect()` 콜백 phase 순서
  - [ ] connecting → authenticating → obtaining_ip → testing_internet → connected|failed
  - [ ] connected 시 extra에 `ip`, `internet` 포함
  - [ ] failed 시 extra에 `error_code` 포함
  - [ ] `connect()` 자체는 논블로킹 (즉시 반환)

### 7.4 품질 기준

- [ ] `manager.py` 600줄 이하
- [ ] Wi-Fi 비밀번호 로그 미출력 확인 (비밀번호가 포함된 cmd 로깅 시 앞 4개 인자만)
- [ ] nmcli 실패 시 예외 전파 없이 graceful degradation (get_device_info)
- [ ] asyncio.create_subprocess_exec 사용 (subprocess.run 사용 금지)

### 7.5 S3 팀 전달 기준

- [ ] `from src.wifi import WifiManager` import 정상 작동
- [ ] WifiManager 인터페이스 시그니처가 MASTER-PLAN Section 4.1과 일치
- [ ] S3 팀에 MockWifiManager 작성 가이드 제공 (인터페이스 계약 확인)

---

## 8. 주의 사항

### 8.1 보안

- `_connect_task` 내부에서 `password`를 로그에 절대 출력하지 않는다
- `_run_nmcli`에서 `cmd[:4]`만 로깅 (password 파라미터가 뒤에 오므로 안전)
- nmcli 명령어 전체를 DEBUG 레벨로도 출력하지 않는다

### 8.2 nmcli SIGNAL 필드 주의

- nmcli의 `SIGNAL` 필드는 **0~100 퍼센트** 값이다 (dBm이 아님)
- MASTER-PLAN의 `signal` 필드는 dBm 단위 → 변환 필수
- 변환 공식: `dBm = int((percent / 2) - 100)`

### 8.3 비동기 처리

- `connect()`는 `asyncio.create_task()`로 백그라운드 실행 → 즉시 반환
- 연결 중 블루투스 수신 루프 중단 없음
- `_run_nmcli` 내부에서 `asyncio.wait_for`로 타임아웃 처리

### 8.4 RPi 환경 의존성

- nmcli: `sudo apt install network-manager` (RPi에 기본 설치 확인 필요)
- curl: `sudo apt install curl` (대부분 기본 설치됨)
- wlan0 인터페이스 이름: RPi 표준 (다를 경우 `_WIFI_IFACE` 상수 수정)
- nmcli는 root 권한 없이 동작 가능 (현재 서버는 sudo 실행 전제)
