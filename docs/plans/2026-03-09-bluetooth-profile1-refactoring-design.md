# BlueZ Profile1 NewConnection 패턴 기반 블루투스 구조 리팩토링 설계

**작성일**: 2026-03-09
**상태**: 승인됨
**접근법**: 접근법 C — BlueZ Profile1 NewConnection 패턴

## 1. 배경 및 목적

### 해결 대상: 19건의 구조적 결함
- **SDP 등록 결함 7건** (bug4-sdp-registration-structural-analysis.md)
- **페어링 에이전트 결함 5건 + 근본원인 1건** (bug6-pairing-agent-structural-analysis.md)
- **RFCOMM 포트 생명주기 결함 7건** (rfcomm-port-lifecycle-structural-analysis.md)

### 핵심 전환
PyBluez + bluetoothctl CLI 기반 → **BlueZ D-Bus Profile1 API + dbus-next** 기반

### 왜 Profile1인가
- BlueZ가 SDP 등록, RFCOMM 리스닝, 채널 관리를 전부 담당
- Python 앱은 연결된 fd만 받아서 사용
- PyBluez(deprecated) 완전 제거 가능
- bluetoothctl 서브프로세스 완전 제거 가능
- asyncio 네이티브 지원 (dbus-next)

## 2. 안드로이드 영향 분석

### 결론: 안드로이드 필수 변경 없음

| 안드로이드 연결 단계 | 현재 (PyBluez) | Profile1 적용 후 |
|---|---|---|
| Stage 1: Secure UUID SDP | ❌ SDP 실패 → 연결 불가 | ✅ BlueZ가 SDP 관리 → 정상 연결 |
| Stage 2: Insecure UUID SDP | ❌ SDP 실패 → 연결 불가 | ✅ 정상 연결 |
| Stage 3: Reflection 채널 1 | ⚠️ PORT_ANY로 채널 밀림 가능 | ✅ Channel=1 고정 시 호환 |

### 권장: RegisterProfile에 Channel=1 고정
- 안드로이드의 reflection fallback(`createRfcommSocket(1)`)과 호환
- 안드로이드 팀의 BUG-1/2/3 수정과 독립적, 충돌 없음

## 3. 컴포넌트 구조

```
emotional-chat/src/bluetooth/
├── server.py          # BluetoothServer (메인 오케스트레이터, 외부 인터페이스 유지)
├── profile.py         # NEW: Profile1Service (D-Bus Profile1 구현)
├── agent.py           # NEW: PairingAgent (D-Bus Agent1 구현)
├── handler.py         # 기존 유지 (메시지 핸들러)
├── protocol.py        # 기존 유지 (프로토콜 정의)
└── system_check.py    # 수정: D-Bus 가용성 체크 추가
```

### profile.py — Profile1Service (NEW, ~120줄)
- `org.bluez.Profile1` D-Bus 인터페이스 구현
- `NewConnection()`: fd → asyncio 소켓 변환, 콜백 호출
- `RequestDisconnection()`: 연결 해제 처리
- `Release()`: BlueZ에 의한 프로필 해제

### agent.py — PairingAgent (NEW, ~80줄)
- `org.bluez.Agent1` D-Bus 인터페이스 구현
- `RequestConfirmation()`, `AuthorizeService()` 등 페어링 메서드
- NoInputNoOutput capability (자동 수락)
- bluetoothctl 프로세스 완전 제거

### server.py — BluetoothServer (리팩토링, ~300줄)
- `start()`: D-Bus 연결 → Agent 등록 → Profile 등록 → discoverable 설정
- `stop()`: UnregisterProfile → Agent 해제 → D-Bus 정리
- `_recv_loop()`: 기존 로직 유지 (소켓 수신)
- **외부 인터페이스 변경 없음** — orchestrator.py 최소 변경

### system_check.py — 수정사항
- D-Bus 시스템 버스 접근 가능 여부 체크 추가
- `dbus-next` 패키지 설치 여부 체크 추가
- RFCOMM 모듈 체크 유지 (커널 모듈은 여전히 필요)

## 4. 데이터 플로우 & 생명주기

### 시작 플로우
```
BluetoothServer.start()
  ├─ 1. system_check.run_preflight_checks()  ← D-Bus 체크 추가
  ├─ 2. MessageBus(bus_type=SYSTEM).connect()
  ├─ 3. PairingAgent 등록
  │     ├─ bus.export(AGENT_PATH, agent)
  │     └─ AgentManager1.RegisterAgent(AGENT_PATH, "NoInputNoOutput")
  ├─ 4. Profile1Service 등록
  │     ├─ bus.export(PROFILE_PATH, profile_service)
  │     └─ ProfileManager1.RegisterProfile(PROFILE_PATH, SPP_UUID, options)
  │         → BlueZ가 SDP 등록 + RFCOMM 리스닝 시작
  └─ 5. Adapter1.Set("Discoverable", true)
```

