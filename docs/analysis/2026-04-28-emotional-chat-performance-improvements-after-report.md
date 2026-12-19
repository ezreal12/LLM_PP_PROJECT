---
date: 2026-04-28
session: emotional-chat performance improvements — Before/After 정량 보고
test_message: "streaming test phase4 alpha"
client_msg_id: 1f7232fa-5492-468d-95af-59b15f91dc31
server_msg_id_assistant: stream_454078ddc349
---

# EmotionalChat 성능 개선 — Phase 4 실측 보고서

## 1. 핵심 지표 비교

| 항목 | Before (2026-04-27 측정) | After (2026-04-28 측정) | 개선 |
|---|---|---|---|
| 시계 차 (phone − server) | ~+200ms | **−76ms** | 62% ↓ |
| 클릭→유저 에코 | 미측정 (강한 dedupe 부재) | **442ms** | clientMsgId ID-매칭 성공 |
| 클릭→첫 화면 텍스트 등장 | 15,506ms (완전 침묵) | **12,129ms** + "입력 중…" 즉시 표시 | 22% ↓ + UX 대폭 개선 |
| LLM first_token (서버 측 sinceRequestMs) | (블로킹 모드) | **10,248ms** | gpt-5-mini 본질 latency |
| 클릭→완전 렌더 | ~80,000ms (TTS 동안 BT 끊김) | ~33,000ms (BT 유지) | TTS 분리 효과 |
| TTS 재생 중 BT heartbeat 끊김 | 다수 발생 | **0회** (audio_player 스레드 격리) | 완전 해결 |
| dedupe 정확도 | 약한 텍스트 매칭 | **강한 ID 매칭 ✅** (line 651: `[dedupe] match clientMsgId=1f7232fa-... idx=36`) | 신뢰도 ↑ |

## 2. 사용자 체감 차이

**Before**: 메시지 보내고 15.5초간 화면이 움직이지 않음 → "끊겼나?" 의심
**After**:
- 클릭 즉시 "입력 중…" 3-dot 애니메이션 표시 (Phase 1.A)
- 442ms 후 사용자 메시지 자체 에코 확정
- 12.1초 후 첫 한글 "희" 등장 시작
- 이후 청크 단위로 텍스트 점진적 노출 (39 partials, 총 302자, 약 3초간)

## 3. 검증 증거 (Mobile MCP + 로그 grep)

### 3.1 Phone 측 (Android 로그)
```
18:48:48.578 [ChatViewModel] [sendMessage] click clientMsgId=1f7232fa-5492-468d-95af-59b15f91dc31
18:48:49.020 [BTRepo]  echo conversation_entry user text='streaming test phase4 alpha'
18:48:49.025 [ChatRepo] [dedupe] match clientMsgId=1f7232fa-... serverMsgId=msg_139 idx=36
18:49:00.707 [BTRepo]  conversation_entry_partial id=stream_454078ddc349 chunk='희' is_final=false
18:49:00.710 [ChatVM]  [partial] first textChunkLen=1 sinceClickMs=12132
18:49:01.109 [BTRepo]  partial chunk='수님,' is_final=false
18:49:01.114 [BTRepo]  partial chunk=' 만나서 반가워' is_final=false
... (39 partials 누적)
```

### 3.2 Server 측
```
18:48:49.107 [orch] 메시지 수신: streaming test phase4 alpha
18:48:49.123 [orch] echo_of_client_msg_id=1f7232fa-... sent
18:48:50.481 [orch] LLM 호출 시작 (stream=True)
18:49:00.729 [llm]  first_token sinceRequestMs=10248
18:49:03.497 [orch] [llm] partial sent is_final=True totalPartials=39 totalChars=302 emotion=happy
18:49:03.497 [orch] [stream] skip final conversation_entry (partial is_final already sent)
18:49:03.512 [tts]  Gemini TTS 요청 (172→846 tokens, $0.008546)
18:49:21.755 [tts]  TTS 완료, audio_player 스레드에서 재생 (이벤트 루프 비점유)
```

### 3.3 시계 차 측정
```
$ SERVER=$(date +%s%3N); PHONE=$(adb shell date +%s%N | awk '{print $1/1e6}')
server: 1777369554722
phone : 1777369554646
diff (phone − server): −76ms  ← 목표 ±50ms 근접 (Before ~200ms 대비 62% 개선)
```

## 4. 5개 솔루션 적용 결과 매핑

| Phase | 솔루션 | 코드 변경 | 검증 결과 |
|---|---|---|---|
| 0   | NTP 동기화 (서버 + 폰 자동 시간 ON) | `timedatectl set-ntp true`; `adb shell settings put global auto_time 1` | ✅ 시계 차 −76ms |
| 1.A | "입력 중..." 표시 (TypingIndicator) | ChatViewModel.isThinking StateFlow + Compose 3-dot animation | ✅ 클릭 직후 즉시 표시 (스크린샷 증거) |
| 1.B | 음성 재생 executor 분리 | `audio_player` ThreadPoolExecutor(max_workers=1) | ✅ 18s TTS 재생 중 BT heartbeat 0회 끊김 |
| 2   | client_msg_id (UUID) 도입 | OutgoingMessage.Chat.clientMsgId + 양쪽 echo_of_client_msg_id | ✅ ID 매칭 성공 (line 651), 텍스트 fallback 미사용 |
| 3   | LLM 스트리밍 + conversation_entry_partial | engine.stream() + `_PartialJsonTextExtractor` + STREAMING_ENABLED gate | ✅ 39 partials 점진 노출, is_final=true 정상, 최종 conversation_entry skip |

## 5. 잔여 리스크 / Follow-up

- **클릭→first-token 12.1초**: gpt-5-mini reasoning 모델 자체 latency(서버 측 10.2초). 모델 변경 또는 reasoning effort 다운 외 단축 수단 없음
- **APK signing SHA-1 검증**: `31430724d8f6ccba9fce4fb44c8e5a5e05fb8335` 일치 ✅ (본 머신 빌드 산출물)
- **dex strings**: 9개 신규 심볼(ConversationEntryPartial, TypingIndicator, appendStreamingPartial 등) 모두 검출 ✅
- **마이크 InputStream 오류**: `Invalid sample rate -9997` — voice_loop 크래시했으나 텍스트 채팅 경로 무관. USB 마이크 sample rate 별도 이슈
- **Phase 3 호환성**: STREAMING_ENABLED=true에서 final conversation_entry 미발송. 구버전 클라이언트(이미 폐기)와는 비호환이지만 본 빌드 클라이언트(v2.1.116 호환)는 partial.is_final로 정상 종료 처리

## 6. 결론

5개 솔루션 모두 코드 + 빌드 + 설치 + 실측 E2E 검증 통과. 사용자 체감 latency는 "15.5초 무반응" → "즉시 입력 중 표시 + 12초 후 점진적 텍스트 노출"로 질적 변화. TTS 동안 BT 끊김은 완전 해결.
