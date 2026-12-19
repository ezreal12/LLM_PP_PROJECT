package com.emotionalchat.ui.screens

import android.util.Log
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Analytics
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.DeleteForever
import androidx.compose.material.icons.filled.DeleteSweep
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ElevatedCard
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.SuggestionChip
import androidx.compose.material3.SuggestionChipDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.MemoryEntry
import com.emotionalchat.data.model.UserProfile

private const val TAG = "MemoryComponents"

/** 메모리 카테고리 영문 -> 한국어 변환 */
internal fun categoryToKorean(category: String): String = when (category) {
    "fact" -> "사실"; "preference" -> "선호"; "event" -> "사건"; "summary" -> "요약"; else -> category
}

/** 중요도(0.0~1.0)에 따른 색상 매핑 */
internal fun importanceToColor(importance: Double): Color = when {
    importance >= 0.8 -> Color(0xFFE53935)
    importance >= 0.6 -> Color(0xFFFB8C00)
    importance >= 0.4 -> Color(0xFF43A047)
    else -> Color(0xFF757575)
}

/** 중요도(0.0~1.0)에 대한 한국어 레이블 */
private fun importanceToLabel(importance: Double): String = when {
    importance >= 0.8 -> "매우 중요"; importance >= 0.6 -> "중요"
    importance >= 0.4 -> "보통"; else -> "낮음"
}

/**
 * 기억 통계 카드 -- 전체 기억 수, 카테고리별 분포, 평균 중요도 표시.
 * [stats]가 null이면 로딩 안내 텍스트를 표시한다.
 */
@Composable
fun MemoryStatsCard(stats: IncomingMessage.MemoryStatsResult?, modifier: Modifier = Modifier) {
    ElevatedCard(
        modifier = modifier.fillMaxWidth(),
        colors = CardDefaults.elevatedCardColors(containerColor = MaterialTheme.colorScheme.secondaryContainer)
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Icon(Icons.Filled.Analytics, contentDescription = null, tint = MaterialTheme.colorScheme.onSecondaryContainer, modifier = Modifier.size(20.dp))
                Text("기억 통계", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.onSecondaryContainer)
            }
            Spacer(modifier = Modifier.height(12.dp))

            if (stats == null) {
                Text("통계를 불러오는 중...", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.5f))
                return@Column
            }

            // 전체 기억 수
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Text("전체 기억", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.7f))
                Text("${stats.total}개", style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.onSecondaryContainer)
            }
            Spacer(modifier = Modifier.height(4.dp))

            // 평균 중요도
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Text("평균 중요도", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.7f))
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("%.1f".format(stats.avgImportance * 10), style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Bold, color = importanceToColor(stats.avgImportance))
                    Text("/ 10", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.5f))
                }
            }
            Spacer(modifier = Modifier.height(8.dp))

            // 카테고리별 분포
            if (stats.byCategory.isNotEmpty()) {
                Text("카테고리별", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.6f))
                Spacer(modifier = Modifier.height(4.dp))
                Row(
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    stats.byCategory.forEach { (category, count) ->
                        SuggestionChip(
                            onClick = { /* 읽기 전용 */ }, enabled = false,
                            label = { Text("${categoryToKorean(category)} $count", style = MaterialTheme.typography.labelSmall) },
                            colors = SuggestionChipDefaults.suggestionChipColors(disabledContainerColor = MaterialTheme.colorScheme.surfaceVariant)
                        )
                    }
                }
            }
        }
    }
}

/** 카테고리 필터 칩 목록. [selected]가 null이면 "전체" 선택 상태. 가로 스크롤 지원. */
@Composable
fun CategoryFilterChips(selected: String?, onSelect: (String?) -> Unit, modifier: Modifier = Modifier) {
    val categories = listOf(null to "전체", "fact" to "사실", "preference" to "선호", "event" to "사건", "summary" to "요약")
    Row(
        modifier = modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        categories.forEach { (key, label) ->
            FilterChip(
                selected = selected == key, onClick = { Log.d(TAG, "카테고리 필터 변경: $key"); onSelect(key) },
                label = { Text(label) },
                colors = FilterChipDefaults.filterChipColors(
                    selectedContainerColor = MaterialTheme.colorScheme.primaryContainer,
                    selectedLabelColor = MaterialTheme.colorScheme.onPrimaryContainer
                )
            )
        }
    }
}

/**
 * 기억 목록. Column으로 렌더링한다 (LazyColumn 안에 nested LazyColumn 금지).
 * [memories]가 비어있으면 안내 텍스트를 표시한다.
 */
@Composable
fun MemoryList(memories: List<MemoryEntry>, onDelete: (Int) -> Unit, modifier: Modifier = Modifier) {
    Column(modifier = modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (memories.isEmpty()) {
            Text("기억이 없습니다", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.6f), modifier = Modifier.padding(vertical = 16.dp))
            return@Column
        }
        Text("기억 목록 (${memories.size}개)", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        memories.forEach { memory -> MemoryCard(memory = memory, onDelete = onDelete) }
    }
}

