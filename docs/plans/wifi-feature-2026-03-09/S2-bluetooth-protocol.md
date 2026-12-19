# S2 팀 구현 플랜 — 블루투스 프로토콜 확장

> **작성일**: 2026-03-09
> **버전**: v1.0
> **담당 팀**: S2 (emotional-chat 블루투스 프로토콜)
> **기준 문서**: `docs/plans/wifi-feature-2026-03-09/MASTER-PLAN.md`

---

## 1. 구현 목표 및 범위

### 1.1 목표

MASTER-PLAN Section 3에 정의된 신규 Wi-Fi 메시지 타입을 `protocol.py`와 `handler.py`에 추가한다.

이 작업은 **메시지 타입 상수 추가**, **메시지 생성 편의 메서드 추가**, **수신 메시지 라우팅 추가**로 구성된다. Wi-Fi 실제 동작 로직(스캔, 연결 등)은 S1 팀의 `WifiManager`가 담당하므로 S2 팀은 포함하지 않는다.

### 1.2 담당 파일

| 파일 | 작업 유형 | 현재 줄 수 | 예상 추가 줄 수 |
|------|---------|----------|--------------|
| `emotional-chat/src/bluetooth/protocol.py` | 수정 | 158줄 | +60줄 → 218줄 |
| `emotional-chat/src/bluetooth/handler.py` | 수정 | 108줄 | +55줄 → 163줄 |

### 1.3 추가할 신규 메시지 타입 요약

**Android → RPi (S2가 수신 핸들러 추가):**

| 타입 | 설명 |
|------|------|
| `wifi_scan_request` | Wi-Fi 스캔 요청 |
| `wifi_connect_request` | Wi-Fi 연결 요청 (ssid, password) |

**RPi → Android (S2가 생성 메서드 추가):**

| 타입 | 설명 |
|------|------|
| `wifi_device_info` | RPi Wi-Fi + 디바이스 정보 (블루투스 연결 직후 자동 전송) |
| `wifi_scan_result` | Wi-Fi 스캔 결과 (networks 배열) |
| `wifi_connect_ack` | 연결 요청 수락 즉시 확인 |
| `wifi_status` | 실시간 연결 진행 상황 피드백 |

---

## 2. 독립 개발 전략

### 2.1 S2 팀의 의존성 구조

```
S2 팀
  ├── 의존 없음: MessageType 상수 → 문자열 리터럴로만 구성
  ├── 의존 없음: make_* 정적 메서드 → dict 조합만
  └── 의존 없음: handler.py 콜백 → AsyncCallback 타입이며, 호출만 위임
```

S2 팀은 다른 팀(S1, S3)의 코드가 완성되지 않아도 작업을 완전히 마칠 수 있다.

- `MessageHandler`가 받는 콜백(`on_wifi_scan_request`, `on_wifi_connect_request`)은 S3 팀이 구현하여 주입한다. S2 팀은 콜백 **시그니처만 정의**하고 **위임 호출**만 작성하면 된다.
- 테스트 시에는 `AsyncMock`을 콜백으로 주입하여 검증한다.

### 2.2 작업 순서 (권장)

```
Step 1: protocol.py — MessageType 상수 추가
Step 2: protocol.py — make_* 정적 메서드 추가
Step 3: handler.py  — __init__ 시그니처 확장 (신규 콜백 파라미터)
Step 4: handler.py  — _handle_wifi_scan_request() 구현
Step 5: handler.py  — _handle_wifi_connect_request() 구현
Step 6: handler.py  — _handlers dict 업데이트
Step 7: 테스트 코드 작성 및 실행
```

---

## 3. `protocol.py` 수정 스펙

### 3.1 현재 파일 구조

```
protocol.py (158줄)
├── MAX_MESSAGE_SIZE 상수
├── class MessageType          ← 상수 추가 대상
│   ├── Android -> RPi 그룹: SETTING, MIC_CONTROL, CHAT, WIFI_CONFIG,
│   │                         STATUS_REQUEST, SETTINGS_REQUEST
│   ├── RPi -> Android 그룹: STATUS, CHAT_RESPONSE, SETTING_ACK,
│   │                        ERROR, SETTINGS_RESPONSE, VOICE_TRANSCRIPT
│   └── Heartbeat 그룹: PING, PONG
└── class MessageProtocol      ← 정적 메서드 추가 대상
    ├── encode(), decode(), feed(), reset_buffer()
    └── make_* 정적 메서드들 (make_status, make_chat_response, ...)
```

