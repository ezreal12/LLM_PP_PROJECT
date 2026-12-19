# Phase 2 — 서버 모듈 계측 (emotional-chat)

선행 문서: [`00-overview.md`](00-overview.md), [`01-cross-cutting-infra.md`](01-cross-cutting-infra.md)
작업량: 2일 / 신규 파일 1개(pipeline.py 분리) / 수정 파일 약 22개
의존성: Phase 1 완료 (perf_log/logging_setup/protocol enrich)

## 0. 사전 작업: orchestrator.py 분리 (회귀 무결)

현재 `src/core/orchestrator.py`는 ~870줄. Phase 2에서 +90줄 추가하면 600줄 룰 위반. 따라서 **첫 커밋에서 기능 변경 없이 분리**한다.

### 분리 결과 (목표 라인수)
- `src/core/orchestrator.py` (~470줄): 의존성 초기화, 상태 관리, BT 시작, voice_loop, 설정 핸들러, 백그라운드 태스크
- `src/core/pipeline.py` (신규, ~400줄): `_process_message`, `_process_proactive_message`, 원격 오디오 처리, TTS 재생 로직 등 메시지 처리 본체

### 분리 절차
1. `MessagePipeline` 클래스를 `src/core/pipeline.py`에 신규 생성. 생성자에서 orchestrator의 `_conv_store`, `_short_mem`, `_memory_search`, `_prompt_builder`, `_llm`, `_llm_circuit`, `_tts`, `_player`, `_bt_server`, `_app_state`, `_dashboard` 등을 주입.
2. orchestrator의 `_process_message` (L315-470), `_on_audio_stream_stop` (L575-637) 등을 `MessagePipeline`으로 이동.
3. orchestrator는 `self._pipeline = MessagePipeline(...)` 보관 후 기존 호출처를 `self._pipeline.process_message(...)`로 위임.
4. 회귀 테스트: 단위테스트 전체 실행 + 1턴 채팅 수동 검증.

이 분리 자체는 별도 커밋으로 분리 (PR-2의 commit 1).

---

## 1. stage 카탈로그 (서버 측 전체)

이 카탈로그는 `tools/check_log_coverage.py`의 입력이 된다. 모든 stage는 한 사이클에 정확히 한 번 또는 정해진 횟수만큼 발생해야 한다.

