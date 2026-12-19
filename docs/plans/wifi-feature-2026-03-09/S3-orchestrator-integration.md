# S3 팀 구현 플랜: Orchestrator 통합

> **작성일**: 2026-03-09
> **버전**: v1.0
> **담당 파일**: `src/core/orchestrator.py`, `src/bluetooth/server.py`
> **의존 계약**: `MASTER-PLAN.md` Section 3 (프로토콜), Section 4.1 (WifiManager 인터페이스)

---

## 1. 구현 목표 및 범위

### 1.1 목표

`orchestrator.py`에 Wi-Fi 스캔·연결 핸들러를 추가하고, `server.py`에서 블루투스 연결 직후 `wifi_device_info`를 자동 전송한다.

### 1.2 담당 범위

| 파일 | 변경 유형 | 핵심 내용 |
|------|---------|---------|
| `src/core/orchestrator.py` | **기존 파일 수정** | WifiManager 주입, 신규 핸들러 3개 추가, `_setup_message_handler()` 패턴 도입 |
| `src/bluetooth/server.py` | **최소 수정** | `_replace_connection()` 내 `wifi_device_info` 자동 전송 1곳 추가 |
| `src/core/wifi_handlers.py` | **신규 파일** | Wi-Fi 핸들러 3개를 별도 파일로 분리 (600줄 제한 대응) |
| `tests/wifi/test_orchestrator_wifi.py` | **신규 파일** | Wi-Fi 핸들러 단위 테스트 |

### 1.3 담당하지 않는 범위

- `WifiManager` 실제 구현 (S1 팀 담당)
- `protocol.py`의 신규 타입 상수 추가 (S2 팀 담당)
- `handler.py`의 신규 라우팅 추가 (S2 팀 담당)

---

## 2. 파일 길이 제한 대응 전략

현재 `orchestrator.py`는 **570줄**이다. Wi-Fi 핸들러 코드를 직접 추가하면 600줄 제한을 즉시 초과한다.

### 2.1 분리 원칙

```
src/core/orchestrator.py      (현재 570줄 → 수정 후 약 590줄)
  ├── __init__()에 WifiManager 주입 (+15줄)
  ├── _setup_message_handler() 신규 메서드 (+10줄)
  ├── Wi-Fi 핸들러는 wifi_handlers.py로 위임 (orchestrator에 추가 없음)
  └── 기존 로직 그대로 유지

src/core/wifi_handlers.py     (신규, 약 120줄)
  ├── _on_wifi_scan_request()
  ├── _on_wifi_connect_request()
  └── _wifi_connect_task()
```

### 2.2 위임 패턴

`orchestrator.py`는 `WifiHandlers` 믹스인 인스턴스를 갖지 않는다. 대신 `orchestrator.py` 자신이 `WifiHandlersMixin`을 상속하여 메서드를 물려받는 방식을 사용한다. 이 방식이 기존 `self._bt_server.send()` 호출 패턴과 완전히 일치한다.

---

## 3. 독립 개발 전략

S1(WifiManager)과 S2(protocol 타입 상수)가 완성되기 전에 독립적으로 작업하기 위한 전략이다.

### 3.1 MockWifiManager

`tests/wifi/test_orchestrator_wifi.py` 상단에 아래 Mock을 정의한다. S1 팀의 `WifiManager` 인터페이스(MASTER-PLAN Section 4.1)를 그대로 따른다.

```python
# tests/wifi/test_orchestrator_wifi.py

from typing import Callable, Awaitable
import asyncio

class MockWifiManager:
    """S1 팀 WifiManager 인터페이스의 테스트용 Mock

    MASTER-PLAN Section 4.1의 인터페이스를 구현한다.
    실제 nmcli 호출 없이 지정된 결과를 반환한다.
    """

    def __init__(
        self,
        device_info: dict | None = None,
        scan_result: list[dict] | None = None,
        connect_phases: list[tuple[str, str, dict]] | None = None,
    ) -> None:
        self._device_info = device_info or {
            "wifi_connected": True,
            "ssid": "TestNetwork",
            "ip": "192.168.1.100",
            "signal": -52,
            "security": "WPA2",
            "frequency": "5GHz",
            "hostname": "emotionalchat",
            "mac": "B8:27:EB:AA:BB:CC",
        }
        self._scan_result = scan_result or [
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
        # connect_phases: [(phase, message, extra_dict), ...]
        # 지정하지 않으면 연결 성공 시나리오
        self._connect_phases = connect_phases or [
            ("connecting", "연결 시도 중...", {}),
            ("authenticating", "인증 진행 중...", {}),
            ("obtaining_ip", "IP 주소 획득 중...", {}),
            ("testing_internet", "인터넷 연결 테스트 중...", {}),
            ("connected", "Wi-Fi 연결 성공, 인터넷 사용 가능", {"ip": "192.168.1.100", "internet": True}),
        ]

    async def get_device_info(self) -> dict:
        return self._device_info.copy()

    async def scan(self) -> list[dict]:
        return list(self._scan_result)

    async def connect(
        self,
        ssid: str,
        password: str,
        status_callback: Callable[[str, str, dict], Awaitable[None]],
    ) -> None:
        for phase, message, extra in self._connect_phases:
            await status_callback(phase, message, extra)
            await asyncio.sleep(0)  # 이벤트 루프 양보
```

### 3.2 임시 타입 상수 (S2 완성 전 사용)

