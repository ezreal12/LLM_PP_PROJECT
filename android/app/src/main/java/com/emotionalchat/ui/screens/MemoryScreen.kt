package com.emotionalchat.ui.screens

import android.util.Log
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.MemoryEntry
import com.emotionalchat.data.model.UserProfile
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.collectLatest

private const val TAG = "MemoryScreen"

/**
 * 기억 관리 화면 - Stateless Composable.
 * 기억 목록, 통계, 사용자 프로필, 위험 작업(전체 삭제)을 관리한다.
 *
 * SettingsScreen의 Scaffold + TopAppBar + LazyColumn 패턴을 따른다.
 * 모든 상태는 StateFlow로 수신하고 모든 동작은 콜백으로 전달한다.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MemoryScreen(
    // StateFlow 상태
    memories: StateFlow<List<MemoryEntry>>,
    stats: StateFlow<IncomingMessage.MemoryStatsResult?>,
    profile: StateFlow<UserProfile?>,
    isLoading: StateFlow<Boolean>,
    selectedCategory: StateFlow<String?>,
    // SharedFlow (일회성 메시지)
    toastMessage: SharedFlow<String>,
    // 기억 관리 콜백
    onRequestMemoryList: () -> Unit,
    onSelectCategory: (String?) -> Unit,
    onDeleteMemory: (Int) -> Unit,
    onClearAllMemories: () -> Unit,
    // 대화 관리 콜백
    onClearConversations: () -> Unit,
    // 프로필 관리 콜백
    onRequestProfile: () -> Unit,
    onDeleteProfileFact: (String, String) -> Unit,
    // 통계 콜백
    onRequestStats: () -> Unit,
    // 네비게이션 콜백
    onNavigateBack: () -> Unit,
) {
    // ── StateFlow를 collectAsState로 수집 ────────────────────────
    val memoriesState by memories.collectAsState()
    val statsState by stats.collectAsState()
    val profileState by profile.collectAsState()
    val isLoadingState by isLoading.collectAsState()
    val selectedCategoryState by selectedCategory.collectAsState()

    val snackbarHostState = remember { SnackbarHostState() }

    // ── 화면 진입 시 데이터 로드 ─────────────────────────────────
    LaunchedEffect(Unit) {
        Log.i(TAG, "MemoryScreen 진입 - 데이터 로드 시작")
        onRequestStats()
        onRequestMemoryList()
        onRequestProfile()
    }

    // ── 상태 변화 추적 ─────────────────────────────────────────
    LaunchedEffect(isLoadingState) {
        Log.d(TAG, "isLoading 상태 변화: $isLoadingState")
    }

    LaunchedEffect(memoriesState.size) {
        Log.d(TAG, "memories 변화: ${memoriesState.size}개")
    }

    LaunchedEffect(statsState) {
        statsState?.let {
            Log.d(TAG, "stats 변화: total=${it.total}, avgImportance=${it.avgImportance}")
        }
    }

    // ── Toast/Snackbar 메시지 수집 ──────────────────────────────
    LaunchedEffect(Unit) {
        toastMessage.collectLatest { message ->
            Log.d(TAG, "Snackbar 메시지 표시: $message")
            snackbarHostState.showSnackbar(message)
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("기억 관리") },
                navigationIcon = {
                    IconButton(onClick = onNavigateBack) {
                        Icon(
                            imageVector = Icons.AutoMirrored.Filled.ArrowBack,
                            contentDescription = "뒤로"
                        )
                    }
                },
                actions = {
                    IconButton(onClick = {
                        Log.d(TAG, "새로고침 버튼 클릭")
                        onRequestStats()
                        onRequestMemoryList()
                        onRequestProfile()
                    }) {
                        Icon(
                            imageVector = Icons.Default.Refresh,
                            contentDescription = "새로고침"
                        )
                    }
                }
            )
        },
        snackbarHost = { SnackbarHost(snackbarHostState) }
    ) { paddingValues ->
        // 로딩 중일 때 상단에 LinearProgressIndicator 표시
        if (isLoadingState) {
            LinearProgressIndicator(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(paddingValues)
            )
        }

        LazyColumn(
            modifier = Modifier
                .fillMaxSize()
                .padding(paddingValues)
                .padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
            contentPadding = PaddingValues(vertical = 12.dp)
        ) {
            // 섹션 1: 기억 통계
            item {
                MemoryStatsCard(stats = statsState)
            }

            // 섹션 2: 카테고리 필터
            item {
                CategoryFilterChips(
                    selected = selectedCategoryState,
                    onSelect = onSelectCategory
                )
            }

            // 섹션 3: 기억 목록
            item {
                if (isLoadingState) {
                    Box(
                        modifier = Modifier.fillMaxWidth(),
                        contentAlignment = Alignment.Center
                    ) {
                        CircularProgressIndicator()
                    }
                } else {
                    MemoryList(
                        memories = memoriesState,
                        onDelete = onDeleteMemory
                    )
                }
            }

            // 섹션 4: 사용자 프로필
            item {
                UserProfileCard(
                    profile = profileState,
                    onFactDelete = onDeleteProfileFact
                )
            }

            // 섹션 5: 위험 작업 (전체 삭제)
            item {
                DangerZoneSection(
                    onClearMemories = onClearAllMemories,
                    onClearConversations = onClearConversations
                )
            }
        }
    }
}
