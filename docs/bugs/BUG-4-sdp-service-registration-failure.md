# BUG-4: SDP 서비스 등록 실패로 Android RFCOMM 연결 불가

**담당**: emotional-chat 서버 개발자
**심각도**: P0 (치명적)
**상태**: 미해결
**발견일**: 2026-03-09
**관련 파일**:
- `emotional-chat/src/bluetooth/server.py` (라인 229-249)
- `emotional-chat/src/bluetooth/system_check.py` (전체)

---

## 1. 증상

Android 앱에서 EmotionalChat 서버로 RFCOMM 연결 시, SDP(Service Discovery Protocol) 기반 연결이 **모두 실패**합니다.

```
# Android 로그 (1단계 Secure RFCOMM - UUID 기반 SDP 조회)
21:53:15.024  Secure RFCOMM 소켓 생성 완료 (UUID=00001101-0000-1000-8000-00805f9b34fb)
21:53:15.024  Secure RFCOMM 소켓 연결 시도 (블로킹)...
21:53:21.515  Secure RFCOMM 연결 실패: IOException: read failed, socket might closed or timeout, read ret: -1
              ↑ 6.49초 타임아웃

# Android 로그 (2단계 Insecure RFCOMM - UUID 기반 SDP 조회)
21:53:21.515  Insecure RFCOMM 소켓 생성 완료 (UUID=00001101-0000-1000-8000-00805f9b34fb)
21:53:21.515  Insecure RFCOMM 소켓 연결 시도 (블로킹)...
21:53:26.952  Insecure RFCOMM 연결 실패: IOException: read failed, socket might closed or timeout, read ret: -1
              ↑ 5.44초 타임아웃
```

**두 번째 연결 시도에서 결정적 증거:**

```
# 두 번째 시도 - Insecure RFCOMM
21:53:41.289  Insecure RFCOMM 소켓 연결 시도 (블로킹)...
21:53:41.513  Insecure RFCOMM 연결 실패
              ↑ 0.22초 만에 실패 (캐시된 SDP 실패 결과 재사용)
```

첫 시도에서 5.44초 걸린 Insecure 연결이, 두 번째 시도에서는 **0.22초**만에 실패합니다. 이는 Android Bluetooth 스택이 **SDP 조회 실패 결과를 캐시**하여 즉시 실패를 반환한 것입니다. SDP 서비스가 정상 등록되어 있다면 이런 현상이 발생하지 않습니다.

---

## 2. 근본 원인

### 2.1 PyBluez `advertise_service()`와 BlueZ 5 호환성 문제

서버의 `_advertise_spp()` 메서드 (`server.py:229-249`):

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

**문제**: PyBluez의 `bluetooth.advertise_service()`는 내부적으로 BlueZ의 **SDP 서버 (sdpd)**를 사용합니다. BlueZ 5에서 이 SDP 서버는 기본적으로 비활성화되어 있으며, `bluetoothd`를 `-C` (compatibility) 플래그로 실행해야만 활성화됩니다.

### 2.2 `bluetoothd -C` 없이 발생하는 실패 체인

```
bluetoothd 실행 (compat mode 없음)
    ↓
bluetooth.advertise_service() 호출
    ↓
내부적으로 sdpd에 SDP 레코드 등록 시도
    ↓
sdpd가 없음 → BluetoothError 발생
    ↓
sdptool 폴백 시도
    ↓
sdptool도 sdpd에 의존 → 실패
    ↓
★ SDP 서비스가 등록되지 않음 ★
    ↓
서버는 "RFCOMM 서버 시작: port=2" 로그 출력 (정상으로 보임)
    ↓
하지만 SDP에 서비스가 없으므로 Android가 채널을 찾을 수 없음
    ↓
Android의 createRfcommSocketToServiceRecord(SPP_UUID) → 연결 실패
```

### 2.3 `system_check.py`에서 compat mode를 검증하지 않음

현재 `preflight_check()` (`system_check.py:13-70`)이 검증하는 항목:
1. RFCOMM 커널 모듈 로드 여부
2. BlueZ 데몬(bluetoothd) 실행 여부
3. HCI 어댑터 활성 여부

**누락된 검증**:
- `bluetoothd`가 `-C` (compat) 플래그로 실행되는지 확인하지 않음
- SDP 서비스가 실제로 등록되었는지 사후 검증하지 않음

---

## 3. 영향 범위

- Android 앱의 **UUID 기반 RFCOMM 연결이 완전히 불가능**
- `createRfcommSocketToServiceRecord()` (Secure)와 `createInsecureRfcommSocketToServiceRecord()` (Insecure) 모두 실패
- 서버는 정상적으로 `accept()` 대기 중이지만, **SDP가 없어 Android가 올바른 채널을 찾을 수 없음**
- 서버 로그에는 에러가 표시될 수 있지만, 서버 자체는 "정상 시작"으로 보고하여 **문제 인지가 어려움**

---

## 4. 수정 방안

### 4.1 `system_check.py`에 bluetoothd compat mode 검증 추가

