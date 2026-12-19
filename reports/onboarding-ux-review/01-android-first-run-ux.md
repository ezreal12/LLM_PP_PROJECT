# Android 첫 실행 UX 비판 검토 보고서

> 관점: "새 폰에서 처음 설치, RPi가 시스템에도 앱에도 전혀 페어링/등록되지 않은 사용자"의 진입 흐름
> 작성일: 2026-04-28
> 워크트리: `/home/ubuntu/first/.claude/worktrees/frolicking-soaring-alpaca`
> 코드 수정 없이 보고서만 작성 (요청사항 준수)

---

## 1. 사전 점검 결과

- **스킬 검토**: `using-superpowers` 개념 하에 `systematic-debugging`(흐름 추적용), `brainstorming`(개선안 도출), `verification-before-completion`(보고서 정확성), `devtools-mcp-testing`(향후 검증 시) 적용 대상으로 식별. 본 작업은 "코드 미수정 보고서 작성"이므로 직접 호출은 생략하되 방법론(파일:라인 인용·증거 기반 단언)은 준수.
- **메모리 사전 조회**: `/home/ubuntu/.claude/projects/-home-ubuntu-first/memory/`에서 `bluetooth-protocol-flow-analysis.md`, `BLUETOOTH_INTEGRATION_COMPREHENSIVE_ANALYSIS.md`, `android-bluetooth-communication-architecture-analysis.md`, `mobile-mcp-click-coordinate-must-refresh-rule-2026-04.md` 존재 확인. RFCOMM/페어링 내부 동작은 관점 2/3/4 보고서가 깊이 다룰 영역이므로, 본 보고서는 호출 표면(`getPairedDevices`, `connect(address)`, `connectionState`)만 인용.
- **웹 검색**: 본 검토에서는 코드 인용만으로 충분하여 Tavily 검색 미실시(필요 시 향후 보강).

---

## 2. 검토 범위 및 읽은 파일 목록

| 파일 | 라인 수 | 주된 검토 포인트 |
|------|--------|----------------|
| `android/app/src/main/AndroidManifest.xml` | 48 | 권한 선언, intent-filter, FileProvider |
| `android/app/src/main/java/com/emotionalchat/MainActivity.kt` | 184 | 권한 요청 시점/콜백, BT state receiver, 의존성 체인 구성 |
| `android/app/src/main/java/com/emotionalchat/EmotionalChatApplication.kt` | 19 | Application onCreate (AppLogger 외 로직 없음) |
| `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothPermissionHelper.kt` | 59 | `getRequiredPermissions`, `hasAllPermissions` |
| `android/app/src/main/java/com/emotionalchat/ui/screens/DeviceSelectionScreen.kt` | 336 | 빈 상태/연결 중/에러 메시지, 새로고침 |
| `android/app/src/main/java/com/emotionalchat/ui/screens/MainScreen.kt` | 32 | NavGraph 호스팅 |
| `android/app/src/main/java/com/emotionalchat/navigation/NavGraph.kt` | 219 | startDestination=`device_selection`, 라우팅, popUpTo |
| `android/app/src/main/java/com/emotionalchat/viewmodel/ChatViewModel.kt` | 622 (380~452 정독) | `loadPairedDevices`, `setBluetoothEnabled`, `connect`, `startDeviceScan` |
| `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt` | 938 (1~170, 240~370 정독) | `getPairedDevices`, `connect`, 재연결 흐름(호출 표면만) |
| `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothConnectionManager.kt` | 380+ (1~370 정독) | `getPairedDevices`, `startDiscovery`, `connect`(폴백 3단계) |
| `android/app/src/main/java/com/emotionalchat/bluetooth/IBluetoothRepository.kt` | 309 (280~309 정독) | `ConnectionState` enum 정의 |

---

## 3. 현재 흐름 (첫 실행부터 채팅 진입까지)

```
[앱 설치 직후 첫 실행]
  ↓
MainActivity.onCreate()  (MainActivity.kt:88)
  ├─ enableEdgeToEdge()
  ├─ BluetoothManager/Adapter 획득 (94~98)
  ├─ MessageProtocol/ConnectionManager/BTService/BTRepo/Settings/ChatVM/SettingsVM/MemoryVM/CostVM 일괄 생성 (102~113)
  ├─ chatViewModel.setBluetoothEnabled(adapter?.isEnabled == true)  (117)
  ├─ registerReceiver(bluetoothStateReceiver, ACTION_STATE_CHANGED)  (121~129)
  ├─ setContent { MainScreen(...) }  (131~145) ← 즉시 컴포저블 트리 마운트
  └─ requestBluetoothPermissions()  (149)
       │
       ├─ hasAllPermissions == true  → onPermissionsGranted() → loadPairedDevices()
       └─ hasAllPermissions == false → permissionLauncher.launch(BT_CONNECT, BT_SCAN, FINE_LOC)
            ↓ (사용자 다이얼로그 응답)
            permissionLauncher 콜백 (71~86)
              ├─ allGranted → onPermissionsGranted() → chatViewModel.loadPairedDevices()
              └─ partial/none → 로그만 남기고 종료 (회복 경로 없음) ❌

[NavGraph startDestination = "device_selection"]
DeviceSelectionScreen
  ├─ if (!btEnabled) → BluetoothDisabledMessage  (DeviceSelectionScreen.kt:106~110)
  ├─ else if (CONNECTING) → ConnectingIndicator
  └─ else
       ├─ devices.isNotEmpty() → "페어링된 디바이스" 섹션 + DeviceCard 리스트
       │     · ERROR 상태일 때 "연결에 실패했습니다. 다시 시도해 주세요." 텍스트
       │     · DeviceCard 탭 → onDeviceSelected → chatViewModel.connect(address)
       │              ↓ btRepo.connect → connectionManager.connect(address)
       │              ↓ Secure RFCOMM → Insecure RFCOMM → Reflection(채널 2,1,3,4,5)
       │              ↓ 성공 시 ConnectionState.CONNECTED
       │              ↓ DeviceSelectionScreen.LaunchedEffect(connState) (75~79)
       │              ↓ onConnected() → navController.navigate("chat") { popUpTo(...) inclusive=true }
       └─ devices.isEmpty() and discovered.isEmpty()
            → "페어링된 기기 또는 주변 기기가 없습니다.\n스캔을 시작해주세요." (196~197)
            → [스캔하기] 버튼 → startDeviceScan() → adapter.startDiscovery()
              ↓ ACTION_FOUND 수신 시 discoveredDevices에 추가 (BluetoothConnectionManager.kt:122~149)
              ↓ "주변 기기" 섹션에 카드로 표시
              ↓ 카드 탭 → connect(address) → 그러나 페어링되지 않은 기기는 RFCOMM 단계에서
                                              bondState == BOND_NONE이라 socket.connect() 단계에서
                                              자동 페어링 다이얼로그가 시스템에서 표시될 수도 있고,
                                              곧바로 IOException 으로 실패할 수도 있음 (단말 OEM 차이)
                                              ※ 이 동작은 명시적 안내가 없어 사용자에게는 블랙박스
```

