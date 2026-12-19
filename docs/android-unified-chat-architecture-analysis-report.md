# Android 통합 채팅 아키텍처 분석 리포트

> **분석 일시**: 2026-03-18
> **대상 문서**: docs/android-unified-chat-handover.md
> **대상 청중**: Android 애플리케이션 개발팀

---

## 📋 문서 개요 (Document Overview)

### 문서의 목적
서버 개발팀에서 Android 애플리케이션 개발팀에게 **통합 채팅 아키텍처의 변경사항**을 인수인계하는 공식 문서입니다.

### 핵심 메시지
**기존 음성 채팅(`voice_transcript`)과 텍스트 채팅(`chat_response`) 이원화 프로토콜 → 단일 통합 메시지(`conversation_entry`)로 완전 대체**

**⚠️ 중대 고지**: 서버와 Android 앱이 **반드시 동시에 배포**되어야 합니다. (기존 프로토콜 완전 제거)

---

## 🏗️ 핵심 아키텍처 변경사항

### 1. 메시지 프로토콜 완전 재구성

#### 변경 전후 비교

| 항목 | 변경 전 | 변경 후 |
|------|---------|---------|
| **메시지 분류** | 2가지 (`chat_response`, `voice_transcript`) | 1가지 (`conversation_entry`) |
| **음성 대화 UI** | 부분적 표시 (음성만) | 완전 표시 (사용자+AI 모두) |
| **파이프라인 상태** | 미전송 | 실시간 전송 (`pipeline_status`) |
| **대화 히스토리** | 없음 | 페이지네이션 지원 (`conversation_history`) |
| **메시지 추적** | 없음 | 서버 ID 기반 중복 제거 |
| **메시지 출처** | 구분 없음 | `MessageSource` enum (TEXT, VOICE, PROACTIVE) |

#### 신규 메시지 타입 4종

**수신 메시지 (서버 → 앱):**

1. **`conversation_entry`** — 모든 대화 메시지 통합 (TEXT, VOICE, PROACTIVE)
2. **`pipeline_status`** — 음성 파이프라인 실시간 상태 (listening/transcribing/thinking/speaking)
3. **`conversation_history`** — 대화 히스토리 일괄 전송 (재연결 + "더 보기" 요청)

**발신 메시지 (앱 → 서버):**

4. **`conversation_history_request`** — 이전 대화 페이지네이션 요청

#### 제거된 메시지 타입

| 제거 타입 | 대체 메시지 | 구분 방법 |
|-----------|-----------|----------|
| `chat_response` | `conversation_entry` | `role=assistant, source=text` |
| `voice_transcript` | `conversation_entry` | `role=user, source=voice` |

---

### 2. Android 데이터 모델 개편 (10개 파일)

#### 2.1 핵심 데이터 모델 변경 (3개 파일)

**`data/model/ChatMessage.kt`** — 메시지 표현 객체
- **신규 필드**:
  - `MessageSource` enum (TEXT, VOICE, PROACTIVE) — 메시지 출처 구분
  - `serverMessageId: String?` — 서버 고유 ID (낙관적 UI 후 매핑용)
  - `source: MessageSource` — 메시지 출처 추적
- **신규 팩토리**: `fromConversationEntry()` — 서버 프로토콜 ↔ 앱 모델 변환
- **삭제된 팩토리**: `fromCharacter()`, `fromVoiceTranscript()`

💡 **개발자 주의**: 기존 테스트에서 이 팩토리들을 직접 호출했다면 변경 필수

**`data/model/BtMessage.kt`** — 블루투스 프로토콜 메시지 정의
- **신규 IncomingMessage 클래스**:
  - `ConversationEntry(id, role, source, text, emotion?, timestamp)`
  - `PipelineStatus(phase, message)`
  - `ConversationHistory(entries, total, hasMore)`
- **신규 OutgoingMessage 클래스**:
  - `ConversationHistoryRequest(beforeId, limit)`
- **신규 데이터 클래스**: `ConversationEntryData`
- **삭제**: `ChatResponse`, `VoiceTranscript`

**`data/repository/ChatRepository.kt`** — 대화 데이터 관리
- **신규 메서드**:
  - `addMessage()` — 낙관적 UI 표시 (즉시 메시지 추가)
  - `addOrUpdateByServerId()` — 서버 ID 기반 중복 제거 + 낙관적 메시지 매핑
  - `syncFromHistory()` — 재연결 시 히스토리 병합 (시간순 정렬)
  - `prependHistory()` — "더 보기" 시 이전 메시지 앞에 추가