| stage | 발생처 (file:line, Phase 2 후) | 레벨 | 빈도 | 비고 |
|-------|-------------------------------|------|------|------|
| `request_total` | pipeline.process_message 외곽 | INFO | 1/turn | enter+exit |
| `ingress` | process_message 진입 직후 | INFO | 1/turn | source/text 길이 |
| `conv_store_user` | conv_store.add(user) 호출 | DEBUG | 1/turn | DB write |
| `bt_send_user` | bt_server.send(user_entry) 호출 | DEBUG | 1/turn | size, conn_id |
| `short_mem_user` | short_mem.add_user_message | DEBUG | 1/turn | – |
| `memory_search` | memory_search.search | DEBUG | 1/turn | hits 수 |
| `prompt_build` | prompt_builder.build_system_prompt | DEBUG | 1/turn | char 길이 |
| `circuit_check` | llm_circuit.can_execute | DEBUG | 1/turn | open/closed |
| `llm_invoke` | engine.chat (외부 API) | INFO | 1/turn | model, input_tokens, output_tokens |
| `llm_parse` | response_parser.parse | DEBUG | 1/turn | emotion |
| `conv_store_assistant` | conv_store.add(assistant) | DEBUG | 1/turn | – |
| `short_mem_assistant` | short_mem.add_assistant_message | DEBUG | 1/turn | turn_count |
| `bt_send_assistant` | bt_server.send(assistant_entry) | INFO | 1/turn | **t₄ 종점** |
| `tts_request` | tts.synthesize 진입 | DEBUG | 0~1/turn | text_len, emotion |
| `tts_complete` | tts.synthesize 완료 | INFO | 0~1/turn | wav_size |
| `audio_play_start` | player.play_wav 진입 | DEBUG | 0~1/turn | – |
| `audio_play_complete` | player.play_wav 완료 | INFO | 0~1/turn | duration_sec |
| **음성 모드 추가** | | | | |
| `audio_chunk_recv` | bt handler `_handle_audio_chunk` | TRACE(throttled) | N/turn | seq, size — ThrottledStageLogger 사용 |
| `audio_stream_start` | bt handler `_handle_audio_stream_start` | INFO | 1/turn | – |
| `audio_stream_stop` | bt handler `_handle_audio_stream_stop` | INFO | 1/turn | total_chunks, duration |
| `wav_assemble` | remote_buffer.to_wav_bytes | DEBUG | 1/turn | wav_size |
| `stt_request` | stt_whisper.transcribe 진입 | DEBUG | 1/turn | wav_size |
| `stt_api` | Whisper API 라운드트립만 | INFO | 1/turn | API ms |
| `stt_filter` | no_speech_prob/blacklist 검사 | DEBUG | 1/turn | passed/dropped |
| `stt_complete` | transcribe 종합 elapsed | INFO | 1/turn | text_len |
| **로컬 음성 모드 추가** | | | | |
| `record_session` | recorder.record_until_silence | INFO | 1/turn | duration, frames |
| `vad_session` | record 내부 VAD 누적 | DEBUG(throttled) | N/turn | – |
| **부팅 시퀀스** | | | | |
| `boot_config_load` | main.py — config 파싱 | INFO | 1 | – |
| `boot_event_bus` | EventBus 인스턴스화 | DEBUG | 1 | – |
| `boot_components_init` | orchestrator.__init__ 전체 | INFO | 1 | – |
| `boot_audio_recorder_init` | AudioRecorder() | DEBUG | 1 | – |
| `boot_stt_init` | WhisperSTT() | DEBUG | 1 | – |
| `boot_tts_init` | GeminiTTS() | DEBUG | 1 | – |
| `boot_player_init` | AudioPlayer() | DEBUG | 1 | – |
| `boot_bt_start` | bt_server start_async 완료까지 | INFO | 1 | – |
| `boot_voice_loop_start` | voice_loop 자동 시작(있는 경우) | INFO | 0~1 | – |
| `boot_total` | main.py run() 외곽 | INFO | 1 | – |
| **BT 핸들러** | | | | |
| `handle_<msg_type>` | handler.py 각 _handle_* | DEBUG | per-msg | msg_type별 자동 명명 |
| **BT 송수신** | | | | |
| `bt_recv` | server._recv_loop 메시지 1건 처리 | DEBUG | per-msg | type, size, conn_id |
| `bt_serialize` | server.send 직렬화 구간 | DEBUG | per-send | size |
| `bt_socket_write` | server.send 소켓 write 구간 | DEBUG | per-send | size, conn_id |
| **메모리 백그라운드** | | | | |
| `memory_extract` | memory_extractor.extract_and_store | INFO | 주기 | extracted_count |
| `memory_promote` | 단기→장기 이관 | INFO | 주기 | – |
| `evolution_run` | character.evolution.run | INFO | 주기 | – |

총 stage 종류 ~40개. 한 음성 턴에서 발생하는 unique stage = 약 22개.

---

## 2. 모듈별 상세 변경

### 2.1 `src/core/pipeline.py` (분리 후 신규, +90줄 계측)

#### `process_message(text, source)` 외곽
```python
async def process_message(self, text: str, source: str) -> None:
    rid = new_request(prefix=source)
    async with timed_stage(
        "request_total", logger,
        level_enter=logging.INFO, level_exit=logging.INFO,
        msg_enter=f"메시지 수신 (source={source}): {text[:50]}",
        msg_exit="파이프라인 완료 (server-side)",
        extra={"source": source, "text_len": len(text)},
    ):
        await self._do_process(text, source)
```

