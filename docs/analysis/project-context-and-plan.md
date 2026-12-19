# 프로젝트 컨텍스트 분석 및 Wi-Fi 기능 구현 계획

> **작성일**: 2026-03-09
> **분석 대상**: LLM_PP_PROJECT (감성형 캐릭터 채팅 서비스)
> **목적**: 기존 코드 구조 파악 및 Wi-Fi 기능 구현 계획 초안 수립

---

## 1. 기존 문서 요약

### 1.1 프로젝트 개요

감성형 캐릭터 채팅 서비스로, Android 앱과 Raspberry Pi(RPI) 서버로 구성된다. Android 앱은 사용자 인터페이스를 담당하고, RPI 서버는 LLM(Large Language Model) 기반 AI 캐릭터 처리와 음성 I/O를 담당한다. 두 장치는 Bluetooth Classic RFCOMM/SPP 방식으로 통신한다.

### 1.2 핵심 문서 목록 및 요약

#### `docs/plans/2026-03-02-shared-interface-contract.md` (인터페이스 계약서 v2.0)

양 팀이 지켜야 할 블루투스 통신 프로토콜을 정의한 "진실의 원천" 문서이다.

- **통신 방식**: Bluetooth Classic, RFCOMM/SPP, SPP UUID `00001101-0000-1000-8000-00805F9B34FB`
- **메시지 형식**: JSON 문자열 + `\n` 구분자, UTF-8 인코딩, 최대 32KB
- **Android → RPI 메시지 타입**: `setting`, `mic_control`, `chat`, `wifi_config`, `status_request`, `settings_request`, `pong`
- **RPI → Android 메시지 타입**: `status`, `chat_response`, `setting_ack`, `error`, `settings_response`, `voice_transcript`, `ping`
- **Wi-Fi 설정 전송 규칙**: 반드시 `wifi_config` 타입으로만 전송 (개별 `setting` 메시지 사용 금지)

**Wi-Fi 관련 메시지 스키마 (계약서 정의)**:
```json
// Android → RPI
{"type": "wifi_config", "ssid": "MyWiFi", "password": "xxx"}

// RPI → Android (ACK)
{"type": "setting_ack", "key": "wifi_config", "success": true, "message": ""}
```

#### `docs/bluetooth-refactoring/1-BLUETOOTH-REFACTORING-OVERVIEW.md`

블루투스 통신 복원력 개선 프로젝트 완료 보고서 (2026년 3월 완료). 15개 Task, 47개 테스트 100% 통과. Android 8가지 결함과 RPI 5가지 문제를 해결하여 안정성 획기적 개선.

#### `docs/plans/2026-03-02-android-team-implementation-plan.md`

Android 팀 상세 구현 계획서. 현재 화면 구성(DeviceSelection, Chat, Settings, Main) 및 아키텍처(ViewModel + Repository + Bluetooth) 정의.

#### `docs/plans/2026-03-02-rpi-team-implementation-plan.md`

RPI 팀 5개 서브팀 병렬 구현 계획서. 서브팀 A(Core/Config), B(Audio/Speech), C(LLM/Memory), D(Character/Evolution), E(Bluetooth) 구성.

---

## 2. 테스트 패턴

### 2.1 Android 테스트 구조

**테스트 디렉토리**: `/android/app/src/test/java/com/emotionalchat/`

**테스트 파일 목록**:
| 파일 | 테스트 케이스 수 | 내용 |
|------|----------------|------|
| `bluetooth/BluetoothRepositoryTest.kt` | 12개 | 연결/수신/전송 흐름 |
| `bluetooth/PendingMessageQueueTest.kt` | 9개 | 메시지 큐 관리 |
| `bluetooth/MessageParserTest.kt` | 6개 | JSON 파싱 |
| `bluetooth/E2EResilienceTest.kt` | 8개 | 종단 간 복원력 |
| `bluetooth/BluetoothConnectionManagerTest.kt` | - | 연결 관리 |
| `bluetooth/BluetoothServiceTest.kt` | - | 서비스 계층 |
| `bluetooth/ReconnectionManagerTest.kt` | - | 재연결 로직 |
| `viewmodel/SettingsViewModelTest.kt` | 10개 | 설정 ViewModel |
| `viewmodel/ChatViewModelTest.kt` | - | 채팅 ViewModel |
| `data/repository/SettingsRepositoryTest.kt` | - | 설정 레포지토리 |
| `data/repository/ChatRepositoryTest.kt` | - | 채팅 레포지토리 |

