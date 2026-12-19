# 빌드 & 테스트 & 실기기 검증 가이드

> Android 담당자가 이 코드를 받아서 빌드하고, 테스트하고, 실기기로 검증하는 방법

---

## 1. 전제 조건

- JDK 17+ 설치 (`java -version` 확인)
- Android SDK 설치 (API 34+ 권장)
- `ANDROID_HOME` 환경변수 설정
- RPI 서버가 같은 블루투스 범위 내에 있어야 실기기 테스트 가능

---

## 2. 빌드

```bash
cd /home/ubuntu/first/android

# Debug 빌드
./gradlew assembleDebug

# 빌드 결과물 위치
# android/app/build/outputs/apk/debug/app-debug.apk
```

빌드 실패 시 주요 확인 사항:
- `AppSettings.wifiSsid`, `AppSettings.wifiPassword` 필드 존재 여부 (SettingsViewModel에서 사용)
- `pendingMessageCount` 필드가 Mock에 추가되었으므로, 다른 Mock 클래스에도 필요 시 추가

---

## 3. 단위 테스트 실행

```bash
cd /home/ubuntu/first/android

# 전체 테스트
./gradlew test

# 특정 모듈만
./gradlew :app:testDebugUnitTest

# 테스트 결과 확인
# android/app/build/reports/tests/testDebugUnitTest/index.html
```

### 주요 변경된 테스트

| 테스트 클래스 | 변경 이유 | 핵심 확인 |
|-------------|---------|---------|
| `BluetoothServiceTest` | MAX_MESSAGE_SIZE 32768 | `assertEquals(32768, BluetoothService.MAX_MESSAGE_SIZE)` |
| `SettingsViewModelTest` | WiFi → sendWifiConfig | `sentWifiConfigs.size == 1`, `sentSettings.size == 1` |
| `BluetoothRepositoryTest` | 초기화 타임아웃 15초 | `errors.test { advanceTimeBy(15100); assertEquals("INIT_TIMEOUT", ...)` |
| `MockBluetoothRepository` | pendingMessageCount + sentWifiConfigs 추가 | Mock이 인터페이스 완전 구현 |
| `E2EResilienceTest` | 존재하지 않는 API 제거 | `sendChat()`, `incomingMessages`, `drainAll()` 사용 |

### 테스트 실패 시 가이드

**`SettingsViewModelTest` 실패 - WiFi 관련**:
```kotlin
// AppSettings에 wifiSsid, wifiPassword 필드가 없을 경우
// AppSettings.kt 확인 후 필드 추가 또는 SettingsViewModel.kt의 필드명 수정
val currentSettings = settings.value
btRepo.sendWifiConfig(
    ssid = wifiSsid ?: currentSettings.wifiSsid,      // ← 필드명 확인
    password = wifiPassword ?: currentSettings.wifiPassword  // ← 필드명 확인
)
```

**`BluetoothRepositoryTest` 실패 - 타임아웃 관련**:
실제 `BluetoothRepository.INIT_TIMEOUT_MS` 값을 확인하고 테스트의 `advanceTimeBy()` 값을 맞춤.

---

## 4. 실기기 테스트 시나리오

### 준비

1. RPI 서버 시작 (RPI에서):
   ```bash
   cd /home/ubuntu/first/emotional-chat && sudo python3 main.py
   ```
2. RPI 로그 모니터링:
   ```bash
   # 별도 터미널에서
   sudo journalctl -f
   ```
3. Android 앱 설치 및 실행

### 시나리오 1: 연결 및 초기화

**테스트 절차**:
1. 앱에서 블루투스 기기 목록 열기
2. RPI 장치(기기명: `EmotionalChat`) 선택
3. 연결 버튼 클릭

**기대 결과**:
- Android: 연결 성공, 설정 화면에 현재 RPI 설정값이 자동 로드됨
- RPI 로그에서 확인:
  ```
  RFCOMM 클라이언트 연결: xx:xx:xx:xx:xx:xx (conn_id=1)
  블루투스 연결: 연결됨
  연결 직후 status 자동 전송: idle
  ```

**실패 시 확인**:
- 페어링이 되어 있는지 확인 (최초 1회 페어링 필요)
- Android 앱의 블루투스 권한 확인 (BLUETOOTH_CONNECT, BLUETOOTH_SCAN)
- RPI의 블루투스가 검색 모드인지 확인

---

### 시나리오 2: 채팅 전송 및 응답 수신

