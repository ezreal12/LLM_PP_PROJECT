# 메모리 레이어 LangMem 기반 교체 + B/C 카테고리 기능 통합 플랜

> 작성일: 2026-03-03
> 기반: 미테스트 기능 분석 보고서 (2026-03-03) + 브레인스토밍 결과

---

## 목표

1. 메모리 추출 시스템을 LangMem SDK로 교체 (B1)
2. 단기→장기 기억 이관 로직 추가 (B2)
3. 사용자 프로필 자동 학습 추가 (B3)
4. 블루투스 연결/해제 이벤트 발행 추가 (B4)
5. 선제 대화 엔진 시작 추가 (B5)
6. RFCOMM 블루투스 서버 구현 (C5)
7. systemd 서비스 파일 생성 (C6)

## 아키텍처 결정

- **LangMem API**: `create_memory_manager` (stateless 추출) 사용
- **저장소**: 기존 `LongTermMemory` SQLite 유지 + LangMem 출력 어댑터
- **추출 타이밍**: `memory_extraction_interval`(5턴)마다 백그라운드 실행
- **ShortTermMemory**: deque 유지 + 요약 이관 로직 추가
- **오케스트레이터**: 기존 구조 유지, 호출부만 수정

---

## Task 1: LangMem 의존성 설치 및 환경 준비

**Files:**
- Modify: `emotional-chat/requirements.txt`

**Steps:**
1. `requirements.txt`에 `langmem>=0.0.30` 추가
2. `pip install --user langmem` 실행
3. import 테스트: `python3 -c "from langmem import create_memory_manager; print('OK')"`

**검증:** import 성공, 에러 없음

---

## Task 2: LangMem 기반 메모리 추출 통합 (B1 + B3)

기존 `build_memory_extraction_prompt()`를 LangMem `create_memory_manager`로 교체하고,
추출된 기억을 장기 메모리에 저장 + 사용자 프로필 자동 학습까지 연결한다.

**Files:**
- Modify: `emotional-chat/src/core/orchestrator.py`
- Modify: `emotional-chat/src/memory/long_term.py` (필요시 어댑터)

**Steps:**

### Step 1: orchestrator.py에 LangMem 초기화 추가

`__init__`에서:
```python
from langmem import create_memory_manager

# LangMem 메모리 매니저 초기화
self._memory_manager = create_memory_manager(
    self._llm._llm,  # ChatOpenAI 인스턴스 전달
    instructions="사용자에 대한 사실 정보, 감정 상태, 중요한 경험, 선호도를 추출하세요. 한국어로 추출하세요.",
    enable_inserts=True,
    enable_updates=True,
    enable_deletes=False,
)
self._memory_extraction_interval = config.get("conversation", "memory_extraction_interval") or 5
```

### Step 2: _on_chat()에 백그라운드 기억 추출 추가

`_on_chat()` 메서드의 Step 9 (proactive.record_activity()) 이후에:
```python
# 10. 기억 추출 (N턴마다 백그라운드)
turn = self._short_mem.turn_count
if turn > 0 and turn % self._memory_extraction_interval == 0:
    asyncio.create_task(self._extract_and_store_memories())
```

### Step 3: _extract_and_store_memories() 메서드 구현

```python
async def _extract_and_store_memories(self) -> None:
    """LangMem으로 기억 추출 후 장기 메모리 + 사용자 프로필에 저장 (백그라운드)"""
    try:
        recent = self._short_mem.get_recent(10)
        if not recent:
            return

        # LangMem으로 기억 추출
        extracted = await self._memory_manager.ainvoke({"messages": recent})

        for mem in extracted:
            content = mem.content
            # content가 Memory 객체일 경우 .content 속성 접근
            text = content.content if hasattr(content, 'content') else str(content)

            # 장기 메모리에 저장
            category = "fact"  # LangMem은 카테고리를 직접 분류하지 않으므로 기본값
            self._long_mem.store(
                category=category,
                content=text,
                importance=0.7,
            )

            # B3: 사용자 프로필 자동 학습
            self._user_profile.add_known_fact(text)

        if extracted:
            logger.info("기억 추출 완료: %d개 저장", len(extracted))

    except Exception as e:
        logger.error("기억 추출 오류: %s", e)
```

### Step 4: build_memory_extraction_prompt()를 deprecated 처리

`src/llm/prompts.py`의 `build_memory_extraction_prompt()`에 deprecated 주석만 추가.
실제 삭제는 하지 않음 (하위 호환성).

**검증:**
- 서버 시작 후 5턴 이상 대화
- 로그에 "기억 추출 완료: N개 저장" 확인
- `data/memory.db`에 기억 저장 확인

---

## Task 3: 단기기억 → 장기기억 요약 이관 (B2)

ShortTermMemory의 deque가 꽉 찰 때 오래된 메시지를 요약하여 장기 기억으로 이관한다.

