# 블루투스 실행 안정성 리팩토링 구현 계획

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** BluetoothServer의 시스템 전제조건 미충족 시 전체 앱이 크래시되는 구조를 리팩토링하여, 블루투스 실패 시에도 앱이 안정적으로 동작하고 자동 복구를 시도하는 구조로 개선한다.

**Architecture:** 3개 레이어(BluetoothServer → Orchestrator → main.py)에 걸쳐 Preflight Check, Graceful Degradation, Auto-Retry 메커니즘을 추가한다. BluetoothServer에 시스템 전제조건 검증과 에러 처리를, Orchestrator에 서비스 시작 분리와 BT 재시도 로직을, Dashboard에 BT 에러/재시도 상태 표시를 추가한다.

**Tech Stack:** Python 3.13, asyncio, PyBluez, subprocess, Rich(Dashboard)

**근본 원인 분석 보고서:** `memory/emotional-chat-bluetooth-rfcomm-error93-root-cause-analysis.md`

---

## Task 1: BluetoothServer Preflight Check 시스템 추가

**목표:** RFCOMM 소켓 생성 전에 시스템 전제조건을 검증하고, 실패 시 진단 메시지를 제공하며, 가능한 경우 자동 복구를 시도한다.

**Files:**
- Modify: `src/bluetooth/server.py`

**Step 1: Preflight Check 메서드 추가**

`server.py`에 `_preflight_check()` 메서드를 추가한다. 이 메서드는 BluetoothSocket 생성 전에 호출되어 3가지 시스템 전제조건을 검증한다.

```python
def _preflight_check(self) -> tuple[bool, list[str]]:
    """블루투스 시스템 전제조건 검증

    Returns:
        (all_passed, issues): 전체 통과 여부와 발견된 문제 목록
    """
    issues = []

    # 1. RFCOMM 커널 모듈 확인
    rfcomm_loaded = self._check_rfcomm_module()
    if not rfcomm_loaded:
        # 자동 복구 시도
        if self._try_load_rfcomm():
            logger.info("RFCOMM 모듈 자동 로드 성공")
        else:
            issues.append(
                "RFCOMM 커널 모듈이 로드되지 않았습니다. "
                "'sudo modprobe rfcomm' 실행이 필요합니다."
            )

    # 2. BlueZ 데몬 실행 확인
    if not self._check_bluetoothd():
        issues.append(
            "BlueZ 데몬(bluetoothd)이 실행되지 않고 있습니다. "
            "'sudo systemctl start bluetooth' 실행이 필요합니다."
        )

    # 3. HCI 어댑터 확인
    if not self._check_hci_adapter():
        issues.append(
            "블루투스 어댑터(hci0)가 감지되지 않거나 비활성 상태입니다. "
            "'sudo hciconfig hci0 up' 실행이 필요합니다."
        )

    return (len(issues) == 0, issues)
```

**Step 2: 개별 검증 헬퍼 메서드 추가**

```python
@staticmethod
def _check_rfcomm_module() -> bool:
    """RFCOMM 커널 모듈 로드 여부 확인"""
    try:
        with open("/proc/modules", "r") as f:
            for line in f:
                if line.startswith("rfcomm "):
                    return True
        return False
    except OSError:
        return False

@staticmethod
def _try_load_rfcomm() -> bool:
    """RFCOMM 모듈 로드 시도 (sudo 필요)"""
    result = subprocess.run(
        ["sudo", "-n", "modprobe", "rfcomm"],
        capture_output=True, text=True, timeout=10,
    )
    return result.returncode == 0

@staticmethod
def _check_bluetoothd() -> bool:
    """BlueZ 데몬 실행 여부 확인"""
    result = subprocess.run(
        ["systemctl", "is-active", "--quiet", "bluetooth"],
        capture_output=True, timeout=5,
    )
    return result.returncode == 0

@staticmethod
def _check_hci_adapter() -> bool:
    """HCI 블루투스 어댑터 활성 여부 확인"""
    result = subprocess.run(
        ["hciconfig", "hci0"],
        capture_output=True, text=True, timeout=5,
    )
    return result.returncode == 0 and "UP RUNNING" in result.stdout
```

**Step 3: start() 메서드에 Preflight Check 통합 및 에러 처리 추가**

기존 `start()` 메서드를 수정하여 preflight check를 먼저 수행하고, 실패 시 `BluetoothStartError` 를 발생시킨다.

```python
async def start(self) -> None:
    """RFCOMM 서버 시작

    Raises:
        BluetoothStartError: 블루투스 시스템 전제조건 미충족 시
    """
    if self._running:
        return

    # Preflight Check
    passed, issues = self._preflight_check()
    if not passed:
        for issue in issues:
            logger.error("BT Preflight 실패: %s", issue)
        raise BluetoothStartError(
            "블루투스 시스템 전제조건 미충족", issues=issues
        )

    # RFCOMM 서버 시작
    try:
        self._bt_socket = bluetooth.BluetoothSocket(bluetooth.RFCOMM)
        self._bt_socket.bind(("", bluetooth.PORT_ANY))
        self._bt_socket.listen(1)
    except Exception as e:
        raise BluetoothStartError(
            f"RFCOMM 소켓 생성 실패: {e}",
            issues=[str(e)],
        ) from e

    self._running = True
    port = self._bt_socket.getsockname()[1]
    self._advertise_spp(port)
    self._setup_discoverable()

    self._actual_port = port
    logger.info(
        "RFCOMM 서버 시작: port=%d, name=%s", port, self._device_name
    )

    # 비동기 accept 루프 시작
    self._accept_task = asyncio.create_task(
        self._rfcomm_accept_loop()
    )
```

