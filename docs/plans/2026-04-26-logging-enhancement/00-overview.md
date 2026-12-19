# 로깅 강화 종합 플랜 — 개요

작성일: 2026-04-26
관련 사용자 피드백: "LLM 응답이 너무 느리다"
선행 조사: [`2026-04-26 LLM 지연 추적 브리핑 (대화 본문)`] — 현재 로그에 LLM 한 턴이라도 측정 가능한 증거가 0건임을 확인

## 1. 배경 (사실 기반)

병렬 인벤토리 조사 결과, 현재 시스템은 다음 6가지 구조적 결함으로 "어느 단계에서 시간이 얼마나 걸렸는가"를 사후 추적할 수 없다.

1. **request_id/correlation_id 부재** — `_process_message` 한 턴이 STT → 메모리 → LLM → TTS → BT 송신 → 안드로이드 수신 → 렌더로 분산되지만 이를 묶을 식별자가 단 한 곳에도 없다 (서버·앱 양측 grep 결과 `request_id|correlation_id|trace_id` 0건).
2. **부분 elapsed 측정** — `LLM 응답 완료: %.1f초 소요` (`src/llm/engine.py:118`), `Whisper API 응답 수신 (%.2f초...)` (`src/speech/stt_whisper.py:114`), `TTS API 응답 수신 (%.2f초...)` (`src/speech/tts_gemini.py:109`) 3곳만 외부 API 호출 시간을 측정한다. **오케스트레이터 진입~LLM 호출 시작 사이, LLM 응답 수신~BT 송신 완료 사이, BT 송신 완료~안드로이드 수신 사이, 안드로이드 수신~Compose 렌더 사이는 모두 미측정**이다.
3. **BT 핸들러 23개 중 진입/완료 로그 0개** — `src/bluetooth/handler.py`의 `_handle_setting`, `_handle_chat`, `_handle_audio_chunk` 등 모든 핸들러가 에러 시에만 로그를 남기고 정상 처리는 무로그.
4. **로깅 포맷이 ms 정밀도를 명시하지 않음** — `main.py:51-53`의 `"%(asctime)s [%(levelname)s] %(name)s: %(message)s"`는 `asctime`이 `,000` 형태로 ms를 붙이지만 명시적이지 않고, `extra=` 필드(request_id/stage/elapsed_ms)가 포맷 문자열에 노출되지 않는다.
5. **구조화 로깅 없음** — `structlog`/`python-json-logger`/`Timber` 모두 미설치. 사후 정렬·집계는 텍스트 grep에 의존.
6. **안드로이드 측 영구 보존 없음** — 모든 `Log.*`가 logcat 휘발 버퍼로만 가고, `/sdcard`나 앱 내부 저장소로의 파일 핸들러가 없음. `adb logcat`이 끊기는 순간 증거 소실.

## 2. 목표 (Success Criteria)

플랜 적용 후 다음이 **단일 명령어로 검증 가능**해야 한다.

```bash
# 임의의 한 사용자 발화에 대해 단일 request_id로 단계별 elapsed가 모두 추출됨
REQ=$(grep -aE "메시지 수신.*req_id=" emotional-chat/logs/app.log | tail -1 | grep -oE "req_id=[a-z0-9-]+" | head -1)
grep -a "$REQ" emotional-chat/logs/app.log
# 기대 출력 (예시):
# 2026-04-30 12:34:56.789 [INFO] req_id=abc-123 stage=ingress     elapsed_ms=0.0    src.core.orchestrator: 메시지 수신 (source=remote_voice)
# 2026-04-30 12:34:56.812 [DEBUG] req_id=abc-123 stage=conv_store_user elapsed_ms=22.7  src.memory.conversation_store: user_entry 저장 완료
# 2026-04-30 12:34:56.815 [DEBUG] req_id=abc-123 stage=bt_send_user elapsed_ms=2.4   src.bluetooth.server: conversation_entry(user) 송신 완료
# 2026-04-30 12:34:56.892 [DEBUG] req_id=abc-123 stage=memory_search elapsed_ms=76.8  src.memory.memory_search: hybrid 검색 완료 (5건)
# 2026-04-30 12:34:56.901 [DEBUG] req_id=abc-123 stage=prompt_build elapsed_ms=8.5   src.llm.prompts: 프롬프트 빌드 완료 (3214자)
# 2026-04-30 12:34:56.902 [INFO] req_id=abc-123 stage=llm_invoke   elapsed_ms=0.0    src.llm.engine: ainvoke 호출
# 2026-04-30 12:34:58.453 [INFO] req_id=abc-123 stage=llm_invoke   elapsed_ms=1551.2 src.llm.engine: ainvoke 응답 (input_tokens=812, output_tokens=124)
# 2026-04-30 12:34:58.461 [DEBUG] req_id=abc-123 stage=llm_parse   elapsed_ms=7.9   src.llm.response_parser: emotion=happy, text_length=187
# 2026-04-30 12:34:58.466 [DEBUG] req_id=abc-123 stage=conv_store_assistant elapsed_ms=4.7
# 2026-04-30 12:34:58.470 [INFO] req_id=abc-123 stage=bt_send_assistant elapsed_ms=4.1 src.bluetooth.server: conversation_entry(assistant) 송신 완료 (size=842B, conn_id=3)
# 2026-04-30 12:34:58.471 [INFO] req_id=abc-123 stage=request_total elapsed_ms=1681.4 src.core.orchestrator: 파이프라인 완료 (server-side)
```