- **삭제**: `addUserMessage()`, `addCharacterMessage()`, `addVoiceTranscript()`
- **Flow**: `messages: StateFlow<List<ChatMessage>>` (기존과 동일)

💡 **중요**: `addOrUpdateByServerId()`는 **중복 제거 핵심 로직**. 서버 ID 매핑이 핵심

#### 2.2 블루투스 통신 계층 (3개 파일)

**`bluetooth/MessageProtocol.kt`** — 직렬화/역직렬화
- **역직렬화 변경**:
  ```
  기존: chat_response/voice_transcript 분기
  변경: conversation_entry/pipeline_status/conversation_history 분기
  ```
- **직렬화 추가**: `ConversationHistoryRequest` 직렬화
- **import 변경**: 새 메시지 타입 클래스 추가

**`bluetooth/BluetoothRepository.kt`** — 블루투스 스트림 관리
- **신규 StateFlow**: `pipelineStatus: StateFlow<PipelineStatus?>` — 파이프라인 상태 실시간 추적
- **신규 SharedFlow**: `conversationHistory: SharedFlow<ConversationHistory>` — 히스토리 수신 (replay=0)
- **processIncomingMessage() 변경**: 라우팅 로직 재구성
  ```
  기존: IncomingMessage.ChatResponse → processCharacterMessage()
        IncomingMessage.VoiceTranscript → processVoiceTranscript()
  변경: IncomingMessage.ConversationEntry → chatRepository.addOrUpdateByServerId()
        IncomingMessage.PipelineStatus → pipelineStatus.emit()
        IncomingMessage.ConversationHistory → conversationHistory.emit()
  ```
- **신규 메서드**: `sendConversationHistoryRequest(beforeId, limit)` — 이전 대화 요청

**`bluetooth/IBluetoothRepository.kt`** — 인터페이스 정의
- **신규 프로퍼티**: `pipelineStatus`, `conversationHistory`
- **신규 메서드**: `sendConversationHistoryRequest()`

#### 2.3 ViewModel (1개 파일)

**`viewmodel/ChatViewModel.kt`** — UI 상태 관리
- **Architecture 변경**: `ChatRepository` 내부 생성 (기존: 외부 주입)
  ```kotlin
  private val chatRepository = ChatRepository()
  ```
- **messages 위임**: 기존 `_messages` MutableStateFlow 제거 → `chatRepository.messages` 직접 사용
- **신규 StateFlow**:
  - `pipelinePhase` — 현재 파이프라인 단계
  - `historyLoading` — "더 보기" 로딩 상태
  - `hasMoreHistory` — 더 불러올 히스토리 유무
- **신규 수집기**:
  - `collectPipelineStatus()` — 파이프라인 상태 Stream 수집
  - `collectConversationHistory()` — 히스토리 수신 Stream 수집
- **신규 메서드**: `loadMoreHistory()` — 이전 대화 페이지네이션 트리거
- **sendMessage() 변경**:
  ```
  기존: 서버 응답 대기 후 추가
  변경: chatRepository.addMessage() → 즉시 낙관적 표시
  ```
- **collectIncomingMessages() 변경**: `chatRepository.addOrUpdateByServerId()` 사용

💡 **성능 최적화**: 낙관적 UI 통해 사용자 경험 즉시 개선

#### 2.4 UI 컴포넌트 (2개 파일)

**`ui/components/ChatBubble.kt`** — 메시지 표시
- **신규 출처 아이콘**:
  - `MessageSource.VOICE` → `Icons.Default.Mic` (14dp) — 음성 메시지 표시
  - `MessageSource.PROACTIVE` → `Icons.Default.Star` (14dp) — 선제 대화 표시
  - `MessageSource.TEXT` → 아이콘 없음 (기존과 동일)
- **UI 변경**: 메시지 텍스트 앞에 아이콘 배치

💡 **UX**: 사용자가 메시지 출처를 시각적으로 구분 가능

**`ui/screens/ChatScreen.kt`** — 채팅 화면 메인
- **신규 파라미터**: `pipelinePhase`, `hasMoreHistory`, `historyLoading`, `onLoadMoreHistory`
- **신규 컴포넌트**:
  - **PipelineStatusBanner** — 음성 파이프라인 상태 배너
    ```
    listening → "듣는 중..."
    transcribing → "음성 인식 중..."
    thinking → "생각 중..."
    speaking → "말하는 중..."
    ```
  - **LoadMoreButton** — "이전 대화 불러오기" 버튼 (LazyColumn 상단)