**주의사항:**
- `self._running = True`는 소켓 생성 **성공 후**로 이동 (기존에는 소켓 생성 전에 설정)
- 소켓 생성 실패 시 `BluetoothStartError` 발생 (기존에는 저수준 에러 그대로 전파)

**Step 4: BluetoothStartError 커스텀 예외 클래스 추가**

`server.py` 상단에 추가:

```python
class BluetoothStartError(Exception):
    """블루투스 서버 시작 실패 시 발생하는 예외

    Attributes:
        issues: 발견된 문제 목록 (진단 메시지)
    """

    def __init__(self, message: str, issues: list[str] | None = None):
        super().__init__(message)
        self.issues = issues or []
```

**Step 5: __init__.py에 BluetoothStartError export 추가**

`src/bluetooth/__init__.py`에 `BluetoothStartError`를 export 목록에 추가.

---

## Task 2: Orchestrator 서비스 시작 Graceful Degradation

**목표:** BluetoothServer.start() 실패 시에도 다른 서비스(선제대화, 이벤트 구독 등)가 정상 시작되고, BT는 백그라운드에서 자동 재시도하는 구조로 변경한다.

**Files:**
- Modify: `src/core/orchestrator.py`

**Step 1: start() 메서드 리팩토링 - BT 시작 분리**

```python
async def start(self) -> None:
    """모든 서비스 시작 (BT 실패 시에도 다른 서비스 계속 시작)"""
    # 1. BT 서버 시작 시도 (실패해도 계속 진행)
    bt_started = await self._try_start_bluetooth()

    # 2. 선제 대화 엔진 시작 (BT와 독립)
    self._proactive.enabled = True
    await self._proactive.start()
    logger.info("선제 대화 엔진 시작")

    # 3. BT 이벤트 구독 (BT와 독립)
    self._event_bus.subscribe(Events.BT_CONNECTED, self._on_bt_event_connected)
    self._event_bus.subscribe(Events.BT_DISCONNECTED, self._on_bt_event_disconnected)

    # 4. 대시보드 상태 업데이트
    if bt_started:
        if self._dashboard:
            self._dashboard.update_bt_state("waiting")
        logger.info("RFCOMM 서버 시작: port=%d", self._bt_server.get_port())
        logger.info("서비스 준비 완료 - 블루투스 연결을 기다립니다...")
    else:
        # BT 실패 시 자동 재시도 스케줄링
        self._bt_retry_task = asyncio.create_task(self._bt_retry_loop())
        logger.warning("블루투스 없이 서비스 시작 - 백그라운드 재시도 중...")
```

**Step 2: _try_start_bluetooth() 헬퍼 메서드 추가**

```python
async def _try_start_bluetooth(self) -> bool:
    """BluetoothServer 시작 시도. 성공 여부 반환."""
    try:
        await self._bt_server.start()
        return True
    except BluetoothStartError as e:
        logger.error("블루투스 서버 시작 실패: %s", e)
        for issue in e.issues:
            logger.error("  - %s", issue)
        if self._dashboard:
            self._dashboard.update_bt_state("error", str(e))
        return False
    except Exception as e:
        logger.error("블루투스 서버 시작 중 예기치 않은 오류: %s", e)
        if self._dashboard:
            self._dashboard.update_bt_state("error", str(e))
        return False
```

**Step 3: BT 자동 재시도 루프 추가**

```python
_BT_RETRY_DELAYS = [10, 30, 60, 120, 300]  # 초 단위 재시도 간격 (최대 5분)

async def _bt_retry_loop(self) -> None:
    """BT 서버 시작 실패 시 주기적 재시도"""
    retry_count = 0
    while True:
        delay = self._BT_RETRY_DELAYS[
            min(retry_count, len(self._BT_RETRY_DELAYS) - 1)
        ]
        logger.info(
            "블루투스 재시도 %d회 예정 (%d초 후)",
            retry_count + 1, delay,
        )
        if self._dashboard:
            self._dashboard.update_bt_state(
                "retrying",
                f"{delay}초 후 재시도 (#{retry_count + 1})",
            )

        await asyncio.sleep(delay)

        if await self._try_start_bluetooth():
            logger.info(
                "블루투스 재시도 성공 (시도 %d회)", retry_count + 1
            )
            if self._dashboard:
                self._dashboard.update_bt_state("waiting")
            return

        retry_count += 1
```