> **시퀀스 핵심 결론**: `setContent { ... }`(MainActivity.kt:131)가 권한 요청보다 먼저 실행되어 UI는 권한 응답을 기다리지 않고 즉시 그려지고, 권한 다이얼로그가 그 위에 떠서 응답되며, 콜백에서 `loadPairedDevices()`만 호출됨. 권한 거부/페어링 0개/BT OFF 등의 분기는 UI에서 단발성 텍스트로만 노출되고 회복 액션이 거의 없음.

---

## 4. 발견한 문제

### [F-01] 페어링된 디바이스 0개 시 시스템 페어링 화면으로 보내는 진입점 부재 (Critical, UX)

- **근거**:
  - `DeviceSelectionScreen.kt:194~210` — `devices.isEmpty() && discovered.isEmpty()`일 때 노출되는 텍스트는 `"페어링된 기기 또는 주변 기기가 없습니다.\n스캔을 시작해주세요."`이며 버튼은 `"스캔하기"` 단 하나.
  - `DeviceSelectionScreen.kt:323~334` (`NoDevicesMessage`) 에는 `"페어링된 디바이스가 없습니다.\n기기 설정에서 먼저 페어링해 주세요."`라는 더 친절한 카피가 정의되어 있지만 **호출되는 곳이 없음**(미사용 죽은 코드, grep 결과 0건).
  - `Settings.ACTION_BLUETOOTH_SETTINGS`/`Settings.ACTION_BLUETOOTH_AIRPLANE_MODE_SETTINGS` 호출 코드는 전 코드베이스에 0건 (`grep -r "ACTION_BLUETOOTH_SETTINGS"` 결과 없음).
- **사용자 영향**: 새 폰 사용자는 "EmotionalChat이라는 디바이스 이름이 어디서 나오는지", "어디서 페어링을 해야 하는지" 정보가 전혀 없음. 결국 앱을 종료하고 안드로이드 시스템 설정 → Bluetooth로 직접 들어가야 하는데, 이 동선이 앱 안에서 안내되지 않음. (CLAUDE.md의 "모든 블루투스 페어링/연결은 반드시 앱 내부 UI만 사용" 원칙을 코드가 지원하지 못함 — 시스템 설정 인텐트조차 없음)
- **재현 시나리오**:
  1. 새 폰에 APK 첫 설치
  2. 앱 실행 → 권한 허용
  3. "페어링된 기기 또는 주변 기기가 없습니다" + [스캔하기] 노출
  4. [스캔하기] 탭 → RPi가 페어링 모드(검색 가능)가 아니면 목록에 안 잡힘 → 막다른 길

### [F-02] 페어링해야 할 디바이스 이름(`EmotionalChat`)을 사용자에게 알리지 않음 (Critical, UX)

- **근거**:
  - `DeviceSelectionScreen.kt` 전체에서 "EmotionalChat" 또는 RPi 디바이스 식별 가이드 문자열 0건.
  - 앱 라벨은 `"감성 캐릭터 채팅"`(AndroidManifest.xml:20)이고, 실제 페어링 시 RPi 측 BT 디바이스 이름은 별개. 사용자가 시스템 설정에서 무엇을 골라야 하는지 모름.
  - `MainScreen.kt`/`DeviceSelectionScreen.kt`에 온보딩/도움말 카드/툴팁 컴포저블 없음.
- **사용자 영향**: F-01과 결합하여 사용자가 "어디로 가서 무엇을 페어링해야 하는지" 양쪽 다 모르는 막다른 상태가 됨.

### [F-03] 권한 거부/영구거부 시 회복 경로 부재 (Critical, 양쪽)

- **근거**:
  - `MainActivity.kt:78~85` — `permissionLauncher` 콜백에서 `allGranted == false`일 때 동작은 `Log.w(TAG, "  일부 권한 거부됨 → 블루투스 기능 제한")` 한 줄. UI 알림/다이얼로그/Snackbar 없음.
  - `BluetoothPermissionHelper.kt` 전체에 `shouldShowRequestPermissionRationale` 호출 0건. 영구 거부(다시 묻지 않음) 감지 불가.
  - 부분 권한(예: BLUETOOTH_CONNECT만 허용, BLUETOOTH_SCAN 거부) 케이스에 대한 분기 없음 — `allGranted` 일괄 판정만 함(MainActivity.kt:78).
  - Android 12+에서 `ACCESS_FINE_LOCATION`은 `usesPermissionFlags="neverForLocation"`/`BLUETOOTH_SCAN`만으로 회피 가능한데, 본 앱은 SCAN 외에 FINE_LOCATION도 함께 요구(`BluetoothPermissionHelper.kt:26~31`). 즉 사용자에게 위치 권한까지 요청하면서, 거부 시 무대응.
  - `AndroidManifest.xml:7`의 `BLUETOOTH_SCAN`에 `android:usesPermissionFlags="neverForLocation"` 미선언 → 위치권한 강제 요구로 간주됨. (Android 12+에서 `neverForLocation`을 지정하면 FINE_LOCATION 없이도 SCAN 가능 — 이 최적화가 누락됨)
