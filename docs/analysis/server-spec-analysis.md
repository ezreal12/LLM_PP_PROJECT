# 서버 코드 및 스펙 문서 분석

> **작성일**: 2026-03-09
> **분석 대상**: emotional-chat 서버 + MASTER-PLAN + Android 구현 현황

---

## 서버 코드 분석

### 1. 서버 구조 개요

```
emotional-chat/
├── main.py                        # 비동기 진입점, 오케스트레이터 시작
└── src/
    ├── bluetooth/
    │   ├── server.py              # RFCOMM 서버 (완전 구현)
    │   ├── protocol.py            # JSON 메시지 프로토콜 (Wi-Fi 신규 타입 미구현)
    │   ├── handler.py             # 수신 메시지 라우팅 (wifi_config만 처리)
    │   └── system_check.py        # BT 시스템 전제조건 검증
    ├── core/
    │   └── orchestrator.py        # 통합 오케스트레이터 (Wi-Fi 설정저장만 구현)
    └── wifi/                      # ← 존재하지 않음 (신규 생성 필요)
```

**핵심 결론**: Wi-Fi 전용 모듈(`src/wifi/`)이 존재하지 않는다. MASTER-PLAN이 정의한 Wi-Fi 기능 전체(스캔, 연결, 실시간 피드백, 연결 직후 device_info 전송)가 서버에 미구현 상태다.

---

### 2. 발견된 Mock/Dummy 데이터

#### 2.1 서버 측 Mock/Dummy 없음 (실제 문제는 미구현)

서버 코드에는 의도적인 mock/dummy 데이터 전송이 없다. 대신 다음과 같은 **불완전 구현**이 존재한다.

**`orchestrator.py` line 367-374 — `_on_wifi_config()`**

```python
async def _on_wifi_config(self, ssid: str, password: str) -> None:
    """Wi-Fi 설정"""
    self._config.update_setting("network", "wifi_ssid", ssid)
    self._config.update_setting("network", "wifi_password", password)
    await self._bt_server.send(
        MessageProtocol.make_setting_ack("wifi_config", True)
    )
    logger.info("Wi-Fi 설정 저장: %s", ssid)
```

- 실제 Wi-Fi 연결 없이 무조건 `success: True` 응답
- 설정 파일(settings.json)에 SSID/Password 저장만 함
- 실제 nmcli, wpa_supplicant 호출이 전혀 없음
- 이것이 mock과 동일한 효과: 연결 성공을 거짓으로 알린다

#### 2.2 Android 테스트 코드의 정당한 Mock (테스트 목적)

`MockBluetoothRepository.kt`에는 테스트 전용 시뮬레이션 헬퍼들이 존재한다. 이는 개발 단계에서 서버 없이 독립 개발을 위한 정당한 mock이다:

- `simulateWifiDeviceInfo()` — 연결된 Wi-Fi 상태 시뮬레이션
- `simulateWifiDeviceInfoDisconnected()` — 미연결 상태 시뮬레이션
- `simulateWifiScanResultDefault()` — 3개 네트워크 스캔 결과 시뮬레이션
- `simulateWifiConnectSuccess()` — 전체 연결 성공 플로우 시뮬레이션
- `simulateWifiConnectFailure()` — 연결 실패 플로우 시뮬레이션
- `getPairedDevices()` — 하드코딩된 더미 디바이스 반환: `BluetoothDeviceInfo("EmotionalChat", "AA:BB:CC:DD:EE:FF")`

이 mock 데이터들은 테스트용으로 정당하나, **프로덕션 환경에서는 실제 서버 응답으로 대체되어야 한다**.

---

### 3. 서버 Wi-Fi 기능 구현 현황

| 기능 | 구현 여부 | 위치 | 비고 |
|------|---------|------|------|
| RFCOMM 서버 시작/종료 | 완전 구현 | `server.py` | |
| BT 클라이언트 연결 수락 | 완전 구현 | `server.py` | |
| BT 메시지 수신/파싱 | 완전 구현 | `server.py`, `protocol.py` | |
| BT 메시지 전송 | 완전 구현 | `server.py` | |
| BT Heartbeat (ping/pong) | 완전 구현 | `server.py` | |
| 연결 직후 `status` 자동 전송 | 완전 구현 | `server.py` line 369-373 | |
| Wi-Fi SSID/Password 저장 | 부분 구현 | `orchestrator.py` | 저장만, 연결 없음 |
| `wifi_device_info` 자동 전송 | **미구현** | — | MASTER-PLAN R1 |
| Wi-Fi 스캔 (`wifi_scan_request` 처리) | **미구현** | — | MASTER-PLAN R2 |
| Wi-Fi 연결 (`wifi_connect_request` 처리) | **미구현** | — | MASTER-PLAN R3 |
| 연결 중 실시간 피드백 (`wifi_status`) | **미구현** | — | MASTER-PLAN R4 |
| 연결 완료/실패 결과 전송 | **미구현** | — | MASTER-PLAN R5 |

