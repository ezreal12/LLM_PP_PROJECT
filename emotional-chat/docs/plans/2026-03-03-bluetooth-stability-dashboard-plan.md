# 블루투스 안정성 고도화 + 터미널 대시보드 구현 계획서

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task.

**Goal:** RFCOMM 블루투스 연결 안정성을 강화하고, Rich 기반 터미널 대시보드로 실시간 모니터링을 제공하며, 앱에서 블루투스를 제외한 모든 설정을 제어할 수 있게 한다.

**Architecture:** BluetoothServer를 RFCOMM 전용으로 전환하고 Heartbeat 메커니즘을 추가한다. Rich Live Display로 상태/설정/대화/로그를 고정 패널에 실시간 표시한다. BT_KEY_MAP을 확장하고 설정 변경 시 실행 중 모듈에 즉시 반영한다.

**Tech Stack:** Python 3.11+, asyncio, Rich, PyBluez, LangChain

---

## Task 1: 프로토콜 확장 + 의존성 추가

`rich` 패키지를 requirements.txt에 추가하고, ping/pong heartbeat 메시지 타입을 프로토콜에 추가한다.

**Files:**
- Modify: `requirements.txt` - `rich>=13.0` 추가
- Modify: `src/bluetooth/protocol.py` - PING/PONG 메시지 타입 및 편의 메서드 추가
- Modify: `src/bluetooth/handler.py` - pong 핸들러 추가

**Step 1: requirements.txt에 rich 추가**

`requirements.txt`의 `# Logging` 섹션 뒤에 추가:
```
# UI
rich>=13.0
```

**Step 2: protocol.py에 PING/PONG 메시지 타입 추가**

`MessageType` 클래스에 추가:
```python
# Heartbeat
PING = "ping"
PONG = "pong"
```

`MessageProtocol` 클래스에 편의 메서드 추가:
```python
@staticmethod
def make_ping() -> dict:
    return {"type": MessageType.PING}

@staticmethod
def make_pong() -> dict:
    return {"type": MessageType.PONG}
```

**Step 3: handler.py에 pong 핸들러 추가**

`MessageHandler.__init__`에 `on_pong` 콜백 파라미터 추가.
`_handlers` dict에 `"pong": self._handle_pong` 추가.
`_handle_pong` 메서드: `await self._on_pong()` 호출.
**주의**: `ping` 메시지는 handler가 아닌 BluetoothServer에서 직접 처리하므로 handler에 등록하지 않음.

---

## Task 2: Rich 터미널 대시보드 모듈 생성

Rich Live Display 기반의 실시간 터미널 대시보드. 상단 고정 패널(상태+설정)과 하단 스크롤 패널(대화+로그)로 구성.

**Files:**
- Create: `src/ui/__init__.py` (빈 파일)
- Create: `src/ui/dashboard.py`

**대시보드 레이아웃:**
```
┌─── 감성형 캐릭터 채팅 서비스 ───────────────────────────┐
│ 상태: 🟢 대기 중    BT: 🔵 연결 대기    턴: 0  기억: 17 │
├─── 현재 설정 ───────────────────────────────────────────┤
│ LLM 모델    gemini-2.5-flash   캐릭터    미유           │
│ TTS 속도    1.0                침묵      60초           │
│ 선제 대화   활성화             닉네임    사용자          │
├─── 최근 대화 ───────────────────────────────────────────┤
│ 🗣 안녕! 나는 홍길동이야                                     │
│ 🤖 [happy] 반가워 홍길동아~                                │
├─── 시스템 로그 ─────────────────────────────────────────┤
│ 14:30:01 RFCOMM 서버 시작                               │
│ 14:30:05 페어링 대기 중...                              │
│ 14:31:22 클라이언트 연결                                │
└─────────────────────────────────────────────────────────┘
```

**Dashboard 클래스 설계:**

