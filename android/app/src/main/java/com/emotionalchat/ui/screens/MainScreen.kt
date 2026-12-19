package com.emotionalchat.ui.screens

import androidx.compose.runtime.Composable
import androidx.navigation.compose.rememberNavController
import com.emotionalchat.navigation.NavGraph
import com.emotionalchat.ui.cost.CostViewModel
import com.emotionalchat.viewmodel.ChatViewModel
import com.emotionalchat.viewmodel.MemoryViewModel
import com.emotionalchat.viewmodel.SettingsViewModel

/**
 * 앱의 최상위 화면.
 * NavGraph를 호스팅하고 ViewModel들을 전달한다.
 */
@Composable
fun MainScreen(
    chatViewModel: ChatViewModel,
    settingsViewModel: SettingsViewModel,
    memoryViewModel: MemoryViewModel,
    costViewModel: CostViewModel? = null
) {
    val navController = rememberNavController()

    NavGraph(
        navController = navController,
        chatViewModel = chatViewModel,
        settingsViewModel = settingsViewModel,
        memoryViewModel = memoryViewModel,
        costViewModel = costViewModel
    )
}