### 3.2 `MessageType`에 추가할 상수

기존 그룹 구분 주석 아래에 **Wi-Fi 전용 그룹**을 신규 추가한다. 기존 상수는 일체 변경하지 않는다.

**추가 위치**: `PONG = "pong"` 줄 바로 아래

```python
    # Wi-Fi 기능 (신규 — MASTER-PLAN v1.0)
    # Android -> RPi
    WIFI_SCAN_REQUEST = "wifi_scan_request"
    WIFI_CONNECT_REQUEST = "wifi_connect_request"
    # RPi -> Android
    WIFI_DEVICE_INFO = "wifi_device_info"
    WIFI_SCAN_RESULT = "wifi_scan_result"
    WIFI_CONNECT_ACK = "wifi_connect_ack"
    WIFI_STATUS = "wifi_status"
```

### 3.3 `MessageProtocol`에 추가할 `make_*` 편의 메서드

기존 `make_pong()` 정적 메서드 바로 아래에 추가한다.

#### `make_wifi_device_info(info: dict) -> dict`

블루투스 연결 직후 RPi가 자동 전송하는 Wi-Fi + 디바이스 정보 메시지를 생성한다.

`info`는 S1 팀 `WifiManager.get_device_info()`의 반환값과 동일한 구조를 사용한다.

```python
    @staticmethod
    def make_wifi_device_info(info: dict) -> dict:
        """RPi Wi-Fi + 디바이스 정보 메시지 생성

        Args:
            info: WifiManager.get_device_info() 반환값과 동일한 dict
                  필수 키: wifi_connected, ssid, ip, signal,
                            security, frequency, hostname, mac

        Returns:
            wifi_device_info 메시지 dict
        """
        return {
            "type": MessageType.WIFI_DEVICE_INFO,
            "wifi_connected": info.get("wifi_connected", False),
            "ssid": info.get("ssid", ""),
            "ip": info.get("ip", ""),
            "signal": info.get("signal", 0),
            "security": info.get("security", ""),
            "frequency": info.get("frequency", ""),
            "hostname": info.get("hostname", ""),
            "mac": info.get("mac", ""),
        }
```

#### `make_wifi_scan_result(networks: list) -> dict`

Wi-Fi 스캔 결과를 담은 메시지를 생성한다.

`networks`는 S1 팀 `WifiManager.scan()`의 반환값과 동일한 구조를 사용한다.

```python
    @staticmethod
    def make_wifi_scan_result(networks: list) -> dict:
        """Wi-Fi 스캔 결과 메시지 생성

        Args:
            networks: WifiManager.scan() 반환값과 동일한 list
                      각 항목: {ssid, signal, signal_bars, security,
                                frequency, connected}

        Returns:
            wifi_scan_result 메시지 dict
        """
        return {
            "type": MessageType.WIFI_SCAN_RESULT,
            "networks": networks,
        }
```

#### `make_wifi_connect_ack(ssid: str, accepted: bool) -> dict`

연결 요청을 수신했음을 즉시 알리는 ACK 메시지를 생성한다. 연결 완료를 의미하지 않는다.

```python
    @staticmethod
    def make_wifi_connect_ack(ssid: str, accepted: bool) -> dict:
        """Wi-Fi 연결 요청 수락 확인 메시지 생성

        Args:
            ssid: 연결 요청된 네트워크 SSID
            accepted: 요청 수락 여부 (False 예시: SSID 비어있음)

        Returns:
            wifi_connect_ack 메시지 dict
        """
        return {
            "type": MessageType.WIFI_CONNECT_ACK,
            "ssid": ssid,
            "accepted": accepted,
        }
```

#### `make_wifi_status(ssid: str, phase: str, message: str, **extra) -> dict`

실시간 연결 진행 상황 메시지를 생성한다. `phase`에 따라 추가 필드가 달라지므로 `**extra`로 유연하게 처리한다.

```python
    @staticmethod
    def make_wifi_status(ssid: str, phase: str, message: str, **extra) -> dict:
        """Wi-Fi 실시간 연결 진행 상황 메시지 생성

        Args:
            ssid: 대상 네트워크 SSID
            phase: 진행 단계 (scanning | connecting | authenticating |
                             obtaining_ip | testing_internet | connected |
                             failed | disconnected)
            message: 사람이 읽기 좋은 상태 설명
            **extra: phase별 추가 필드
                - connected 시: ip (str), internet (bool)
                - failed 시: error_code (str)

        Returns:
            wifi_status 메시지 dict
        """
        msg = {
            "type": MessageType.WIFI_STATUS,
            "ssid": ssid,
            "phase": phase,
            "message": message,
        }
        msg.update(extra)
        return msg
```