- **사용자 영향**:
  - 권한 거부 시 앱이 침묵하고 디바이스 화면만 비어있게 보임 → 사용자는 "왜 빈 화면인지" 모름.
  - 영구 거부된 후에는 `permissionLauncher.launch()`를 다시 호출해도 다이얼로그가 뜨지 않음(시스템이 차단). 앱은 이를 감지 못 함 → 무한 대기.
  - 위치권한까지 요구함으로써 "왜 이 채팅앱이 위치를 요구하지?" 라는 거부 유발 요인이 됨.
- **재현 시나리오**:
  1. 첫 실행 시 권한 다이얼로그에서 [거부] 또는 [다시 묻지 않음] 선택
  2. 화면에 아무 안내 없이 "페어링된 디바이스가 없습니다 / 스캔하기" 노출
  3. [스캔하기] 탭 → 권한 없어서 시스템 레벨에서 SecurityException(`BluetoothConnectionManager.kt:90~94, 187~190`)이 catch만 되고 사용자에게는 무반응
  4. 회복 경로 없음 → 앱 재설치 외에 해결 불가(또는 시스템 설정에서 수동으로 권한 켜야 함)

### [F-04] 블루투스 OFF 시 [켜기] 액션 버튼 부재 (High, UX)

- **근거**:
  - `DeviceSelectionScreen.kt:106~110, 278~303` — `BluetoothDisabledMessage()`는 아이콘 + 텍스트만 표시. "설정에서 블루투스를 켜주세요"라고만 안내.
  - `BluetoothAdapter.ACTION_REQUEST_ENABLE` 인텐트 호출 코드 전 코드베이스에 0건 (`grep -r "ACTION_REQUEST_ENABLE"` 결과 없음).
  - 정상 흐름이면 `startActivityForResult(Intent(BluetoothAdapter.ACTION_REQUEST_ENABLE))`로 시스템 다이얼로그 1탭이면 켜짐.
- **사용자 영향**: 사용자가 알림 패널/시스템 설정으로 빠져나가야 하고, 다시 앱으로 돌아와도 자동 갱신이 보장되지 않음(F-05 참조).

### [F-05] 시스템 설정 → 앱 복귀 시 디바이스 목록 자동 갱신 누락 가능성 (High, 안정성)

- **근거**:
  - `MainActivity.kt`에는 `onResume`/`onStart` 오버라이드 없음 (`grep -n "onResume\|onStart"` 결과 0건).
  - 페어링 상태 변화 추적용 `BluetoothDevice.ACTION_BOND_STATE_CHANGED` BroadcastReceiver 없음 (`grep -r "ACTION_BOND_STATE_CHANGED"` 결과 0건).
  - 즉, 사용자가 "시스템 설정 → 블루투스 → EmotionalChat 페어링" 후 앱으로 복귀했을 때:
    - BT 어댑터 상태는 `bluetoothStateReceiver`(MainActivity.kt:46~69)가 잡아주지만 → 이건 ON/OFF만.
    - 페어링 상태가 새로 추가됐다는 신호는 못 받음 → `pairedDevices` StateFlow가 갱신되지 않음.
    - 새로고침 버튼(IconButton, DeviceSelectionScreen.kt:86~91)을 사용자가 직접 탭해야만 `loadPairedDevices()` 재호출됨.
  - **추정**: `connectionState`가 `CONNECTING` 직후 `ERROR`로 변하고, F-04/F-05/F-01이 결합되면 사용자는 앱을 재시작해야 페어링이 반영됨.
- **사용자 영향**: 페어링은 성공했는데 앱은 빈 상태 그대로 보여짐 → 사용자는 "페어링이 안 됐나" 오인.
- **재현 시나리오**:
  1. 앱 실행 → 빈 상태
  2. 알림에서 시스템 설정 → BT → RPi 페어링 (앱 백그라운드)
  3. 앱 복귀 → 여전히 빈 상태(자동 새로고침 없음)
  4. 우측 상단 새로고침 아이콘을 발견·탭해야만 갱신됨 — UX 발견성 낮음

### [F-06] 연결 실패 메시지의 진단성 부족 (High, UX)

- **근거**:
  - `DeviceSelectionScreen.kt:127~136` — ERROR 상태에서 표시되는 텍스트는 `"연결에 실패했습니다. 다시 시도해 주세요."` 단일 문구.
  - `BluetoothConnectionManager.kt:271~344`에서 실패 원인은 매우 다양:
    - Secure RFCOMM 실패(서버 SPP 채널 미공개)
    - Insecure RFCOMM 실패(권한·페어링 미완)
    - Reflection 채널 1~5 모두 실패(서버 OFF 또는 미바인딩)
    - SecurityException(권한)
    - bondState == BOND_NONE
  - 그러나 UI는 모두 동일 메시지로 통합. `result.exceptionOrNull()`은 로그(MainActivity.kt:48에 보내지지 않고 ChatViewModel.kt:447~448로만 흘러감)에만 남고 사용자에게는 노출 안 됨.
  - 또한 `connState == ERROR` 분기는 `devices.isNotEmpty()` 일 때만 표시됨(DeviceSelectionScreen.kt:127). devices.isEmpty()이고 discovered에서 골라 connect 시도해 실패하면 ERROR 텍스트 자체가 안 보임 → 정적 분석상 `discovered` 리스트(212~221)에서 연결 시도 후 실패할 때 사용자가 받는 피드백은 **로딩 사라지고 다시 목록만 보임**(아무 메시지 없음).
- **사용자 영향**:
  - 가장 흔한 원인 두 가지("RPi 서버 안 켜져 있음", "페어링이 풀려서 BOND_NONE")가 구분되지 않아 사용자가 무엇을 해야 할지 모름.
  - 발견된 기기에서 연결 시도 후 실패 시 메시지 부재 → 가장 답답한 케이스.

### [F-07] 권한 콜백과 UI 마운트의 race condition (Medium, 안정성)

