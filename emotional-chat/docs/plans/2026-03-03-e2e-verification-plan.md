# E2E 검증 및 버그 수정 계획서

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task.

**Goal:** 블루투스 안정성 고도화 + 대시보드 구현 이후 수정된 모든 기능이 오류 없이 동작하는지 검증-디버깅-검증 패턴으로 E2E 테스트를 수행한다.

**Architecture:** 코드 분석으로 발견된 4개 핵심 이슈를 먼저 수정한 후, 서버를 실행하고 TCP 클라이언트로 E2E 테스트를 수행한다. PyBluez 미설치 환경에서는 TCP 자동 폴백을 사용한다.

**Tech Stack:** Python 3.11+, asyncio, Rich, TCP socket

---

## Task 1: 핵심 버그 4건 수정

코드 분석에서 발견된 4개 핵심 이슈를 수정한다.

**Files:**
- Modify: `src/core/orchestrator.py` (3건)
- Modify: `src/bluetooth/server.py` (1건)

### 이슈 1: on_pong_received 콜백 미전달

`orchestrator.py:95-99`에서 `BluetoothServer` 생성 시 `on_pong_received` 콜백을 전달하지 않아 heartbeat pong 수신 시 카운터가 리셋되지 않는다.

**수정:**
```python
self._bt_server = BluetoothServer(
    bt_config=config.get_section("bluetooth"),
    on_message=self._msg_handler.handle,
    app_state=self._app_state,
    on_pong_received=self._on_pong,  # 추가
)
```

### 이슈 2: PyBluez 미설치 시 TCP 자동 폴백

현재 `server.py`에서 PyBluez 미설치 시 서버가 조용히 실패한다. 개발 환경을 위해 TCP 자동 폴백을 추가한다.

**수정** (`server.py:87-94`):
```python
if not HAS_BLUETOOTH:
    logger.warning(
        "PyBluez 미설치 - TCP 모드로 자동 전환 (port=%d)",
        self._tcp_port,
    )
    self._tcp_mode = True
    # TCP 서버 시작 (위쪽 if문으로 다시 진입하지 않으므로 직접 시작)
    self._server = await asyncio.start_server(...)
```

### 이슈 3: 로그 메시지 수정

`orchestrator.py:136` - "TCP 서버 시작" → 모드에 따른 동적 메시지로 변경.

### 이슈 4: _on_pong 메서드가 async인데 BluetoothServer.on_pong_received는 sync

`orchestrator.py`의 `_on_pong`은 `MessageHandler`에서 `await`로 호출되는 async 함수이지만, `BluetoothServer.on_pong_received`는 sync 함수. 이 둘은 별도 경로이므로 문제없음 (확인 완료).

---

## Task 2: E2E 테스트 실행 및 검증

서버를 시작하고 TCP 클라이언트로 전체 기능을 검증한다.

**검증 항목:**
1. 서버 정상 시작 (TCP 자동 폴백 로그 확인)
2. 대시보드 로깅 연동 (DashboardLogHandler 동작)
3. TCP 클라이언트 연결/해제
4. 채팅 메시지 송수신 + 감정 정보
5. 설정 조회/변경/거부
6. 상태 조회
7. 기억 추출 + 장기 메모리 저장
8. 캐릭터 진화
9. heartbeat ping 전송
10. 서버 로그에 ERROR/Exception 없음

**실행 순서:**
```bash
# 1. 서버 시작 (백그라운드)
cd /home/ubuntu/first/emotional-chat
python main.py > /tmp/server_stdout.log 2>&1 &

# 2. 서버 준비 대기 (3초)
sleep 3

# 3. E2E 테스트 실행
python tools/e2e_test.py

# 4. 서버 종료
kill %1

# 5. 로그 검증
cat /tmp/server_stdout.log
```

---

## Task 3: 디버깅 및 재검증

Task 2에서 발견된 실패 항목을 수정하고 다시 E2E 테스트를 반복한다.

**패턴:** 검증 → 디버깅 → 검증 (모든 항목 PASS까지 반복)

---

## 수정 대상 파일 요약

| Task | 파일 | 작업 |
|------|------|------|
| 1 | `src/core/orchestrator.py` | 수정 (on_pong_received, 로그 메시지) |
| 1 | `src/bluetooth/server.py` | 수정 (TCP 자동 폴백) |
| 2 | - | E2E 테스트 실행 |
| 3 | - | 디버깅 + 재검증 |