---

## 4. `handler.py` 수정 스펙

### 4.1 현재 파일 구조

```
handler.py (108줄)
└── class MessageHandler
    ├── __init__(on_setting, on_mic_control, on_chat, on_wifi_config,
    │            on_status_request, on_settings_request, on_pong=None)
    │   └── self._handlers = {7개 타입 → 7개 핸들러 메서드}
    ├── handle(msg)          — 타입 기반 라우팅
    ├── _handle_setting()
    ├── _handle_mic_control()
    ├── _handle_chat()
    ├── _handle_wifi_config()
    ├── _handle_status_request()
    ├── _handle_settings_request()
    └── _handle_pong()
```

### 4.2 클래스 독스트링에 추가할 콜백 파라미터 설명

기존 독스트링 `on_pong` 항목 아래에 두 줄을 추가한다.

```
    on_wifi_scan_request: wifi_scan_request 메시지 콜백 ()
    on_wifi_connect_request: wifi_connect_request 메시지 콜백 (ssid, password)
```

### 4.3 `__init__` 시그니처 변경

기존 `on_pong: Optional[AsyncCallback] = None` 다음에 두 파라미터를 추가한다. 두 파라미터 모두 `Optional`로 기본값 `None`을 가지므로 **기존 코드(S3 팀이 아직 수정하지 않은 코드)와 하위 호환**이 유지된다.

```python
    def __init__(
        self,
        on_setting: AsyncCallback,
        on_mic_control: AsyncCallback,
        on_chat: AsyncCallback,
        on_wifi_config: AsyncCallback,
        on_status_request: AsyncCallback,
        on_settings_request: AsyncCallback,
        on_pong: Optional[AsyncCallback] = None,
        on_wifi_scan_request: Optional[AsyncCallback] = None,
        on_wifi_connect_request: Optional[AsyncCallback] = None,
    ) -> None:
```

### 4.4 `__init__` 본문 변경

#### `_handlers` dict 업데이트

기존 `"pong": self._handle_pong,` 줄 아래에 두 항목을 추가한다.

```python
        self._handlers = {
            "setting": self._handle_setting,
            "mic_control": self._handle_mic_control,
            "chat": self._handle_chat,
            "wifi_config": self._handle_wifi_config,
            "status_request": self._handle_status_request,
            "settings_request": self._handle_settings_request,
            "pong": self._handle_pong,
            "wifi_scan_request": self._handle_wifi_scan_request,       # 신규
            "wifi_connect_request": self._handle_wifi_connect_request, # 신규
        }
```

#### 콜백 인스턴스 변수 추가

기존 `self._on_pong = on_pong` 줄 아래에 추가한다.

```python
        self._on_wifi_scan_request = on_wifi_scan_request
        self._on_wifi_connect_request = on_wifi_connect_request
```

### 4.5 추가할 핸들러 메서드

기존 `_handle_pong()` 메서드 바로 아래에 두 메서드를 추가한다.

#### `_handle_wifi_scan_request()`

```python
    async def _handle_wifi_scan_request(self, msg: dict) -> None:
        if self._on_wifi_scan_request:
            await self._on_wifi_scan_request()
```

메시지 본문에 추가 필드가 없으므로(`{"type": "wifi_scan_request"}`) 파라미터 추출 없이 콜백을 바로 호출한다.

#### `_handle_wifi_connect_request()`

```python
    async def _handle_wifi_connect_request(self, msg: dict) -> None:
        ssid = msg.get("ssid")
        if not ssid:
            logger.warning("wifi_connect_request 메시지에 ssid 없음")
            return
        password = msg.get("password", "")
        if self._on_wifi_connect_request:
            await self._on_wifi_connect_request(ssid, password)
```

`password`는 오픈 네트워크의 경우 생략 가능하므로 `get("password", "")`으로 빈 문자열을 기본값으로 사용한다.

---

## 5. 최종 수정 코드 전문

### 5.1 `protocol.py` 전체 (수정 후)

