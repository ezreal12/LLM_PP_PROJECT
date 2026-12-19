# 클라 assistant 수신 한 줄 깊이 분석 — 13.2초 침묵의 정체와 streaming 도입 가능성

## 1. 메타

- **작성일**: 2026-04-27
- **작성자**: Sub-agent (분석 전용, 코드 미수정)
- **분석 범위**: 채팅 1턴 E2E 측정에서 발견된 두 번째 anomaly — "**클라 `[recv] start type=ConversationEntry msg_138`** at 16:46:55.070 KST" 한 줄
- **클릭 → 수신**: 16:46:39.564 → 16:46:55.070 = **+15506ms (15.5초 사용자 체감 침묵)**
- **이 중 LLM 호출만**: 16:46:41.822 → 16:46:55.106 = **13.2초 (전체 15.5초의 85%)**
- **사용한 스킬 (using-superpowers)**:
  - `software-architecture` — 메시지 프로토콜/이벤트 루프/스레드풀 구조 분석
  - `systematic-debugging` — Phase 1(현상→원인 가설→코드로 검증) 적용
  - `root-cause-tracing` — 클라이언트 한 줄에서 출발해 서버 LLM 엔진 → BT 송신 → 안드 ChatViewModel UI 반영까지 호출 스택 역추적
- **memory hit/miss**:
  - **hit**: `/home/ubuntu/.claude/projects/-home-ubuntu-first/memory/bluetooth-protocol-flow-analysis.md`(JSON+`\n` 라인 프로토콜 사양·청킹 결함 항목), `openrouter-langchain-persistent-memory-integration.md`(LangChain `langchain_openai.ChatOpenAI` + OpenRouter는 streaming 지원), `emotional-chat-audio-speech-module-analysis.md`(TTS/AudioPlayer 구조)
  - **miss**: 없음. Tavily MCP 검색 0회 (메모리만으로 충분)
- **검토 대상 로그/타임라인**:
  - 클라: `[sendMessage] click @16:46:39.564` → `[recv] start type=ConversationEntry msg_138 @16:46:55.070` → `[recvMessage] arrival isFromUser=false textLen=738 emotion=neutral @16:46:55.070` → `[recvMessage] displayed displayDurMs=0 @16:46:55.070`
  - 서버: `LLM 호출 시작 (gpt-5-mini, history=4턴) @16:46:41.822` → `LLM 응답 완료 (13.2s, 865자) @16:46:55.106` → `conversation_entry 송신 1520B @16:46:55.163`

---

## 2. 축 1 — 13.2초 침묵의 본질: LLM `stream=False`로 전체 응답 도착까지 폰은 완전 침묵

### 2.1 코드 증거 — `astream` 미사용, `ainvoke` 단일 호출

`/home/ubuntu/first/emotional-chat/src/llm/engine.py:163`:

```python
response = await self._llm.ainvoke(messages)
```

전체 모듈에서 `astream`/`stream`/`SSE` 키워드 0건 (`grep -rn "stream\|astream" src/llm/` 확인). LangChain `ChatOpenAI.ainvoke()`는 OpenRouter SSE 스트림이 끝날 때까지 await하며, 토큰 도달 시점마다 yield하지 않는다. 즉 **865자(=대략 600~800 토큰) 전체가 모이는 13.2초 동안 서버 코루틴 자체가 `await` 지점에서 봉인됨.** 이 지점에서 `_process_message` 다음 줄(`make_conversation_entry` 송신)도 도달 불가 → BT 채널에는 한 바이트도 안 나감 → **클라는 "thinking 표시 없이 빈 화면"을 13초 본다.**

### 2.2 "왜 stream을 안 쓰는가" — 4가지 추정 이유의 비판적 평가