**Android 테스트 패턴**:
- `@OptIn(ExperimentalCoroutinesApi::class)` + `StandardTestDispatcher` 사용
- `Dispatchers.setMain(testDispatcher)` / `resetMain()` 로 메인 디스패처 교체
- `runTest { ... }` + `advanceUntilIdle()` 로 코루틴 테스트
- `MockBluetoothRepository` (테스트용 Mock)를 통해 실제 블루투스 없이 테스트
- 한국어 backtick 함수명 사용: `` `초기 settings는 기본 AppSettings이다`() ``
- `assertEquals` / `assertTrue` (JUnit4 스타일)

**Mock 파일**:
- `bluetooth/MockBluetoothRepository.kt`: `IBluetoothRepository` 구현체 (테스트용)
- `bluetooth/MockMessageProtocol.kt`: 메시지 프로토콜 Mock

### 2.2 RPI 서버 테스트 구조

**테스트 디렉토리**: `/emotional-chat/tests/bluetooth/`

**테스트 파일 목록**:
| 파일 | 테스트 케이스 수 | 내용 |
|------|----------------|------|
| `test_server_race_condition.py` | 3개 | asyncio.Lock 동시성 테스트 |
| `test_buffer_overflow.py` | 2개 | 1MB 버퍼 오버플로우 방지 |
| `test_utf8_decoding.py` | 3개 | UTF-8 디코딩 오류 처리 |
| `test_heartbeat_resilience.py` | 4개 | Heartbeat 타임아웃 복구 |
| `test_connection_replacement.py` | - | 연결 교체 패턴 |
| `test_e2e_resilience.py` | - | 종단 간 복원력 |
| `test_server.py` | 3개 | Locale/다국어 지원 |

**RPI 테스트 패턴**:
- `pytest` + `pytest-asyncio` (`asyncio_mode = auto`)
- `unittest.mock` 기반: `Mock`, `AsyncMock`, `MagicMock`, `patch`
- 픽스처: `@pytest.fixture` (bt_config, server 등)
- 블루투스 없이 TCP 소켓 Mock으로 테스트
- `pytest.ini` 설정: `pythonpath = .`, `testpaths = tests`, `addopts = -v --tb=short`

---

## 3. 기술 스택 확인

### 3.1 Android 기술 스택

**빌드 설정**: `/android/app/build.gradle.kts`

| 항목 | 값 |
|------|-----|
| compileSdk | 36 |
| minSdk | 26 (Android 8.0) |
| targetSdk | 35 |
| Kotlin | 최신 (alias 기반 libs.versions) |
| Java 호환성 | VERSION_11 |

**의존성 라이브러리**:
| 라이브러리 | 용도 |
|-----------|------|
| Jetpack Compose (BOM) | UI 프레임워크 (XML 아님) |
| Material3 | UI 컴포넌트 |
| Navigation Compose | 화면 전환 |
| Lifecycle ViewModel Compose | ViewModel + Compose 통합 |
| kotlinx.serialization.json | JSON 직렬화 |
| kotlinx.coroutines.android | 코루틴 |
| Turbine (테스트) | Flow 테스트 |
| JUnit4 (테스트) | 단위 테스트 |
| kotlinx.coroutines.test (테스트) | 코루틴 테스트 |

**아키텍처 패턴**:
- **UI**: Jetpack Compose (Stateless Composable 패턴)
- **상태 관리**: ViewModel + StateFlow/SharedFlow
- **Repository 패턴**: `IBluetoothRepository` (인터페이스) + `BluetoothRepository` (구현체)
- **DI**: 생성자 주입 (수동, Hilt 없음)
- **계층 구조**: UI Screen → ViewModel → Repository → Service/ConnectionManager