### 연결 플로우
```
안드로이드 연결 요청
  → BlueZ가 RFCOMM 연결 수락
  → Profile1Service.NewConnection(device, fd, properties) 콜백
      ├─ fd.take() → raw_fd
      ├─ socket.socket(fileno=raw_fd) → conn_sock
      ├─ 기존 연결 있으면 _replace_connection()
      └─ asyncio.create_task(_recv_loop(conn_sock, device))
```

### 종료 플로우
```
BluetoothServer.stop()
  ├─ 1. _running = False
  ├─ 2. 현재 소켓 close()
  ├─ 3. ProfileManager1.UnregisterProfile(PROFILE_PATH)
  │     → BlueZ가 SDP 해제 + RFCOMM 리스닝 종료
  ├─ 4. AgentManager1.UnregisterAgent(AGENT_PATH)
  ├─ 5. recv_loop 태스크 await (cancel + await)
  └─ 6. bus.disconnect()
```

## 5. 결함 해결 매핑 (19건)

| 결함 | 현재 문제 | Profile1로 해결 방법 |
|------|---------|-------------------|
| SDP #1 | SDP 등록 실패 무시 | RegisterProfile 예외로 명확한 실패 |
| SDP #2 | sdptool fallback 불안정 | sdptool 불필요, BlueZ가 SDP 관리 |
| SDP #3 | compat 모드 미확인 | compat 모드 불필요 |
| SDP #4 | SDP 사후 검증 없음 | RegisterProfile 성공 = SDP 등록 완료 |
| SDP #5 | 진단 부족 | D-Bus 예외에 상세 에러 정보 포함 |
| SDP #6 | _running 플래그 타이밍 | 단순화된 상태 관리 |
| SDP #7 | orchestrator SDP 실패 미감지 | start()에서 예외 전파 |
| Pairing #1 | 프로세스 모니터링 없음 | 프로세스 없음 (D-Bus 서비스) |
| Pairing #2 | regex false positive | CLI 파싱 없음 |
| Pairing #3 | 하드코딩된 sleep | D-Bus 콜백 기반 |
| Pairing #4 | 복구 전략 없음 | D-Bus 재등록으로 복구 |
| Pairing #5 | CLI 고유 불안정성 | CLI 완전 제거 |
| RFCOMM #1 | PORT_ANY 비결정적 | Channel=1 고정, BlueZ 관리 |
| RFCOMM #2 | SDP 해제 누락 | UnregisterProfile이 자동 해제 |
| RFCOMM #3 | 취소된 태스크 미대기 | stop()에서 명시적 await |
| RFCOMM #4 | 중간 실패 시 소켓 미정리 | fd 기반, start() 실패 시 rollback |
| RFCOMM #5 | _running 플래그 불일치 | 단순화된 상태 관리 |
| RFCOMM #6 | 재시도 간 소켓 미정리 | BlueZ가 소켓 관리 |
| RFCOMM #7 | 비정상 종료 후 포트 점유 | BlueZ가 프로세스 종료 시 자동 해제 |

## 6. 에러 처리 전략

### 시작 실패
- 각 단계 실패 시 이전 단계 자원 정리 후 예외 전파
- orchestrator의 `_bt_retry_loop`이 재시도 처리

### 런타임 연결 에러
- `NewConnection`에서 fd 변환 실패 → 로그 + 무시 (다음 연결 대기)
- `_recv_loop`에서 소켓 에러 → 소켓 닫기 + 상태 업데이트

### 종료 에러
- `stop()`에서 각 단계 독립적 try/except
- D-Bus 연결 이미 끊긴 경우 → 무시

## 7. 의존성 변경

| 제거 | 추가 |
|------|------|
| `PyBluez` (bluetooth 모듈) | `dbus-next` (pip install dbus-next) |
| `bluetoothctl` 서브프로세스 | — |
| `sdptool` 서브프로세스 | — |

## 8. 구현 순서

### Phase 1: 핵심 모듈 (profile.py + agent.py)
- Profile1Service, PairingAgent 구현
- 단위 테스트 작성

### Phase 2: server.py 리팩토링
- 기존 PyBluez 코드를 Profile1 패턴으로 교체
- system_check.py 업데이트
- 외부 인터페이스 유지

### Phase 3: 정리 & 검증
- PyBluez 의존성 제거
- orchestrator.py 최소 수정
- 통합 테스트 실행
