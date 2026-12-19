# 서브팀 E: Bluetooth 구현 계획서

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** RFCOMM 블루투스 서버, JSON 메시지 프로토콜, 메시지 핸들러를 구현한다.

**담당 파일:**
- `emotional-chat/src/bluetooth/__init__.py`
- `emotional-chat/src/bluetooth/server.py`
- `emotional-chat/src/bluetooth/protocol.py`
- `emotional-chat/src/bluetooth/handler.py`
- `emotional-chat/tests/mocks/mock_bt_client.py`

**Mock 전략:**
- 실제 블루투스 대신 **TCP 소켓**으로 Mock (라즈베리파이 없이 테스트)
- config: dict 직접 주입
- EventBus: 실제 사용
- pybluez: Mock (import 실패 시 TCP 폴백)

**공유 인터페이스 참조:**
`docs/plans/2026-03-02-shared-interface-contract.md` 의 메시지 프로토콜을 정확히 구현한다.

---

### Task 1: 프로젝트 구조 설정

**Files:**
- Create: `emotional-chat/src/bluetooth/__init__.py`
- Create: `emotional-chat/tests/mocks/mock_bt_client.py`

**Step 1: 디렉토리 및 __init__.py 생성**

```bash
mkdir -p emotional-chat/src/bluetooth
```

Create: `emotional-chat/src/bluetooth/__init__.py`
```python
from src.bluetooth.protocol import MessageProtocol
from src.bluetooth.handler import MessageHandler
from src.bluetooth.server import BluetoothServer

__all__ = ["MessageProtocol", "MessageHandler", "BluetoothServer"]
```

**Step 2: Mock BT 클라이언트 생성**

Create: `emotional-chat/tests/mocks/mock_bt_client.py`
```python
"""Mock 블루투스 클라이언트 (TCP 소켓 기반)

실제 블루투스 없이 테스트하기 위한 TCP 소켓 Mock 클라이언트.
안드로이드 앱 역할을 시뮬레이션한다.
"""
import json
import socket
import time
from typing import Optional


class MockBTClient:
    """TCP 소켓으로 블루투스 클라이언트를 시뮬레이션

    Args:
        host: TCP 서버 호스트 (기본 localhost)
        port: TCP 서버 포트 (기본 9999)
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 9999) -> None:
        self._host = host
        self._port = port
        self._sock: Optional[socket.socket] = None
        self._buffer = ""

    def connect(self, timeout: float = 5.0) -> None:
        """서버에 연결"""
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.settimeout(timeout)
        self._sock.connect((self._host, self._port))

    def disconnect(self) -> None:
        """연결 해제"""
        if self._sock:
            self._sock.close()
            self._sock = None

    def send_message(self, msg: dict) -> None:
        """JSON 메시지 전송 (줄바꿈 구분)"""
        if not self._sock:
            raise ConnectionError("연결되지 않음")
        data = json.dumps(msg, ensure_ascii=False) + "\n"
        self._sock.sendall(data.encode("utf-8"))

    def receive_message(self, timeout: float = 5.0) -> Optional[dict]:
        """JSON 메시지 수신"""
        if not self._sock:
            raise ConnectionError("연결되지 않음")

        self._sock.settimeout(timeout)
        try:
            while "\n" not in self._buffer:
                chunk = self._sock.recv(4096).decode("utf-8")
                if not chunk:
                    return None
                self._buffer += chunk

            line, self._buffer = self._buffer.split("\n", 1)
            return json.loads(line)
        except socket.timeout:
            return None
        except json.JSONDecodeError:
            return None

    def send_setting(self, key: str, value: str) -> None:
        """설정 변경 메시지 전송"""
        self.send_message({"type": "setting", "key": key, "value": value})

    def send_chat(self, text: str) -> None:
        """텍스트 채팅 메시지 전송"""
        self.send_message({"type": "chat", "text": text})

    def send_mic_control(self, enabled: bool) -> None:
        """마이크 ON/OFF 제어 메시지 전송"""
        self.send_message({"type": "mic_control", "enabled": enabled})

    def send_status_request(self) -> None:
        """상태 요청 메시지 전송"""
        self.send_message({"type": "status_request"})

    def send_settings_request(self) -> None:
        """설정 전체 요청 메시지 전송"""
        self.send_message({"type": "settings_request"})

    def send_wifi_config(self, ssid: str, password: str) -> None:
        """Wi-Fi 설정 메시지 전송"""
        self.send_message({"type": "wifi_config", "ssid": ssid, "password": password})
```