`src/core/wifi_handlers.py` 파일 상단에 아래 상수를 직접 정의한다. S2 팀이 `protocol.py`에 추가하면 이 정의를 제거하고 import로 교체한다.

```python
# S2 팀 작업 완료 전까지 임시 사용
# S2 완성 후: from src.bluetooth.protocol import MessageType 의 상수로 교체
_WIFI_SCAN_REQUEST = "wifi_scan_request"
_WIFI_CONNECT_REQUEST = "wifi_connect_request"
_WIFI_DEVICE_INFO = "wifi_device_info"
_WIFI_SCAN_RESULT = "wifi_scan_result"
_WIFI_CONNECT_ACK = "wifi_connect_ack"
_WIFI_STATUS = "wifi_status"
```

### 3.3 통합 시 교체 작업

| 교체 항목 | 현재 (독립 개발) | 통합 후 |
|---------|--------------|-------|
| WifiManager 주입 | `MockWifiManager` 인스턴스 | `WifiManager()` 실제 인스턴스 |
| 타입 상수 | `wifi_handlers.py` 내 `_WIFI_*` 로컬 상수 | `from src.bluetooth.protocol import MessageType` |
| 핸들러 등록 | `orchestrator.py`에서 로컬 메서드 직접 등록 | S2의 `handler.py` 확장과 연동 |

---

## 4. `orchestrator.py` 수정 스펙

### 4.1 현재 파일 구조 요약 (수정 전)

```
ConversationOrchestrator (570줄)
  __init__()
    └── MessageHandler(on_wifi_config=self._on_wifi_config, ...)  ← 직접 등록
  _on_wifi_config()   ← 기존 Wi-Fi 설정 저장 핸들러 (삭제 금지)
  _on_chat(), _on_setting(), ... ← 기존 핸들러들
```

### 4.2 수정 후 구조

```
ConversationOrchestrator (약 590줄)
  __init__()
    ├── self._wifi_manager = wifi_manager  ← 신규 주입
    └── _setup_message_handler() 호출로 교체
  _setup_message_handler()   ← 신규: 핸들러 등록 분리
  _on_wifi_config()          ← 기존 유지 (하위 호환)
  _on_wifi_scan_request()    ← wifi_handlers.py에서 상속
  _on_wifi_connect_request() ← wifi_handlers.py에서 상속
  _wifi_connect_task()       ← wifi_handlers.py에서 상속
```

### 4.3 `__init__()` 수정

**변경 위치**: `orchestrator.py` line 48, `__init__` 시그니처와 초기화 블록

```python
# === 변경 전 ===
def __init__(
    self,
    config: ConfigManager,
    event_bus: EventBus,
    app_state: AppState,
    data_dir: str,
    dashboard=None,
    stop_event: asyncio.Event | None = None,
) -> None:
    ...
    # Bluetooth (RFCOMM)
    self._msg_handler = MessageHandler(
        on_setting=self._on_setting,
        on_mic_control=self._on_mic_control,
        on_chat=self._on_chat,
        on_wifi_config=self._on_wifi_config,
        on_status_request=self._on_status_request,
        on_settings_request=self._on_settings_request,
        on_pong=self._on_pong,
    )
    self._bt_server = BluetoothServer(
        bt_config=config.get_section("bluetooth"),
        on_message=self._msg_handler.handle,
        app_state=self._app_state,
    )

    # BT 재시도 태스크
    self._bt_retry_task: asyncio.Task | None = None

# === 변경 후 ===
def __init__(
    self,
    config: ConfigManager,
    event_bus: EventBus,
    app_state: AppState,
    data_dir: str,
    dashboard=None,
    stop_event: asyncio.Event | None = None,
    wifi_manager=None,  # WifiManager 인스턴스 (선택적 주입)
) -> None:
    ...
    # Wi-Fi Manager (선택적 주입 — None이면 Wi-Fi 기능 비활성)
    self._wifi_manager = wifi_manager

    # Bluetooth (RFCOMM)
    self._msg_handler = self._setup_message_handler()
    self._bt_server = BluetoothServer(
        bt_config=config.get_section("bluetooth"),
        on_message=self._msg_handler.handle,
        app_state=self._app_state,
    )

    # BT 재시도 태스크
    self._bt_retry_task: asyncio.Task | None = None
```

### 4.4 `_setup_message_handler()` 신규 메서드

기존 `__init__`에 인라인으로 있던 `MessageHandler(...)` 생성을 별도 메서드로 분리한다. S2 팀의 신규 콜백(`on_wifi_scan_request`, `on_wifi_connect_request`)은 S2 완성 후 여기에 추가한다.

**추가 위치**: `orchestrator.py` 내 `__init__()` 다음 (line 137 앞)

```python
def _setup_message_handler(self) -> MessageHandler:
    """MessageHandler 생성 및 콜백 등록

    S2 팀의 handler.py 확장 완료 후, on_wifi_scan_request와
    on_wifi_connect_request를 여기에 추가한다.
    """
    return MessageHandler(
        on_setting=self._on_setting,
        on_mic_control=self._on_mic_control,
        on_chat=self._on_chat,
        on_wifi_config=self._on_wifi_config,
        on_status_request=self._on_status_request,
        on_settings_request=self._on_settings_request,
        on_pong=self._on_pong,
        # S2 팀 완성 후 아래 두 줄 추가:
        # on_wifi_scan_request=self._on_wifi_scan_request,
        # on_wifi_connect_request=self._on_wifi_connect_request,
    )
```

