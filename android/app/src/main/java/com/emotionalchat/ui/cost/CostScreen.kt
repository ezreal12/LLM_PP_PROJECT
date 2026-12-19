package com.emotionalchat.ui.cost

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier

/**
 * 비용 통계 화면.
 *
 * - 두 개의 탭: 통계 / 내역
 * - 우측 상단: 새로고침 버튼
 * - 우측 하단 FAB: "내역 초기화" → AlertDialog → viewModel.clearAll()
 * - 로딩: 상단 LinearProgressIndicator
 * - 에러/clearMessage: Snackbar
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun CostScreen(
    viewModel: CostViewModel,
    onNavigateBack: () -> Unit
) {
    val uiState by viewModel.uiState.collectAsState()
    val snackbarHostState = remember { SnackbarHostState() }

    var selectedTab by rememberSaveable { mutableIntStateOf(0) }
    var showClearDialog by remember { mutableStateOf(false) }

    LaunchedEffect(Unit) {
        viewModel.loadInitial()
    }

    // 에러 Snackbar
    LaunchedEffect(uiState.error) {
        val msg = uiState.error
        if (msg != null) {
            snackbarHostState.showSnackbar(msg)
            viewModel.acknowledgeError()
        }
    }
    // clearMessage Snackbar
    LaunchedEffect(uiState.clearMessage) {
        val msg = uiState.clearMessage
        if (msg != null) {
            snackbarHostState.showSnackbar(msg)
            viewModel.acknowledgeClearMessage()
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("비용 통계") },
                navigationIcon = {
                    IconButton(onClick = onNavigateBack) {
                        Icon(
                            imageVector = Icons.AutoMirrored.Filled.ArrowBack,
                            contentDescription = "뒤로 가기"
                        )
                    }
                },
                actions = {
                    IconButton(onClick = { viewModel.refresh() }) {
                        Icon(
                            imageVector = Icons.Filled.Refresh,
                            contentDescription = "새로고침"
                        )
                    }
                }
            )
        },
        snackbarHost = { SnackbarHost(hostState = snackbarHostState) },
        floatingActionButton = {
            ExtendedFloatingActionButton(
                onClick = { showClearDialog = true },
                icon = {
                    Icon(
                        imageVector = Icons.Filled.Delete,
                        contentDescription = "내역 초기화"
                    )
                },
                text = { Text("내역 초기화") }
            )
        }
    ) { paddingValues ->
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(paddingValues)
        ) {
            Column(
                modifier = Modifier.fillMaxSize()
            ) {
                if (uiState.isLoading) {
                    LinearProgressIndicator(
                        modifier = Modifier.fillMaxWidth()
                    )
                }
                TabRow(selectedTabIndex = selectedTab) {
                    Tab(
                        selected = selectedTab == 0,
                        onClick = { selectedTab = 0 },
                        text = { Text("통계") }
                    )
                    Tab(
                        selected = selectedTab == 1,
                        onClick = { selectedTab = 1 },
                        text = { Text("내역") }
                    )
                }
                when (selectedTab) {
                    0 -> CostSummaryTab(
                        summary = uiState.summary,
                        modifier = Modifier.fillMaxSize()
                    )
                    else -> CostHistoryTab(
                        uiState = uiState,
                        onPageChange = viewModel::goToPage,
                        modifier = Modifier.fillMaxSize()
                    )
                }
            }
        }
    }

    if (showClearDialog) {
        AlertDialog(
            onDismissRequest = { showClearDialog = false },
            title = { Text("비용 기록 초기화") },
            text = {
                Text("모든 비용 기록이 삭제됩니다. 이 동작은 되돌릴 수 없습니다. 계속하시겠습니까?")
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        showClearDialog = false
                        viewModel.clearAll()
                    }
                ) {
                    Text("초기화")
                }
            },
            dismissButton = {
                TextButton(onClick = { showClearDialog = false }) {
                    Text("취소")
                }
            }
        )
    }

}
