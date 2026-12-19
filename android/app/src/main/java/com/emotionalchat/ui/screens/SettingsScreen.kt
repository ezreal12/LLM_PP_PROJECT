package com.emotionalchat.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Storage
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExposedDropdownMenuBox
import androidx.compose.material3.ExposedDropdownMenuDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Slider
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import com.emotionalchat.data.model.AppSettings
import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.LlmModelOptions
import com.emotionalchat.data.model.WifiNetwork
import android.util.Log
import com.emotionalchat.viewmodel.SaveStatus
import com.emotionalchat.viewmodel.WifiConnectPhase
import kotlinx.coroutines.flow.StateFlow

private const val TAG = "SettingsScreen"

/**
 * 설정 화면 - Stateless Composable.
 * 네트워크, 캐릭터, API, 대화 설정을 관리한다.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsScreen(
    // 기본 설정 StateFlow
    settings: StateFlow<AppSettings>,
    saveStatus: StateFlow<SaveStatus>,
    // 기본 설정 콜백
    onSettingChange: (String, String) -> Unit,
    onSave: () -> Unit,
    onLoadFromDevice: () -> Unit,
    onResetSaveStatus: () -> Unit,
    onNavigateBack: () -> Unit,
    onNavigateToMemory: () -> Unit,
    onCostStatsClick: () -> Unit,
    // Wi-Fi StateFlow
    wifiDeviceInfo: StateFlow<IncomingMessage.WifiDeviceInfo?>,
    wifiNetworks: StateFlow<List<WifiNetwork>>,
    isWifiScanning: StateFlow<Boolean>,
    wifiConnectPhase: StateFlow<WifiConnectPhase?>,
    // Wi-Fi 콜백
    onWifiScanClick: () -> Unit,
    onWifiNetworkClick: (ssid: String, password: String) -> Unit,
    onWifiConnectDismiss: () -> Unit,
    // 페어링 리셋 (비대칭 페어링 비상 회복)
    resetPairingState: StateFlow<com.emotionalchat.viewmodel.ResetPairingState>,
    onResetPairingClick: () -> Unit,
) {
    // StateFlow 수집
    val currentSettings by settings.collectAsState()
    val currentSaveStatus by saveStatus.collectAsState()
    val deviceInfo by wifiDeviceInfo.collectAsState()
    val networks by wifiNetworks.collectAsState()
    val isScanning by isWifiScanning.collectAsState()
    val connectPhase by wifiConnectPhase.collectAsState()
    val resetState by resetPairingState.collectAsState()
    val snackbarHostState = remember { SnackbarHostState() }
    var selectedNetwork by remember { mutableStateOf<WifiNetwork?>(null) }
    var showConnectDialog by remember { mutableStateOf(false) }
    var showResetPairingDialog by remember { mutableStateOf(false) }

    // 화면 진입 로깅
    LaunchedEffect(Unit) {
        Log.i(TAG, "SettingsScreen 진입 — isScanning=$isScanning, networks=${networks.size}개, deviceInfo=${deviceInfo != null}")
    }

    // isScanning 상태 변화 추적
    LaunchedEffect(isScanning) {
        Log.d(TAG, "isScanning 상태 변화: $isScanning")
    }

    // networks 변화 추적
    LaunchedEffect(networks) {
        Log.d(TAG, "networks 변화: ${networks.size}개 네트워크")
    }

    // SaveStatus에 따른 Snackbar 표시
    LaunchedEffect(currentSaveStatus) {
        when (currentSaveStatus) {
            SaveStatus.SUCCESS -> {
                snackbarHostState.showSnackbar("설정이 저장되었습니다")
                onResetSaveStatus()
            }
            SaveStatus.ERROR -> {
                snackbarHostState.showSnackbar("설정 저장에 실패했습니다")
                onResetSaveStatus()
            }
            else -> { /* IDLE, SAVING - 아무 것도 안 함 */ }
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("설정") },
                navigationIcon = {
                    IconButton(onClick = onNavigateBack) {
                        Icon(
                            imageVector = Icons.AutoMirrored.Filled.ArrowBack,
                            contentDescription = "뒤로 가기"
                        )
                    }
                }
            )
        },
        snackbarHost = { SnackbarHost(snackbarHostState) }
    ) { paddingValues ->
        LazyColumn(
            modifier = Modifier
                .fillMaxSize()
                .padding(paddingValues)
                .padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp)
        ) {
            // 섹션 0: 마이크 소스 선택
            item {
                SettingsSection(title = "마이크 소스") {
                    val micSource = currentSettings.micSource

                    Row(verticalAlignment = Alignment.CenterVertically) {
                        RadioButton(
                            selected = micSource == "server",
                            onClick = { onSettingChange("mic_source", "server") }
                        )
                        Text("서버 마이크", modifier = Modifier.padding(start = 8.dp))
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        RadioButton(
                            selected = micSource == "android",
                            onClick = { onSettingChange("mic_source", "android") }
                        )
                        Text("안드로이드 마이크", modifier = Modifier.padding(start = 8.dp))
                    }

                    if (micSource == "android") {
                        Text(
                            text = "안드로이드 기기의 마이크로 음성 채팅합니다.\n마이크 권한이 필요합니다.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.padding(top = 4.dp)
                        )
                    }
                }
            }

            // 섹션 1: 네트워크 (Wi-Fi 관리 전체 UI)
            item {
                SettingsSection(title = "네트워크") {
                    // Wi-Fi 연결 진행 상황 (진행 중일 때만)
                    connectPhase?.let { phase ->
                        WifiConnectProgress(connectPhase = phase)
                        Spacer(modifier = Modifier.height(12.dp))
                    }

                    // RPi 현재 Wi-Fi 상태
                    WifiStatusCard(deviceInfo = deviceInfo)
                    Spacer(modifier = Modifier.height(12.dp))

                    // 스캔 버튼
                    WifiScanButton(
                        isScanning = isScanning,
                        onScanClick = onWifiScanClick
                    )

                    // 스캔 결과 목록
                    if (networks.isNotEmpty()) {
                        Spacer(modifier = Modifier.height(12.dp))
                        WifiNetworkList(
                            networks = networks,
                            onNetworkClick = { network ->
                                selectedNetwork = network
                                showConnectDialog = true
                            }
                        )
                    }
                }
            }

            // 섹션 2: 캐릭터
            item {
                SettingsSection(title = "캐릭터") {
                    SettingsTextField(
                        label = "캐릭터 이름",
                        value = currentSettings.characterName,
                        onValueChange = { onSettingChange("character_name", it) }
                    )
                    SettingsTextField(
                        label = "사용자 닉네임",
                        value = currentSettings.userNickname,
                        onValueChange = { onSettingChange("user_nickname", it) }
                    )
                }
            }

            // 섹션 3: API 설정
            item {
                SettingsSection(title = "API 설정") {
                    SettingsTextField(
                        label = "OpenRouter API 키",
                        value = currentSettings.openrouterApiKey,
                        onValueChange = { onSettingChange("openrouter_api_key", it) },
                        isPassword = true
                    )
                    LlmModelDropdown(
                        selectedId = currentSettings.llmModel,
                        onChange = { onSettingChange("llm_model", it) },
                    )
                    SettingsTextField(
                        label = "OpenAI API 키 (STT용)",
                        value = currentSettings.openaiApiKey,
                        onValueChange = { onSettingChange("openai_api_key", it) },
                        isPassword = true
                    )
                    SettingsTextField(
                        label = "Gemini API 키 (TTS용)",
                        value = currentSettings.geminiApiKey,
                        onValueChange = { onSettingChange("gemini_api_key", it) },
                        isPassword = true
                    )
                    SettingsTextField(
                        label = "TTS 음성 이름",
                        value = currentSettings.ttsVoiceName,
                        onValueChange = { onSettingChange("tts_voice_name", it) }
                    )
                }
            }

            // 섹션 4: AI 모델
            item {
                SettingsSection(title = "AI 모델") {
                    SettingsSliderRow(
                        label = "창의성 (Temperature)",
                        value = currentSettings.llmTemperature,
                        valueRange = 0.0f..1.0f,
                        steps = 9,
                        valueLabel = String.format("%.1f", currentSettings.llmTemperature),
                        onValueChange = {
                            val rounded = Math.round(it * 10f) / 10f
                            onSettingChange("llm_temperature", rounded.toString())
                        }
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    SettingsTextField(
                        label = "최대 응답 길이",
                        value = currentSettings.llmMaxTokens.toString(),
                        onValueChange = { newValue ->
                            newValue.toIntOrNull()?.let {
                                onSettingChange("llm_max_tokens", it.toString())
                            }
                        },
                        keyboardType = KeyboardType.Number
                    )
                }
            }

            // 섹션 5: 음성 합성 (TTS)
            item {
                SettingsSection(title = "음성 합성 (TTS)") {
                    SettingsTextField(
                        label = "TTS 모델",
                        value = currentSettings.ttsModel,
                        onValueChange = { onSettingChange("tts_model", it) }
                    )
                    SettingsTextField(
                        label = "기본 음성 스타일",
                        value = currentSettings.ttsDefaultStyle,
                        onValueChange = { onSettingChange("tts_default_style", it) }
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    SettingsSliderRow(
                        label = "TTS 속도",
                        value = currentSettings.ttsSpeed,
                        valueRange = 0.5f..2.0f,
                        steps = 14,
                        valueLabel = String.format("%.1f", currentSettings.ttsSpeed),
                        onValueChange = {
                            val rounded = Math.round(it * 10f) / 10f
                            onSettingChange("tts_speed", rounded.toString())
                        }
                    )
                }
            }

            // 섹션 6: 음성 인식 (STT)
            item {
                SettingsSection(title = "음성 인식 (STT)") {
                    SettingsTextField(
                        label = "인식 언어",
                        value = currentSettings.sttLanguage,
                        onValueChange = { onSettingChange("stt_language", it) }
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    SettingsSliderRow(
                        label = "VAD 민감도",
                        value = currentSettings.sttVadAggressiveness.toFloat(),
                        valueRange = 0f..3f,
                        steps = 2,
                        valueLabel = "${currentSettings.sttVadAggressiveness}",
                        onValueChange = {
                            onSettingChange("stt_vad_aggressiveness", it.toInt().toString())
                        }
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    SettingsSliderRow(
                        label = "무음 판단 시간",
                        value = currentSettings.sttSilenceThresholdMs.toFloat(),
                        valueRange = 300f..2000f,
                        steps = 16,
                        valueLabel = "${currentSettings.sttSilenceThresholdMs}ms",
                        onValueChange = {
                            onSettingChange("stt_silence_threshold_ms", it.toInt().toString())
                        }
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    SettingsSliderRow(
                        label = "최대 녹음 시간",
                        value = currentSettings.sttMaxRecordingSeconds.toFloat(),
                        valueRange = 5f..120f,
                        steps = 22,
                        valueLabel = "${currentSettings.sttMaxRecordingSeconds}초",
                        onValueChange = {
                            onSettingChange("stt_max_recording_seconds", it.toInt().toString())
                        }
                    )
                }
            }

            // 섹션 7: 대화 설정
            item {
                SettingsSection(title = "대화 설정") {
                    SettingsSwitchRow(
                        label = "선제 대화",
                        checked = currentSettings.proactiveTalkEnabled,
                        onCheckedChange = {
                            onSettingChange("proactive_talk_enabled", it.toString())
                        }
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    SettingsSliderRow(
                        label = "침묵 타임아웃",
                        value = currentSettings.silenceTimeout.toFloat(),
                        valueRange = 10f..300f,
                        steps = 28,
                        valueLabel = "${currentSettings.silenceTimeout}초",
                        onValueChange = {
                            onSettingChange("silence_timeout", it.toInt().toString())
                        }
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    SettingsSliderRow(
                        label = "선제 대화 최소 대기",
                        value = currentSettings.proactiveTalkMinDelay.toFloat(),
                        valueRange = 10f..300f,
                        steps = 28,
                        valueLabel = "${currentSettings.proactiveTalkMinDelay}초",
                        onValueChange = {
                            onSettingChange("proactive_talk_min_delay", it.toInt().toString())
                        }
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    SettingsSliderRow(
                        label = "선제 대화 최대 대기",
                        value = currentSettings.proactiveTalkMaxDelay.toFloat(),
                        valueRange = 30f..600f,
                        steps = 56,
                        valueLabel = "${currentSettings.proactiveTalkMaxDelay}초",
                        onValueChange = {
                            onSettingChange("proactive_talk_max_delay", it.toInt().toString())
                        }
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    SettingsSliderRow(
                        label = "단기 기억 대화 수",
                        value = currentSettings.contextWindowSize.toFloat(),
                        valueRange = 5f..50f,
                        steps = 44,
                        valueLabel = "${currentSettings.contextWindowSize}",
                        onValueChange = {
                            onSettingChange("context_window_size", it.toInt().toString())
                        }
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    SettingsSliderRow(
                        label = "기억 추출 주기",
                        value = currentSettings.memoryExtractionInterval.toFloat(),
                        valueRange = 3f..20f,
                        steps = 16,
                        valueLabel = "${currentSettings.memoryExtractionInterval}턴",
                        onValueChange = {
                            onSettingChange("memory_extraction_interval", it.toInt().toString())
                        }
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    SettingsSliderRow(
                        label = "캐릭터 진화 주기",
                        value = currentSettings.evolutionInterval.toFloat(),
                        valueRange = 5f..50f,
                        steps = 44,
                        valueLabel = "${currentSettings.evolutionInterval}턴",
                        onValueChange = {
                            onSettingChange("evolution_interval", it.toInt().toString())
                        }
                    )
                }
            }

            // 섹션 8: 기억 관리
            item {
                SettingsSection(title = "기억 관리") {
                    OutlinedButton(
                        onClick = onNavigateToMemory,
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Icon(Icons.Default.Storage, contentDescription = null)
                        Spacer(modifier = Modifier.width(8.dp))
                        Text("기억 관리 화면 열기")
                    }
                }
            }

            // 섹션 8.5: 비용 통계 진입점
            item {
                SettingsSection(title = "비용 통계") {
                    OutlinedButton(
                        onClick = onCostStatsClick,
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Text("⚡ 비용 통계 보기")
                    }
                }
            }

            // 섹션 9: 저장 / 디바이스에서 로드 버튼
            item {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(12.dp)
                ) {
                    Button(
                        onClick = onSave,
                        enabled = currentSaveStatus != SaveStatus.SAVING,
                        modifier = Modifier.weight(1f)
                    ) {
                        Text(
                            if (currentSaveStatus == SaveStatus.SAVING) "저장 중..."
                            else "저장"
                        )
                    }
                    OutlinedButton(
                        onClick = onLoadFromDevice,
                        modifier = Modifier.weight(1f)
                    ) {
                        Text("디바이스에서 로드")
                    }
                }
            }

            // ── 고급/위험 영역: 페어링 리셋 ─────────────────────
            item {
                SettingsSection(title = "고급 — 블루투스 페어링") {
                    Text(
                        text = "RPi와 폰 양쪽의 페어링 정보를 모두 삭제합니다. " +
                            "BT 연결 문제(예: \"안 보임\", \"인증 실패\")가 반복될 때만 사용하세요. " +
                            "리셋 후 디바이스 선택 화면에서 다시 페어링이 필요합니다.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(bottom = 8.dp)
                    )
                    Button(
                        onClick = {
                            Log.i(TAG, "페어링 초기화 버튼 클릭 → 다이얼로그 표시")
                            showResetPairingDialog = true
                        },
                        enabled = resetState is com.emotionalchat.viewmodel.ResetPairingState.Idle,
                        colors = ButtonDefaults.buttonColors(
                            containerColor = MaterialTheme.colorScheme.errorContainer,
                            contentColor = MaterialTheme.colorScheme.onErrorContainer
                        ),
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        val label = when (resetState) {
                            is com.emotionalchat.viewmodel.ResetPairingState.Sending ->
                                "서버에 요청 송신 중..."
                            is com.emotionalchat.viewmodel.ResetPairingState.RemovingBond ->
                                "폰 측 페어링 해제 중..."
                            is com.emotionalchat.viewmodel.ResetPairingState.Done ->
                                "완료 — 디바이스 선택으로 이동..."
                            else -> "페어링 초기화"
                        }
                        Text(label)
                    }
                }
            }

            // 하단 여백
            item {
                Spacer(modifier = Modifier.height(32.dp))
            }
        }

        // Wi-Fi 연결 다이얼로그 (네트워크 선택 시 표시)
        if (showConnectDialog && selectedNetwork != null) {
            WifiConnectDialog(
                network = selectedNetwork!!,
                onConfirm = { password ->
                    onWifiNetworkClick(selectedNetwork!!.ssid, password)
                    showConnectDialog = false
                    selectedNetwork = null
                },
                onDismiss = {
                    showConnectDialog = false
                    selectedNetwork = null
                    onWifiConnectDismiss()
                }
            )
        }

        // 페어링 리셋 확인 다이얼로그
        if (showResetPairingDialog) {
            AlertDialog(
                onDismissRequest = { showResetPairingDialog = false },
                title = { Text("페어링 초기화") },
                text = {
                    Text(
                        "RPi와 폰 양쪽의 페어링 정보가 모두 삭제됩니다.\n\n" +
                            "이후 디바이스 선택 화면에서 다시 페어링해야 합니다.\n\n" +
                            "정말 초기화할까요?"
                    )
                },
                confirmButton = {
                    TextButton(
                        onClick = {
                            Log.i(TAG, "페어링 초기화 다이얼로그 — 확인")
                            showResetPairingDialog = false
                            onResetPairingClick()
                        },
                        colors = ButtonDefaults.textButtonColors(
                            contentColor = MaterialTheme.colorScheme.error
                        )
                    ) { Text("초기화") }
                },
                dismissButton = {
                    TextButton(onClick = { showResetPairingDialog = false }) {
                        Text("취소")
                    }
                }
            )
        }
    }
}

/**
 * 설정 섹션 카드.
 * 제목과 내용을 카드 형태로 감싼다.
 */
@Composable
private fun SettingsSection(
    title: String,
    content: @Composable () -> Unit
) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.3f)
        )
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(
                text = title,
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.primary
            )
            Spacer(modifier = Modifier.height(12.dp))
            content()
        }
    }
}

/**
 * 설정 텍스트 입력 필드.
 */
@Composable
private fun SettingsTextField(
    label: String,
    value: String,
    onValueChange: (String) -> Unit,
    isPassword: Boolean = false,
    keyboardType: KeyboardType = KeyboardType.Text
) {
    OutlinedTextField(
        value = value,
        onValueChange = onValueChange,
        label = { Text(label) },
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp),
        singleLine = true,
        visualTransformation = if (isPassword) PasswordVisualTransformation()
            else VisualTransformation.None,
        keyboardOptions = KeyboardOptions(keyboardType = keyboardType)
    )
}

/**
 * 설정 스위치 행.
 * 라벨과 ON/OFF 스위치를 가로로 배치한다.
 */
@Composable
private fun SettingsSwitchRow(
    label: String,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.bodyLarge
        )
        Switch(
            checked = checked,
            onCheckedChange = onCheckedChange
        )
    }
}

