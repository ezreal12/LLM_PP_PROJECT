# Android Wi-Fi 기능 구현 플랜 (A1 + A2 + A3 병렬)

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** MASTER-PLAN의 Wi-Fi 스캔·연결·실시간 피드백 기능을 Android 앱에 구현한다.

**Architecture:** 3개 레이어(데이터/통신, ViewModel, UI)를 병렬 서브에이전트로 동시 구현. 각 에이전트는 MASTER-PLAN 프로토콜 계약을 Single Source of Truth로 사용하며, Mock/Preview 임시 데이터 클래스를 생성하지 않는다.

**Tech Stack:** Kotlin, Jetpack Compose, kotlinx.serialization, Coroutines Flow, JUnit4

**제약 사항:** Mock/Preview 임시 데이터 클래스 작성 엄격히 금지. 모든 레이어가 A1의 실제 타입을 직접 import.

---

## Agent 1: A1 — 데이터 + 통신 레이어

### 참조 문서
`docs/plans/wifi-feature-2026-03-09/A1-data-protocol-layer.md`

### 담당 파일
| 파일 | 경로 | 작업 |
|------|------|------|
| BtMessage.kt | `android/app/src/main/java/com/emotionalchat/data/model/BtMessage.kt` | 수정 (150→~220줄) |
| IBluetoothRepository.kt | `android/app/src/main/java/com/emotionalchat/bluetooth/IBluetoothRepository.kt` | 수정 (91→~120줄) |
| MessageProtocol.kt | `android/app/src/main/java/com/emotionalchat/bluetooth/MessageProtocol.kt` | 수정 (126→~190줄) |
| BluetoothRepository.kt | `android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt` | 수정 (720→~800줄) |
| MockBluetoothRepository.kt | `android/app/src/test/java/com/emotionalchat/bluetooth/MockBluetoothRepository.kt` | 수정 (88→~200줄) |
| WifiProtocolTest.kt | `android/app/src/test/java/com/emotionalchat/bluetooth/WifiProtocolTest.kt` | 신규 (~280줄) |

### 작업 순서
1. BtMessage.kt: WifiNetwork 데이터 클래스 + OutgoingMessage 서브클래스 2개 + IncomingMessage 서브클래스 4개 + fromJson() 확장
2. IBluetoothRepository.kt: 4개 Wi-Fi Flow + 2개 메서드 추가
3. MessageProtocol.kt: serialize() Wi-Fi 발신 + deserialize() Wi-Fi 수신 추가
4. BluetoothRepository.kt: Flow 선언 + processIncomingMessage() 분기 + send 메서드 구현
5. MockBluetoothRepository.kt: 신규 인터페이스 구현 + simulate* 헬퍼 추가
6. WifiProtocolTest.kt: 직렬화/역직렬화 테스트 전체

---

## Agent 2: A2 — ViewModel 레이어

### 참조 문서
`docs/plans/wifi-feature-2026-03-09/A2-viewmodel-layer.md`

### 담당 파일
| 파일 | 경로 | 작업 |
|------|------|------|
| SettingsViewModel.kt | `android/app/src/main/java/com/emotionalchat/viewmodel/SettingsViewModel.kt` | 수정 (143→~270줄) |
| SettingsViewModelTest.kt | `android/app/src/test/java/com/emotionalchat/viewmodel/SettingsViewModelTest.kt` | 수정 (171→~510줄) |

### 작업 내용
1. SettingsViewModel.kt: Wi-Fi 상태 프로퍼티 4개 + init collect 코루틴 4개 + public 함수 3개 + handleWifiStatus() + WifiConnectPhase sealed class
2. SettingsViewModelTest.kt: setUp() 변경 없이 기존 MockBluetoothRepository 사용 + Wi-Fi 테스트 20개 추가

### 제약
- 임시 WifiMockBluetoothRepository 서브클래스 금지
- A1이 업데이트하는 MockBluetoothRepository를 직접 사용
- IncomingMessage.WifiDeviceInfo 등 실제 타입 직접 import

---

## Agent 3: A3 — UI 레이어

### 참조 문서
`docs/plans/wifi-feature-2026-03-09/A3-ui-layer.md`

### 담당 파일
| 파일 | 경로 | 작업 |
|------|------|------|
| SettingsScreen.kt | `android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt` | 수정 (522→~557줄) |
| WifiComponents.kt | `android/app/src/main/java/com/emotionalchat/ui/screens/WifiComponents.kt` | 신규 (~580줄) |

### 작업 내용
1. WifiComponents.kt: 6개 Composable 컴포넌트 (WifiStatusCard, WifiScanButton, WifiNetworkList, WifiNetworkCard, WifiConnectDialog, WifiConnectProgress) + 헬퍼 함수
2. SettingsScreen.kt: 시그니처 확장 + 네트워크 섹션 교체

### 제약
- WifiComponents.kt 상단에 임시 데이터 클래스 정의 금지
- `com.emotionalchat.data.model.IncomingMessage.WifiDeviceInfo` 등 실제 타입 직접 import
- `com.emotionalchat.data.model.WifiNetwork` 직접 import
- Preview 함수에서도 실제 타입 사용 (Preview 데이터 상수는 실제 타입으로 생성)
- `com.emotionalchat.viewmodel.WifiConnectPhase` 직접 import

---

## 통합 검증 체크리스트

### 프로토콜 일치
- [ ] JSON 필드명 snake_case ↔ Kotlin camelCase 매핑 정확
- [ ] phase 값 8개 전부 처리 (scanning/connecting/authenticating/obtaining_ip/testing_internet/connected/failed/disconnected)
- [ ] error_code 값 7개 전부 처리

### 파일 제한
- [ ] 모든 파일 600줄 이하
- [ ] BluetoothRepository.kt 초과 시 Wi-Fi 메서드 분리

### 테스트
- [ ] WifiProtocolTest 전체 통과
- [ ] SettingsViewModelTest 기존 + 신규 전체 통과
- [ ] 빌드 오류 없음