**Files:**
- Modify: `emotional-chat/src/memory/short_term.py`
- Modify: `emotional-chat/src/core/orchestrator.py`

**Steps:**

### Step 1: ShortTermMemory에 overflow 감지 메서드 추가

```python
def get_overflow_messages(self) -> list[dict]:
    """deque 용량 90% 이상일 때 가장 오래된 메시지 5개 반환 (이관용)"""
    if len(self._history) >= self._window_size * 0.9:
        return list(self._history)[:5]  # 가장 오래된 5개
    return []

def remove_oldest(self, count: int) -> None:
    """가장 오래된 메시지 N개 제거"""
    for _ in range(min(count, len(self._history))):
        self._history.popleft()
```

### Step 2: orchestrator에 이관 로직 추가

`_on_chat()`에서 기억 추출과 함께:
```python
# 11. 단기→장기 이관 (deque 90% 이상 시)
overflow = self._short_mem.get_overflow_messages()
if overflow:
    asyncio.create_task(self._migrate_to_long_term(overflow))
```

### Step 3: _migrate_to_long_term() 구현

```python
async def _migrate_to_long_term(self, messages: list[dict]) -> None:
    """오래된 단기 기억을 요약하여 장기 기억으로 이관"""
    try:
        extracted = await self._memory_manager.ainvoke({"messages": messages})
        for mem in extracted:
            text = mem.content.content if hasattr(mem.content, 'content') else str(mem.content)
            self._long_mem.store(category="summary", content=text, importance=0.5)

        if extracted:
            logger.info("단기→장기 이관 완료: %d개", len(extracted))
    except Exception as e:
        logger.error("단기→장기 이관 오류: %s", e)
```

**검증:**
- 20턴 이상 대화 진행
- 로그에 "단기→장기 이관 완료" 확인

---

## Task 4: 블루투스 연결/해제 이벤트 발행 (B4)

BluetoothServer의 _handle_connection()에서 클라이언트 연결/해제 시
AppState.set_bt_connected()를 호출하여 이벤트를 발행한다.

**Files:**
- Modify: `emotional-chat/src/bluetooth/server.py`

**Steps:**

### Step 1: BluetoothServer에 app_state 의존성 추가

`__init__`에 `app_state` 파라미터 추가:
```python
def __init__(self, bt_config, on_message, app_state=None, tcp_mode=False, tcp_port=9999):
    self._app_state = app_state
```

### Step 2: _handle_connection()에 이벤트 발행 추가

연결 시 (self._is_connected = True 직후):
```python
if self._app_state:
    await self._app_state.set_bt_connected(True)
```

해제 시 (finally 블록, self._is_connected = False 직후):
```python
if self._app_state:
    await self._app_state.set_bt_connected(False)
```

### Step 3: orchestrator.py에서 app_state 전달

BluetoothServer 생성 시:
```python
self._bt_server = BluetoothServer(
    bt_config=config.get_section("bluetooth"),
    on_message=self._msg_handler.handle,
    app_state=self._app_state,  # 추가
    tcp_mode=True,
    tcp_port=9999,
)
```

**검증:**
- TCP 클라이언트 연결 시 로그에 "블루투스 연결 상태 변경" 확인
- 연결 해제 시 동일 로그 확인

---

## Task 5: 선제 대화 엔진 시작 (B5)

orchestrator.start()에서 ProactiveEngine.start()를 호출하고 enabled=True로 설정한다.

**Files:**
- Modify: `emotional-chat/src/core/orchestrator.py`

**Steps:**

### Step 1: start()에 proactive 시작 추가

```python
async def start(self) -> None:
    await self._bt_server.start()
    # 선제 대화 엔진 시작
    self._proactive.enabled = True
    await self._proactive.start()
    logger.info("선제 대화 엔진 시작")
    logger.info("TCP 서버 시작 (port=%d)", self._bt_server.get_port())
```

### Step 2: stop()에서 proactive 정리 확인

현재 `await self._proactive.stop()`이 이미 있으므로 확인만.

**검증:**
- 서버 시작 로그에 "선제 대화 엔진 시작" 확인
- 60초 침묵 후 선제 대화 트리거 로그 확인 (선택적)

---

## Task 6: RFCOMM 블루투스 서버 구현 (C5)

BluetoothServer의 tcp_mode=False 분기에 실제 RFCOMM 서버 코드를 구현한다.
하드웨어 없이도 코드는 작성하되, 실제 동작은 BT 하드웨어 연결 후 테스트한다.

**Files:**
- Modify: `emotional-chat/src/bluetooth/server.py`

**Steps:**

### Step 1: RFCOMM 서버 시작 로직 구현