```bash
# 안드로이드 측에서도 동일 request_id로 추적
adb logcat -d | grep "req_id=abc-123"
# 기대:
# I/BTConnectionManager req_id=abc-123 stage=android_recv_socket elapsed_ms=15.2 raw_size=842B
# D/BTMessageParser     req_id=abc-123 stage=android_parse        elapsed_ms=2.8
# D/BluetoothRepository req_id=abc-123 stage=android_route        elapsed_ms=0.9
# D/ChatRepository      req_id=abc-123 stage=android_state_update elapsed_ms=1.4
# I/ChatScreen          req_id=abc-123 stage=android_first_frame  elapsed_ms=33.1 (Choreographer)
# I/E2ETrace            req_id=abc-123 stage=e2e_total            elapsed_ms=1734.8 (server_send→first_frame)
```

검증 항목 (모두 PASS 필요):

- [ ] **C1**: 단일 request_id로 서버 stage 12종(ingress/conv_store_user/bt_send_user/short_mem_user/memory_search/prompt_build/llm_invoke/llm_parse/conv_store_assistant/short_mem_assistant/bt_send_assistant/request_total) 모두 grep 가능
- [ ] **C2**: 안드로이드 stage 5종(android_recv_socket/android_parse/android_route/android_state_update/android_first_frame) 모두 grep 가능
- [ ] **C3**: 서버측 stage_elapsed의 합이 `request_total`의 elapsed_ms와 ±5% 일치
- [ ] **C4**: 음성 모드(remote_voice)에서 추가 stage 6종(audio_chunk_recv/wav_assemble/stt_request/stt_complete/...) 추출 가능
- [ ] **C5**: TTS 사용 시 추가 stage 4종(tts_request/tts_complete/audio_play_start/audio_play_complete) 추출 가능
- [ ] **C6**: 모든 BT 핸들러(23개)가 진입/완료 로그를 남기고 elapsed가 측정됨
- [ ] **C7**: 부팅 시퀀스의 각 단계(config_load/event_bus/dashboard/components_init/bt_start/voice_loop_start) elapsed가 grep 가능
- [ ] **C8**: 로그 포맷에 ms 정밀도(`.%(msecs)03d`)가 명시되어 모든 라인에 밀리초가 찍힘
- [ ] **C9**: 안드로이드 로그가 logcat 외 파일(`/data/data/com.emotionalchat/files/logs/app-YYYY-MM-DD.log`)에도 기록됨
- [ ] **C10**: 서버↔안드로이드 시각 skew가 `server_send_ts - client_recv_ts`로 측정 가능 (메시지 페이로드에 ts 필드 추가)

## 3. 비목표 (Non-Goals)

플랜 범위에 포함하지 **않는** 것:

- **OpenTelemetry/Jaeger 도입**: 현재 단일 디바이스 운영 환경에 과대 인프라. 단계 elapsed가 텍스트 로그로 충분히 추적 가능해지는 것이 목표. 단, JSON 라인 포맷을 옵션으로 채택해 향후 OTel exporter로 갈아끼울 수 있는 형태는 유지.
- **퍼포먼스 최적화 자체**: 본 플랜은 "측정 가능성"만 책임진다. 측정 후 어디가 느린지 식별되면 별도 플랜으로 진행.
- **로그 회전 정책 변경**: 현재 `TimedRotatingFileHandler(when="midnight", backupCount=30)`은 그대로 유지 (단, 한 파일에 무거운 stage 라인이 더 많이 들어가므로 backupCount 영향이 없는지만 검토).
- **테스트 커버리지 강제 상승**: 새로운 로깅 헬퍼는 단위 테스트를 동반하지만, 기존 모듈 테스트 추가는 비범위.

## 4. 핵심 설계 원칙

