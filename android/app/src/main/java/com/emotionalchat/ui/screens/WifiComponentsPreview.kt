package com.emotionalchat.ui.screens

import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.WifiNetwork
import com.emotionalchat.ui.theme.EmotionalChatTheme
import com.emotionalchat.viewmodel.WifiConnectPhase

/** Preview 데이터 */
private val previewInfoConnected = IncomingMessage.WifiDeviceInfo(
    wifiConnected = true, ssid = "HomeNetwork_5G", ip = "192.168.1.100",
    signal = -52, security = "WPA2", frequency = "5GHz", hostname = "emotionalchat", mac = "B8:27:EB:xx:xx:xx"
)
private val previewInfoDisconnected = IncomingMessage.WifiDeviceInfo(
    wifiConnected = false, ssid = "", ip = "", signal = 0, security = "", frequency = "", hostname = "emotionalchat", mac = ""
)
private val previewNetworks = listOf(
    WifiNetwork("HomeNetwork_5G", -45, 4, "WPA2", "5GHz", true),
    WifiNetwork("OfficeWifi", -72, 2, "WPA2", "2.4GHz", false),
    WifiNetwork("OpenHotspot", -65, 3, "open", "2.4GHz", false),
    WifiNetwork("Neighbor_Net", -82, 1, "WPA3", "2.4GHz", false)
)

@Preview(showBackground = true, name = "WifiStatusCard - 연결됨")
@Composable
private fun PreviewStatusConnected() {
    EmotionalChatTheme { WifiStatusCard(previewInfoConnected, Modifier.padding(16.dp)) }
}

@Preview(showBackground = true, name = "WifiStatusCard - 연결 안됨")
@Composable
private fun PreviewStatusDisconnected() {
    EmotionalChatTheme { WifiStatusCard(previewInfoDisconnected, Modifier.padding(16.dp)) }
}

@Preview(showBackground = true, name = "WifiStatusCard - null")
@Composable
private fun PreviewStatusNull() {
    EmotionalChatTheme { WifiStatusCard(null, Modifier.padding(16.dp)) }
}

@Preview(showBackground = true, name = "WifiScanButton - 기본")
@Composable
private fun PreviewScanBtn() {
    EmotionalChatTheme { WifiScanButton(false, {}, Modifier.padding(16.dp)) }
}

@Preview(showBackground = true, name = "WifiScanButton - 스캔 중")
@Composable
private fun PreviewScanBtnScanning() {
    EmotionalChatTheme { WifiScanButton(true, {}, Modifier.padding(16.dp)) }
}

@Preview(showBackground = true, name = "WifiNetworkList")
@Composable
private fun PreviewNetworkList() {
    EmotionalChatTheme { WifiNetworkList(previewNetworks, {}, Modifier.padding(16.dp)) }
}

@Preview(showBackground = true, name = "WifiNetworkCard - 연결됨")
@Composable
private fun PreviewCardConnected() {
    EmotionalChatTheme { WifiNetworkCard(previewNetworks[0], {}, Modifier.padding(16.dp)) }
}

@Preview(showBackground = true, name = "WifiNetworkCard - 오픈")
@Composable
private fun PreviewCardOpen() {
    EmotionalChatTheme { WifiNetworkCard(previewNetworks[2], {}, Modifier.padding(16.dp)) }
}

@Preview(showBackground = true, name = "WifiConnectDialog - 보안")
@Composable
private fun PreviewDialogSecure() {
    EmotionalChatTheme { WifiConnectDialog(previewNetworks[1], {}, {}) }
}

@Preview(showBackground = true, name = "WifiConnectDialog - 오픈")
@Composable
private fun PreviewDialogOpen() {
    EmotionalChatTheme { WifiConnectDialog(previewNetworks[2], {}, {}) }
}

@Preview(showBackground = true, name = "WifiConnectProgress - 대기 중")
@Composable
private fun PreviewProgressAwaiting() {
    EmotionalChatTheme { WifiConnectProgress(WifiConnectPhase.AwaitingAck, Modifier.padding(16.dp)) }
}

@Preview(showBackground = true, name = "WifiConnectProgress - 연결 중")
@Composable
private fun PreviewProgressInProgress() {
    EmotionalChatTheme { WifiConnectProgress(WifiConnectPhase.InProgress("authenticating", "인증 진행 중..."), Modifier.padding(16.dp)) }
}

@Preview(showBackground = true, name = "WifiConnectProgress - 성공")
@Composable
private fun PreviewProgressSuccess() {
    EmotionalChatTheme { WifiConnectProgress(WifiConnectPhase.Connected("192.168.1.100", true, "Wi-Fi 연결 성공"), Modifier.padding(16.dp)) }
}

@Preview(showBackground = true, name = "WifiConnectProgress - 실패")
@Composable
private fun PreviewProgressFailed() {
    EmotionalChatTheme { WifiConnectProgress(WifiConnectPhase.Failed("WRONG_PASSWORD", "연결에 실패했습니다"), Modifier.padding(16.dp)) }
}