#### 3.1 블루투스 어댑터 설정 (하드코딩 여부)

`server.py`의 어댑터 경로:
```python
adapter = "/org/bluez/hci0"  # line 126 - hci0 하드코딩
```

`/org/bluez/hci0`이 하드코딩되어 있다. 환경에 따라 `hci1` 등 다른 인덱스를 쓸 수 있으나, RPi 4에서 표준 설정이므로 실질적 문제는 낮다.

MAC 주소 자체는 하드코딩되어 있지 않다. 디바이스 이름(`device_name`)은 `settings.json`의 `bluetooth.device_name` 설정값을 사용한다.

---

### 4. 현재 서버 프로토콜 (구현된 것)

#### Android → RPi (수신)

| type | 처리 |
|------|------|
| `chat` | LLM 호출 → `chat_response` 응답 |
| `setting` | 설정 저장 → `setting_ack` 응답 |
| `settings_request` | 설정 전체 → `settings_response` 응답 |
| `status_request` | 현재 상태 → `status` 응답 |
| `mic_control` | 마이크 상태 변경 |
| `wifi_config` | SSID/PW 저장 → `setting_ack(True)` 응답 (연결 안 함) |
| `pong` | heartbeat 카운터 리셋 |

#### RPi → Android (송신)

| type | 전송 시점 |
|------|---------|
| `status` | 연결 직후 자동 전송, `status_request` 수신 시 |
| `chat_response` | `chat` 메시지 처리 완료 후 |
| `setting_ack` | `setting`, `wifi_config` 수신 후 |
| `settings_response` | `settings_request` 수신 후 |
| `error` | LLM 처리 실패 시 |
| `ping` | 30초마다 heartbeat |

---

## 스펙 문서 분석

### 5. 디바이스 연결 플로우 (스펙 정의)

#### 5.1 "디바이스 연결" 화면의 동작 방식

**스펙 및 현재 구현 모두 일치**: 페어링된 기기만 표시한다 (BT 스캔 X).

`DeviceSelectionScreen.kt`의 동작:
```
1. btRepo.getPairedDevices()를 호출
2. adapter.bondedDevices (OS에서 이미 페어링된 기기 목록) 반환
3. LazyColumn에 페어링된 기기 카드 표시
4. 사용자가 카드 탭 → RFCOMM 연결 시도
```

**결론**: 스펙은 BT 스캔(discover)이 아닌 `bondedDevices` 기반이다. 이미 OS 설정에서 페어링을 완료한 디바이스만 목록에 표시되고, 탭하면 RFCOMM 연결을 시도한다.

#### 5.2 올바른 연결 플로우 (스펙 정의)

```
[사전 조건] OS 블루투스 설정에서 EmotionalChat 기기와 페어링 완료

1. 앱 시작 → DeviceSelectionScreen 표시
2. bondedDevices에서 EmotionalChat 기기 찾아 목록에 표시
3. 사용자가 기기 카드 탭 → btRepo.connect(address)
4. RFCOMM 소켓 연결 (device.createRfcommSocketToServiceRecord(SPP_UUID))
5. 연결 성공 → ChatScreen으로 이동
6. 서버가 status 자동 전송 (연결 직후)
7. [MASTER-PLAN 신규] 서버가 wifi_device_info 자동 전송
8. 앱이 status_request + settings_request 전송 (초기화)
```

---

### 6. Wi-Fi 기능 서버-클라이언트 프로토콜 (스펙 계약)

MASTER-PLAN에서 정의한 전체 통신 흐름:

```
Android 앱                              RPi 서버
    |                                       |
    | ←── RFCOMM 연결 수립 ──────────────   |
    | ←── status (기존, 자동 전송) ──────   |  ① 기존 동작 유지
    | ←── wifi_device_info (신규, 자동) ─   |  ② 연결 직후 Wi-Fi 정보 자동 전송 (미구현)
    |                                       |
    | ─── wifi_scan_request ─────────────→  |  ③ 스캔 버튼 클릭 (미구현)
    | ←── wifi_scan_result ──────────────   |  ④ 스캔 결과 전송 (미구현)
    |                                       |
    | ─── wifi_connect_request ──────────→  |  ⑤ Wi-Fi 선택 + 연결 버튼 (미구현)
    | ←── wifi_connect_ack ──────────────   |  ⑥ 즉시 수락 확인 (미구현)
    |                                       |
    | ←── wifi_status (connecting) ──────   |  ⑦ 실시간 진행 상황 (미구현)
    | ←── wifi_status (authenticating) ─   |
    | ←── wifi_status (obtaining_ip) ────   |
    | ←── wifi_status (testing_internet)    |  ⑧ 인터넷 테스트 (미구현)
    |                                       |
    | ←── wifi_status (connected) ───────   |  ⑨ 최종 결과 (미구현)
    |  또는                                 |
    | ←── wifi_status (failed) ──────────   |  ⑨' 최종 결과 (미구현)
```

---

### 7. Android 구현 현황

#### 7.1 Android 구현 완료된 것

| 파일 | 구현 내용 |
|------|---------|
| `BtMessage.kt` | Wi-Fi 신규 OutgoingMessage 2개 (`WifiScanRequest`, `WifiConnectRequest`) + IncomingMessage 4개 (`WifiDeviceInfo`, `WifiScanResult`, `WifiConnectAck`, `WifiStatus`) + `fromJson()` 역직렬화 |
| `IBluetoothRepository.kt` | Wi-Fi Flow 4개 + 메서드 2개 인터페이스 정의 |
| `BluetoothRepository.kt` | Wi-Fi Flow 선언 + `processIncomingMessage()` Wi-Fi 분기 + `sendWifiScanRequest()`, `sendWifiConnectRequest()` 구현 |
| `MockBluetoothRepository.kt` | Wi-Fi 인터페이스 구현 + simulate* 헬퍼 9개 |
| `SettingsViewModel.kt` | Wi-Fi 상태 4개(`wifiDeviceInfo`, `wifiNetworks`, `isScanning`, `wifiConnectPhase`) + collect 코루틴 5개 + 공개 함수 3개(`requestWifiScan`, `connectToWifi`, `resetWifiConnectPhase`) + `WifiConnectPhase` sealed class |
| `WifiComponents.kt` | Wi-Fi UI Composable 컴포넌트 6개 (493줄) |
| `SettingsScreen.kt` | Wi-Fi 파라미터 추가 + 네트워크 섹션에 WifiStatusCard, WifiScanButton, WifiNetworkList, WifiConnectProgress 표시 |

**결론**: Android 측은 MASTER-PLAN A1, A2, A3 팀 작업이 모두 완료된 상태다.

#### 7.2 Android에서 미완성 상태

- `WifiDeviceInfo`에 `signalBars` 필드가 없다. MASTER-PLAN에는 `signal_bars` 필드가 있으나 `IncomingMessage.WifiDeviceInfo`에 누락됨.

---

## 현재 구현과 스펙의 차이점

### 차이점 요약표

| 항목 | 스펙 (MASTER-PLAN) | Android 구현 | 서버 구현 |
|------|------------------|-------------|---------|
| BT 연결 직후 `wifi_device_info` 자동 전송 | 필수 (R1) | 수신 처리 완료 | **미구현** |
| `wifi_scan_request` 처리 | 필수 (R2) | 발신 구현 완료 | **미구현** |
| `wifi_scan_result` 응답 | 필수 (R2) | 수신 처리 완료 | **미구현** |
| `wifi_connect_request` 처리 | 필수 (R3) | 발신 구현 완료 | **미구현** |
| `wifi_connect_ack` 응답 | 필수 (R3) | 수신 처리 완료 | **미구현** |
| 연결 중 `wifi_status` 스트리밍 | 필수 (R4) | 수신 처리 완료 | **미구현** |
| 최종 `wifi_status(connected/failed)` | 필수 (R5) | 수신 처리 완료 | **미구현** |
| 기존 `wifi_config` 메시지 유지 | 하위 호환 필요 | 유지됨 | 유지됨 |
| `src/wifi/manager.py` | S1 팀 담당 | 해당 없음 | **미구현** |
| `protocol.py` 신규 타입 추가 | S2 팀 담당 | 완료 | **미구현** |
| `handler.py` 신규 핸들러 추가 | S2 팀 담당 | 완료 | **미구현** |
| `orchestrator.py` 통합 | S3 팀 담당 | 완료 | **미구현** |
| `WifiDeviceInfo.signalBars` 필드 | 있어야 함 | **누락** | 해당 없음 |

---

## 결론 및 필요한 수정사항

### 서버 측 필수 작업 (전부 미구현)

#### [S1] 신규 파일 생성: `src/wifi/manager.py`