- **동작**: 사용자가 목록 상단 스크롤 → 버튼 활성화 → 클릭 → `onLoadMoreHistory()` 호출

#### 2.5 네비게이션 (1개 파일)

**`navigation/NavGraph.kt`** — 화면 라우팅
- **ChatScreen 호출 변경**: 신규 4개 파라미터 전달
  ```
  기존: ChatScreen()
  변경: ChatScreen(
          pipelinePhase = chatViewModel.pipelinePhase,
          hasMoreHistory = chatViewModel.hasMoreHistory,
          historyLoading = chatViewModel.historyLoading,
          onLoadMoreHistory = { chatViewModel.loadMoreHistory() }
        )
  ```

---

## 🔄 서버-클라이언트 상호작용 방식

### 메시지 흐름 시나리오 5종

#### 시나리오 1: 텍스트 채팅

```
1. 사용자 입력: "안녕하세요"
   ↓ 전송 (앱 → 서버)
2. {"type": "chat", "text": "안녕하세요"}
   ↓ (앱) 낙관적 표시
3. ChatMessage(text="안녕하세요", serverMessageId=null, source=TEXT)
   ↓ 서버 처리 및 응답
4. {"type": "conversation_entry", "id": "msg_42", "role": "user", "source": "text", ...}
   ↓ (앱) serverMessageId 매핑
5. 낙관적 메시지의 serverMessageId = "msg_42"
   ↓ AI 응답 생성
6. {"type": "conversation_entry", "id": "msg_43", "role": "assistant", "source": "text", "text": "안녕하세요!", "emotion": "happy", ...}
   ↓ (앱) 추가
7. 채팅 목록에 AI 응답 표시
```

**핵심**: 낙관적 UI → 서버 ID 매핑 → 중복 제거

#### 시나리오 2: 음성 채팅

```
1. 마이크 ON (앱에서 서버로 신호)
   ↓ 서버가 음성 감지
2. pipeline_status (phase=listening) → "듣는 중..." 배너 표시
   ↓ 음성 인식 시작
3. pipeline_status (phase=transcribing) → "음성 인식 중..." 배너 업데이트
   ↓ STT 완료
4. conversation_entry (role=user, source=voice, text="오늘 날씨가 좋네요")
   → 채팅 목록에 사용자 음성 메시지 추가 (🎤 아이콘)
   ↓ LLM 응답 생성
5. pipeline_status (phase=thinking) → "생각 중..." 배너 업데이트
   ↓ TTS 준비
6. conversation_entry (role=assistant, source=voice, text="날씨가 정말 좋네요!", emotion="happy")
   → 채팅 목록에 AI 음성 응답 추가
   ↓ TTS 재생
7. pipeline_status (phase=speaking) → "말하는 중..." 배너 업데이트
   ↓ TTS 완료
8. pipeline_status (phase=listening) → 다시 대기 상태
```

**핵심**: 실시간 파이프라인 상태 + 음성 메시지 UI 표시

#### 시나리오 3: 재연결 히스토리 동기화

```
1. BT 재연결 성공
   ↓ 기본 상태 정보 전송
2. status + wifi_device_info (기존과 동일)
   ↓ 히스토리 일괄 전송
3. conversation_history (entries=[msg_1, msg_2, ...msg_50], total=150, has_more=true)
   ↓ (앱) ChatRepository.syncFromHistory()
   - 기존 메시지와 병합
   - serverMessageId 기반 중복 제거
   - 시간순 정렬
4. 채팅 목록에 이전 대화 로드 완료
```

**핵심**: 자동 히스토리 동기화 + 중복 제거

#### 시나리오 4: "더 보기" 페이지네이션

```
1. 사용자가 LazyColumn 상단의 "이전 대화 불러오기" 버튼 탭
   ↓ (앱) 로딩 상태 표시
2. {"type": "conversation_history_request", "before_id": "msg_10", "limit": 50}
   ↓ 앱 → 서버 요청
3. (서버) msg_10 이전의 50개 메시지 조회
   ↓ 응답
4. {"type": "conversation_history", "entries": [...], "total": 150, "has_more": true}
   ↓ (앱) ChatRepository.prependHistory()
5. 메시지 목록 앞에 이전 대화 50개 추가
   ↓ (서버에서 has_more=false 수신시)
6. 버튼 자동 숨김
```

