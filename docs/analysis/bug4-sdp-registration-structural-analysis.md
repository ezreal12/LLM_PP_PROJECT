# BUG-4: SDP 서비스 등록 실패 — 구조적 결함 분석

## 1. 문제 요약

Android 앱이 UUID 기반 RFCOMM 연결(`createRfcommSocketToServiceRecord(SPP_UUID)`) 시 SDP(Service Discovery Protocol) 서비스를 찾지 못해 연결이 실패한다. 서버 측에서는 `_advertise_spp()` 메서드로 SDP 서비스를 등록하지만, **PyBluez API 실패 → sdptool 폴백** 경로 모두 실질적으로 동작하지 않을 수 있으며, 더 심각한 문제는 **어떤 경우에도 서버가 "정상 시작"으로 보고**된다는 점이다.

### 핵심 증상
- 서버 로그: `"SDP 서비스 등록 완료 (sdptool)"` — 성공으로 보임
- 실제 상태: SDP 레코드가 등록되지 않아 Android에서 UUID 기반 서비스 검색 실패
- Android 측 오류: `IOException: Service discovery failed` 또는 연결 거부

---

## 2. 코드 추적

### 2.1 `_advertise_spp()` 메서드 분석

**파일**: `emotional-chat/src/bluetooth/server.py:229-249`

```python
def _advertise_spp(self, port: int) -> None:
    """SPP 서비스 SDP 등록 (PyBluez API 우선, 실패 시 sdptool 사용)"""
    try:
        bluetooth.advertise_service(
            self._bt_socket,
            self._device_name,
            service_id=SPP_UUID,
            service_classes=[SPP_UUID, bluetooth.SERIAL_PORT_CLASS],
            profiles=[bluetooth.SERIAL_PORT_PROFILE],
        )
        logger.info("SDP 서비스 등록 완료 (PyBluez API)")
    except bluetooth.btcommon.BluetoothError as e:
        logger.warning("PyBluez advertise_service 실패: %s → sdptool 사용", e)
        result = subprocess.run(
            ["sdptool", "add", f"--channel={port}", "SP"],
            capture_output=True, text=True,
        )
        if result.returncode == 0:
            logger.info("SDP 서비스 등록 완료 (sdptool)")
        else:
            logger.error("sdptool 등록 실패: %s", result.stderr.strip())
```

### 2.2 `start()` 메서드에서 `_advertise_spp()` 호출 지점

**파일**: `emotional-chat/src/bluetooth/server.py:85-124`

```python
async def start(self) -> None:
    # ... preflight_check() ...
    # ... 소켓 생성 ...
    self._running = True
    port = self._bt_socket.getsockname()[1]
    self._advertise_spp(port)          # ← 반환값 없음, 예외 미전파
    self._setup_discoverable()
    self._actual_port = port
    logger.info("RFCOMM 서버 시작: port=%d, name=%s", port, self._device_name)
```

### 2.3 `preflight_check()` 검증 항목

**파일**: `emotional-chat/src/bluetooth/system_check.py:13-70`

현재 검증하는 항목:
1. RFCOMM 커널 모듈 (`/proc/modules`에서 `rfcomm` 확인)
2. BlueZ 데몬 실행 여부 (`systemctl is-active bluetooth`)
3. HCI 어댑터 활성화 여부 (`hciconfig hci0` → `UP RUNNING`)

### 2.4 오케스트레이터의 BT 시작 처리

**파일**: `emotional-chat/src/core/orchestrator.py:192-208`

```python
async def _try_start_bluetooth(self) -> bool:
    try:
        await self._bt_server.start()
        return True
    except BluetoothStartError as e:
        # ... 로깅 ...
        return False
```

**파일**: `emotional-chat/src/core/orchestrator.py:149-172`

```python
async def start(self) -> None:
    bt_started = await self._try_start_bluetooth()
    # ... 다른 서비스 시작 ...
    if bt_started:
        logger.info("RFCOMM 서버 시작: port=%d", self._bt_server.get_port())
        logger.info("서비스 준비 완료 - 블루투스 연결을 기다립니다...")
    else:
        self._bt_retry_task = asyncio.create_task(self._bt_retry_loop())
```

---

## 3. 구조적 결함 목록

### 결함 #1: `_advertise_spp()` 실패가 무시되는 구조 (치명적)

**위치**: `server.py:114`

`_advertise_spp(port)`는 **반환값이 없고**(void), **예외를 전파하지 않는다**. 내부에서 모든 경로(PyBluez 실패, sdptool 실패)를 `try/except`로 삼키고 로그만 남긴다.

- PyBluez 성공 → `logger.info()` → 계속 진행
- PyBluez 실패 + sdptool 성공 → `logger.info()` → 계속 진행
- PyBluez 실패 + sdptool 실패 → `logger.error()` → **그래도 계속 진행**

