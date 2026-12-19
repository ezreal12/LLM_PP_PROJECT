package com.emotionalchat.data.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/**
 * 비용 통계 요약.
 * 서버 BT 응답 `cost_summary`의 페이로드와 1:1 매핑된다.
 *
 * JSON 필드 매핑:
 *   today_usd        -> todayUsd        (오늘 누적 비용 USD)
 *   month_usd        -> monthUsd        (이번 달 누적 비용 USD)
 *   total_usd        -> totalUsd        (전체 누적 비용 USD)
 *   daily_30d        -> daily30d        (최근 30일 일별 비용 목록)
 *   by_service_model -> byServiceModel  (서비스/모델별 누적 비용)
 */
@Serializable
data class CostSummary(
    @SerialName("today_usd") val todayUsd: Double,
    @SerialName("month_usd") val monthUsd: Double,
    @SerialName("total_usd") val totalUsd: Double,
    @SerialName("daily_30d") val daily30d: List<DailyCost>,
    @SerialName("by_service_model") val byServiceModel: List<CostServiceTotal>
)

/**
 * 일별 비용 단일 항목.
 * CostSummary.daily30d 배열의 요소.
 *
 * JSON 필드 매핑:
 *   date      -> date     ("YYYY-MM-DD" 형식)
 *   cost_usd  -> costUsd  (해당 일자 비용 USD)
 */
@Serializable
data class DailyCost(
    val date: String,
    @SerialName("cost_usd") val costUsd: Double
)