**핵심**: 페이지네이션 기반 대화 히스토리 로드

#### 시나리오 5: 선제 대화 (Proactive Chat)

```
1. 서버 ProactiveEngine이 조건 충족 (예: 30분 무입력)
   ↓ 선제 대화 트리거
2. {"type": "conversation_entry", "id": "msg_X", "role": "assistant", "source": "proactive", "text": "뭔가 도와드릴 게 있나요?", "emotion": "helpful"}
   ↓ (앱) 메시지 추가
3. 채팅 목록에 AI 선제 메시지 표시 (⭐ 별 아이콘)
   ↓ 사용자가 응답하거나 무시
4. 일반 대화 진행 또는 유지
```

**핵심**: source=proactive로 선제 메시지 구분

---

## 📡 주요 API/엔드포인트 명세

### 메시지 구조 정의

#### 1. `conversation_entry` (서버 → 앱)

**용도**: 모든 대화 메시지 통합 전송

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

| 필드 | 타입 | 설명 | 필수 |
|------|------|------|------|
| `type` | string | `"conversation_entry"` | ✅ |
| `id` | string | 서버 고유 ID (msg_{N}, 단조 증가) | ✅ |
| `role` | string | `"user"` 또는 `"assistant"` | ✅ |
| `source` | string | `"text"`, `"voice"`, `"proactive"` | ✅ |
| `text` | string | 메시지 본문 | ✅ |
| `emotion` | string? | 감정 (role=assistant일 때만) | ❌ |
| `timestamp` | long | Unix milliseconds | ✅ |

**처리 로직 (Android)**:
```kotlin
when (entry.source) {
    "text" -> ChatBubble() // 텍스트 아이콘 없음
    "voice" -> ChatBubble(icon=Icons.Default.Mic) // 🎤 아이콘
    "proactive" -> ChatBubble(icon=Icons.Default.Star) // ⭐ 아이콘
}
```

#### 2. `pipeline_status` (서버 → 앱)

**용도**: 음성 처리 파이프라인 상태 실시간 전송

```json
{
  "type": "pipeline_status",
  "phase": "listening",
  "message": "음성 감지 대기 중"
}
```

| phase | 설명 | UI 표시 |
|-------|------|--------|
| `idle` | 대기 중 | (배너 없음) |
| `listening` | 마이크 녹음 중 | "듣는 중..." |
| `transcribing` | STT 처리 중 | "음성 인식 중..." |
| `thinking` | LLM 응답 생성 중 | "생각 중..." |
| `speaking` | TTS 재생 중 | "말하는 중..." |

**처리 로직 (Android)**:
```kotlin
pipelineStatus.collect { status ->
    when (status.phase) {
        "listening" -> showBanner("듣는 중...")
        "transcribing" -> updateBanner("음성 인식 중...")
        "thinking" -> updateBanner("생각 중...")
        "speaking" -> updateBanner("말하는 중...")
        "idle" -> hideBanner()
    }
}
```

#### 3. `conversation_history` (서버 → 앱)

**용도**: 대화 히스토리 일괄 전송 (재연결 + "더 보기" 요청 시)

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

| 필드 | 타입 | 설명 |
|------|------|------|
| `type` | string | `"conversation_history"` |
| `entries` | array | `conversation_entry` 배열 |
| `total` | int | 전체 메시지 수 |
| `has_more` | bool | 더 불러올 메시지 유무 |

**처리 로직 (Android)**:
```kotlin
conversationHistory.collect { history ->
    chatRepository.syncFromHistory(history.entries) // 재연결 시
    // 또는
    chatRepository.prependHistory(history.entries) // "더 보기" 시

    // UI 업데이트
    hasMoreHistory = history.has_more
}
```

#### 4. `conversation_history_request` (앱 → 서버)

**용도**: 이전 대화 요청 (페이지네이션)