- **근거**:
  - `MainActivity.kt:131~149` — `setContent { MainScreen(...) }`이 `requestBluetoothPermissions()`보다 먼저 실행됨.
  - 즉 컴포저블이 먼저 마운트되고 `chatViewModel.pairedDevices`(빈 리스트)를 그대로 표시한 뒤, 권한 다이얼로그가 뜸. 사용자가 권한을 허용하면 그제서야 `loadPairedDevices()`가 viewModelScope에서 비동기 실행되고, 그 결과가 도착하기 전에 화면은 이미 "페어링된 기기 또는 주변 기기가 없습니다"를 노출.
  - 새 폰 사용자에게는 1~2초간 "빈 상태 → 갑자기 디바이스 카드 등장"이 보일 수 있고, 페어링 0개 시에는 영원히 빈 상태로 머무름. 권한 응답 진행 중인지/로딩 중인지/정말 페어링 없음인지 구분 안 됨.
  - `_pairedDevices`(ChatViewModel.kt:90~92)의 초기값이 `emptyList()`이고 "loading 상태"가 별도로 없음 → 빈 리스트의 의미가 ambiguous(아직 안 가져옴 vs 진짜 0개).
- **사용자 영향**: 첫인상에서 "이 앱은 페어링된 기기를 못 찾는 앱"으로 오해. 권한 다이얼로그가 화면 중앙에 뜨면서 뒷배경에 빈 리스트가 보이는 것은 어색함.

### [F-08] BLUETOOTH_SCAN의 `neverForLocation` 플래그 미선언 (Medium, UX/안정성)

- **근거**:
  - `AndroidManifest.xml:7` — `<uses-permission android:name="android.permission.BLUETOOTH_SCAN" />` 만 있고 `android:usesPermissionFlags="neverForLocation"` 미지정.
  - `BluetoothPermissionHelper.kt:24~36` — Android 12+에서도 `ACCESS_FINE_LOCATION`을 명시적으로 요구.
  - Google 가이드: BT 스캔 결과로 위치를 파생하지 않는다면 `neverForLocation`을 명시하여 FINE_LOCATION 권한 요청을 생략 가능. 본 앱은 RPi 1대를 RFCOMM으로 잇는 용도라 위치 파생 불필요.
- **사용자 영향**: 필요 없는 위치 권한 요청은 거부 유발 + Play Store 정책상 negative 신호. 거부 시 F-03과 결합되어 더 큰 실패.

### [F-09] 발견된 미페어링 기기 탭 시 자동 페어링 흐름 미정의 (Medium, 양쪽)

- **근거**:
  - `DeviceSelectionScreen.kt:213~221` — discovered 리스트에서 탭하면 곧바로 `onDeviceSelected(device.address)` → `chatViewModel.connect(address)`.
  - `BluetoothConnectionManager.kt:261~344`의 `connect()`는 `device.bondState`를 로깅만(line 262)하고 분기는 안 함. `BluetoothDevice.createBond()` 호출 0건 (`grep -r "createBond"` 결과 0건).
  - 결과: bondState == BOND_NONE이면 OEM에 따라
    - Pixel/Samsung 일부: socket.connect() 시 시스템 페어링 다이얼로그 자동 표시(성공 시 진행)
    - 일부 OEM: 즉시 IOException(Permission denied / read failed)
  - 즉, 동작이 단말 의존이고 앱은 이를 안내하지 않음.
- **사용자 영향**: 어떤 폰에서는 되고 어떤 폰에서는 안 됨 → 회귀 테스트 어려움. 사용자는 "주변 기기에서 골랐는데 왜 안 되지?" 의문.

### [F-10] 알림 권한(POST_NOTIFICATIONS, Android 13+) 미요청 (Low, UX)

- **근거**:
  - `AndroidManifest.xml` 전체에 `POST_NOTIFICATIONS` 선언 없음 (`grep -i "notification"` 결과 0건).
  - 향후 BT 연결/재연결/Wi-Fi 진행 알림을 포그라운드 서비스로 띄울 계획이 있다면 미흡. 현재는 ForegroundService도 없음(`grep -r "ForegroundService\|startForeground"` 결과 0건). **추정**: 현 시점에는 미사용이라 즉시 문제 아님.
- **사용자 영향**: 백그라운드 진입 시 BT 연결 끊김/오디오 스트리밍 알림이 시스템에 안 뜸 → 안정성 저하 가능.

### [F-11] 사용 가이드/온보딩 부재 (High, UX)

- **근거**:
  - 첫 실행 시 step-by-step 가이드(예: "1. RPi 전원 켜기 → 2. 시스템 설정에서 EmotionalChat 페어링 → 3. 앱으로 돌아와서 디바이스 카드 탭") 컴포저블 0건.
  - `DeviceSelectionScreen.kt`의 모든 카피(106~336)가 "현재 상태 설명"에 머무르고 "다음 액션 제안"이 약함.
  - `MainScreen.kt:16~31`은 단순 NavHost 호스팅이라 온보딩 삽입 지점도 없음.
- **사용자 영향**: 가족/시니어 등 비기술 사용자에게 "RPi → 페어링 → 앱 연결" 멘탈 모델이 형성되지 않음. 본 프로덕트(감성 캐릭터 채팅 디바이스)의 타겟 고객 특성 고려 시 매우 큰 진입 장벽.

### [F-12] `NoDevicesMessage` 죽은 코드 + 카피 일관성 결여 (Low, UX)

- **근거**:
  - `DeviceSelectionScreen.kt:323~334`의 `NoDevicesMessage()`는 "기기 설정에서 먼저 페어링해 주세요"라는 의도된 카피를 담고 있으나 호출되는 곳 없음(`grep -n "NoDevicesMessage" DeviceSelectionScreen.kt` → 정의 1건만).
  - 실제 빈 상태에서 노출되는 카피는 `DeviceSelectionScreen.kt:196~197`의 "페어링된 기기 또는 주변 기기가 없습니다.\n스캔을 시작해주세요." 로 다른 톤(스캔 유도 vs 시스템 페어링 안내).
- **사용자 영향**: 의도와 실제가 다름 + 코드 정리 부재 → 향후 변경 시 혼란.

