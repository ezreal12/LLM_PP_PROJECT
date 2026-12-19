package com.emotionalchat.data.remote

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test

/**
 * CostMessageParser 단위 테스트.
 *
 * 검증 범위:
 *   - parseCostSummaryResponse / parseCostHistoryResponse / parseCostClearAck
 *   - cost_unknown=true / null 필드 / 빈 배열 등 엣지 케이스
 *   - 잘못된 type → IllegalArgumentException
 *   - buildCostSummaryRequest / buildCostHistoryRequest / buildCostClearRequest
 */
class CostMessageParserTest {

    private lateinit var parser: CostMessageParser

    @Before
    fun setUp() {
        parser = CostMessageParser()
    }

    // =========================================================
    // parseCostSummaryResponse
    // =========================================================

    @Test
    fun `parseCostSummaryResponse — 정상 케이스`() {
        val json = """
            {
              "type": "cost_summary_response",
              "today_usd": 0.0234, "month_usd": 0.4521, "total_usd": 1.8732,
              "daily_30d": [{"date": "2026-04-26", "cost_usd": 0.0234}],
              "by_service_model": [
                {"service": "llm",
                 "models": [{"model": "google/gemini-2.5-flash-lite", "cost_usd": 1.4521, "request_count": 234}],
                 "subtotal_usd": 1.4521}
              ]
            }
        """.trimIndent()

        val summary = parser.parseCostSummaryResponse(json)

        assertEquals(0.0234, summary.todayUsd, 0.0)
        assertEquals(0.4521, summary.monthUsd, 0.0)
        assertEquals(1.8732, summary.totalUsd, 0.0)
        assertEquals(1, summary.daily30d.size)
        assertEquals("2026-04-26", summary.daily30d[0].date)
        assertEquals(0.0234, summary.daily30d[0].costUsd, 0.0)
        assertEquals(1, summary.byServiceModel.size)
        assertEquals("llm", summary.byServiceModel[0].service)
        assertEquals(1.4521, summary.byServiceModel[0].subtotalUsd, 0.0)
        assertEquals(1, summary.byServiceModel[0].models.size)
        assertEquals("google/gemini-2.5-flash-lite", summary.byServiceModel[0].models[0].model)
        assertEquals(234, summary.byServiceModel[0].models[0].requestCount)
    }

    @Test
    fun `parseCostSummaryResponse — 빈 daily_30d 빈 by_service_model`() {
        val json = """
            {
              "type": "cost_summary_response",
              "today_usd": 0.0, "month_usd": 0.0, "total_usd": 0.0,
              "daily_30d": [],
              "by_service_model": []
            }
        """.trimIndent()

        val summary = parser.parseCostSummaryResponse(json)

        assertEquals(0.0, summary.todayUsd, 0.0)
        assertTrue("daily_30d 빈 배열", summary.daily30d.isEmpty())
        assertTrue("by_service_model 빈 배열", summary.byServiceModel.isEmpty())
    }

    @Test
    fun `parseCostSummaryResponse — 잘못된 type 예외 발생`() {
        val json = """
            {"type": "wrong_type", "today_usd": 0.0, "month_usd": 0.0,
             "total_usd": 0.0, "daily_30d": [], "by_service_model": []}
        """.trimIndent()

        try {
            parser.parseCostSummaryResponse(json)
            fail("IllegalArgumentException이 발생해야 합니다")
        } catch (e: IllegalArgumentException) {
            assertTrue(
                "오류 메시지에 expected/actual 정보가 포함되어야 함",
                e.message?.contains("cost_summary_response") == true
            )
        }
    }

    @Test
    fun `parseCostSummaryResponse — type 필드 누락 예외 발생`() {
        val json = """
            {"today_usd": 0.0, "month_usd": 0.0, "total_usd": 0.0,
             "daily_30d": [], "by_service_model": []}
        """.trimIndent()

        try {
            parser.parseCostSummaryResponse(json)
            fail("IllegalArgumentException이 발생해야 합니다")
        } catch (e: IllegalArgumentException) {
            // OK
            assertNotNull(e.message)
        }
    }

    // =========================================================
    // parseCostHistoryResponse
    // =========================================================

    @Test
    fun `parseCostHistoryResponse — 정상 케이스`() {
        val json = """
            {
              "type": "cost_history_response",
              "page": 1, "page_size": 50, "total_count": 1, "total_pages": 1,
              "records": [
                {"id": 1, "timestamp": "2026-04-26T12:34:56Z", "service": "llm",
                 "model": "x", "input_tokens": 230, "output_tokens": 45,
                 "duration_sec": null, "cost_usd": 0.0012, "cost_unknown": false}
              ]
            }
        """.trimIndent()

        val pageResp = parser.parseCostHistoryResponse(json)

        assertEquals(1, pageResp.page)
        assertEquals(50, pageResp.pageSize)
        assertEquals(1, pageResp.totalCount)
        assertEquals(1, pageResp.totalPages)
        assertEquals(1, pageResp.records.size)

        val rec = pageResp.records[0]
        assertEquals(1L, rec.id)
        assertEquals("2026-04-26T12:34:56Z", rec.timestamp)
        assertEquals("llm", rec.service)
        assertEquals("x", rec.model)
        assertEquals(230, rec.inputTokens)
        assertEquals(45, rec.outputTokens)
        assertNull("duration_sec=null", rec.durationSec)
        assertEquals(0.0012, rec.costUsd!!, 0.0)
        assertFalse(rec.costUnknown)
    }