```python
"""블루투스 메시지 프로토콜

JSON + 줄바꿈(\n) 구분자 기반의 메시지 프로토콜.
공유 인터페이스 계약서(shared-interface-contract.md)를 구현한다.
"""
import json
import logging
from typing import Optional

logger = logging.getLogger(__name__)

MAX_MESSAGE_SIZE = 32768  # 32KB (계약서 v2.0)


class MessageType:
    """메시지 타입 상수"""

    # Android -> RPi
    SETTING = "setting"
    MIC_CONTROL = "mic_control"
    CHAT = "chat"
    WIFI_CONFIG = "wifi_config"
    STATUS_REQUEST = "status_request"
    SETTINGS_REQUEST = "settings_request"

    # RPi -> Android
    STATUS = "status"
    CHAT_RESPONSE = "chat_response"
    SETTING_ACK = "setting_ack"
    ERROR = "error"
    SETTINGS_RESPONSE = "settings_response"
    VOICE_TRANSCRIPT = "voice_transcript"

    # Heartbeat
    PING = "ping"
    PONG = "pong"

    # Wi-Fi 기능 (신규 — MASTER-PLAN v1.0)
    # Android -> RPi
    WIFI_SCAN_REQUEST = "wifi_scan_request"
    WIFI_CONNECT_REQUEST = "wifi_connect_request"
    # RPi -> Android
    WIFI_DEVICE_INFO = "wifi_device_info"
    WIFI_SCAN_RESULT = "wifi_scan_result"
    WIFI_CONNECT_ACK = "wifi_connect_ack"
    WIFI_STATUS = "wifi_status"


class MessageProtocol:
    """JSON + 줄바꿈 기반 메시지 프로토콜

    메시지 형식: JSON 문자열 + '\n' (줄바꿈)
    인코딩: UTF-8
    최대 크기: 32KB (32768 bytes)
    """

    def __init__(self) -> None:
        self._buffer = ""

    def encode(self, msg: dict) -> bytes:
        """dict를 전송용 바이트로 인코딩

        Args:
            msg: 전송할 메시지 dict (반드시 "type" 필드 포함)

        Returns:
            UTF-8 인코딩된 JSON + 줄바꿈 바이트

        Raises:
            ValueError: 4KB 초과 시
        """
        data = json.dumps(msg, ensure_ascii=False) + "\n"
        encoded = data.encode("utf-8")
        if len(encoded) > MAX_MESSAGE_SIZE:
            raise ValueError(
                f"메시지 크기 {len(encoded)} bytes가 32KB 제한을 초과합니다"
            )
        return encoded

    def decode(self, raw: bytes) -> Optional[dict]:
        """바이트를 dict로 디코딩

        Args:
            raw: 수신된 바이트 데이터

        Returns:
            파싱된 dict 또는 None (실패 시)
        """
        try:
            text = raw.decode("utf-8").strip()
            msg = json.loads(text)
            if "type" not in msg:
                logger.warning("type 필드 없는 메시지: %s", text[:50])
                return None
            return msg
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            logger.error("메시지 디코딩 오류: %s", e)
            return None

    def feed(self, data: bytes) -> list[dict]:
        """스트림 데이터를 버퍼에 추가하고 완성된 메시지를 반환

        RFCOMM 스트림에서 데이터가 조각으로 도착할 수 있으므로
        줄바꿈 기준으로 버퍼링하여 완전한 메시지만 반환한다.

        Args:
            data: 수신된 바이트 조각

        Returns:
            완성된 메시지 dict 리스트
        """
        self._buffer += data.decode("utf-8")
        messages = []

        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
                if "type" in msg:
                    messages.append(msg)
                else:
                    logger.warning("type 없는 메시지 무시: %s", line[:50])
            except json.JSONDecodeError:
                logger.error("JSON 파싱 실패: %s", line[:50])

        return messages

    def reset_buffer(self) -> None:
        """버퍼 초기화"""
        self._buffer = ""

    # --- 편의 메서드: RPi -> Android 메시지 생성 ---

    @staticmethod
    def make_status(state: str, mic: bool, bt: bool) -> dict:
        return {"type": MessageType.STATUS, "state": state, "mic": mic, "bt": bt}

    @staticmethod
    def make_chat_response(text: str, emotion: str) -> dict:
        return {"type": MessageType.CHAT_RESPONSE, "text": text, "emotion": emotion}

    @staticmethod
    def make_setting_ack(key: str, success: bool, message: str = "") -> dict:
        return {"type": MessageType.SETTING_ACK, "key": key, "success": success, "message": message}

    @staticmethod
    def make_error(code: str, message: str) -> dict:
        return {"type": MessageType.ERROR, "code": code, "message": message}

    @staticmethod
    def make_settings_response(settings: dict) -> dict:
        return {"type": MessageType.SETTINGS_RESPONSE, "settings": settings}

    @staticmethod
    def make_voice_transcript(text: str) -> dict:
        return {"type": MessageType.VOICE_TRANSCRIPT, "text": text, "source": "user"}

    @staticmethod
    def make_ping() -> dict:
        return {"type": MessageType.PING}

    @staticmethod
    def make_pong() -> dict:
        return {"type": MessageType.PONG}

    # --- Wi-Fi 관련 메시지 생성 (신규 — MASTER-PLAN v1.0) ---

    @staticmethod
    def make_wifi_device_info(info: dict) -> dict:
        """RPi Wi-Fi + 디바이스 정보 메시지 생성

        Args:
            info: WifiManager.get_device_info() 반환값과 동일한 dict
                  필수 키: wifi_connected, ssid, ip, signal,
                            security, frequency, hostname, mac

        Returns:
            wifi_device_info 메시지 dict
        """
        return {
            "type": MessageType.WIFI_DEVICE_INFO,
            "wifi_connected": info.get("wifi_connected", False),
            "ssid": info.get("ssid", ""),
            "ip": info.get("ip", ""),
            "signal": info.get("signal", 0),
            "security": info.get("security", ""),
            "frequency": info.get("frequency", ""),
            "hostname": info.get("hostname", ""),
            "mac": info.get("mac", ""),
        }

    @staticmethod
    def make_wifi_scan_result(networks: list) -> dict:
        """Wi-Fi 스캔 결과 메시지 생성

        Args:
            networks: WifiManager.scan() 반환값과 동일한 list
                      각 항목: {ssid, signal, signal_bars, security,
                                frequency, connected}

        Returns:
            wifi_scan_result 메시지 dict
        """
        return {
            "type": MessageType.WIFI_SCAN_RESULT,
            "networks": networks,
        }

    @staticmethod
    def make_wifi_connect_ack(ssid: str, accepted: bool) -> dict:
        """Wi-Fi 연결 요청 수락 확인 메시지 생성

        Args:
            ssid: 연결 요청된 네트워크 SSID
            accepted: 요청 수락 여부 (False 예시: SSID 비어있음)

        Returns:
            wifi_connect_ack 메시지 dict
        """
        return {
            "type": MessageType.WIFI_CONNECT_ACK,
            "ssid": ssid,
            "accepted": accepted,
        }

    @staticmethod
    def make_wifi_status(ssid: str, phase: str, message: str, **extra) -> dict:
        """Wi-Fi 실시간 연결 진행 상황 메시지 생성

        Args:
            ssid: 대상 네트워크 SSID
            phase: 진행 단계 (scanning | connecting | authenticating |
                             obtaining_ip | testing_internet | connected |
                             failed | disconnected)
            message: 사람이 읽기 좋은 상태 설명
            **extra: phase별 추가 필드
                - connected 시: ip (str), internet (bool)
                - failed 시: error_code (str)

        Returns:
            wifi_status 메시지 dict
        """
        msg = {
            "type": MessageType.WIFI_STATUS,
            "ssid": ssid,
            "phase": phase,
            "message": message,
        }
        msg.update(extra)
        return msg
```