```python
"""Rich 기반 터미널 대시보드

실시간으로 서버 상태, 설정, 대화, 로그를 터미널에 표시한다.
상태/설정 패널은 고정 위치, 대화/로그는 최신 N개만 스크롤 표시.
"""
import asyncio
import logging
from collections import deque
from datetime import datetime

from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

logger = logging.getLogger(__name__)


class Dashboard:
    """터미널 대시보드

    Args:
        max_conversations: 표시할 최대 대화 수
        max_logs: 표시할 최대 로그 수
    """

    def __init__(
        self, max_conversations: int = 8, max_logs: int = 12
    ) -> None:
        self._console = Console()
        self._live = None
        self._running = False
        self._refresh_task = None

        # 상태 정보
        self._status = "idle"
        self._bt_state = "waiting"  # waiting, connected, disconnected
        self._bt_address = ""
        self._character_name = ""
        self._turn_count = 0
        self._memory_count = 0

        # 설정 정보
        self._settings = {}

        # 대화 기록
        self._conversations = deque(maxlen=max_conversations)

        # 로그 기록
        self._logs = deque(maxlen=max_logs)

    def update_status(self, **kwargs) -> None:
        """상태 정보 업데이트 (키워드 인자)"""
        for key, value in kwargs.items():
            if hasattr(self, f"_{key}"):
                setattr(self, f"_{key}", value)

    def update_bt_state(self, state: str, address: str = "") -> None:
        """블루투스 연결 상태 업데이트
        state: 'waiting', 'connected', 'disconnected'
        """
        self._bt_state = state
        self._bt_address = address

    def update_settings(self, settings: dict) -> None:
        """설정 정보 전체 업데이트"""
        self._settings = settings.copy()

    def update_setting(self, key: str, value) -> None:
        """개별 설정 업데이트"""
        self._settings[key] = value

    def add_conversation(self, role: str, text: str, emotion: str = "") -> None:
        """대화 추가 (role: 'user' 또는 'assistant')"""
        self._conversations.append({
            "role": role,
            "text": text,
            "emotion": emotion,
            "time": datetime.now().strftime("%H:%M:%S"),
        })

    def add_log(self, message: str, level: str = "INFO") -> None:
        """로그 추가"""
        self._logs.append({
            "time": datetime.now().strftime("%H:%M:%S"),
            "level": level,
            "message": message,
        })

    async def start(self) -> None:
        """대시보드 시작"""
        self._running = True
        self._live = Live(
            self._build_layout(),
            console=self._console,
            refresh_per_second=0,
            screen=True,
        )
        self._live.start()
        self._refresh_task = asyncio.create_task(self._refresh_loop())

    async def stop(self) -> None:
        """대시보드 중지"""
        self._running = False
        if self._refresh_task:
            self._refresh_task.cancel()
            try:
                await self._refresh_task
            except asyncio.CancelledError:
                pass
        if self._live:
            self._live.stop()

    async def _refresh_loop(self) -> None:
        """주기적 화면 갱신 (1초)"""
        while self._running:
            try:
                await asyncio.sleep(1)
                if self._live:
                    self._live.update(self._build_layout())
            except asyncio.CancelledError:
                break

    def _build_layout(self) -> Layout:
        """전체 레이아웃 구성"""
        layout = Layout()
        layout.split_column(
            Layout(name="header", size=3),
            Layout(name="settings", size=6),
            Layout(name="conversations", ratio=1),
            Layout(name="logs", ratio=1),
        )
        layout["header"].update(self._build_header())
        layout["settings"].update(self._build_settings())
        layout["conversations"].update(self._build_conversations())
        layout["logs"].update(self._build_logs())
        return layout

    def _build_header(self) -> Panel:
        """상태 헤더 패널"""
        # 상태 아이콘
        status_icons = {
            "idle": "[green]● 대기 중[/]",
            "thinking": "[yellow]● 생각 중[/]",
            "listening": "[cyan]● 듣는 중[/]",
            "speaking": "[magenta]● 말하는 중[/]",
            "processing": "[yellow]● 처리 중[/]",
            "error": "[red]● 오류[/]",
        }
        status_text = status_icons.get(self._status, f"[white]● {self._status}[/]")

        # BT 상태 아이콘
        bt_icons = {
            "waiting": "[blue]◆ 연결 대기[/]",
            "connected": "[green]◆ 연결됨[/]",
            "disconnected": "[red]◆ 연결 끊김[/]",
        }
        bt_text = bt_icons.get(self._bt_state, "[white]◆ 알 수 없음[/]")
        if self._bt_address and self._bt_state == "connected":
            bt_text += f" ({self._bt_address})"

        char_name = self._character_name or "(미설정)"
        header = (
            f"  상태: {status_text}    "
            f"BT: {bt_text}    "
            f"캐릭터: [bold]{char_name}[/]    "
            f"턴: {self._turn_count}  기억: {self._memory_count}개"
        )
        return Panel(header, title="감성형 캐릭터 채팅 서비스", border_style="blue")

    def _build_settings(self) -> Panel:
        """설정 테이블 패널"""
        table = Table(show_header=False, expand=True, box=None, padding=(0, 2))
        table.add_column("key1", style="dim", width=16)
        table.add_column("val1", width=22)
        table.add_column("key2", style="dim", width=16)
        table.add_column("val2", width=22)

        # 표시할 주요 설정 (2열 배치)
        display_items = [
            ("LLM 모델", self._settings.get("llm_model", "-")),
            ("캐릭터 이름", self._settings.get("character_name", "-")),
            ("TTS 속도", self._settings.get("tts_speed", "-")),
            ("사용자 닉네임", self._settings.get("user_nickname", "-")),
            ("침묵 타임아웃", f"{self._settings.get('silence_timeout', '-')}초"),
            ("선제 대화", self._settings.get("proactive_talk_enabled", "-")),
        ]
        # 2개씩 묶어서 행 추가
        for i in range(0, len(display_items), 2):
            k1, v1 = display_items[i]
            if i + 1 < len(display_items):
                k2, v2 = display_items[i + 1]
            else:
                k2, v2 = "", ""
            table.add_row(k1, str(v1), k2, str(v2))

        return Panel(table, title="현재 설정", border_style="cyan")

    def _build_conversations(self) -> Panel:
        """최근 대화 패널"""
        lines = []
        for msg in self._conversations:
            if msg["role"] == "user":
                lines.append(f"  [bold cyan]●[/] {msg['text']}")
            else:
                emotion = f"[{msg['emotion']}] " if msg.get("emotion") else ""
                lines.append(f"  [bold magenta]●[/] {emotion}{msg['text']}")

        if not lines:
            lines.append("  [dim]대화 없음[/]")

        content = "\n".join(lines)
        return Panel(content, title="최근 대화", border_style="green")

    def _build_logs(self) -> Panel:
        """시스템 로그 패널"""
        lines = []
        for log in self._logs:
            level = log["level"]
            color = {
                "INFO": "white",
                "WARNING": "yellow",
                "ERROR": "red",
                "DEBUG": "dim",
            }.get(level, "white")
            lines.append(
                f"  [dim]{log['time']}[/] [{color}]{log['message']}[/]"
            )

        if not lines:
            lines.append("  [dim]로그 없음[/]")

        content = "\n".join(lines)
        return Panel(content, title="시스템 로그", border_style="yellow")


class DashboardLogHandler(logging.Handler):
    """Dashboard로 로그를 전달하는 logging.Handler

    logging 시스템과 Dashboard를 연결하여
    모든 로그가 대시보드 로그 패널에 표시되도록 한다.
    """

    def __init__(self, dashboard: Dashboard) -> None:
        super().__init__()
        self._dashboard = dashboard

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = record.getMessage()
            self._dashboard.add_log(msg, record.levelname)
        except Exception:
            self.handleError(record)
```

