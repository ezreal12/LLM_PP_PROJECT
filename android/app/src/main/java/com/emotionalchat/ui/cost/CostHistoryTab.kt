package com.emotionalchat.ui.cost

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.emotionalchat.data.model.CostHistoryPage
import com.emotionalchat.data.model.CostRecord
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.DateTimeParseException

/**
 * 비용 내역 탭.
 *
 * - records 목록을 LazyColumn으로 표시한다.
 * - 각 행: [timestamp] [서비스/모델] [토큰 또는 길이] [비용]
 * - 하단: [< 이전]  page / totalPages  [다음 >]
 *
 * @param uiState CostViewModel.UiState (historyPage / currentPage / pageSize / isLoading 사용)
 * @param onPageChange 페이지 변경 콜백 (1-base). ViewModel.goToPage(page)에 연결.
 * @param modifier 외부에서 주입하는 Modifier (Tab 영역의 padding 등)
 */
@Composable
fun CostHistoryTab(
    uiState: CostViewModel.UiState,
    onPageChange: (Int) -> Unit,
    modifier: Modifier = Modifier
) {
    val historyPage = uiState.historyPage

    Column(
        modifier = modifier.fillMaxSize()
    ) {
        // 본문: 레코드 목록
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .weight(1f)
        ) {
            when {
                historyPage == null -> {
                    EmptyState(message = "데이터 없음")
                }
                historyPage.records.isEmpty() -> {
                    EmptyState(message = "내역 없음")
                }
                else -> {
                    LazyColumn(
                        modifier = Modifier.fillMaxSize(),
                        contentPadding = PaddingValues(vertical = 4.dp)
                    ) {
                        items(
                            items = historyPage.records,
                            key = { it.id }
                        ) { record ->
                            CostHistoryRow(record)
                            HorizontalDivider(
                                modifier = Modifier.padding(horizontal = 12.dp),
                                thickness = 0.5.dp
                            )
                        }
                    }
                }
            }
        }

        // 하단 페이지 네비게이션
        PageNavigation(
            currentPage = uiState.currentPage,
            totalPages = historyPage?.totalPages ?: 0,
            isLoading = uiState.isLoading,
            onPageChange = onPageChange
        )
    }
}

/**
 * 비용 기록 한 행.
 * 형식: HH:mm:ss   LLM gemini-2.5-flash-lite   230+45 tok   $0.0012
 */
@Composable
private fun CostHistoryRow(record: CostRecord) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 12.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        // 타임스탬프 (HH:mm:ss 또는 MM-dd HH:mm)
        Text(
            text = formatTimestamp(record.timestamp),
            style = MaterialTheme.typography.bodySmall,
            fontFamily = FontFamily.Monospace,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )

        // 서비스/모델 (가변폭, 가능한 공간 차지)
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = record.service.uppercase(),
                style = MaterialTheme.typography.labelSmall,
                fontWeight = FontWeight.SemiBold,
                color = MaterialTheme.colorScheme.primary
            )
            Text(
                text = record.model,
                style = MaterialTheme.typography.bodySmall,
                maxLines = 1
            )
        }

        // 토큰/길이
        Text(
            text = formatUsage(record),
            style = MaterialTheme.typography.bodySmall,
            fontFamily = FontFamily.Monospace
        )

        // 비용
        Text(
            text = formatCost(record),
            style = MaterialTheme.typography.bodySmall,
            fontFamily = FontFamily.Monospace,
            fontWeight = FontWeight.Medium
        )
    }
}

/**
 * 페이지 네비게이션 바.
 */
@Composable
private fun PageNavigation(
    currentPage: Int,
    totalPages: Int,
    isLoading: Boolean,
    onPageChange: (Int) -> Unit
) {
    HorizontalDivider()
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 12.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween
    ) {
        val canPrev = !isLoading && currentPage > 1
        val canNext = !isLoading && totalPages > 0 && currentPage < totalPages

        TextButton(
            enabled = canPrev,
            onClick = { onPageChange(currentPage - 1) }
        ) {
            Text("< 이전")
        }

        Text(
            text = if (totalPages > 0) "$currentPage / $totalPages" else "- / -",
            style = MaterialTheme.typography.bodyMedium,
            fontFamily = FontFamily.Monospace
        )

        TextButton(
            enabled = canNext,
            onClick = { onPageChange(currentPage + 1) }
        ) {
            Text("다음 >")
        }
    }
}

/**
 * 빈 상태 표시.
 */
@Composable
private fun EmptyState(message: String) {
    Box(
        modifier = Modifier.fillMaxSize(),
        contentAlignment = Alignment.Center
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(
                text = message,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Spacer(Modifier.height(4.dp))
        }
    }
}

// ───────────────────────── 포매팅 유틸 ─────────────────────────

private val TIME_FMT: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm:ss")
private val DATETIME_FMT: DateTimeFormatter = DateTimeFormatter.ofPattern("MM-dd HH:mm")

/**
 * ISO8601(UTC, 예: "2026-04-26T03:14:15Z" 또는 "2026-04-26T03:14:15.123+00:00")
 * 형식 문자열을 로컬 시간대 기준으로 변환한다.
 *
 * - 같은 날짜(로컬 기준): "HH:mm:ss"
 * - 다른 날짜:           "MM-dd HH:mm"
 *
 * 파싱 실패 시 원본 문자열을 그대로 반환 (UI가 깨지지 않도록).
 */
internal fun formatTimestamp(timestamp: String): String {
    return try {
        val instant = Instant.parse(timestamp)
        val local: LocalDateTime = instant.atZone(ZoneId.systemDefault()).toLocalDateTime()
        val today = LocalDate.now(ZoneId.systemDefault())
        if (local.toLocalDate() == today) {
            local.format(TIME_FMT)
        } else {
            local.format(DATETIME_FMT)
        }
    } catch (_: DateTimeParseException) {
        timestamp
    } catch (_: Exception) {
        timestamp
    }
}

/**
 * 서비스 종류에 따른 사용량 표기.
 *  - llm:       "in+out tok"
 *  - embedding: "in tok"
 *  - stt:       "X.X s"
 *  - tts:       "in+out tok" (서버는 LLM과 동일하게 토큰 단위로 보낸다)
 *  - 그 외:     "-"
 */
internal fun formatUsage(record: CostRecord): String {
    return when (record.service.lowercase()) {
        "llm" -> "${record.inputTokens ?: 0}+${record.outputTokens ?: 0} tok"
        "embedding" -> "${record.inputTokens ?: 0} tok"
        "stt" -> "%.1f s".format(record.durationSec ?: 0.0)
        "tts" -> "${record.inputTokens ?: 0}+${record.outputTokens ?: 0} tok"
        else -> "-"
    }
}

/**
 * 비용 표기.
 *  - costUnknown=true: "?"
 *  - costUsd != null: "$0.0012" (소수점 4자리)
 *  - 그 외: "-"
 */
internal fun formatCost(record: CostRecord): String {
    return when {
        record.costUnknown -> "?"
        record.costUsd != null -> "$" + "%.4f".format(record.costUsd)
        else -> "-"
    }
}