### 5.2 `handler.py` 전체 (수정 후)

```python
"""블루투스 메시지 핸들러

수신된 메시지를 타입별로 라우팅하여 적절한 콜백을 호출한다.
공유 인터페이스 계약서의 Android -> RPi 메시지를 처리한다.
"""
import logging
from typing import Callable, Coroutine, Optional

logger = logging.getLogger(__name__)

AsyncCallback = Callable[..., Coroutine]


class MessageHandler:
    """메시지 타입별 라우팅 핸들러

    Args:
        on_setting: setting 메시지 콜백 (key, value)
        on_mic_control: mic_control 메시지 콜백 (enabled)
        on_chat: chat 메시지 콜백 (text)
        on_wifi_config: wifi_config 메시지 콜백 (ssid, password)
        on_status_request: status_request 메시지 콜백 ()
        on_settings_request: settings_request 메시지 콜백 ()
        on_pong: pong 메시지 콜백 ()
        on_wifi_scan_request: wifi_scan_request 메시지 콜백 ()
        on_wifi_connect_request: wifi_connect_request 메시지 콜백 (ssid, password)
    """

    def __init__(
        self,
        on_setting: AsyncCallback,
        on_mic_control: AsyncCallback,
        on_chat: AsyncCallback,
        on_wifi_config: AsyncCallback,
        on_status_request: AsyncCallback,
        on_settings_request: AsyncCallback,
        on_pong: Optional[AsyncCallback] = None,
        on_wifi_scan_request: Optional[AsyncCallback] = None,
        on_wifi_connect_request: Optional[AsyncCallback] = None,
    ) -> None:
        self._handlers = {
            "setting": self._handle_setting,
            "mic_control": self._handle_mic_control,
            "chat": self._handle_chat,
            "wifi_config": self._handle_wifi_config,
            "status_request": self._handle_status_request,
            "settings_request": self._handle_settings_request,
            "pong": self._handle_pong,
            "wifi_scan_request": self._handle_wifi_scan_request,
            "wifi_connect_request": self._handle_wifi_connect_request,
        }
        self._on_setting = on_setting
        self._on_mic_control = on_mic_control
        self._on_chat = on_chat
        self._on_wifi_config = on_wifi_config
        self._on_status_request = on_status_request
        self._on_settings_request = on_settings_request
        self._on_pong = on_pong
        self._on_wifi_scan_request = on_wifi_scan_request
        self._on_wifi_connect_request = on_wifi_connect_request

    async def handle(self, msg: dict) -> None:
        """메시지를 타입별로 라우팅"""
        msg_type = msg.get("type")
        if not msg_type:
            logger.warning("type 없는 메시지: %s", msg)
            return

        handler = self._handlers.get(msg_type)
        if handler:
            try:
                await handler(msg)
            except Exception as e:
                logger.error("메시지 처리 오류 [%s]: %s", msg_type, e)
        else:
            logger.warning("알 수 없는 메시지 타입: %s", msg_type)

    async def _handle_setting(self, msg: dict) -> None:
        key = msg.get("key")
        value = msg.get("value")
        if key is None or value is None:
            logger.warning("setting 메시지에 key/value 없음: %s", msg)
            return
        await self._on_setting(key, value)

    async def _handle_mic_control(self, msg: dict) -> None:
        enabled = msg.get("enabled")
        if enabled is None:
            logger.warning("mic_control 메시지에 enabled 없음")
            return
        await self._on_mic_control(enabled)

    async def _handle_chat(self, msg: dict) -> None:
        text = msg.get("text")
        if not text:
            logger.warning("chat 메시지에 text 없음")
            return
        await self._on_chat(text)

    async def _handle_wifi_config(self, msg: dict) -> None:
        ssid = msg.get("ssid")
        password = msg.get("password")
        if not ssid:
            logger.warning("wifi_config 메시지에 ssid 없음")
            return
        await self._on_wifi_config(ssid, password or "")

    async def _handle_status_request(self, msg: dict) -> None:
        await self._on_status_request()

    async def _handle_settings_request(self, msg: dict) -> None:
        await self._on_settings_request()

    async def _handle_pong(self, msg: dict) -> None:
        if self._on_pong:
            await self._on_pong()

    async def _handle_wifi_scan_request(self, msg: dict) -> None:
        if self._on_wifi_scan_request:
            await self._on_wifi_scan_request()

    async def _handle_wifi_connect_request(self, msg: dict) -> None:
        ssid = msg.get("ssid")
        if not ssid:
            logger.warning("wifi_connect_request 메시지에 ssid 없음")
            return
        password = msg.get("password", "")
        if self._on_wifi_connect_request:
            await self._on_wifi_connect_request(ssid, password)
```

