# 메시지 크기 검증 구현 계획

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** ChatViewModel에 MAX_MESSAGE_LENGTH(4000자) 검증을 추가하고, ChatScreen UI에 글자 수 표시 및 입력 제한을 적용합니다.

**Architecture:** TDD 기반으로 테스트를 먼저 작성한 후 구현합니다. ChatViewModel에 크기 검증 로직을 추가하고, ChatScreen에 UI 피드백(글자 수 표시 및 색상 변화)를 추가합니다.

**Tech Stack:** Kotlin, Jetpack Compose, JUnit4, Coroutines Test, Material3

---

## Task 6-1: 테스트 케이스 작성 (TDD RED)

### 파일 구조
- **Modify:** `/home/ubuntu/first/android/app/src/test/java/com/emotionalchat/viewmodel/ChatViewModelTest.kt`

### Step 1: 테스트 케이스 6개 추가

ChatViewModelTest.kt의 끝에 다음 6개 테스트를 추가합니다:

```kotlin
// ── sendMessage 크기 검증 테스트 (Task 6-1) ──

@Test
fun `4000자까지의 메시지는 정상 전송된다`() = runTest {
    advanceUntilIdle()
    val messageOf4000Chars = "a".repeat(4000)
    viewModel.updateInputText(messageOf4000Chars)
    viewModel.sendMessage()
    advanceUntilIdle()

    val messages = viewModel.messages.value
    assertEquals(1, messages.size)
    assertEquals(messageOf4000Chars, messages[0].text)
    assertEquals(1, mockRepo.sentChats.size)
    assertEquals(messageOf4000Chars, mockRepo.sentChats[0])
}

@Test
fun `4001자 이상의 메시지는 전송되지 않는다`() = runTest {
    advanceUntilIdle()
    val messageOf4001Chars = "a".repeat(4001)
    viewModel.updateInputText(messageOf4001Chars)
    viewModel.sendMessage()
    advanceUntilIdle()

    assertTrue(viewModel.messages.value.isEmpty())
    assertTrue(mockRepo.sentChats.isEmpty())
}

@Test
fun `5000자 메시지는 전송되지 않는다`() = runTest {
    advanceUntilIdle()
    val messageOf5000Chars = "a".repeat(5000)
    viewModel.updateInputText(messageOf5000Chars)
    viewModel.sendMessage()
    advanceUntilIdle()

    assertTrue(viewModel.messages.value.isEmpty())
    assertTrue(mockRepo.sentChats.isEmpty())
}

@Test
fun `한글 4000자 메시지는 정상 전송된다`() = runTest {
    advanceUntilIdle()
    val koreanMessage = "가".repeat(4000)
    viewModel.updateInputText(koreanMessage)
    viewModel.sendMessage()
    advanceUntilIdle()

    val messages = viewModel.messages.value
    assertEquals(1, messages.size)
    assertEquals(koreanMessage, messages[0].text)
    assertEquals(1, mockRepo.sentChats.size)
}

@Test
fun `한글 4001자 메시지는 전송되지 않는다`() = runTest {
    advanceUntilIdle()
    val koreanMessage = "가".repeat(4001)
    viewModel.updateInputText(koreanMessage)
    viewModel.sendMessage()
    advanceUntilIdle()

    assertTrue(viewModel.messages.value.isEmpty())
    assertTrue(mockRepo.sentChats.isEmpty())
}

@Test
fun `여러 메시지가 모두 크기 제한을 따른다`() = runTest {
    advanceUntilIdle()

    // 정상 메시지 (3000자)
    val validMessage1 = "a".repeat(3000)
    viewModel.updateInputText(validMessage1)
    viewModel.sendMessage()
    advanceUntilIdle()

    // 초과 메시지 (4500자)
    val invalidMessage = "b".repeat(4500)
    viewModel.updateInputText(invalidMessage)
    viewModel.sendMessage()
    advanceUntilIdle()

    // 정상 메시지 (4000자)
    val validMessage2 = "c".repeat(4000)
    viewModel.updateInputText(validMessage2)
    viewModel.sendMessage()
    advanceUntilIdle()

    // 결과: 정상 2개, 초과 0개
    val messages = viewModel.messages.value
    assertEquals(2, messages.size)
    assertEquals(3000, messages[0].text.length)
    assertEquals(4000, messages[1].text.length)
    assertEquals(2, mockRepo.sentChats.size)
}
```

### Step 2: 테스트 실행 (FAIL 확인)