`start()` 메서드는 `_advertise_spp()` 이후 무조건 `self._running = True` 상태를 유지하고, `"RFCOMM 서버 시작"` 로그를 출력한다. 오케스트레이터는 `BluetoothStartError`만 잡으므로, SDP 등록 실패는 **절대 감지되지 않는다**.

**결과**: SDP가 완전히 실패해도 서버는 "정상 시작"으로 보고된다.

---

### 결함 #2: sdptool 폴백이 실제로 동작하지 않을 수 있음 (치명적)

**위치**: `server.py:242-249`

`sdptool add --channel=N SP` 명령은 **bluetoothd가 `-C` (compat mode)로 실행될 때만** 동작한다. 현대 BlueZ(5.x+)는 기본적으로 SDP 서버를 비활성화한다.

#### sdptool이 실패하는 조건:
1. `bluetoothd`가 `-C` 플래그 없이 실행 중 → sdptool이 SDP 서버에 연결 불가
2. `/var/run/sdp` 소켓이 존재하지 않음
3. sdptool 반환값이 0이지만 실제 SDP 레코드는 등록되지 않은 경우 (일부 환경)

#### 특히 위험한 시나리오:
`sdptool`이 returncode 0을 반환하지만 bluetoothd의 SDP 데이터베이스에 실제로 등록되지 않는 경우가 있다. 이 경우 `"SDP 서비스 등록 완료 (sdptool)"` 로그가 출력되지만, Android에서 서비스 검색은 실패한다.

---

### 결함 #3: bluetoothd compat mode 검증 누락 (중요)

**위치**: `system_check.py:37-52`

`preflight_check()`는 bluetoothd가 **실행 중인지**만 확인한다 (`systemctl is-active`). **어떤 플래그로 실행되는지**는 검증하지 않는다.

누락된 검증:
- `bluetoothd -C` (compat mode) 여부 → sdptool 사용 가능 여부 결정
- `/var/run/sdp` 소켓 존재 여부 → SDP 서버 접근 가능 여부
- `ExecStart` 라인에 `-C --noplugin=sap` 포함 여부

compat mode가 아니면:
- PyBluez `advertise_service()`가 실패 (SDP 서버 미접근)
- sdptool 폴백도 실패 (동일 원인)
- **두 경로 모두 실패하지만 서버는 시작됨**

---

### 결함 #4: SDP 등록 사후 검증 부재 (중요)

**위치**: `server.py:229-249`, `system_check.py` 전체

SDP 등록 후 실제로 서비스가 등록되었는지 확인하는 코드가 **전혀 없다**.

누락된 검증:
- `sdptool browse local` 또는 `sdptool search SP` 로 등록된 서비스 확인
- `busctl`로 BlueZ D-Bus에서 등록된 프로필 확인
- UUID 기반 서비스 검색 시뮬레이션

---

### 결함 #5: PyBluez advertise_service() 실패 원인 미진단 (보통)

**위치**: `server.py:240-241`

PyBluez 실패 시 `BluetoothError`의 에러 메시지만 로깅하고, **근본 원인을 진단하지 않는다**.

PyBluez `advertise_service()`가 실패하는 주요 원인:
1. bluetoothd가 compat mode가 아님 → SDP 서버 미가용
2. D-Bus 권한 문제 (polkit 정책)
3. BlueZ 프로필 등록 API 변경 (5.x에서 SDP 대신 D-Bus Profile API 권장)

에러 메시지만으로는 원인을 구분할 수 없어, 운영자가 문제를 해결하기 어렵다.

---

### 결함 #6: `_running = True` 설정 시점 문제 (보통)

**위치**: `server.py:112`

```python
self._running = True                    # ← 여기서 이미 running
port = self._bt_socket.getsockname()[1]
self._advertise_spp(port)               # ← 이후에 SDP 등록 시도
```

`self._running = True`가 `_advertise_spp()` **이전**에 설정된다. SDP 등록이 실패해도 서버는 이미 "running" 상태이며, `_rfcomm_accept_loop()`가 시작되어 클라이언트 연결을 수락하려 한다. 클라이언트가 SDP 검색으로 찾지 못하므로 연결 자체가 발생하지 않지만, 서버 내부 상태는 "정상 운영 중"이다.

---

### 결함 #7: 오케스트레이터의 BluetoothStartError 조건이 SDP 실패를 포함하지 않음 (치명적)

**위치**: `orchestrator.py:192-208`

`_try_start_bluetooth()`는 `BluetoothStartError`만 잡는다. 이 예외는 다음 두 경우에만 발생한다:

1. `preflight_check()` 실패 (`server.py:94-100`)
2. RFCOMM 소켓 생성 실패 (`server.py:106-110`)

**SDP 등록 실패는 `BluetoothStartError`를 발생시키지 않는다.** 따라서 오케스트레이터는 SDP가 완전히 실패해도 `bt_started = True`를 받고, `"서비스 준비 완료 - 블루투스 연결을 기다립니다..."`를 출력한다. 재시도 루프(`_bt_retry_loop`)도 트리거되지 않는다.

