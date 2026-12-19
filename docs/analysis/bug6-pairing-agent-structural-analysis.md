# BUG-6: 페어링 에이전트 등록 실패 — 구조적 결함 분석

**분석일**: 2026-03-09
**대상 파일**: `emotional-chat/src/bluetooth/server.py`
**상태**: 구조적 결함 5건 + 근본 원인 1건 확인

---

## 1. 문제 요약

미페어링 안드로이드 디바이스가 연결 시도 시 `auth failed with status 0x05 (Authentication Failed)` 오류가 발생한다. 이는 NoInputNoOutput 에이전트가 페어링 요청을 수락하지 못했음을 의미한다.

분석 결과 **두 개의 독립적 문제**가 복합적으로 작용한다:

1. **근본 원인**: 블루투스 펌웨어 패치 미적용으로 인한 AA:AA:AA:AA:AA:AA 가짜 MAC 주소 (페어링 불안정 유발)
2. **구조적 결함**: bluetoothctl CLI 파이프 기반 에이전트 관리의 본질적 불안정성 (에이전트 사망 시 감지/복구 불가)

---

## 2. 코드 추적

### 2.1 `_start_pairing_agent()` — server.py:150-193

```
server.py:150  def _start_pairing_agent(self) -> None:
server.py:152      if self._agent_proc is not None:   ← 가드: 이미 실행 중이면 스킵 (재등록 불가)
server.py:153          return
server.py:155      self._agent_proc = subprocess.Popen(
server.py:156          ["bluetoothctl"],               ← CLI 프로세스 시작
server.py:157          stdin=subprocess.PIPE,
server.py:158          stdout=subprocess.PIPE,
server.py:159          stderr=subprocess.STDOUT,       ← stderr→stdout 합침 (에러 구분 불가)
server.py:161      self._agent_registered = threading.Event()
server.py:162      self._agent_log_thread = threading.Thread(
server.py:163          target=self._read_agent_output, daemon=True,
server.py:166      time.sleep(1)                       ← ⚠️ 동기 sleep 1초 (비동기 함수가 아님)
server.py:168      for attempt in range(3):            ← 최대 3회 재시도
server.py:169          self._agent_proc.stdin.write(b"agent off\n")
server.py:170          self._agent_proc.stdin.flush()
server.py:171          time.sleep(0.5)                 ← ⚠️ 하드코딩 0.5초
server.py:174          self._agent_proc.stdin.write(b"agent NoInputNoOutput\n")
server.py:175          self._agent_proc.stdin.flush()
server.py:176          time.sleep(0.5)                 ← ⚠️ 하드코딩 0.5초
server.py:178          self._agent_proc.stdin.write(b"default-agent\n")
server.py:179          self._agent_proc.stdin.flush()
server.py:181          if self._agent_registered.wait(timeout=2.0):  ← 2초 대기
server.py:182              logger.info("페어링 에이전트 등록 성공 (시도 %d)", attempt + 1)
server.py:183              return                      ← 성공 시 리턴 (프로세스는 계속 살아있음)
server.py:190      logger.warning("페어링 에이전트 등록 확인 실패 - 프로세스는 유지")
                                                        ← ⚠️ 등록 실패해도 프로세스 유지
server.py:191  except Exception as e:
server.py:192      logger.error("페어링 에이전트 등록 실패: %s", e)
server.py:193      self._agent_proc = None             ← 예외 시에만 정리
```

### 2.2 `_read_agent_output()` — server.py:195-212