**Step 3: Commit**

```bash
git add emotional-chat/src/bluetooth/ emotional-chat/tests/mocks/mock_bt_client.py
git commit -m "chore: Bluetooth 모듈 구조 및 Mock 클라이언트 설정 (서브팀 E)"
```

---

### Task 2: MessageProtocol - JSON 메시지 프로토콜

**Files:**
- Create: `emotional-chat/src/bluetooth/protocol.py`
- Create: `emotional-chat/tests/test_bt_protocol.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_bt_protocol.py`
```python
"""MessageProtocol 테스트 - JSON 메시지 프로토콜"""
import pytest
from src.bluetooth.protocol import MessageProtocol, MessageType


class TestMessageType:
    """메시지 타입 상수 테스트"""

    def test_android_to_rpi_types(self):
        """Android -> RPi 메시지 타입이 정의되어 있다"""
        assert MessageType.SETTING == "setting"
        assert MessageType.MIC_CONTROL == "mic_control"
        assert MessageType.CHAT == "chat"
        assert MessageType.WIFI_CONFIG == "wifi_config"
        assert MessageType.STATUS_REQUEST == "status_request"
        assert MessageType.SETTINGS_REQUEST == "settings_request"

    def test_rpi_to_android_types(self):
        """RPi -> Android 메시지 타입이 정의되어 있다"""
        assert MessageType.STATUS == "status"
        assert MessageType.CHAT_RESPONSE == "chat_response"
        assert MessageType.SETTING_ACK == "setting_ack"
        assert MessageType.ERROR == "error"
        assert MessageType.SETTINGS_RESPONSE == "settings_response"
        assert MessageType.VOICE_TRANSCRIPT == "voice_transcript"


class TestProtocolEncode:
    """메시지 인코딩 테스트"""

    def test_encode_message(self):
        """dict를 JSON + 줄바꿈으로 인코딩한다"""
        proto = MessageProtocol()
        msg = {"type": "status", "state": "idle", "mic": True, "bt": True}
        encoded = proto.encode(msg)
        assert isinstance(encoded, bytes)
        assert encoded.endswith(b"\n")
        assert b"idle" in encoded

    def test_encode_korean(self):
        """한국어 메시지를 UTF-8로 인코딩한다"""
        proto = MessageProtocol()
        msg = {"type": "chat_response", "text": "안녕!", "emotion": "happy"}
        encoded = proto.encode(msg)
        assert "안녕!" in encoded.decode("utf-8")

    def test_encode_max_size_check(self):
        """4KB 초과 메시지는 에러를 발생시킨다"""
        proto = MessageProtocol()
        msg = {"type": "chat_response", "text": "x" * 5000}
        with pytest.raises(ValueError, match="4KB"):
            proto.encode(msg)


class TestProtocolDecode:
    """메시지 디코딩 테스트"""

    def test_decode_message(self):
        """JSON 바이트를 dict로 디코딩한다"""
        proto = MessageProtocol()
        raw = b'{"type": "chat", "text": "hello"}\n'
        msg = proto.decode(raw)
        assert msg["type"] == "chat"
        assert msg["text"] == "hello"

    def test_decode_korean(self):
        """한국어 메시지를 디코딩한다"""
        proto = MessageProtocol()
        raw = '{"type": "chat", "text": "안녕"}\n'.encode("utf-8")
        msg = proto.decode(raw)
        assert msg["text"] == "안녕"

    def test_decode_invalid_json(self):
        """잘못된 JSON은 None을 반환한다"""
        proto = MessageProtocol()
        raw = b'not json\n'
        msg = proto.decode(raw)
        assert msg is None

    def test_decode_no_type(self):
        """type 필드가 없으면 None을 반환한다"""
        proto = MessageProtocol()
        raw = b'{"text": "no type"}\n'
        msg = proto.decode(raw)
        assert msg is None


class TestProtocolBufferedDecode:
    """스트림 버퍼링 디코딩 테스트"""

    def test_feed_complete_message(self):
        """완전한 메시지를 feed하면 즉시 반환한다"""
        proto = MessageProtocol()
        data = b'{"type": "status_request"}\n'
        messages = proto.feed(data)
        assert len(messages) == 1
        assert messages[0]["type"] == "status_request"

    def test_feed_partial_message(self):
        """불완전한 메시지는 버퍼에 저장한다"""
        proto = MessageProtocol()
        messages = proto.feed(b'{"type": "ch')
        assert len(messages) == 0

        # 나머지 전송
        messages = proto.feed(b'at", "text": "hi"}\n')
        assert len(messages) == 1
        assert messages[0]["type"] == "chat"

    def test_feed_multiple_messages(self):
        """여러 메시지가 한 번에 도착해도 모두 파싱한다"""
        proto = MessageProtocol()
        data = b'{"type": "a"}\n{"type": "b"}\n'
        messages = proto.feed(data)
        assert len(messages) == 2
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_bt_protocol.py -v`
Expected: FAIL (ImportError)