| 이유 | 타당성 | 평가 |
|---|---|---|
| **(A) JSON 응답 형식 제약** — `{"text":"...","emotion":"...","user_emotion":"...","voice_settings":{...}}` 통째로 받아야 `ResponseParser.parse()`가 emotion 추출 가능 (`prompts.py:240-252`, `response_parser.py:39-78`) | **★★★★★ 가장 강함** | 현재 프롬프트는 응답 전체를 JSON으로 강제하므로 partial 토큰을 받아도 **JSON-incomplete 상태에서 emotion/voice_settings를 안전 추출 불가**. 단, 텍스트 본문은 JSON `"text":"..."` 안의 substring이므로 **streaming JSON parser**(예: `ijson`, 또는 단순 `re.search(r'"text"\s*:\s*"((?:[^"\\]|\\.)*)', buf)`로 partial 추출)는 가능. 다만 escape 처리/UTF-8 부분문자/이모지 surrogate를 안전하게 stream 파싱하는 구현 비용이 작지 않다. 즉 막힌 게 아니라 **귀찮음**. |
| **(B) BT RFCOMM 라인 프로토콜 한계** — `protocol.py:117` `json.dumps(msg) + "\n"` line-delimited. partial JSON 한 줄을 보내면 클라 `MessageParser.feed()` (`MessageParser.kt:43`)가 `\n` 만나기 전엔 메시지를 발행하지 않음 | **★★★ 부분적** | 이는 "현재 프로토콜이 partial 텍스트 송신을 지원 안 함"의 의미일 뿐. 새 메시지 타입 `conversation_entry_partial` (별도 라인 단위 메시지)을 추가하면 line-delimited 그대로 유지하면서 chunk streaming 가능. **이미 `image_chunk`(`protocol.py:80-81`)가 같은 패턴**으로 잘 작동 중 — 즉 본 시스템에서 검증된 패턴이다. RFCOMM 측 한계는 변명에 가깝다. |
| **(C) TTS는 어차피 전체 문장 필요 → streaming 의미 없음** | **★★ 약함** | TTS(GeminiTTS) 입력이 batch라서 LLM-텍스트가 다 모인 뒤에 합성을 시작해야 한다는 건 사실 (`orchestrator.py:514` `await self._tts.synthesize(response.text, ...)`). **하지만 사용자 체감 측면에서는 텍스트가 점진 표시되는 것만으로도 "응답 시작" 신호가 생기므로 가치가 크다.** TTS 시작은 LLM 종료 후로 미뤄도 되고, 텍스트 표시는 streaming으로 즉시 시작하는 분리 운영이 가능하다. 이 이유는 streaming 도입 거부 근거가 못 된다. |
| **(D) 단순히 미구현** | **★★★★ 강함** | `engine.py`에는 `chat()`/`raw_chat()` 모두 `ainvoke()`만 사용. `astream` 호출 0건. `astream` 핸들링용 partial 콜백 인터페이스도 없음. **결론: 의도적으로 끈 게 아니라 처음부터 안 만들었다.** 이력상 시간 압박 + JSON 응답 강제로 이유 (A)와 결합되어 "non-stream 1턴이 가장 단순"이라는 선택을 한 것으로 추정. |

**비판적 결론**: streaming 미사용은 단일 강력한 이유가 아니라 (A)+(D)의 합작이다. (B)는 우회 가능, (C)는 부분만 적용. 즉 **기술적으로 막힌 게 아니라 디자인 선택의 결과**이며, 사용자 응답 지연 13초 대부분이 여기에서 나온다.

### 2.3 첫 토큰 도달 시각 추정 (streaming 도입 시)

OpenRouter gpt-5-mini의 일반적 latency:
- TTFB(Time-To-First-Byte, SSE): 600~1500ms (히스토리 4턴+system 프롬프트 길이 1~3KB 기준)
- 응답 토큰 throughput: 50~120 tok/s (OpenAI 호환 gpt-5-mini class)
- 865자 ≈ 700 tok → 8~14s (현재 측정 13.2s와 정합)

따라서 **streaming 도입 시 첫 토큰 도달 ≈ +1~2초** (서버 클릭 후 +2.3초~+3.3초). 클라 화면에 "..." 또는 점진 텍스트가 1~2초 안에 시작 → **사용자 체감 "응답 시작 지연" 13.2초 → 1.5초로 단축 (약 88% 개선)**. 마지막 토큰까지의 총 시간은 거의 같음에도 체감 차이는 압도적.

---

## 3. 축 2 — MessageProtocol 한계와 partial 메시지 도입 영향 평가

### 3.1 현재 스키마 (검증 완료)

