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

logger = logging.getLogger(__name__)


class Dashboard:
    """터미널 대시보드

    Rich Live Display를 사용하여 서버 상태, 설정, 대화 내역,
    시스템 로그를 실시간으로 터미널에 표시한다.

    Args:
        max_conversations: 표시할 최대 대화 수
        max_logs: 표시할 최대 로그 수
    """

    def __init__(
        self, max_conversations: int = 8, max_logs: int = 12
    ) -> None:
        self._console = Console()
        self._live: Live | None = None
        self._running = False
        self._refresh_task: asyncio.Task | None = None
        self._status = "idle"
        self._bt_state = "waiting"
        self._bt_address = ""
        self._character_name = ""
        self._turn_count = 0
        self._memory_count = 0
        self._settings: dict = {}
        self._conversations: deque = deque(maxlen=max_conversations)
        self._logs: deque = deque(maxlen=max_logs)

    def update_status(self, **kwargs) -> None:
        """상태 정보 업데이트 (키워드 인자)"""
        for key, value in kwargs.items():
            if hasattr(self, f"_{key}"):
                setattr(self, f"_{key}", value)

    def update_bt_state(self, state: str, address: str = "") -> None:
        """블루투스 연결 상태 업데이트 (waiting/connected/disconnected)"""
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
            "role": role, "text": text, "emotion": emotion,
            "time": datetime.now().strftime("%H:%M:%S"),
        })

    def add_log(self, message: str, level: str = "INFO") -> None:
        """로그 추가 (level: INFO/WARNING/ERROR/DEBUG)"""
        self._logs.append({
            "time": datetime.now().strftime("%H:%M:%S"),
            "level": level, "message": message,
        })

    async def start(self) -> None:
        """대시보드 시작"""
        self._running = True
        self._live = Live(
            self._build_layout(),
            console=self._console,
            refresh_per_second=1,
            screen=False,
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
        """주기적 화면 갱신 (1초 간격)"""
        while self._running:
            try:
                await asyncio.sleep(1)
                if self._live:
                    self._live.update(self._build_layout())
            except asyncio.CancelledError:
                break

    def _build_layout(self) -> Layout:
        """전체 레이아웃 구성 (4행)"""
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
        status_icons = {
            "idle": "[green]● 대기 중[/]",
            "thinking": "[yellow]● 생각 중[/]",
            "listening": "[cyan]● 듣는 중[/]",
            "speaking": "[magenta]● 말하는 중[/]",
            "processing": "[yellow]● 처리 중[/]",
            "error": "[red]● 오류[/]",
        }
        status_text = status_icons.get(
            self._status, f"[white]● {self._status}[/]"
        )
        bt_icons = {
            "waiting": "[blue]◆ 연결 대기[/]",
            "connected": "[green]◆ 연결됨[/]",
            "disconnected": "[red]◆ 연결 끊김[/]",
            "error": "[bold red]◆ BT 오류[/]",
            "retrying": "[yellow]◆ BT 재시도 중[/]",
        }
        bt_text = bt_icons.get(self._bt_state, "[white]◆ 알 수 없음[/]")
        if self._bt_address:
            if self._bt_state == "connected":
                bt_text += f" ({self._bt_address})"
            elif self._bt_state in ("error", "retrying"):
                bt_text += f" - {self._bt_address}"
        char_name = self._character_name or "(미설정)"
        header = (
            f"  상태: {status_text}    "
            f"BT: {bt_text}    "
            f"캐릭터: [bold]{char_name}[/]    "
            f"턴: {self._turn_count}  기억: {self._memory_count}개"
        )
        return Panel(
            header, title="감성형 캐릭터 채팅 서비스", border_style="blue"
        )

    def _build_settings(self) -> Panel:
        """설정 테이블 패널 (2열 배치)"""
        table = Table(
            show_header=False, expand=True, box=None, padding=(0, 2)
        )
        table.add_column("key1", style="dim", no_wrap=True)
        table.add_column("val1", no_wrap=True)
        table.add_column("key2", style="dim", no_wrap=True)
        table.add_column("val2", no_wrap=True)
        display_items = [
            ("모델", self._settings.get("llm_model", "-")),
            ("캐릭터", self._settings.get("character_name", "-")),
            ("TTS속도", self._settings.get("tts_speed", "-")),
            ("닉네임", self._settings.get("user_nickname", "-")),
            ("침묵", f"{self._settings.get('silence_timeout', '-')}초"),
            ("선제대화", self._settings.get("proactive_talk_enabled", "-")),
        ]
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
                emotion = f"\\[{msg['emotion']}] " if msg.get("emotion") else ""
                lines.append(f"  [bold magenta]●[/] {emotion}{msg['text']}")
        if not lines:
            lines.append("  [dim]대화 없음[/]")
        return Panel("\n".join(lines), title="최근 대화", border_style="green")

    def _build_logs(self) -> Panel:
        """시스템 로그 패널"""
        level_colors = {
            "INFO": "white", "WARNING": "yellow",
            "ERROR": "red", "DEBUG": "dim",
        }
        lines = []
        for log in self._logs:
            color = level_colors.get(log["level"], "white")
            lines.append(
                f"  [dim]{log['time']}[/] [{color}]{log['message']}[/]"
            )
        if not lines:
            lines.append("  [dim]로그 없음[/]")
        return Panel("\n".join(lines), title="시스템 로그", border_style="yellow")


class DashboardLogHandler(logging.Handler):
    """Dashboard로 로그를 전달하는 logging.Handler

    Python logging 시스템과 Dashboard를 연결하여
    모든 로그가 대시보드 로그 패널에 표시되도록 한다.
    """

    def __init__(self, dashboard: Dashboard) -> None:
        super().__init__()
        self._dashboard = dashboard

    def emit(self, record: logging.LogRecord) -> None:
        """로그 레코드를 대시보드에 전달"""
        try:
            self._dashboard.add_log(record.getMessage(), record.levelname)
        except Exception:
            self.handleError(record)