**Step 3: 최소 구현**

Create: `emotional-chat/src/bluetooth/protocol.py`
```python
"""블루투스 메시지 프로토콜

JSON + 줄바꿈(\\n) 구분자 기반의 메시지 프로토콜.
공유 인터페이스 계약서(shared-interface-contract.md)를 구현한다.
"""
import json
import logging
from typing import Optional

logger = logging.getLogger(__name__)

MAX_MESSAGE_SIZE = 4096  # 4KB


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


class MessageProtocol:
    """JSON + 줄바꿈 기반 메시지 프로토콜

    메시지 형식: JSON 문자열 + '\\n' (줄바꿈)
    인코딩: UTF-8
    최대 크기: 4KB (4096 bytes)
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
                f"메시지 크기 {len(encoded)} bytes가 4KB 제한을 초과합니다"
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

        TCP/RFCOMM 스트림에서 데이터가 조각으로 도착할 수 있으므로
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
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_bt_protocol.py -v`
Expected: 11 passed

**Step 5: Commit**

```bash
git add emotional-chat/src/bluetooth/protocol.py emotional-chat/tests/test_bt_protocol.py
git commit -m "feat: MessageProtocol JSON 메시지 프로토콜 구현"
```

---

### Task 3: MessageHandler - 수신 메시지 처리

