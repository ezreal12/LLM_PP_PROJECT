# Wi-Fi 설정 및 연결 기능 구현 — Master Plan

> **작성일**: 2026-03-09
> **버전**: v1.0
> **기준 분석 문서**: `docs/analysis/` (4개 분석 보고서)

---

## 1. 개요

Android 앱과 emotional-chat(RPi) 서버 간 블루투스를 통한 **Wi-Fi 스캔 · 연결 · 실시간 피드백** 기능을 구현한다.

### 1.1 구현 목표 (요구사항)

| # | 요구사항 | 핵심 |
|---|---------|------|
| R1 | 블루투스 연결 시 RPi의 현재 Wi-Fi 정보 + 디바이스 정보 표시 | 표시 못하는 정보는 빈값 |
| R2 | "스캔" 버튼 → RPi에서 Wi-Fi 스캔 → 감도·주파수(5G) 정보 표시 | 실시간 |
| R3 | 스캔 후 특정 Wi-Fi 선택 → 연결 (보안 네트워크만 비밀번호 입력) | 오픈 네트워크 지원 |
| R4 | 연결 시도 중 실시간 진행 과정 피드백 | 블루투스로 스트리밍 |
| R5 | 연결 완료 후 정상 연결 여부 + 인터넷 테스트 결과 실시간 표시 | RPi 자체 테스트 |

### 1.2 팀 구성

총 **6개 팀**이 독립적으로 동시 작업한다.

| 팀 | 소속 | 담당 | 파일 범위 |
|----|------|------|---------|
| **S1** | emotional-chat | Wi-Fi Manager 모듈 개발 | `src/wifi/` (신규) |
| **S2** | emotional-chat | 블루투스 프로토콜 확장 | `src/bluetooth/protocol.py`, `handler.py` |
| **S3** | emotional-chat | Orchestrator 통합 | `src/core/orchestrator.py` |
| **A1** | Android | 데이터 + 통신 레이어 | `BtMessage.kt`, `IBluetoothRepository.kt`, `MessageProtocol.kt`, `BluetoothRepository.kt` |
| **A2** | Android | ViewModel 레이어 | `SettingsViewModel.kt` |
| **A3** | Android | UI 레이어 | `SettingsScreen.kt` |

---

## 2. 독립 개발 전략

### 2.1 핵심 원칙

```
각 팀은 이 Master Plan의 프로토콜 계약(Section 3)과 인터페이스 계약(Section 4)을
유일한 진실의 원천(Single Source of Truth)으로 사용한다.

다른 팀의 코드가 없어도 Mock/Stub을 사용하여 완전히 독립적으로 작업한다.
```

### 2.2 의존성 해소 방법

```
emotional-chat 팀 의존성:
  S1 ← (독립: 시스템 subprocess만 의존)
  S2 ← (독립: 프로토콜 계약만 의존)
  S3 ← S1 인터페이스 Mock + S2 타입 상수 사용 → 독립 작업 가능

Android 팀 의존성:
  A1 ← (독립: 프로토콜 계약만 의존)
  A2 ← MockBluetoothRepository 사용 → A1 없이 독립 작업 가능
  A3 ← Preview 데이터 + 인터페이스 기반 → A1, A2 없이 독립 작업 가능
```

---

## 3. 블루투스 프로토콜 계약 (신규 메시지 타입)

> **이 섹션은 6개 팀 모두가 따라야 하는 유일한 계약입니다.**
> 기존 계약서 v2.0의 확장판입니다.

### 3.1 Android → RPi (신규 발신 타입)

#### `wifi_scan_request` — Wi-Fi 스캔 요청

```json
{"type": "wifi_scan_request"}
```

- 필드 없음
- 앱에서 "스캔" 버튼 클릭 시 전송
- RPi는 수신 즉시 스캔 시작 후 `wifi_scan_result`로 응답

#### `wifi_connect_request` — Wi-Fi 연결 요청

```json
{
  "type": "wifi_connect_request",
  "ssid": "HomeNetwork",
  "password": "mypassword123"
}
```

- `password`: 오픈 네트워크의 경우 빈 문자열(`""`) 또는 필드 생략
- RPi는 수신 즉시 `wifi_connect_ack` 응답 후 비동기 연결 시도

### 3.2 RPi → Android (신규 수신 타입)

#### `wifi_device_info` — RPi Wi-Fi + 디바이스 정보 (연결 직후 자동 전송)