```python
def check_bluetoothd_compat_mode() -> bool:
    """bluetoothd가 -C (compat) 플래그로 실행 중인지 확인"""
    try:
        result = subprocess.run(
            ["ps", "-eo", "args"],
            capture_output=True, text=True, timeout=5,
        )
        for line in result.stdout.splitlines():
            if "bluetoothd" in line and "-C" in line:
                return True
            # --compat 플래그도 동일 기능
            if "bluetoothd" in line and "--compat" in line:
                return True
        return False
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


def enable_compat_mode() -> bool:
    """bluetoothd를 compat mode로 재시작 (systemd override)"""
    try:
        # systemd override 디렉토리 생성
        subprocess.run(
            ["mkdir", "-p", "/etc/systemd/system/bluetooth.service.d"],
            capture_output=True, timeout=5,
        )
        # override 파일 작성
        override_content = (
            "[Service]\n"
            "ExecStart=\n"
            "ExecStart=/usr/libexec/bluetooth/bluetoothd -C\n"
        )
        with open("/etc/systemd/system/bluetooth.service.d/compat.conf", "w") as f:
            f.write(override_content)
        # 데몬 리로드 및 재시작
        subprocess.run(["systemctl", "daemon-reload"], capture_output=True, timeout=10)
        subprocess.run(["systemctl", "restart", "bluetooth"], capture_output=True, timeout=10)
        time.sleep(2)
        return check_bluetoothd_compat_mode()
    except Exception:
        return False
```

`preflight_check()`에 4번째 검증 항목으로 추가:

```python
# 4. bluetoothd compat mode 확인 (SDP 서비스 등록에 필수)
if not check_bluetoothd_compat_mode():
    if enable_compat_mode():
        if check_bluetoothd_compat_mode():
            logger.info("bluetoothd compat mode 활성화 성공")
        else:
            issues.append(
                "bluetoothd가 compat mode(-C)로 실행되지 않습니다. "
                "SDP 서비스 등록이 불가능합니다. "
                "/etc/systemd/system/bluetooth.service.d/compat.conf 파일을 "
                "생성하거나, bluetoothd -C로 직접 실행하세요."
            )
    else:
        issues.append(
            "bluetoothd compat mode 활성화 실패. "
            "수동으로 설정하세요: "
            "ExecStart=/usr/libexec/bluetooth/bluetoothd -C"
        )
```

### 4.2 `_advertise_spp()`에 SDP 등록 사후 검증 추가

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

    # ★ 사후 검증: SDP에 실제 등록되었는지 확인
    if not self._verify_sdp_registration(port):
        logger.error(
            "SDP 서비스 등록 사후 검증 실패! "
            "bluetoothd가 -C(compat) 모드로 실행 중인지 확인하세요. "
            "Android 클라이언트의 UUID 기반 연결이 작동하지 않을 수 있습니다."
        )


def _verify_sdp_registration(self, expected_channel: int) -> bool:
    """sdptool browse local로 SPP 서비스가 실제 등록되었는지 확인"""
    try:
        result = subprocess.run(
            ["sdptool", "browse", "local"],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode != 0:
            logger.warning("sdptool browse 실행 실패: %s", result.stderr.strip())
            return False

        # SPP UUID가 등록되어 있는지 확인
        output = result.stdout
        if SPP_UUID.upper() in output.upper() or "Serial Port" in output:
            logger.info("SDP 사후 검증 성공: SPP 서비스 확인됨")
            return True
        else:
            logger.warning("SDP 사후 검증: SPP 서비스를 찾을 수 없음")
            return False
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        logger.warning("SDP 사후 검증 실행 오류: %s", e)
        return False
```

---

## 5. 검증 방법

수정 후 서버 측에서 아래 명령어로 SDP 등록 상태를 확인합니다:

```bash
# 1. bluetoothd compat mode 확인
ps aux | grep bluetoothd
# 출력에 -C 또는 --compat 플래그가 있어야 함

# 2. SDP 서비스 등록 확인
sdptool browse local | grep -A 5 "Serial Port"
# SPP UUID (00001101-0000-1000-8000-00805f9b34fb)와 채널 번호가 표시되어야 함

# 3. 서버 시작 후 로그 확인
# "SDP 서비스 등록 완료" 로그가 있어야 하고
# "SDP 사후 검증 성공" 로그가 있어야 함
# "SDP 사후 검증 실패" 로그가 있다면 compat mode 설정 필요
```

---

## 6. 참고: Android 측 연결 흐름

Android의 `createRfcommSocketToServiceRecord(UUID)` 내부 동작:

```
1. SDP 조회: 원격 디바이스에 SPP_UUID 서비스가 있는지 쿼리
2. 채널 확인: SDP 응답에서 RFCOMM 채널 번호 추출
3. 소켓 생성: 해당 채널로 RFCOMM 소켓 생성
4. connect(): L2CAP → RFCOMM 연결 수립
```

SDP 서비스가 등록되어 있지 않으면, 1단계에서 이미 실패하여 연결이 불가능합니다.