### 4.5 기존 `_on_wifi_config()` 유지 방침

기존 메서드는 **그대로 유지**한다 (MASTER-PLAN Section 7.1 하위 호환성 요구사항).

```python
# orchestrator.py line 367-374 — 변경 없음
async def _on_wifi_config(self, ssid: str, password: str) -> None:
    """Wi-Fi 설정 (기존 — 하위 호환성 유지)"""
    self._config.update_setting("network", "wifi_ssid", ssid)
    self._config.update_setting("network", "wifi_password", password)
    await self._bt_server.send(
        MessageProtocol.make_setting_ack("wifi_config", True)
    )
    logger.info("Wi-Fi 설정 저장: %s", ssid)
```

### 4.6 import 추가

`orchestrator.py` 상단 import 블록에 아래를 추가한다.

```python
# 기존 import 블록 끝에 추가
from src.core.wifi_handlers import WifiHandlersMixin
```

`ConversationOrchestrator` 클래스 선언을 믹스인 상속으로 변경한다.

```python
# === 변경 전 ===
class ConversationOrchestrator:

# === 변경 후 ===
class ConversationOrchestrator(WifiHandlersMixin):
```

---

## 5. `src/core/wifi_handlers.py` 신규 파일 전체 코드

이 파일이 Wi-Fi 핸들러 3개를 담당한다. `orchestrator.py`의 600줄 제한을 지키기 위해 별도 파일로 분리한다.

```python
"""Wi-Fi 핸들러 믹스인

ConversationOrchestrator에 Wi-Fi 스캔/연결 기능을 추가한다.
orchestrator.py의 600줄 제한을 지키기 위해 별도 파일로 분리한다.

사용법:
    class ConversationOrchestrator(WifiHandlersMixin):
        ...
        # self._wifi_manager: WifiManager 인스턴스 (또는 None)
        # self._bt_server: BluetoothServer 인스턴스
"""
import asyncio
import logging

logger = logging.getLogger(__name__)

# S2 팀 작업 완료 전까지 임시 타입 상수
# S2 완성 후: from src.bluetooth.protocol import MessageType 의 상수로 교체
_WIFI_SCAN_REQUEST = "wifi_scan_request"
_WIFI_CONNECT_REQUEST = "wifi_connect_request"
_WIFI_DEVICE_INFO = "wifi_device_info"
_WIFI_SCAN_RESULT = "wifi_scan_result"
_WIFI_CONNECT_ACK = "wifi_connect_ack"
_WIFI_STATUS = "wifi_status"


class WifiHandlersMixin:
    """Wi-Fi 스캔·연결 핸들러 믹스인

    ConversationOrchestrator가 이 믹스인을 상속하여
    _on_wifi_scan_request(), _on_wifi_connect_request(),
    _wifi_connect_task() 메서드를 사용한다.

    이 믹스인이 의존하는 속성 (orchestrator에 반드시 존재해야 함):
        self._wifi_manager: WifiManager | None
        self._bt_server: BluetoothServer
    """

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
            await self._bt_server.send({
                "type": _WIFI_SCAN_RESULT,
                "networks": [],
            })
            return

        try:
            networks = await self._wifi_manager.scan()
            logger.info("Wi-Fi 스캔 완료: %d개 네트워크 발견", len(networks))
            await self._bt_server.send({
                "type": _WIFI_SCAN_RESULT,
                "networks": networks,
            })
        except Exception as e:
            logger.error("Wi-Fi 스캔 오류: %s", e)
            await self._bt_server.send({
                "type": _WIFI_SCAN_RESULT,
                "networks": [],
            })

    async def _on_wifi_connect_request(self, ssid: str, password: str) -> None:
        """Wi-Fi 연결 요청 처리 (비동기, 논블로킹)

        수신 메시지: {"type": "wifi_connect_request", "ssid": "...", "password": "..."}
        즉시 응답: {"type": "wifi_connect_ack", "ssid": "...", "accepted": true}
        이후 비동기: _wifi_connect_task()에서 실시간 wifi_status 전송

        MASTER-PLAN Section 7.2: Wi-Fi 연결은 최대 30초 소요 가능.
        asyncio.create_task()로 백그라운드 실행하여 BT 수신 루프를 차단하지 않는다.
        """
        logger.info("Wi-Fi 연결 요청: ssid=%s", ssid)

        # 유효성 검사
        if not ssid:
            logger.warning("wifi_connect_request: ssid 없음 — 거부")
            await self._bt_server.send({
                "type": _WIFI_CONNECT_ACK,
                "ssid": "",
                "accepted": False,
            })
            return

        # 즉시 수락 확인 전송 (연결 완료가 아님)
        await self._bt_server.send({
            "type": _WIFI_CONNECT_ACK,
            "ssid": ssid,
            "accepted": True,
        })

        if self._wifi_manager is None:
            logger.warning("WifiManager 미주입 — 연결 시도 불가")
            await self._bt_server.send({
                "type": _WIFI_STATUS,
                "ssid": ssid,
                "phase": "failed",
                "error_code": "UNKNOWN",
                "message": "Wi-Fi 관리 모듈이 초기화되지 않았습니다",
            })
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

        보안: password는 로그에 출력하지 않는다.
        """

        async def status_callback(
            phase: str, message: str, extra: dict
        ) -> None:
            """WifiManager → BT 브릿지 콜백"""
            msg: dict = {
                "type": _WIFI_STATUS,
                "ssid": ssid,
                "phase": phase,
                "message": message,
            }
            # connected: ip, internet 필드 추가
            if phase == "connected":
                msg["ip"] = extra.get("ip", "")
                msg["internet"] = extra.get("internet", False)
            # failed: error_code 필드 추가
            elif phase == "failed":
                msg["error_code"] = extra.get("error_code", "UNKNOWN")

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
            await self._bt_server.send({
                "type": _WIFI_STATUS,
                "ssid": ssid,
                "phase": "failed",
                "error_code": "UNKNOWN",
                "message": f"연결 처리 중 오류 발생: {e}",
            })
```

