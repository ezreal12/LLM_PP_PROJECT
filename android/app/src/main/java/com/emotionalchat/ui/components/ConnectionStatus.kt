package com.emotionalchat.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import com.emotionalchat.bluetooth.ConnectionState
import com.emotionalchat.data.model.DeviceStatus
import com.emotionalchat.ui.theme.StatusConnected
import com.emotionalchat.ui.theme.StatusConnecting

/**
 * 연결 상태를 표시하는 컴포넌트.
 *
 * - DISCONNECTED: 빨간 원 + "연결 안됨"
 * - CONNECTING: 노란 원 + "연결 중..."
 * - CONNECTED: 초록 원 + deviceStatus.state.toDisplayText()
 * - ERROR: 빨간 원 + "오류"
 */
@Composable
fun ConnectionStatus(
    connectionState: ConnectionState,
    deviceStatus: DeviceStatus
) {
    val (dotColor, statusText) = when (connectionState) {
        ConnectionState.DISCONNECTED -> Color.Red to "연결 안됨"
        ConnectionState.CONNECTING -> StatusConnecting to "연결 중..."
        ConnectionState.CONNECTED -> StatusConnected to deviceStatus.state.toDisplayText()
        ConnectionState.ERROR -> Color.Red to "오류"
    }

    Row(
        verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp)
    ) {
        Box(
            modifier = Modifier
                .size(10.dp)
                .clip(CircleShape)
                .background(dotColor)
        )
        Text(
            text = statusText,
            style = MaterialTheme.typography.bodySmall,
            modifier = Modifier.padding(start = 6.dp)
        )
    }
}
