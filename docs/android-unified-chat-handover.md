# Android 통합 채팅 아키텍처 — 인수인계 문서

> **작성일**: 2026-03-17
> **작성자**: 서버 개발팀 (RPi emotional-chat)
> **대상**: Android 애플리케이션 담당 개발자

---

## 1. 변경 개요

음성 채팅과 텍스트 채팅을 **하나의 통합 채팅 시스템**으로 개편했습니다.

**핵심 변경**: 기존 `chat_response`/`voice_transcript` BT 프로토콜 메시지를 **`conversation_entry` 단일 메시지**로 완전 대체했습니다. 서버와 Android 앱 코드가 **동시에 배포**되어야 합니다.

### 변경 전후 비교

| 항목 | 변경 전 | 변경 후 |
|------|---------|---------|
| 서버→앱 대화 메시지 | `chat_response` (텍스트), `voice_transcript` (음성) | `conversation_entry` (통합) |
| 음성 대화 앱 표시 | 부분적 (voice_transcript만) | 완전 (user+assistant 모두) |
| 음성 파이프라인 상태 | 미전송 | `pipeline_status` 실시간 전송 |
| 대화 히스토리 동기화 | 없음 | `conversation_history` + 페이지네이션 |
| 메시지 출처 구분 | 없음 | `MessageSource` enum (TEXT, VOICE, PROACTIVE) |
| 서버 메시지 ID | 없음 | `serverMessageId` (중복 제거용) |

---

## 2. 수정된 Android 파일 (10개)

### 2.1 데이터 모델 (3개)

#### `data/model/ChatMessage.kt`
- **`MessageSource` enum 추가**: `TEXT`, `VOICE`, `PROACTIVE`
- **`serverMessageId: String?` 필드 추가**: 서버가 부여한 고유 ID (예: `msg_42`)
- **`source: MessageSource` 필드 추가**: 메시지 출처
- **`fromConversationEntry()` 팩토리 추가**: 서버 `conversation_entry` → `ChatMessage` 변환
- **삭제**: `fromCharacter()`, `fromVoiceTranscript()` 팩토리

#### `data/model/BtMessage.kt`
- **추가된 IncomingMessage 타입**:
  - `ConversationEntry` (id, role, source, text, emotion?, timestamp)
  - `PipelineStatus` (phase, message)
  - `ConversationHistory` (entries, total, hasMore)
- **추가된 OutgoingMessage 타입**:
  - `ConversationHistoryRequest` (beforeId, limit)
- **추가된 데이터 클래스**: `ConversationEntryData`
- **삭제**: `ChatResponse`, `VoiceTranscript`

#### `data/repository/ChatRepository.kt`
- **추가된 메서드**:
  - `addMessage()` — 낙관적 UI 표시용
  - `addOrUpdateByServerId()` — 서버 ID 기반 중복 제거 + 낙관적 메시지 매핑
  - `syncFromHistory()` — 재연결 시 히스토리 병합 (시간순 정렬)
  - `prependHistory()` — "더 보기" 시 이전 메시지 앞에 추가
- **삭제**: `addUserMessage()`, `addCharacterMessage()`, `addVoiceTranscript()`

### 2.2 블루투스 통신 (3개)

#### `bluetooth/MessageProtocol.kt`
- **deserialize()**: `chat_response`/`voice_transcript` 분기 제거, `conversation_entry`/`pipeline_status`/`conversation_history` 분기 추가
- **serialize()**: `ConversationHistoryRequest` 직렬화 추가
- **import 추가**: `ConversationEntryData`, `contentOrNull`, `long`

#### `bluetooth/BluetoothRepository.kt`
- **신규 Flow**: `pipelineStatus: StateFlow<PipelineStatus?>`, `conversationHistory: SharedFlow<ConversationHistory>`
- **processIncomingMessage()**: `ChatResponse`/`VoiceTranscript` 라우팅 → `ConversationEntry`/`PipelineStatus`/`ConversationHistory` 라우팅으로 교체
- **신규 메서드**: `sendConversationHistoryRequest(beforeId, limit)`