```json
{
  "type": "wifi_device_info",
  "wifi_connected": true,
  "ssid": "CurrentNetwork",
  "ip": "192.168.1.100",
  "signal": -52,
  "security": "WPA2",
  "frequency": "5GHz",
  "hostname": "emotionalchat",
  "mac": "B8:27:EB:xx:xx:xx"
}
```

- RPi가 블루투스 클라이언트 연결 직후 자동 전송 (기존 `status` 메시지 다음에 전송)
- 표시할 수 없는 정보는 빈 문자열(`""`) 또는 `null` 사용
- `wifi_connected`: `false`이면 `ssid`, `ip`, `signal`, `security`, `frequency`는 빈값

#### `wifi_scan_result` — Wi-Fi 스캔 결과

```json
{
  "type": "wifi_scan_result",
  "networks": [
    {
      "ssid": "HomeNetwork",
      "signal": -45,
      "signal_bars": 4,
      "security": "WPA2",
      "frequency": "5GHz",
      "connected": false
    },
    {
      "ssid": "OfficeWifi",
      "signal": -72,
      "signal_bars": 2,
      "security": "WPA2",
      "frequency": "2.4GHz",
      "connected": true
    },
    {
      "ssid": "OpenHotspot",
      "signal": -65,
      "signal_bars": 3,
      "security": "open",
      "frequency": "2.4GHz",
      "connected": false
    }
  ]
}
```

필드 설명:
- `signal`: dBm 단위 신호 강도 (낮을수록 강함, 예: -45 > -72)
- `signal_bars`: 막대 수 (1~4, UI 표시용)
  - 1: signal < -80 dBm
  - 2: -80 ≤ signal < -70 dBm
  - 3: -70 ≤ signal < -60 dBm
  - 4: signal ≥ -60 dBm
- `security`: `"open"`, `"WPA"`, `"WPA2"`, `"WPA3"` 중 하나
- `frequency`: `"2.4GHz"`, `"5GHz"`, `"6GHz"` 중 하나 (또는 `""`)
- `connected`: 현재 이 네트워크에 연결되어 있는지 여부
- 최대 30개 네트워크 반환 (신호 강도 내림차순 정렬)

#### `wifi_connect_ack` — 연결 요청 수락 확인 (즉시 응답)

```json
{
  "type": "wifi_connect_ack",
  "ssid": "HomeNetwork",
  "accepted": true
}
```

- 연결 요청을 받았음을 즉시 알리는 응답 (연결 완료가 아님)
- `accepted: false` 예시: SSID가 비어있거나 유효하지 않은 요청

#### `wifi_status` — 실시간 연결 진행 상황

```json
{
  "type": "wifi_status",
  "ssid": "HomeNetwork",
  "phase": "connecting",
  "message": "연결 시도 중..."
}
```

**`phase` 값 전체 목록:**

| phase | 설명 | 추가 필드 |
|-------|------|---------|
| `scanning` | Wi-Fi 스캔 중 | - |
| `connecting` | 연결 시도 중 | - |
| `authenticating` | 인증 진행 중 | - |
| `obtaining_ip` | IP 주소 획득 중 | - |
| `testing_internet` | 인터넷 연결 테스트 중 | - |
| `connected` | 연결 완료 | `ip`, `internet` |
| `failed` | 연결 실패 | `error_code` |
| `disconnected` | 연결 해제됨 | - |

**연결 완료 메시지 예시:**
```json
{
  "type": "wifi_status",
  "ssid": "HomeNetwork",
  "phase": "connected",
  "ip": "192.168.1.100",
  "internet": true,
  "message": "Wi-Fi 연결 성공, 인터넷 사용 가능"
}
```

**연결 실패 메시지 예시:**
```json
{
  "type": "wifi_status",
  "ssid": "HomeNetwork",
  "phase": "failed",
  "error_code": "WRONG_PASSWORD",
  "message": "비밀번호가 올바르지 않습니다"
}
```

**`error_code` 전체 목록:**

| 코드 | 설명 |
|------|------|
| `WRONG_PASSWORD` | 비밀번호 오류 |
| `SSID_NOT_FOUND` | 해당 SSID 없음 |
| `TIMEOUT` | 연결 타임아웃 (30초) |
| `DHCP_FAILED` | IP 주소 획득 실패 |
| `AUTH_FAILED` | 인증 실패 (기타) |
| `INTERNET_UNAVAILABLE` | Wi-Fi 연결 성공이나 인터넷 불가 |
| `UNKNOWN` | 알 수 없는 오류 |

### 3.3 전체 통신 흐름

