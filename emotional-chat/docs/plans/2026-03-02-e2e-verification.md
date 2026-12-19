# E2E 통합 검증 플랜

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task.

**Goal:** 구현된 ConversationOrchestrator, main.py, TCP 클라이언트가 실제 API 호출과 함께 오류 없이 동작하는지 검증하고, 발견된 모든 문제를 수정한다.

**Architecture:** 서버(main.py)를 백그라운드로 시작한 후, TCP 클라이언트 역할의 Python 스크립트로 메시지를 전송하여 응답을 검증한다. 각 검증 단계별로 서버 로그와 클라이언트 수신 데이터를 모두 확인한다.

**Tech Stack:** Python 3.13, asyncio, TCP socket, JSON protocol

**검증 패턴:** 검증 실패 시 → systematic-debugging(4단계) → 수정 → 재검증

---

## Task 1: 서버 시작 검증

서버가 에러 없이 시작되고 TCP 포트 9999에서 대기하는지 확인한다.

**Step 1: 서버를 백그라운드로 시작**

```bash
cd /home/ubuntu/first/emotional-chat
python3 main.py &
```

**Step 2: 서버 로그 확인 (3초 대기 후)**

Expected 로그 (모두 포함되어야 함):
- `설정 파일 로드 완료`
- `감성형 캐릭터 채팅 서비스 시작`
- `캐릭터: 미유`
- `TCP 서버 시작`
- `서비스 준비 완료! TCP 포트 9999에서 대기 중`

Expected: ERROR 레벨 로그 없음

**Step 3: TCP 포트 리슨 확인**

```bash
ss -tlnp | grep 9999
```

Expected: LISTEN 상태

**검증 실패 시:** systematic-debugging Phase 1 → 에러 로그 분석 → 수정 → 재시작

---

## Task 2: TCP 연결 검증

TCP 클라이언트가 서버에 성공적으로 연결되는지 확인한다.

**Step 1: 자동화 TCP 테스트 스크립트 작성 및 실행**

Python 스크립트로 TCP 소켓 연결 → status_request 전송 → 응답 수신 → 검증

```python
import asyncio, json, sys

async def test_connect():
    reader, writer = await asyncio.open_connection('127.0.0.1', 9999)
    # status_request 전송
    msg = json.dumps({"type": "status_request"}) + "\n"
    writer.write(msg.encode())
    await writer.drain()
    # 응답 수신 (5초 타임아웃)
    data = await asyncio.wait_for(reader.read(4096), timeout=5)
    response = json.loads(data.decode().strip())
    assert response["type"] == "status", f"Expected status, got {response}"
    print(f"OK: {response}")
    writer.close()
```

**Step 2: 검증 기준**

- 연결 성공 (ConnectionRefusedError 없음)
- status 응답 수신: `{"type": "status", "state": "idle", "mic": false, "bt": false}`
- 서버 로그: `클라이언트 연결` 기록

**검증 실패 시:** systematic-debugging → 서버 소켓/프로토콜 확인

---

## Task 3: 채팅 메시지 E2E 검증

채팅 메시지를 보내면 LLM API를 통해 AI 응답이 돌아오는지 확인한다.

**Step 1: 채팅 메시지 전송 및 응답 수신**

```python
# chat 메시지 전송
msg = json.dumps({"type": "chat", "text": "안녕!"}) + "\n"
writer.write(msg.encode())
await writer.drain()
# 응답 수신 (30초 타임아웃 - LLM API 호출 포함)
data = await asyncio.wait_for(reader.read(4096), timeout=30)
response = json.loads(data.decode().strip())
```

**Step 2: 검증 기준**

- `response["type"] == "chat_response"`
- `response["text"]` 가 비어있지 않은 한국어 텍스트
- `response["emotion"]` 이 valid emotion 중 하나 (neutral, happy, sad, angry, surprised, worried)
- 서버 로그: `채팅 수신`, `LLM 요청`, `채팅 응답 완료` 기록
- 서버 로그: ERROR 없음

**검증 실패 시:** systematic-debugging → API 키/모델/프롬프트 확인

---

## Task 4: 설정 관련 명령어 검증

/status, /settings, /set 명령이 정상 동작하는지 확인한다.

**Step 1: settings_request 검증**

```python
msg = json.dumps({"type": "settings_request"}) + "\n"
# response["type"] == "settings_response"
# response["settings"]에 키-값 쌍이 있어야 함
```

**Step 2: setting 변경 검증**

```python
msg = json.dumps({"type": "setting", "key": "character_name", "value": "테스트봇"}) + "\n"
# response["type"] == "setting_ack"
# response["success"] == True
```

**Step 3: 변경 확인**

```python
# settings_request 다시 전송 → character_name이 "테스트봇"인지 확인
```

**검증 실패 시:** systematic-debugging → MessageHandler 라우팅, ConfigManager 확인

---

## Task 5: 서버 로그 최종 검증

전체 테스트 동안 서버 로그에 예상치 못한 ERROR/WARNING이 없는지 확인한다.

**Step 1: 서버 로그 파일 전체 검토**

```bash
grep -i "error\|exception\|traceback" logs/app.log
```

**Step 2: 검증 기준**

- 예상치 못한 ERROR 없음
- 예상치 못한 Exception traceback 없음
- 모든 대화 흐름이 정상 기록됨

**Step 3: 서버 정상 종료 확인**

서버에 SIGTERM 전송 → `감성형 캐릭터 채팅 서비스 종료` 로그 확인

---

## 수정 대상 파일 요약

| Task | 검증 대상 | 성공 기준 |
|------|----------|----------|
| 1 | 서버 시작 | ERROR 없이 포트 9999 리슨 |
| 2 | TCP 연결 | status 응답 정상 수신 |
| 3 | 채팅 E2E | AI 응답 + emotion 정상 수신 |
| 4 | 설정 명령 | settings/setting_ack 정상 |
| 5 | 로그 최종 | ERROR/Exception 없음 |
