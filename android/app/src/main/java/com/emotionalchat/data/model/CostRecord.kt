package com.emotionalchat.data.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/**
 * 개별 비용 기록 항목.
 * 서버 BT 응답 `cost_history`의 records 배열 요소와 1:1 매핑된다.
 *
 * JSON 필드 매핑:
 *   id             -> id             (DB row id)
 *   timestamp      -> timestamp      (ISO8601 UTC 문자열)
 *   service        -> service        ("llm" | "embedding" | "stt" | "tts")
 *   model          -> model          (모델 식별자)
 *   input_tokens   -> inputTokens    (LLM/Embedding 전용, nullable)
 *   output_tokens  -> outputTokens   (LLM 전용, nullable)
 *   duration_sec   -> durationSec    (STT/TTS 전용, nullable)
 *   cost_usd       -> costUsd        (계산 가능 시 USD 비용, nullable)
 *   cost_unknown   -> costUnknown    (가격표 미상으로 비용 산정 불가)
 */
@Serializable
data class CostRecord(
    val id: Long,
    val timestamp: String,
    val service: String,
    val model: String,
    @SerialName("input_tokens") val inputTokens: Int? = null,
    @SerialName("output_tokens") val outputTokens: Int? = null,
    @SerialName("duration_sec") val durationSec: Double? = null,
    @SerialName("cost_usd") val costUsd: Double? = null,
    @SerialName("cost_unknown") val costUnknown: Boolean = false
)

/**
 * 비용 기록 페이지 응답.
 * 서버 BT 응답 `cost_history`의 페이로드와 1:1 매핑된다.
 *
 * JSON 필드 매핑:
 *   page         -> page         (현재 페이지 번호, 1-base)
 *   page_size    -> pageSize     (페이지당 항목 수)
 *   total_count  -> totalCount   (전체 항목 수)
 *   total_pages  -> totalPages   (전체 페이지 수)
 *   records      -> records      (이 페이지의 비용 기록 목록)
 */
@Serializable
data class CostHistoryPage(
    val page: Int,
    @SerialName("page_size") val pageSize: Int,
    @SerialName("total_count") val totalCount: Int,
    @SerialName("total_pages") val totalPages: Int,
    val records: List<CostRecord>
)

/**
 * 비용 기록 초기화 ACK.
 * 서버 BT 응답 `cost_clear_ack`의 페이로드와 1:1 매핑된다.
 *
 * JSON 필드 매핑:
 *   success        -> success         (초기화 성공 여부)
 *   deleted_count  -> deletedCount    (삭제된 레코드 수)
 */
@Serializable
data class CostClearAck(
    val success: Boolean,
    @SerialName("deleted_count") val deletedCount: Int
)
