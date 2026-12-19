package com.emotionalchat.data.repository

import com.emotionalchat.data.model.ChatMessage
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class ChatRepositoryTest {

    private lateinit var repository: ChatRepository

    @Before
    fun setUp() {
        repository = ChatRepository()
    }

    // =============================================
    // 초기 상태 테스트
    // =============================================

    @Test
    fun `초기 상태에서 메시지 목록은 비어있다`() = runTest {
        val messages = repository.messages.first()
        assertTrue(messages.isEmpty())
    }

    // =============================================
    // addMessage (사용자 메시지) 테스트
    // =============================================

    @Test
    fun `사용자 메시지를 추가하면 목록에 포함된다`() = runTest {
        repository.addMessage(ChatMessage.fromUser("안녕하세요!"))

        val messages = repository.messages.first()
        assertEquals(1, messages.size)
        assertEquals("안녕하세요!", messages[0].text)
        assertTrue(messages[0].isFromUser)
    }

    @Test
    fun `여러 사용자 메시지를 추가하면 순서대로 포함된다`() = runTest {
        repository.addMessage(ChatMessage.fromUser("첫번째"))
        repository.addMessage(ChatMessage.fromUser("두번째"))
        repository.addMessage(ChatMessage.fromUser("세번째"))

        val messages = repository.messages.first()
        assertEquals(3, messages.size)
        assertEquals("첫번째", messages[0].text)
        assertEquals("두번째", messages[1].text)
        assertEquals("세번째", messages[2].text)
    }

    @Test
    fun `사용자 메시지의 isFromUser는 true이다`() = runTest {
        repository.addMessage(ChatMessage.fromUser("테스트"))

        val messages = repository.messages.first()
        assertTrue(messages[0].isFromUser)
    }

    // =============================================
    // addOrUpdateByServerId (캐릭터 메시지) 테스트
    // =============================================

    @Test
    fun `캐릭터 메시지를 추가하면 목록에 포함된다`() = runTest {
        repository.addOrUpdateByServerId(
            ChatMessage.fromConversationEntry(
                id = "msg_1", role = "assistant", source = "text",
                text = "반가워요!", emotion = "happy",
                timestamp = System.currentTimeMillis()
            )
        )

        val messages = repository.messages.first()
        assertEquals(1, messages.size)
        assertEquals("반가워요!", messages[0].text)
        assertEquals("happy", messages[0].emotion)
        assertFalse(messages[0].isFromUser)
    }

    @Test
    fun `캐릭터 메시지의 isFromUser는 false이다`() = runTest {
        repository.addOrUpdateByServerId(
            ChatMessage.fromConversationEntry(
                id = "msg_2", role = "assistant", source = "text",
                text = "응답", emotion = "neutral",
                timestamp = System.currentTimeMillis()
            )
        )

        val messages = repository.messages.first()
        assertFalse(messages[0].isFromUser)
    }

    @Test
    fun `캐릭터 메시지에 emotion이 올바르게 저장된다`() = runTest {
        repository.addOrUpdateByServerId(
            ChatMessage.fromConversationEntry(
                id = "msg_3", role = "assistant", source = "text",
                text = "슬퍼요", emotion = "sad",
                timestamp = System.currentTimeMillis()
            )
        )

        val messages = repository.messages.first()
        assertEquals("sad", messages[0].emotion)
    }

    // =============================================
    // addOrUpdateByServerId (음성 텍스트) 테스트
    // =============================================

    @Test
    fun `음성 텍스트를 user 소스로 추가하면 isFromUser가 true이다`() = runTest {
        repository.addOrUpdateByServerId(
            ChatMessage.fromConversationEntry(
                id = "msg_4", role = "user", source = "voice",
                text = "음성 입력 테스트", emotion = null,
                timestamp = System.currentTimeMillis()
            )
        )

        val messages = repository.messages.first()
        assertEquals(1, messages.size)
        assertEquals("음성 입력 테스트", messages[0].text)
        assertTrue(messages[0].isFromUser)
    }

    @Test
    fun `음성 텍스트를 character 소스로 추가하면 isFromUser가 false이다`() = runTest {
        repository.addOrUpdateByServerId(
            ChatMessage.fromConversationEntry(
                id = "msg_5", role = "assistant", source = "voice",
                text = "캐릭터 음성", emotion = null,
                timestamp = System.currentTimeMillis()
            )
        )

        val messages = repository.messages.first()
        assertEquals(1, messages.size)
        assertFalse(messages[0].isFromUser)
    }

    // =============================================
    // clearMessages 테스트
    // =============================================

    @Test
    fun `clearMessages를 호출하면 모든 메시지가 삭제된다`() = runTest {
        repository.addMessage(ChatMessage.fromUser("메시지1"))
        repository.addOrUpdateByServerId(
            ChatMessage.fromConversationEntry(
                id = "msg_6", role = "assistant", source = "text",
                text = "메시지2", emotion = "neutral",
                timestamp = System.currentTimeMillis()
            )
        )
        repository.addOrUpdateByServerId(
            ChatMessage.fromConversationEntry(
                id = "msg_7", role = "user", source = "voice",
                text = "메시지3", emotion = null,
                timestamp = System.currentTimeMillis()
            )
        )

        assertEquals(3, repository.messages.first().size)

        repository.clearMessages()

        val messages = repository.messages.first()
        assertTrue(messages.isEmpty())
    }

    @Test
    fun `빈 상태에서 clearMessages를 호출해도 오류가 없다`() = runTest {
        repository.clearMessages()

        val messages = repository.messages.first()
        assertTrue(messages.isEmpty())
    }

    // =============================================
    // 복합 시나리오 테스트
    // =============================================

    @Test
    fun `사용자와 캐릭터 메시지를 번갈아 추가할 수 있다`() = runTest {
        repository.addMessage(ChatMessage.fromUser("안녕!"))
        repository.addOrUpdateByServerId(
            ChatMessage.fromConversationEntry(
                id = "msg_8", role = "assistant", source = "text",
                text = "안녕하세요!", emotion = "happy",
                timestamp = System.currentTimeMillis()
            )
        )
        repository.addMessage(ChatMessage.fromUser("오늘 뭐해?"))
        repository.addOrUpdateByServerId(
            ChatMessage.fromConversationEntry(
                id = "msg_9", role = "assistant", source = "text",
                text = "오늘 좋은 날이에요!", emotion = "excited",
                timestamp = System.currentTimeMillis()
            )
        )

        val messages = repository.messages.first()
        assertEquals(4, messages.size)
        assertTrue(messages[0].isFromUser)
        assertFalse(messages[1].isFromUser)
        assertTrue(messages[2].isFromUser)
        assertFalse(messages[3].isFromUser)
    }

    @Test
    fun `clearMessages 후 다시 메시지를 추가할 수 있다`() = runTest {
        repository.addMessage(ChatMessage.fromUser("이전 메시지"))
        repository.clearMessages()
        repository.addMessage(ChatMessage.fromUser("새 메시지"))

        val messages = repository.messages.first()
        assertEquals(1, messages.size)
        assertEquals("새 메시지", messages[0].text)
    }

    @Test
    fun `메시지의 id는 고유하다`() = runTest {
        repository.addMessage(ChatMessage.fromUser("메시지1"))
        repository.addMessage(ChatMessage.fromUser("메시지2"))
        repository.addOrUpdateByServerId(
            ChatMessage.fromConversationEntry(
                id = "msg_10", role = "assistant", source = "text",
                text = "메시지3", emotion = "neutral",
                timestamp = System.currentTimeMillis()
            )
        )

        val messages = repository.messages.first()
        val ids = messages.map { it.id }.toSet()
        assertEquals("모든 ID가 고유해야 한다", 3, ids.size)
    }

    @Test
    fun `메시지의 timestamp는 0보다 크다`() = runTest {
        repository.addMessage(ChatMessage.fromUser("테스트"))

        val messages = repository.messages.first()
        assertTrue(messages[0].timestamp > 0)
    }

    @Test
    fun `messages는 StateFlow이므로 초기값이 존재한다`() {
        // StateFlow.value로 직접 접근 가능
        val messages = repository.messages.value
        assertNotNull(messages)
        assertTrue(messages.isEmpty())
    }

    // =============================================
    // addOrUpdateByServerId 신규 테스트
    // =============================================

    @Test
    fun `addOrUpdateByServerId는 서버 ID가 동일한 메시지를 중복 추가하지 않는다`() = runTest {
        val msg = makeMsg("dup_1", role = "assistant", text = "중복 테스트")
        repository.addOrUpdateByServerId(msg)
        repository.addOrUpdateByServerId(msg)

        val messages = repository.messages.first()
        assertEquals("같은 serverMessageId로 두 번 호출해도 1건만 존재해야 한다", 1, messages.size)
    }

    @Test
    fun `addOrUpdateByServerId는 낙관적 user 메시지의 serverMessageId를 매핑한다`() = runTest {
        // 1) 낙관적 표시: fromUser()로 추가 (serverMessageId == null)
        repository.addMessage(ChatMessage.fromUser("안녕하세요"))

        // 2) 서버 확인: 같은 text, role=user, serverMessageId 부여된 메시지 수신
        val serverConfirm = makeMsg("srv_100", role = "user", text = "안녕하세요", timestamp = 1000L)
        repository.addOrUpdateByServerId(serverConfirm)

        val messages = repository.messages.first()
        // 새 메시지가 추가되지 않고 기존 낙관적 메시지에 serverMessageId가 매핑되어야 한다
        assertEquals("메시지 수는 1이어야 한다 (중복 추가 아님)", 1, messages.size)
        assertEquals("srv_100", messages[0].serverMessageId)
        assertTrue(messages[0].isFromUser)
    }

    @Test
    fun `addOrUpdateByServerId는 새 메시지를 추가한다`() = runTest {
        val msg1 = makeMsg("new_1", role = "assistant", text = "첫 번째")
        val msg2 = makeMsg("new_2", role = "assistant", text = "두 번째")
        repository.addOrUpdateByServerId(msg1)
        repository.addOrUpdateByServerId(msg2)

        val messages = repository.messages.first()
        assertEquals(2, messages.size)
        assertEquals("new_1", messages[0].serverMessageId)
        assertEquals("new_2", messages[1].serverMessageId)
    }

    // =============================================
    // syncFromHistory 테스트
    // =============================================

    @Test
    fun `syncFromHistory는 기존 메시지와 중복 없이 병합한다`() = runTest {
        // 기존: msg_1, msg_2
        repository.addOrUpdateByServerId(makeMsg("msg_1", text = "하나", timestamp = 1000L))
        repository.addOrUpdateByServerId(makeMsg("msg_2", text = "둘", timestamp = 2000L))

        // 히스토리: msg_2 (중복), msg_3 (신규)
        val history = listOf(
            makeMsg("msg_2", text = "둘", timestamp = 2000L),
            makeMsg("msg_3", text = "셋", timestamp = 3000L)
        )
        repository.syncFromHistory(history)

        val messages = repository.messages.first()
        assertEquals("msg_1, msg_2, msg_3 총 3건이어야 한다", 3, messages.size)
        val serverIds = messages.map { it.serverMessageId }
        assertTrue(serverIds.contains("msg_1"))
        assertTrue(serverIds.contains("msg_2"))
        assertTrue(serverIds.contains("msg_3"))
    }

    @Test
    fun `syncFromHistory는 시간순으로 정렬한다`() = runTest {
        // 기존: 타임스탬프 3000
        repository.addOrUpdateByServerId(makeMsg("msg_late", text = "늦은 메시지", timestamp = 3000L))

        // 히스토리: 타임스탬프 1000, 2000 (역순 입력)
        val history = listOf(
            makeMsg("msg_mid", text = "중간 메시지", timestamp = 2000L),
            makeMsg("msg_early", text = "이른 메시지", timestamp = 1000L)
        )
        repository.syncFromHistory(history)

        val messages = repository.messages.first()
        assertEquals(3, messages.size)
        assertEquals("이른 메시지", messages[0].text)
        assertEquals("중간 메시지", messages[1].text)
        assertEquals("늦은 메시지", messages[2].text)
    }

    @Test
    fun `syncFromHistory는 빈 히스토리를 무시한다`() = runTest {
        repository.addOrUpdateByServerId(makeMsg("existing_1", text = "기존 메시지", timestamp = 1000L))

        repository.syncFromHistory(emptyList())

        val messages = repository.messages.first()
        assertEquals("기존 메시지가 그대로 유지되어야 한다", 1, messages.size)
        assertEquals("existing_1", messages[0].serverMessageId)
    }

    // =============================================
    // prependHistory 테스트
    // =============================================

    @Test
    fun `prependHistory는 이전 메시지를 앞에 추가한다`() = runTest {
        // 기존: msg_3
        repository.addOrUpdateByServerId(makeMsg("msg_3", text = "셋", timestamp = 3000L))

        // prepend: msg_1, msg_2
        val older = listOf(
            makeMsg("msg_1", text = "하나", timestamp = 1000L),
            makeMsg("msg_2", text = "둘", timestamp = 2000L)
        )
        repository.prependHistory(older)

        val messages = repository.messages.first()
        assertEquals(3, messages.size)
        assertEquals("msg_1", messages[0].serverMessageId)
        assertEquals("msg_2", messages[1].serverMessageId)
        assertEquals("msg_3", messages[2].serverMessageId)
    }

    @Test
    fun `prependHistory는 중복 제거 후 추가한다`() = runTest {
        // 기존: msg_2, msg_3
        repository.addOrUpdateByServerId(makeMsg("msg_2", text = "둘", timestamp = 2000L))
        repository.addOrUpdateByServerId(makeMsg("msg_3", text = "셋", timestamp = 3000L))

        // prepend: msg_1 (신규), msg_2 (중복)
        val older = listOf(
            makeMsg("msg_1", text = "하나", timestamp = 1000L),
            makeMsg("msg_2", text = "둘", timestamp = 2000L)
        )
        repository.prependHistory(older)

        val messages = repository.messages.first()
        assertEquals("중복 제거 후 3건이어야 한다", 3, messages.size)
        assertEquals("msg_1", messages[0].serverMessageId)
        assertEquals("msg_2", messages[1].serverMessageId)
        assertEquals("msg_3", messages[2].serverMessageId)
    }

    // =============================================
    // 테스트 헬퍼
    // =============================================

    private fun makeMsg(
        id: String,
        role: String = "assistant",
        source: String = "text",
        text: String = "test",
        emotion: String? = "neutral",
        timestamp: Long = System.currentTimeMillis()
    ) = ChatMessage.fromConversationEntry(id, role, source, text, emotion, timestamp)
}