---

## Task 3: BT_KEY_MAP 확장 + 설정 타입 변환

블루투스를 제외한 모든 설정을 앱에서 제어 가능하도록 BT_KEY_MAP을 확장하고 타입 변환을 추가한다.

**Files:**
- Modify: `src/core/config.py`

**Step 1: BT_KEY_MAP 확장**

기존 11개 → 25개로 확장:
```python
BT_KEY_MAP = {
    # API 키
    "openrouter_api_key": ("api_keys", "openrouter"),
    "whisper_api_key": ("api_keys", "whisper"),
    "supertone_api_key": ("api_keys", "supertone"),
    # LLM
    "llm_model": ("llm", "model"),
    "llm_temperature": ("llm", "temperature"),
    "llm_max_tokens": ("llm", "max_tokens"),
    # 캐릭터
    "character_name": ("character", "name"),
    "user_nickname": ("character", "user_nickname"),
    # TTS
    "supertone_voice_id": ("tts", "voice_id"),
    "tts_model": ("tts", "model"),
    "tts_default_style": ("tts", "default_style"),
    "tts_speed": ("tts", "speed"),
    "tts_pitch_shift": ("tts", "pitch_shift"),
    "tts_pitch_variance": ("tts", "pitch_variance"),
    # STT
    "stt_language": ("stt", "language"),
    "stt_vad_aggressiveness": ("stt", "vad_aggressiveness"),
    "stt_silence_threshold_ms": ("stt", "silence_threshold_ms"),
    "stt_max_recording_seconds": ("stt", "max_recording_seconds"),
    # 대화
    "silence_timeout": ("conversation", "silence_timeout_seconds"),
    "proactive_talk_enabled": ("conversation", "proactive_talk_enabled"),
    "proactive_talk_min_delay": ("conversation", "proactive_talk_min_delay"),
    "proactive_talk_max_delay": ("conversation", "proactive_talk_max_delay"),
    "context_window_size": ("conversation", "context_window_size"),
    "memory_extraction_interval": ("conversation", "memory_extraction_interval"),
    "evolution_interval": ("conversation", "evolution_interval"),
}
```