**Files:**
- Create: `emotional-chat/src/bluetooth/handler.py`
- Create: `emotional-chat/tests/test_bt_handler.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_bt_handler.py`
```python
"""MessageHandler 테스트 - 수신 메시지 처리"""
import pytest
from unittest.mock import MagicMock, AsyncMock
from src.bluetooth.handler import MessageHandler
from src.bluetooth.protocol import MessageType


@pytest.fixture
def mock_callbacks():
    return {
        "on_setting": AsyncMock(),
        "on_mic_control": AsyncMock(),
        "on_chat": AsyncMock(),
        "on_wifi_config": AsyncMock(),
        "on_status_request": AsyncMock(),
        "on_settings_request": AsyncMock(),
    }


class TestMessageHandlerRouting:
    """메시지 라우팅 테스트"""

    @pytest.mark.asyncio
    async def test_handle_setting(self, mock_callbacks):
        """setting 메시지를 on_setting 콜백으로 라우팅한다"""
        handler = MessageHandler(**mock_callbacks)
        msg = {"type": "setting", "key": "llm_model", "value": "gpt-4"}
        await handler.handle(msg)
        mock_callbacks["on_setting"].assert_called_once_with("llm_model", "gpt-4")

    @pytest.mark.asyncio
    async def test_handle_mic_control(self, mock_callbacks):
        """mic_control 메시지를 on_mic_control 콜백으로 라우팅한다"""
        handler = MessageHandler(**mock_callbacks)
        msg = {"type": "mic_control", "enabled": True}
        await handler.handle(msg)
        mock_callbacks["on_mic_control"].assert_called_once_with(True)

    @pytest.mark.asyncio
    async def test_handle_chat(self, mock_callbacks):
        """chat 메시지를 on_chat 콜백으로 라우팅한다"""
        handler = MessageHandler(**mock_callbacks)
        msg = {"type": "chat", "text": "안녕!"}
        await handler.handle(msg)
        mock_callbacks["on_chat"].assert_called_once_with("안녕!")

    @pytest.mark.asyncio
    async def test_handle_wifi_config(self, mock_callbacks):
        """wifi_config 메시지를 on_wifi_config 콜백으로 라우팅한다"""
        handler = MessageHandler(**mock_callbacks)
        msg = {"type": "wifi_config", "ssid": "MyWiFi", "password": "1234"}
        await handler.handle(msg)
        mock_callbacks["on_wifi_config"].assert_called_once_with("MyWiFi", "1234")

    @pytest.mark.asyncio
    async def test_handle_status_request(self, mock_callbacks):
        """status_request 메시지를 on_status_request 콜백으로 라우팅한다"""
        handler = MessageHandler(**mock_callbacks)
        msg = {"type": "status_request"}
        await handler.handle(msg)
        mock_callbacks["on_status_request"].assert_called_once()

    @pytest.mark.asyncio
    async def test_handle_settings_request(self, mock_callbacks):
        """settings_request 메시지를 on_settings_request 콜백으로 라우팅한다"""
        handler = MessageHandler(**mock_callbacks)
        msg = {"type": "settings_request"}
        await handler.handle(msg)
        mock_callbacks["on_settings_request"].assert_called_once()

    @pytest.mark.asyncio
    async def test_handle_unknown_type(self, mock_callbacks):
        """알 수 없는 타입은 무시한다 (에러 없음)"""
        handler = MessageHandler(**mock_callbacks)
        msg = {"type": "unknown_type", "data": "test"}
        await handler.handle(msg)
        # 어떤 콜백도 호출되지 않음
        for cb in mock_callbacks.values():
            cb.assert_not_called()

    @pytest.mark.asyncio
    async def test_handle_missing_fields(self, mock_callbacks):
        """필수 필드가 없으면 무시한다"""
        handler = MessageHandler(**mock_callbacks)
        msg = {"type": "setting"}  # key, value 없음
        await handler.handle(msg)
        mock_callbacks["on_setting"].assert_not_called()
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_bt_handler.py -v`
Expected: FAIL (ImportError)

**Step 3: 최소 구현**