```json
{
  "type": "conversation_history_request",
  "before_id": "msg_10",
  "limit": 50
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `type` | string | `"conversation_history_request"` |
| `before_id` | string | 이 ID 이전의 메시지 조회 |
| `limit` | int | 조회 개수 (권장 50) |

**호출 시점**:
```kotlin
// "더 보기" 버튼 클릭
bluetoothRepository.sendConversationHistoryRequest(
    beforeId = messages.first().serverMessageId,
    limit = 50
)
```

---

## ⚠️ 개발 시 주의할 점

### 1. **서버와 앱 동시 배포 필수**

**문제**: 기존 `chat_response`/`voice_transcript` 프로토콜이 **완전 제거**되었습니다.

**위험 시나리오**:
- ❌ 구 버전 서버 + 신 버전 앱 = 메시지 수신 불가 (프로토콜 불일치)
- ❌ 신 버전 서버 + 구 버전 앱 = 예상 불가능한 에러 (메시지 타입 인식 불가)

**필수 조치**:
- ✅ CI/CD 파이프라인에 **버전 검증** 단계 추가
- ✅ 배포 전 서버-앱 **프로토콜 버전 동기화 확인**
- ✅ 롤백 계획 수립 (양쪽 모두)

### 2. **Material Icons 의존성**

**현황**: `Icons.Default.Mic`, `Icons.Default.Star` 등 기본 Material Icons만 사용

**추가 의존성**: 불필요

**확인 사항**:
- ✅ build.gradle에서 Extended Icons(`io.material:material-icons-extended`) 미포함 확인
- ✅ ChatBubble에서 사용하는 아이콘이 기본 Material Icons 범위 내 확인

### 3. **Mock 객체 업데이트 필수**

**영향받는 파일**:
- `MockBluetoothRepository.kt` — `pipelineStatus`, `conversationHistory`, `sendConversationHistoryRequest()` 미구현
- `MockMessageProtocol.kt` — 새 메시지 타입 미지원
- 테스트 픽스처 — 레거시 팩토리 호출

**필수 수정 사항**:

```kotlin
// MockBluetoothRepository
override val pipelineStatus: StateFlow<PipelineStatus?> = MutableStateFlow(null)
override val conversationHistory: SharedFlow<ConversationHistory> = MutableSharedFlow()

override suspend fun sendConversationHistoryRequest(beforeId: String, limit: Int) {
    // Mock 구현 또는 No-op
}

// 테스트 픽스처
// 기존
ChatMessage.fromCharacter("응답", "happy")
// 변경
ChatMessage.fromConversationEntry(
    id = "msg_1",
    role = "assistant",
    source = "text",
    text = "응답",
    emotion = "happy",
    timestamp = System.currentTimeMillis()
)
```

### 4. **SharedFlow replay 설정 주의**

**상황**: `conversationHistory`는 `replay=0` (최신 이벤트 미저장)

**위험**: 화면 전환 중 수신된 히스토리가 유실될 수 있음

**검토 사항**:
- 화면 전환 시 히스토리 로드 누락 가능성 테스트
- 필요시 `replay=1`로 변경 검토
- 또는 화면 진입 시 명시적 히스토리 요청

### 5. **기존 테스트 파일 수정**

**영향받는 테스트 (6개)**:

| 테스트 파일 | 수정 이유 |
|------------|----------|
| `ChatViewModelTest.kt` | `fromCharacter()` 호출, `_messages` 직접 접근 |
| `ChatRepositoryTest.kt` | `addUserMessage()`, `addCharacterMessage()`, `addVoiceTranscript()` 호출 |
| `BluetoothRepositoryTest.kt` | `ChatResponse`/`VoiceTranscript` 수신 라우팅 테스트 |
| `MessageProtocolTest.kt` | `chat_response`/`voice_transcript` 직렬화/역직렬화 테스트 |
| `MockBluetoothRepository.kt` | `pipelineStatus`/`conversationHistory` Flow 미구현 |
| `MockMessageProtocol.kt` | 새 메시지 타입 미지원 |

**권장 수정 방향**:

```kotlin
// ChatRepositoryTest.kt
// 기존
val result = chatRepository.addUserMessage("사용자 텍스트")

// 변경
val message = ChatMessage.fromConversationEntry(
    id = "msg_1",
    role = "user",
    source = "text",
    text = "사용자 텍스트",
    emotion = null,
    timestamp = System.currentTimeMillis()
)
chatRepository.addMessage(message)

// BluetoothRepositoryTest.kt
// 기존
protocolFlow.emit(IncomingMessage.ChatResponse(text = "응답", emotion = "happy"))

