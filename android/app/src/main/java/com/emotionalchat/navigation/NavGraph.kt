package com.emotionalchat.navigation

import android.Manifest
import android.content.pm.PackageManager
import android.util.Log
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import com.emotionalchat.ui.cost.CostScreen
import com.emotionalchat.ui.cost.CostScreenPlaceholder
import com.emotionalchat.ui.cost.CostViewModel
import com.emotionalchat.ui.screens.ChatScreen
import com.emotionalchat.ui.screens.DeviceSelectionScreen
import com.emotionalchat.ui.screens.MemoryScreen
import com.emotionalchat.ui.screens.SettingsScreen
import com.emotionalchat.viewmodel.ChatViewModel
import com.emotionalchat.viewmodel.MemoryViewModel
import com.emotionalchat.viewmodel.SettingsViewModel

private const val TAG = "NavGraph"

/**
 * Navigation Compose 라우팅 그래프.
 *
 * - "device_selection" -> DeviceSelectionScreen (시작 화면 - 디바이스 선택)
 * - "chat" -> ChatScreen (채팅 화면)
 * - "settings" -> SettingsScreen (실제 설정 화면)
 * - "memory" -> MemoryScreen (기억 관리 화면)
 */
@Composable
fun NavGraph(
    navController: NavHostController,
    chatViewModel: ChatViewModel,
    settingsViewModel: SettingsViewModel,
    memoryViewModel: MemoryViewModel,
    costViewModel: CostViewModel? = null
) {
    NavHost(
        navController = navController,
        startDestination = "device_selection"
    ) {
        composable("device_selection") {
            DeviceSelectionScreen(
                pairedDevices = chatViewModel.pairedDevices,
                discoveredDevices = chatViewModel.discoveredDevices,
                isDiscovering = chatViewModel.isDiscovering,
                connectionState = chatViewModel.connectionState,
                isBluetoothEnabled = chatViewModel.isBluetoothEnabled,
                onDeviceSelected = { address -> chatViewModel.connect(address) },
                onRefresh = { chatViewModel.loadPairedDevices() },
                onStartScan = chatViewModel::startDeviceScan,
                onStopScan = chatViewModel::stopDeviceScan,
                onConnected = {
                    navController.navigate("chat") {
                        popUpTo("device_selection") { inclusive = true }
                    }
                }
            )
        }

        composable("chat") {
            val context = LocalContext.current

            // RECORD_AUDIO 런타임 권한 요청 런처
            val audioPermissionLauncher = rememberLauncherForActivityResult(
                ActivityResultContracts.RequestPermission()
            ) { granted ->
                if (granted) {
                    Log.i(TAG, "RECORD_AUDIO 권한 승인 → toggleMic() 호출")
                    chatViewModel.toggleMic()
                } else {
                    Log.w(TAG, "RECORD_AUDIO 권한 거부됨")
                }
            }

            ChatScreen(
                messages = chatViewModel.messages,
                connectionState = chatViewModel.connectionState,
                deviceStatus = chatViewModel.deviceStatus,
                effectiveMicEnabled = chatViewModel.effectiveMicEnabled,
                inputText = chatViewModel.inputText,
                pipelinePhase = chatViewModel.pipelinePhase,
                isThinking = chatViewModel.isThinking,
                hasMoreHistory = chatViewModel.hasMoreHistory,
                historyLoading = chatViewModel.historyLoading,
                onInputChange = chatViewModel::updateInputText,
                onSend = chatViewModel::sendMessage,
                onMicToggle = {
                    val micSource = chatViewModel.getCurrentMicSource()
                    Log.i(TAG, "onMicToggle 클릭: micSource='$micSource'")
                    if (micSource == "android") {
                        val hasPermission = ContextCompat.checkSelfPermission(
                            context, Manifest.permission.RECORD_AUDIO
                        ) == PackageManager.PERMISSION_GRANTED
                        Log.i(TAG, "  안드로이드 마이크 모드: RECORD_AUDIO 권한=$hasPermission")
                        if (hasPermission) {
                            chatViewModel.toggleMic()
                        } else {
                            Log.i(TAG, "  RECORD_AUDIO 권한 요청 시작")
                            audioPermissionLauncher.launch(Manifest.permission.RECORD_AUDIO)
                        }
                    } else {
                        Log.i(TAG, "  서버 마이크 모드 → toggleMic() 직접 호출")
                        chatViewModel.toggleMic()
                    }
                },
                onNavigateToSettings = {
                    Log.i(TAG, "설정 화면으로 네비게이션 시작")
                    navController.navigate("settings")
                },
                onLoadMoreHistory = { chatViewModel.loadMoreHistory() },
                onSendImage = { jpeg, text, w, h ->
                    chatViewModel.sendImageMessage(jpeg, text, w, h)
                }
            )
        }

        composable("settings") {
            Log.d(TAG, "settings composable 진입")
            SettingsScreen(
                // 기본 설정 StateFlow
                settings = settingsViewModel.settings,
                saveStatus = settingsViewModel.saveStatus,
                // 기본 설정 콜백
                onSettingChange = { key, value ->
                    if (key == "mic_source") {
                        // BUG-2: 마이크 소스는 저장 버튼 없이 즉시 영속화
                        settingsViewModel.setMicSourceImmediate(value)
                        // UX-5: 이전 모드 자동 비활성화
                        when (value) {
                            "android" -> chatViewModel.stopServerMicIfEnabled()
                            "server"  -> chatViewModel.stopAndroidMicIfRunning()
                        }
                        Log.i(TAG, "마이크 소스 즉시 변경: $value")
                    } else {
                        settingsViewModel.updateSetting(key, value)
                    }
                },
                onSave = {
                    Log.i(TAG, "설정 저장 버튼 클릭")
                    settingsViewModel.saveAllSettings()
                },
                onLoadFromDevice = {
                    Log.i(TAG, "디바이스에서 로드 버튼 클릭")
                    settingsViewModel.loadFromDevice()
                },
                onResetSaveStatus = settingsViewModel::resetSaveStatus,
                onNavigateBack = {
                    Log.i(TAG, "설정 화면 뒤로가기")
                    navController.popBackStack()
                },
                // Wi-Fi StateFlow
                wifiDeviceInfo = settingsViewModel.wifiDeviceInfo,
                wifiNetworks = settingsViewModel.wifiNetworks,
                isWifiScanning = settingsViewModel.isScanning,
                wifiConnectPhase = settingsViewModel.wifiConnectPhase,
                // Wi-Fi 콜백
                onWifiScanClick = {
                    Log.i(TAG, "Wi-Fi 스캔 버튼 클릭 → requestWifiScan() 호출")
                    settingsViewModel.requestWifiScan()
                },
                onWifiNetworkClick = { ssid, password ->
                    Log.i(TAG, "Wi-Fi 네트워크 선택: ssid='$ssid' → connectToWifi() 호출")
                    settingsViewModel.connectToWifi(ssid, password)
                },
                onWifiConnectDismiss = {
                    Log.d(TAG, "Wi-Fi 연결 다이얼로그 닫기")
                    settingsViewModel.resetWifiConnectPhase()
                },
                onNavigateToMemory = {
                    Log.i(TAG, "기억 관리 화면으로 네비게이션 시작")
                    navController.navigate("memory")
                },
                onCostStatsClick = {
                    Log.i(TAG, "비용 통계 화면으로 네비게이션 시작")
                    navController.navigate("cost")
                },
                resetPairingState = settingsViewModel.resetPairingState,
                onResetPairingClick = {
                    Log.i(TAG, "페어링 초기화 버튼 클릭 → settingsViewModel.resetPairing()")
                    settingsViewModel.resetPairing()
                },
            )

            // 페어링 리셋 완료 → 디바이스 선택 화면으로 자동 이동 (back stack 클리어)
            val resetState by settingsViewModel.resetPairingState.collectAsState()
            LaunchedEffect(resetState) {
                if (resetState is com.emotionalchat.viewmodel.ResetPairingState.Done) {
                    Log.i(TAG, "페어링 리셋 완료 — DeviceSelection으로 이동 (popUpTo)")
                    settingsViewModel.resetResetPairingState()
                    navController.navigate("device_selection") {
                        popUpTo(navController.graph.startDestinationId) { inclusive = true }
                        launchSingleTop = true
                    }
                }
            }
        }

        composable("cost") {
            Log.d(TAG, "cost composable 진입")
            val vm = costViewModel
            if (vm != null) {
                CostScreen(
                    viewModel = vm,
                    onNavigateBack = {
                        Log.i(TAG, "비용 통계 화면 뒤로가기")
                        navController.popBackStack()
                    }
                )
            } else {
                Log.w(TAG, "CostViewModel 미주입 → placeholder 사용")
                CostScreenPlaceholder(
                    onNavigateBack = {
                        Log.i(TAG, "비용 통계 화면 뒤로가기")
                        navController.popBackStack()
                    }
                )
            }
        }

        composable("memory") {
            Log.d(TAG, "memory composable 진입")
            MemoryScreen(
                memories = memoryViewModel.memories,
                stats = memoryViewModel.stats,
                profile = memoryViewModel.profile,
                isLoading = memoryViewModel.isLoading,
                selectedCategory = memoryViewModel.selectedCategory,
                toastMessage = memoryViewModel.toastMessage,
                onRequestMemoryList = { memoryViewModel.requestMemoryList() },
                onSelectCategory = { memoryViewModel.selectCategory(it) },
                onDeleteMemory = { memoryViewModel.deleteMemory(it) },
                onClearAllMemories = { memoryViewModel.clearAllMemories() },
                onClearConversations = { memoryViewModel.clearConversations() },
                onRequestProfile = { memoryViewModel.requestProfile() },
                onDeleteProfileFact = { fact, cat -> memoryViewModel.deleteProfileFact(fact, cat) },
                onRequestStats = { memoryViewModel.requestStats() },
                onNavigateBack = {
                    Log.i(TAG, "기억 관리 화면 뒤로가기")
                    navController.popBackStack()
                }
            )
        }
    }
}