Create: `emotional-chat/src/bluetooth/handler.py`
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
    """

    def __init__(
        self,
        on_setting: AsyncCallback,
        on_mic_control: AsyncCallback,
        on_chat: AsyncCallback,
        on_wifi_config: AsyncCallback,
        on_status_request: AsyncCallback,
        on_settings_request: AsyncCallback,
    ) -> None:
        self._handlers = {
            "setting": self._handle_setting,
            "mic_control": self._handle_mic_control,
            "chat": self._handle_chat,
            "wifi_config": self._handle_wifi_config,
            "status_request": self._handle_status_request,
            "settings_request": self._handle_settings_request,
        }
        self._on_setting = on_setting
        self._on_mic_control = on_mic_control
        self._on_chat = on_chat
        self._on_wifi_config = on_wifi_config
        self._on_status_request = on_status_request
        self._on_settings_request = on_settings_request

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
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_bt_handler.py -v`
Expected: 8 passed

**Step 5: Commit**

```bash
git add emotional-chat/src/bluetooth/handler.py emotional-chat/tests/test_bt_handler.py
git commit -m "feat: MessageHandler 수신 메시지 라우팅 구현"
```

---

### Task 4: BluetoothServer - TCP 폴백 RFCOMM 서버

**Files:**
- Create: `emotional-chat/src/bluetooth/server.py`
- Create: `emotional-chat/tests/test_bt_server.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_bt_server.py`
```python
"""BluetoothServer 테스트 - TCP 폴백 RFCOMM 서버"""
import asyncio
import json
import socket
import pytest
from unittest.mock import AsyncMock, MagicMock
from src.bluetooth.server import BluetoothServer
from src.bluetooth.protocol import MessageProtocol


@pytest.fixture
def bt_config():
    return {
        "device_name": "TestDevice",
        "auto_accept": True,
    }


@pytest.fixture
def server(bt_config):
    """TCP 모드 서버 생성"""
    mock_handler = AsyncMock()
    srv = BluetoothServer(
        bt_config,
        on_message=mock_handler,
        tcp_mode=True,
        tcp_port=0,  # OS가 자동 할당
    )
    return srv


class TestBluetoothServerInit:
    """BluetoothServer 초기화 테스트"""

    def test_create_server(self, bt_config):
        """BluetoothServer를 생성할 수 있다"""
        srv = BluetoothServer(bt_config, on_message=AsyncMock(), tcp_mode=True)
        assert srv is not None
        assert srv.is_connected is False


class TestBluetoothServerSend:
    """메시지 전송 테스트"""

    @pytest.mark.asyncio
    async def test_send_message(self, bt_config):
        """연결된 클라이언트에 메시지를 전송한다"""
        srv = BluetoothServer(bt_config, on_message=AsyncMock(), tcp_mode=True, tcp_port=0)

        # 서버 시작
        await srv.start()
        port = srv.get_port()

        # 클라이언트 연결
        reader, writer = await asyncio.open_connection("127.0.0.1", port)

        # 연결 대기
        await asyncio.sleep(0.3)

        # 메시지 전송
        msg = {"type": "status", "state": "idle", "mic": False, "bt": True}
        await srv.send(msg)

        # 클라이언트에서 수신
        data = await asyncio.wait_for(reader.readline(), timeout=2.0)
        received = json.loads(data.decode("utf-8"))
        assert received["type"] == "status"
        assert received["state"] == "idle"

        writer.close()
        await srv.stop()

    @pytest.mark.asyncio
    async def test_send_when_not_connected(self, bt_config):
        """연결이 없을 때 send는 에러 없이 무시된다"""
        srv = BluetoothServer(bt_config, on_message=AsyncMock(), tcp_mode=True)
        msg = {"type": "status", "state": "idle", "mic": False, "bt": True}
        await srv.send(msg)  # 에러 없이 통과


class TestBluetoothServerReceive:
    """메시지 수신 테스트"""

    @pytest.mark.asyncio
    async def test_receive_message_calls_handler(self, bt_config):
        """클라이언트에서 보낸 메시지가 핸들러에 전달된다"""
        mock_handler = AsyncMock()
        srv = BluetoothServer(bt_config, on_message=mock_handler, tcp_mode=True, tcp_port=0)

        await srv.start()
        port = srv.get_port()

        # 클라이언트 연결 및 메시지 전송
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        await asyncio.sleep(0.3)

        msg = json.dumps({"type": "status_request"}) + "\n"
        writer.write(msg.encode("utf-8"))
        await writer.drain()

        await asyncio.sleep(0.5)

        # 핸들러 호출 확인
        mock_handler.assert_called()
        call_args = mock_handler.call_args[0][0]
        assert call_args["type"] == "status_request"

        writer.close()
        await srv.stop()


class TestBluetoothServerConnection:
    """연결 관리 테스트"""

    @pytest.mark.asyncio
    async def test_client_disconnect(self, bt_config):
        """클라이언트 연결 해제를 감지한다"""
        mock_handler = AsyncMock()
        srv = BluetoothServer(bt_config, on_message=mock_handler, tcp_mode=True, tcp_port=0)

        await srv.start()
        port = srv.get_port()

        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        await asyncio.sleep(0.3)
        assert srv.is_connected is True

        writer.close()
        await asyncio.sleep(0.5)
        assert srv.is_connected is False

        await srv.stop()
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_bt_server.py -v`
Expected: FAIL (ImportError)

**Step 3: 최소 구현**

Create: `emotional-chat/src/bluetooth/server.py`
```python
"""블루투스 RFCOMM 서버 (TCP 폴백 지원)