| 원칙 | 적용 방법 |
|------|---------|
| **단일 진입점에서 request_id 발급** | 각 외부 입력(텍스트 chat / 음성 발화 종료 / 선제 대화 트리거)이 오케스트레이터 진입할 때 UUID4 발급 |
| **contextvars로 자동 전파** | Python `contextvars.ContextVar`를 통해 `await` 체인 전체에서 logger가 자동으로 request_id를 잡음 (수동 인자 전달 불필요) |
| **stage 단위 elapsed는 컨텍스트매니저에서 자동 계산** | `async with timed_stage("memory_search") as t:` 형태. `__aexit__`에서 elapsed_ms 자동 로깅 |
| **메시지 페이로드에 req_id + send_ts 동봉** | `MessageProtocol.make_*`가 자동 주입. 안드로이드는 수신 시 동일 req_id로 자기 stage 로깅 |
| **로그 포맷은 단일 LogRecord factory에서 통일** | request_id/stage/elapsed_ms가 없어도 빈 문자열로 채워 grep 양식 일관성 보장 |
| **고빈도 stage는 sampling** | audio_chunk처럼 1초당 수십 회는 모든 청크가 아니라 1초당 집계(첫/마지막/N건)만 |

## 5. Phase 분할 및 의존성

```
Phase 1 (인프라) ─┬─ Phase 2 (서버 코드 계측) ─┐
                 └─ Phase 3 (안드로이드 계측) ──┴─ Phase 4 (검증/롤아웃)
```

| Phase | 산출물 | 의존성 | 파일 |
|-------|--------|--------|------|
| **1. 공통 인프라** | `logging_setup.py`, `perf_log.py`(Py), `PerfLog.kt`, `LogContext.kt`, 메시지 프로토콜 ts 필드 | 없음 | [`01-cross-cutting-infra.md`](01-cross-cutting-infra.md) |
| **2. 서버 코드 계측** | orchestrator/llm/speech/audio/memory/bluetooth/wifi 핸들러 모든 stage 로깅 | Phase 1 | [`02-server-instrumentation.md`](02-server-instrumentation.md) |
| **3. 안드로이드 계측** | BT recv → parse → route → state → render 전체 + 파일 영속화 | Phase 1 | [`03-android-instrumentation.md`](03-android-instrumentation.md) |
| **4. 검증·롤아웃** | E2E 추적 스크립트, 측정 명령어 모음, 회귀 검증 | Phase 2,3 | [`04-verification-and-rollout.md`](04-verification-and-rollout.md) |

각 Phase는 **독립 PR로 머지** 가능하다. Phase 1 머지 직후 Phase 2/3을 **병렬로** 진행한다 (다른 코드 영역).

## 6. 리스크 & 완화

| 리스크 | 완화 |
|--------|------|
| **로그량 폭증** — 현재 1112라인/일에서 stage 로그 추가로 5~10배 가능 | INFO/DEBUG 분리: stage 진입/완료 = DEBUG, request_total 및 외부 API 호출 = INFO. 운영 기본 레벨 = INFO. 회전이 일자별이라 디스크 영향 적음 |
| **contextvars + 레거시 동기 코드 호환성** | Python 3.7+ 표준 라이브러리. 동기 영역에서도 `ctx.run()` 또는 `ContextVar.set` 직접 호출 패턴 제공 |
| **고빈도 audio_chunk 로그** (60ms 청크 = 16Hz) | `AudioChunkLogger` throttle 클래스: 1초마다 첫/마지막/총건수만 출력. raw 청크는 TRACE 레벨(=DEBUG의 절반 빈도) |
| **안드로이드 파일 로깅이 ANR 유발** | 백그라운드 코루틴 + Channel buffer + 일별 회전. UI 스레드에서 절대 file IO 금지 |
| **JSON 포맷 도입 시 기존 grep 명령 깨짐** | 기본은 텍스트(human-readable)로 유지. JSON은 `LOG_FORMAT=json` 환경변수로만 활성화 (Phase 1 끝에서 옵션화) |
| **req_id가 페이로드에 없는 메시지(예: heartbeat ping/pong)** | 자동 주입은 `make_chat_response`, `make_conversation_entry`, `make_audio_*`, `make_pipeline_status` 등 사용자 흐름 메시지에만. ping/pong/status는 protocol-internal로 unaffected |
| **메시지 프로토콜 변경으로 구버전 안드로이드 호환성** | `req_id`/`server_send_ts`를 추가 필드로만 도입. 미인식 필드는 기존 안드로이드(스키마 deserializer가 ignoreUnknownKeys=true)에서 무시됨 — `MessageProtocol.kt`의 `Json { ignoreUnknownKeys = true }` 설정 사전 확인 필요 (검증 항목 V1) |