```bash
cd /home/ubuntu/first/android
./gradlew test -v 2>&1 | grep -A 50 "ChatViewModelTest"
```

**예상 결과**: 6개 테스트 모두 FAIL

---

## Task 6-2: ChatViewModel 구현 (TDD GREEN)

### 파일 구조
- **Modify:** `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/viewmodel/ChatViewModel.kt`

### Step 1: MAX_MESSAGE_LENGTH 상수 추가

ChatViewModel.kt의 companion object에 다음을 추가합니다:

```kotlin
companion object {
    private const val TAG = "ChatViewModel"
    const val MAX_MESSAGE_LENGTH = 4000  // 메시지 최대 길이
}
```

### Step 2: sendMessage() 메서드에 크기 검증 로직 추가

sendMessage() 메서드를 다음과 같이 수정합니다:

```kotlin
/**
 * 현재 inputText를 사용자 메시지로 추가하고,
 * btRepo.sendChat()을 호출한 뒤 inputText를 초기화한다.
 * 입력이 비어있거나 공백만 있으면 무시한다.
 * MAX_MESSAGE_LENGTH를 초과하면 무시한다.
 */
fun sendMessage() {
    val text = _inputText.value.trim()
    if (text.isEmpty()) {
        Log.d(TAG, "sendMessage(): 빈 입력 무시")
        return
    }

    if (text.length > MAX_MESSAGE_LENGTH) {
        Log.w(TAG, "sendMessage(): 메시지 길이 초과 무시 (${text.length}/${MAX_MESSAGE_LENGTH})")
        return
    }

    Log.i(TAG, "========== 사용자 메시지 전송: '$text' ==========")
    val userMessage = ChatMessage.fromUser(text)
    _messages.value = _messages.value + userMessage
    Log.d(TAG, "메시지 목록에 사용자 메시지 추가 (총 ${_messages.value.size}개)")
    _inputText.value = ""

    viewModelScope.launch {
        Log.d(TAG, "btRepo.sendChat() 호출 - 연결상태: ${btRepo.connectionState.value}")
        val result = btRepo.sendChat(text)
        if (result.isSuccess) {
            Log.i(TAG, "채팅 전송 성공")
        } else {
            Log.e(TAG, "채팅 전송 실패: ${result.exceptionOrNull()?.message}")
        }
    }
}
```

### Step 3: 테스트 실행 (PASS 확인)

```bash
cd /home/ubuntu/first/android
./gradlew test -v 2>&1 | grep -A 50 "ChatViewModelTest"
```

**예상 결과**: 6개 테스트 모두 PASS

### Step 4: 커밋

```bash
cd /home/ubuntu/first/android
git add app/src/main/java/com/emotionalchat/viewmodel/ChatViewModel.kt
git add app/src/test/java/com/emotionalchat/viewmodel/ChatViewModelTest.kt
git commit -m "feat: 메시지 크기 검증(MAX_MESSAGE_LENGTH=4000) 추가"
```

---

## Task 6-3: ChatScreen UI 개선

### 파일 구조
- **Modify:** `/home/ubuntu/first/android/app/src/main/java/com/emotionalchat/ui/screens/ChatScreen.kt`

### Step 1: MAX_MESSAGE_LENGTH 상수 추가 및 글자 수 표시

ChatScreen.kt의 파일 최상단에 상수를 추가합니다:

```kotlin
private const val MAX_MESSAGE_LENGTH = 4000
```

### Step 2: ChatInputBar 컴포저블 수정

ChatInputBar를 다음과 같이 수정합니다:

```kotlin
/**
 * 채팅 하단 입력 바.
 * TextField + 마이크 토글 버튼 + 글자 수 표시 + 전송 버튼.
 */
@Composable
private fun ChatInputBar(
    inputText: String,
    micEnabled: Boolean,
    onInputChange: (String) -> Unit,
    onSend: () -> Unit,
    onMicToggle: () -> Unit
) {
    val charCount = inputText.length
    val isNearLimit = charCount > 3600  // 90% 이상
    val isOverLimit = charCount > MAX_MESSAGE_LENGTH

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 8.dp, vertical = 8.dp)
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically
        ) {
            // 마이크 토글 버튼
            IconButton(onClick = onMicToggle) {
                Icon(
                    imageVector = if (micEnabled) Icons.Default.Mic else Icons.Default.MicOff,
                    contentDescription = if (micEnabled) "마이크 끄기" else "마이크 켜기",
                    tint = if (micEnabled) MaterialTheme.colorScheme.primary else Color.Gray
                )
            }

            // 텍스트 입력 (4000자 제한)
            OutlinedTextField(
                value = inputText,
                onValueChange = { newText ->
                    if (newText.length <= MAX_MESSAGE_LENGTH) {
                        onInputChange(newText)
                    }
                },
                modifier = Modifier.weight(1f),
                placeholder = { Text("메시지를 입력하세요") },
                maxLines = 3,
                singleLine = false
            )

            Spacer(modifier = Modifier.width(4.dp))

            // 전송 버튼
            IconButton(
                onClick = onSend,
                enabled = inputText.isNotBlank() && !isOverLimit
            ) {
                Icon(
                    imageVector = Icons.Default.Send,
                    contentDescription = "전송",
                    tint = if (inputText.isNotBlank() && !isOverLimit)
                        MaterialTheme.colorScheme.primary
                    else
                        Color.Gray
                )
            }
        }

        // 글자 수 표시
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 8.dp, vertical = 4.dp),
            horizontalArrangement = Arrangement.End
        ) {
            Text(
                text = "$charCount / $MAX_MESSAGE_LENGTH",
                fontSize = MaterialTheme.typography.labelSmall.fontSize,
                color = when {
                    isOverLimit -> Color.Red
                    isNearLimit -> Color.Magenta
                    else -> Color.Gray
                }
            )
        }
    }
}
```

### Step 3: 빌드 확인

```bash
cd /home/ubuntu/first/android
./gradlew build 2>&1 | tail -20
```

**예상 결과**: "BUILD SUCCESSFUL"

### Step 4: 커밋

```bash
cd /home/ubuntu/first/android
git add app/src/main/java/com/emotionalchat/ui/screens/ChatScreen.kt
git commit -m "feat: ChatScreen UI 개선 - 글자 수 표시 및 4000자 제한 추가"
```

---

## Task 6-4: 빌드 및 검증

### Step 1: 전체 테스트 실행

```bash
cd /home/ubuntu/first/android
./gradlew test -v 2>&1 | tail -30
```

**예상 결과**: 모든 테스트 PASS

### Step 2: 빌드 검증

```bash
cd /home/ubuntu/first/android
./gradlew build 2>&1 | tail -20
```

**예상 결과**: "BUILD SUCCESSFUL"

### Step 3: 결과 확인

```bash
cd /home/ubuntu/first/android
./gradlew testDebugUnitTest 2>&1 | grep -E "(PASSED|FAILED|Test)"
```

---

## Task 6-5: 최종 커밋 및 정리

### Step 1: 변경 파일 확인

```bash
cd /home/ubuntu/first
git status
```

### Step 2: 전체 커밋

```bash
cd /home/ubuntu/first
git add -A
git commit -m "feat: Task 6 - 메시지 크기 검증(4000자 제한) 완료

- ChatViewModel에 MAX_MESSAGE_LENGTH=4000 상수 추가
- sendMessage() 크기 검증 로직 구현
- ChatScreen에 글자 수 표시 및 색상 피드백 추가
- 4000자 제한 UI 로직 추가
- 6개 단위 테스트 작성 및 모두 통과"
```

### Step 3: 최종 검증

```bash
cd /home/ubuntu/first
git log -1 --stat
```

---

## 주요 변경사항 요약

| 단계 | 파일 | 변경사항 | 테스트 |
|------|------|---------|--------|
| 6-1 | ChatViewModelTest.kt | 6개 테스트 케이스 추가 (FAIL) | FAIL ✓ |
| 6-2 | ChatViewModel.kt | MAX_MESSAGE_LENGTH 상수 + 검증 로직 | PASS ✓ |
| 6-3 | ChatScreen.kt | 글자 수 표시 + 색상 + 입력 제한 | Build ✓ |
| 6-4 | - | 전체 테스트 및 빌드 검증 | Success ✓ |
| 6-5 | - | 커밋 및 정리 | Complete ✓ |

---

## 구현 체크리스트

- [ ] Task 6-1: 6개 테스트 작성 및 FAIL 확인
- [ ] Task 6-2: ChatViewModel 구현 및 테스트 PASS 확인
- [ ] Task 6-3: ChatScreen UI 개선 및 빌드 성공
- [ ] Task 6-4: 모든 테스트 및 빌드 검증
- [ ] Task 6-5: 커밋 완료