---

## 6. 테스트 코드

### 6.1 테스트 파일 위치

신규 파일을 생성한다:

```
emotional-chat/tests/bluetooth/test_wifi_protocol.py
```

기존 테스트 파일(`test_server.py`, `test_e2e_resilience.py` 등)에는 추가하지 않는다. Wi-Fi 프로토콜 전용 테스트 파일로 분리하면 관심사가 명확하고, 파일 길이 제한(600줄) 위반 위험이 없다.

### 6.2 테스트 코드 전문

```python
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
```

---

## 7. 완료 기준 체크리스트

### 7.1 코드 변경 확인

- [ ] `protocol.py` — `MessageType`에 6개 신규 상수 추가 완료
  - [ ] `WIFI_SCAN_REQUEST = "wifi_scan_request"`
  - [ ] `WIFI_CONNECT_REQUEST = "wifi_connect_request"`
  - [ ] `WIFI_DEVICE_INFO = "wifi_device_info"`
  - [ ] `WIFI_SCAN_RESULT = "wifi_scan_result"`
  - [ ] `WIFI_CONNECT_ACK = "wifi_connect_ack"`
  - [ ] `WIFI_STATUS = "wifi_status"`
- [ ] `protocol.py` — `make_wifi_device_info()` 추가 완료
- [ ] `protocol.py` — `make_wifi_scan_result()` 추가 완료
- [ ] `protocol.py` — `make_wifi_connect_ack()` 추가 완료
- [ ] `protocol.py` — `make_wifi_status()` 추가 완료
- [ ] `handler.py` — `on_wifi_scan_request` 파라미터 추가 완료 (Optional, 기본값 None)
- [ ] `handler.py` — `on_wifi_connect_request` 파라미터 추가 완료 (Optional, 기본값 None)
- [ ] `handler.py` — `_handle_wifi_scan_request()` 구현 완료
- [ ] `handler.py` — `_handle_wifi_connect_request()` 구현 완료
- [ ] `handler.py` — `_handlers` dict에 두 타입 추가 완료