#### `_do_process` 내부에서 각 단계
```python
async def _do_process(self, text: str, source: str) -> None:
    await self._app_state.set_status(AppStatus.THINKING)
    if self._dashboard: self._dashboard.update_status(status="thinking")

    # 1. ConversationStore 저장 (user)
    if source != "proactive":
        async with timed_stage("conv_store_user", logger):
            user_entry = await asyncio.to_thread(self._conv_store.add, "user", source, text)
        async with timed_stage("bt_send_user", logger):
            await self._bt_server.send(MessageProtocol.make_conversation_entry(user_entry))

    # 2. 단기 기억
    async with timed_stage("short_mem_user", logger):
        self._short_mem.add_user_message(text, source=source)
    if self._dashboard: self._dashboard.add_conversation("user", text)

    # 3. 장기 기억 검색
    async with timed_stage("memory_search", logger) as t:
        memories = await self._memory_search.search(text, limit=5)
        t["hits"] = len(memories)
        logger.debug("hybrid 검색 완료", extra={**t, "hits": len(memories)})

    # 4. 프롬프트 빌드
    async with timed_stage("prompt_build", logger) as t:
        system_prompt = self._prompt_builder.build_system_prompt(
            character=self._char_mgr.to_dict(),
            persona=self._persona_mgr.to_dict(),
            user_profile=self._user_profile.get_profile(),
            memories=memories,
            emotion_history=list(self._emotion_history),
        )
        t["sys_len"] = len(system_prompt)

    # 5. 서킷 체크 + LLM
    async with timed_stage("circuit_check", logger):
        if not self._llm_circuit.can_execute():
            logger.warning("LLM 서킷 OPEN — 요청 차단", extra={"stage": "circuit_check", "elapsed_ms": "0.0"})
            await self._bt_server.send(MessageProtocol.make_chat_response(
                "AI 서비스가 일시적으로 비활성화되었습니다. 잠시 후 다시 시도해주세요.", "neutral"))
            return

    try:
        response = await self._llm.chat(  # llm_invoke stage는 engine.py 내부에서 자체 측정
            user_message=text,
            system_prompt=system_prompt,
            history=self._short_mem.get_history()[:-1],
        )
        self._llm_circuit.record_success()
    except Exception:
        self._llm_circuit.record_failure()
        raise

    # 6. assistant 저장
    async with timed_stage("conv_store_assistant", logger):
        assistant_entry = await asyncio.to_thread(
            self._conv_store.add, "assistant", source, response.text, emotion=response.emotion
        )

    async with timed_stage("short_mem_assistant", logger):
        self._short_mem.add_assistant_message(response.text)

    # 7. assistant 전송 — t₄ 종점
    async with timed_stage(
        "bt_send_assistant", logger,
        level_exit=logging.INFO,
        extra={"emotion": response.emotion, "text_len": len(response.text)},
    ):
        await self._bt_server.send(MessageProtocol.make_conversation_entry(assistant_entry))

    if self._dashboard:
        self._dashboard.add_conversation("assistant", response.text, response.emotion)

    # 8. TTS (옵션)
    should_speak = (self._tts is not None and self._player is not None and self._app_state.mic_enabled)
    logger.info("TTS 판정", extra={"stage": "tts_decide", "elapsed_ms": "0.0",
                                   "should_speak": should_speak, "source": source})
    if should_speak:
        try:
            async with timed_stage("tts_request", logger,
                                   extra={"text_len": len(response.text), "emotion": response.emotion}):
                audio_bytes = await self._tts.synthesize(response.text, emotion=response.emotion)
            if audio_bytes:
                async with timed_stage("audio_play_start", logger,
                                       level_exit=logging.INFO,
                                       extra={"wav_size": len(audio_bytes)}):
                    await self._player.play_wav(audio_bytes)
        except Exception as e:
            logger.error("TTS 재생 오류 (source=%s): %s", source, e, exc_info=True,
                         extra={"stage": "tts_error"})
```