---

## 6. `server.py` 수정 스펙

### 6.1 수정 목표

블루투스 연결 직후 기존 `status` 메시지 다음에 `wifi_device_info`를 자동 전송한다.

### 6.2 수정 위치

`_replace_connection()` 메서드의 Lock 해제 후 자동 전송 블록 (현재 line 369-373).

**현재 코드:**

```python
# server.py line 364-373
        # Lock 밖에서 앱 상태 업데이트
        if self._app_state:
            await self._app_state.set_bt_connected(True)
        logger.info("RFCOMM 클라이언트 연결: %s (conn_id=%d)", addr, conn_id)

        # 계약서 v2.0 3절: 연결 직후 status 자동 전송
        if self._app_state:
            status_msg = self._app_state.to_status_dict()
            await self.send(status_msg)
            logger.info("연결 직후 status 자동 전송: %s", status_msg.get("state"))
```

**변경 후 코드 (diff):**

```python
        # Lock 밖에서 앱 상태 업데이트
        if self._app_state:
            await self._app_state.set_bt_connected(True)
        logger.info("RFCOMM 클라이언트 연결: %s (conn_id=%d)", addr, conn_id)

        # 계약서 v2.0 3절: 연결 직후 status 자동 전송
        if self._app_state:
            status_msg = self._app_state.to_status_dict()
            await self.send(status_msg)
            logger.info("연결 직후 status 자동 전송: %s", status_msg.get("state"))

        # Wi-Fi 기능 확장: 연결 직후 wifi_device_info 자동 전송
        # MASTER-PLAN Section 3.2: status 메시지 다음에 전송
        if self._on_wifi_device_info:
            try:
                await self._on_wifi_device_info()
            except Exception as e:
                logger.warning("wifi_device_info 자동 전송 실패: %s", e)
```

### 6.3 `BluetoothServer.__init__()` 수정

`_on_wifi_device_info` 콜백을 생성자 파라미터로 추가한다.

**현재 코드:**

```python
# server.py line 49-58
    def __init__(
        self,
        bt_config: dict,
        on_message: AsyncHandler,
        app_state=None,
    ) -> None:
        self._device_name = bt_config.get("device_name", "EmotionalChat")
        self._auto_accept = bt_config.get("auto_accept", True)
        self._on_message = on_message
        self._app_state = app_state
```

**변경 후 코드:**

```python
    def __init__(
        self,
        bt_config: dict,
        on_message: AsyncHandler,
        app_state=None,
        on_wifi_device_info: AsyncHandler | None = None,  # 신규 (선택적)
    ) -> None:
        self._device_name = bt_config.get("device_name", "EmotionalChat")
        self._auto_accept = bt_config.get("auto_accept", True)
        self._on_message = on_message
        self._app_state = app_state
        self._on_wifi_device_info = on_wifi_device_info  # 신규
```

### 6.4 `orchestrator.py`에서 BluetoothServer 생성 시 콜백 전달

`orchestrator.py`의 `__init__()` 내 `BluetoothServer` 생성 코드를 업데이트한다.

```python
        self._bt_server = BluetoothServer(
            bt_config=config.get_section("bluetooth"),
            on_message=self._msg_handler.handle,
            app_state=self._app_state,
            on_wifi_device_info=self._send_wifi_device_info,  # 신규
        )
```

그리고 `wifi_handlers.py`에 `_send_wifi_device_info()` 메서드를 추가한다 (아래 Section 7에서 전체 코드에 포함됨).

---

## 7. `wifi_handlers.py` 전체 최종 코드 (업데이트)

Section 5에서 작성한 코드에 `_send_wifi_device_info()` 메서드를 추가한 최종 버전이다.