**주요 소스 파일 구조**:
```
android/app/src/main/java/com/emotionalchat/
├── MainActivity.kt
├── bluetooth/
│   ├── IBluetoothRepository.kt     (인터페이스)
│   ├── BluetoothRepository.kt      (구현체, 핵심 통신 로직)
│   ├── BluetoothService.kt         (소켓 I/O 래퍼)
│   ├── BluetoothConnectionManager.kt
│   ├── BluetoothPermissionHelper.kt
│   ├── IMessageProtocol.kt
│   ├── MessageProtocol.kt
│   ├── MessageParser.kt
│   ├── PendingMessageQueue.kt
│   └── ReconnectionManager.kt
├── data/
│   ├── model/
│   │   ├── AppSettings.kt          (설정 데이터 모델)
│   │   ├── BtMessage.kt
│   │   ├── ChatMessage.kt
│   │   ├── DeviceStatus.kt
│   │   └── Settings.kt
│   └── repository/
│       ├── ChatRepository.kt
│       └── SettingsRepository.kt
├── navigation/NavGraph.kt
├── ui/
│   ├── components/ (ChatBubble, ConnectionStatus)
│   ├── screens/ (ChatScreen, DeviceSelectionScreen, MainScreen, SettingsScreen)
│   └── theme/ (Color, Theme, Type)
└── viewmodel/
    ├── ChatViewModel.kt
    └── SettingsViewModel.kt
```

### 3.2 RPI 서버 기술 스택

**Python 버전**: Python 3.11+ (Tech Stack 문서 기준)

**의존성**: `/emotional-chat/requirements.txt`

| 패키지 | 버전 | 용도 |
|--------|------|------|
| langchain | >=0.3 | LLM 체인 |
| langchain-openai | >=0.2 | OpenAI/OpenRouter 연동 |
| langgraph | >=0.2 | 대화 그래프 |
| langgraph-checkpoint-sqlite | >=0.1 | SQLite 체크포인트 |
| langmem | >=0.0.30 | 장기 기억 관리 |
| openai | >=1.0 | OpenAI API |
| sounddevice | >=0.4 | 오디오 I/O |
| numpy | >=1.24 | 수치 연산 |
| webrtcvad | >=2.0.10 | VAD (음성 활동 감지) |
| pybluez (git) | - | Bluetooth RFCOMM |
| httpx | >=0.25 | HTTP 비동기 클라이언트 |
| pytest | >=8.0 | 테스트 |
| pytest-asyncio | >=0.23 | 비동기 테스트 |
| python-json-logger | >=2.0 | JSON 형식 로그 |
| rich | >=13.0 | 터미널 UI |

**비동기 방식**: `asyncio` (단일 이벤트 루프, async/await 패턴)

**주요 소스 구조**:
```
emotional-chat/
├── main.py                         (진입점)
├── config/
│   ├── settings.json               (실행 설정)
│   ├── character.json
│   └── persona.json
├── src/
│   ├── bluetooth/
│   │   ├── server.py               (RFCOMM 서버, Heartbeat, Connection ID 패턴)
│   │   ├── handler.py              (메시지 라우팅 핸들러)
│   │   ├── protocol.py             (JSON 프로토콜)
│   │   └── system_check.py
│   ├── core/
│   │   ├── app.py                  (AppState)
│   │   ├── config.py               (ConfigManager, BT_KEY_MAP)
│   │   ├── events.py               (EventBus)
│   │   └── orchestrator.py         (ConversationOrchestrator, 핵심 통합)
│   ├── audio/
│   ├── speech/
│   ├── llm/
│   ├── memory/
│   ├── character/
│   └── ui/
└── tests/bluetooth/
```

**Wi-Fi 제어 관련 라이브러리**: 현재 사용 중인 Wi-Fi 제어 라이브러리 없음. `_on_wifi_config`에서 설정만 저장하고 실제 연결 미수행.

---

## 4. 새로운 Wi-Fi 기능 구현 계획 초안

### 4.1 현재 상태 분석