/**
 * 설정 슬라이더 행.
 * 라벨, 현재 값, 슬라이더를 세로로 배치한다.
 */
@Composable
private fun SettingsSliderRow(
    label: String,
    value: Float,
    valueRange: ClosedFloatingPointRange<Float>,
    steps: Int,
    valueLabel: String,
    onValueChange: (Float) -> Unit
) {
    Column(modifier = Modifier.fillMaxWidth()) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text(
                text = label,
                style = MaterialTheme.typography.bodyLarge
            )
            Text(
                text = valueLabel,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.primary
            )
        }
        Slider(
            value = value,
            onValueChange = onValueChange,
            valueRange = valueRange,
            steps = steps,
            modifier = Modifier.fillMaxWidth()
        )
    }
}

/**
 * LLM 모델 드롭다운 (Material3 ExposedDropdownMenuBox 기반).
 *
 * LlmModelOptions.ALL 의 모델 목록을 표시하며, 선택 시 onChange 콜백으로 모델 ID를 전달한다.
 * 알 수 없는 모델 ID 가 들어와도 ID를 그대로 라벨로 표시한다 (예: 서버에서 받아온 신규 모델).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun LlmModelDropdown(
    selectedId: String,
    onChange: (String) -> Unit,
) {
    var expanded by remember { mutableStateOf(false) }
    val current = LlmModelOptions.findById(selectedId)
        ?: LlmModelOptions.Option(selectedId, selectedId, false)

    ExposedDropdownMenuBox(
        expanded = expanded,
        onExpandedChange = { expanded = it },
    ) {
        OutlinedTextField(
            value = current.label,
            onValueChange = {},
            readOnly = true,
            label = { Text("LLM 모델") },
            trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded = expanded) },
            modifier = Modifier
                .menuAnchor()
                .fillMaxWidth()
                .padding(vertical = 4.dp),
        )
        ExposedDropdownMenu(
            expanded = expanded,
            onDismissRequest = { expanded = false },
        ) {
            LlmModelOptions.ALL.forEach { opt ->
                DropdownMenuItem(
                    text = {
                        Column {
                            Text(opt.label)
                            Text(
                                text = opt.id,
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    },
                    onClick = {
                        onChange(opt.id)
                        expanded = false
                    },
                )
            }
        }
    }
}