- 형식: **JSON + `\n`**, UTF-8, MAX 32KB (`/home/ubuntu/first/emotional-chat/src/bluetooth/protocol.py:12,117-124`)
- 클라 파서: `MessageParser.kt:43-99` — StringBuilder 버퍼에 누적, `\n` 만날 때마다 `protocol.deserialize(line)`
- assistant 응답 메시지: `make_conversation_entry(entry)` → `{type:"conversation_entry", id, role, source, text, emotion, timestamp}` 1520B 단발 송신 (`protocol.py:213-233`, `orchestrator.py:481-483`)
- **검증된 chunk 패턴 존재**: `image_stream_start` / `image_chunk(seq)` / `image_stream_stop` (`protocol.py:79-81`, `handler.py:283-388`) — 이미 운영 중. 같은 ID로 chunk를 묶고 STOP에서 `assemble()`. 이 패턴을 텍스트에도 그대로 적용 가능.

### 3.2 신규 메시지 타입 도입 제안

```
RPi -> Android:
  type: "conversation_entry_partial"
  id: "msg_138"             // 최종 conversation_entry id와 동일
  role: "assistant"
  source: "text"|"voice"|"image"
  seq: 0,1,2,...            // 단조증가
  text_chunk: "..."          // 누적이 아닌 델타. 클라가 append.
  is_final: false           // 마지막 청크에서만 true
  // 마지막 청크일 때만 추가:
  emotion: "neutral"
  timestamp: 1714175215106
```

### 3.3 클라/서버 변경 영향

| 영역 | 변경 | 위험 |
|---|---|---|
| 서버 `engine.py` | `ainvoke` → `astream`. 비-JSON streaming JSON parser(`partial_json` lib 또는 정규식 기반 substring 추출)로 `"text"` 필드만 점진 추출 후 청크 송신 | streaming JSON parser의 escape/UTF-8 partial 처리 정확성 — Python `json` 표준 라이브러리는 partial을 못 다루므로 외부 의존성 또는 자체 구현 필요. **이 부분이 도입의 진짜 비용** |
| 서버 `protocol.py` | `make_conversation_entry_partial(...)` 팩토리 추가. 32KB 제한은 작은 청크에서 자동 만족 | 낮음 |
| 서버 `orchestrator.py:_process_message` | LLM 호출 부분을 콜백 형태로 변경. ConversationStore add는 최종 응답 도달 시 1회. 단기 기억 add도 최종 시점 1회 | `_short_mem.add_assistant_message`/`_conv_store.add` 호출 시점이 바뀌므로 진화/기억추출 트리거 위치도 일관 유지 필요 |
| 안드 `MessageProtocol.kt:206-` | `"conversation_entry_partial"` 케이스 추가 → `IncomingMessage.ConversationEntryPartial(id, seq, textChunk, isFinal, emotion?)` | 낮음 |
| 안드 `BluetoothRepository.processIncomingMessage` (`BluetoothRepository.kt:719-`) | 첫 partial 수신 시 placeholder ChatMessage 생성, 이후 partial은 동일 id의 메시지 text에 append. final 시 emotion 확정 | `chatRepository.addOrUpdateByServerId`는 이미 id 기반 갱신 인터페이스가 있으므로 무리 없음 |
| 안드 ChatViewModel `collectIncomingMessages` (`ChatViewModel.kt:407-425`) | 동일 — id 기반 갱신은 그대로 동작 | 낮음 |

### 3.4 비판적 지적: 트래픽 증가 우려는 미미

partial 청크를 100자(~150B) 단위로 보내면 865자 응답은 약 9개 청크. 청크당 JSON overhead ~80B → 9*230 = 2.1KB **vs** 단발 1520B. **+0.6KB/턴, RFCOMM 대역폭(~700kbps SPP) 대비 무시 가능 수준.** "트래픽 증가"는 streaming 거부 사유로 부적합.

---

## 4. 축 3 — 시계 어긋남 (간략, 다른 에이전트 위임)

클라 `[recv] start` ts 16:46:55.070 vs 서버 `conversation_entry 송신` ts 16:46:55.163 → **클라가 서버 송신보다 93ms 앞섬**. 이는 user echo 분석에서 다른 에이전트가 다루는 **클라/서버 단조 시계 미보정 + RPi5 chrony/NTP 동기화 부재**와 동일 원인일 가능성이 매우 높다. 본 분석에서는 **위임**한다.