**이미 구현된 부분**:
1. **Android측**: `sendWifiConfig(ssid, password)` 메서드가 `IBluetoothRepository`에 정의되고 `BluetoothRepository`에 구현 완료.
2. **Android측**: `SettingsScreen`에 Wi-Fi SSID/Password 입력 필드 UI 존재.
3. **Android측**: `SettingsViewModel.saveAllSettings()`에서 wifi 설정을 `sendWifiConfig()`로 별도 전송하는 로직 구현 완료.
4. **Android측**: `AppSettings` 데이터 모델에 `wifiSsid`, `wifiPassword` 필드 존재.
5. **프로토콜**: `wifi_config` 메시지 타입이 계약서 v2.0에 정의됨.
6. **RPI측**: `MessageHandler._handle_wifi_config()`가 `on_wifi_config` 콜백 호출 구현 완료.
7. **RPI측**: `ConversationOrchestrator._on_wifi_config()`가 설정 저장 후 ACK 전송 구현 완료.

**미구현 부분 (실제 Wi-Fi 연결 적용)**:
1. **RPI측**: `_on_wifi_config()`에서 설정 저장 후 실제 Wi-Fi 연결(`nmcli` 또는 `NetworkManager`) 호출이 없음.
2. **RPI측**: Wi-Fi 연결 성공/실패 결과를 `setting_ack`의 `success`/`message` 필드로 Android에 반환하지 않음 (항상 `True`).
3. **Android측**: Wi-Fi 설정 전송 후 결과 피드백(연결 성공/실패 알림)이 없음.

**현재 `_on_wifi_config` 구현** (`emotional-chat/src/core/orchestrator.py:367-374`):
```python
async def _on_wifi_config(self, ssid: str, password: str) -> None:
    """Wi-Fi 설정"""
    self._config.update_setting("network", "wifi_ssid", ssid)
    self._config.update_setting("network", "wifi_password", password)
    await self._bt_server.send(
        MessageProtocol.make_setting_ack("wifi_config", True)  # 항상 True
    )
    logger.info("Wi-Fi 설정 저장: %s", ssid)
```

### 4.2 구현 목표

Android 앱에서 Wi-Fi SSID와 비밀번호를 입력하여 RPI의 Wi-Fi를 원격으로 설정하고, RPI가 실제로 해당 네트워크에 연결한 후 결과(성공/실패)를 Android에 알려주는 기능.

### 4.3 Android 측 수정 필요 파일 목록

| 파일 | 수정 유형 | 내용 |
|------|----------|------|
| `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt` | 수정 | `processIncomingMessage`의 `SettingAck` 처리에서 `wifi_config` key에 대한 특수 처리 (현재는 이미 처리됨, 추가 로직 불필요할 수 있음) |
| `android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt` | 수정 | Wi-Fi 설정 전송 후 결과 표시 (현재 Snackbar가 저장 성공/실패만 표시) |
| `android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt` | 수정 | Wi-Fi ACK 수신 후 UI 피드백 처리 (현재 `setting_ack` 실패만 처리) |

> **분석 결과**: Android 측은 이미 대부분 구현되어 있다. `settingAcks`가 수집되고, `wifi_config` key로 ACK가 오면 이미 `SaveStatus.ERROR`로 UI가 업데이트된다. 추가 수정 없이 RPI 측 구현만으로도 기능이 동작할 가능성이 높다. 단, Wi-Fi 연결 진행 중 별도 로딩 상태를 보여주거나 세부 오류 메시지를 표시하려면 ViewModel 수정이 필요하다.

### 4.4 RPI 서버 측 수정 필요 파일 목록

| 파일 | 수정 유형 | 내용 |
|------|----------|------|
| `emotional-chat/src/core/orchestrator.py` | **핵심 수정** | `_on_wifi_config()`에서 실제 Wi-Fi 연결 적용 로직 추가 |
| `emotional-chat/src/bluetooth/` (신규 파일) | **신규 생성** | `wifi_manager.py` - Wi-Fi 연결 관리 모듈 (`nmcli` 래퍼) |
| `emotional-chat/tests/bluetooth/` (신규 파일) | **신규 생성** | `test_wifi_manager.py` - Wi-Fi 매니저 테스트 |

### 4.5 구현 순서 제안