```python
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

logger = logging.getLogger(__name__)

# S2 팀 작업 완료 전까지 임시 타입 상수
# S2 완성 후: from src.bluetooth.protocol import MessageType 의 상수로 교체
_WIFI_SCAN_REQUEST = "wifi_scan_request"
_WIFI_CONNECT_REQUEST = "wifi_connect_request"
_WIFI_DEVICE_INFO = "wifi_device_info"
_WIFI_SCAN_RESULT = "wifi_scan_result"
_WIFI_CONNECT_ACK = "wifi_connect_ack"
_WIFI_STATUS = "wifi_status"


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
            msg = {
                "type": _WIFI_DEVICE_INFO,
                "wifi_connected": info.get("wifi_connected", False),
                "ssid": info.get("ssid", ""),
                "ip": info.get("ip", ""),
                "signal": info.get("signal", 0),
                "security": info.get("security", ""),
                "frequency": info.get("frequency", ""),
                "hostname": info.get("hostname", ""),
                "mac": info.get("mac", ""),
            }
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
            await self._bt_server.send({
                "type": _WIFI_SCAN_RESULT,
                "networks": [],
            })
            return

        try:
            networks = await self._wifi_manager.scan()
            logger.info("Wi-Fi 스캔 완료: %d개 네트워크 발견", len(networks))
            await self._bt_server.send({
                "type": _WIFI_SCAN_RESULT,
                "networks": networks,
            })
        except Exception as e:
            logger.error("Wi-Fi 스캔 오류: %s", e)
            await self._bt_server.send({
                "type": _WIFI_SCAN_RESULT,
                "networks": [],
            })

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
            await self._bt_server.send({
                "type": _WIFI_CONNECT_ACK,
                "ssid": "",
                "accepted": False,
            })
            return

        # 즉시 수락 확인 전송 (연결 완료가 아님)
        await self._bt_server.send({
            "type": _WIFI_CONNECT_ACK,
            "ssid": ssid,
            "accepted": True,
        })

        if self._wifi_manager is None:
            logger.warning("WifiManager 미주입 — 연결 시도 불가")
            await self._bt_server.send({
                "type": _WIFI_STATUS,
                "ssid": ssid,
                "phase": "failed",
                "error_code": "UNKNOWN",
                "message": "Wi-Fi 관리 모듈이 초기화되지 않았습니다",
            })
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
            msg: dict = {
                "type": _WIFI_STATUS,
                "ssid": ssid,
                "phase": phase,
                "message": message,
            }
            # connected: ip, internet 필드 추가
            if phase == "connected":
                msg["ip"] = extra.get("ip", "")
                msg["internet"] = extra.get("internet", False)
            # failed: error_code 필드 추가
            elif phase == "failed":
                msg["error_code"] = extra.get("error_code", "UNKNOWN")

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
            await self._bt_server.send({
                "type": _WIFI_STATUS,
                "ssid": ssid,
                "phase": "failed",
                "error_code": "UNKNOWN",
                "message": f"연결 처리 중 오류 발생: {e}",
            })
```

---

## 8. 테스트 코드

### 8.1 파일 위치

`tests/wifi/test_orchestrator_wifi.py` (신규)

### 8.2 전체 테스트 코드

