# TCP 모드 완전 제거 및 PyBluez 설치 구현 계획

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task.

**Goal:** 서버 코드에서 TCP 모드/폴백 코드를 전부 제거하고, PyBluez를 GitHub 소스에서 설치하여 RFCOMM 전용으로 전환한다.

**Architecture:** BluetoothServer를 RFCOMM 전용으로 리팩토링한다. TCP 관련 코드(start_server, StreamWriter/Reader, tcp_mode, 자동 폴백)를 완전 삭제한다. PyBluez import를 필수로 변경한다(try/except 제거). 시스템 의존성 설치는 올인원 sudo 스크립트로 제공한다.

**Tech Stack:** Python 3.13, PyBluez 0.30 (GitHub), BlueZ, RFCOMM/SPP

---

## Task 1: 시스템 의존성 + PyBluez 올인원 설치 스크립트 작성

sudo 권한이 필요한 모든 명령을 하나의 스크립트로 통합한다.

**Files:**
- Create: `tools/install_bluetooth.sh`
- Modify: `requirements.txt` — `pybluez>=0.23` → `pybluez @ git+https://github.com/pybluez/pybluez.git`

**Step 1: 올인원 설치 스크립트 작성**

Create: `tools/install_bluetooth.sh`
```bash
#!/bin/bash
# 블루투스 시스템 의존성 + PyBluez 올인원 설치 스크립트
# 사용법: sudo bash tools/install_bluetooth.sh

set -e

echo "======================================================"
echo " 블루투스 의존성 설치 스크립트"
echo " 실행 시각: $(date)"
echo "======================================================"

# root 권한 확인
if [ "$EUID" -ne 0 ]; then
    echo "❌ 이 스크립트는 root 권한이 필요합니다."
    echo "   sudo bash tools/install_bluetooth.sh"
    exit 1
fi

# 1. 시스템 패키지 설치
echo ""
echo "--- [1/4] 시스템 패키지 설치 ---"
apt-get update
apt-get install -y libbluetooth-dev bluetooth bluez python3-dev

# 2. 블루투스 서비스 활성화
echo ""
echo "--- [2/4] 블루투스 서비스 활성화 ---"
systemctl enable bluetooth
systemctl start bluetooth
systemctl status bluetooth --no-pager || true

# 3. PyBluez GitHub 최신 버전 설치
echo ""
echo "--- [3/4] PyBluez 0.30 설치 (GitHub 소스) ---"
pip install git+https://github.com/pybluez/pybluez.git --break-system-packages --force-reinstall

# 4. 설치 검증
echo ""
echo "--- [4/4] 설치 검증 ---"
python3 -c "import bluetooth; print('✅ PyBluez 설치 성공:', bluetooth.__version__ if hasattr(bluetooth, '__version__') else 'OK')" 2>&1 || {
    echo "❌ PyBluez import 실패"
    exit 1
}

echo ""
echo "======================================================"
echo " ✅ 블루투스 의존성 설치 완료!"
echo ""
echo " 다음 단계:"
echo "   cd /home/ubuntu/first/emotional-chat"
echo "   python3 main.py"
echo "======================================================"
```

**Step 2: requirements.txt에서 pybluez 라인 변경**

`pybluez>=0.23` → `pybluez @ git+https://github.com/pybluez/pybluez.git`

**Step 3: 스크립트에 실행 권한 부여**

```bash
chmod +x tools/install_bluetooth.sh
```

---

## Task 2: BluetoothServer에서 TCP 코드 완전 제거

server.py를 RFCOMM 전용으로 리팩토링한다.

**Files:**
- Modify: `src/bluetooth/server.py` (전면 재작성)

**제거 대상:**
1. `try: import bluetooth / except: HAS_BLUETOOTH = False` → `import bluetooth` (필수)
2. `HAS_BLUETOOTH` 플래그 전체 제거
3. "PyBluez 미설치" 경고 로그 제거
4. 생성자: `tcp_mode`, `tcp_port` 파라미터 제거
5. 생성자: `self._tcp_mode`, `self._tcp_port`, `self._writer`, `self._reader`, `self._server` 제거
6. `start()`: TCP 서버 시작 분기 (Line 79-100) 전체 제거, RFCOMM만 남김
7. `stop()`: `self._writer` 정리 코드 제거, `self._server` 정리 코드 제거
8. `send()`: TCP StreamWriter 분기 (Line 176-187) 제거, RFCOMM만 남김
9. `_handle_connection()` 메서드 전체 삭제 (TCP 전용)
10. `_disconnect_client()`: TCP writer 닫기 코드 (Line 389-396) 제거
11. `get_port()`: RFCOMM 포트만 반환하도록 변경
12. docstring에서 TCP 관련 문구 제거