**Step 4: __init__에 _bt_retry_task 필드 추가 및 stop()에서 정리**

`__init__`에 추가:
```python
self._bt_retry_task: asyncio.Task | None = None
```

`stop()` 메서드 수정:
```python
async def stop(self) -> None:
    """모든 서비스 중지"""
    # BT 재시도 태스크 취소
    if self._bt_retry_task:
        self._bt_retry_task.cancel()
        try:
            await self._bt_retry_task
        except asyncio.CancelledError:
            pass
        self._bt_retry_task = None

    await self._proactive.stop()
    await self._bt_server.stop()
    self._long_mem.close()
    logger.info("오케스트레이터 종료")
```

**Step 5: import 문에 BluetoothStartError 추가**

```python
from src.bluetooth.server import BluetoothServer, BluetoothStartError
```

---

## Task 3: Dashboard BT 에러/재시도 상태 표시

**목표:** 대시보드에 BT 에러 상태와 재시도 상태를 시각적으로 표시한다.

**Files:**
- Modify: `src/ui/dashboard.py`

**Step 1: _build_header()에 새 BT 상태 아이콘 추가**

기존 `bt_icons` 딕셔너리에 `error`와 `retrying` 상태를 추가:

```python
bt_icons = {
    "waiting": "[blue]◆ 연결 대기[/]",
    "connected": "[green]◆ 연결됨[/]",
    "disconnected": "[red]◆ 연결 끊김[/]",
    "error": "[bold red]◆ BT 오류[/]",
    "retrying": "[yellow]◆ BT 재시도 중[/]",
}
```

**Step 2: BT 에러 상태에서 상세 정보 표시**

`_build_header()` 메서드에서 에러/재시도 상태일 때 `bt_address` 필드에 저장된 에러 상세를 표시하도록 수정:

```python
if self._bt_address:
    if self._bt_state == "connected":
        bt_text += f" ({self._bt_address})"
    elif self._bt_state in ("error", "retrying"):
        # 에러/재시도 시 bt_address에 상세 메시지가 들어옴
        bt_text += f" - {self._bt_address}"
```

---

## Task 4: main.py 안정성 강화

**목표:** 최상위 레벨에서 orchestrator.start() 실패가 프로그램을 크래시시키지 않도록 에러 처리를 추가한다.

**Files:**
- Modify: `main.py`

**Step 1: run() 함수의 orchestrator.start() 에러 처리**

`orchestrator.start()`는 이제 BT 실패 시에도 크래시하지 않지만 (Task 2에서 처리), 다른 예기치 않은 에러에 대한 최상위 방어를 추가:

```python
# 오케스트레이터 생성 및 시작
orchestrator = ConversationOrchestrator(
    config=config,
    event_bus=event_bus,
    app_state=app_state,
    data_dir=DATA_DIR,
    dashboard=dashboard,
)

# 대시보드 시작
await dashboard.start()

try:
    await orchestrator.start()
except Exception as e:
    logger.error("오케스트레이터 시작 실패: %s", e)
    dashboard.add_log(f"시작 오류: {e}", "ERROR")
    # 대시보드는 유지하여 에러 상태를 표시
```

---

## Task 5: 통합 검증 및 기존 코드 정리

**목표:** 전체 변경사항의 일관성을 검증하고, 불필요해진 코드를 정리한다.

**Files:**
- Review: `src/bluetooth/server.py`, `src/core/orchestrator.py`, `src/ui/dashboard.py`, `main.py`

**Step 1: server.py의 _running 플래그 설정 위치 검증**

기존에 `self._running = True`가 소켓 생성 **전**에 설정되어 있었음. Task 1에서 소켓 생성 **후**로 이동했으므로, `stop()` 메서드가 `_running = False` 이전 상태에서 정상 동작하는지 확인.

**Step 2: send() 메서드의 BT 미연결 상태 처리 확인**

BT가 시작되지 않은 상태에서 `orchestrator._on_chat()` 등에서 `bt_server.send()`를 호출하면 `_is_connected = False`이므로 `False` 반환 → 기존 로직 그대로 안전. 추가 수정 불필요.

**Step 3: 선제대화 엔진의 BT 미연결 상태 처리 확인**

`_on_proactive_trigger()`에서 `bt_server.send()` 호출 → `_is_connected = False`이므로 `False` 반환 → 안전. 추가 수정 불필요.

**Step 4: `python3 main.py` 실행 테스트 (RFCOMM 미로드 상태)**

RFCOMM 모듈이 로드되지 않은 현재 상태에서 실행하여:
1. 앱이 크래시하지 않고 시작되는지 확인
2. 대시보드에 BT 에러 상태가 표시되는지 확인
3. 백그라운드 재시도 로그가 출력되는지 확인
4. Ctrl+C로 정상 종료되는지 확인

**Step 5: `sudo modprobe rfcomm` 후 재시작 테스트**

RFCOMM 모듈 로드 후 실행하여:
1. Preflight Check 통과 → RFCOMM 서버 정상 시작 확인
2. 대시보드에 "연결 대기" 상태 표시 확인