```
server.py:195  def _read_agent_output(self) -> None:
server.py:198      for line in self._agent_proc.stdout:    ← 블로킹 읽기
server.py:199          text = line.decode("utf-8", errors="replace").strip()
server.py:202          clean = re.sub(r'\x1b\[[0-9;]*[a-zA-Z]', '', text).strip()
                                                            ← ANSI 이스케이프 제거
server.py:206          if re.search(r"(agent.*registered|에이전트.*등록)", clean, re.IGNORECASE):
                            ← ⚠️ 정규식이 "Agent registered"와 "Agent unregistered" 둘 다 매칭
server.py:207              self._agent_registered.set()
server.py:209          elif re.search(r"(failed to register|등록.*실패)", clean, re.IGNORECASE):
server.py:210              logger.warning("[bluetoothctl] 에이전트 등록 실패 감지")
                            ← ⚠️ 실패 감지해도 Event를 set하지 않음 → 호출자는 타임아웃까지 대기
server.py:212  except Exception as e:
                            ← ⚠️ stdout EOF (프로세스 사망) 시 루프 종료, 아무 알림 없음
```

### 2.3 `_setup_discoverable()` — server.py:126-148

```
server.py:126  def _setup_discoverable(self) -> None:
server.py:128      adapter = "/org/bluez/hci0"
server.py:131      props = [
server.py:132          ("Alias", "s", self._device_name),
server.py:133          ("Pairable", "b", "true"),
server.py:134          ("DiscoverableTimeout", "u", "0"),
server.py:135          ("Discoverable", "b", "true"),
server.py:136      ]
server.py:137      for prop, typ, val in props:
server.py:138          result = subprocess.run(
server.py:139              ["busctl", "set-property", bus, adapter, iface, prop, typ, val],
server.py:140              capture_output=True, text=True,
server.py:141          )
server.py:142          if result.returncode != 0:
server.py:143              logger.warning(...)   ← ⚠️ 실패해도 warning만, 다음 속성 계속 설정
server.py:145      self._start_pairing_agent()    ← 여기서 에이전트 등록
```

### 2.4 `_stop_pairing_agent()` — server.py:214-227

```
server.py:214  def _stop_pairing_agent(self) -> None:
server.py:216      if self._agent_proc:
server.py:218          self._agent_proc.stdin.write(b"quit\n")
                            ← ⚠️ 프로세스가 이미 죽었으면 BrokenPipeError
server.py:220          self._agent_proc.terminate()
server.py:221          self._agent_proc.wait(timeout=3)
```

---

## 3. 구조적 결함 목록

### 결함 #1: 에이전트 프로세스 생존 모니터링 완전 부재

**위치**: server.py:150-227 (전체 에이전트 관리 코드)

**문제**: bluetoothctl 프로세스(`self._agent_proc`)가 외부 요인으로 종료되더라도 서버는 이를 감지하지 못한다.

- `_read_agent_output`의 daemon 스레드(server.py:163)는 stdout EOF 시 조용히 종료
- `self._agent_proc`은 `None`으로 설정되지 않으므로, `_start_pairing_agent()`의 가드(server.py:152)가 재등록을 영원히 차단
- `_agent_proc.poll()` 같은 프로세스 상태 확인 로직 없음

**실패 시나리오**:
```
T0: 서버 시작, 에이전트 등록 성공
T1: 시스템 리소스 부족 또는 BlueZ 재시작으로 bluetoothctl 프로세스 사망
T2: self._agent_proc은 여전히 죽은 Popen 객체를 가리킴
T3: 미페어링 디바이스가 연결 시도
T4: 에이전트가 없으므로 auth failed (0x05) 발생
T5: 재등록 시도 없음 (self._agent_proc is not None이므로 가드에 걸림)
```

### 결함 #2: `_read_agent_output` 정규식의 오탐 (False Positive)

**위치**: server.py:206

```python
if re.search(r"(agent.*registered|에이전트.*등록)", clean, re.IGNORECASE):
    self._agent_registered.set()
```

**문제**: `"Agent unregistered"` 텍스트도 `agent.*registered` 패턴에 매칭된다.

**실제 로그 증거** (app.log.2026-03-03:21):
```
[bluetoothctl]> Agent unregistered
```

이 로그가 출력될 때 `_agent_registered.set()`이 호출되어, "agent off" 명령으로 에이전트를 해제한 순간에도 "등록 성공"으로 오인할 수 있다. 현재 코드에서는 `_agent_registered.clear()` (server.py:173)가 "agent off" 후에 호출되므로 타이밍에 따라 경합 조건이 발생한다:

```
Thread 1 (main):               Thread 2 (_read_agent_output):
  stdin.write("agent off")
  time.sleep(0.5)
  _agent_registered.clear()    ← 여기서 clear 하지만...
                                  "Agent unregistered" 읽음
                                  → _agent_registered.set()  ← 오탐!
  stdin.write("agent NoInputNoOutput")
  _agent_registered.wait()     ← 이미 set 상태이므로 즉시 통과
                                  → 실제로는 NoInputNoOutput이 아직 등록 안 됨
```

### 결함 #3: 하드코딩된 sleep 타이밍의 경합 조건

**위치**: server.py:166, 171, 176, 188

| 위치 | sleep 값 | 목적 | 문제 |
|------|---------|------|------|
| :166 | 1.0초 | bluetoothctl 초기화 대기 | 시스템 부하에 따라 불충분할 수 있음 |
| :171 | 0.5초 | "agent off" 응답 대기 | 응답이 느리면 다음 명령과 충돌 |
| :176 | 0.5초 | "agent NoInputNoOutput" 응답 대기 | 응답 확인 없이 다음 명령 전송 |
| :188 | 1.0초 | 재시도 간 대기 | 고정 간격, exponential backoff 없음 |

**문제**: bluetoothctl의 응답 속도는 BlueZ 데몬 부하, D-Bus 통신 지연, 시스템 메모리 상태에 따라 가변적이다. 고정 sleep으로는 명령-응답 동기화를 보장할 수 없다.

**로그 증거**: 초기화 시 "Waiting to connect to bluetoothd..." 메시지가 출력됨 (app.log.2026-03-03:18). 이는 bluetoothctl 자체가 BlueZ 데몬에 연결하는 데 시간이 걸릴 수 있음을 보여준다. 1초 sleep이 항상 충분하다는 보장이 없다.

### 결함 #4: 등록 실패 시 복구 전략 부재

**위치**: server.py:190

```python
logger.warning("페어링 에이전트 등록 확인 실패 - 프로세스는 유지")
```

3회 재시도 후에도 등록을 확인하지 못하면:
- 경고 로그만 남김
- bluetoothctl 프로세스는 계속 실행 유지 (좀비 상태)
- 에이전트가 실제로 등록됐는지 미등록인지 알 수 없는 상태
- 이후 재등록 시도 불가 (`self._agent_proc is not None` 가드)
- 서버 재시작 외에는 복구 방법 없음

### 결함 #5: bluetoothctl CLI 파싱 기반 접근의 본질적 불안정성

**위치**: server.py:155-212 (전체 에이전트 관리)

bluetoothctl은 **대화형 사용자 인터페이스**이지, 프로그래밍 API가 아니다:

| 불안정 요소 | 설명 | 코드 위치 |
|------------|------|---------|
| **ANSI 이스케이프 코드** | 터미널 색상 코드가 출력에 섞임 | server.py:202에서 제거 시도 |
| **로케일 의존성** | 한국어/영어 메시지가 섞여 나옴 | server.py:206 정규식 다국어 대응 |
| **프롬프트 접두사** | `[bluetoothctl]>`, `[디바이스명]>` 등 가변 접두사 | 로그에서 확인됨 |
| **BlueZ 버전 의존** | 출력 형식이 BlueZ 버전마다 다를 수 있음 | 정규식 하드코딩 |
| **비동기 이벤트 혼입** | 외부 디바이스 이벤트가 명령 응답 사이에 끼어듦 | `[CHG] Controller ...` 등 |
| **stdin/stdout 파이프 버퍼링** | 파이프 버퍼가 가득 차면 bluetoothctl이 블록될 수 있음 | server.py:157-159 |

**올바른 대안**: D-Bus API를 직접 사용하면 위 모든 문제가 해결된다:

```python
# D-Bus 직접 호출 예시 (현재 구현에는 없음)
import dbus
bus = dbus.SystemBus()
agent_manager = dbus.Interface(
    bus.get_object("org.bluez", "/org/bluez"),
    "org.bluez.AgentManager1"
)
agent_manager.RegisterAgent("/my/agent", "NoInputNoOutput")
agent_manager.RequestDefaultAgent("/my/agent")
```

---

## 4. 근본 원인: AA:AA:AA:AA:AA:AA 가짜 MAC 주소

### 4.1 발견

시스템 조사 결과 HCI 어댑터의 BD Address가 `AA:AA:AA:AA:AA:AA`이다:

```
$ hciconfig hci0
hci0:   Type: Primary  Bus: UART
        BD Address: AA:AA:AA:AA:AA:AA  ACL MTU: 1021:8  SCO MTU: 64:1
```

### 4.2 원인

dmesg에서 명확한 증거가 발견됨:

```
[25.029066] Bluetooth: hci0: BCM: firmware Patch file not found, tried:
[25.030545] Bluetooth: hci0: BCM: 'brcm/BCM4345C0.raspberrypi,4-model-b.hcd'
[25.031948] Bluetooth: hci0: BCM: 'brcm/BCM4345C0.hcd'
```

Raspberry Pi 4의 BCM4345C0 블루투스 칩은 부팅 시 펌웨어 패치(`.hcd` 파일)를 로드하여 고유 MAC 주소를 설정해야 한다. 이 파일이 존재하지 않으면:

- 칩이 기본 MAC 주소 `AA:AA:AA:AA:AA:AA`를 사용
- 이 주소는 유효하지 않은 OUI(Organizationally Unique Identifier)
- 일부 안드로이드 디바이스는 이 주소를 가진 기기와의 페어링을 거부하거나 불안정하게 처리

### 4.3 파일 확인

```
/lib/firmware/brcm/BCM4345C0.hcd                           → 없음
/lib/firmware/brcm/BCM4345C0.raspberrypi,4-model-b.hcd     → 없음
```

### 4.4 페어링에 미치는 영향

AA:AA:AA:AA:AA:AA 주소는:
- **페어링 키 저장 불안정**: 안드로이드가 이 주소로 페어링 키를 저장하지만, 동일 주소를 사용하는 다른 기기와 충돌 가능
- **SMP(Security Manager Protocol) 실패 유발**: 일부 구현에서 올-A 주소를 유효하지 않은 것으로 처리
- **재연결 시 페어링 키 불일치**: 한번 페어링된 후 RPi를 재부팅하면 기존 페어링 키가 무효화될 수 있음
- **bluetoothctl 출력 오해**: 로그에서 `[CHG] Controller AA:AA:AA:AA:AA:AA`가 나오면 가짜 주소 문제를 직접 확인 가능

---

## 5. 영향 범위

### 5.1 직접 영향

| 시나리오 | 영향 | 심각도 |
|---------|------|-------|
| 첫 페어링 시도 (미페어링 기기) | auth failed 0x05 발생 가능 | **높음** |
| 에이전트 프로세스 사망 후 재연결 | 모든 페어링 시도 실패 | **치명적** |
| 서버 장시간 운영 (수시간~수일) | bluetoothctl 프로세스 점진적 불안정 | **중간** |
| BlueZ 데몬 재시작 | 에이전트 등록 무효화, 감지 불가 | **높음** |

### 5.2 간접 영향

| 영역 | 영향 |
|------|------|
| RFCOMM 연결 | 페어링 실패하면 RFCOMM 연결 자체가 불가능 |
| 전체 서비스 | BT 연결 없으면 채팅, 설정, Wi-Fi 제어 모두 불가 |
| 사용자 경험 | 재연결 시 서버 재시작이 필요할 수 있음 |
| 디버깅 난이도 | AA:AA:AA:AA:AA:AA 주소로 인한 오류는 에이전트 문제와 구분하기 어려움 |

---

## 6. 권장 수정 방향

### 6.1 즉시 조치 (긴급)