#### `bluetooth/IBluetoothRepository.kt`
- **신규 프로퍼티**: `pipelineStatus`, `conversationHistory`
- **신규 메서드**: `sendConversationHistoryRequest()`

### 2.3 ViewModel (1개)

#### `viewmodel/ChatViewModel.kt`
- **ChatRepository 내부 생성**: `private val chatRepository = ChatRepository()`
- **messages 위임**: 기존 `_messages` MutableStateFlow 제거 → `chatRepository.messages` 직접 사용
- **신규 StateFlow**: `pipelinePhase`, `historyLoading`, `hasMoreHistory`
- **신규 수집기**: `collectPipelineStatus()`, `collectConversationHistory()`
- **신규 메서드**: `loadMoreHistory()` — 이전 대화 페이지네이션
- **sendMessage() 변경**: `chatRepository.addMessage()`로 낙관적 표시
- **collectIncomingMessages() 변경**: `chatRepository.addOrUpdateByServerId()` 사용

### 2.4 UI (2개)

#### `ui/components/ChatBubble.kt`
- 메시지 텍스트 앞에 출처 아이콘 표시:
  - `MessageSource.VOICE` → `Icons.Default.Mic` (14dp)
  - `MessageSource.PROACTIVE` → `Icons.Default.Star` (14dp)
  - `MessageSource.TEXT` → 아이콘 없음 (기존과 동일)

#### `ui/screens/ChatScreen.kt`
- **신규 파라미터**: `pipelinePhase`, `hasMoreHistory`, `historyLoading`, `onLoadMoreHistory`
- **PipelineStatusBanner**: 음성 파이프라인 상태 배너 (listening/transcribing/thinking/speaking)
- **LoadMoreButton**: "이전 대화 불러오기" 버튼 (LazyColumn 상단)

### 2.5 네비게이션 (1개)

#### `navigation/NavGraph.kt`
- ChatScreen 호출부에 신규 파라미터 전달: `pipelinePhase`, `hasMoreHistory`, `historyLoading`, `onLoadMoreHistory`

---

## 3. 신규 BT 프로토콜 메시지

### 3.1 `conversation_entry` (서버 → 앱)

모든 대화 메시지(텍스트/음성/선제)를 통합한 단일 메시지.

```json
{
  "type": "conversation_entry",
  "id": "msg_42",
  "role": "user",
  "source": "voice",
  "text": "오늘 날씨가 좋네요",
  "emotion": null,
  "timestamp": 1710662400000
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `id` | string | 서버 고유 ID (`msg_{N}`, 단조 증가) |
| `role` | string | `"user"` 또는 `"assistant"` |
| `source` | string | `"text"`, `"voice"`, `"proactive"` |
| `text` | string | 메시지 본문 |
| `emotion` | string? | `role=assistant`일 때 감정. `role=user`일 때 `null` |
| `timestamp` | long | Unix milliseconds |

### 3.2 `pipeline_status` (서버 → 앱)

음성 파이프라인 실시간 상태.

```json
{
  "type": "pipeline_status",
  "phase": "listening",
  "message": "음성 감지 대기 중"
}
```

| phase | 설명 |
|-------|------|
| `idle` | 대기 중 |
| `listening` | 마이크 녹음 중 (VAD 대기) |
| `transcribing` | STT 처리 중 |
| `thinking` | LLM 응답 생성 중 |
| `speaking` | TTS 재생 중 |

### 3.3 `conversation_history` (서버 → 앱)

대화 히스토리 일괄 전송 (재연결 시 자동 + "더 보기" 요청 시).

```json
{
  "type": "conversation_history",
  "entries": [
    {"id": "msg_1", "role": "user", "source": "text", "text": "안녕", "emotion": null, "timestamp": 1710662000000},
    {"id": "msg_2", "role": "assistant", "source": "text", "text": "안녕하세요!", "emotion": "happy", "timestamp": 1710662001000}
  ],
  "total": 150,
  "has_more": true
}
```

### 3.4 `conversation_history_request` (앱 → 서버)

이전 대화 요청 (페이지네이션).

```json
{
  "type": "conversation_history_request",
  "before_id": "msg_10",
  "limit": 50
}
```

### 3.5 제거된 메시지 타입

| 제거된 타입 | 대체 |
|------------|------|
| `chat_response` | `conversation_entry` (role=assistant) |
| `voice_transcript` | `conversation_entry` (role=user, source=voice) |

---

## 4. 메시지 흐름 시나리오

### 4.1 텍스트 채팅

```
1. 사용자가 텍스트 입력 → 전송
2. 앱: 낙관적 UI 표시 (ChatMessage, serverMessageId=null)
3. 앱 → 서버: {"type": "chat", "text": "안녕하세요"}
4. 서버 → 앱: conversation_entry (role=user, source=text, id=msg_N)
   → 앱: 낙관적 메시지의 serverMessageId 매핑