## 7. 한 페이지 변경 요약

| 영역 | 파일 추가 | 파일 수정 (편집 라인 수 추정) |
|------|----------|---------------------------|
| 서버 인프라 | `src/core/logging_setup.py`, `src/core/perf_log.py`, `tests/test_perf_log.py` | `main.py` (+30) |
| 서버 파이프라인 | – | `orchestrator.py`(+90), `llm/engine.py`(+25), `speech/stt_whisper.py`(+15), `speech/tts_gemini.py`(+15), `speech/tts_supertone.py`(+10), `audio/recorder.py`(+12), `audio/player.py`(+8), `audio/remote_buffer.py`(+10) |
| 서버 메모리/캐릭터 | – | `memory/conversation_store.py`(+8), `memory/long_term.py`(+15), `memory/memory_search.py`(+12), `memory/memory_extractor.py`(+10), `memory/short_term.py`(+5), `character/evolution.py`(+5) |
| 서버 BT/네트워크 | – | `bluetooth/server.py`(+30), `bluetooth/handler.py`(+50), `bluetooth/protocol.py`(+25), `wifi/manager.py`(+15), `core/wifi_handlers.py`(+15), `core/memory_handlers.py`(+20), `core/proactive_handlers.py`(+12), `core/events.py`(+8) |
| 안드로이드 인프라 | `app/src/main/java/com/emotionalchat/log/PerfLog.kt`, `LogContext.kt`, `FileLogger.kt`, 단위테스트 3건 | `MainActivity.kt`(+10) — FileLogger 부팅 시 init |
| 안드로이드 BT | – | `BluetoothRepository.kt`(+50), `BluetoothService.kt`(+15), `MessageParser.kt`(+15), `MessageProtocol.kt`(+25 — req_id/ts 필드 deserialize) |
| 안드로이드 ViewModel/UI | – | `ChatViewModel.kt`(+25), `ChatRepository.kt`(+10), `ChatScreen.kt`(+15 — Choreographer 첫 프레임), `data/model/BtMessage.kt`(+10 — req_id/ts 필드) |
| 안드로이드 오디오 | – | `AudioStreamManager.kt`(+15) — 청크 throttle |
| 검증 | `tools/trace_request.sh`, `tools/check_log_coverage.py` | – |

총 신규 파일 9개, 수정 파일 약 26개. 600줄 룰 준수: 가장 큰 수정 대상인 `orchestrator.py`(현재 ~870줄)가 +90줄 → ~960줄로 한도 초과. **본 플랜에서 사전 분리**: `_process_message` 본체를 `src/core/pipeline.py` 신규 모듈로 추출 (Phase 2 첫 단계, 기능 변경 없는 순수 이동). 추출 후 `orchestrator.py`는 ~600줄, `pipeline.py`는 ~400줄.

## 8. 작업 순서 권고

1. **Phase 1 인프라 머지 (PR-1)** — 1일
   - 새 파일만 추가. 기존 코드 변경 거의 없음(main.py +30줄). 안전.
2. **Phase 2 서버 계측 (PR-2)** — 2일
   - 첫 커밋: orchestrator → pipeline.py 분리 (기능 변경 없음, 회귀 테스트만 통과 확인)
   - 후속 커밋들: 각 모듈별 stage 계측 (모듈당 1커밋, 총 ~15커밋)
3. **Phase 3 안드로이드 계측 (PR-3)** — 2일, Phase 2와 병렬 가능
   - 첫 커밋: PerfLog/LogContext/FileLogger 인프라 + 단위 테스트
   - 후속 커밋들: 모듈별 계측
4. **Phase 4 검증 (PR-4)** — 0.5일
   - `tools/trace_request.sh` 추가, README 업데이트, 측정 결과 첨부

각 PR은 머지 전 `tools/check_log_coverage.py`로 누락 stage 0건 검증.

## 9. 개별 파일 인덱스

- [`01-cross-cutting-infra.md`](01-cross-cutting-infra.md) — Python/Kotlin 공통 인프라(logger setup, perf helper, contextvars, 메시지 프로토콜 ts 필드)
- [`02-server-instrumentation.md`](02-server-instrumentation.md) — emotional-chat 모든 모듈의 stage 정의와 file:line 단위 변경 사항
- [`03-android-instrumentation.md`](03-android-instrumentation.md) — Android 앱 모든 모듈의 stage 정의, 파일 영속화, Choreographer 첫 프레임 측정
- [`04-verification-and-rollout.md`](04-verification-and-rollout.md) — 검증 명령어, 자동 검증 스크립트, 단계별 롤아웃, 롤백 절차