### [F-13] BT 비활성 상태에서도 화면 진입은 가능하나 액션 단절 (Medium, 양쪽)

- **근거**:
  - `MainActivity.kt:115~118`에서 초기 `isEnabled` 값을 ChatViewModel에 주입.
  - `DeviceSelectionScreen.kt:106~110`에서 `!btEnabled`이면 BluetoothDisabledMessage만 표시되고, `else if`(111)/`else`(116) 분기로 빠지지 않으므로 디바이스 카드/스캔 버튼/새로고침 버튼 모두 사라짐. **다만** TopAppBar의 새로고침 IconButton(86~91)은 여전히 보이고 탭 가능 → BT OFF인데 `loadPairedDevices()` 호출 → `getPairedDevices()` 결과는 빈 리스트(BluetoothConnectionManager.kt:71~75에서 `adapter==null`이면 emptyList; adapter는 있는데 `isEnabled==false`면 `bondedDevices`가 null이거나 비정상 응답 가능). 결과적으로 사용자 액션이 무력함.
- **사용자 영향**: 새로고침을 눌러도 무반응 → "버튼이 고장 났나?" 오인.

### [F-14] 권한 요청 문구의 사전 컨텍스트 부재 (Medium, UX)

- **근거**:
  - 권한 다이얼로그는 시스템이 표시하므로 앱은 사전에 "왜 이 권한이 필요한지" 별도 다이얼로그/모달을 띄워야 한다는 게 Material/Google 가이드.
  - `MainActivity.kt:153~164`/`BluetoothPermissionHelper.kt`에 사전 설명 다이얼로그 없음. 곧바로 시스템 다이얼로그가 떠서 사용자는 "BT_SCAN/BT_CONNECT/위치"라는 3개 권한이 왜 필요한지 모름.
- **사용자 영향**: 거부율 상승 → F-03 트리거 → 영구거부 → 영구 막힘.

### [F-15] 앱 강제종료 후 재실행 시 직전 연결 상태 복원 부재 (Low, 안정성)

- **근거**:
  - `MainActivity.kt:88~151`의 `onCreate`는 항상 `device_selection`(NavGraph.kt:45)에서 시작.
  - "마지막 연결 디바이스 주소"는 `BluetoothRepository.lastAddress`(BluetoothRepository.kt:71~72)에 메모리 변수로만 보관 → 프로세스 종료 시 휘발.
  - SharedPreferences/DataStore에 직전 디바이스 영속화 0건 (`grep -rn "getSharedPreferences\|DataStore" android/app/src/main/` 확인 시 본 흐름에 사용된 흔적 없음 — 추정).
- **사용자 영향**: 앱 재실행 시 항상 디바이스 선택 화면 → 1탭 더 필요. 사소하지만 일상 사용자에게는 마찰.

### [F-16] 위치 서비스(Location Services) OFF 시 스캔 실패 무안내 (Medium, 양쪽)

- **근거**:
  - Android 6~11에서는 BT 스캔에 위치 서비스(GPS) ON이 필요. Android 12+는 `neverForLocation` 사용 시 불필요하지만 본 앱은 미설정(F-08).
  - `BluetoothConnectionManager.kt:104~192`의 `startDiscovery()`는 `LocationManager.isProviderEnabled`/`isLocationEnabled` 체크 0건 (`grep -n "LocationManager\|isLocationEnabled" BluetoothConnectionManager.kt` → 0건).
  - 결과: 위치 OFF인 폰에서 스캔 시작은 되지만 결과 0개로 끝남. 사용자는 "주변에 새 기기가 없습니다"(DeviceSelectionScreen.kt:199)만 보고 원인 파악 불가.
- **사용자 영향**: F-01과 결합하여 "어디로 가야 할지 모르는" 두 번째 막다른 길.

### [F-17] 한국어 카피 톤 일관성 부족 (Low, UX/i18n)

- **근거**:
  - 같은 화면 내에서 톤이 섞임:
    - 명령조 + 존댓말: "스캔을 시작해주세요"(196~197)
    - 단순 진술: "스캔 중..."(173)
    - 명사형: "페어링된 디바이스"(121)
    - 변명조: "연결에 실패했습니다. 다시 시도해 주세요."(130)
  - 빈 상태/에러 카피는 사용자 행동 유도형(call-to-action)이 일관되어야 하나, 본 앱은 메시지·동사가 섞임.
- **사용자 영향**: 약한 신뢰감. CRITICAL은 아니나 첫인상 영향.

### [F-18] BluetoothAdapter null(BT 미지원 단말) 처리 누락 (Low, 안정성)

- **근거**:
  - `MainActivity.kt:94~98`에서 `bluetoothAdapter`가 null일 수 있음(에뮬레이터/일부 태블릿). `chatViewModel.setBluetoothEnabled(false)`로 처리는 하지만, `BluetoothDisabledMessage`가 보여지고 끝남(DeviceSelectionScreen.kt:106~110).
  - "이 기기는 블루투스를 지원하지 않습니다"(BT 영구 미지원) vs "지금 BT가 꺼져 있습니다"(켜면 됨)의 분기 없음.
  - `<uses-feature android:name="android.hardware.bluetooth" android:required="true"/>` 선언도 없음(AndroidManifest.xml 전체) → Play Store 필터 미적용.
- **사용자 영향**: 미지원 기기 사용자가 "BT 켜라"는 메시지를 보고 혼란.

---

## 5. 개선 제안 (구체적 코드 변경 방향)

각 제안은 "어떤 파일의 어떤 함수/컴포저블을 어떻게"의 형태로 기술. 코드 수정은 별도 PR에서.

### S-01 (F-01, F-02 대응): 빈 상태에 시스템 페어링 인텐트 + 디바이스 이름 안내 카드 추가