원칙: **모든 await 호출이 timed_stage로 감싸짐**. 중첩된 stage(예: `tts_request` 내부의 `tts_api`는 tts_gemini.py 자체에서 별도 측정)는 부모-자식 관계로 자연스럽게 grep 가능.

#### `process_proactive_message` 동일 패턴
- `new_request(prefix="proactive")`로 시작
- 동일 stage 사용 (단, `ingress`는 `proactive_trigger`로 명명, `bt_send_user`는 생략)

#### 원격 오디오 `on_audio_stream_stop`
```python
async def on_audio_stream_stop(self) -> None:
    rid = new_request(prefix="remote_voice")
    async with timed_stage("request_total", logger, level_enter=logging.INFO, level_exit=logging.INFO,
                            msg_enter="원격 오디오 스트리밍 종료", extra={"source": "remote_voice"}):
        async with timed_stage("wav_assemble", logger) as t:
            metrics = self._remote_buffer.get_metrics()
            wav_bytes = self._remote_buffer.to_wav_bytes()
            t.update({"chunks": metrics["chunks"], "duration_ms": metrics["duration_ms"]})
        if not wav_bytes or metrics["duration_ms"] < MIN_REMOTE_DURATION_MS:
            logger.info("원격 오디오 너무 짧음", extra={"stage": "wav_assemble_skip", "elapsed_ms": "0.0"})
            return
        async with timed_stage("stt_complete", logger, level_exit=logging.INFO) as t:
            text = await self._stt.transcribe(wav_bytes)  # 내부에서 stt_request/stt_api/stt_filter 발생
            t["text_len"] = len(text) if text else 0
        if not text:
            return
        await self.process_message(text, source="remote_voice")  # 새 req_id로 들어감 — 의도적 분리
```

> 결정: 원격 오디오 STT 처리와 후속 LLM 처리를 **두 개의 req_id로 분리**한다. 이유: STT 자체 latency를 LLM 응답 latency와 별도로 추적해야 사용자에게 어디서 막혔는지 정확히 보고할 수 있기 때문. 둘을 잇기 위해 두 번째 req_id에 `parent_req_id` extra 필드 추가.

### 2.2 `src/llm/engine.py` (+25줄)

#### 변경 전 (현재 99-141)
```python
logger.info("=== LLM 요청 시작 (model=%s) ===", self._model)
# ... 메시지 빌드 ...
logger.info("LLM 메시지 빌드 완료 ...")
logger.info("LLM 요청: '%s' ...", ...)
logger.info("LLM ainvoke 호출 중...")
start = time.monotonic()
response = await self._llm.ainvoke(messages)
elapsed = time.monotonic() - start
logger.info("LLM 응답 완료: %.1f초 소요, %d자", elapsed, len(raw))
# meta/usage/parse
```