**Step 2: apply_bt_setting() 타입 변환 확장**

```python
# 타입 변환 매핑
_FLOAT_KEYS = {"tts_speed", "tts_pitch_variance", "llm_temperature"}
_INT_KEYS = {
    "tts_pitch_shift", "silence_timeout", "llm_max_tokens",
    "stt_vad_aggressiveness", "stt_silence_threshold_ms",
    "stt_max_recording_seconds", "proactive_talk_min_delay",
    "proactive_talk_max_delay", "context_window_size",
    "memory_extraction_interval", "evolution_interval",
}
_BOOL_KEYS = {"proactive_talk_enabled"}
```

`apply_bt_setting` 메서드 내 타입 변환:
```python
if bt_key in _FLOAT_KEYS:
    value = float(value)
elif bt_key in _INT_KEYS:
    value = int(value)
elif bt_key in _BOOL_KEYS:
    if isinstance(value, str):
        value = value.lower() in ("true", "1", "yes")
```

---

## Task 4: BluetoothServer RFCOMM 전용 전환 + Heartbeat

RFCOMM 전용 모드로 전환하고 Heartbeat 메커니즘을 추가한다.

**Files:**
- Modify: `src/bluetooth/server.py`

**핵심 변경사항:**

1. **RFCOMM 기본 모드**: `tcp_mode` 기본값을 `False`로 변경, PyBluez 미설치 시 명확한 에러
2. **Heartbeat 태스크**: 30초마다 ping 전송, 3회 미응답 시 연결 끊김 처리
3. **on_pong 콜백**: pong 수신 시 heartbeat 카운터 리셋
4. **재연결 대기**: 연결 끊김 후 자동으로 accept 루프로 복귀