- **대상**: `android/app/src/main/java/com/emotionalchat/ui/screens/DeviceSelectionScreen.kt`
- **변경 위치**: `else if (devices.isEmpty() && discovered.isEmpty())` 빈 상태 분기(현재 182~210)
- **변경 내용**:
  - 기존 1버튼 ([스캔하기])을 다음 3-step 카드로 리팩토링:
    1. "1. RPi 디바이스 전원 켜기" — 이미지/아이콘만
    2. "2. EmotionalChat 디바이스 페어링" — `[시스템 설정에서 페어링하기]` 버튼 → `context.startActivity(Intent(Settings.ACTION_BLUETOOTH_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))`
    3. "3. 페어링 후 이 화면으로 돌아오기" — `[새로고침]` 강조 버튼 (기존 TopAppBar 아이콘과 별도, 하단에 큰 버튼)
  - 보조 옵션: `[주변 기기 스캔]` 버튼은 더 작게 secondary로 배치(고급 사용자용).
  - 디바이스 이름 안내: "페어링할 디바이스 이름은 보통 `EmotionalChat`(또는 `raspberrypi-XX`) 입니다" 부제 추가. 정확한 이름은 `BuildConfig` 또는 `Constants.kt`에 `EXPECTED_PEER_NAME` 상수로 노출.
- **추가**: `NoDevicesMessage` 죽은 코드는 신규 `EmptyOnboardingCard()`로 통합·교체(F-12).

### S-02 (F-03, F-14 대응): 권한 거부/영구거부 회복 흐름 + 사전 설명 다이얼로그

- **대상**: `MainActivity.kt`, `BluetoothPermissionHelper.kt`, `DeviceSelectionScreen.kt`
- **변경 내용**:
  - `BluetoothPermissionHelper`에 `shouldShowRationale(activity: Activity): Boolean`, `isPermanentlyDenied(activity: Activity): Boolean` 추가. 후자는 "거부됐는데 rationale도 false"로 판정.
  - `MainActivity.requestBluetoothPermissions()`(153)에서 `shouldShowRationale==true`면 사전 설명 다이얼로그(`AlertDialog`/Compose `Dialog`) 표시 후 권한 요청.
  - `permissionLauncher` 콜백(71~86)에서 `allGranted==false`면:
    - `isPermanentlyDenied==true` → DeviceSelectionScreen에 "권한이 영구 거부되었습니다. 시스템 설정에서 권한을 허용해 주세요" 카드 + `[설정 열기]` 버튼 → `Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS).setData(Uri.parse("package:$packageName"))`.
    - `isPermanentlyDenied==false` → 사전 설명 다이얼로그 후 재요청 가능 카드.
  - ChatViewModel에 `permissionState: StateFlow<PermissionState>` 추가(`Granted`/`Denied`/`PermanentlyDenied`/`Unknown`)하여 UI에서 분기.

### S-03 (F-04 대응): BT OFF 시 [블루투스 켜기] 버튼

- **대상**: `DeviceSelectionScreen.kt:278~303` `BluetoothDisabledMessage`
- **변경 내용**:
  - 메시지 하단에 `Button` 추가 → `context.startActivity(Intent(BluetoothAdapter.ACTION_REQUEST_ENABLE).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))`.
  - Android 12+에서 `ACTION_REQUEST_ENABLE` 호출 시 `BLUETOOTH_CONNECT` 권한 필요 → 권한이 없으면 S-02 흐름으로 분기.
- **MainActivity 변경**: 기존 `bluetoothStateReceiver`(46~69)는 그대로 유지. ON 전환 감지되면 `loadPairedDevices()` 자동 호출(현재는 단순 `setBluetoothEnabled(true)`만 함, 51~54).

### S-04 (F-05 대응): onResume 자동 새로고침 + 페어링 변화 BroadcastReceiver

- **대상**: `MainActivity.kt`
- **변경 내용**:
  - `override fun onResume()` 추가:
    - `if (BluetoothPermissionHelper.hasAllPermissions(this)) chatViewModel.loadPairedDevices()`
  - `bondStateReceiver = BroadcastReceiver { ... }` 추가 → `BluetoothDevice.ACTION_BOND_STATE_CHANGED` 수신 시 `chatViewModel.loadPairedDevices()`. `onCreate`에서 `IntentFilter(BluetoothDevice.ACTION_BOND_STATE_CHANGED)`로 등록, `onDestroy`에서 unregister.
  - 또한 `bluetoothStateReceiver`(46)에서 `STATE_ON`(51) 시 `chatViewModel.loadPairedDevices()`도 호출(현재 누락).
- **결과**: 사용자가 시스템 설정에서 페어링하고 복귀하면 자동 갱신.

### S-05 (F-06 대응): 연결 실패 원인별 메시지

- **대상**: `BluetoothRepository.kt:317~349`, `IBluetoothRepository.kt:292~297`(ConnectionState enum 확장 또는 별도 ErrorReason 추가), `ChatViewModel.kt:439~452`, `DeviceSelectionScreen.kt:127~136`
- **변경 내용**:
  - `ConnectionState`를 `sealed class`로 변경 또는 별도 `connectionErrorReason: StateFlow<ConnectionErrorReason?>` 추가:
    - `BluetoothOff`, `PermissionDenied`, `BondLost`, `RfcommServerUnavailable`(서버 미가동 추정), `Timeout`, `Unknown(message)`.
  - `BluetoothConnectionManager.connect()`(240~369)에서 catch 블록의 예외 타입/메시지를 분류해 `ConnectionErrorReason`으로 매핑. 서버 미가동의 가장 흔한 신호는 "Connection refused"/"Service discovery failed"; 페어링 끊김은 "read failed, socket might closed"에서 BOND_NONE 동시 검사.
  - DeviceSelectionScreen에서 ERROR 시 reason별 카피:
    - `RfcommServerUnavailable` → "RPi 디바이스의 전원과 서버가 켜져 있는지 확인해 주세요"
    - `BondLost` → "페어링이 해제되었습니다. 시스템 설정에서 다시 페어링해 주세요" + [설정 열기] 버튼
    - 기타 → 현재 카피 유지.
  - 또한 ERROR 텍스트 위치(127~136)를 `devices.isNotEmpty()` 분기 안이 아니라 `Scaffold` 최상단(또는 Snackbar)으로 이동하여 discovered 리스트에서 실패해도 노출되도록.