```
Android 앱                              RPi 서버
    |                                       |
    | ←── RFCOMM 연결 수립 ──────────────   |
    |                                       |
    | ←── status (기존, 자동 전송) ──────   |  ① 기존 동작 유지
    | ←── wifi_device_info (신규, 자동) ─   |  ② 연결 직후 Wi-Fi 정보 자동 전송
    |                                       |
    | ─── wifi_scan_request ─────────────→  |  ③ 스캔 버튼 클릭
    |                                       |  (nmcli 스캔 실행)
    | ←── wifi_scan_result ──────────────   |  ④ 스캔 결과 전송
    |                                       |
    | ─── wifi_connect_request ──────────→  |  ⑤ Wi-Fi 선택 + 연결 버튼
    | ←── wifi_connect_ack ──────────────   |  ⑥ 즉시 수락 확인
    |                                       |
    | ←── wifi_status (connecting) ──────   |  ⑦ 실시간 진행 상황
    | ←── wifi_status (authenticating) ─   |
    | ←── wifi_status (obtaining_ip) ────   |
    | ←── wifi_status (testing_internet)    |  ⑧ 인터넷 테스트
    |                                       |
    | ←── wifi_status (connected) ───────   |  ⑨ 최종 결과 (성공)
    |  또는                                 |
    | ←── wifi_status (failed) ──────────   |  ⑨' 최종 결과 (실패)
    |                                       |
```

---

## 4. 인터페이스 계약 (팀 간 독립 개발 기준)

### 4.1 S1 팀이 제공하는 WifiManager 인터페이스

```python
# src/wifi/manager.py
class WifiManager:
    async def get_device_info(self) -> dict:
        """
        현재 Wi-Fi 상태 및 디바이스 정보 반환
        반환 형식:
        {
            "wifi_connected": bool,
            "ssid": str,         # 미연결 시 ""
            "ip": str,           # 미연결 시 ""
            "signal": int,       # dBm, 미연결 시 0
            "security": str,     # 미연결 시 ""
            "frequency": str,    # "2.4GHz" | "5GHz" | ""
            "hostname": str,     # 실패 시 ""
            "mac": str           # 실패 시 ""
        }
        """

    async def scan(self) -> list[dict]:
        """
        Wi-Fi 네트워크 스캔
        반환: wifi_scan_result의 networks 배열 형식과 동일
        [{ssid, signal, signal_bars, security, frequency, connected}, ...]
        """

    async def connect(
        self,
        ssid: str,
        password: str,
        status_callback: Callable[[str, str, dict], Awaitable[None]]
    ) -> None:
        """
        Wi-Fi 연결 (비동기, 논블로킹)
        status_callback(phase: str, message: str, extra: dict) 로 진행 상황 전달
        완료 후 자동 인터넷 테스트 수행
        """
```

**S3 팀은 이 인터페이스를 기반으로 Mock 구현체를 만들어 독립 작업합니다.**

### 4.2 A1 팀이 제공하는 Repository 인터페이스 (신규 추가분)

```kotlin
// IBluetoothRepository.kt에 추가될 메서드/Flow
interface IBluetoothRepository {
    // 기존 유지 ...

    // 신규 추가
    val wifiDeviceInfo: StateFlow<WifiDeviceInfo?>
    val wifiScanResult: SharedFlow<WifiScanResult>
    val wifiConnectAck: SharedFlow<WifiConnectAck>
    val wifiStatus: SharedFlow<WifiStatus>

    suspend fun sendWifiScanRequest()
    suspend fun sendWifiConnectRequest(ssid: String, password: String)
}
```

**A2, A3 팀은 `MockBluetoothRepository`를 확장하여 이 인터페이스를 구현한 후 독립 작업합니다.**

### 4.3 A1 팀이 제공하는 신규 데이터 클래스

```kotlin
// IncomingMessage에 추가
data class WifiDeviceInfo(
    val wifiConnected: Boolean,
    val ssid: String,
    val ip: String,
    val signal: Int,
    val signalBars: Int,
    val security: String,
    val frequency: String,
    val hostname: String,
    val mac: String
)

data class WifiNetwork(
    val ssid: String,
    val signal: Int,
    val signalBars: Int,
    val security: String,
    val frequency: String,
    val connected: Boolean
)

data class WifiScanResult(val networks: List<WifiNetwork>)

data class WifiConnectAck(val ssid: String, val accepted: Boolean)

data class WifiStatus(
    val ssid: String,
    val phase: String,           // "connecting" | "connected" | "failed" | 등
    val message: String,
    val ip: String = "",
    val internet: Boolean = false,
    val errorCode: String = ""
)
```