**테스트 절차**:
1. 연결 완료 후 채팅 화면 이동
2. "안녕" 입력 후 전송

**기대 결과**:
- RPI 로그:
  ```
  채팅 수신: 안녕
  LLM 요청: '안녕' (히스토리 0개)
  LLM 응답 완료: 2.3초 소요, 45자
  채팅 응답 완료: [happy] 안녕! 반가워~
  ```
- Android: 채팅 응답 메시지 화면에 표시됨, emotion에 따른 UI 변화

**실패 시 확인**:
- RPI에서 `채팅 수신` 로그가 없으면: 메시지가 서버에 도달 안 된 것. `MAX_MESSAGE_SIZE` 설정 확인
- `LLM_FAILED` 에러가 오면: RPI의 OpenRouter API 키 설정 확인

---

### 시나리오 3: 설정 변경 및 ACK

**테스트 절차**:
1. 설정 화면 이동
2. `character_name` 변경 (예: "미유" → "하나")
3. 저장 버튼 클릭

**기대 결과**:
- RPI 로그:
  ```
  설정 변경: character_name = 하나
  ```
- Android: `SaveStatus.SUCCESS` → Snackbar "저장됨" 표시

**실패 케이스**:
- `SaveStatus.ERROR` 표시: `setting_ack`의 `success: false` 수신됨. RPI 로그에서 원인 확인

---

### 시나리오 4: WiFi 설정

**테스트 절차**:
1. 설정 화면에서 WiFi SSID/Password 입력
2. 저장 버튼 클릭

**기대 결과**:
- RPI 로그:
  ```
  Wi-Fi 설정 저장: MyWiFi
  ```
- `setting_ack: {"key":"wifi_config","success":true}`

**검증 포인트**: RPI 로그에 `wifi_config` 타입으로 수신되었는지 확인. 개별 `setting` 타입 메시지로 오면 수정 필요.

---

### 시나리오 5: Heartbeat

**테스트 절차**:
1. 연결 후 30초 이상 대기

**기대 결과**:
- RPI 로그 (30초마다):
  ```
  Heartbeat pong 수신
  ```
- 연결이 끊기지 않고 유지됨

**실패 시**: Android 앱이 `pong` 응답을 보내지 않고 있음. `BluetoothRepository.processIncomingMessage()`에서 `Ping` 처리 로직 확인.

---

### 시나리오 6: API 키 마스킹 확인 (보안)

**테스트 절차**:
1. 설정에서 `openrouter_api_key` 변경

**기대 결과**:
- RPI 로그:
  ```
  설정 변경: openrouter_api_key = ***
  ```
  (실제 키 값이 로그에 노출되지 않아야 함)

---

## 5. 주의사항 및 알려진 제한

### AppSettings.wifiSsid 필드명

`SettingsViewModel.saveAllSettings()`에서 `settings.value.wifiSsid`와 `settings.value.wifiPassword`를 참조합니다. `AppSettings` 데이터 클래스의 실제 필드명을 확인하세요:

```bash
# 필드명 확인
grep -n "wifi" android/app/src/main/java/com/emotionalchat/data/model/AppSettings.kt
```

필드명이 다르면 `SettingsViewModel.kt`의 참조를 수정하세요.

### RPI 서버 root 권한 필요

RPI 서버는 반드시 `sudo`로 실행해야 블루투스 RFCOMM 소켓을 열 수 있습니다:

```bash
sudo python3 main.py  # ← sudo 필수
```

### 블루투스 페어링

최초 연결 시 페어링이 필요합니다. RPI 서버가 `NoInputNoOutput` 에이전트로 자동 페어링을 지원하나, 일부 기기에서는 수동 페어링이 필요할 수 있습니다.

### 연결 재시도 패턴

Android 앱은 연결 끊김 시 지수 백오프 재연결을 시도합니다 (2→4→8→16→30초). RPI 서버는 언제든 새 연결을 수락합니다.

---

## 6. 디버깅 도구

### RPI 로그 레벨 설정

```python
# emotional-chat/main.py 또는 config에서
logging.basicConfig(level=logging.DEBUG)  # 상세 로그
```

### Android Logcat 필터

```bash
# 블루투스 관련 로그만 확인
adb logcat -s "BTRepo" "BTService" "SettingsVM" "ChatVM"
```

### RPI에서 블루투스 상태 확인

```bash
# 블루투스 서비스 상태
sudo systemctl status bluetooth

# 페어링된 기기 목록
bluetoothctl paired-devices

# 연결된 기기 확인
bluetoothctl info
```