### 7.2 하위 호환성 확인

- [ ] 기존 `MessageType` 상수 값 변경 없음 (`SETTING`, `WIFI_CONFIG`, `PING`, `PONG` 등)
- [ ] 기존 `make_*` 메서드 시그니처 변경 없음
- [ ] 기존 `MessageHandler.__init__()` 기존 파라미터 순서/기본값 변경 없음
- [ ] 신규 파라미터 2개 모두 `Optional`이므로 기존 `MessageHandler(...)` 호출 코드 수정 불필요

### 7.3 테스트 통과 확인

- [ ] `test_wifi_protocol.py` 내 모든 테스트 `PASSED`
- [ ] 기존 테스트 파일(`test_server.py`, `test_e2e_resilience.py` 등) `PASSED` (회귀 없음)

### 7.4 파일 길이 제한 확인

- [ ] `protocol.py` 수정 후 600줄 이하
- [ ] `handler.py` 수정 후 600줄 이하
- [ ] `test_wifi_protocol.py` 600줄 이하

### 7.5 MASTER-PLAN 프로토콜 계약 준수 확인

- [ ] `wifi_device_info` 필드 목록이 Section 3.2와 일치
  - `wifi_connected`, `ssid`, `ip`, `signal`, `security`, `frequency`, `hostname`, `mac`
- [ ] `wifi_scan_result.networks` 항목 필드 목록이 Section 3.2와 일치
  - `ssid`, `signal`, `signal_bars`, `security`, `frequency`, `connected`
- [ ] `wifi_connect_ack` 필드 목록이 Section 3.2와 일치
  - `ssid`, `accepted`
- [ ] `wifi_status` 기본 필드 목록이 Section 3.2와 일치
  - `ssid`, `phase`, `message`
- [ ] `wifi_status` phase 값 목록이 Section 3.2와 일치
  - `scanning`, `connecting`, `authenticating`, `obtaining_ip`,
    `testing_internet`, `connected`, `failed`, `disconnected`

---

## 8. S3 팀에 전달할 사항

S2 팀 작업 완료 후 S3 팀(`orchestrator.py`)이 `MessageHandler` 생성 시 아래와 같이 두 콜백을 추가로 주입하면 된다.

```python
# orchestrator.py 에서 MessageHandler 생성 시 (S3 팀 담당)
self._message_handler = MessageHandler(
    on_setting=self._on_setting,
    on_mic_control=self._on_mic_control,
    on_chat=self._on_chat,
    on_wifi_config=self._on_wifi_config,
    on_status_request=self._on_status_request,
    on_settings_request=self._on_settings_request,
    on_pong=self._on_pong,
    # 신규 추가 (S3 팀이 구현)
    on_wifi_scan_request=self._on_wifi_scan_request,
    on_wifi_connect_request=self._on_wifi_connect_request,
)
```

S3 팀이 아직 콜백을 구현하지 않은 상태에서도 기존 `MessageHandler(...)` 코드는 컴파일·실행 오류 없이 작동한다. 두 신규 파라미터가 `Optional`이기 때문이다.