/** 개별 기억 카드. 카테고리 칩, 중요도 색상 표시, 내용, 날짜, 삭제 버튼 포함. */
@Composable
fun MemoryCard(memory: MemoryEntry, onDelete: (Int) -> Unit, modifier: Modifier = Modifier) {
    var showDeleteDialog by remember { mutableStateOf(false) }

    ElevatedCard(
        modifier = modifier.fillMaxWidth(),
        colors = CardDefaults.elevatedCardColors(containerColor = MaterialTheme.colorScheme.surface),
        elevation = CardDefaults.elevatedCardElevation(defaultElevation = 1.dp)
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            // 상단: 카테고리 칩 + 중요도 + 삭제 버튼
            Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.weight(1f)) {
                    SuggestionChip(
                        onClick = { /* 읽기 전용 */ }, enabled = false,
                        label = { Text(categoryToKorean(memory.category), style = MaterialTheme.typography.labelSmall) },
                        colors = SuggestionChipDefaults.suggestionChipColors(disabledContainerColor = MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.6f))
                    )
                    Text(importanceToLabel(memory.importance), style = MaterialTheme.typography.labelSmall, fontWeight = FontWeight.SemiBold, color = importanceToColor(memory.importance))
                }
                IconButton(onClick = { Log.d(TAG, "기억 삭제 다이얼로그 열기: id=${memory.id}"); showDeleteDialog = true }, modifier = Modifier.size(32.dp)) {
                    Icon(Icons.Filled.Close, contentDescription = "기억 삭제", tint = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.6f), modifier = Modifier.size(18.dp))
                }
            }
            Spacer(modifier = Modifier.height(4.dp))
            Text(memory.content, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurface, maxLines = 4, overflow = TextOverflow.Ellipsis)
            Spacer(modifier = Modifier.height(6.dp))
            Text(memory.createdAt, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.5f))
        }
    }

    if (showDeleteDialog) {
        DeleteConfirmDialog(
            title = "기억 삭제",
            message = "이 기억을 삭제하시겠습니까?\n\n\"${memory.content.take(50)}${if (memory.content.length > 50) "..." else ""}\"",
            onConfirm = { Log.i(TAG, "기억 삭제 확인: id=${memory.id}"); onDelete(memory.id); showDeleteDialog = false },
            onDismiss = { Log.d(TAG, "기억 삭제 취소: id=${memory.id}"); showDeleteDialog = false }
        )
    }
}

/** 재사용 가능한 삭제 확인 다이얼로그. */
@Composable
fun DeleteConfirmDialog(title: String, message: String, onConfirm: () -> Unit, onDismiss: () -> Unit) {
    AlertDialog(
        onDismissRequest = onDismiss,
        icon = { Icon(Icons.Filled.Warning, contentDescription = null, tint = MaterialTheme.colorScheme.error) },
        title = { Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold) },
        text = { Text(message, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant) },
        confirmButton = {
            Button(
                onClick = onConfirm,
                colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error, contentColor = MaterialTheme.colorScheme.onError)
            ) { Text("삭제") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("취소") } }
    )
}

/**
 * 사용자 프로필 카드.
 * 닉네임, identity_facts, preference_facts를 표시하고 각 fact 삭제를 지원한다.
 * [profile]이 null이면 로딩 안내 텍스트를 표시한다.
 */
@Composable
fun UserProfileCard(profile: UserProfile?, onFactDelete: (String, String) -> Unit, modifier: Modifier = Modifier) {
    ElevatedCard(
        modifier = modifier.fillMaxWidth(),
        colors = CardDefaults.elevatedCardColors(containerColor = MaterialTheme.colorScheme.secondaryContainer)
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Icon(Icons.Filled.Person, contentDescription = null, tint = MaterialTheme.colorScheme.onSecondaryContainer, modifier = Modifier.size(20.dp))
                Text("사용자 프로필", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.onSecondaryContainer)
            }
            Spacer(modifier = Modifier.height(12.dp))

            if (profile == null) {
                Text("프로필을 불러오는 중...", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.5f))
                return@Column
            }

            // 닉네임
            if (profile.nickname.isNotBlank()) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("닉네임", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.6f), modifier = Modifier.width(72.dp))
                    Text(profile.nickname, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.onSecondaryContainer)
                }
                Spacer(modifier = Modifier.height(12.dp))
            }

            // 신원 사실 목록
            if (profile.identityFacts.isNotEmpty()) {
                Text("알고 있는 사실", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.7f))
                Spacer(modifier = Modifier.height(4.dp))
                profile.identityFacts.forEach { fact -> FactItem(fact = fact, onDelete = { Log.d(TAG, "프로필 fact 삭제 클릭: category=identity"); onFactDelete(fact, "identity") }) }
                Spacer(modifier = Modifier.height(8.dp))
            }

            // 선호 사실 목록
            if (profile.preferenceFacts.isNotEmpty()) {
                Text("선호 사항", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.7f))
                Spacer(modifier = Modifier.height(4.dp))
                profile.preferenceFacts.forEach { fact -> FactItem(fact = fact, onDelete = { Log.d(TAG, "프로필 fact 삭제 클릭: category=preference"); onFactDelete(fact, "preference") }) }
            }

            // 둘 다 비어있을 때
            if (profile.identityFacts.isEmpty() && profile.preferenceFacts.isEmpty()) {
                Text("아직 저장된 정보가 없습니다", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.5f))
            }
        }
    }
}

