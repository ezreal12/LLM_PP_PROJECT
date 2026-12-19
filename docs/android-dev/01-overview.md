# Android 개발 담당자 인수인계 문서 — 프로젝트 개요

> **작성일**: 2026-03-05
> **대상**: 이 프로젝트를 처음 접하는 Android 개발 담당자
> **목적**: RPI 서버와 Android 앱 간의 블루투스 통신 안정화 작업 내역 전달

---

## 1. 프로젝트 개요

### 무엇을 만드는가

감성형 AI 캐릭터가 탑재된 Raspberry Pi(RPI) 서버와 사용자의 Android 앱(S25 Ultra 등)이 **블루투스 RFCOMM/SPP**로 연결되어 다음 기능을 제공합니다:

- **설정 제어**: Android 앱에서 RPI 서버의 설정(LLM 모델, API 키, TTS 속도 등 24개 항목)을 실시간으로 변경
- **채팅 송수신**: Android 앱에서 텍스트 채팅 전송 → RPI가 LLM으로 응답 생성 → Android 앱으로 전송
- **선제 대화 수신**: RPI 서버가 먼저 말을 걸면 Android 앱이 채팅 응답으로 수신

RPI는 블루투스 연결 없이도 독립 동작합니다 (TTS 스피커로 음성 출력 등).

---

## 2. 이번 작업에서 수정한 내용 (2026-03-05)

### 배경

최근 커밋 히스토리에서 RPI↔Android 채팅 통신이 처음으로 동작하는 데 성공했습니다. 그러나 다음 문제들이 남아 있었습니다:

- 채팅 메시지가 서버에 한 건도 도착하지 않는 현상
- 5분 후 5초 간격 연결/끊김 무한 루프
- 설정 전송 프로토콜 불일치 (WiFi 형식이 RPI 기대값과 다름)
- 메시지 크기 제한이 4KB라 한글 4000자(≈12KB)를 수용하지 못함

### 이번 작업 결과

| 범위 | 내용 |
|------|------|
| **공통 계약서 v2.0** | 프로토콜 계약서 업데이트 (32KB, 24개 설정 키, heartbeat, WiFi 형식) |
| **RPI 서버** | 5개 동시성 버그 수정, 로깅 강화, 에러 코드 통일 → **51개 테스트 ALL PASS** |
| **Android 앱** | 32KB 버퍼 확대, WiFi 전송 형식 수정, setting_ack 구독 추가 |

> **Android 담당자가 반드시 해야 할 일**: 실제 빌드 (`./gradlew assembleDebug`) 실행 및 실기기 테스트. 이 환경에는 JDK가 없어 빌드 실행이 불가했습니다.

---

## 3. 핵심 아키텍처

```
Android 앱 (Kotlin/Compose)
  └── BluetoothRepository (IBluetoothRepository 구현)
        ├── BluetoothService (소켓 I/O + 메시지 크기 검증)
        ├── MessageProtocol (JSON 직렬화/역직렬화)
        ├── MessageParser (스트림 버퍼링, \n 구분)
        └── PendingMessageQueue (오프라인 큐)

Bluetooth Classic RFCOMM/SPP (UUID: 00001101-0000-1000-8000-00805F9B34FB)

RPI 서버 (Python/asyncio)
  └── BluetoothServer (RFCOMM 서버, Connection ID 패턴)
        ├── _recv_loop (소켓 타임아웃 2초 폴링)
        ├── _heartbeat_loop (30초 ping, 3회 미응답 시 끊김)
        └── MessageProtocol (JSON + \n 구분)
  └── ConversationOrchestrator (메시지 라우팅)
        ├── LLMEngine (OpenRouter)
        └── ProactiveEngine (선제 대화)
```

### 통신 흐름 (연결 직후)

```
1. Android → RPI: RFCOMM 연결 수립
2. RPI → Android: {"type": "status", "state": "idle", "mic": false, "bt": true}  ← RPI가 자동 전송
3. Android → RPI: {"type": "settings_request"}
4. RPI → Android: {"type": "settings_response", "settings": {...}}  ← 24개 키 전체
5. 이후 양방향 채팅/설정 교환
6. RPI가 30초마다: {"type": "ping"} → Android 즉시 응답: {"type": "pong"}
```

---

## 4. 관련 문서 목록

| 문서 | 위치 | 내용 |
|------|------|------|
| **프로토콜 계약서 v2.0** | `docs/plans/2026-03-02-shared-interface-contract.md` | 양 팀 공통 메시지 스키마 (Single Source of Truth) |
| **Android 코드 변경 상세** | `docs/android-dev/02-android-code-changes.md` | 파일별/라인별 변경 내역 + 이유 |
| **계약서 v2.0 Android 요약** | `docs/android-dev/03-protocol-v2-android-guide.md` | Android 구현 관점 프로토콜 가이드 |
| **빌드 & 테스트 가이드** | `docs/android-dev/04-build-test-verify-guide.md` | 빌드/테스트/실기기 검증 방법 |
| **구현 플랜** | `docs/plans/2026-03-05-bt-stability-and-logging.md` | 전체 16개 태스크 구현 계획 |

---

## 5. 커밋 히스토리 (이번 작업)

```
3307bca  test: Android 테스트 업데이트 (계약서 v2.0 반영)
3e49b4a  feat: WiFi wifi_config 타입 전송 + setting_ack 구독 + 부분 실패 처리
3a1d432  feat: Android 메시지 크기 제한 4KB → 32KB 확대 (계약서 v2.0)
8105da1  test: RPI 전체 테스트 통과 확인 (MAX_MESSAGE_SIZE 32KB 반영)
4fc1562  feat: 설정 runtime 반영 확대 + API 키 마스킹 + 에러코드 통일  [RPI]
a196b80  feat: LLM 응답 시간 로깅 + 에러 스택 트레이스 추가  [RPI]
b51d1cd  feat: BT 연결 상태 변경 로깅 추가  [RPI]
0a456a3  feat: 연결 직후 status 자동 전송 (계약서 v2.0 3절)  [RPI]
a68cd6b  fix: stop() 시 소켓 먼저 닫아 accept 블로킹 스레드 해제  [RPI]
273cf5c  fix: send() 소유권 체크 추가 - 새 연결 상태 오염 방지  [RPI]
c4a40ff  feat: 메시지 크기 제한 4KB → 32KB 확대 (계약서 v2.0)  [RPI]
dcbb44f  docs: 프로토콜 계약서 v2.0 업데이트
```

---

## 6. Android 담당자가 확인해야 할 미완성 항목

- [ ] `./gradlew assembleDebug` 빌드 성공 확인
- [ ] `./gradlew test` 전체 테스트 통과 확인
- [ ] 실기기: RPI에 연결 후 연결 직후 status 자동 수신 확인
- [ ] 실기기: 채팅 메시지 전송 및 응답 수신 확인
- [ ] 실기기: 설정 저장 버튼 → setting_ack 수신 확인
- [ ] 실기기: WiFi 설정 저장 시 `wifi_config` 타입으로 전송되는지 확인
- [ ] `AppSettings.wifiSsid`와 `AppSettings.wifiPassword` 필드 존재 여부 확인 (SettingsViewModel에서 사용)
- [ ] SettingsScreen UI에서 WiFi SSID/Password 입력이 `updateSetting("wifi_ssid", ...)` 또는 `updateSetting("wifi_password", ...)`를 호출하는지 확인
