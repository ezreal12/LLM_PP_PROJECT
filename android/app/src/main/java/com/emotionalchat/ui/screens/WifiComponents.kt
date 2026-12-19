package com.emotionalchat.ui.screens

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Error
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.LockOpen
import androidx.compose.material.icons.filled.NetworkWifi
import androidx.compose.material.icons.filled.NetworkWifi1Bar
import androidx.compose.material.icons.filled.NetworkWifi2Bar
import androidx.compose.material.icons.filled.NetworkWifi3Bar
import androidx.compose.material.icons.filled.SignalWifiOff
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material.icons.filled.VisibilityOff
import androidx.compose.material.icons.filled.Wifi
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ElevatedCard
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SuggestionChip
import androidx.compose.material3.SuggestionChipDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.WifiNetwork
import com.emotionalchat.ui.theme.StatusConnected
import com.emotionalchat.ui.theme.StatusSuccessDark
import com.emotionalchat.ui.theme.StatusSuccessSubtext
import com.emotionalchat.viewmodel.WifiConnectPhase

/** WifiConnectPhase의 phase 문자열 -> 한국어 변환 */
internal fun phaseToKorean(phase: String): String = when (phase) {
    "scanning"         -> "Wi-Fi 스캔 중..."
    "connecting"       -> "연결 중..."
    "authenticating"   -> "인증 중..."
    "obtaining_ip"     -> "IP 주소 획득 중..."
    "testing_internet" -> "인터넷 연결 테스트 중..."
    "connected"        -> "연결 완료"
    "failed"           -> "연결 실패"
    "disconnected"     -> "연결 해제됨"
    else               -> phase
}

/** 에러 코드 -> 한국어 설명 변환 */
internal fun errorCodeToKorean(code: String): String = when (code) {
    "WRONG_PASSWORD"        -> "비밀번호가 올바르지 않습니다"
    "SSID_NOT_FOUND"        -> "해당 Wi-Fi 네트워크를 찾을 수 없습니다"
    "TIMEOUT"               -> "연결 시간이 초과되었습니다 (30초)"
    "DHCP_FAILED"           -> "IP 주소를 획득하지 못했습니다"
    "AUTH_FAILED"           -> "인증에 실패했습니다"
    "INTERNET_UNAVAILABLE"  -> "Wi-Fi에 연결되었으나 인터넷이 불가능합니다"
    "REQUEST_REJECTED"      -> "연결 요청이 거부되었습니다"
    "UNKNOWN"               -> "알 수 없는 오류가 발생했습니다"
    else                    -> code
}

/** dBm 신호 강도 -> 1~4 바 수치 변환 */
internal fun signalToBar(signal: Int): Int = when {
    signal >= -60 -> 4
    signal >= -70 -> 3
    signal >= -80 -> 2
    else          -> 1
}

/** 신호 막대 수(1~4)에 따른 아이콘 표시 */
@Composable
internal fun SignalIcon(bars: Int, modifier: Modifier = Modifier) {
    val icon = when (bars) {
        1    -> Icons.Filled.NetworkWifi1Bar
        2    -> Icons.Filled.NetworkWifi2Bar
        3    -> Icons.Filled.NetworkWifi3Bar
        else -> Icons.Filled.NetworkWifi
    }
    Icon(
        imageVector = icon,
        contentDescription = "신호 강도 ${bars}칸",
        tint = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = modifier.size(20.dp)
    )
}

/**
 * RPi의 현재 Wi-Fi 상태를 표시하는 카드.
 * [deviceInfo]가 null이면 "정보 수신 전" 안내 텍스트를 표시한다.
 */