**Heartbeat 로직:**
```python
HEARTBEAT_INTERVAL = 30  # 초
HEARTBEAT_MAX_MISS = 3   # 최대 미응답 횟수

async def _heartbeat_loop(self) -> None:
    """Heartbeat 모니터링 루프"""
    while self._running and self._is_connected:
        await asyncio.sleep(HEARTBEAT_INTERVAL)
        if not self._is_connected:
            break
        self._heartbeat_miss_count += 1
        await self.send(MessageProtocol.make_ping())
        if self._heartbeat_miss_count >= HEARTBEAT_MAX_MISS:
            logger.warning("Heartbeat 타임아웃 (%d회 미응답)", HEARTBEAT_MAX_MISS)
            await self._disconnect_client()
            break

def on_pong_received(self) -> None:
    """pong 수신 시 호출"""
    self._heartbeat_miss_count = 0
```

**BluetoothServer 변경 요약:**

1. `__init__`: `tcp_mode=False` 기본값, `_heartbeat_miss_count` 추가, `_heartbeat_task` 추가, `_on_pong` 콜백 추가
2. `start()`: RFCOMM을 기본으로 시작, PyBluez 미설치 시 에러 로그 + 종료 (TCP 폴백 제거)
3. `_handle_rfcomm_client()`: 연결 시 heartbeat 태스크 시작, 해제 시 heartbeat 태스크 취소
4. `_disconnect_client()`: 새 메서드 - 클라이언트 소켓 닫기 + 상태 정리
5. `_heartbeat_loop()`: 새 메서드 - 주기적 ping + 미응답 감지
6. `on_pong_received()`: 새 메서드 - heartbeat 카운터 리셋
7. `stop()`: heartbeat 태스크 정리 추가

**RFCOMM accept 루프 변경**: 연결 끊김 후 자동으로 다시 accept 대기 (재연결 지원)

---

## Task 5: Orchestrator 설정 즉시 반영 + 대시보드 연동

설정 변경 시 실행 중인 모듈에 즉시 반영하고, 대시보드에 실시간 상태를 업데이트한다.

**Files:**
- Modify: `src/core/orchestrator.py`

**핵심 변경사항:**

### 5-1. Dashboard 연동

`__init__`에 `dashboard` 파라미터 추가 (Optional). 대시보드가 있으면:
- 채팅 수신/응답 시 `dashboard.add_conversation()` 호출
- 상태 변경 시 `dashboard.update_status()` 호출
- 설정 변경 시 `dashboard.update_setting()` 호출
- BT 연결/해제 시 `dashboard.update_bt_state()` 호출

### 5-2. 설정 즉시 반영 (_on_setting 확장)

```python
async def _on_setting(self, key: str, value) -> None:
    success = self._config.apply_bt_setting(key, value)
    await self._bt_server.send(
        MessageProtocol.make_setting_ack(key, success)
    )
    if success:
        self._apply_live_setting(key, value)
        if self._dashboard:
            self._dashboard.update_setting(key, value)

def _apply_live_setting(self, key: str, value) -> None:
    """설정 변경을 실행 중인 모듈에 즉시 반영"""
    if key == "llm_model":
        self._llm.update_model(str(value))
    elif key == "llm_temperature":
        self._llm._temperature = float(value)
        self._llm._llm = self._llm._create_llm()
    elif key == "llm_max_tokens":
        self._llm._max_tokens = int(value)
        self._llm._llm = self._llm._create_llm()
    elif key == "character_name":
        self._char_mgr._data["name"] = str(value)
        self._char_mgr.save()
    elif key == "user_nickname":
        self._user_profile.update_nickname(str(value))
    elif key == "silence_timeout":
        self._proactive._timeout = int(value)
    elif key == "proactive_talk_enabled":
        enabled = value if isinstance(value, bool) else str(value).lower() in ("true", "1")
        self._proactive.enabled = enabled
    elif key == "proactive_talk_min_delay":
        self._proactive._min_delay = int(value)
    elif key == "proactive_talk_max_delay":
        self._proactive._max_delay = int(value)
    elif key == "context_window_size":
        self._short_mem._max_size = int(value)
    elif key == "evolution_interval":
        self._evolution_interval = int(value)
    elif key == "memory_extraction_interval":
        self._memory_extraction_interval = int(value)
```

### 5-3. _on_chat에 대시보드 업데이트 추가