다만 **본 한 줄에서만 추가로 지적할 점**: assistant 수신 lead 93ms는 user echo 사례(다른 에이전트 보고치 참조)와 비교했을 때 같은 부호·같은 자릿수면 시스템적 시계 오프셋, 다르면 RFCOMM 송수신 비대칭 + 클라 측 BT stack의 입력 타임스탬프 정책(인터럽트 시점 기준)일 수 있음. 두 사례를 함께 본 에이전트가 1ms-단위로 align 한 결과를 별도 보고할 것을 권장한다.

---

## 5. 축 4 — 4가지 개선안 비교, 선호 안, 단계적 마이그레이션

### 5.1 비교 표

| Option | 변경 범위 | 첫 토큰 체감 | 총 응답 시간 | 구현 비용 | 위험 | 회귀 가능성 |
|---|---|---|---|---|---|---|
| **A. 현 상태 + UX 보완 (typing indicator)** | 안드만. ChatViewModel에서 click→pipeline_status="thinking" 미수신시 자체 타이머로 "..." 표시 | 즉시 `...` 표시 (텍스트는 여전히 13초 후) | 동일 | XS (1~2일) | 거의 없음 | 낮음 |
| **B. LLM streaming + partial conversation_entry** | 서버 `engine.py` `astream`+streaming JSON parser, `protocol.py` 신메시지, 안드 partial 누적 | **~1.5초** (TTFB+SSE 첫 청크) | 동일 | M (1~2주) | streaming JSON 파싱 corner case, ConversationStore 저장 시점 변경 | 중간 |
| **C. 서버측 chunk 송신 (LLM은 non-stream)** | 서버에서 1520B를 200B씩 잘라 8청크. LLM 13초는 그대로 | 13초 그대로 (LLM 종료 후) | 동일 | S (3일) | 의미 미미 — LLM 13초 침묵을 못 줄임 | 낮음 |
| **D. JSON 응답 폐기 + emotion 별도 메시지** | 프롬프트 대규모 수정, voice_settings 분리 메시지 도입, evolution/memory_extraction 영향 | 1.5초 (Option B와 결합 시) | 동일 | L (3~4주) | 페르소나 프롬프트 결과 변동 → 캐릭터 톤 회귀 | 높음 |

### 5.2 선호 안: **B를 본선으로, A를 즉시 적용**

- **A**는 비용 거의 없이 "응답이 죽었나?" 의심 제거. 즉시 적용 가치 높음. 단 **사용자 체감 침묵의 본질은 못 풂** (텍스트가 여전히 13초 뒤에 등장).
- **B**가 본질 해결. 13초 침묵 → 1.5초로 단축, 사용자가 텍스트가 자라는 모습을 본다는 정성적 가치는 압도적.
- **C**는 효과가 거의 없으므로 **각하**.
- **D**는 페르소나 프롬프트가 그동안 튜닝된 자산을 흩뜨릴 위험이 크다. JSON 응답 자체는 나쁘지 않고, B에서 streaming JSON parser로 충분히 우회 가능하므로 **현 단계에서는 비추**.

### 5.3 단계적 마이그레이션 경로

| 기간 | 작업 | 산출물 |
|---|---|---|
| **1주차** | A 적용. ChatViewModel `[sendMessage] click` 직후 300ms timer로 "응답 생성 중..." placeholder ChatMessage 삽입. partial/final 어느 메시지든 도달 시 placeholder 교체 | 안드만 패치 1건 |
| **2~3주차** | B의 서버 측: `engine.py`에 `chat_stream(...)` 추가 (`astream` + partial JSON parser). 기존 `chat()`은 fallback로 유지. orchestrator의 `_process_message`를 streaming 분기 추가, feature flag(`config.json: llm.streaming=true`)로 토글 | 서버 모듈 추가, 단위 테스트 |
| **3~4주차** | B의 클라 측: `MessageProtocol.kt`에 `conversation_entry_partial` 케이스, `BluetoothRepository.processIncomingMessage`에서 동일 id partial append, ChatViewModel `[recvMessage] partial` 로그 추가 | 안드 패치, 통합 테스트 |
| **4주차 후반** | E2E 테스트: 클릭 → 첫 청크 도달 ≤ 2.5초 SLO. heartbeat 간섭 측정 (TTS 재생 80초 동안 ping 정상 진행 확인) | E2E 측정 보고서 |
| **장기** | (선택) D 검토. 단 B가 잘 작동하면 D 동기 약함 — 실측 후 재논의 | — |