#### 변경 후
```python
async def chat(self, user_message, system_prompt, history) -> LLMResponse:
    async with timed_stage("llm_build", logger,
                            extra={"model": self._model, "history_turns": len(history)}):
        messages = [SystemMessage(content=system_prompt)]
        for msg in history: ...
        messages.append(HumanMessage(content=user_message))

    async with timed_stage("llm_invoke", logger,
                            level_enter=logging.INFO, level_exit=logging.INFO,
                            extra={"model": self._model,
                                   "system_len": len(system_prompt),
                                   "user_len": len(user_message)}) as t:
        try:
            response = await self._llm.ainvoke(messages)
        except Exception as e:
            logger.error("LLM ainvoke 오류: %s", e, exc_info=True,
                         extra={"stage": "llm_invoke_error", "elapsed_ms": "0.0"})
            return LLMResponse(text="잠깐, 생각이 잘 안 나... 다시 말해줄래?", emotion="neutral")
        raw = response.content
        # meta/usage 추출 후 t에 누적
        if hasattr(response, "usage_metadata") and response.usage_metadata:
            usage = response.usage_metadata
            t.update({
                "input_tokens": usage.get("input_tokens", 0),
                "output_tokens": usage.get("output_tokens", 0),
                "total_tokens": usage.get("total_tokens", 0),
            })
        if hasattr(response, "response_metadata") and response.response_metadata:
            meta = response.response_metadata
            t["finish_reason"] = meta.get("finish_reason", "unknown")
            if t.get("finish_reason") == "length":
                logger.warning("LLM 응답 max_tokens 잘림 가능", extra={"stage": "llm_invoke_warn"})

    async with timed_stage("llm_parse", logger,
                            extra={"raw_len": len(raw)}) as t:
        parsed = self._parser.parse(raw)
        t.update({"emotion": parsed.emotion, "text_len": len(parsed.text)})
    return parsed
```

### 2.3 `src/speech/stt_whisper.py` (+15줄)

기존 `time.time()` 기반 측정(L103, L113)을 `timed_stage`로 교체. 4단계: `stt_request` 진입 → `stt_api` (Whisper API만) → `stt_filter` (no_speech_prob 등) → `stt_complete` 외곽.

```python
async def transcribe(self, wav_bytes: bytes) -> Optional[str]:
    async with timed_stage("stt_complete", logger,
                            level_exit=logging.INFO,
                            extra={"wav_size": len(wav_bytes)}) as outer:
        # RMS/duration 사전 필터
        if rms < self._min_rms:
            logger.info("STT 스킵: RMS 부족", extra={"stage": "stt_skip", "rms": rms})
            return None
        # ...
        async with timed_stage("stt_api", logger, level_exit=logging.INFO,
                                extra={"wav_size": len(wav_bytes)}) as t:
            result = await asyncio.to_thread(self._transcribe_sync, wav_bytes)
            t["segments"] = len(result.get("segments", []))
        async with timed_stage("stt_filter", logger,
                                extra={"avg_no_speech": avg_no_speech}) as t:
            # 필터링 로직
            ...
        outer["text_len"] = len(text)
        return text
```

### 2.4 `src/speech/tts_gemini.py` (+15줄)

```python
async def synthesize(self, text, emotion="neutral") -> Optional[bytes]:
    async with timed_stage("tts_complete", logger,
                            level_exit=logging.INFO,
                            extra={"text_len": len(text), "emotion": emotion}) as outer:
        async with timed_stage("tts_api", logger,
                                level_exit=logging.INFO,
                                extra={"text_len": len(text)}) as t:
            data = await asyncio.to_thread(self._call_api, text, emotion)
            t["data_size"] = len(data.data) if data else 0
        if not data:
            return None
        async with timed_stage("tts_pcm_to_wav", logger,
                                extra={"pcm_size": len(data.data)}) as t:
            wav_bytes = self._pcm_to_wav(data.data)
            t["wav_size"] = len(wav_bytes)
        outer["wav_size"] = len(wav_bytes)
        return wav_bytes
```

### 2.5 `src/speech/tts_supertone.py` (+10줄)
동일 패턴 적용. `tts_api`/`tts_pcm_to_wav` stage 공유.

### 2.6 `src/audio/recorder.py` (+12줄)

`record_until_silence` 외곽에 `record_session` stage 추가. VAD 내부 frame 처리는 throttled.

```python
async def record_until_silence(self, sample_rate=16000, max_sec=30, silence_threshold_ms=1500):
    async with timed_stage("record_session", logger, level_exit=logging.INFO,
                            extra={"max_sec": max_sec}) as t:
        # 기존 로직 유지
        ...
        t.update({"frames": total_frames, "duration_ms": duration_ms,
                  "rms": rms, "vad_speech_ratio": vad_ratio})
        return wav_bytes
```

