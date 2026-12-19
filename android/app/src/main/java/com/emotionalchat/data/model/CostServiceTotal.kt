package com.emotionalchat.data.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/**
 * 서비스별 누적 비용.
 * CostSummary.byServiceModel 배열의 요소.
 *
 * JSON 필드 매핑:
 *   service       -> service       ("llm" | "embedding" | "stt" | "tts")
 *   models        -> models        (해당 서비스의 모델별 비용 목록)
 *   subtotal_usd  -> subtotalUsd   (서비스 전체 누적 비용 USD)
 */
@Serializable
data class CostServiceTotal(
    val service: String,
    val models: List<CostModelTotal>,
    @SerialName("subtotal_usd") val subtotalUsd: Double
)

/**
 * 모델별 누적 비용.
 * CostServiceTotal.models 배열의 요소.
 *
 * JSON 필드 매핑:
 *   model          -> model          (모델 식별자)
 *   cost_usd       -> costUsd        (해당 모델 누적 비용 USD)
 *   request_count  -> requestCount   (해당 모델 요청 호출 수)
 */
@Serializable
data class CostModelTotal(
    val model: String,
    @SerialName("cost_usd") val costUsd: Double,
    @SerialName("request_count") val requestCount: Int
)