---

## 6. 추가 — 수신 직후 TTS/오디오 재생이 BT 채널을 망가뜨리는 시퀀스

### 6.1 시퀀스 분해 (assistant 한 줄 도착 직후 ~130초)

`/home/ubuntu/first/emotional-chat/src/core/orchestrator.py:481-521`에서:

```
T+15.6s  await self._bt_server.send(make_conversation_entry(...))   # 1520B 송신 ← 분석 대상 한 줄
T+15.6s  TTS 합성 시작 (await self._tts.synthesize(...))             # ~36초
T+51.6s  TTS 합성 완료 → audio_bytes
T+51.6s  await self._player.play_wav(audio_bytes)                    # ~80초
T+131.6s 재생 완료
```

### 6.2 이벤트 루프 점유 평가

- `player.py:69` — `loop.run_in_executor(None, self._play_blocking, ...)` 로 `sd.play() + sd.wait()`를 default ThreadPoolExecutor에서 실행. **이벤트 루프 자체는 점유되지 않음** — 단, `_process_message` 코루틴은 80초 await.
- `server.py:243-263` `send()` — sock.send도 `run_in_executor(None, ...)`. **default ThreadPoolExecutor를 player와 공유**.
- `server.py:516-563` `_heartbeat_loop` — `asyncio.sleep(30)` 기반. ping 송신 시 `send()` 호출 → `state_lock` 경유 후 executor 위임.
- `server.py:402-477` `_recv_loop` — `loop.run_in_executor(None, client_sock.recv, 4096)`. 2초 timeout으로 폴링.

### 6.3 핫스팟: default executor + state_lock

**문제 1 — default ThreadPoolExecutor 공유**: `_play_blocking` (80s 블로킹 sd.wait), `client_sock.recv` (2s 폴링 반복), heartbeat `sock.send` (수십 ms) 가 모두 `run_in_executor(None, ...)`로 같은 풀을 사용. RPi5 4코어 → Python 3.x default workers는 `min(32, cpu+4)=8`이므로 풀 자체는 여유. 다만 **player가 1 worker를 80초 점유, recv가 1 worker를 항상 점유** → 6 worker 가용. heartbeat 1회는 무리 없음. **풀 고갈 위험은 낮으나, executor를 분리하지 않은 설계는 사고 시 장애 모드를 단일점화한다.**

**문제 2 — `state_lock`**: `send()` 진입 시 lock 잡고 socket ref capture(`server.py:246-251`), executor 위임. heartbeat의 ping send도 동일 lock 경유. **전송이 동시에 발생하면 직렬화됨**. 80초 재생 중에는 send가 자주 일어나지 않으므로 큰 문제는 아니나, partial streaming 도입(Option B)으로 전송 빈도가 크게 늘면 lock contention이 증가한다. **B 도입 시 send 경로의 lock 범위 축소 또는 send queue 도입을 검토할 것.**

**문제 3 — TTS+재생 116초 동안 ping은 4회**: heartbeat 30초 간격이므로 116초 동안 4회 ping. 각 ping은 `send()` 정상 동작 → 안드 측 `[heartbeat] ping recv` + `pong sent` 로그가 30초 간격으로 찍혀야 정상. 만약 사용자가 보고하는 "TTS 재생 중 끊김"이 실제로 있었다면, 가능성은:
  - 안드 측 BT InputStream이 재생 중인 다른 스트림(SCO 등)과 자원 경합
  - sd 라이브러리(PortAudio/ALSA)의 USB 오디오 점유가 BT 라디오와 인터럽트/USB 버스 간섭 (RPi5는 BT/Wi-Fi 콤보 칩이지만 USB 오디오는 별도)
  - **이 부분은 본 분석 한 줄 범위 밖**이지만, B 도입 후 partial 송신 빈도가 늘면 위 간섭이 표면화될 수 있으므로 측정 필요