**블루투스 펌웨어 패치 파일 설치**:
```bash
# DietPi / Raspberry Pi OS에서 펌웨어 패치 설치
sudo apt-get install bluez-firmware
# 또는 수동 복사
sudo wget -O /lib/firmware/brcm/BCM4345C0.hcd \
    https://github.com/RPi-Distro/bluez-firmware/raw/master/broadcom/BCM4345C0.hcd
sudo reboot
```

이 조치만으로 AA:AA:AA:AA:AA:AA 문제가 해결되며, 페어링 안정성이 크게 향상된다.

### 6.2 단기 개선 (에이전트 안정성)

1. **에이전트 프로세스 생존 모니터링 추가**
   - 주기적으로 `self._agent_proc.poll()`을 호출하여 프로세스 사망 감지
   - 사망 시 `self._agent_proc = None` 설정 후 재등록 시도

2. **정규식 오탐 수정**
   ```python
   # 변경 전 (server.py:206)
   if re.search(r"(agent.*registered|에이전트.*등록)", clean, re.IGNORECASE):

   # 변경 후 — "unregistered" 제외
   if re.search(r"(agent\s+registered|에이전트.*등록)", clean, re.IGNORECASE) \
      and not re.search(r"unregistered", clean, re.IGNORECASE):
   ```

3. **등록 실패 시 프로세스 정리 및 재시도**
   ```python
   # server.py:190 이후
   # 등록 확인 실패 시 좀비 프로세스 정리
   self._stop_pairing_agent()
   self._agent_proc = None  # 재등록 가능하도록 초기화
   ```

### 6.3 중기 개선 (구조 리팩토링)

**D-Bus API 직접 사용으로 전환**:

bluetoothctl CLI 파싱을 완전히 제거하고, `dbus-next` (asyncio 호환) 또는 `pydbus` 라이브러리로 BlueZ D-Bus API에 직접 접근한다:

- `org.bluez.AgentManager1.RegisterAgent()` — 에이전트 등록
- `org.bluez.AgentManager1.RequestDefaultAgent()` — 기본 에이전트 설정
- `org.bluez.Agent1` 인터페이스 구현 — 페어링 요청 자동 수락

**장점**:
- ANSI 코드, 로케일, 프롬프트 파싱 문제 완전 제거
- 동기적 확인 가능 (메서드 호출 성공/실패로 판단)
- 프로세스 관리 불필요 (D-Bus 객체이므로)
- 에이전트 사망 = D-Bus 연결 해제로 즉시 감지 가능
- 비동기 이벤트를 시그널로 정확하게 처리 가능

### 6.4 장기 개선

- `system_check.py`의 `preflight_check()`에 BD Address 검증 추가 (AA:AA:AA:AA:AA:AA 감지 시 경고)
- 에이전트 상태를 앱 대시보드에 표시
- 에이전트 재등록 API를 외부에서 호출 가능하도록 노출

---

## 7. 참고: 현재 로그에서 확인된 에이전트 등록 패턴

모든 서버 시작 세션에서 동일한 패턴이 반복됨 (app.log.2026-03-03, app.log.2026-03-04):

```
1. "Waiting to connect to bluetoothd...[bluetoothctl]> Agent registered"
   → bluetoothctl 시작 시 이전에 등록된 에이전트 표시 (또는 기본 에이전트)
2. "agent off" → "Agent unregistered"
   → 기존 에이전트 해제
3. "[CHG] Controller AA:AA:AA:AA:AA:AA Pairable: no"
   → 에이전트 해제에 따른 Pairable 속성 변경
4. "agent NoInputNoOutput" → "Agent registered"
   → 새 에이전트 등록
5. "[CHG] Controller AA:AA:AA:AA:AA:AA Pairable: yes"
   → 새 에이전트 등록에 따른 Pairable 속성 변경
6. "default-agent" → "Default agent request successful"
   → 기본 에이전트로 설정 완료
```

이 시퀀스는 성공적이지만, 이후 에이전트 프로세스가 사망하면 재등록이 불가능한 것이 핵심 문제이다.