```python
"""Wi-Fi 핸들러 단위 테스트

테스트 대상: src/core/wifi_handlers.py (WifiHandlersMixin)
테스트 전략: MockWifiManager + MockBluetoothServer 사용
             실제 BT/nmcli 호출 없이 핸들러 로직만 검증
"""
import asyncio
import pytest
from typing import Callable, Awaitable
from unittest.mock import AsyncMock, MagicMock


# ─── Mock 클래스 ────────────────────────────────────────────


class MockWifiManager:
    """S1 팀 WifiManager 인터페이스의 테스트용 Mock

    MASTER-PLAN Section 4.1의 인터페이스를 구현한다.
    실제 nmcli 호출 없이 지정된 결과를 반환한다.
    """

    def __init__(
        self,
        device_info: dict | None = None,
        scan_result: list[dict] | None = None,
        connect_phases: list[tuple[str, str, dict]] | None = None,
        connect_raises: Exception | None = None,
    ) -> None:
        self._device_info = device_info or {
            "wifi_connected": True,
            "ssid": "TestNetwork",
            "ip": "192.168.1.100",
            "signal": -52,
            "security": "WPA2",
            "frequency": "5GHz",
            "hostname": "emotionalchat",
            "mac": "B8:27:EB:AA:BB:CC",
        }
        self._scan_result = scan_result or [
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
        self._connect_phases = connect_phases or [
            ("connecting", "연결 시도 중...", {}),
            ("authenticating", "인증 진행 중...", {}),
            ("obtaining_ip", "IP 주소 획득 중...", {}),
            ("testing_internet", "인터넷 연결 테스트 중...", {}),
            ("connected", "Wi-Fi 연결 성공", {"ip": "192.168.1.100", "internet": True}),
        ]
        self._connect_raises = connect_raises

    async def get_device_info(self) -> dict:
        return self._device_info.copy()

    async def scan(self) -> list[dict]:
        return list(self._scan_result)

    async def connect(
        self,
        ssid: str,
        password: str,
        status_callback: Callable[[str, str, dict], Awaitable[None]],
    ) -> None:
        if self._connect_raises:
            raise self._connect_raises
        for phase, message, extra in self._connect_phases:
            await status_callback(phase, message, extra)
            await asyncio.sleep(0)


class MockBluetoothServer:
    """BluetoothServer의 send() 메서드만 모킹"""

    def __init__(self) -> None:
        self.sent_messages: list[dict] = []

    async def send(self, msg: dict) -> bool:
        self.sent_messages.append(msg)
        return True

    def get_sent(self, msg_type: str) -> list[dict]:
        """특정 type의 전송된 메시지만 반환"""
        return [m for m in self.sent_messages if m.get("type") == msg_type]

    def last_sent(self, msg_type: str) -> dict | None:
        """특정 type의 마지막 전송 메시지 반환"""
        msgs = self.get_sent(msg_type)
        return msgs[-1] if msgs else None


class WifiHandlersTarget:
    """WifiHandlersMixin을 테스트하기 위한 최소 타겟 클래스

    실제 ConversationOrchestrator 없이 믹스인만 독립적으로 테스트한다.
    """
    from src.core.wifi_handlers import WifiHandlersMixin

    class _Target(WifiHandlersMixin):
        def __init__(self, wifi_manager, bt_server):
            self._wifi_manager = wifi_manager
            self._bt_server = bt_server

    @classmethod
    def create(cls, wifi_manager=None, bt_server=None):
        bt_server = bt_server or MockBluetoothServer()
        return cls._Target(wifi_manager, bt_server), bt_server


# ─── 픽스처 ────────────────────────────────────────────────


@pytest.fixture
def mock_bt_server():
    return MockBluetoothServer()


@pytest.fixture
def mock_wifi_manager():
    return MockWifiManager()


@pytest.fixture
def target_with_wifi(mock_wifi_manager, mock_bt_server):
    """WifiManager가 주입된 타겟"""
    from src.core.wifi_handlers import WifiHandlersMixin

    class Target(WifiHandlersMixin):
        def __init__(self):
            self._wifi_manager = mock_wifi_manager
            self._bt_server = mock_bt_server

    return Target(), mock_bt_server


@pytest.fixture
def target_no_wifi(mock_bt_server):
    """WifiManager가 주입되지 않은 타겟"""
    from src.core.wifi_handlers import WifiHandlersMixin

    class Target(WifiHandlersMixin):
        def __init__(self):
            self._wifi_manager = None
            self._bt_server = mock_bt_server

    return Target(), mock_bt_server


# ─── _send_wifi_device_info 테스트 ─────────────────────────


class TestSendWifiDeviceInfo:

    @pytest.mark.asyncio
    async def test_전송_성공(self, target_with_wifi):
        """WifiManager가 있을 때 wifi_device_info 메시지 전송"""
        target, bt = target_with_wifi

        await target._send_wifi_device_info()

        sent = bt.last_sent("wifi_device_info")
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
    async def test_wifi_미연결_상태(self, mock_bt_server):
        """Wi-Fi 미연결 상태에서 wifi_connected=False, 나머지 빈값"""
        from src.core.wifi_handlers import WifiHandlersMixin

        disconnected_mgr = MockWifiManager(device_info={
            "wifi_connected": False,
            "ssid": "",
            "ip": "",
            "signal": 0,
            "security": "",
            "frequency": "",
            "hostname": "emotionalchat",
            "mac": "B8:27:EB:AA:BB:CC",
        })

        class Target(WifiHandlersMixin):
            def __init__(self):
                self._wifi_manager = disconnected_mgr
                self._bt_server = mock_bt_server

        target = Target()
        await target._send_wifi_device_info()

        sent = mock_bt_server.last_sent("wifi_device_info")
        assert sent is not None
        assert sent["wifi_connected"] is False
        assert sent["ssid"] == ""
        assert sent["ip"] == ""

    @pytest.mark.asyncio
    async def test_wifi_manager_없을_때_스킵(self, target_no_wifi):
        """WifiManager 미주입 시 메시지 전송 없음"""
        target, bt = target_no_wifi

        await target._send_wifi_device_info()

        assert len(bt.get_sent("wifi_device_info")) == 0


# ─── _on_wifi_scan_request 테스트 ──────────────────────────


class TestOnWifiScanRequest:

    @pytest.mark.asyncio
    async def test_스캔_성공(self, target_with_wifi):
        """스캔 성공 시 networks 배열이 포함된 wifi_scan_result 전송"""
        target, bt = target_with_wifi

        await target._on_wifi_scan_request()

        sent = bt.last_sent("wifi_scan_result")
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

        sent = bt.last_sent("wifi_scan_result")
        assert sent is not None
        assert sent["networks"] == []

    @pytest.mark.asyncio
    async def test_스캔_오류_시_빈_목록(self, mock_bt_server):
        """WifiManager.scan()이 예외 발생 시 빈 목록 반환"""
        from src.core.wifi_handlers import WifiHandlersMixin

        class FailingWifiManager:
            async def get_device_info(self):
                return {}

            async def scan(self):
                raise RuntimeError("nmcli 실행 실패")

            async def connect(self, ssid, password, status_callback):
                pass

        class Target(WifiHandlersMixin):
            def __init__(self):
                self._wifi_manager = FailingWifiManager()
                self._bt_server = mock_bt_server

        target = Target()
        await target._on_wifi_scan_request()

        sent = mock_bt_server.last_sent("wifi_scan_result")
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
        await asyncio.sleep(0)

        ack = bt.last_sent("wifi_connect_ack")
        assert ack is not None
        assert ack["ssid"] == "HomeNetwork"
        assert ack["accepted"] is True

    @pytest.mark.asyncio
    async def test_ssid_없을_때_거부(self, target_with_wifi):
        """ssid 빈값이면 accepted=False로 즉시 거부"""
        target, bt = target_with_wifi

        await target._on_wifi_connect_request("", "password")

        ack = bt.last_sent("wifi_connect_ack")
        assert ack is not None
        assert ack["accepted"] is False

    @pytest.mark.asyncio
    async def test_wifi_manager_없을_때_failed_전송(self, target_no_wifi):
        """WifiManager 미주입 시 ack(accepted=True) + failed status 전송"""
        target, bt = target_no_wifi

        await target._on_wifi_connect_request("HomeNetwork", "password")

        ack = bt.last_sent("wifi_connect_ack")
        assert ack is not None
        assert ack["accepted"] is True

        status = bt.last_sent("wifi_status")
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

        statuses = bt.get_sent("wifi_status")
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
            (s for s in bt.get_sent("wifi_status") if s["phase"] == "connected"),
            None,
        )
        assert connected_msg is not None
        assert connected_msg["ip"] == "192.168.1.100"
        assert connected_msg["internet"] is True

    @pytest.mark.asyncio
    async def test_연결_실패_시나리오(self, mock_bt_server):
        """연결 실패 시 failed phase + error_code 전송"""
        from src.core.wifi_handlers import WifiHandlersMixin

        fail_mgr = MockWifiManager(connect_phases=[
            ("connecting", "연결 시도 중...", {}),
            ("authenticating", "인증 진행 중...", {}),
            ("failed", "비밀번호가 올바르지 않습니다", {"error_code": "WRONG_PASSWORD"}),
        ])

        class Target(WifiHandlersMixin):
            def __init__(self):
                self._wifi_manager = fail_mgr
                self._bt_server = mock_bt_server

        target = Target()
        await target._wifi_connect_task("HomeNetwork", "wrongpassword")

        failed_msg = next(
            (s for s in mock_bt_server.get_sent("wifi_status") if s["phase"] == "failed"),
            None,
        )
        assert failed_msg is not None
        assert failed_msg["error_code"] == "WRONG_PASSWORD"

    @pytest.mark.asyncio
    async def test_wifi_manager_예외_처리(self, mock_bt_server):
        """WifiManager.connect()가 예외 발생 시 failed status 전송"""
        from src.core.wifi_handlers import WifiHandlersMixin

        err_mgr = MockWifiManager(connect_raises=RuntimeError("시스템 오류"))

        class Target(WifiHandlersMixin):
            def __init__(self):
                self._wifi_manager = err_mgr
                self._bt_server = mock_bt_server

        target = Target()
        await target._wifi_connect_task("HomeNetwork", "password")

        failed_msg = mock_bt_server.last_sent("wifi_status")
        assert failed_msg is not None
        assert failed_msg["phase"] == "failed"
        assert failed_msg["error_code"] == "UNKNOWN"
        assert "시스템 오류" in failed_msg["message"]

    @pytest.mark.asyncio
    async def test_모든_status에_ssid_포함(self, target_with_wifi):
        """모든 wifi_status 메시지에 ssid 필드 포함"""
        target, bt = target_with_wifi

        await target._wifi_connect_task("HomeNetwork", "password")

        for status in bt.get_sent("wifi_status"):
            assert status["ssid"] == "HomeNetwork"

    @pytest.mark.asyncio
    async def test_오픈_네트워크_빈_패스워드(self, mock_bt_server):
        """오픈 네트워크 연결 (password 빈 문자열)"""
        from src.core.wifi_handlers import WifiHandlersMixin

        open_mgr = MockWifiManager(connect_phases=[
            ("connecting", "연결 시도 중...", {}),
            ("obtaining_ip", "IP 주소 획득 중...", {}),
            ("connected", "연결 성공", {"ip": "10.0.0.5", "internet": True}),
        ])

        class Target(WifiHandlersMixin):
            def __init__(self):
                self._wifi_manager = open_mgr
                self._bt_server = mock_bt_server

        target = Target()
        await target._wifi_connect_task("OpenHotspot", "")  # 빈 패스워드

        connected_msg = next(
            (s for s in mock_bt_server.get_sent("wifi_status") if s["phase"] == "connected"),
            None,
        )
        assert connected_msg is not None
        assert connected_msg["ip"] == "10.0.0.5"


# ─── 통합: _on_wifi_connect_request → _wifi_connect_task ───


class TestConnectRequestIntegration:

    @pytest.mark.asyncio
    async def test_요청_수신_후_전체_흐름(self, mock_wifi_manager, mock_bt_server):
        """연결 요청 수신부터 최종 connected status까지 전체 흐름 검증"""
        from src.core.wifi_handlers import WifiHandlersMixin

        class Target(WifiHandlersMixin):
            def __init__(self):
                self._wifi_manager = mock_wifi_manager
                self._bt_server = mock_bt_server

        target = Target()

        # 연결 요청
        await target._on_wifi_connect_request("HomeNetwork", "password123")

        # create_task가 실행되도록 이벤트 루프 양보
        await asyncio.sleep(0.1)

        # ack 확인
        ack = mock_bt_server.last_sent("wifi_connect_ack")
        assert ack is not None
        assert ack["accepted"] is True

        # 최종 connected 확인
        connected = next(
            (s for s in mock_bt_server.get_sent("wifi_status") if s["phase"] == "connected"),
            None,
        )
        assert connected is not None
        assert connected["internet"] is True
```