// 변경
protocolFlow.emit(IncomingMessage.ConversationEntry(
    id = "msg_1",
    role = "assistant",
    source = "text",
    text = "응답",
    emotion = "happy",
    timestamp = 1000L
))
```

### 6. **낙관적 UI 안정성**

**로직 검증**:
- ✅ `addMessage()` → 즉시 UI 표시 (serverMessageId=null)
- ✅ `conversation_entry` 수신 → `addOrUpdateByServerId()` 호출
- ✅ serverMessageId 매핑 → 중복 제거

**테스트 필수**:
- 네트워크 지연 상황에서 중복 표시 없음 확인
- 메시지 순서 유지 확인
- 오프라인 후 재연결 시 히스토리 병합 정상 동작 확인

---

## 🧪 테스트 필수 항목 및 시나리오

### 1. 빌드 검증 (최우선)

```bash
./gradlew assembleDebug
```

**확인 사항**:
- [ ] 컴파일 에러 없음 (특히 `fromCharacter`, `fromVoiceTranscript` 제거 관련)
- [ ] Material Icons 사용 문제 없음 (`Icons.Default.Mic`, `Icons.Default.Star`)
- [ ] 모든 import 정상
- [ ] 타입 안전성 (Kotlin 컴파일러)

### 2. 단위 테스트 (6개 파일 수정)

**`ChatViewModelTest.kt`**:
```kotlin
fun testTextMessageSendOptimistic() {
    // 1. sendMessage() 호출
    // 2. 즉시 UI에 메시지 표시 (낙관적)
    // 3. serverMessageId=null 확인
    // 4. conversation_entry 수신
    // 5. serverMessageId 매핑 확인
}
```

**`ChatRepositoryTest.kt`**:
```kotlin
fun testAddOrUpdateByServerId() {
    // 1. addMessage() → serverMessageId=null
    // 2. addOrUpdateByServerId() → 기존 메시지 업데이트 (중복 제거)
    // 3. 메시지 목록에 1개만 존재 확인
}

fun testSyncFromHistory() {
    // 1. 기존 메시지 3개 + 히스토리 5개 수신
    // 2. syncFromHistory() → 중복 제거 + 시간순 정렬
    // 3. 총 5개 메시지 (처음 3개는 덮어씀)
}

fun testPrependHistory() {
    // 1. 기존 메시지 [msg_50~msg_100]
    // 2. prependHistory([msg_1~msg_49]) 호출
    // 3. 결과: [msg_1~msg_100] (시간순)
}
```

**`BluetoothRepositoryTest.kt`**:
```kotlin
fun testConversationEntryRouting() {
    // 1. IncomingMessage.ConversationEntry 수신
    // 2. chatRepository.addOrUpdateByServerId() 호출 확인
}

fun testPipelineStatusRouting() {
    // 1. IncomingMessage.PipelineStatus 수신
    // 2. pipelineStatus StateFlow 업데이트 확인
}

fun testConversationHistoryRouting() {
    // 1. IncomingMessage.ConversationHistory 수신
    // 2. conversationHistory SharedFlow 발행 확인
}
```

**`MessageProtocolTest.kt`**:
```kotlin
fun testConversationEntryDeserialization() {
    // 1. JSON 문자열 → ConversationEntry 역직렬화
    // 2. 모든 필드 매핑 확인
}

