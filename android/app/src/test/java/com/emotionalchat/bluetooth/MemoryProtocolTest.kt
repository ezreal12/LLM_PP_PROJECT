package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.OutgoingMessage
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

/**
 * 메모리 관리 관련 메시지 타입의 직렬화/역직렬화 테스트.
 * 메모리 CRUD, 통계, 프로필, 대화 초기화 프로토콜 계약 준수 여부를 검증한다.
 */
class MemoryProtocolTest {

    private lateinit var protocol: MessageProtocol

    @Before
    fun setUp() {
        protocol = MessageProtocol()
    }

    // =============================================
    // serialize() — OutgoingMessage 테스트
    // =============================================

    @Test
    fun `serialize_MemoryListRequest_withCategory`() {
        val message = OutgoingMessage.MemoryListRequest(category = "fact", limit = 20)
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"type\":\"memory_list_request\""))
        assertTrue(json.contains("\"category\":\"fact\""))
        assertTrue(json.contains("\"limit\":20"))
        assertFalse("줄바꿈이 없어야 한다", json.contains("\n"))
    }

    @Test
    fun `serialize_MemoryListRequest_noCategory`() {
        val message = OutgoingMessage.MemoryListRequest(category = null, limit = 50)
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"type\":\"memory_list_request\""))
        assertFalse("category가 null이면 JSON에 포함되지 않아야 한다", json.contains("\"category\""))
        assertTrue(json.contains("\"limit\":50"))
        assertFalse(json.contains("\n"))
    }

    @Test
    fun `serialize_MemoryDeleteRequest`() {
        val message = OutgoingMessage.MemoryDeleteRequest(memoryId = 42)
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"type\":\"memory_delete_request\""))
        assertTrue(json.contains("\"memory_id\":42"))
        assertFalse(json.contains("\n"))
    }

    @Test
    fun `serialize_MemoryClearRequest`() {
        val message = OutgoingMessage.MemoryClearRequest
        val json = protocol.serialize(message)

        assertEquals("""{"type":"memory_clear_request"}""", json)
        assertFalse(json.contains("\n"))
    }

    @Test
    fun `serialize_MemoryStatsRequest`() {
        val message = OutgoingMessage.MemoryStatsRequest
        val json = protocol.serialize(message)

        assertEquals("""{"type":"memory_stats_request"}""", json)
        assertFalse(json.contains("\n"))
    }

    @Test
    fun `serialize_ConversationClearRequest`() {
        val message = OutgoingMessage.ConversationClearRequest
        val json = protocol.serialize(message)

        assertEquals("""{"type":"conversation_clear_request"}""", json)
        assertFalse(json.contains("\n"))
    }

    @Test
    fun `serialize_ProfileFactDeleteRequest`() {
        val message = OutgoingMessage.ProfileFactDeleteRequest(fact = "강아지 초코", category = "fact")
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"type\":\"profile_fact_delete_request\""))
        assertTrue(json.contains("\"fact\":\"강아지 초코\""))
        assertTrue(json.contains("\"category\":\"fact\""))
        assertFalse(json.contains("\n"))
    }

    // =============================================
    // deserialize() — memory_list_result 테스트
    // =============================================

    @Test
    fun `deserialize_memoryListResult_withMemories`() {
        val json = """
            {
              "type": "memory_list_result",
              "memories": [
                {
                  "id": 1,
                  "category": "fact",
                  "content": "사용자는 강아지 초코를 키운다",
                  "importance": 0.8,
                  "created_at": "2025-01-15T10:30:00",
                  "last_accessed": "2025-01-20T14:00:00",
                  "access_count": 5
                },
                {
                  "id": 2,
                  "category": "event",
                  "content": "어제 공원에서 산책했다",
                  "importance": 0.5,
                  "created_at": "2025-01-19T18:00:00",
                  "last_accessed": null,
                  "access_count": 0
                }
              ],
              "total": 10,
              "has_more": true
            }
        """.trimIndent()

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.MemoryListResult)
        val listResult = result as IncomingMessage.MemoryListResult
        assertEquals(2, listResult.memories.size)
        assertEquals(10, listResult.total)
        assertTrue(listResult.hasMore)

        val first = listResult.memories[0]
        assertEquals(1, first.id)
        assertEquals("fact", first.category)
        assertEquals("사용자는 강아지 초코를 키운다", first.content)
        assertEquals(0.8, first.importance, 0.001)
        assertEquals("2025-01-15T10:30:00", first.createdAt)
        assertEquals("2025-01-20T14:00:00", first.lastAccessed)
        assertEquals(5, first.accessCount)

        val second = listResult.memories[1]
        assertEquals(2, second.id)
        assertEquals("event", second.category)
        assertEquals("어제 공원에서 산책했다", second.content)
        assertEquals(0.5, second.importance, 0.001)
        assertNull(second.lastAccessed)
        assertEquals(0, second.accessCount)
    }

    @Test
    fun `deserialize_memoryListResult_empty`() {
        val json = """{"type":"memory_list_result","memories":[],"total":0,"has_more":false}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.MemoryListResult)
        val listResult = result as IncomingMessage.MemoryListResult
        assertTrue(listResult.memories.isEmpty())
        assertEquals(0, listResult.total)
        assertFalse(listResult.hasMore)
    }

    // =============================================
    // deserialize() — memory_delete_ack 테스트
    // =============================================

    @Test
    fun `deserialize_memoryDeleteAck_success`() {
        val json = """{"type":"memory_delete_ack","memory_id":42,"success":true,"message":"삭제 완료"}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.MemoryDeleteAck)
        val ack = result as IncomingMessage.MemoryDeleteAck
        assertEquals(42, ack.memoryId)
        assertTrue(ack.success)
        assertEquals("삭제 완료", ack.message)
    }

    @Test
    fun `deserialize_memoryDeleteAck_failure`() {
        val json = """{"type":"memory_delete_ack","memory_id":99,"success":false,"message":"해당 메모리를 찾을 수 없습니다"}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.MemoryDeleteAck)
        val ack = result as IncomingMessage.MemoryDeleteAck
        assertEquals(99, ack.memoryId)
        assertFalse(ack.success)
        assertEquals("해당 메모리를 찾을 수 없습니다", ack.message)
    }

    // =============================================
    // deserialize() — memory_clear_ack 테스트
    // =============================================

    @Test
    fun `deserialize_memoryClearAck`() {
        val json = """{"type":"memory_clear_ack","success":true,"deleted_count":15}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.MemoryClearAck)
        val ack = result as IncomingMessage.MemoryClearAck
        assertTrue(ack.success)
        assertEquals(15, ack.deletedCount)
    }

    // =============================================
    // deserialize() — memory_stats_result 테스트
    // =============================================

    @Test
    fun `deserialize_memoryStatsResult`() {
        val json = """
            {
              "type": "memory_stats_result",
              "total": 25,
              "by_category": {
                "fact": 10,
                "event": 15
              },
              "avg_importance": 0.65
            }
        """.trimIndent()

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.MemoryStatsResult)
        val stats = result as IncomingMessage.MemoryStatsResult
        assertEquals(25, stats.total)
        assertEquals(2, stats.byCategory.size)
        assertEquals(10, stats.byCategory["fact"])
        assertEquals(15, stats.byCategory["event"])
        assertEquals(0.65, stats.avgImportance, 0.001)
    }

    @Test
    fun `deserialize_memoryStatsResult_emptyCategories`() {
        val json = """{"type":"memory_stats_result","total":0,"by_category":{},"avg_importance":0.0}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.MemoryStatsResult)
        val stats = result as IncomingMessage.MemoryStatsResult
        assertEquals(0, stats.total)
        assertTrue(stats.byCategory.isEmpty())
        assertEquals(0.0, stats.avgImportance, 0.001)
    }

    // =============================================
    // deserialize() — conversation_clear_ack 테스트
    // =============================================

    @Test
    fun `deserialize_conversationClearAck`() {
        val json = """{"type":"conversation_clear_ack","success":true,"deleted_count":42}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.ConversationClearAck)
        val ack = result as IncomingMessage.ConversationClearAck
        assertTrue(ack.success)
        assertEquals(42, ack.deletedCount)
    }

    // =============================================
    // deserialize() — profile_result 테스트
    // =============================================

    @Test
    fun `deserialize_profileResult`() {
        val json = """
            {
              "type": "profile_result",
              "profile": {
                "nickname": "홍길동",
                "identity_facts": ["대학생", "서울 거주"],
                "preference_facts": ["커피를 좋아함", "고양이 선호"],
                "preferences": {"theme": "dark", "language": "ko"},
                "last_interaction": "2025-01-20T14:30:00"
              }
            }
        """.trimIndent()

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.ProfileResult)
        val profileResult = result as IncomingMessage.ProfileResult
        val profile = profileResult.profile
        assertEquals("홍길동", profile.nickname)
        assertEquals(2, profile.identityFacts.size)
        assertEquals("대학생", profile.identityFacts[0])
        assertEquals("서울 거주", profile.identityFacts[1])
        assertEquals(2, profile.preferenceFacts.size)
        assertEquals("커피를 좋아함", profile.preferenceFacts[0])
        assertEquals("고양이 선호", profile.preferenceFacts[1])
        assertEquals(2, profile.preferences.size)
        assertEquals("dark", profile.preferences["theme"])
        assertEquals("ko", profile.preferences["language"])
        assertEquals("2025-01-20T14:30:00", profile.lastInteraction)
    }

    @Test
    fun `deserialize_profileResult_empty`() {
        val json = """{"type":"profile_result","profile":{}}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.ProfileResult)
        val profileResult = result as IncomingMessage.ProfileResult
        val profile = profileResult.profile
        assertEquals("", profile.nickname)
        assertTrue(profile.identityFacts.isEmpty())
        assertTrue(profile.preferenceFacts.isEmpty())
        assertTrue(profile.preferences.isEmpty())
        assertNull(profile.lastInteraction)
    }

    // =============================================
    // deserialize() — profile_fact_delete_ack 테스트
    // =============================================

    @Test
    fun `deserialize_profileFactDeleteAck_success`() {
        val json = """{"type":"profile_fact_delete_ack","fact":"강아지 초코","success":true,"message":"삭제 완료"}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.ProfileFactDeleteAck)
        val ack = result as IncomingMessage.ProfileFactDeleteAck
        assertEquals("강아지 초코", ack.fact)
        assertTrue(ack.success)
        assertEquals("삭제 완료", ack.message)
    }

    @Test
    fun `deserialize_profileFactDeleteAck_failure`() {
        val json = """{"type":"profile_fact_delete_ack","fact":"없는 사실","success":false,"message":"해당 사실을 찾을 수 없습니다"}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.ProfileFactDeleteAck)
        val ack = result as IncomingMessage.ProfileFactDeleteAck
        assertEquals("없는 사실", ack.fact)
        assertFalse(ack.success)
        assertEquals("해당 사실을 찾을 수 없습니다", ack.message)
    }

    // =============================================
    // serialize() — ProfileRequest 테스트
    // =============================================

    @Test
    fun `serialize_ProfileRequest`() {
        val message = OutgoingMessage.ProfileRequest
        val json = protocol.serialize(message)

        assertEquals("""{"type":"profile_request"}""", json)
        assertFalse(json.contains("\n"))
    }

    // =============================================
    // 통합 테스트 — 기존 타입과 공존 확인
    // =============================================

    @Test
    fun `existingTypes_stillWork_afterMemoryAddition`() {
        val json = """{"type":"chat","text":"안녕하세요"}"""
        val result = protocol.serialize(OutgoingMessage.Chat(text = "안녕하세요"))

        assertTrue(result.contains("\"type\":\"chat\""))
        assertTrue(result.contains("\"text\":\"안녕하세요\""))

        // 기존 ping 역직렬화도 정상 동작하는지 확인
        val pingResult = protocol.deserialize("""{"type":"ping"}""")
        assertTrue(pingResult is IncomingMessage.Ping)

        // 메모리 타입이 Unknown으로 분류되지 않는지 확인
        val memoryTypes = listOf(
            """{"type":"memory_list_result","memories":[],"total":0,"has_more":false}""",
            """{"type":"memory_delete_ack","memory_id":1,"success":true,"message":""}""",
            """{"type":"memory_clear_ack","success":true,"deleted_count":0}""",
            """{"type":"memory_stats_result","total":0,"by_category":{},"avg_importance":0.0}""",
            """{"type":"conversation_clear_ack","success":true,"deleted_count":0}""",
            """{"type":"profile_result","profile":{}}""",
            """{"type":"profile_fact_delete_ack","fact":"","success":true,"message":""}"""
        )

        memoryTypes.forEach { memJson ->
            val memResult = protocol.deserialize(memJson)
            assertFalse(
                "메모리 타입이 Unknown으로 분류됨: $memJson",
                memResult is IncomingMessage.Unknown
            )
        }
    }
}