#### Phase 1: RPI Wi-Fi 매니저 구현 (핵심)

**Task 1**: `WifiManager` 클래스 구현

파일: `emotional-chat/src/bluetooth/wifi_manager.py` (신규)

목적: `nmcli` 커맨드를 asyncio subprocess로 래핑하여 Wi-Fi 연결을 제어하는 단일 클래스.

구현 방향:
```python
class WifiManager:
    async def connect(self, ssid: str, password: str) -> tuple[bool, str]:
        """Wi-Fi 연결 시도. (success: bool, message: str) 반환"""
        # subprocess로 nmcli 실행
        # nmcli dev wifi connect <ssid> password <password>
        ...

    async def get_current_ssid(self) -> str | None:
        """현재 연결된 Wi-Fi SSID 반환"""
        ...
```

테스트 파일: `emotional-chat/tests/bluetooth/test_wifi_manager.py`
- `asyncio.create_subprocess_exec` 또는 `subprocess.run`을 `unittest.mock.patch`로 Mock
- 성공/실패/SSID 없음/잘못된 비밀번호 시나리오 테스트

**Task 2**: `ConversationOrchestrator._on_wifi_config()` 수정

파일: `emotional-chat/src/core/orchestrator.py` (수정)

변경 내용:
```python
async def _on_wifi_config(self, ssid: str, password: str) -> None:
    """Wi-Fi 설정 및 연결"""
    # 1. 설정 저장 (기존 코드 유지)
    self._config.update_setting("network", "wifi_ssid", ssid)
    self._config.update_setting("network", "wifi_password", password)

    # 2. 실제 Wi-Fi 연결 시도 (신규)
    success, message = await self._wifi_manager.connect(ssid, password)

    # 3. 결과 ACK 전송 (실제 성공/실패 반영)
    await self._bt_server.send(
        MessageProtocol.make_setting_ack("wifi_config", success, message)
    )
    logger.info("Wi-Fi 연결 결과: ssid=%s, success=%s, msg=%s", ssid, success, message)
```

**Task 3**: `ConversationOrchestrator.__init__()`에 `WifiManager` 추가

파일: `emotional-chat/src/core/orchestrator.py` (수정)

```python
from src.bluetooth.wifi_manager import WifiManager
# ...
self._wifi_manager = WifiManager()
```

#### Phase 2: 테스트 작성 및 검증

**Task 4**: `WifiManager` 단위 테스트 작성 (TDD 방식)

**Task 5**: `orchestrator._on_wifi_config` 통합 테스트 작성

### 4.6 Wi-Fi 제어 방법 선택

**권장: `nmcli` (NetworkManager CLI)**

RPI에서 일반적으로 사용되는 방식이며, Raspberry Pi OS에 기본 내장된다.

```bash
# 연결
nmcli dev wifi connect "MyWiFi" password "mypassword"

# 상태 확인
nmcli -t -f ACTIVE,SSID dev wifi | grep '^yes'
```

**대안: `python-networkmanager` 라이브러리** (NetworkManager D-Bus 직접 제어)

장점: Python 네이티브, 더 세밀한 제어 가능
단점: 추가 의존성, 복잡도 증가

**결론**: `nmcli` subprocess 래핑 방식을 권장. 이미 `server.py`에서 `subprocess`로 `busctl`, `bluetoothctl`, `sdptool`을 실행하는 패턴이 확립되어 있어 코드 일관성이 있다.

---

## 5. 위험 요소 및 고려사항

### 5.1 RPI 환경 관련

| 위험 요소 | 설명 | 대응 방안 |
|----------|------|---------|
| **root 권한 필요** | `nmcli`는 일반 사용자도 사용 가능하나, 시스템 수준 Wi-Fi 변경은 root 또는 NetworkManager 그룹 필요 | `sudo` 사용 또는 `nmcli` 권한 설정 확인 |
| **Wi-Fi 연결 중 Bluetooth 단절** | Wi-Fi 연결 시도 중 일시적 리소스 사용으로 Bluetooth가 끊길 수 있음 (2.4GHz 간섭) | 연결 전 경고 메시지 전송, 타임아웃 충분히 설정 (15~30초) |
| **nmcli 미설치** | 일부 최소 설치 환경에서 nmcli 없을 수 있음 | preflight_check에 nmcli 존재 여부 확인 추가 |
| **기존 연결 유지** | 이미 연결된 Wi-Fi가 있을 때 덮어쓰기 동작 필요 | `nmcli con delete` 후 재연결 또는 `--delete-connection` 옵션 사용 |
| **SSID 중복 프로파일** | 동일 SSID로 여러 프로파일이 존재할 수 있음 | 연결 전 기존 프로파일 정리 |