---

## 4. 에러 전파 흐름도

```
서버 시작 흐름:

main.py:run()
  → orchestrator.start()
    → _try_start_bluetooth()
      → bt_server.start()
        → preflight_check()         ✅ 실패 시 BluetoothStartError (감지됨)
        → 소켓 생성               ✅ 실패 시 BluetoothStartError (감지됨)
        → _advertise_spp(port)     ❌ 실패해도 예외 없음 (감지 안됨)
          → PyBluez 실패
            → sdptool 실패
              → logger.error()만 호출
              → 반환값/예외 없음
        → _setup_discoverable()
        → logger.info("RFCOMM 서버 시작")  ← SDP 실패와 무관하게 출력
      ← 정상 반환 (예외 없음)
    ← return True                  ← "BT 시작 성공"으로 판단
  → logger.info("서비스 준비 완료")   ← SDP 미등록 상태에서 출력
```

---

## 5. 영향 범위

### 직접 영향
| 영향 대상 | 설명 |
|-----------|------|
| **Android UUID 기반 연결** | `createRfcommSocketToServiceRecord(SPP_UUID)` 호출 시 SDP 검색 실패 → `IOException` |
| **서버 상태 모니터링** | SDP 실패가 로그에서 `ERROR`로 나오지만, 전체 시작 메시지는 "성공"으로 표시 → 운영자 혼란 |
| **자동 재시도 메커니즘** | SDP 실패 시 재시도 루프가 트리거되지 않아, bluetoothd 재시작 등 자동 복구 불가 |

### 간접 영향
| 영향 대상 | 설명 |
|-----------|------|
| **Android 폴백 연결** | `createRfcommSocket(channel)` 직접 채널 지정으로 우회 가능하나, 채널 번호가 동적이라 안정적이지 않음 |
| **대시보드 표시** | `dashboard.update_bt_state("waiting")` — SDP 미등록이지만 "대기 중"으로 표시 |
| **디버깅 난이도** | SDP 실패 로그가 성공 로그 사이에 묻혀서 문제 원인 파악이 어려움 |

---

## 6. 권장 수정 방향

### 6.1 `_advertise_spp()` 실패를 치명적 오류로 전파 (우선순위: 최고)

```
변경 대상: server.py:229-249

방향:
- _advertise_spp()가 SDP 등록 실패 시 BluetoothStartError를 raise하도록 변경
- 또는 bool을 반환하여 start()에서 처리
- sdptool 폴백 실패 시에도 예외 전파
```

### 6.2 SDP 등록 사후 검증 추가 (우선순위: 최고)

```
변경 대상: server.py:229-249 (또는 별도 함수)

방향:
- SDP 등록 후 `sdptool browse local`로 SPP UUID가 실제 등록되었는지 확인
- 미등록 시 재시도 또는 BluetoothStartError raise
```

### 6.3 bluetoothd compat mode 검증을 preflight_check()에 추가 (우선순위: 높음)

```
변경 대상: system_check.py

방향:
- bluetoothd 프로세스의 커맨드라인에서 -C 플래그 확인
  (예: /proc/<pid>/cmdline 또는 systemctl show bluetooth -p ExecStart)
- compat mode가 아니면 issues에 추가하고 자동 수정 시도
  (bluetoothd.service의 ExecStart에 -C 추가)
- /var/run/sdp 소켓 존재 여부 확인
```

### 6.4 BlueZ D-Bus Profile API로 전환 검토 (우선순위: 중간)

```
방향:
- PyBluez advertise_service() + sdptool 방식 대신
  BlueZ D-Bus Profile1 API 사용 검토
- org.bluez.ProfileManager1.RegisterProfile()로 SPP 프로필 등록
- compat mode 의존성 제거 가능
- Python에서는 dbus-next 또는 pydbus 라이브러리 활용
```

### 6.5 에러 진단 메시지 개선 (우선순위: 낮음)

```
변경 대상: server.py:240-241

방향:
- PyBluez 실패 시 근본 원인을 추정하는 진단 로직 추가
  (compat mode 확인, /var/run/sdp 확인 등)
- 운영자에게 구체적인 해결 가이드 제공
```

---

## 7. 결론

BUG-4의 근본 원인은 **단일 코드 버그가 아닌 구조적 설계 결함**이다:

1. **에러 전파 단절**: `_advertise_spp()` → `start()` → `orchestrator` 경로에서 SDP 실패가 완전히 삼켜진다
2. **전제조건 검증 불완전**: `preflight_check()`가 SDP 동작에 필수적인 compat mode를 검증하지 않는다
3. **성공 보고의 거짓 양성**: SDP 등록이 실패해도 서버가 "정상 시작"으로 보고되어, 운영자와 시스템 모두 문제를 인지하지 못한다

이 세 가지 결함이 결합되어, Android 앱은 서버가 시작되었지만 UUID 기반으로 서비스를 찾을 수 없는 **"유령 서버"** 상태에 놓이게 된다.