### S-06 (F-07, F-13 대응): 로딩 상태 분리

- **대상**: `ChatViewModel.kt:90~96`, `DeviceSelectionScreen.kt:106~234`
- **변경 내용**:
  - `_pairedDevicesLoadState: MutableStateFlow<LoadState> = ...` 추가. `LoadState = Idle / Loading / Loaded / Error`.
  - `loadPairedDevices()` 시작 시 Loading, 완료 시 Loaded(devices). Error는 SecurityException 등.
  - DeviceSelectionScreen에서 `Loading`이면 CircularProgressIndicator + "디바이스 목록 불러오는 중..." 카드 표시. 이렇게 하면 "권한 응답 대기 중"과 "정말 0개"가 시각적으로 분리됨.

### S-07 (F-08 대응): Manifest의 BLUETOOTH_SCAN에 `neverForLocation` + 위치 권한 분리

- **대상**: `AndroidManifest.xml:7~9`
- **변경 내용**:
  ```xml
  <uses-permission android:name="android.permission.BLUETOOTH_SCAN"
      android:usesPermissionFlags="neverForLocation"
      tools:targetApi="31"/>
  <uses-permission android:name="android.permission.ACCESS_FINE_LOCATION"
      android:maxSdkVersion="30"/>
  ```
- **`BluetoothPermissionHelper.getRequiredPermissions()`** (24~40):
  - API 31+ 분기에서 `ACCESS_FINE_LOCATION` 제거.
  - API 30 이하만 FINE_LOCATION 요구.
- **결과**: 12+ 사용자에게 위치 권한 요청 안 함 → 거부율 감소.

### S-08 (F-09 대응): 미페어링 발견 기기 → 명시적 페어링 흐름

- **대상**: `BluetoothConnectionManager.kt:240~369`, `ChatViewModel.kt:440~452`, `DeviceSelectionScreen.kt:213~221`
- **변경 내용**:
  - `connect(address)` 진입 시 `device.bondState`(BluetoothConnectionManager.kt:262)를 검사:
    - `BOND_BONDED` → 현재 흐름.
    - `BOND_NONE` → 다이얼로그 "이 기기를 먼저 페어링합니다. 잠시 후 페어링 요청이 표시됩니다" 표시 → `device.createBond()` 호출 → `ACTION_BOND_STATE_CHANGED` 수신 후 `BOND_BONDED` 전이 시 RFCOMM 연결 진행.
    - `BOND_BONDING` → 진행 중 메시지 표시.
  - DeviceCard 탭 콜백에서 ChatViewModel에 `connectWithBondCheck(address)` 추가.

### S-09 (F-11 대응): 첫 실행 온보딩 페이지

- **대상**: 신규 `android/app/src/main/java/com/emotionalchat/ui/screens/OnboardingScreen.kt`, `NavGraph.kt`, `MainActivity.kt`
- **변경 내용**:
  - `SharedPreferences("emotionalchat", MODE_PRIVATE).getBoolean("onboarding_done", false)` 검사.
  - false면 `startDestination = "onboarding"`, true면 `device_selection` (NavGraph.kt:45).
  - OnboardingScreen: 3페이지 페이저 — (1) RPi 소개 + 전원 켜기, (2) BT 페어링 가이드, (3) 권한 안내. 마지막 페이지에서 [시작하기] 탭 시 `onboarding_done=true` 저장 + 권한 요청 시작.

### S-10 (F-15 대응): 마지막 연결 디바이스 주소 영속화 + 자동 재연결

- **대상**: `BluetoothRepository.kt:71~72`, 신규 `data/repository/LastConnectionRepository.kt`
- **변경 내용**:
  - DataStore 또는 SharedPreferences에 `lastDeviceAddress` 저장. 연결 성공 시 update, 실패해도 유지.
  - DeviceSelectionScreen 진입 시 lastDeviceAddress 존재 + bondState==BONDED + BT enabled이면 "마지막 연결: EmotionalChat (AA:BB:..)" 카드를 최상단에 배치하고 자동 connect 시도(또는 [재연결] 버튼). 다른 디바이스 선택은 그 아래.
  - 첫 실행 시에는 비어있으므로 영향 없음.

### S-11 (F-10 대응): 알림 권한 + 포그라운드 서비스 (장기 과제)

- **대상**: `AndroidManifest.xml`, 신규 `BluetoothForegroundService`
- **변경 내용**:
  - `<uses-permission android:name="android.permission.POST_NOTIFICATIONS"/>` (API 33+).
  - 채팅 화면 진입 시 ForegroundService 시작 → BT 연결 유지·재연결 표시.
  - 첫 실행 시점에는 채팅 진입 후에만 적용되므로 본 보고서 범위 외. 별도 트래킹.

### S-12 (F-16 대응): 위치 서비스 OFF 감지 + 안내

- **대상**: `BluetoothConnectionManager.kt:104~192`, `ChatViewModel.kt:411~419`
- **변경 내용**:
  - `startDeviceScan()` 진입 시 `LocationManager.isLocationEnabled` 검사(API 28+) 또는 `LocationManagerCompat.isLocationEnabled`.
  - false이면 `_scanError: SharedFlow<String>`로 emit → DeviceSelectionScreen에서 Snackbar "주변 기기 스캔에는 위치 서비스가 필요합니다" + [위치 설정 열기] 버튼 → `Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS)`.
  - S-07 적용 후 API 31+에서는 무관해지므로 분기 조건도 함께.

### S-13 (F-17 대응): 카피 가이드라인 적용

- **대상**: `DeviceSelectionScreen.kt` 전체 카피
- **변경 내용**: 카피 톤을 "현재 상태 + 사용자 행동 유도형"으로 통일. 예:
  - "스캔 중..." → "주변 기기를 찾고 있어요"
  - "페어링된 디바이스" → "페어링된 기기 (탭하여 연결)"
  - "연결에 실패했습니다. 다시 시도해 주세요." → "연결에 실패했어요. RPi 전원이 켜져 있는지 확인하고 다시 시도해 주세요"