### 2.7 `src/audio/player.py` (+8줄)
```python
async def play_wav(self, wav_bytes: bytes) -> None:
    async with timed_stage("audio_play", logger, level_exit=logging.INFO,
                            extra={"wav_size": len(wav_bytes)}) as t:
        # 파싱
        sr, sw, ch, frames = self._parse_wav(wav_bytes)
        t.update({"sample_rate": sr, "duration_sec": frames / sr})
        await asyncio.to_thread(self._play_blocking, samples, sr, ch)
```

### 2.8 `src/audio/remote_buffer.py` (+10줄)
- `add_chunk_base64`에 `audio_chunk_recv` stage (ThrottledStageLogger로 1초당 1회 집계)
- `to_wav_bytes`에 `wav_assemble` stage

### 2.9 `src/memory/conversation_store.py` (+8줄)
`add()`에 `conv_store_add` stage. SQLite write 시간 측정.

### 2.10 `src/memory/long_term.py` (+15줄)
- `add_memory` → `lt_add` stage
- `vector_search` → `lt_vec_search` stage  
- `fts_search` → `lt_fts_search` stage
- `delete` → `lt_delete` stage

### 2.11 `src/memory/memory_search.py` (+12줄)
`search()` 외곽에 `memory_search` stage. 내부의 vec/fts/merge 단계는 별도 sub-stage.

```python
async def search(self, query, limit=5):
    async with timed_stage("memory_search", logger,
                            extra={"query_len": len(query), "limit": limit}) as outer:
        async with timed_stage("memory_vec", logger):
            vec_hits = await self._vec_search(query, limit*2)
        async with timed_stage("memory_fts", logger):
            fts_hits = await self._fts_search(query, limit*2)
        async with timed_stage("memory_merge", logger):
            merged = self._merge(vec_hits, fts_hits, limit)
        outer["hits"] = len(merged)
        return merged
```

### 2.12 `src/memory/memory_extractor.py` (+10줄)
`extract_and_store` 외곽 + 내부 LLM 호출/embedding/저장 sub-stage.

### 2.13 `src/memory/short_term.py` (+5줄)
모든 메서드는 in-memory라 측정값이 작지만 일관성을 위해 `short_mem_user`/`short_mem_assistant` stage로 감쌈.

### 2.14 `src/character/evolution.py` (+5줄)
주기적 `evolution_run` stage.

### 2.15 `src/bluetooth/server.py` (+30줄)

#### `send()` 변경
```python
async def send(self, msg: dict) -> bool:
    msg_type = msg.get("type", "?")
    if not self._is_connected():
        logger.debug("전송 스킵: 연결 없음", extra={"stage": "bt_send_skip", "msg_type": msg_type})
        return False

    async with timed_stage("bt_serialize", logger,
                            extra={"msg_type": msg_type}) as t:
        data_bytes = MessageProtocol.encode(msg)
        t["size"] = len(data_bytes)

    async with timed_stage("bt_socket_write", logger,
                            level_exit=logging.INFO,
                            extra={"msg_type": msg_type, "size": len(data_bytes),
                                   "conn_id": self._conn_id}) as t:
        try:
            await loop.run_in_executor(None, sock_ref.send, data_bytes)
        except Exception as e:
            logger.error("RFCOMM 전송 오류: %s", e, extra={"stage": "bt_send_error", "msg_type": msg_type})
            return False
    return True
```

→ 기존 `메시지 전송 완료 (RFCOMM): type=...` 로그는 `bt_socket_write` exit 로그로 대체.

#### `_recv_loop()` 변경
- 메시지 1건 처리를 `bt_recv` stage로 감쌈.
- 페이로드의 `req_id`를 추출해 `with_request_id(rid)`로 컨텍스트에 박은 뒤 핸들러 호출.