### 6.4 결론

수신 한 줄 자체는 BT를 망가뜨리지 않으나, **그 한 줄 도착 직후 시작되는 TTS+재생 116초 시퀀스가 default executor와 state_lock을 통해 잠재적 직렬화 지점을 만든다.** Option B 도입 시 send 빈도가 증가하므로 동시에 (a) 별도 executor 분리, (b) send 경로 lock 범위 축소를 함께 검토해야 한다.

---

## 7. 메인 에이전트 후속 검증/측정 작업 (실행 가능 명령)

1. **streaming 가능성 사전 확인 — OpenRouter gpt-5-mini SSE 응답 체크**
   ```bash
   curl -N https://openrouter.ai/api/v1/chat/completions \
     -H "Authorization: Bearer $OPENROUTER_API_KEY" \
     -H "Content-Type: application/json" \
     -d '{"model":"openai/gpt-5-mini","stream":true,"messages":[{"role":"user","content":"한국어로 200자 답변"}]}' \
     | head -50
   ```
   기대: `data: {"choices":[{"delta":{"content":"..."}}]}` 라인이 토큰 단위로 들어옴. TTFB 측정.

2. **서버 LLM 엔진 streaming 미사용 재확인 (코드)**
   ```bash
   grep -rn "ainvoke\|astream\|stream" /home/ubuntu/first/emotional-chat/src/llm/
   ```
   기대: `engine.py:163` `ainvoke` 만 등장, `astream` 0건.

3. **BT 메시지 타입 enum 위치 확인 (도입 지점)**
   ```bash
   grep -n "CONVERSATION_ENTRY\|conversation_entry" \
     /home/ubuntu/first/emotional-chat/src/bluetooth/protocol.py \
     /home/ubuntu/first/android/app/src/main/java/com/emotionalchat/bluetooth/MessageProtocol.kt \
     /home/ubuntu/first/android/app/src/main/java/com/emotionalchat/data/model/BtMessage.kt
   ```
   기대: 서버 `protocol.py:31`, 안드 `MessageProtocol.kt:213` / `BtMessage.kt:223,367` 매칭. 새 타입 추가 시 이 5곳을 동기 수정해야 함.

4. **TTS+재생 동안 heartbeat 정상 동작 측정 (회귀 방지 baseline)**
   - 폰: `adb logcat -s BTBluetoothRepository | grep '\[heartbeat\]'` 로 30초 간격 ping/pong 시각 4개 캡처
   - 서버: `journalctl -u emotional-chat -f | grep heartbeat` 로 ping 송신 시각 4개 캡처
   - 한 채팅 턴(텍스트 1500B + TTS 30~40초 + 재생 60~90초) 동안 ping 미스 0건임을 확인. 이 baseline이 있어야 Option B 도입 후 회귀 검증이 가능.

