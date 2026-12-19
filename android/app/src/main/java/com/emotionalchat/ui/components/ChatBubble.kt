package com.emotionalchat.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Mic
import androidx.compose.material.icons.filled.Star
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.MessageSource
import com.emotionalchat.ui.theme.ChatBotBubble
import com.emotionalchat.ui.theme.ChatUserBubble
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * 채팅 말풍선 컴포넌트.
 *
 * - isFromUser=true: 오른쪽 정렬, 파란색 배경
 * - isFromUser=false: 왼쪽 정렬, 회색 배경, emotion에 따른 이모지 표시
 */
@Composable
fun ChatBubble(message: ChatMessage) {
    val isUser = message.isFromUser

    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 8.dp, vertical = 4.dp),
        horizontalArrangement = if (isUser) Arrangement.End else Arrangement.Start
    ) {
        if (!isUser) {
            Text(
                text = emotionToEmoji(message.emotion),
                fontSize = 24.sp,
                modifier = Modifier
                    .align(Alignment.Bottom)
                    .padding(end = 4.dp)
            )
        }

        Column(
            horizontalAlignment = if (isUser) Alignment.End else Alignment.Start
        ) {
            Box(
                modifier = Modifier
                    .widthIn(max = 280.dp)
                    .background(
                        color = if (isUser) ChatUserBubble else ChatBotBubble,
                        shape = RoundedCornerShape(
                            topStart = 16.dp,
                            topEnd = 16.dp,
                            bottomStart = if (isUser) 16.dp else 4.dp,
                            bottomEnd = if (isUser) 4.dp else 16.dp
                        )
                    )
                    .padding(horizontal = 12.dp, vertical = 8.dp)
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    // 음성 메시지 아이콘
                    if (message.source == MessageSource.VOICE) {
                        Icon(
                            imageVector = Icons.Default.Mic,
                            contentDescription = "음성 메시지",
                            modifier = Modifier.size(14.dp),
                            tint = if (isUser) Color.White.copy(alpha = 0.7f)
                                   else Color.Gray
                        )
                        Spacer(Modifier.width(4.dp))
                    }
                    // 선제 대화 아이콘
                    if (message.source == MessageSource.PROACTIVE) {
                        Icon(
                            imageVector = Icons.Default.Star,
                            contentDescription = "선제 대화",
                            modifier = Modifier.size(14.dp),
                            tint = Color.Gray
                        )
                        Spacer(Modifier.width(4.dp))
                    }
                    Text(
                        text = message.text,
                        color = if (isUser) Color.White else Color.Black,
                        style = MaterialTheme.typography.bodyMedium
                    )
                }
            }

            Text(
                text = formatTimestamp(message.timestamp),
                fontSize = 10.sp,
                color = Color.Gray,
                modifier = Modifier.padding(top = 2.dp, start = 4.dp, end = 4.dp)
            )
        }
    }
}

/**
 * emotion 문자열을 이모지로 변환한다.
 */
private fun emotionToEmoji(emotion: String): String = when (emotion.lowercase()) {
    "neutral" -> "\uD83D\uDE10"   // 😐
    "happy" -> "\uD83D\uDE04"     // 😄
    "sad" -> "\uD83D\uDE22"       // 😢
    "angry" -> "\uD83D\uDE20"     // 😠
    "surprised" -> "\uD83D\uDE32" // 😲
    "worried" -> "\uD83D\uDE1F"   // 😟
    else -> "\uD83D\uDE10"        // 😐 기본값
}

/**
 * timestamp를 HH:mm 형식으로 포맷한다.
 */
private fun formatTimestamp(timestamp: Long): String {
    val sdf = SimpleDateFormat("HH:mm", Locale.getDefault())
    return sdf.format(Date(timestamp))
}