```python
async def _recv_loop(self, sock_ref, conn_id, addr):
    while not self._stopped:
        # ... 기존 read/buffer 로직 ...
        for line in lines:
            try:
                msg = json.loads(line)
            except: ...
            rid = msg.get("req_id") or f"recv-{uuid.uuid4().hex[:8]}"
            with_request_id(rid)  # contextvar에 즉시 박음 (이후 await 체인에 자동 전파)
            async with timed_stage("bt_recv", logger,
                                    extra={"msg_type": msg.get("type", "?"),
                                           "size": len(line),
                                           "conn_id": conn_id}):
                await self._on_message(msg)
```

> 결정: 안드로이드에서 보낸 chat/audio_chunk 메시지는 `client_send_ts`도 가져온다. 서버는 `bt_recv` stage extras에 `client_send_ts`와 `recv_ts - client_send_ts`(skew 포함 RTT 일부)를 함께 기록.

### 2.16 `src/bluetooth/handler.py` (+50줄)

23개 핸들러 모두 `timed_stage("handle_<msg_type>")` 추가. 데코레이터로 일괄 처리:

```python
def _logged_handler(msg_type: str):
    def deco(coro):
        async def wrapped(self, msg):
            async with timed_stage(f"handle_{msg_type}", logger,
                                    extra={"req_id_in_payload": msg.get("req_id")}):
                return await coro(self, msg)
        return wrapped
    return deco

class BluetoothMessageHandler:
    @_logged_handler("chat")
    async def _handle_chat(self, msg): ...

    @_logged_handler("setting")
    async def _handle_setting(self, msg): ...

    @_logged_handler("audio_chunk")
    async def _handle_audio_chunk(self, msg):
        # audio_chunk는 throttled — 1초당 1회 집계만
        self._audio_chunk_throttle.record({"seq": msg.get("seq"), "size": len(msg.get("data", ""))})
```

### 2.17 `src/bluetooth/protocol.py` (+추가 분량은 Phase 1에서 처리 — Phase 2에서는 변경 없음)

### 2.18 `src/wifi/manager.py` (+15줄)
`scan()`, `connect()`, `_run_command()`에 stage 적용. wpa_cli/iw/ip/dhclient subprocess가 외부 호출이므로 `wifi_<cmd>` stage로 elapsed 측정.

### 2.19 `src/core/wifi_handlers.py` (+15줄)
연결 phase 변경마다 `wifi_phase_<phase>` stage. 전체 연결 플로우를 `wifi_connect_total`로 감쌈.

### 2.20 `src/core/memory_handlers.py` (+20줄)
9개 핸들러 (`memory_list`, `memory_delete`, `memory_clear`, `memory_stats`, `conversation_clear`, `profile_request`, `profile_fact_delete`, ...) 각각 `handle_<name>` stage.

### 2.21 `src/core/proactive_handlers.py` (+12줄)
`_on_proactive_trigger` → `proactive_trigger` → 내부에서 `pipeline.process_proactive_message` 호출 (자체 req_id 생성).

### 2.22 `src/core/events.py` (+8줄)
`emit()`에 `event_emit_<event_name>` stage. handler 호출 모두 `await asyncio.gather(...)`로 묶고 종료 시 elapsed 기록.

### 2.23 `src/core/watchdog.py` (+5줄)
헬스체크 1회 사이클을 `watchdog_cycle` stage. 디스크/FD 체크는 sub-stage.

### 2.24 `main.py` 부팅 시퀀스 (+30줄, Phase 1 변경에 추가)

```python
async def run():
    setup_logging(log_dir=Path("logs"))  # Phase 1
    rid = new_request(prefix="boot")
    async with timed_stage("boot_total", logger, level_enter=logging.INFO, level_exit=logging.INFO):
        async with timed_stage("boot_config_load", logger, level_exit=logging.INFO):
            config = ConfigManager.load()
        async with timed_stage("boot_event_bus", logger):
            event_bus = EventBus()
        async with timed_stage("boot_dashboard", logger):
            dashboard = Dashboard() if config.get("dashboard.enabled", False) else None
        async with timed_stage("boot_components_init", logger, level_exit=logging.INFO):
            orchestrator = ConversationOrchestrator(config, event_bus, dashboard)
        async with timed_stage("boot_bt_start", logger, level_exit=logging.INFO):
            await orchestrator.start()
```