5. 서버 → 앱: conversation_entry (role=assistant, source=text, id=msg_N+1)
   → 앱: 채팅 목록에 AI 응답 추가
```

### 4.2 음성 채팅

```
1. 마이크 ON 상태에서 서버가 음성 감지
2. 서버 → 앱: pipeline_status (phase=listening)
3. 서버 → 앱: pipeline_status (phase=transcribing)
4. 서버 → 앱: conversation_entry (role=user, source=voice, id=msg_N)
   → 앱: 채팅 목록에 사용자 음성 메시지 추가 (마이크 아이콘 표시)
5. 서버 → 앱: pipeline_status (phase=thinking)
6. 서버 → 앱: conversation_entry (role=assistant, source=voice, id=msg_N+1)
   → 앱: 채팅 목록에 AI 응답 추가
7. 서버 → 앱: pipeline_status (phase=speaking)
8. 서버: TTS 재생 완료
9. 서버 → 앱: pipeline_status (phase=listening) → 다시 루프
```

### 4.3 재연결

```
1. BT 재연결 성공
2. 서버 → 앱: status (기존과 동일)
3. 서버 → 앱: wifi_device_info (기존과 동일)
4. 서버 → 앱: conversation_history (최근 50개, has_more=true/false)
   → 앱: 기존 메시지와 병합, serverMessageId 기반 중복 제거
```

### 4.4 "더 보기" (페이지네이션)

```
1. 사용자가 LazyColumn 상단의 "이전 대화 불러오기" 탭
2. 앱 → 서버: conversation_history_request (before_id=첫번째 메시지 serverMessageId, limit=50)
3. 서버 → 앱: conversation_history (이전 50개, has_more=true/false)
   → 앱: 메시지 목록 앞에 추가 (prependHistory)
```

---

## 5. 테스트 필요 항목

### 5.1 빌드 검증 (최우선)

```
./gradlew assembleDebug
```

확인 사항:
- [ ] 컴파일 에러 없음 (특히 `fromCharacter`/`fromVoiceTranscript` 제거 관련)
- [ ] Material Icons 사용 문제 없음 (`Icons.Default.Mic`, `Icons.Default.Star`)

### 5.2 기존 테스트 업데이트 필요

다음 테스트 파일에서 레거시 메서드 참조를 수정해야 합니다:

| 테스트 파일 | 수정 이유 |
|------------|----------|
| `ChatViewModelTest.kt` | `fromCharacter()` 호출, `_messages` 직접 접근 |
| `ChatRepositoryTest.kt` | `addUserMessage()`, `addCharacterMessage()`, `addVoiceTranscript()` 호출 |
| `BluetoothRepositoryTest.kt` | `ChatResponse`/`VoiceTranscript` 수신 라우팅 테스트 |
| `MessageProtocolTest.kt` | `chat_response`/`voice_transcript` 직렬화/역직렬화 테스트 |
| `MockBluetoothRepository.kt` | `pipelineStatus`/`conversationHistory` Flow 미구현 |
| `MockMessageProtocol.kt` | 새 메시지 타입 미지원 |

**권장 수정 방향:**

```kotlin
// 기존
ChatMessage.fromCharacter("응답", "happy")
// 변경
ChatMessage.fromConversationEntry(id = "msg_1", role = "assistant", source = "text", text = "응답", emotion = "happy", timestamp = System.currentTimeMillis())