```python
# 대화 시작 시
if self._dashboard:
    self._dashboard.add_conversation("user", text)
    self._dashboard.update_status(status="thinking")

# 응답 후
if self._dashboard:
    self._dashboard.add_conversation("assistant", response.text, response.emotion)
    self._dashboard.update_status(
        status="idle",
        turn_count=self._short_mem.turn_count,
    )
```

### 5-4. BluetoothServer에 on_pong 콜백 연결

`MessageHandler`에 `on_pong` 콜백 추가:
```python
self._msg_handler = MessageHandler(
    ...,
    on_pong=self._bt_server.on_pong_received,
)
```

### 5-5. BT 이벤트 → 대시보드

EventBus에 BT_CONNECTED/BT_DISCONNECTED 구독하여 대시보드 업데이트:
```python
async def _on_bt_connected(self, data):
    if self._dashboard:
        self._dashboard.update_bt_state("connected", data.get("address", ""))

async def _on_bt_disconnected(self, data):
    if self._dashboard:
        self._dashboard.update_bt_state("waiting")
```

---

## Task 6: main.py 통합 + RFCOMM 기본 모드

main.py에 대시보드를 통합하고 RFCOMM을 기본 모드로 설정한다.

**Files:**
- Modify: `main.py`

**핵심 변경사항:**

1. **Dashboard 생성**: `setup_logging()`에서 DashboardLogHandler 추가
2. **콘솔 핸들러 제거**: Rich Live Display와 충돌 방지 (파일 핸들러는 유지)
3. **Dashboard를 orchestrator에 전달**
4. **초기 설정을 대시보드에 표시**
5. **RFCOMM 기본 모드**: orchestrator에서 `tcp_mode=False`로 변경

```python
async def run() -> None:
    # ... 기존 초기화 코드 ...

    # 대시보드 생성
    dashboard = Dashboard()

    # 로깅에 대시보드 핸들러 추가 (콘솔 핸들러 대체)
    root_logger = logging.getLogger()
    # 기존 StreamHandler 제거
    for h in root_logger.handlers[:]:
        if isinstance(h, logging.StreamHandler) and not isinstance(h, RotatingFileHandler):
            root_logger.removeHandler(h)
    # 대시보드 핸들러 추가
    dash_handler = DashboardLogHandler(dashboard)
    dash_handler.setLevel(logging.INFO)
    root_logger.addHandler(dash_handler)

    # 초기 설정 표시
    dashboard.update_settings(config.get_settings_for_bt())
    dashboard.update_status(
        character_name=config.get("character", "name") or "(미설정)",
    )

    # 오케스트레이터 생성 (대시보드 전달)
    orchestrator = ConversationOrchestrator(
        config=config,
        event_bus=event_bus,
        app_state=app_state,
        data_dir=DATA_DIR,
        dashboard=dashboard,
    )

    # 대시보드 시작
    await dashboard.start()

    await orchestrator.start()

    # ... 시그널 처리 ...

    try:
        await stop_event.wait()
    finally:
        await orchestrator.stop()
        await dashboard.stop()
```

---

## 수정 대상 파일 요약

| Task | 파일 | 작업 |
|------|------|------|
| 1 | `requirements.txt` | 수정 (`rich>=13.0` 추가) |
| 1 | `src/bluetooth/protocol.py` | 수정 (PING/PONG 추가) |
| 1 | `src/bluetooth/handler.py` | 수정 (pong 핸들러 추가) |
| 2 | `src/ui/__init__.py` | **생성** (빈 파일) |
| 2 | `src/ui/dashboard.py` | **생성** (~250줄) |
| 3 | `src/core/config.py` | 수정 (BT_KEY_MAP 확장) |
| 4 | `src/bluetooth/server.py` | 수정 (RFCOMM + heartbeat) |
| 5 | `src/core/orchestrator.py` | 수정 (대시보드 + 설정 반영) |
| 6 | `main.py` | 수정 (대시보드 통합) |
