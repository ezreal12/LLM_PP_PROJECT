package com.emotionalchat.data.remote

import com.emotionalchat.data.model.CostClearAck
import com.emotionalchat.data.model.CostHistoryPage
import com.emotionalchat.data.model.CostSummary
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/**
 * 비용 추적 BT 메시지 전용 파서.
 *
 * 서버 → Android 응답 메시지 3종을 Kotlinx Serialization 기반으로 파싱하고,
 * Android → 서버 요청 메시지 3종을 빌드한다.
 *
 * 응답 메시지 type 디스크리미네이터:
 *   - cost_summary_response  → CostSummary
 *   - cost_history_response  → CostHistoryPage
 *   - cost_clear_ack         → CostClearAck
 *
 * 요청 메시지 빌더:
 *   - buildCostSummaryRequest()  → {"type":"cost_summary_request"}
 *   - buildCostHistoryRequest()  → {"type":"cost_history_request","page":N,"page_size":N}
 *   - buildCostClearRequest()    → {"type":"cost_clear_request"}
 *
 * 모든 파서는 type 필드를 검증하며, 일치하지 않으면 IllegalArgumentException을 던진다.
 *
 * 동시성: 인스턴스 상태가 없으므로 thread-safe.
 */
class CostMessageParser {

    private val json = Json {
        ignoreUnknownKeys = true
        encodeDefaults = false
    }

    // =========================================================
    // 응답 파서
    // =========================================================

    /**
     * cost_summary_response 메시지를 CostSummary로 파싱한다.
     *
     * @throws IllegalArgumentException type이 "cost_summary_response"가 아닌 경우
     * @throws kotlinx.serialization.SerializationException JSON 형식 오류
     */
    fun parseCostSummaryResponse(jsonStr: String): CostSummary {
        validateType(jsonStr, EXPECTED_TYPE_SUMMARY)
        return json.decodeFromString(CostSummary.serializer(), jsonStr)
    }

    /**
     * cost_history_response 메시지를 CostHistoryPage로 파싱한다.
     *
     * @throws IllegalArgumentException type이 "cost_history_response"가 아닌 경우
     * @throws kotlinx.serialization.SerializationException JSON 형식 오류
     */
    fun parseCostHistoryResponse(jsonStr: String): CostHistoryPage {
        validateType(jsonStr, EXPECTED_TYPE_HISTORY)
        return json.decodeFromString(CostHistoryPage.serializer(), jsonStr)
    }

    /**
     * cost_clear_ack 메시지를 CostClearAck로 파싱한다.
     *
     * @throws IllegalArgumentException type이 "cost_clear_ack"가 아닌 경우
     * @throws kotlinx.serialization.SerializationException JSON 형식 오류
     */
    fun parseCostClearAck(jsonStr: String): CostClearAck {
        validateType(jsonStr, EXPECTED_TYPE_CLEAR_ACK)
        return json.decodeFromString(CostClearAck.serializer(), jsonStr)
    }

    // =========================================================
    // 요청 빌더
    // =========================================================

    /**
     * cost_summary_request 메시지를 빌드한다.
     * 결과: `{"type":"cost_summary_request"}`
     */
    fun buildCostSummaryRequest(): String {
        return """{"type":"cost_summary_request"}"""
    }

    /**
     * cost_history_request 메시지를 빌드한다.
     * 결과: `{"type":"cost_history_request","page":N,"page_size":N}`
     *
     * @param page 1-base 페이지 번호 (1 이상이어야 함)
     * @param pageSize 페이지당 레코드 수 (기본 50)
     * @throws IllegalArgumentException page < 1 또는 pageSize < 1
     */
    fun buildCostHistoryRequest(page: Int, pageSize: Int = 50): String {
        require(page >= 1) { "page는 1 이상이어야 합니다: $page" }
        require(pageSize >= 1) { "pageSize는 1 이상이어야 합니다: $pageSize" }
        return """{"type":"cost_history_request","page":$page,"page_size":$pageSize}"""
    }

    /**
     * cost_clear_request 메시지를 빌드한다.
     * 결과: `{"type":"cost_clear_request"}`
     */
    fun buildCostClearRequest(): String {
        return """{"type":"cost_clear_request"}"""
    }

    // =========================================================
    // 내부 헬퍼
    // =========================================================

    /**
     * JSON에서 type 필드를 추출하여 expected와 일치하는지 검증한다.
     */
    private fun validateType(jsonStr: String, expected: String) {
        val element = json.parseToJsonElement(jsonStr)
        val actualType = element.jsonObject["type"]?.jsonPrimitive?.content
            ?: throw IllegalArgumentException("type 필드가 없습니다: $jsonStr")
        if (actualType != expected) {
            throw IllegalArgumentException(
                "잘못된 메시지 타입: expected='$expected', actual='$actualType'"
            )
        }
    }

    companion object {
        const val EXPECTED_TYPE_SUMMARY = "cost_summary_response"
        const val EXPECTED_TYPE_HISTORY = "cost_history_response"
        const val EXPECTED_TYPE_CLEAR_ACK = "cost_clear_ack"
    }
}