오케스트레이터 `__init__`에서도 각 컴포넌트 초기화를 `timed_stage_sync`로 감쌈:
```python
def __init__(self, config, event_bus, dashboard):
    with timed_stage_sync("boot_audio_recorder_init", logger):
        try: self._recorder = AudioRecorder(config)
        except Exception as e: logger.warning("AudioRecorder 초기화 실패: %s", e)
    with timed_stage_sync("boot_stt_init", logger):
        try: self._stt = WhisperSTT(config)
        ...
```

---

## 3. 고빈도 stage 처리 (audio_chunk)

`ThrottledStageLogger`는 `perf_log.py`의 일부 (Phase 1). audio_chunk는 1초당 16~33회 발생하므로 raw 로그를 모두 남기면 폭증. 처리:

```python
# src/bluetooth/handler.py
class BluetoothMessageHandler:
    def __init__(self, ...):
        ...
        self._audio_chunk_throttle = ThrottledStageLogger(
            "audio_chunk_recv", logger, interval_sec=1.0
        )
        self._audio_chunk_throttle.start_in(asyncio.get_event_loop())
```

`record(extras)`는 누적, `flush()`는 1초마다 자동 호출되어 `count, first_seq, last_seq, total_bytes, avg_chunk_size` 1줄 출력.

---

## 4. 단계별 elapsed 합 검증 로직

`request_total`의 elapsed_ms와 모든 sub-stage elapsed_ms 합이 ±5% 일치해야 한다 (await 체인이 직렬이므로 합산 가능; 병렬이라면 별도 처리).

검증은 Phase 4의 `tools/check_log_coverage.py`에서 자동화. 본 Phase에서는 logger의 정확성에 의존.

---

## 5. 마이그레이션 안전 가드

각 모듈 변경은 다음 절차로:

1. **단위 테스트 사전 통과**: `cd emotional-chat && python3 -m pytest -v` (현재 상태 baseline 확인)
2. **모듈 1개 수정 후 그 모듈 단위 테스트만 재실행**
3. **모든 모듈 수정 후 `pytest -v` 전체 → 회귀 0건**
4. **수동 1턴 채팅 (텍스트) 검증**: `bt_send_assistant` stage가 INFO 로그로 찍히는지 확인
5. **수동 1턴 음성(remote_voice) 검증**: `wav_assemble` → `stt_complete` → `request_total` 모두 동일 흐름에서 grep
6. **부팅 검증**: `boot_total` 1건, sub-stage 7건 모두 grep

## 6. Phase 2 완료 정의

- [ ] orchestrator 분리 commit이 회귀 테스트 0실패로 머지됨
- [ ] stage 카탈로그 40종 모두 file:line으로 매핑된 표가 PR 설명에 첨부됨
- [ ] 단위 테스트 전체 PASS
- [ ] 1턴 텍스트 채팅 시 `request_total`/`bt_send_assistant`가 INFO로 찍힘 (실제 로그 라인 첨부)
- [ ] 1턴 원격 음성 채팅 시 `wav_assemble`/`stt_complete`/`request_total` 모두 grep 가능
- [ ] 부팅 시 `boot_total` + `boot_*` sub-stage 모두 출력
- [ ] 단계 elapsed 합 vs `request_total` elapsed 차이 ±5% 이내 (수동 1회 측정)
- [ ] 로그량이 기존 대비 ≤ 10배 증가 (1112라인/일 → ≤ 11000라인/일 운영 기본 INFO 레벨 기준)