5. **streaming JSON parser 후보 평가**
   - 후보: `partial-json-parser` (PyPI, https://pypi.org/project/partial-json-parser/), `ijson`(streaming pull parser), 자체 정규식 (`re.search(r'"text"\s*:\s*"((?:\\.|[^"\\])*)', buf)` + escape unescape)
   - 결정 기준: (a) 한국어 surrogate pair/이모지 partial 안전성, (b) 의존성 추가 가능 여부(현재 `requirements.txt` 확인), (c) 라이센스
   ```bash
   grep -n "partial\|ijson" /home/ubuntu/first/emotional-chat/requirements*.txt 2>/dev/null
   ls /home/ubuntu/first/emotional-chat/requirements*.txt
   ```

---

## 8. 참고/근거

### 8.1 코드 file:line

- `/home/ubuntu/first/emotional-chat/src/llm/engine.py:163` — `await self._llm.ainvoke(messages)` (단일 호출, streaming 미사용)
- `/home/ubuntu/first/emotional-chat/src/llm/engine.py:63-70` — `ChatOpenAI(...)` 생성, `streaming=True` 옵션 미설정
- `/home/ubuntu/first/emotional-chat/src/llm/prompts.py:240-252` — JSON 응답 형식 강제 프롬프트
- `/home/ubuntu/first/emotional-chat/src/llm/response_parser.py:39-78` — JSON 파싱 → emotion 추출 (전체 응답 필요)
- `/home/ubuntu/first/emotional-chat/src/core/orchestrator.py:455-466` — LLM 호출 + circuit breaker
- `/home/ubuntu/first/emotional-chat/src/core/orchestrator.py:481-483` — `make_conversation_entry` 단발 송신
- `/home/ubuntu/first/emotional-chat/src/core/orchestrator.py:502-521` — TTS 합성 + 오디오 재생 직렬 await
- `/home/ubuntu/first/emotional-chat/src/audio/player.py:67-71` — `run_in_executor(None, self._play_blocking, ...)` (default executor)
- `/home/ubuntu/first/emotional-chat/src/bluetooth/server.py:28-29` — `HEARTBEAT_INTERVAL=30`, `HEARTBEAT_MAX_MISS=3`
- `/home/ubuntu/first/emotional-chat/src/bluetooth/server.py:243-278` — `send()` (state_lock + run_in_executor)
- `/home/ubuntu/first/emotional-chat/src/bluetooth/server.py:516-567` — `_heartbeat_loop`
- `/home/ubuntu/first/emotional-chat/src/bluetooth/protocol.py:79-81` — `image_stream_start/chunk/stop` (검증된 chunk 패턴)
- `/home/ubuntu/first/emotional-chat/src/bluetooth/protocol.py:117-124` — `encode()` JSON+`\n`, MAX 32KB
- `/home/ubuntu/first/emotional-chat/src/bluetooth/protocol.py:213-233` — `make_conversation_entry`
- `/home/ubuntu/first/emotional-chat/src/bluetooth/handler.py:283-388` — image chunk handler (참조 패턴)
- `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/bluetooth/MessageParser.kt:43-99` — `\n` 기반 라인 파서
- `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/bluetooth/MessageProtocol.kt:213-220` — `conversation_entry` deserialize
- `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/bluetooth/BluetoothRepository.kt:719-732` — ConversationEntry 수신 처리
- `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/viewmodel/ChatViewModel.kt:407-425` — `[recvMessage] arrival/displayed` 로그

### 8.2 메모리 hit 인용

- `bluetooth-protocol-flow-analysis.md` §1.1, §3.3 결함 4 ("대용량 메시지 청킹 메커니즘 부재") — 현재 image_chunk가 이 결함을 부분 해결, 텍스트도 같은 패턴 적용 가능
- `openrouter-langchain-persistent-memory-integration.md` §"LangChain + OpenRouter 연동" — `langchain-openrouter`/`ChatOpenAI`는 streaming 지원 (1st-party). 본 프로젝트는 `ChatOpenAI`만 쓰며 streaming 옵션 미활성

### 8.3 외부(Tavily) 검색

- 본 분석에서는 0회. 메모리 + 코드만으로 결론 도출.

---

## 9. 핵심 결론 (요약)

1. 사용자가 보는 15.5초 침묵 중 **13.2초(85%)는 LLM `ainvoke` non-streaming** 때문이며, 이는 `engine.py:163` 한 줄의 디자인 선택으로 결정된다.
2. JSON 응답 형식 강제(emotion/voice_settings 추출용)가 streaming 미도입의 가장 강한 변명이지만, **streaming JSON parser로 우회 가능**하며 본질적 차단 사유가 되지 못한다.
3. **권장**: Option A(typing indicator, 1주) + Option B(LLM streaming + `conversation_entry_partial` 메시지, 3주). B 도입 시 첫 토큰 체감 **13.2초 → 1.5초** 단축 추정.
4. 서버 `image_stream_*` 패턴이 이미 검증 운영 중이므로 텍스트 partial 메시지 추가는 **신규 발명이 아닌 기존 패턴의 복제**다 — 위험 매우 낮음.
5. **위험**: streaming JSON partial parser의 한국어/이모지 surrogate 처리, ConversationStore/단기기억 저장 시점 변경, default executor + state_lock의 lock contention 증가. B 도입 시 함께 측정·완화 필요.
