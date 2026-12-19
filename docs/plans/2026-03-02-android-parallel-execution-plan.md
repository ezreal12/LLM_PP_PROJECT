# Android 4-Team Parallel Execution Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:dispatching-parallel-agents to implement this plan.

**Goal:** 감성형 캐릭터 채팅 서비스 Android 앱을 4개 서브팀 에이전트로 병렬 개발한다.

**Architecture:** Phase 0에서 공유 인프라(인터페이스, 데이터 모델, 빌드 설정)를 구축한 후, 4개 독립 에이전트가 각자 담당 레이어를 병렬로 구현한다.

**Tech Stack:** Kotlin 2.0.21, Jetpack Compose, Material3, Navigation Compose, kotlinx.serialization, Coroutines, Android Bluetooth API

---

## Phase 0: Foundation Setup (사전 준비 - 메인 에이전트)

### 0-1. 프로젝트 재구성
- namespace을 `com.emotionalchat`로 변경
- kotlinx.serialization, navigation-compose, coroutines-test 등 의존성 추가
- AndroidManifest.xml 블루투스 퍼미션 추가

### 0-2. 공유 인터페이스 생성
- `IBluetoothRepository.kt` - BT 통신 추상화 (Teams C, D용)
- `IMessageProtocol.kt` - 메시지 직렬화 추상화 (Team B용)
- `ConnectionState`, `SettingAck`, `BluetoothError`, `BluetoothDeviceInfo` 등 공유 타입

### 0-3. 데이터 모델 생성
- `ChatMessage.kt` - 채팅 메시지
- `AppSettings.kt` - 앱 설정값
- `DeviceStatus.kt` - 디바이스 상태
- `BtMessage.kt` - BT 메시지 (OutgoingMessage, IncomingMessage)
- `Settings.kt` - 간단한 설정 래퍼

### 0-4. 테스트 인프라
- `MockBluetoothRepository.kt` - Teams C, D 공통 Mock
- `MockMessageProtocol.kt` - Team B용 Mock

---

## Phase 1: Parallel Development (4개 에이전트 동시 실행)

### Agent A: Data/Protocol Team
**담당 파일:**
- `bluetooth/MessageProtocol.kt` (IMessageProtocol 구현)
- `data/repository/ChatRepository.kt`
- 관련 테스트 파일

**Tasks:**
1. MessageProtocol 직렬화 구현 + 테스트
2. MessageProtocol 역직렬화 구현 + 테스트
3. ChatRepository 구현 + 테스트

### Agent B: Bluetooth Team
**담당 파일:**
- `bluetooth/BluetoothService.kt`
- `bluetooth/BluetoothRepository.kt`
- 관련 테스트 파일

**Tasks:**
1. BluetoothService 연결/메시지 관리 구현 + 테스트
2. BluetoothRepository IBluetoothRepository 구현 + 테스트

### Agent C: Settings UI Team
**담당 파일:**
- `data/repository/SettingsRepository.kt`
- `viewmodel/SettingsViewModel.kt`
- `ui/screens/SettingsScreen.kt`
- 관련 테스트 파일

**Tasks:**
1. SettingsRepository 구현 + 테스트
2. SettingsViewModel 구현 + 테스트
3. SettingsScreen Compose UI 구현

### Agent D: Chat UI Team
**담당 파일:**
- `viewmodel/ChatViewModel.kt`
- `ui/screens/ChatScreen.kt`
- `ui/screens/MainScreen.kt`
- `ui/components/ChatBubble.kt`
- `ui/components/ConnectionStatus.kt`
- `navigation/NavGraph.kt`
- 관련 테스트 파일

**Tasks:**
1. ChatViewModel 구현 + 테스트
2. ChatBubble, ConnectionStatus 컴포넌트 구현
3. ChatScreen, MainScreen UI 구현
4. NavGraph 네비게이션 설정

---

## Phase 2: Integration (통합)
- 4개 에이전트 결과 통합
- 충돌 해결
- 전체 빌드 확인
