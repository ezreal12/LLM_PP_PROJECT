package com.emotionalchat.ui.components

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import kotlin.math.PI
import kotlin.math.sin

/**
 * 어시스턴트 응답 대기 중 표시되는 "입력 중..." 점 3개 깜빡임 인디케이터.
 *
 * 각 점은 600ms 주기로 alpha 0.3 ↔ 1.0 sin wave로 깜빡이며,
 * 점들 사이 약 150ms phase shift를 두어 좌→우로 흐르는 느낌을 준다.
 *
 * Material3 1.3.0 호환을 위해 모든 색상/타이포는 MaterialTheme scope 멤버 호출만 사용한다.
 */
@Composable
fun TypingIndicator(
    modifier: Modifier = Modifier
) {
    val transition = rememberInfiniteTransition(label = "typingIndicator")
    // 0..1 사이의 정규화된 phase값 (600ms 1주기). sin에 입력하여 alpha 산출.
    val phase by transition.animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 600, easing = LinearEasing),
            repeatMode = RepeatMode.Restart
        ),
        label = "typingIndicatorPhase"
    )

    val baseColor: Color = MaterialTheme.colorScheme.onSurfaceVariant

    Row(
        modifier = modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 8.dp),
        horizontalArrangement = Arrangement.Start,
        verticalAlignment = Alignment.CenterVertically
    ) {
        // 점 3개: 각각 0, 1/6, 2/6 만큼 phase shift (600ms * 1/6 ≈ 100ms)
        for (i in 0 until 3) {
            val shifted = (phase + i * (1f / 6f)) % 1f
            // sin: -1..1 → 0..1 매핑 후 0.3..1.0으로 스케일
            val sinValue = sin(shifted * 2.0 * PI).toFloat()
            val normalized = (sinValue + 1f) / 2f
            val alpha = 0.3f + normalized * 0.7f
            Dot(color = baseColor.copy(alpha = alpha))
        }
    }
}

@Composable
private fun Dot(color: Color) {
    Box(
        modifier = Modifier
            .padding(horizontal = 3.dp)
            .size(8.dp)
            .clip(CircleShape)
            .background(color)
    )
}
