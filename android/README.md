# 감성 캐릭터 채팅 - Android 앱

라즈베리파이(RPi)에서 실행되는 AI 감성 채팅 서버에 블루투스로 연결하여,
캐릭터와 대화하는 Android 앱입니다.

---

## 목차

1. [앱 개요](#앱-개요)
2. [빌드 및 설치](#빌드-및-설치)
3. [앱 화면 구성](#앱-화면-구성)
4. [사용법: 채팅 화면](#사용법-채팅-화면)
5. [사용법: 설정 화면](#사용법-설정-화면)
6. [블루투스 연결 흐름](#블루투스-연결-흐름)
7. [통신 프로토콜](#통신-프로토콜)
8. [현재 제한사항 및 향후 계획](#현재-제한사항-및-향후-계획)
9. [아키텍처](#아키텍처)
10. [테스트](#테스트)
11. [문제 해결](#문제-해결)

---

## 앱 개요

| 항목 | 내용 |
|------|------|
| **앱 이름** | 감성 캐릭터 채팅 |
| **패키지** | `com.emotionalchat` |
| **최소 SDK** | Android 8.0 (API 26) |
| **타겟 SDK** | Android 15 (API 35) |
| **언어** | Kotlin |
| **UI 프레임워크** | Jetpack Compose + Material3 |
| **아키텍처** | MVVM (ViewModel + StateFlow) |
| **통신** | Bluetooth RFCOMM/SPP (JSON + 개행 프로토콜) |

### 주요 기능

| 기능 | 설명 |
|------|------|
| **텍스트 채팅** | 캐릭터에게 텍스트 메시지를 보내고 AI 응답을 받음 |
| **감정 표현** | 캐릭터 응답에 감정 이모지 표시 (😄😢😠 등) |
| **마이크 제어** | RPi의 마이크 ON/OFF 원격 제어 |
| **설정 관리** | 25개 설정 항목을 앱에서 실시간 변경 |
| **디바이스 동기화** | RPi에서 현재 설정을 불러오기 |
| **자동 재연결** | 연결 끊김 시 지수 백오프로 자동 재연결 (2초→30초, 최대 10회) |
| **Heartbeat** | 서버 ping에 자동 pong 응답으로 연결 상태 유지 |

---

## 빌드 및 설치

### 요구사항

- Android Studio Hedgehog 이상
- JDK 17
- Android SDK 35
- Kotlin 2.0+

### 빌드

```bash
cd android

# 디버그 빌드
./gradlew assembleDebug

# APK 위치
# app/build/outputs/apk/debug/app-debug.apk
```

### 디바이스에 설치

```bash
# USB 연결된 디바이스에 직접 설치
./gradlew installDebug

# 또는 adb로 직접 설치
adb install app/build/outputs/apk/debug/app-debug.apk
```

### 테스트 실행

```bash
# 단위 테스트 (157개)
./gradlew test
```

---

## 앱 화면 구성

앱은 **3개의 화면**으로 구성됩니다.

```
┌──────────────────────────────────────┐
│      디바이스 선택 화면 (시작)          │
│                                      │
│  📱 블루투스 디바이스 연결              │
│                                      │
│  ┌─ 페어링된 디바이스 ──────────────┐ │
│  │  📶 EmotionalChat               │ │  ← 터치하여 연결
│  │     AA:BB:CC:DD:EE:FF           │ │
│  │  📶 Other Device                │ │
│  │     11:22:33:44:55:66           │ │
│  └─────────────────────────────────┘ │
│                                      │
│  ⚠️ 디바이스가 보이지 않나요?          │
│  시스템 설정에서 먼저 페어링하세요       │
│                                      │
│  [ 🔄 새로고침 ]                       │
└──────────────────────────────────────┘
          │
          │ 디바이스 선택 → 연결 성공
          ▼
┌──────────────────────────────────────┐
│         채팅 화면 (메인)               │
│                                      │
│  ● 연결 안됨                    ⚙️    │  ← 상단 바 (연결 상태 + 설정 버튼)
│                                      │
│                                      │
│                      ┌──────────┐    │
│                      │ 안녕하세요 │    │  ← 사용자 메시지 (파란색, 우측)
│                      └──────────┘    │
│                              15:30   │
│  ┌──────────────────────┐            │
│  │ 😄 안녕! 반가워~      │            │  ← 캐릭터 응답 (회색, 좌측 + 감정)
│  └──────────────────────┘            │
│  15:30                               │
│                                      │
│  🎤  [메시지를 입력하세요    ]  ▶️     │  ← 하단 입력 바
└──────────────────────────────────────┘
          │
          │ ⚙️ 버튼 클릭
          ▼
┌──────────────────────────────────────┐
│  ←  설정                             │
│                                      │
│  ┌─ 네트워크 ──────────────────────┐ │
│  │  Wi-Fi SSID: [          ]       │ │
│  │  Wi-Fi 비밀번호: [●●●●●●]      │ │
│  └─────────────────────────────────┘ │
│  ┌─ 캐릭터 ────────────────────────┐ │
│  │  캐릭터 이름: [미유      ]      │ │
│  │  사용자 닉네임: [홍길동  ]      │ │
│  └─────────────────────────────────┘ │
│  ┌─ API 설정 ──────────────────────┐ │
│  │  OpenRouter API 키: [●●●●●●●]  │ │
│  │  LLM 모델: [claude-3-haiku]    │ │
│  │  ...                            │ │
│  └─────────────────────────────────┘ │
│  ┌─ AI 모델 ───────────────────────┐ │
│  │  창의성 (Temperature)  ━━━● 0.8 │ │
│  │  최대 응답 토큰       ━━━● 500  │ │
│  └─────────────────────────────────┘ │
│  ┌─ 음성 합성 (TTS) ──────────────┐ │
│  │  TTS 모델: [sona_speech_2]     │ │
│  │  TTS 속도           ━━━● 1.0   │ │
│  │  ...                            │ │
│  └─────────────────────────────────┘ │
│  ┌─ 음성 인식 (STT) ──────────────┐ │
│  │  인식 언어: [ko]               │ │
│  │  VAD 민감도         ━━━● 2     │ │
│  │  ...                            │ │
│  └─────────────────────────────────┘ │
│  ┌─ 대화 설정 ─────────────────────┐ │
│  │  선제 대화          [ON ●]      │ │  ← 스위치 토글
│  │  침묵 타임아웃      ━━━● 60초   │ │
│  │  ...                            │ │
│  └─────────────────────────────────┘ │
│                                      │
│  [ 저장 ]    [ 디바이스에서 로드 ]     │  ← 하단 버튼
└──────────────────────────────────────┘
```

---

## 사용법: 채팅 화면

채팅 화면은 앱 시작 시 가장 먼저 표시되는 **메인 화면**입니다.

### 연결 상태 표시 (좌측 상단)

| 표시 | 상태 | 의미 |
|------|------|------|
| 🔴 연결 안됨 | `DISCONNECTED` | 블루투스 미연결 |
| 🟡 연결 중... | `CONNECTING` | 연결 시도 중 |
| 🟢 대기 중 | `CONNECTED` | 연결 완료, RPi 상태 표시 |
| 🔴 오류 | `ERROR` | 연결 오류 |

연결된 상태에서는 RPi 디바이스의 현재 상태가 표시됩니다:
- **대기 중** — 입력 대기
- **듣는 중** — 마이크로 음성 수신 중
- **처리 중** — 음성 텍스트 변환 중
- **생각 중** — AI 응답 생성 중
- **말하는 중** — TTS 음성 출력 중

### 메시지 보내기

1. 하단 텍스트 입력 필드를 터치합니다
2. 메시지를 입력합니다 (최대 3줄)
3. 우측 **▶️ 전송 버튼**을 터치합니다
4. 메시지가 파란색 말풍선으로 화면 우측에 표시됩니다
5. RPi 연결 시, AI 캐릭터의 응답이 회색 말풍선으로 좌측에 표시됩니다

> **참고:** 블루투스 미연결 상태에서도 메시지 입력과 전송 UI는 동작합니다.
> 실제 AI 응답을 받으려면 RPi 서버가 실행 중이고 블루투스로 연결되어야 합니다.

### 캐릭터 응답의 감정 표현

캐릭터 응답 앞에 감정 이모지가 표시됩니다:

| 감정 | 이모지 | 예시 |
|------|--------|------|
| neutral | 😐 | 😐 음, 그렇구나. |
| happy | 😄 | 😄 와, 정말 좋다! |
| sad | 😢 | 😢 그건 좀 슬프네... |
| angry | 😠 | 😠 그건 아니지! |
| surprised | 😲 | 😲 진짜? 대박! |
| worried | 😟 | 😟 괜찮아? |

### 마이크 제어 (좌측 하단)

- **🎤 파란색**: 마이크 켜짐 — RPi가 음성을 듣고 있음
- **🎤 회색 (사선)**: 마이크 꺼짐
- 터치하면 RPi에 마이크 ON/OFF 명령을 전송합니다

> **참고:** 마이크 상태는 RPi 서버의 실제 상태를 반영합니다.
> 블루투스 미연결 시에는 마이크 상태가 변경되지 않습니다.

### 설정 화면으로 이동

- 우측 상단의 **⚙️ 톱니바퀴** 아이콘을 터치합니다

---

## 사용법: 설정 화면

설정 화면에서는 RPi 서버의 모든 설정을 원격으로 변경할 수 있습니다.

### 화면 구조

설정은 **7개 섹션**으로 분류되어 있으며, 스크롤하여 모든 항목을 확인할 수 있습니다.

### 섹션 1: 네트워크

RPi의 Wi-Fi 연결 설정입니다.

| 항목 | 타입 | 설명 |
|------|------|------|
| Wi-Fi SSID | 텍스트 | 연결할 Wi-Fi 네트워크 이름 |
| Wi-Fi 비밀번호 | 패스워드 | Wi-Fi 비밀번호 (●●● 마스킹 표시) |

### 섹션 2: 캐릭터

대화 상대 캐릭터와 사용자 정보입니다.

| 항목 | 타입 | 설명 | 예시 |
|------|------|------|------|
| 캐릭터 이름 | 텍스트 | AI 캐릭터의 이름 | 미유, Luna |
| 사용자 닉네임 | 텍스트 | 사용자를 부를 호칭 | 홍길동 |

### 섹션 3: API 설정

외부 API 연동 설정입니다.

| 항목 | 타입 | 설명 |
|------|------|------|
| OpenRouter API 키 | 패스워드 | LLM API 호출용 키 (필수) |
| LLM 모델 | 텍스트 | 사용할 AI 모델 (기본: anthropic/claude-3-haiku) |
| Whisper API 키 | 패스워드 | 음성 인식(STT) API 키 |
| Supertone API 키 | 패스워드 | 음성 합성(TTS) API 키 |
| TTS 음성 ID | 텍스트 | Supertone 음성 ID |

### 섹션 4: AI 모델

AI 응답 생성 파라미터입니다.

| 항목 | 타입 | 범위 | 기본값 | 설명 |
|------|------|------|--------|------|
| 창의성 (Temperature) | 슬라이더 | 0.0 ~ 1.0 | 0.8 | 높을수록 다양한 응답 |
| 최대 응답 토큰 | 슬라이더 | 100 ~ 4000 | 500 | 응답 최대 길이 |

### 섹션 5: 음성 합성 (TTS)

캐릭터 음성 출력 설정입니다.

| 항목 | 타입 | 범위 | 기본값 | 설명 |
|------|------|------|--------|------|
| TTS 모델 | 텍스트 | — | sona_speech_2 | 음성 합성 모델 |
| 기본 음성 스타일 | 텍스트 | — | neutral | 기본 감정 스타일 |
| TTS 속도 | 슬라이더 | 0.5 ~ 2.0 | 1.0 | 말하는 속도 |
| TTS 음높이 | 슬라이더 | -12 ~ 12 | 0 | 음높이 조절 |
| 음정 변화폭 | 슬라이더 | 0.0 ~ 2.0 | 1.0 | 억양 변화 정도 |

### 섹션 6: 음성 인식 (STT)

마이크 음성 인식 설정입니다.

| 항목 | 타입 | 범위 | 기본값 | 설명 |
|------|------|------|--------|------|
| 인식 언어 | 텍스트 | — | ko | 음성 인식 언어 코드 |
| VAD 민감도 | 슬라이더 | 0 ~ 3 | 2 | 음성 활동 감지 민감도 (높을수록 민감) |
| 무음 판단 시간 | 슬라이더 | 300 ~ 2000ms | 800ms | 말 끝난 것으로 판단할 무음 시간 |
| 최대 녹음 시간 | 슬라이더 | 5 ~ 120초 | 30초 | 한 번에 녹음할 최대 시간 |

### 섹션 7: 대화 설정

대화 동작 관련 설정입니다.

| 항목 | 타입 | 범위 | 기본값 | 설명 |
|------|------|------|--------|------|
| 선제 대화 | 스위치 | ON/OFF | ON | 캐릭터가 먼저 말 걸기 활성화 |
| 침묵 타임아웃 | 슬라이더 | 10 ~ 300초 | 60초 | 선제 대화 트리거 침묵 시간 |
| 선제 대화 최소 대기 | 슬라이더 | 10 ~ 300초 | 30초 | 선제 대화 최소 대기 시간 |
| 선제 대화 최대 대기 | 슬라이더 | 30 ~ 600초 | 120초 | 선제 대화 최대 대기 시간 |
| 단기 기억 대화 수 | 슬라이더 | 5 ~ 50 | 20 | AI에게 전달할 최근 대화 수 |
| 기억 추출 주기 | 슬라이더 | 3 ~ 20턴 | 5턴 | 장기 기억으로 저장할 주기 |
| 캐릭터 진화 주기 | 슬라이더 | 5 ~ 50턴 | 10턴 | 캐릭터 성격 진화 주기 |

### 저장 및 로드

설정 화면 하단에 2개의 버튼이 있습니다:

| 버튼 | 동작 |
|------|------|
| **저장** | 변경한 설정을 RPi 서버로 전송하여 즉시 적용 |
| **디바이스에서 로드** | RPi 서버의 현재 설정을 앱으로 불러오기 |

**설정 저장 흐름:**
1. 설정 항목을 변경합니다 (슬라이더, 텍스트, 스위치)
2. 화면 하단까지 스크롤합니다
3. **저장** 버튼을 터치합니다
4. 변경된 항목만 RPi 서버로 전송됩니다
5. 성공 시 "설정이 저장되었습니다" 메시지가 표시됩니다

**디바이스에서 로드 흐름:**
1. **디바이스에서 로드** 버튼을 터치합니다
2. RPi 서버에 설정 조회 요청을 전송합니다
3. 서버 응답을 받으면 앱의 모든 설정 항목이 서버 값으로 갱신됩니다

### 채팅 화면으로 돌아가기

- 좌측 상단의 **← 뒤로가기** 화살표를 터치합니다

---

## 블루투스 연결 흐름

### 전체 시스템 구성도

```
┌─────────────────┐          Bluetooth RFCOMM          ┌─────────────────┐
│   Android 앱     │ ◄──────────────────────────────► │  라즈베리파이     │
│                  │      JSON + "\n" 프로토콜          │                  │
│  • 채팅 화면     │                                    │  • AI 대화 엔진  │
│  • 설정 화면     │                                    │  • 음성 입출력   │
│  • 마이크 제어   │                                    │  • 캐릭터 진화   │
│  • 설정 변경     │                                    │  • 장기 기억     │
└─────────────────┘                                    └─────────────────┘
```

### 연결 순서

1. **RPi에서 서버 시작**: `python3 main.py` 실행 → RFCOMM 서버가 연결 대기
2. **스마트폰에서 블루투스 페어링**: 설정 → 블루투스 → `EmotionalChat` 장치 검색 및 페어링
3. **앱에서 연결**: 앱이 페어링된 디바이스에 RFCOMM/SPP로 연결
4. **연결 완료 후**: 앱이 자동으로 상태 요청 (`status_request`)과 설정 요청 (`settings_request`)을 전송
5. **통신 시작**: 텍스트 채팅, 설정 변경, 마이크 제어 등 사용 가능

### 디바이스 연결 흐름 (구현 완료)

앱 시작 시 **디바이스 선택 화면(DeviceSelectionScreen)**이 표시됩니다:

1. **권한 확인**: `BluetoothPermissionHelper`가 Android 12+ 블루투스 권한(BLUETOOTH_CONNECT, BLUETOOTH_SCAN)을 자동 요청
2. **디바이스 목록 표시**: 페어링된 블루투스 디바이스 목록이 화면에 표시됨
3. **디바이스 선택**: 사용자가 RPi 디바이스(예: `EmotionalChat`)를 터치하여 선택
4. **RFCOMM 연결**: `BluetoothConnectionManager`가 SPP UUID로 실제 BluetoothSocket 연결 수행
5. **연결 완료**: 연결 성공 시 자동으로 채팅 화면으로 전환, 수신 루프 시작

### 자동 재연결

연결이 끊어졌을 때 자동으로 재연결을 시도합니다:

| 항목 | 값 |
|------|------|
| 초기 대기 | 2초 |
| 대기 증가 방식 | 지수 백오프 (×2) |
| 최대 대기 | 30초 |
| 최대 재시도 | 10회 |
| 재연결 성공 후 | 버퍼 초기화 + 상태/설정 재요청 |

```
연결 끊김 → 2초 대기 → 재시도 → 실패
         → 4초 대기 → 재시도 → 실패
         → 8초 대기 → 재시도 → 실패
         → 16초 대기 → 재시도 → 실패
         → 30초 대기 → 재시도 → ...
         → (10회 초과) → ERROR 상태
```

### Heartbeat (연결 유지)

서버가 30초마다 `ping`을 전송하면 앱이 자동으로 `pong`을 응답합니다.
사용자가 별도로 조작할 필요는 없습니다.

---

## 통신 프로토콜

모든 메시지는 **JSON 형식**이며, **개행 문자(`\n`)** 로 구분됩니다.

### 메시지 종류

| 메시지 타입 | 방향 | 설명 |
|------------|------|------|
| `chat` | 앱→서버 | 텍스트 채팅 메시지 |
| `chat_response` | 서버→앱 | AI 캐릭터 응답 (텍스트 + 감정) |
| `voice_transcript` | 서버→앱 | 음성 인식 텍스트 |
| `mic_control` | 앱→서버 | 마이크 ON/OFF 제어 |
| `setting` | 앱→서버 | 설정 변경 요청 |
| `setting_ack` | 서버→앱 | 설정 변경 결과 |
| `settings_request` | 앱→서버 | 전체 설정 조회 |
| `settings_response` | 서버→앱 | 전체 설정 응답 |
| `status_request` | 앱→서버 | 디바이스 상태 조회 |
| `status` | 서버→앱 | 디바이스 상태 응답 |
| `wifi_config` | 앱→서버 | Wi-Fi 설정 변경 |
| `ping` | 서버→앱 | Heartbeat 핑 |
| `pong` | 앱→서버 | Heartbeat 퐁 |
| `error` | 서버→앱 | 에러 메시지 |

### 메시지 예시

```json
// 채팅 전송 (앱 → 서버)
{"type":"chat","text":"안녕하세요!"}

// AI 응답 (서버 → 앱)
{"type":"chat_response","text":"안녕! 반가워~","emotion":"happy"}

// 설정 변경 (앱 → 서버)
{"type":"setting","key":"llm_temperature","value":"0.5"}

// 설정 변경 확인 (서버 → 앱)
{"type":"setting_ack","key":"llm_temperature","success":true,"message":""}

// 디바이스 상태 (서버 → 앱)
{"type":"status","state":"idle","mic":true,"bt":true}

// 마이크 제어 (앱 → 서버)
{"type":"mic_control","enabled":false}
```

---

## 현재 제한사항 및 향후 계획

### 구현 완료 항목

| 항목 | 상태 | 설명 |
|------|------|------|
| 디바이스 선택/페어링 UI | ✅ 구현 완료 | `DeviceSelectionScreen`에서 페어링된 디바이스 목록 표시 및 선택/연결 |
| 런타임 권한 요청 | ✅ 구현 완료 | `BluetoothPermissionHelper`로 BLUETOOTH_CONNECT/SCAN 등 런타임 권한 요청 처리 |
| 실제 BT 소켓 (RFCOMM) | ✅ 구현 완료 | `BluetoothConnectionManager`에서 BluetoothSocket 생성 및 RFCOMM 연결 관리 |
| InputStream 수신 루프 | ✅ 구현 완료 | `BluetoothRepository.startReceiveLoop()`에서 코루틴 기반 지속 수신 |
| 재연결 시 소켓 재연결 | ✅ 구현 완료 | `ReconnectionManager` + `BluetoothConnectionManager` 통합으로 실제 소켓 재연결 |

### 현재 제한사항

| 항목 | 상태 | 설명 |
|------|------|------|
| 로컬 설정 저장 | ❌ 미구현 | 앱 종료 시 설정이 초기화됨 (SharedPreferences/DataStore 미사용) |
| 음성 입출력 | ⚠️ RPi 담당 | 앱에서는 마이크 ON/OFF 제어만 가능, 실제 녹음/재생은 RPi에서 처리 |
| 알림 | ❌ 미구현 | 백그라운드 연결 유지 및 새 메시지 알림 미구현 |

### 향후 구현 예정

1. **로컬 저장소**: DataStore 또는 SharedPreferences로 설정 영구 저장
2. **음성 입출력**: 앱에서 마이크/스피커 직접 통합 (현재는 RPi에서 처리)
3. **알림**: 백그라운드 연결 유지 및 새 메시지 알림

---

## 아키텍처

### 패키지 구조

```
com.emotionalchat/
├── MainActivity.kt                    # 앱 진입점, 의존성 생성, 권한 요청
│
├── navigation/
│   └── NavGraph.kt                    # 화면 라우팅 (device_selection → chat ↔ settings)
│
├── ui/
│   ├── screens/
│   │   ├── MainScreen.kt             # NavHost 컨테이너
│   │   ├── DeviceSelectionScreen.kt   # 디바이스 선택/연결 화면 (신규)
│   │   ├── ChatScreen.kt             # 채팅 화면
│   │   └── SettingsScreen.kt         # 설정 화면 (7개 섹션)
│   ├── components/
│   │   ├── ChatBubble.kt             # 메시지 말풍선
│   │   └── ConnectionStatus.kt       # 연결 상태 표시
│   └── theme/                         # Material3 테마
│
├── viewmodel/
│   ├── ChatViewModel.kt              # 채팅 상태 관리
│   └── SettingsViewModel.kt          # 설정 상태 관리
│
├── bluetooth/
│   ├── BluetoothConnectionManager.kt # BT 소켓 연결 관리 (RFCOMM, 신규)
│   ├── BluetoothPermissionHelper.kt  # 런타임 권한 요청 헬퍼 (신규)
│   ├── BluetoothService.kt           # BT 서비스 (직렬화, 송수신)
│   ├── BluetoothRepository.kt        # BT 리포지토리 (메시지 라우팅 + 수신 루프)
│   ├── IBluetoothRepository.kt       # 인터페이스 (테스트용)
│   ├── MessageProtocol.kt            # JSON 직렬화/역직렬화
│   ├── MessageParser.kt              # 스트림 버퍼 파싱 (\n 구분)
│   ├── ReconnectionManager.kt        # 지수 백오프 재연결 (소켓 재연결 통합)
│   ├── ConnectionState.kt            # 연결 상태 enum
│   └── BluetoothModels.kt            # BT 관련 데이터 클래스
│
└── data/
    ├── model/
    │   ├── BtMessage.kt               # 송수신 메시지 sealed class
    │   ├── ChatMessage.kt             # 화면 표시용 메시지
    │   ├── DeviceStatus.kt            # 디바이스 상태
    │   ├── AppSettings.kt             # 25개 설정 데이터
    │   └── Settings.kt                # 설정 응답 래퍼
    └── repository/
        ├── ChatRepository.kt          # 채팅 리포지토리
        └── SettingsRepository.kt      # 설정 리포지토리
```

### 데이터 흐름

```
앱 시작
  │
  ▼
DeviceSelectionScreen (디바이스 선택)
  │ BluetoothConnectionManager로 RFCOMM 연결
  ▼
사용자 입력
  │
  ▼
ChatScreen (Compose UI)
  │
  ▼
ChatViewModel (StateFlow)
  │
  ▼
BluetoothRepository (메시지 라우팅)
  │
  ▼
BluetoothService (직렬화 + 송수신)
  │
  ▼ JSON + "\n"
Bluetooth RFCOMM → RPi 서버
  │
  ▼ JSON + "\n"
BluetoothService (역직렬화)
  │
  ▼
MessageParser (스트림 버퍼 파싱)
  │
  ▼
BluetoothRepository (Flow 라우팅)
  │
  ├─ ChatResponse → ChatViewModel → 화면에 표시
  ├─ Status → deviceStatus StateFlow → 연결 상태 업데이트
  ├─ SettingAck → 설정 저장 결과
  ├─ SettingsResponse → SettingsViewModel → 설정 동기화
  ├─ Ping → 자동 Pong 응답
  └─ Error → 에러 메시지 표시
```

---

## 테스트

### 단위 테스트 (157개)

```bash
cd android
./gradlew test
```

| 테스트 대상 | 파일 | 테스트 수 |
|------------|------|----------|
| MessageProtocol | MessageProtocolTest.kt | 26 |
| MessageParser | MessageParserTest.kt | 6 |
| BluetoothService | BluetoothServiceTest.kt | 21 |
| BluetoothRepository | BluetoothRepositoryTest.kt | 24 |
| BluetoothConnectionManager | BluetoothConnectionManagerTest.kt | 6 |
| BluetoothPermissionHelper | BluetoothPermissionHelperTest.kt | 3 |
| ReconnectionManager | ReconnectionManagerTest.kt | 8 |
| ChatRepository | ChatRepositoryTest.kt | 16 |
| SettingsRepository | SettingsRepositoryTest.kt | 11 |
| ChatViewModel | ChatViewModelTest.kt | 24 |
| SettingsViewModel | SettingsViewModelTest.kt | 12 |

---

## 문제 해결

### 앱이 "연결 안됨"으로 표시됨

다음 사항을 확인하세요:
1. **블루투스 활성화 여부**: 스마트폰의 블루투스가 켜져 있는지 확인
2. **디바이스 페어링**: 시스템 설정에서 RPi 디바이스(`EmotionalChat`)와 먼저 페어링
3. **RPi 서버 실행**: RPi에서 `python3 main.py`가 실행 중인지 확인
4. **권한 허용**: 앱의 블루투스 권한 요청 다이얼로그에서 "허용"을 선택했는지 확인
5. **디바이스 선택 화면**: 앱 시작 시 표시되는 디바이스 목록에서 올바른 디바이스를 선택

### 빌드 시 에러

```bash
# Gradle 캐시 정리 후 재빌드
cd android
./gradlew clean assembleDebug
```

### 테스트 실패

```bash
# 테스트 상세 로그 확인
./gradlew test --info

# 특정 테스트만 실행
./gradlew test --tests "com.emotionalchat.bluetooth.MessageProtocolTest"
```

### 디바이스에 설치 실패

```bash
# 기존 앱 제거 후 재설치
adb uninstall com.emotionalchat
adb install app/build/outputs/apk/debug/app-debug.apk
```