---

## 9. 완료 기준 체크리스트

### 9.1 코드 구현 체크리스트

- [ ] `src/core/wifi_handlers.py` 신규 파일 생성 완료
  - [ ] `WifiHandlersMixin` 클래스 정의
  - [ ] `_send_wifi_device_info()` 구현
  - [ ] `_on_wifi_scan_request()` 구현
  - [ ] `_on_wifi_connect_request()` 구현
  - [ ] `_wifi_connect_task()` 구현
  - [ ] 파일 라인 수 150줄 이내 확인

- [ ] `src/core/orchestrator.py` 수정 완료
  - [ ] `WifiHandlersMixin` import 추가
  - [ ] `ConversationOrchestrator(WifiHandlersMixin)` 상속 변경
  - [ ] `__init__()` 시그니처에 `wifi_manager=None` 파라미터 추가
  - [ ] `self._wifi_manager = wifi_manager` 초기화 추가
  - [ ] `_setup_message_handler()` 메서드 신규 추가
  - [ ] `BluetoothServer` 생성 시 `on_wifi_device_info=self._send_wifi_device_info` 추가
  - [ ] 기존 `_on_wifi_config()` 유지 확인
  - [ ] 파일 라인 수 600줄 이내 확인

- [ ] `src/bluetooth/server.py` 수정 완료
  - [ ] `__init__()` 에 `on_wifi_device_info` 파라미터 추가 (선택적, 기본값 None)
  - [ ] `_replace_connection()` 내 `wifi_device_info` 자동 전송 코드 추가
  - [ ] 기존 `status` 자동 전송 코드 유지 확인

