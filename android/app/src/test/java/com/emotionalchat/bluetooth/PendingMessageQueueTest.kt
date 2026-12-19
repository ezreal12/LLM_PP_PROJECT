package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.OutgoingMessage
import org.junit.Assert.*
import org.junit.Test

/**
 * PendingMessageQueue 테스트.
 *
 * 다음 시나리오를 검증한다:
 * - 메시지 추가 및 드레인
 * - 최대 크기 초과 시 드롭
 * - FIFO 순서 유지
 * - 빈 큐 처리
 * - 크기 및 상태 확인
 */
class PendingMessageQueueTest {

    @Test
    fun `메시지_추가_및_드레인`() {
        val queue = PendingMessageQueue()

        // 메시지 2개 추가
        queue.add(OutgoingMessage.Chat(text = "메시지 1"))
        queue.add(OutgoingMessage.Chat(text = "메시지 2"))

        // 크기 확인
        assertEquals(2, queue.size())

        // 드레인
        val drained = queue.drainAll()

        // 개수 확인
        assertEquals(2, drained.size)

        // FIFO 순서 확인
        assertTrue(drained[0] is OutgoingMessage.Chat)
        assertTrue(drained[1] is OutgoingMessage.Chat)
        assertEquals("메시지 1", (drained[0] as OutgoingMessage.Chat).text)
        assertEquals("메시지 2", (drained[1] as OutgoingMessage.Chat).text)

        // 드레인 후 큐가 비어있는지 확인
        assertEquals(0, queue.size())
    }

    @Test
    fun `메시지_큐_최대_크기_초과_시_드롭`() {
        val queue = PendingMessageQueue()

        // 100개 메시지 추가 (최대 크기)
        repeat(100) {
            val result = queue.add(OutgoingMessage.Chat(text = "메시지 $it"))
            assertTrue("메시지 $it 추가 실패", result)
        }

        // 101번째 메시지 추가 시도
        val result = queue.add(OutgoingMessage.Chat(text = "메시지 100"))
        assertFalse("메시지 100이 추가되어야 하지 않음", result)

        // 여전히 100개여야 함
        assertEquals(100, queue.size())
    }

    @Test
    fun `FIFO_순서_유지_여러_메시지`() {
        val queue = PendingMessageQueue()

        // 여러 타입의 메시지 추가
        queue.add(OutgoingMessage.Chat(text = "채팅 1"))
        queue.add(OutgoingMessage.Setting(key = "key1", value = "value1"))
        queue.add(OutgoingMessage.Chat(text = "채팅 2"))
        queue.add(OutgoingMessage.MicControl(enabled = true))

        assertEquals(4, queue.size())

        // 드레인
        val drained = queue.drainAll()

        // 순서 확인
        assertEquals(4, drained.size)
        assertTrue(drained[0] is OutgoingMessage.Chat)
        assertEquals("채팅 1", (drained[0] as OutgoingMessage.Chat).text)
        assertTrue(drained[1] is OutgoingMessage.Setting)
        assertEquals("key1", (drained[1] as OutgoingMessage.Setting).key)
        assertTrue(drained[2] is OutgoingMessage.Chat)
        assertEquals("채팅 2", (drained[2] as OutgoingMessage.Chat).text)
        assertTrue(drained[3] is OutgoingMessage.MicControl)
        assertTrue((drained[3] as OutgoingMessage.MicControl).enabled)
    }

    @Test
    fun `빈_큐_드레인`() {
        val queue = PendingMessageQueue()

        // 빈 큐 드레인
        val drained = queue.drainAll()

        // 빈 리스트 반환
        assertTrue(drained.isEmpty())
        assertEquals(0, drained.size)
    }

    @Test
    fun `큐_크기_확인`() {
        val queue = PendingMessageQueue()

        assertEquals(0, queue.size())

        queue.add(OutgoingMessage.Chat(text = "메시지 1"))
        assertEquals(1, queue.size())

        queue.add(OutgoingMessage.Chat(text = "메시지 2"))
        assertEquals(2, queue.size())

        queue.drainAll()
        assertEquals(0, queue.size())
    }

    @Test
    fun `isEmpty_메서드`() {
        val queue = PendingMessageQueue()

        assertTrue(queue.isEmpty())

        queue.add(OutgoingMessage.Chat(text = "메시지"))
        assertFalse(queue.isEmpty())

        queue.drainAll()
        assertTrue(queue.isEmpty())
    }

    @Test
    fun `peek_메서드_데이터_제거_없음`() {
        val queue = PendingMessageQueue()

        // 빈 큐 peek
        assertNull(queue.peek())

        // 메시지 추가
        queue.add(OutgoingMessage.Chat(text = "메시지 1"))
        queue.add(OutgoingMessage.Chat(text = "메시지 2"))

        // peek - 데이터 제거 없음
        val peeked = queue.peek()
        assertNotNull(peeked)
        assertEquals("메시지 1", (peeked as OutgoingMessage.Chat).text)

        // 크기 확인 - 여전히 2개
        assertEquals(2, queue.size())

        // 다시 peek - 같은 데이터
        val peeked2 = queue.peek()
        assertNotNull(peeked2)
        assertEquals("메시지 1", (peeked2 as OutgoingMessage.Chat).text)
    }

    @Test
    fun `clear_메서드`() {
        val queue = PendingMessageQueue()

        queue.add(OutgoingMessage.Chat(text = "메시지 1"))
        queue.add(OutgoingMessage.Chat(text = "메시지 2"))
        queue.add(OutgoingMessage.Chat(text = "메시지 3"))

        assertEquals(3, queue.size())

        queue.clear()

        assertEquals(0, queue.size())
        assertTrue(queue.isEmpty())
    }

    @Test
    fun `여러_타입_메시지_드레인`() {
        val queue = PendingMessageQueue()

        // 다양한 타입 추가
        queue.add(OutgoingMessage.Chat(text = "테스트 채팅"))
        queue.add(OutgoingMessage.Setting(key = "theme", value = "dark"))
        queue.add(OutgoingMessage.MicControl(enabled = false))
        queue.add(OutgoingMessage.WifiConfig(ssid = "MyWifi", password = "password123"))

        // 드레인
        val drained = queue.drainAll()

        assertEquals(4, drained.size)

        // 각 타입 확인
        val chat = drained[0] as OutgoingMessage.Chat
        assertEquals("테스트 채팅", chat.text)

        val setting = drained[1] as OutgoingMessage.Setting
        assertEquals("theme", setting.key)
        assertEquals("dark", setting.value)

        val mic = drained[2] as OutgoingMessage.MicControl
        assertFalse(mic.enabled)

        val wifi = drained[3] as OutgoingMessage.WifiConfig
        assertEquals("MyWifi", wifi.ssid)
        assertEquals("password123", wifi.password)
    }
}