---

## 5. 팀별 담당 파일 및 플랜 문서 위치

| 팀 | 플랜 문서 | 담당 파일 |
|----|---------|---------|
| **S1** | `S1-wifi-manager.md` | `src/wifi/__init__.py`, `src/wifi/manager.py`, `tests/wifi/test_wifi_manager.py` |
| **S2** | `S2-bluetooth-protocol.md` | `src/bluetooth/protocol.py`, `src/bluetooth/handler.py` |
| **S3** | `S3-orchestrator-integration.md` | `src/core/orchestrator.py`, `src/bluetooth/server.py` |
| **A1** | `A1-data-protocol-layer.md` | `BtMessage.kt`, `IBluetoothRepository.kt`, `MessageProtocol.kt`, `BluetoothRepository.kt`, `MockBluetoothRepository.kt` |
| **A2** | `A2-viewmodel-layer.md` | `SettingsViewModel.kt`, `SettingsViewModelTest.kt` |
| **A3** | `A3-ui-layer.md` | `SettingsScreen.kt` |

---

## 6. 통합 체크리스트

모든 팀이 작업 완료 후 통합 시 확인해야 할 항목:

### 6.1 프로토콜 일치 확인

- [ ] `wifi_device_info` JSON 필드명이 Android ↔ Server 양측 일치
- [ ] `wifi_scan_result.networks` 배열 구조 일치
- [ ] `wifi_connect_request` 필드 양측 일치
- [ ] `wifi_connect_ack` 필드 양측 일치
- [ ] `wifi_status.phase` 값 목록 양측 일치
- [ ] `wifi_status` 추가 필드 (`ip`, `internet`, `error_code`) 양측 일치

### 6.2 동작 시나리오 검증

- [ ] R1: 블루투스 연결 직후 `wifi_device_info` 수신 → Android UI 표시
- [ ] R2: 스캔 버튼 → `wifi_scan_result` 수신 → 네트워크 목록 표시
- [ ] R3: 네트워크 선택 → 비밀번호 입력 (보안망만) → 연결 시도
- [ ] R4: 연결 중 `wifi_status` 순차 수신 → Android 실시간 표시
- [ ] R5: `wifi_status(connected)` 또는 `wifi_status(failed)` 최종 결과 표시

### 6.3 엣지 케이스 검증

- [ ] 오픈 네트워크 (password 빈값) 연결
- [ ] 잘못된 비밀번호 → `WRONG_PASSWORD` 에러 표시
- [ ] 스캔 중 연결 시도 요청 처리
- [ ] Wi-Fi 연결 중 블루투스 연결 유지 확인
- [ ] RPi Wi-Fi 미연결 상태에서 `wifi_device_info` 빈값 표시

---

## 7. 주의 사항

### 7.1 기존 코드 유지

- 기존 `wifi_config` 메시지는 **삭제하지 않는다** (하위 호환성)
- 기존 `status` 메시지 구조는 변경하지 않는다
- `_on_wifi_config()` 핸들러는 유지하되, 신규 `_on_wifi_connect_request()`와 별도 유지

### 7.2 비동기 처리 (Server 팀)

- Wi-Fi 연결은 최대 30초 소요 → `asyncio.create_task()`로 비동기 실행
- 연결 중 블루투스 수신 루프는 중단되지 않아야 함

### 7.3 보안

- Wi-Fi 비밀번호가 서버 로그에 평문으로 남지 않도록 주의
- `orchestrator.py`의 민감 키 목록에 `wifi_password` 추가 확인

### 7.4 파일 길이 제한

- 각 소스코드 파일은 **최대 600줄** 유지
- `orchestrator.py`가 현재 570줄로 600줄에 근접 → Wi-Fi 로직은 `src/wifi/` 모듈로 철저히 분리

---

## 8. 각 팀 플랜 문서

각 팀의 상세 구현 플랜은 동일 디렉토리의 개별 파일을 참조하세요:

```
docs/plans/wifi-feature-2026-03-09/
├── MASTER-PLAN.md          ← 현재 파일
├── S1-wifi-manager.md      ← emotional-chat S1 팀
├── S2-bluetooth-protocol.md ← emotional-chat S2 팀
├── S3-orchestrator-integration.md ← emotional-chat S3 팀
├── A1-data-protocol-layer.md ← Android A1 팀
├── A2-viewmodel-layer.md   ← Android A2 팀
└── A3-ui-layer.md          ← Android A3 팀
```