RFCOMM/SPP 서버로 안드로이드 앱과 통신한다.
개발/테스트 환경에서는 TCP 소켓으로 폴백한다.
"""
import asyncio
import json
import logging
from typing import Callable, Coroutine, Optional

from src.bluetooth.protocol import MessageProtocol

logger = logging.getLogger(__name__)

SPP_UUID = "00001101-0000-1000-8000-00805F9B34FB"
AsyncHandler = Callable[[dict], Coroutine]


class BluetoothServer:
    """RFCOMM/TCP 서버

    Args:
        bt_config: {"device_name": str, "auto_accept": bool}
        on_message: 메시지 수신 시 호출할 async 콜백
        tcp_mode: True면 TCP 소켓 사용 (테스트/개발용)
        tcp_port: TCP 모드 시 포트 (0이면 자동 할당)
    """

    def __init__(
        self,
        bt_config: dict,
        on_message: AsyncHandler,
        tcp_mode: bool = False,
        tcp_port: int = 9999,
    ) -> None:
        self._device_name = bt_config.get("device_name", "EmotionalChat")
        self._auto_accept = bt_config.get("auto_accept", True)
        self._on_message = on_message
        self._tcp_mode = tcp_mode
        self._tcp_port = tcp_port

        self._protocol = MessageProtocol()
        self._server = None
        self._writer: Optional[asyncio.StreamWriter] = None
        self._reader: Optional[asyncio.StreamReader] = None
        self._is_connected = False
        self._running = False
        self._accept_task = None
        self._read_task = None
        self._actual_port = tcp_port

    @property
    def is_connected(self) -> bool:
        return self._is_connected

    def get_port(self) -> int:
        return self._actual_port

    async def start(self) -> None:
        """서버 시작"""
        if self._running:
            return

        self._running = True

        if self._tcp_mode:
            self._server = await asyncio.start_server(
                self._handle_connection, "127.0.0.1", self._tcp_port
            )
            # 실제 할당된 포트 저장
            sock = self._server.sockets[0]
            self._actual_port = sock.getsockname()[1]
            logger.info("TCP 서버 시작: port=%d", self._actual_port)
        else:
            logger.info("RFCOMM 서버 시작: %s", self._device_name)
            # 실제 RFCOMM은 별도 구현 필요
            # 여기서는 TCP 폴백만 구현

    async def stop(self) -> None:
        """서버 중지"""
        self._running = False
        self._is_connected = False

        if self._writer:
            try:
                self._writer.close()
                await self._writer.wait_closed()
            except Exception:
                pass
            self._writer = None

        if self._read_task:
            self._read_task.cancel()
            try:
                await self._read_task
            except asyncio.CancelledError:
                pass

        if self._server:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

        logger.info("서버 중지됨")

    async def send(self, msg: dict) -> bool:
        """연결된 클라이언트에 메시지 전송

        Returns:
            성공 여부
        """
        if not self._writer or not self._is_connected:
            logger.debug("전송 실패: 연결 없음")
            return False

        try:
            encoded = self._protocol.encode(msg)
            self._writer.write(encoded)
            await self._writer.drain()
            logger.debug("메시지 전송: %s", msg.get("type", "unknown"))
            return True
        except Exception as e:
            logger.error("메시지 전송 오류: %s", e)
            self._is_connected = False
            return False

    async def _handle_connection(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """클라이언트 연결 처리"""
        addr = writer.get_extra_info("peername")
        logger.info("클라이언트 연결: %s", addr)

        # 기존 연결 해제
        if self._writer:
            try:
                self._writer.close()
            except Exception:
                pass

        self._reader = reader
        self._writer = writer
        self._is_connected = True
        self._protocol.reset_buffer()

        try:
            while self._running:
                data = await asyncio.wait_for(reader.read(4096), timeout=1.0)
                if not data:
                    break

                messages = self._protocol.feed(data)
                for msg in messages:
                    logger.debug("메시지 수신: %s", msg.get("type", "unknown"))
                    try:
                        await self._on_message(msg)
                    except Exception as e:
                        logger.error("메시지 핸들러 오류: %s", e)

        except asyncio.TimeoutError:
            pass
        except asyncio.CancelledError:
            pass
        except ConnectionResetError:
            logger.info("클라이언트 연결 리셋")
        except Exception as e:
            logger.error("연결 처리 오류: %s", e)
        finally:
            self._is_connected = False
            self._writer = None
            self._reader = None
            logger.info("클라이언트 연결 해제: %s", addr)
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_bt_server.py -v`
Expected: 4 passed

**Step 5: Commit**

```bash
git add emotional-chat/src/bluetooth/server.py emotional-chat/tests/test_bt_server.py
git commit -m "feat: BluetoothServer TCP 폴백 RFCOMM 서버 구현"
```

---

### Task 5: 통합 테스트 - MockBTClient와 BluetoothServer 연동

**Files:**
- Create: `emotional-chat/tests/test_bt_integration.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_bt_integration.py`
```python
"""블루투스 통합 테스트 - MockBTClient + BluetoothServer + MessageHandler"""
import asyncio
import json
import pytest
from unittest.mock import AsyncMock
from src.bluetooth.server import BluetoothServer
from src.bluetooth.handler import MessageHandler
from src.bluetooth.protocol import MessageProtocol


@pytest.fixture
def bt_config():
    return {"device_name": "TestDevice", "auto_accept": True}


class TestBTIntegration:
    """블루투스 통합 테스트"""

    @pytest.mark.asyncio
    async def test_setting_flow(self, bt_config):
        """설정 변경 요청 → 처리 → ACK 응답 흐름"""
        received_settings = {}

        async def on_setting(key, value):
            received_settings[key] = value

        handler = MessageHandler(
            on_setting=on_setting,
            on_mic_control=AsyncMock(),
            on_chat=AsyncMock(),
            on_wifi_config=AsyncMock(),
            on_status_request=AsyncMock(),
            on_settings_request=AsyncMock(),
        )

        srv = BluetoothServer(
            bt_config,
            on_message=handler.handle,
            tcp_mode=True,
            tcp_port=0,
        )

        await srv.start()
        port = srv.get_port()

        # 클라이언트 연결
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        await asyncio.sleep(0.3)

        # 설정 변경 전송
        msg = json.dumps({"type": "setting", "key": "character_name", "value": "미유"}) + "\n"
        writer.write(msg.encode("utf-8"))
        await writer.drain()
        await asyncio.sleep(0.5)

        # 핸들러가 호출되었는지 확인
        assert received_settings.get("character_name") == "미유"

        writer.close()
        await srv.stop()

    @pytest.mark.asyncio
    async def test_chat_flow(self, bt_config):
        """텍스트 채팅 요청 → 처리 흐름"""
        received_chats = []

        async def on_chat(text):
            received_chats.append(text)

        handler = MessageHandler(
            on_setting=AsyncMock(),
            on_mic_control=AsyncMock(),
            on_chat=on_chat,
            on_wifi_config=AsyncMock(),
            on_status_request=AsyncMock(),
            on_settings_request=AsyncMock(),
        )

        srv = BluetoothServer(
            bt_config,
            on_message=handler.handle,
            tcp_mode=True,
            tcp_port=0,
        )

        await srv.start()
        port = srv.get_port()

        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        await asyncio.sleep(0.3)

        # 채팅 메시지 전송
        msg = json.dumps({"type": "chat", "text": "안녕하세요!"}) + "\n"
        writer.write(msg.encode("utf-8"))
        await writer.drain()
        await asyncio.sleep(0.5)

        assert "안녕하세요!" in received_chats

        writer.close()
        await srv.stop()

    @pytest.mark.asyncio
    async def test_status_request_flow(self, bt_config):
        """상태 요청 → 상태 응답 흐름"""
        status_requested = []

        async def on_status_request():
            status_requested.append(True)

        handler = MessageHandler(
            on_setting=AsyncMock(),
            on_mic_control=AsyncMock(),
            on_chat=AsyncMock(),
            on_wifi_config=AsyncMock(),
            on_status_request=on_status_request,
            on_settings_request=AsyncMock(),
        )

        srv = BluetoothServer(
            bt_config,
            on_message=handler.handle,
            tcp_mode=True,
            tcp_port=0,
        )

        await srv.start()
        port = srv.get_port()

        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        await asyncio.sleep(0.3)

        # 상태 요청 전송
        msg = json.dumps({"type": "status_request"}) + "\n"
        writer.write(msg.encode("utf-8"))
        await writer.drain()
        await asyncio.sleep(0.5)

        assert len(status_requested) == 1

        # 서버에서 상태 응답 전송
        status = MessageProtocol.make_status("idle", False, True)
        await srv.send(status)

        # 클라이언트에서 수신
        data = await asyncio.wait_for(reader.readline(), timeout=2.0)
        received = json.loads(data.decode("utf-8"))
        assert received["type"] == "status"
        assert received["state"] == "idle"

        writer.close()
        await srv.stop()

    @pytest.mark.asyncio
    async def test_multiple_messages(self, bt_config):
        """여러 메시지를 연속으로 처리한다"""
        received = []

        async def on_message(msg):
            received.append(msg)

        srv = BluetoothServer(
            bt_config,
            on_message=on_message,
            tcp_mode=True,
            tcp_port=0,
        )

        await srv.start()
        port = srv.get_port()

        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        await asyncio.sleep(0.3)

        # 3개 메시지 연속 전송
        messages = [
            {"type": "status_request"},
            {"type": "settings_request"},
            {"type": "chat", "text": "테스트"},
        ]
        for m in messages:
            line = json.dumps(m) + "\n"
            writer.write(line.encode("utf-8"))
        await writer.drain()
        await asyncio.sleep(1.0)

        assert len(received) == 3

        writer.close()
        await srv.stop()
```

**Step 2: 테스트 실행하여 결과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_bt_integration.py -v`
Expected: 4 passed

**Step 3: Commit**

```bash
git add emotional-chat/tests/test_bt_integration.py
git commit -m "test: 블루투스 통합 테스트 (Server + Handler + Protocol)"
```

---

### Task 6: Bluetooth 모듈 export 정리 및 전체 테스트

**Files:**
- Modify: `emotional-chat/src/bluetooth/__init__.py`

**Step 1: __init__.py 확인**

`emotional-chat/src/bluetooth/__init__.py`는 Task 1에서 이미 작성됨.

**Step 2: 전체 테스트 실행**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_bt_protocol.py tests/test_bt_handler.py tests/test_bt_server.py tests/test_bt_integration.py -v`
Expected: 모든 테스트 PASS

**Step 3: Commit**

```bash
git add emotional-chat/src/bluetooth/__init__.py
git commit -m "refactor: Bluetooth 모듈 export 정리"
```
