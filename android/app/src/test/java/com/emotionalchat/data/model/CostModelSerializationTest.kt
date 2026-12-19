package com.emotionalchat.data.model

import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * 비용 데이터 모델의 kotlinx.serialization 라운드트립 검증.
 *
 * 서버 BT 응답 JSON 페이로드와 1:1 매핑이 정확한지,
 * 그리고 디코딩 후 다시 인코딩했을 때 의미 보존이 되는지 확인한다.
 */
class CostModelSerializationTest {

    private val json = Json {
        ignoreUnknownKeys = true
        encodeDefaults = true
    }

    @Test
    fun `CostSummary - decode from server JSON`() {
        val payload = """
            {
              "today_usd": 0.1234,
              "month_usd": 5.6789,
              "total_usd": 12.3456,
              "daily_30d": [
                {"date": "2026-04-25", "cost_usd": 0.05},
                {"date": "2026-04-26", "cost_usd": 0.1234}
              ],
              "by_service_model": [
                {
                  "service": "llm",
                  "subtotal_usd": 10.0,
                  "models": [
                    {"model": "gpt-4o", "cost_usd": 8.0, "request_count": 12},
                    {"model": "claude-opus", "cost_usd": 2.0, "request_count": 3}
                  ]
                },
                {
                  "service": "tts",
                  "subtotal_usd": 0.5,
                  "models": [
                    {"model": "gemini-tts", "cost_usd": 0.5, "request_count": 7}
                  ]
                }
              ]
            }
        """.trimIndent()

        val summary = json.decodeFromString(CostSummary.serializer(), payload)

        assertEquals(0.1234, summary.todayUsd, 1e-9)
        assertEquals(5.6789, summary.monthUsd, 1e-9)
        assertEquals(12.3456, summary.totalUsd, 1e-9)
        assertEquals(2, summary.daily30d.size)
        assertEquals("2026-04-25", summary.daily30d[0].date)
        assertEquals(0.05, summary.daily30d[0].costUsd, 1e-9)
        assertEquals(2, summary.byServiceModel.size)
        assertEquals("llm", summary.byServiceModel[0].service)
        assertEquals(10.0, summary.byServiceModel[0].subtotalUsd, 1e-9)
        assertEquals(2, summary.byServiceModel[0].models.size)
        assertEquals("gpt-4o", summary.byServiceModel[0].models[0].model)
        assertEquals(8.0, summary.byServiceModel[0].models[0].costUsd, 1e-9)
        assertEquals(12, summary.byServiceModel[0].models[0].requestCount)
    }

    @Test
    fun `CostSummary - roundtrip preserves data`() {
        val original = CostSummary(
            todayUsd = 1.23,
            monthUsd = 4.56,
            totalUsd = 7.89,
            daily30d = listOf(
                DailyCost(date = "2026-04-26", costUsd = 1.23)
            ),
            byServiceModel = listOf(
                CostServiceTotal(
                    service = "llm",
                    subtotalUsd = 5.0,
                    models = listOf(
                        CostModelTotal(model = "gpt-4o", costUsd = 5.0, requestCount = 10)
                    )
                )
            )
        )

        val encoded = json.encodeToString(CostSummary.serializer(), original)
        val decoded = json.decodeFromString(CostSummary.serializer(), encoded)

        assertEquals(original, decoded)
        // snake_case 필드명 사용 확인
        assertTrue(encoded.contains("\"today_usd\""))
        assertTrue(encoded.contains("\"month_usd\""))
        assertTrue(encoded.contains("\"total_usd\""))
        assertTrue(encoded.contains("\"daily_30d\""))
        assertTrue(encoded.contains("\"by_service_model\""))
        assertTrue(encoded.contains("\"cost_usd\""))
        assertTrue(encoded.contains("\"subtotal_usd\""))
        assertTrue(encoded.contains("\"request_count\""))
    }

    @Test
    fun `CostRecord - decode LLM record with tokens`() {
        val payload = """
            {
              "id": 42,
              "timestamp": "2026-04-26T12:34:56Z",
              "service": "llm",
              "model": "gpt-4o",
              "input_tokens": 1500,
              "output_tokens": 350,
              "cost_usd": 0.0234
            }
        """.trimIndent()

        val record = json.decodeFromString(CostRecord.serializer(), payload)

        assertEquals(42L, record.id)
        assertEquals("2026-04-26T12:34:56Z", record.timestamp)
        assertEquals("llm", record.service)
        assertEquals("gpt-4o", record.model)
        assertEquals(1500, record.inputTokens)
        assertEquals(350, record.outputTokens)
        assertNull(record.durationSec)
        assertEquals(0.0234, record.costUsd!!, 1e-9)
        assertFalse(record.costUnknown)
    }

    @Test
    fun `CostRecord - decode STT record with duration`() {
        val payload = """
            {
              "id": 7,
              "timestamp": "2026-04-26T01:02:03Z",
              "service": "stt",
              "model": "whisper-1",
              "duration_sec": 12.5,
              "cost_usd": 0.00125
            }
        """.trimIndent()

        val record = json.decodeFromString(CostRecord.serializer(), payload)

        assertEquals("stt", record.service)
        assertEquals(12.5, record.durationSec!!, 1e-9)
        assertNull(record.inputTokens)
        assertNull(record.outputTokens)
        assertEquals(0.00125, record.costUsd!!, 1e-12)
    }

    @Test
    fun `CostRecord - decode unknown cost record`() {
        val payload = """
            {
              "id": 99,
              "timestamp": "2026-04-26T05:00:00Z",
              "service": "embedding",
              "model": "mystery-model",
              "input_tokens": 500,
              "cost_unknown": true
            }
        """.trimIndent()

        val record = json.decodeFromString(CostRecord.serializer(), payload)

        assertEquals(true, record.costUnknown)
        assertNull(record.costUsd)
    }

    @Test
    fun `CostHistoryPage - decode and roundtrip`() {
        val payload = """
            {
              "page": 2,
              "page_size": 50,
              "total_count": 130,
              "total_pages": 3,
              "records": [
                {
                  "id": 100,
                  "timestamp": "2026-04-26T00:00:00Z",
                  "service": "tts",
                  "model": "gemini-tts",
                  "duration_sec": 3.4,
                  "cost_usd": 0.001
                }
              ]
            }
        """.trimIndent()

        val page = json.decodeFromString(CostHistoryPage.serializer(), payload)
        assertEquals(2, page.page)
        assertEquals(50, page.pageSize)
        assertEquals(130, page.totalCount)
        assertEquals(3, page.totalPages)
        assertEquals(1, page.records.size)

        val reEncoded = json.encodeToString(CostHistoryPage.serializer(), page)
        val decodedAgain = json.decodeFromString(CostHistoryPage.serializer(), reEncoded)
        assertEquals(page, decodedAgain)
        assertTrue(reEncoded.contains("\"page_size\""))
        assertTrue(reEncoded.contains("\"total_count\""))
        assertTrue(reEncoded.contains("\"total_pages\""))
    }

    @Test
    fun `CostServiceTotal - roundtrip`() {
        val original = CostServiceTotal(
            service = "embedding",
            subtotalUsd = 0.42,
            models = listOf(
                CostModelTotal(model = "text-embedding-3-small", costUsd = 0.42, requestCount = 100)
            )
        )

        val encoded = json.encodeToString(CostServiceTotal.serializer(), original)
        val decoded = json.decodeFromString(CostServiceTotal.serializer(), encoded)
        assertEquals(original, decoded)
    }
}