WifiManager 클래스 구현:
- `async def get_device_info() -> dict` — `nmcli`, `ip addr` 등으로 현재 Wi-Fi 상태 조회
- `async def scan() -> list[dict]` — `nmcli -t -f SSID,SIGNAL,SECURITY,FREQ dev wifi list` 실행 및 파싱
- `async def connect(ssid, password, status_callback) -> None` — `nmcli device wifi connect` 비동기 실행, 단계별 `status_callback` 호출

#### [S2] `src/bluetooth/protocol.py` 수정

신규 타입 상수 추가:
```python
# Android → RPi (신규)
WIFI_SCAN_REQUEST = "wifi_scan_request"
WIFI_CONNECT_REQUEST = "wifi_connect_request"

# RPi → Android (신규)
WIFI_DEVICE_INFO = "wifi_device_info"
WIFI_SCAN_RESULT = "wifi_scan_result"
WIFI_CONNECT_ACK = "wifi_connect_ack"
WIFI_STATUS = "wifi_status"
```

정적 편의 메서드 추가:
- `make_wifi_device_info(info: dict) -> dict`
- `make_wifi_scan_result(networks: list) -> dict`
- `make_wifi_connect_ack(ssid: str, accepted: bool) -> dict`
- `make_wifi_status(ssid: str, phase: str, message: str, **kwargs) -> dict`

#### [S2] `src/bluetooth/handler.py` 수정

신규 핸들러 등록:
```python
"wifi_scan_request": self._handle_wifi_scan_request,
"wifi_connect_request": self._handle_wifi_connect_request,
```

생성자에 콜백 파라미터 추가:
- `on_wifi_scan_request: AsyncCallback`
- `on_wifi_connect_request: AsyncCallback`

#### [S3] `src/bluetooth/server.py` 수정

`_replace_connection()` 내부에서 `status` 전송 직후 `wifi_device_info` 자동 전송 추가:
```python
# 기존: status 자동 전송
await self.send(status_msg)
# 신규 추가: wifi_device_info 자동 전송
wifi_info = await wifi_manager.get_device_info()
await self.send(MessageProtocol.make_wifi_device_info(wifi_info))
```

#### [S3] `src/core/orchestrator.py` 수정

1. WifiManager 인스턴스 생성 및 BluetoothServer에 주입
2. `MessageHandler` 생성자에 신규 콜백 전달:
   - `on_wifi_scan_request=self._on_wifi_scan_request`
   - `on_wifi_connect_request=self._on_wifi_connect_request`
3. 신규 핸들러 메서드 구현:
   - `_on_wifi_scan_request()` — nmcli 스캔 → `wifi_scan_result` 전송
   - `_on_wifi_connect_request(ssid, password)` — `wifi_connect_ack` 즉시 전송 → 비동기 연결 → `wifi_status` 스트리밍
4. `_SENSITIVE_KEYS`에 `"wifi_password"` 추가

### Android 측 수정사항

#### `BtMessage.kt` 수정 (경미)

`IncomingMessage.WifiDeviceInfo`에 `signalBars: Int` 필드 누락. MASTER-PLAN에는 없으나 `WifiDeviceInfo`도 신호 강도 막대를 표시할 수 있으면 유용함. 현재는 치명적 버그는 아님.

### 통합 주의사항

1. **비동기 처리**: Wi-Fi 연결은 최대 30초 → `asyncio.create_task()`로 비동기 실행 필수
2. **BT 연결 유지**: Wi-Fi 연결 중에도 BT 수신 루프가 중단되지 않아야 함
3. **기존 `wifi_config` 유지**: 하위 호환을 위해 `_on_wifi_config()` 핸들러는 삭제하지 않음
4. **보안**: Wi-Fi 비밀번호 로그 기록 방지
5. **파일 길이**: `orchestrator.py`가 현재 570줄 → Wi-Fi 로직은 `src/wifi/` 모듈로 완전 분리

### 우선순위

| 우선순위 | 작업 | 기대 효과 |
|---------|------|---------|
| 1 (최고) | `src/wifi/manager.py` 구현 (S1) | Wi-Fi 실제 기능의 기반 |
| 2 | `protocol.py` 신규 타입 추가 (S2) | 프로토콜 상수 정의 |
| 3 | `handler.py` 신규 핸들러 등록 (S2) | 메시지 라우팅 |
| 4 | `orchestrator.py` 통합 + BT 연결 직후 wifi_device_info 전송 (S3) | 기능 완성 |

Android 측은 이미 완성 상태이므로 **서버 측 S1→S2→S3 순서로 구현하면 전체 기능이 완성된다**.