// 기존
chatRepository.addCharacterMessage("응답", "happy")
// 변경
chatRepository.addOrUpdateByServerId(ChatMessage.fromConversationEntry(...))

// 기존
IncomingMessage.ChatResponse(text = "응답", emotion = "happy")
// 변경
IncomingMessage.ConversationEntry(id = "msg_1", role = "assistant", source = "text", text = "응답", emotion = "happy", timestamp = 1000L)
```

### 5.3 기능 테스트 시나리오

#### TC-01: 텍스트 채팅 기본 동작
1. 앱에서 텍스트 입력 → 전송
2. 낙관적 UI 표시 확인 (전송 즉시 메시지 표시)
3. 서버 응답 수신 → AI 메시지 표시 확인
4. serverMessageId 매핑 확인 (로그)

#### TC-02: 음성 채팅 동기화
1. 마이크 ON
2. **PipelineStatusBanner** 표시 확인:
   - "듣는 중..." (listening)
   - "음성 인식 중..." (transcribing)
   - "생각 중..." (thinking)
   - "말하는 중..." (speaking)
3. 사용자 음성 메시지가 채팅에 표시 (🎤 마이크 아이콘)
4. AI 응답이 채팅에 표시

#### TC-03: 재연결 히스토리 동기화
1. BT 연결 중 대화 진행
2. BT 연결 끊기
3. BT 재연결
4. 이전 대화 히스토리가 자동 로드 확인
5. 중복 메시지 없음 확인

#### TC-04: "더 보기" 페이지네이션
1. 대화 50개 이상 진행
2. LazyColumn 상단 "이전 대화 불러오기" 버튼 표시 확인
3. 탭 → 로딩 인디케이터 → 이전 대화 로드 확인
4. 더 이상 이력이 없으면 버튼 숨김 확인

#### TC-05: 선제 대화 표시
1. 서버 ProactiveEngine이 선제 대화 트리거 (일정 시간 무입력 후)
2. 앱에 AI 메시지 표시 (⭐ 별 아이콘)
3. source=proactive 확인

#### TC-06: 기존 기능 회귀 테스트
1. 설정 화면 진입/변경/저장 정상
2. Wi-Fi 스캔/연결 정상
3. 마이크 ON/OFF 토글 정상
4. BT 연결/해제 정상

---

## 6. 서버 측 변경 요약 (참고용)

Android 개발자가 서버 동작을 이해하는 데 필요한 핵심 변경:

| 파일 | 변경 |
|------|------|
| `src/memory/conversation_store.py` | 신규 — SQLite 대화 영구 저장소 |
| `src/bluetooth/protocol.py` | `make_conversation_entry()`, `make_pipeline_status()`, `make_conversation_history()` 추가 |
| `src/bluetooth/handler.py` | `conversation_history_request` 핸들러 추가 |
| `src/core/orchestrator.py` | `_process_message()` 통합, `_on_voice_chat()` 삭제, 히스토리 전송 |

서버는 **BT 연결 직후 최근 50개 대화를 자동 전송**합니다 (`conversation_history`).

---

## 7. 볼륨 제어 + STT 알림음 (신규)

### 7.1 개요

서버가 사용자의 음성을 성공적으로 인식(STT)하면 짧은 "띠롱" 알림음을 이어폰/스피커로 재생합니다.
알림음과 TTS 음성 모두의 볼륨은 RPi ALSA 하드웨어 볼륨(`amixer -c Headphones sset PCM`)으로 제어됩니다.

### 7.2 신규 BT Setting 키

| BT Key | Config 경로 | 타입 | 범위 | 기본값 | 설명 |
|--------|------------|------|------|--------|------|
| `volume` | `audio.volume` | int | 0~100 | 80 | ALSA 시스템 볼륨 (%). TTS + 알림음 모두에 적용 |
| `chime_volume` | `audio.chime_volume` | float | 0.0~1.0 | 0.2 | 알림음 소프트웨어 볼륨 (ALSA와 별개) |

### 7.3 Android 앱 변경 필요 사항

**SettingsScreen에 볼륨 슬라이더 2개 추가:**

1. **"시스템 볼륨"** — 0~100% 정수 Slider
   - 전송: `{"type": "setting", "key": "volume", "value": "80"}`
   - TTS 응답 + 알림음 모두의 출력 볼륨에 영향
   - 이어폰 착용 시 기본 80%가 적절, 스피커 사용 시 사용자가 높일 수 있음

2. **"알림음 볼륨"** — 0~100% 표시, 내부 0.0~1.0 Slider
   - 전송: `{"type": "setting", "key": "chime_volume", "value": "0.2"}`
   - 시스템 볼륨과 별개로 알림음만의 상대적 크기 조절
   - 이어폰 기본 0.2 (20%), 스피커 사용 시 0.5~0.8 권장

**현재 값 수신:**
- `settings_response.settings["volume"]` → "80"
- `settings_response.settings["chime_volume"]` → "0.2"

### 7.4 동작 설명

```
사용자가 마이크에 말함
  → STT 성공 (텍스트 인식)
  → "띠롱" 알림음 재생 (chime_volume 적용)    ← 사용자: "인식되었구나!"
  → LLM 응답 생성
  → TTS 음성 재생 (시스템 볼륨 적용)