@Composable
fun WifiStatusCard(
    deviceInfo: IncomingMessage.WifiDeviceInfo?,
    modifier: Modifier = Modifier
) {
    ElevatedCard(
        modifier = modifier.fillMaxWidth(),
        colors = CardDefaults.elevatedCardColors(
            containerColor = MaterialTheme.colorScheme.secondaryContainer
        )
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(
                text = "RPi 현재 Wi-Fi 상태",
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.7f)
            )
            Spacer(modifier = Modifier.height(8.dp))
            if (deviceInfo == null) {
                Text(
                    text = "블루투스 연결 후 정보가 표시됩니다",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.5f)
                )
                return@Column
            }
            if (deviceInfo.hostname.isNotBlank()) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        text = "호스트명",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.6f),
                        modifier = Modifier.width(72.dp)
                    )
                    Text(
                        text = deviceInfo.hostname,
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = FontWeight.SemiBold,
                        color = MaterialTheme.colorScheme.onSecondaryContainer
                    )
                }
                Spacer(modifier = Modifier.height(4.dp))
            }
            if (!deviceInfo.wifiConnected) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    Icon(Icons.Filled.SignalWifiOff, null, tint = MaterialTheme.colorScheme.error, modifier = Modifier.size(20.dp))
                    Text("연결 안됨", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error)
                }
                return@Column
            }
            val bars = signalToBar(deviceInfo.signal)
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.weight(1f)) {
                    Icon(Icons.Filled.Wifi, null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(20.dp))
                    Text(
                        text = deviceInfo.ssid.ifBlank { "알 수 없음" },
                        style = MaterialTheme.typography.bodyLarge,
                        fontWeight = FontWeight.Bold,
                        color = MaterialTheme.colorScheme.onSecondaryContainer
                    )
                }
                SignalIcon(bars = bars)
            }
            Spacer(modifier = Modifier.height(6.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                if (deviceInfo.ip.isNotBlank()) {
                    Text(deviceInfo.ip, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.7f))
                }
                if (deviceInfo.frequency.isNotBlank()) {
                    SuggestionChip(
                        onClick = { /* Read-only display, not clickable */ },
                        enabled = false,
                        label = { Text(deviceInfo.frequency, style = MaterialTheme.typography.labelSmall) },
                        colors = SuggestionChipDefaults.suggestionChipColors(
                            containerColor = if (deviceInfo.frequency == "5GHz") MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceVariant
                        )
                    )
                }
                if (deviceInfo.security.isNotBlank()) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(2.dp)) {
                        Icon(
                            imageVector = if (deviceInfo.security == "open") Icons.Filled.LockOpen else Icons.Filled.Lock,
                            contentDescription = null, modifier = Modifier.size(14.dp),
                            tint = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.6f)
                        )
                        Text(deviceInfo.security, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.6f))
                    }
                }
            }
        }
    }
}

/** Wi-Fi 스캔 버튼. [isScanning]이 true일 때 로딩 인디케이터로 대체된다. */
@Composable
fun WifiScanButton(isScanning: Boolean, onScanClick: () -> Unit, modifier: Modifier = Modifier) {
    Button(onClick = onScanClick, enabled = !isScanning, modifier = modifier.fillMaxWidth()) {
        if (isScanning) {
            CircularProgressIndicator(modifier = Modifier.size(18.dp), strokeWidth = 2.dp, color = MaterialTheme.colorScheme.onPrimary)
            Spacer(modifier = Modifier.width(8.dp))
            Text("스캔 중...")
        } else {
            Icon(Icons.Filled.Wifi, null, modifier = Modifier.size(18.dp))
            Spacer(modifier = Modifier.width(8.dp))
            Text("Wi-Fi 스캔")
        }
    }
}

/** 스캔된 Wi-Fi 네트워크 목록. [networks]가 비어있으면 아무것도 렌더링하지 않는다. */
@Composable
fun WifiNetworkList(networks: List<WifiNetwork>, onNetworkClick: (WifiNetwork) -> Unit, modifier: Modifier = Modifier) {
    if (networks.isEmpty()) return
    Column(modifier = modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("주변 네트워크 (${networks.size}개)", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        networks.forEach { network ->
            WifiNetworkCard(network = network, onClick = { onNetworkClick(network) })
        }
    }
}

/** 개별 Wi-Fi 네트워크 카드. 탭하면 [onClick]을 호출한다. */
@Composable
fun WifiNetworkCard(network: WifiNetwork, onClick: () -> Unit, modifier: Modifier = Modifier) {
    Card(
        modifier = modifier.fillMaxWidth().clickable(onClick = onClick),
        colors = CardDefaults.cardColors(
            containerColor = if (network.connected) MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.4f) else MaterialTheme.colorScheme.surface
        ),
        elevation = CardDefaults.cardElevation(defaultElevation = 1.dp)
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.weight(1f)) {
                SignalIcon(bars = network.signalBars)
                Column {
                    Text(network.ssid, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.onSurface)
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                        SuggestionChip(
                            onClick = { /* Read-only display, not clickable */ },
                            enabled = false,
                            label = { Text(network.frequency.ifBlank { "-" }, style = MaterialTheme.typography.labelSmall) },
                            colors = SuggestionChipDefaults.suggestionChipColors(
                                containerColor = if (network.frequency == "5GHz") MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceVariant
                            )
                        )
                        Icon(
                            imageVector = if (network.security == "open") Icons.Filled.LockOpen else Icons.Filled.Lock,
                            contentDescription = if (network.security == "open") "오픈 네트워크" else "보안 네트워크",
                            modifier = Modifier.size(14.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                        if (network.security != "open") {
                            Text(network.security, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }
            }
            if (network.connected) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(2.dp)) {
                    Icon(Icons.Filled.CheckCircle, "현재 연결됨", tint = StatusConnected, modifier = Modifier.size(18.dp))
                    Text("연결됨", style = MaterialTheme.typography.labelSmall, color = StatusConnected)
                }
            }
        }
    }
}

/**
 * Wi-Fi 연결 확인 다이얼로그.
 * 보안 네트워크이면 비밀번호 입력, 오픈 네트워크이면 즉시 연결.
 */