- 별도 `strings.xml` 도입 권장(현재는 컴포저블에 하드코딩) — i18n 대비.

### S-14 (F-18 대응): BT 미지원 단말 분기 + Manifest feature 선언

- **대상**: `AndroidManifest.xml`, `MainActivity.kt:94~98`, `DeviceSelectionScreen.kt`
- **변경 내용**:
  - `<uses-feature android:name="android.hardware.bluetooth" android:required="false"/>` (Tablet도 허용하기 위해 false 권장).
  - MainActivity에서 `bluetoothAdapter == null`이면 별도 ChatViewModel state(`isBluetoothSupported = false`) → DeviceSelectionScreen에서 "이 기기는 블루투스를 지원하지 않습니다" 전용 화면(닫기 버튼만).

---

## 6. 우선순위 매트릭스

| # | 이슈 | 심각도 | 분류 | 추정 작업량 | 의존 |
|---|------|-------|------|------------|------|
| F-01 | 빈 상태 시스템 설정 인텐트 부재 | Critical | UX | M | — |
| F-02 | 페어링 디바이스 이름 미고지 | Critical | UX | S | F-01과 함께 |
| F-03 | 권한 거부/영구거부 회복 경로 | Critical | 양쪽 | M | — |
| F-11 | 온보딩 가이드 부재 | High | UX | L | F-01,F-02 |
| F-04 | BT OFF 시 켜기 버튼 부재 | High | UX | S | — |
| F-05 | onResume / 페어링 변화 자동 갱신 | High | 안정성 | S | — |
| F-06 | 연결 실패 메시지 진단성 | High | UX | M | BT 내부 분류와 결합 |
| F-07 | 권한·UI 마운트 race / 로딩 상태 부재 | Medium | 안정성 | S | — |
| F-08 | BLUETOOTH_SCAN neverForLocation | Medium | UX/안정성 | S | — |
| F-09 | 미페어링 기기 자동 페어링 흐름 | Medium | 양쪽 | M | — |
| F-13 | BT OFF 시 새로고침 버튼 무력 | Medium | 양쪽 | S | F-04와 통합 |
| F-14 | 권한 사전 설명 부재 | Medium | UX | S | F-03과 함께 |
| F-16 | 위치 서비스 OFF 무안내 | Medium | 양쪽 | S | F-08 적용 후 일부 해소 |
| F-10 | 알림 권한/ForegroundService | Low | 안정성 | M | 채팅 흐름 보고서와 결합 |
| F-12 | NoDevicesMessage 죽은 코드 | Low | UX | S | F-01과 함께 |
| F-15 | 마지막 디바이스 영속화 | Low | 안정성 | S | — |
| F-17 | 카피 톤 일관성 | Low | UX/i18n | S | strings.xml 도입 |
| F-18 | BT 미지원 단말 분기 | Low | 안정성 | S | — |

**작업량**: S = 0.5d 이내, M = 1~2d, L = 3d+.

**권장 마일스톤**:
- M1 (Critical 해소): F-01, F-02, F-03, F-04, F-08 → S-01, S-02, S-03, S-07
- M2 (안정성·발견성): F-05, F-06, F-07, F-13, F-14, F-16 → S-04, S-05, S-06, S-12
- M3 (온보딩·정리): F-09, F-11, F-12, F-15, F-17, F-18 → S-08~S-14

---

## 7. 다른 관점 보고서로의 핸드오프

본 보고서는 "첫 실행 UX와 진입 흐름"의 표면만 다루며, 다음 영역은 **명시적으로 다른 관점 보고서에 위임**:

- **[관점 2 추정: 서버측 페어링/RFCOMM 가용성]**:
  - RPi 측이 SPP/RFCOMM 채널을 어느 시점에 listen하는지, 페어링 모드(discoverable) 자동 진입 여부, 디바이스 이름(`EmotionalChat`)이 BlueZ 측에 어떻게 설정되는지.
  - 본 보고서 F-06의 "RfcommServerUnavailable" 분류 정확도는 서버측 동작 확정 후 보강 필요.
- **[관점 3 추정: BT 내부 연결 로직 — Secure/Insecure/Reflection 폴백 안정성]**:
  - `BluetoothConnectionManager.kt:271~344`의 3단계 폴백은 본 보고서 범위 외(호출 표면만 인용). 폴백 단계별 실패 메시지를 사용자 카피에 어떻게 매핑할지(S-05)는 관점 3 보고서와 통합 필요.
- **[관점 4 추정: 설정/Wi-Fi/메모리/비용 화면 UX]**:
  - 채팅·설정·메모리·비용 화면의 첫 진입 UX는 본 보고서에서 다루지 않음. SettingsScreen 진입 후 첫 사용자에게 보이는 Wi-Fi 카드가 빈 상태일 때의 처리는 별도 검토 필요.
- **[공통: ChatScreen 연결 끊김 처리]**:
  - 채팅 중 BT 끊김 시 ChatScreen의 사용자 안내(`ChatScreen.kt`)는 본 보고서에서 분석하지 않음. F-10(ForegroundService)과 함께 다른 관점 보고서가 다룰 영역.

---

## 8. 끝맺음

핵심 메시지: **"새 폰 + RPi 미페어링" 사용자가 앱 안에서 채팅 화면까지 도달하는 자력 경로가 사실상 없다.** 가장 큰 결함 3가지는

1. F-01/F-02 — 어디서 무엇을 페어링해야 하는지 안내 부재
2. F-03 — 권한 거부 후 회복 불가
3. F-11 — 온보딩 자체 부재

이 셋만 해결되어도 첫 실행 진입률이 크게 개선될 것으로 예상됨(추정). 기술적 보강(F-04~F-09, F-13~F-16)은 1주 내 작업 가능 규모이고, 위 Critical 3건은 디자인 검토를 거쳐 2주 사이클로 처리 권장.

본 보고서는 코드 인용 기반이며, 실제 사용자 행동 검증(M1 적용 후)은 `devtools-mcp-testing` 또는 Mobile MCP를 통한 E2E 시나리오(CLAUDE.md TC-01, TC-02)로 별도 보강 필요.