```

- 시스템 볼륨 변경 → 서버가 `amixer` 명령으로 즉시 RPi 하드웨어 볼륨 변경
- 알림음 볼륨 변경 → 다음 알림음부터 적용 (config에서 읽음)

---

## 8. 주의사항

0. **볼륨 슬라이더 미구현** — 서버에 `volume`/`chime_volume` BT 키가 추가되었지만, Android 앱 SettingsScreen에 슬라이더 UI가 아직 없습니다. Android 팀에서 구현 필요.

1. **서버와 앱을 반드시 함께 배포** — 기존 `chat_response`/`voice_transcript` 프로토콜이 완전 제거되었으므로, 구 버전 서버와 신 버전 앱 (또는 그 반대)은 호환되지 않습니다.

2. **Material Icons 의존성** — `Icons.Default.Star`, `Icons.Default.Mic` 등 기본 Material Icons만 사용했습니다. Extended Icons(`AutoAwesome`, `Psychology` 등)는 사용하지 않았으므로 추가 의존성은 불필요합니다.

3. **MockBluetoothRepository 업데이트 필수** — `pipelineStatus`, `conversationHistory`, `sendConversationHistoryRequest()`를 Mock에 추가해야 테스트가 컴파일됩니다.

4. **SharedFlow replay=0 주의** — `conversationHistory`는 `replay=0`입니다. 화면 전환 중 수신되면 유실 가능합니다. 필요 시 `replay=1`로 변경을 검토하세요.

---

## 8. 관련 문서

| 문서 | 경로 |
|------|------|
| 구현 계획서 (통합 채팅) | `docs/plans/2026-03-17-unified-chat-architecture.md` |
| 구현 계획서 (알림음+볼륨) | `docs/plans/2026-03-18-chime-and-volume-control.md` |
| 서버 코어 분석 | `docs/investigation_server_core_voice_pipeline.md` |
| 서버 BT 프로토콜 분석 | `docs/investigation_server_bt_protocol.md` |
| Android BT 데이터 분석 | `docs/investigation_android_bt_data_layer.md` |
| Android UI 분석 | `docs/investigation_android_ui_chat.md` |