@Composable
fun WifiConnectDialog(network: WifiNetwork, onConfirm: (password: String) -> Unit, onDismiss: () -> Unit) {
    val isOpen = network.security == "open"
    var password by rememberSaveable { mutableStateOf("") }
    var passwordVisible by remember { mutableStateOf(false) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(network.ssid, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    SuggestionChip(onClick = { /* Read-only display, not clickable */ }, enabled = false, label = { Text(network.frequency.ifBlank { "-" }) })
                    SuggestionChip(onClick = { /* Read-only display, not clickable */ }, enabled = false, label = { Text(if (isOpen) "오픈 네트워크" else network.security) })
                }
                if (!isOpen) {
                    Spacer(modifier = Modifier.height(4.dp))
                    OutlinedTextField(
                        value = password, onValueChange = { password = it },
                        label = { Text("비밀번호") }, singleLine = true,
                        visualTransformation = if (passwordVisible) VisualTransformation.None else PasswordVisualTransformation(),
                        trailingIcon = {
                            IconButton(onClick = { passwordVisible = !passwordVisible }) {
                                Icon(
                                    imageVector = if (passwordVisible) Icons.Filled.Visibility else Icons.Filled.VisibilityOff,
                                    contentDescription = if (passwordVisible) "비밀번호 숨기기" else "비밀번호 표시"
                                )
                            }
                        },
                        modifier = Modifier.fillMaxWidth()
                    )
                }
            }
        },
        confirmButton = { Button(onClick = { onConfirm(if (isOpen) "" else password) }, enabled = isOpen || password.isNotBlank()) { Text("연결") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("취소") } }
    )
}

/**
 * Wi-Fi 연결 진행 상황 표시 카드.
 * WifiConnectPhase에 따라 진행 중 / 성공 / 실패 상태를 다르게 렌더링한다.
 */
@Composable
fun WifiConnectProgress(connectPhase: WifiConnectPhase, modifier: Modifier = Modifier) {
    val isLoading = connectPhase is WifiConnectPhase.AwaitingAck || connectPhase is WifiConnectPhase.InProgress
    val isSuccess = connectPhase is WifiConnectPhase.Connected
    val isFailed = connectPhase is WifiConnectPhase.Failed
    val containerColor = when {
        isSuccess -> StatusConnected.copy(alpha = 0.15f)
        isFailed  -> MaterialTheme.colorScheme.errorContainer
        else      -> MaterialTheme.colorScheme.surfaceVariant
    }
    Card(modifier = modifier.fillMaxWidth(), colors = CardDefaults.cardColors(containerColor = containerColor)) {
        Column(modifier = Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                when {
                    isLoading -> CircularProgressIndicator(modifier = Modifier.size(20.dp), strokeWidth = 2.dp)
                    isSuccess -> Icon(Icons.Filled.CheckCircle, null, tint = StatusConnected, modifier = Modifier.size(20.dp))
                    isFailed  -> Icon(Icons.Filled.Error, null, tint = MaterialTheme.colorScheme.error, modifier = Modifier.size(20.dp))
                }
                Column(modifier = Modifier.weight(1f)) {
                    val titleText = when (connectPhase) {
                        is WifiConnectPhase.AwaitingAck -> "연결 요청 중..."
                        is WifiConnectPhase.InProgress -> phaseToKorean(connectPhase.phase)
                        is WifiConnectPhase.Connected -> "연결 완료"
                        is WifiConnectPhase.Failed -> "연결 실패"
                    }
                    Text(
                        text = titleText, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold,
                        color = when { isSuccess -> StatusSuccessDark; isFailed -> MaterialTheme.colorScheme.error; else -> MaterialTheme.colorScheme.onSurfaceVariant }
                    )
                    val msg = when (connectPhase) {
                        is WifiConnectPhase.InProgress -> connectPhase.message
                        is WifiConnectPhase.Connected -> connectPhase.message
                        is WifiConnectPhase.Failed -> connectPhase.message
                        else -> ""
                    }
                    if (msg.isNotBlank()) {
                        Text(
                            text = msg, style = MaterialTheme.typography.bodySmall,
                            color = when { isSuccess -> StatusSuccessSubtext; isFailed -> MaterialTheme.colorScheme.error.copy(alpha = 0.8f); else -> MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.7f) }
                        )
                    }
                    if (connectPhase is WifiConnectPhase.Failed && connectPhase.errorCode.isNotBlank()) {
                        Text(errorCodeToKorean(connectPhase.errorCode), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error.copy(alpha = 0.8f))
                    }
                    if (connectPhase is WifiConnectPhase.Connected && connectPhase.ip.isNotBlank()) {
                        Text(
                            text = "IP: ${connectPhase.ip}${if (connectPhase.internet) "  |  인터넷 사용 가능" else "  |  인터넷 불가"}",
                            style = MaterialTheme.typography.bodySmall, color = StatusSuccessSubtext
                        )
                    }
                }
            }
            if (isLoading) {
                Spacer(modifier = Modifier.height(8.dp))
                LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
            }
        }
    }
}