/** 개별 fact 항목. 텍스트 + 삭제 아이콘 버튼. */
@Composable
private fun FactItem(fact: String, onDelete: () -> Unit, modifier: Modifier = Modifier) {
    Row(
        modifier = modifier.fillMaxWidth().padding(vertical = 2.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween
    ) {
        Text(fact, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSecondaryContainer, modifier = Modifier.weight(1f), maxLines = 2, overflow = TextOverflow.Ellipsis)
        IconButton(onClick = onDelete, modifier = Modifier.size(28.dp)) {
            Icon(Icons.Filled.Close, contentDescription = "삭제", tint = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.5f), modifier = Modifier.size(16.dp))
        }
    }
}

/**
 * 위험 작업 섹션 -- 전체 삭제 버튼들.
 * 빨간색 경고 테두리 카드 안에 "기억 전체 삭제" 및 "대화 기록 전체 삭제" 버튼을 배치한다.
 * 각 버튼은 DeleteConfirmDialog를 통해 확인 후 실행된다.
 */
@Composable
fun DangerZoneSection(onClearMemories: () -> Unit, onClearConversations: () -> Unit, modifier: Modifier = Modifier) {
    var showClearMemoriesDialog by remember { mutableStateOf(false) }
    var showClearConversationsDialog by remember { mutableStateOf(false) }

    OutlinedCard(
        modifier = modifier.fillMaxWidth(),
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.error.copy(alpha = 0.5f)),
        colors = CardDefaults.outlinedCardColors(containerColor = MaterialTheme.colorScheme.errorContainer.copy(alpha = 0.1f))
    ) {
        Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Icon(Icons.Filled.Warning, contentDescription = null, tint = MaterialTheme.colorScheme.error, modifier = Modifier.size(20.dp))
                Text("위험 영역", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.error)
            }
            Text("아래 작업은 되돌릴 수 없습니다.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error.copy(alpha = 0.7f))

            // 기억 전체 삭제 버튼
            OutlinedButton(
                onClick = { Log.w(TAG, "기억 전체 삭제 다이얼로그 열기"); showClearMemoriesDialog = true }, modifier = Modifier.fillMaxWidth(),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error),
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.error.copy(alpha = 0.5f))
            ) {
                Icon(Icons.Filled.DeleteSweep, contentDescription = null, modifier = Modifier.size(18.dp))
                Spacer(modifier = Modifier.width(8.dp))
                Text("기억 전체 삭제")
            }

            // 대화 기록 전체 삭제 버튼
            OutlinedButton(
                onClick = { Log.w(TAG, "대화 기록 전체 삭제 다이얼로그 열기"); showClearConversationsDialog = true }, modifier = Modifier.fillMaxWidth(),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error),
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.error.copy(alpha = 0.5f))
            ) {
                Icon(Icons.Filled.DeleteForever, contentDescription = null, modifier = Modifier.size(18.dp))
                Spacer(modifier = Modifier.width(8.dp))
                Text("대화 기록 전체 삭제")
            }
        }
    }

    if (showClearMemoriesDialog) {
        DeleteConfirmDialog(
            title = "기억 전체 삭제", message = "저장된 모든 기억을 삭제합니다.\n이 작업은 되돌릴 수 없습니다.",
            onConfirm = { Log.w(TAG, "기억 전체 삭제 확인 - 실행"); onClearMemories(); showClearMemoriesDialog = false },
            onDismiss = { Log.d(TAG, "기억 전체 삭제 취소"); showClearMemoriesDialog = false }
        )
    }
    if (showClearConversationsDialog) {
        DeleteConfirmDialog(
            title = "대화 기록 전체 삭제", message = "저장된 모든 대화 기록을 삭제합니다.\n이 작업은 되돌릴 수 없습니다.",
            onConfirm = { Log.w(TAG, "대화 기록 전체 삭제 확인 - 실행"); onClearConversations(); showClearConversationsDialog = false },
            onDismiss = { Log.d(TAG, "대화 기록 전체 삭제 취소"); showClearConversationsDialog = false }
        )
    }
}