fun testConversationHistoryRequestSerialization() {
    // 1. ConversationHistoryRequest → JSON 직렬화
    // 2. before_id, limit 필드 확인
}
```

### 3. E2E 기능 테스트 시나리오 (6가지)

#### TC-01: 텍스트 채팅 기본 동작

**사전 조건**: BT 연결 완료

**단계**:
1. 앱에서 텍스트 "안녕하세요" 입력 → 전송
2. **확인 1**: 낙관적 UI 표시 (전송 즉시 메시지 표시)
3. **확인 2**: serverMessageId=null (로그 확인)
4. 서버 응답 수신
5. **확인 3**: serverMessageId="msg_N" 매핑 (로그)
6. **확인 4**: AI 응답 "안녕하세요!" 채팅에 표시
7. **확인 5**: 중복 메시지 없음 (메시지 목록 1개)

**기대 결과**: ✅ 모두 통과

#### TC-02: 음성 채팅 동기화

**사전 조건**: BT 연결 완료, 마이크 권한 허용

**단계**:
1. ChatScreen에서 마이크 ON
2. **확인 1**: PipelineStatusBanner 표시 "듣는 중..."
3. 사용자가 음성으로 "오늘 날씨가 좋네요" 말함
4. **확인 2**: PipelineStatusBanner 업데이트 "음성 인식 중..."
5. **확인 3**: 채팅 목록에 사용자 음성 메시지 추가 (🎤 아이콘 확인)
6. **확인 4**: PipelineStatusBanner "생각 중..." → "말하는 중..."
7. **확인 5**: AI 음성 응답이 채팅에 표시
8. **확인 6**: PipelineStatusBanner "듣는 중..." (루프)

**기대 결과**: ✅ 배너 상태 전환 자연스럽고, 음성 메시지 UI 명확

#### TC-03: 재연결 히스토리 동기화

**사전 조건**: 이미 10개 이상 메시지 송수신 완료

**단계**:
1. BT 연결 중 대화 진행 ("메시지 1", "메시지 2", ...)
2. BT 강제 연결 끊기 (모바일 블루투스 설정에서)
3. 채팅 화면 상태 확인 (이전 메시지 표시되어 있음)
4. BT 재연결 시작 (디바이스 선택 화면에서 다시 연결)
5. **확인 1**: BT 재연결 성공 → ChatScreen으로 전환
6. **확인 2**: 이전 대화 히스토리가 자동 로드됨 (최근 50개)
7. **확인 3**: 중복 메시지 없음 (serverMessageId 기반 중복 제거)
8. **확인 4**: 메시지 시간순 정렬 정상

**기대 결과**: ✅ 히스토리 자동 동기화, 중복 제거 완벽

#### TC-04: "더 보기" 페이지네이션

**사전 조건**: 최소 50개 이상 메시지 존재, `has_more=true`

**단계**:
1. ChatScreen에서 LazyColumn 상단으로 스크롤
2. **확인 1**: "이전 대화 불러오기" 버튼 표시
3. 버튼 탭
4. **확인 2**: 로딩 인디케이터 표시 (`historyLoading=true`)
5. **확인 3**: 앱 → 서버 `conversation_history_request` 전송 (로그)
6. **확인 4**: 서버 → 앱 `conversation_history` 수신
7. **확인 5**: 메시지 목록 앞에 이전 대화 50개 추가
8. **확인 6**: 로딩 인디케이터 숨김
9. **확인 7**: 서버에서 `has_more=false` 수신 → 버튼 자동 숨김

**기대 결과**: ✅ 페이지네이션 자연스럽고, 중복 없음

#### TC-05: 선제 대화 표시

**사전 조건**: 서버 ProactiveEngine 활성화 (약 30분 무입력 후)

**단계**:
1. 채팅 화면 아무 입력 없이 30분 대기 (또는 서버에서 강제 트리거)
2. **확인 1**: 앱이 `conversation_entry (source=proactive)` 수신
3. **확인 2**: 채팅 목록에 AI 선제 메시지 표시 (⭐ 별 아이콘)
4. **확인 3**: 메시지 emotion 정상 표시 (예: "helpful")
5. 사용자가 응답 또는 무시
6. **확인 4**: 일반 대화 진행

**기대 결과**: ✅ 선제 메시지 시각적으로 구분, 자연스러운 흐름

#### TC-06: 기존 기능 회귀 테스트

**사전 조건**: 모든 기존 기능 정상 동작 확인

**단계**:
1. 설정 화면 진입
2. **확인 1**: Wi-Fi 스캔 버튼 정상
3. **확인 2**: Wi-Fi 연결 정상 (상태 표시)
4. **확인 3**: 저장 버튼 정상
5. ChatScreen으로 복귀
6. **확인 4**: 채팅 기능 정상 (텍스트 전송, 응답)
7. **확인 5**: 마이크 ON/OFF 토글 정상
8. **확인 6**: BT 연결/해제 정상

**기대 결과**: ✅ 레거시 기능 모두 정상

---

## 📚 서버 측 변경 요약 (참고용)

Android 개발자가 서버 동작을 이해하는 데 필수적인 변경 사항:

| 서버 파일 | 변경 내용 | 영향 |
|----------|---------|------|
| `src/memory/conversation_store.py` | **신규** — SQLite 대화 영구 저장소 | 히스토리 조회 기반 제공 |
| `src/bluetooth/protocol.py` | `make_conversation_entry()`, `make_pipeline_status()`, `make_conversation_history()` 추가 | 메시지 생성 로직 |
| `src/bluetooth/handler.py` | `conversation_history_request` 핸들러 추가 | 페이지네이션 요청 처리 |
| `src/core/orchestrator.py` | `_process_message()` 통합, `_on_voice_chat()` 삭제, 히스토리 전송 | 메시지 라우팅 재구성 |

**서버 동작 핵심**:
- **BT 연결 직후**: 최근 50개 대화 자동 전송 (`conversation_history`)
- **음성 처리**: 실시간 파이프라인 상태 전송 (`pipeline_status`)
- **대화 저장**: SQLite에 영구 저장
- **페이지네이션**: `conversation_history_request` 수신 → 이전 대화 조회

---

## 🚀 배포 체크리스트

### 코드 준비 (Android)

- [ ] **컴파일**: `./gradlew assembleDebug` 성공
- [ ] **린트**: `./gradlew lint` 통과
- [ ] **단위 테스트**: 6개 테스트 파일 수정 + 통과
  - [ ] `ChatViewModelTest.kt`
  - [ ] `ChatRepositoryTest.kt`
  - [ ] `BluetoothRepositoryTest.kt`
  - [ ] `MessageProtocolTest.kt`
  - [ ] `MockBluetoothRepository.kt` 업데이트
  - [ ] `MockMessageProtocol.kt` 업데이트
- [ ] **E2E 테스트**: 6가지 시나리오 통과
  - [ ] TC-01: 텍스트 채팅
  - [ ] TC-02: 음성 채팅
  - [ ] TC-03: 재연결 동기화
  - [ ] TC-04: 페이지네이션
  - [ ] TC-05: 선제 대화
  - [ ] TC-06: 회귀 테스트

### 배포 준비

- [ ] **버전 동기화**: 서버 커밋 94048fe + Android 변경사항 동시 배포 계획 수립
- [ ] **롤백 계획**: 양쪽 모두 롤백 가능성 검토
- [ ] **배포 공지**: 개발팀/QA 팀 알림 (동시 배포 필수)
- [ ] **모니터링**: 배포 후 에러 로그 모니터링 (특히 메시지 프로토콜)

### 배포 후 검증

- [ ] **기능 테스트**: 실제 기기에서 6가지 시나리오 재검증
- [ ] **안정성**: 24시간 모니터링 (메시지 손실, 히스토리 누락 등)
- [ ] **사용자 피드백**: 초기 사용자 관찰 (UI 자연스러움, 성능)

---

## 📖 관련 문서 링크

| 문서 | 경로 | 대상 |
|------|------|------|
| **구현 계획서** (전체 코드 포함) | `docs/plans/2026-03-17-unified-chat-architecture.md` | 개발자 |
| **서버 코어 분석** | `docs/investigation_server_core_voice_pipeline.md` | 아키텍처 이해 |
| **서버 BT 프로토콜 분석** | `docs/investigation_server_bt_protocol.md` | 프로토콜 명세 |
| **Android BT 데이터 레이어 분석** | `docs/investigation_android_bt_data_layer.md` | 데이터 모델 |
| **Android UI 분석** | `docs/investigation_android_ui_chat.md` | UI 구현 |
| **본 리포트** | `docs/android-unified-chat-architecture-analysis-report.md` | 종합 가이드 |

---

## 📝 요약

### 핵심 변경

1. **메시지 프로토콜**: 2개 (텍스트/음성) → 1개 (통합) + 2개 신규 (파이프라인 상태, 히스토리)
2. **데이터 모델**: `MessageSource` enum, `serverMessageId` 추가
3. **블루투스**: `pipelineStatus`, `conversationHistory` Flow 추가
4. **ViewModel**: 낙관적 UI, 히스토리 페이지네이션 지원
5. **UI**: 출처 아이콘 (🎤 음성, ⭐ 선제), 파이프라인 배너, "더 보기" 버튼

### 개발자 주의사항

1. ⚠️ **서버와 함께 배포 필수** (프로토콜 호환성)
2. ⚠️ **테스트 파일 6개 수정** (레거시 메서드 제거)
3. ⚠️ **Mock 객체 업데이트** (새 Flow 구현)
4. ⚠️ **중복 제거 로직** (serverMessageId 매핑)

### 기대 효과

✅ 음성 대화의 완전한 UI 지원
✅ 실시간 음성 파이프라인 상태 표시
✅ 자동 히스토리 동기화 (재연결 시)
✅ 대화 히스토리 무한 스크롤 (페이지네이션)
✅ 선제 대화 지원 (ProactiveEngine)

---

**작성일**: 2026-03-18
**최종 검토**: 필독 후 배포 진행