### 5.2 Android 통신 관련

| 위험 요소 | 설명 | 대응 방안 |
|----------|------|---------|
| **ACK 응답 지연** | Wi-Fi 연결 시도에 최대 30초 소요될 수 있음 | Android `SettingsViewModel`에 Wi-Fi 설정 전용 타임아웃(30초) 추가 고려 |
| **Wi-Fi 연결 후 RPI IP 변경** | 새 Wi-Fi 연결 시 RPI IP가 변경됨 | 현재 Bluetooth 통신이므로 영향 없음. API 서버 연결이 있다면 별도 처리 필요 |
| **비밀번호 보안** | Wi-Fi 비밀번호가 Bluetooth로 평문 전송됨 | 기존 API 키들도 동일 방식으로 전송되므로 현재 프로젝트 보안 수준에서는 허용 범위 |

### 5.3 코드 구조 관련

| 위험 요소 | 설명 | 대응 방안 |
|----------|------|---------|
| **orchestrator.py 파일 길이** | 현재 570줄로 600줄 제한에 근접 | `WifiManager`를 별도 파일로 분리하는 것이 올바른 방향 (이미 계획에 반영) |
| **테스트 환경에서 nmcli 미사용** | 실제 nmcli를 테스트에서 호출하면 안 됨 | `subprocess` 호출을 `unittest.mock.patch`로 Mock |
| **Wi-Fi 연결 중 상태 관리** | 연결 중 상태를 AppState에 반영해야 하는지 여부 | 우선 단순 구현 (연결 중 상태 미반영), 이후 개선 가능 |

### 5.4 기존 코드와의 호환성

- **블루투스 통신 프로토콜**: 계약서 v2.0이 이미 `wifi_config` 메시지를 정의하고 있어 변경 불필요
- **`setting_ack` 응답**: 기존 `setting_ack` 구조(`key`, `success`, `message`)를 그대로 사용
- **Android 코드**: `sendWifiConfig()`, `SettingsViewModel.saveAllSettings()`, `SettingsScreen` UI 모두 이미 구현됨. RPI 측 구현만으로 End-to-End 기능 완성 가능

---

## 6. 부록: Wi-Fi 기능 관련 기존 코드 위치

### Android 기존 구현 위치

| 코드 | 파일 경로 | 라인 |
|------|----------|------|
| `sendWifiConfig()` 인터페이스 정의 | `bluetooth/IBluetoothRepository.kt` | 57 |
| `sendWifiConfig()` 구현 | `bluetooth/BluetoothRepository.kt` | 523-544 |
| Wi-Fi 설정 UI | `ui/screens/SettingsScreen.kt` | 104-119 |
| Wi-Fi 저장 로직 | `viewmodel/SettingsViewModel.kt` | 78-91 |
| `AppSettings.wifiSsid/wifiPassword` | `data/model/AppSettings.kt` | 19-20 |
| `OutgoingMessage.WifiConfig` | `data/model/BtMessage.kt` (추정) | - |

### RPI 기존 구현 위치

| 코드 | 파일 경로 | 라인 |
|------|----------|------|
| `_handle_wifi_config()` | `src/bluetooth/handler.py` | 91-97 |
| `_on_wifi_config()` 콜백 등록 | `src/core/orchestrator.py` | 97 |
| `_on_wifi_config()` 구현 | `src/core/orchestrator.py` | 367-374 |
| Wi-Fi 설정 저장 | `src/core/config.py` | `update_setting("network", ...)` |
| settings.json의 network 섹션 | `config/settings.json` | 3-6 |