**유지 대상:**
- RFCOMM 서버 시작 (`bluetooth.BluetoothSocket`, `advertise_service`)
- RFCOMM accept 루프 (`_rfcomm_accept_loop`)
- RFCOMM 클라이언트 처리 (`_handle_rfcomm_client`)
- Heartbeat 전체 (`_heartbeat_loop`, `_cancel_heartbeat`, `on_pong_received`)
- `_disconnect_client()` 중 RFCOMM 소켓 정리 부분

---

## Task 3: orchestrator.py에서 TCP 참조 제거

**Files:**
- Modify: `src/core/orchestrator.py`

**변경 사항:**
- Line 136: `mode = "TCP" if self._bt_server._tcp_mode else "RFCOMM"` → 삭제, RFCOMM 고정 로그로 변경
- Line 137: `logger.info("%s 서버 시작 (port=%d)", mode, ...)` → `logger.info("RFCOMM 서버 시작: port=%d", ...)`

---

## Task 4: protocol.py docstring TCP 참조 제거

**Files:**
- Modify: `src/bluetooth/protocol.py`

**변경 사항:**
- Line 93: `TCP/RFCOMM 스트림에서` → `RFCOMM 스트림에서`

---

## Task 5: 개발 도구 TCP 레거시 제거

**Files:**
- Delete: `tools/tcp_client.py` (TCP 전용 클라이언트)
- Delete: `tools/e2e_test.py` (TCP 소켓으로 연결하는 E2E 테스트)

두 파일 모두 TCP 소켓(`asyncio.open_connection("127.0.0.1", 9999)`)으로 서버에 연결하므로, RFCOMM 전용 서버에서는 동작 불가하여 삭제한다.

---

## Task 6: README 및 문서에서 TCP 참조 제거

**Files:**
- Modify: `emotional-chat/README.md` — TCP 관련 섹션 제거/수정
- Modify: `docs/android-integration-guide.md` — TCP 개발 모드 섹션 제거

**README.md 변경:**
- "TCP 텍스트 채팅 테스트" 섹션 전체 제거
- "TCP fallback" 관련 언급 제거
- "PyBluez 미설치 시 TCP 자동 폴백" 관련 문구 제거
- 시스템 구성도에서 "또는 TCP fallback" 제거
- 문제 해결 섹션에서 TCP 클라이언트 관련 항목 제거
- 파일 구조에서 `tools/tcp_client.py`, `tools/e2e_test.py` 제거
- 블루투스 설치 가이드에 `tools/install_bluetooth.sh` 추가

**android-integration-guide.md 변경:**
- "섹션 13. TCP 개발 모드" 전체 제거
- 목차에서 TCP 항목 제거
- "TCP fallback" 관련 언급 제거

---

## Task 7: 검증 — PyBluez import 및 서버 시작

**전제조건:** 사용자가 `sudo bash tools/install_bluetooth.sh` 실행 완료

**검증 항목:**
1. `python3 -c "import bluetooth; print('OK')"` — 성공
2. `python3 main.py` 실행 시 "PyBluez 미설치" 경고 없음
3. `python3 main.py` 실행 시 "RFCOMM 서버 시작" 로그 출력
4. 소스코드에서 `tcp_mode`, `tcp_port`, `127.0.0.1`, `9999`, `start_server`, `StreamWriter`, `StreamReader` 검색 시 결과 없음 (tools/ 포함)
5. `grep -rn "TCP\|tcp" src/` 검색 시 결과 없음

---

## 수정 대상 파일 요약

| Task | 파일 | 작업 |
|------|------|------|
| 1 | `tools/install_bluetooth.sh` | **생성** (올인원 설치 스크립트) |
| 1 | `requirements.txt` | 수정 (pybluez GitHub 소스) |
| 2 | `src/bluetooth/server.py` | **전면 재작성** (TCP 제거, RFCOMM 전용) |
| 3 | `src/core/orchestrator.py` | 수정 (TCP 모드 판정 제거) |
| 4 | `src/bluetooth/protocol.py` | 수정 (docstring) |
| 5 | `tools/tcp_client.py` | **삭제** |
| 5 | `tools/e2e_test.py` | **삭제** |
| 6 | `README.md` | 수정 (TCP 섹션 제거) |
| 6 | `docs/android-integration-guide.md` | 수정 (TCP 섹션 제거) |
| 7 | - | 검증 |