### 9.2 테스트 체크리스트

- [ ] `tests/wifi/` 디렉토리 생성 완료
- [ ] `tests/wifi/__init__.py` 생성 완료
- [ ] `tests/wifi/test_orchestrator_wifi.py` 파일 작성 완료
- [ ] 아래 테스트 케이스 모두 통과:
  - [ ] `test_전송_성공` — wifi_device_info 전송 검증
  - [ ] `test_wifi_미연결_상태` — 빈값 필드 검증
  - [ ] `test_wifi_manager_없을_때_스킵` — 미주입 처리
  - [ ] `test_스캔_성공` — networks 배열 구조 검증
  - [ ] `test_wifi_manager_없을_때_빈_목록` — 빈 배열 반환
  - [ ] `test_스캔_오류_시_빈_목록` — 예외 처리
  - [ ] `test_즉시_ack_전송` — 즉시 응답 검증
  - [ ] `test_ssid_없을_때_거부` — 유효성 검사
  - [ ] `test_wifi_manager_없을_때_failed_전송` — 미주입 실패 처리
  - [ ] `test_연결_성공_전체_흐름` — 전체 phase 순서
  - [ ] `test_connected_phase_추가_필드` — ip, internet 필드
  - [ ] `test_연결_실패_시나리오` — WRONG_PASSWORD 오류
  - [ ] `test_wifi_manager_예외_처리` — 런타임 예외 처리
  - [ ] `test_모든_status에_ssid_포함` — ssid 누락 방지
  - [ ] `test_오픈_네트워크_빈_패스워드` — 오픈망 처리
  - [ ] `test_요청_수신_후_전체_흐름` — 통합 시나리오

### 9.3 프로토콜 일치 확인

- [ ] 전송 메시지의 `type` 값이 MASTER-PLAN Section 3과 일치
  - [ ] `wifi_device_info` 필드: `wifi_connected`, `ssid`, `ip`, `signal`, `security`, `frequency`, `hostname`, `mac`
  - [ ] `wifi_scan_result` 필드: `networks` (배열)
  - [ ] `wifi_connect_ack` 필드: `ssid`, `accepted`
  - [ ] `wifi_status` 필드: `ssid`, `phase`, `message` + 조건부 `ip`, `internet`, `error_code`
- [ ] `connected` phase에 `ip`, `internet` 필드 포함 확인
- [ ] `failed` phase에 `error_code` 필드 포함 확인

### 9.4 보안 확인

- [ ] `_wifi_connect_task()` 에서 `password` 로그 출력 없음 확인
- [ ] `_on_wifi_connect_request()` 에서 `password` 로그 출력 없음 확인

### 9.5 통합 준비 확인

- [ ] S2 팀 완성 후 타입 상수 교체 위치 주석으로 명시 확인
- [ ] S1 팀 완성 후 `MockWifiManager` → 실제 `WifiManager` 교체 지점 확인
  - `main.py` 또는 애플리케이션 진입점에서 `WifiManager()` 인스턴스 생성 후 `ConversationOrchestrator(wifi_manager=wifi_mgr)` 로 주입

---

## 10. 통합 시 교체 가이드

### 10.1 S2 팀 완성 후

`src/core/wifi_handlers.py` 상단의 임시 상수 블록을 삭제하고 아래로 교체한다.

```python
# 삭제: 임시 타입 상수 블록 (_WIFI_* 변수 6개)

# 추가:
from src.bluetooth.protocol import MessageType

# wifi_handlers.py 내부에서 _WIFI_* 상수 → MessageType.* 로 치환
# 예: _WIFI_SCAN_RESULT → MessageType.WIFI_SCAN_RESULT
```

`orchestrator.py`의 `_setup_message_handler()` 주석 해제:

```python
def _setup_message_handler(self) -> MessageHandler:
    return MessageHandler(
        ...
        on_wifi_scan_request=self._on_wifi_scan_request,    # 주석 해제
        on_wifi_connect_request=self._on_wifi_connect_request,  # 주석 해제
    )
```

### 10.2 S1 팀 완성 후

`main.py` (또는 애플리케이션 진입점)에서 `WifiManager`를 생성하고 `ConversationOrchestrator`에 주입한다.

```python
# main.py 또는 app 초기화 코드
from src.wifi.manager import WifiManager

wifi_manager = WifiManager()

orchestrator = ConversationOrchestrator(
    config=config,
    event_bus=event_bus,
    app_state=app_state,
    data_dir=data_dir,
    wifi_manager=wifi_manager,  # 주입
)
```

`tests/wifi/test_orchestrator_wifi.py`의 `MockWifiManager`는 테스트 코드에만 남겨두고, 프로덕션 코드에서는 삭제한다.