```python
if self._tcp_mode:
    # 기존 TCP 코드 유지
else:
    # RFCOMM 서버
    import bluetooth
    self._bt_socket = bluetooth.BluetoothSocket(bluetooth.RFCOMM)
    self._bt_socket.bind(("", bluetooth.PORT_ANY))
    self._bt_socket.listen(1)

    uuid = "00001101-0000-1000-8000-00805F9B34FB"
    bluetooth.advertise_service(
        self._bt_socket, self._device_name,
        service_id=uuid,
        service_classes=[uuid, bluetooth.SERIAL_PORT_CLASS],
        profiles=[bluetooth.SERIAL_PORT_PROFILE],
    )
    # asyncio 루프에서 accept 대기
    loop = asyncio.get_event_loop()
    self._accept_task = asyncio.create_task(self._rfcomm_accept_loop())
```

### Step 2: RFCOMM accept 루프 및 메시지 처리

비동기 래핑으로 blocking accept를 처리:
```python
async def _rfcomm_accept_loop(self):
    loop = asyncio.get_event_loop()
    while self._running:
        client_sock, addr = await loop.run_in_executor(None, self._bt_socket.accept)
        # asyncio StreamReader/Writer 래핑 또는 직접 처리
        asyncio.create_task(self._handle_rfcomm_client(client_sock, addr))
```

### Step 3: PyBluez import 에러 처리

하드웨어 미연결 환경에서 import 실패를 graceful하게 처리:
```python
try:
    import bluetooth
    HAS_BLUETOOTH = True
except ImportError:
    HAS_BLUETOOTH = False
    logger.warning("PyBluez 미설치 - RFCOMM 모드 사용 불가, TCP 모드만 가능")
```

**검증:**
- `HAS_BLUETOOTH=False` 환경에서 TCP 모드 정상 동작 확인
- PyBluez 코드 문법 오류 없음 확인 (import 테스트)

---

## Task 7: systemd 서비스 파일 생성 (C6)

라즈베리파이 부팅 시 자동 시작을 위한 systemd 서비스 파일을 생성한다.

**Files:**
- Create: `emotional-chat/tools/emotional-chat.service`
- Create: `emotional-chat/tools/install-service.sh`

### Step 1: systemd 서비스 파일

```ini
[Unit]
Description=Emotional Character Chat Service
After=network.target bluetooth.service
Wants=bluetooth.service

[Service]
Type=simple
User=ubuntu
Group=ubuntu
WorkingDirectory=/home/ubuntu/first/emotional-chat
ExecStart=/usr/bin/python3 /home/ubuntu/first/emotional-chat/main.py
Restart=on-failure
RestartSec=10
StandardOutput=journal
StandardError=journal
SyslogIdentifier=emotional-chat
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
```

### Step 2: 설치 스크립트

```bash
#!/bin/bash
# systemd 서비스 설치 스크립트
sudo cp emotional-chat.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable emotional-chat.service
echo "서비스 등록 완료. 시작: sudo systemctl start emotional-chat"
```

**검증:**
- 서비스 파일 문법 검증: `systemd-analyze verify` (가능한 경우)
- 설치 스크립트 실행 권한 확인

---

## Task 8: E2E 통합 검증

모든 변경사항을 포함하여 서버를 시작하고, TCP 클라이언트로 전체 기능을 검증한다.

**Steps:**
1. 서버 시작 → ERROR 없이 포트 9999 리슨
2. TCP 연결 → status 응답 정상
3. 5턴 이상 채팅 → AI 응답 + 기억 추출 로그 확인
4. 설정 변경 → setting_ack 정상
5. 서버 로그 → ERROR/Exception 없음
6. 서버 종료 → 정상 종료 로그 확인
7. `data/memory.db`에 추출된 기억 확인

**검증 체크리스트:**
- [ ] 서버 ERROR 없이 시작
- [ ] LangMem 초기화 성공 로그
- [ ] 선제 대화 엔진 시작 로그
- [ ] 5턴 대화 후 기억 추출 성공
- [ ] 사용자 프로필에 fact 자동 추가
- [ ] BT 연결/해제 이벤트 로그
- [ ] 전체 로그에 예상치 못한 ERROR 없음

---

## 수정 대상 파일 요약

| Task | 파일 | 작업 |
|------|------|------|
| 1 | `requirements.txt` | langmem 추가 |
| 2 | `src/core/orchestrator.py` | LangMem 통합 + 기억 추출 + 프로필 학습 |
| 2 | `src/memory/long_term.py` | 어댑터 (필요시) |
| 3 | `src/memory/short_term.py` | overflow 감지 + 이관 메서드 |
| 3 | `src/core/orchestrator.py` | 이관 로직 추가 |
| 4 | `src/bluetooth/server.py` | BT 연결 이벤트 |
| 4 | `src/core/orchestrator.py` | app_state 전달 |
| 5 | `src/core/orchestrator.py` | proactive.start() 추가 |
| 6 | `src/bluetooth/server.py` | RFCOMM 구현 |
| 7 | `tools/emotional-chat.service` | systemd 서비스 파일 생성 |
| 7 | `tools/install-service.sh` | 설치 스크립트 생성 |
| 8 | - | E2E 검증 |
