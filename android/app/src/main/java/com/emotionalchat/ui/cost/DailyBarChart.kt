package com.emotionalchat.ui.cost

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.emotionalchat.data.model.DailyCost

/**
 * 최근 30일 일별 비용 막대 차트.
 *
 * Vico 의존성을 추가하지 못한 환경(aarch64 + 제한된 네트워크)에서
 * 자체 Compose Canvas로 그리는 단순 막대 차트로 구현한다.
 *
 * - 데이터: 최대 30개 (DailyCost)
 * - 막대 너비: 차트 폭에서 30개 균등 분할, 막대 사이 작은 갭
 * - Y축: 0 ~ max(costUsd) (또는 1.0 USD가 0보다 큰 경우)
 * - 막대 색상: MaterialTheme primary
 * - 빈 데이터 시: "데이터 없음" 메시지
 */
@Composable
fun DailyBarChart(
    data: List<DailyCost>,
    modifier: Modifier = Modifier
) {
    if (data.isEmpty()) {
        Box(
            modifier = modifier
                .fillMaxWidth()
                .height(160.dp)
                .clip(RoundedCornerShape(8.dp))
                .background(MaterialTheme.colorScheme.surfaceVariant),
            contentAlignment = Alignment.Center
        ) {
            Text(
                text = "일별 비용 데이터 없음",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
        return
    }

    val maxCost = (data.maxOfOrNull { it.costUsd } ?: 0.0).coerceAtLeast(0.0001)
    val barColor = MaterialTheme.colorScheme.primary
    val gridColor = MaterialTheme.colorScheme.outlineVariant

    Column(modifier = modifier.fillMaxWidth()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 4.dp, vertical = 4.dp),
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            Text(
                text = "최근 30일 일별 비용",
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.SemiBold
            )
            Text(
                text = "최대 $%.4f".format(maxCost),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
        Spacer(modifier = Modifier.height(4.dp))
        Canvas(
            modifier = Modifier
                .fillMaxWidth()
                .height(160.dp)
                .padding(horizontal = 4.dp)
        ) {
            val w = size.width
            val h = size.height
            // 가로 그리드 (4분할)
            val gridCount = 4
            for (i in 0..gridCount) {
                val y = h * (i.toFloat() / gridCount)
                drawLine(
                    color = gridColor,
                    start = Offset(0f, y),
                    end = Offset(w, y),
                    strokeWidth = 1f
                )
            }

            val n = data.size.coerceAtLeast(1)
            val slot = w / n
            val gap = (slot * 0.2f).coerceAtMost(4f)
            val barWidth = (slot - gap).coerceAtLeast(1f)

            data.forEachIndexed { idx, d ->
                val ratio = (d.costUsd / maxCost).toFloat().coerceIn(0f, 1f)
                val barHeight = h * ratio
                val left = idx * slot + gap / 2f
                val top = h - barHeight
                drawRect(
                    color = barColor,
                    topLeft = Offset(left, top),
                    size = Size(barWidth, barHeight)
                )
            }

            // 하단 축 라인
            drawLine(
                color = gridColor,
                start = Offset(0f, h),
                end = Offset(w, h),
                strokeWidth = 2f
            )
        }
        Spacer(modifier = Modifier.height(4.dp))
        // X축 라벨: 처음, 중간, 마지막 날짜만
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 4.dp),
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            val first = data.firstOrNull()?.date.orEmpty()
            val mid = data.getOrNull(data.size / 2)?.date.orEmpty()
            val last = data.lastOrNull()?.date.orEmpty()
            Text(text = first, style = MaterialTheme.typography.labelSmall)
            Text(text = mid, style = MaterialTheme.typography.labelSmall)
            Text(text = last, style = MaterialTheme.typography.labelSmall)
        }
    }
}