    @Test
    fun `parseCostHistoryResponse — cost_unknown=true 인 record`() {
        val json = """
            {
              "type": "cost_history_response",
              "page": 1, "page_size": 50, "total_count": 1, "total_pages": 1,
              "records": [
                {"id": 99, "timestamp": "2026-04-26T00:00:00Z", "service": "embedding",
                 "model": "unknown-model", "input_tokens": 100, "output_tokens": null,
                 "duration_sec": null, "cost_usd": null, "cost_unknown": true}
              ]
            }
        """.trimIndent()

        val pageResp = parser.parseCostHistoryResponse(json)
        val rec = pageResp.records[0]

        assertTrue("costUnknown=true", rec.costUnknown)
        assertNull("costUsd null", rec.costUsd)
        assertNull("outputTokens null", rec.outputTokens)
        assertNull("durationSec null", rec.durationSec)
        assertEquals(100, rec.inputTokens)
    }

    @Test
    fun `parseCostHistoryResponse — input_tokens null 케이스 (TTS)`() {
        val json = """
            {
              "type": "cost_history_response",
              "page": 1, "page_size": 50, "total_count": 1, "total_pages": 1,
              "records": [
                {"id": 7, "timestamp": "2026-04-26T01:23:45Z", "service": "tts",
                 "model": "tts-1", "input_tokens": null, "output_tokens": null,
                 "duration_sec": 3.5, "cost_usd": 0.0001, "cost_unknown": false}
              ]
            }
        """.trimIndent()

        val pageResp = parser.parseCostHistoryResponse(json)
        val rec = pageResp.records[0]

        assertNull("input_tokens null", rec.inputTokens)
        assertNull("output_tokens null", rec.outputTokens)
        assertEquals(3.5, rec.durationSec!!, 0.0)
    }

    @Test
    fun `parseCostHistoryResponse — 빈 records 배열`() {
        val json = """
            {
              "type": "cost_history_response",
              "page": 1, "page_size": 50, "total_count": 0, "total_pages": 0,
              "records": []
            }
        """.trimIndent()

        val pageResp = parser.parseCostHistoryResponse(json)
        assertTrue(pageResp.records.isEmpty())
        assertEquals(0, pageResp.totalCount)
    }

    @Test
    fun `parseCostHistoryResponse — 잘못된 type 예외 발생`() {
        val json = """
            {"type": "cost_summary_response",
             "page": 1, "page_size": 50, "total_count": 0, "total_pages": 0, "records": []}
        """.trimIndent()

        try {
            parser.parseCostHistoryResponse(json)
            fail("IllegalArgumentException이 발생해야 합니다")
        } catch (e: IllegalArgumentException) {
            assertTrue(
                e.message?.contains("cost_history_response") == true
            )
        }
    }

    // =========================================================
    // parseCostClearAck
    // =========================================================

    @Test
    fun `parseCostClearAck — 정상 케이스`() {
        val json = """{"type": "cost_clear_ack", "success": true, "deleted_count": 423}"""

        val ack = parser.parseCostClearAck(json)

        assertTrue(ack.success)
        assertEquals(423, ack.deletedCount)
    }

    @Test
    fun `parseCostClearAck — 실패 응답`() {
        val json = """{"type": "cost_clear_ack", "success": false, "deleted_count": 0}"""

        val ack = parser.parseCostClearAck(json)

        assertFalse(ack.success)
        assertEquals(0, ack.deletedCount)
    }

    @Test
    fun `parseCostClearAck — 잘못된 type 예외 발생`() {
        val json = """{"type": "memory_clear_ack", "success": true, "deleted_count": 1}"""

        try {
            parser.parseCostClearAck(json)
            fail("IllegalArgumentException이 발생해야 합니다")
        } catch (e: IllegalArgumentException) {
            assertTrue(e.message?.contains("cost_clear_ack") == true)
        }
    }

    // =========================================================
    // 요청 빌더
    // =========================================================

    @Test
    fun `buildCostSummaryRequest — 고정 결과`() {
        assertEquals("""{"type":"cost_summary_request"}""", parser.buildCostSummaryRequest())
    }

    @Test
    fun `buildCostHistoryRequest — 기본 page_size 50`() {
        val req = parser.buildCostHistoryRequest(page = 1)
        assertEquals("""{"type":"cost_history_request","page":1,"page_size":50}""", req)
    }

    @Test
    fun `buildCostHistoryRequest — 커스텀 page_size`() {
        val req = parser.buildCostHistoryRequest(page = 3, pageSize = 100)
        assertEquals("""{"type":"cost_history_request","page":3,"page_size":100}""", req)
    }

    @Test
    fun `buildCostHistoryRequest — page 1 미만 예외`() {
        try {
            parser.buildCostHistoryRequest(page = 0)
            fail("IllegalArgumentException이 발생해야 합니다")
        } catch (e: IllegalArgumentException) {
            assertNotNull(e.message)
        }
    }

    @Test
    fun `buildCostHistoryRequest — pageSize 1 미만 예외`() {
        try {
            parser.buildCostHistoryRequest(page = 1, pageSize = 0)
            fail("IllegalArgumentException이 발생해야 합니다")
        } catch (e: IllegalArgumentException) {
            assertNotNull(e.message)
        }
    }

    @Test
    fun `buildCostClearRequest — 고정 결과`() {
        assertEquals("""{"type":"cost_clear_request"}""", parser.buildCostClearRequest())
    }

    // =========================================================
    // 빌더 ↔ 파서 라운드트립 (요청은 서버용이므로 응답만 라운드트립 가능)
    // 여기서는 빌더 결과 자체가 기대 문자열과 일치하는지 검증 (위에서 완료)
    // =========================================================
}
