# A3 팀 — UI 레이어 구현 플랜

> **작성일**: 2026-03-09
> **팀**: A3 (Android UI 레이어)
> **담당 파일**: `android/app/src/main/java/com/emotionalchat/ui/screens/SettingsScreen.kt`
> **의존 팀**: A1 (데이터 클래스), A2 (ViewModel)
> **독립 작업 가능 여부**: 가능 (Preview 데이터 + 임시 데이터 클래스 사용)

---

## 1. 구현 목표 및 범위

### 1.1 목표

`SettingsScreen.kt`의 "네트워크" 섹션을 기존 단순 텍스트 입력 2개(Wi-Fi SSID, 비밀번호)에서, RPi의 Wi-Fi 상태 표시 + 스캔 + 선택 + 연결 + 실시간 피드백을 제공하는 완전한 Wi-Fi 관리 UI로 교체한다.

### 1.2 담당 범위

| 항목 | 내용 |
|------|------|
| 수정 파일 | `ui/screens/SettingsScreen.kt` (기존 파일 대폭 확장) |
| 신규 파일 | `ui/screens/WifiComponents.kt` (600줄 제한으로 컴포넌트 분리) |
| 기존 섹션 | 네트워크 섹션만 교체, 나머지 7개 섹션은 그대로 유지 |

### 1.3 구현 UI 컴포넌트 목록

| 컴포넌트 | 역할 |
|---------|------|
| `WifiStatusCard` | RPi 현재 Wi-Fi 상태 항상 표시 |
| `WifiScanButton` | 스캔 트리거 + 스캔 중 로딩 표시 |
| `WifiNetworkList` | 스캔 결과 네트워크 카드 목록 |
| `WifiNetworkCard` | 개별 네트워크 정보 (SSID, 신호, 주파수, 보안) |
| `WifiConnectDialog` | 연결 확인 다이얼로그 (비밀번호 입력 포함) |
| `WifiConnectProgress` | 실시간 연결 진행 상황 표시 |

---

## 2. 독립 개발 전략

A3 팀은 A1(데이터 클래스), A2(ViewModel)의 완성을 기다리지 않고 아래 방법으로 독립 작업한다.

### 2.1 임시 데이터 클래스 정의

`WifiComponents.kt` 상단에 A1 팀이 최종적으로 제공할 데이터 클래스와 **동일한 구조**의 임시 클래스를 `internal`로 정의한다.

```kotlin
// TODO(A1 완성 후): 이 블록을 삭제하고 실제 BtMessage.kt의 클래스로 교체
internal data class WifiDeviceInfo(
    val wifiConnected: Boolean,
    val ssid: String,
    val ip: String,
    val signal: Int,
    val signalBars: Int,
    val security: String,
    val frequency: String,
    val hostname: String,
    val mac: String
)

internal data class WifiNetwork(
    val ssid: String,
    val signal: Int,
    val signalBars: Int,
    val security: String,
    val frequency: String,
    val connected: Boolean
)

internal data class WifiStatus(
    val ssid: String,
    val phase: String,
    val message: String,
    val ip: String = "",
    val internet: Boolean = false,
    val errorCode: String = ""
)
```

A1 완성 후 교체 절차:
1. 위 `internal` 블록 삭제
2. `import com.emotionalchat.data.model.WifiDeviceInfo` 등 추가
3. 컴포저블 코드는 수정 없이 그대로 사용 (클래스 구조가 동일하므로)

### 2.2 ViewModel 람다 파라미터 설계

ViewModel에 직접 의존하지 않고 **람다 파라미터**로 콜백을 받는다. 이를 통해 Preview 및 단위 테스트 시 임시 구현체를 쉽게 주입할 수 있다.

```kotlin
// SettingsScreen 시그니처 예시
fun SettingsScreen(
    // 기존 파라미터 ...
    wifiDeviceInfo: StateFlow<WifiDeviceInfo?>,
    wifiNetworks: StateFlow<List<WifiNetwork>>,
    isScanning: StateFlow<Boolean>,
    wifiConnectStatus: StateFlow<WifiStatus?>,
    onScanClick: () -> Unit,
    onConnectClick: (ssid: String, password: String) -> Unit,
    // ...
)
```

### 2.3 Preview 전략

```kotlin
@Preview(showBackground = true)
@Composable
fun WifiStatusCardPreview() {
    // 임시 데이터 클래스로 Preview 직접 구성
    // A2 ViewModel 없이 동작 확인 가능
}
```

---

## 3. 현재 SettingsScreen.kt 구조 분석

### 3.1 파일 기본 정보

| 항목 | 현재값 |
|------|--------|
| 파일 경로 | `ui/screens/SettingsScreen.kt` |
| 현재 줄 수 | 522줄 |
| 패키지 | `com.emotionalchat.ui.screens` |
| 설계 패턴 | Stateless Composable (StateFlow 파라미터 수신) |

### 3.2 현재 함수 시그니처

```kotlin
@Composable
fun SettingsScreen(
    settings: StateFlow<AppSettings>,
    saveStatus: StateFlow<SaveStatus>,
    onSettingChange: (String, String) -> Unit,
    onSave: () -> Unit,
    onLoadFromDevice: () -> Unit,
    onResetSaveStatus: () -> Unit,
    onNavigateBack: () -> Unit
)
```

### 3.3 현재 네트워크 섹션 코드 (교체 대상)

```kotlin
// 섹션 1: 네트워크 (줄 104-119) — 교체 대상
item {
    SettingsSection(title = "네트워크") {
        SettingsTextField(
            label = "Wi-Fi SSID",
            value = currentSettings.wifiSsid,
            onValueChange = { onSettingChange("wifi_ssid", it) }
        )
        SettingsTextField(
            label = "Wi-Fi 비밀번호",
            value = currentSettings.wifiPassword,
            onValueChange = { onSettingChange("wifi_password", it) },
            isPassword = true
        )
    }
}
```

### 3.4 기존 공통 컴포저블 (유지)

| 함수 | 역할 | 유지 여부 |
|------|------|----------|
| `SettingsSection` | 섹션 카드 래퍼 | 유지 |
| `SettingsTextField` | 텍스트 입력 필드 | 유지 |
| `SettingsSwitchRow` | ON/OFF 스위치 행 | 유지 |
| `SettingsSliderRow` | 슬라이더 행 | 유지 |

### 3.5 줄 수 현황 및 분리 계획

| 파일 | 현재 줄 수 | 추가 예상 줄 수 | 처리 방법 |
|------|-----------|--------------|---------|
| `SettingsScreen.kt` | 522줄 | Wi-Fi 섹션 교체 약 +20줄, 시그니처 확장 +15줄 → **약 557줄** | 600줄 이내 유지 |
| `WifiComponents.kt` | 없음 (신규) | Wi-Fi 컴포넌트 전체 약 **580줄** | 신규 파일 생성 |

Wi-Fi 관련 컴포저블 6개는 전부 신규 파일 `WifiComponents.kt`에 작성하고, `SettingsScreen.kt`에서는 import하여 호출만 한다.

---

## 4. UI 컴포넌트 설계

### 4.1 컴포넌트 계층도

```
SettingsScreen
└── 네트워크 섹션 (SettingsSection)
    ├── WifiConnectProgress          ← 연결 진행 중일 때만 표시
    ├── WifiStatusCard               ← 항상 표시
    ├── WifiScanButton               ← 항상 표시
    └── WifiNetworkList              ← 스캔 결과가 있을 때만 표시
        └── WifiNetworkCard × N      ← 각 네트워크마다 1개

WifiConnectDialog                    ← 네트워크 카드 탭 시 오버레이
```

### 4.2 각 컴포넌트 책임 및 파라미터 시그니처

#### WifiStatusCard

RPi의 현재 Wi-Fi 상태를 카드 형태로 표시한다. `wifiDeviceInfo`가 null이면 로딩 상태, `wifiConnected`가 false이면 미연결 상태를 표시한다.

```kotlin
@Composable
fun WifiStatusCard(
    deviceInfo: WifiDeviceInfo?,    // null → 정보 로드 전 상태
    modifier: Modifier = Modifier
)
```

표시 항목:
- 호스트명 (hostname)
- 연결된 SSID (미연결 시 "연결 안됨")
- IP 주소 (미연결 시 빈값 표시 생략)
- 신호 강도 아이콘 (signalBars 1~4)
- 주파수 배지 (2.4GHz / 5GHz)
- 보안 방식 (security)

#### WifiScanButton

```kotlin
@Composable
fun WifiScanButton(
    isScanning: Boolean,
    onScanClick: () -> Unit,
    modifier: Modifier = Modifier
)
```

상태별 표시:
- `isScanning = false`: "Wi-Fi 스캔" 버튼, 활성화
- `isScanning = true`: CircularProgressIndicator + "스캔 중..." 텍스트, 버튼 비활성화

#### WifiNetworkList

```kotlin
@Composable
fun WifiNetworkList(
    networks: List<WifiNetwork>,
    onNetworkClick: (WifiNetwork) -> Unit,
    modifier: Modifier = Modifier
)
```

- `networks`가 비어있으면 컴포넌트 전체를 표시하지 않음 (호출부에서 `if` 처리)
- 각 `WifiNetwork`마다 `WifiNetworkCard` 렌더링

#### WifiNetworkCard

```kotlin
@Composable
fun WifiNetworkCard(
    network: WifiNetwork,
    onClick: () -> Unit,
    modifier: Modifier = Modifier
)
```

표시 항목:
- SSID (bold, bodyLarge)
- 신호 강도 아이콘 (Network 관련 Icons: Wifi, SignalWifi1Bar ~ SignalWifi4Bar)
- 주파수 배지 (5GHz는 `primary` 색상 강조, 2.4GHz는 `outline` 스타일)
- 보안 자물쇠 아이콘 (open이면 LockOpen, 아니면 Lock)
- 현재 연결 중 표시 (connected=true이면 우측에 초록 체크마크 + "연결됨" 텍스트)

#### WifiConnectDialog

```kotlin
@Composable
fun WifiConnectDialog(
    network: WifiNetwork,
    onConfirm: (password: String) -> Unit,
    onDismiss: () -> Unit
)
```

- 오픈 네트워크 (`security == "open"`): 비밀번호 필드 없이 "연결" 버튼만 표시
- 보안 네트워크: `OutlinedTextField` (비밀번호 마스킹 + 표시/숨김 토글 아이콘)
- 버튼: "연결" (filled) / "취소" (text)

#### WifiConnectProgress

```kotlin
@Composable
fun WifiConnectProgress(
    status: WifiStatus,
    modifier: Modifier = Modifier
)
```

- phase가 진행 중(`connecting`, `authenticating`, `obtaining_ip`, `testing_internet`)일 때: 무한 `LinearProgressIndicator` + 현재 단계 메시지 텍스트
- phase = `connected`: 초록색 배경 카드 + 체크 아이콘 + 성공 메시지 + IP 정보
- phase = `failed`: 빨간색 배경 카드 + 에러 아이콘 + 실패 메시지 + errorCode 설명

---

## 5. 수정 스펙 — 전체 코드

### 5.1 신규 파일: WifiComponents.kt

**파일 위치**: `android/app/src/main/java/com/emotionalchat/ui/screens/WifiComponents.kt`

```kotlin
package com.emotionalchat.ui.screens

import androidx.compose.animation.AnimatedVisibility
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
import androidx.compose.material.icons.filled.Check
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
import androidx.compose.material3.Badge
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ElevatedCard
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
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
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import com.emotionalchat.ui.theme.EmotionalChatTheme

// =============================================================================
// TODO(A1 완성 후): 아래 임시 데이터 클래스 블록을 삭제하고
//   com.emotionalchat.data.model.WifiDeviceInfo 등으로 교체
// =============================================================================
data class WifiDeviceInfo(
    val wifiConnected: Boolean,
    val ssid: String,
    val ip: String,
    val signal: Int,
    val signalBars: Int,
    val security: String,
    val frequency: String,
    val hostname: String,
    val mac: String
)

data class WifiNetwork(
    val ssid: String,
    val signal: Int,
    val signalBars: Int,
    val security: String,
    val frequency: String,
    val connected: Boolean
)

data class WifiStatus(
    val ssid: String,
    val phase: String,
    val message: String,
    val ip: String = "",
    val internet: Boolean = false,
    val errorCode: String = ""
)
// =============================================================================
// 임시 데이터 클래스 블록 끝
// =============================================================================

/** WifiStatus.phase → 사람이 읽기 좋은 한국어 메시지 변환 */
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

/** WifiStatus.errorCode → 한국어 에러 설명 변환 */
internal fun errorCodeToKorean(code: String): String = when (code) {
    "WRONG_PASSWORD"        -> "비밀번호가 올바르지 않습니다"
    "SSID_NOT_FOUND"        -> "해당 Wi-Fi 네트워크를 찾을 수 없습니다"
    "TIMEOUT"               -> "연결 시간이 초과되었습니다 (30초)"
    "DHCP_FAILED"           -> "IP 주소를 획득하지 못했습니다"
    "AUTH_FAILED"           -> "인증에 실패했습니다"
    "INTERNET_UNAVAILABLE"  -> "Wi-Fi에 연결되었으나 인터넷이 불가능합니다"
    "UNKNOWN"               -> "알 수 없는 오류가 발생했습니다"
    else                    -> code
}

/** 신호 막대 수(1~4)에 따른 아이콘 반환 */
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

// =============================================================================
// WifiStatusCard
// =============================================================================

/**
 * RPi의 현재 Wi-Fi 상태를 표시하는 카드.
 * [deviceInfo]가 null이면 "정보 수신 전" 안내 텍스트를 표시한다.
 */
@Composable
fun WifiStatusCard(
    deviceInfo: WifiDeviceInfo?,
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

            // 호스트명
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
                    Icon(
                        imageVector = Icons.Filled.SignalWifiOff,
                        contentDescription = null,
                        tint = MaterialTheme.colorScheme.error,
                        modifier = Modifier.size(20.dp)
                    )
                    Text(
                        text = "연결 안됨",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.error
                    )
                }
                return@Column
            }

            // SSID + 신호 강도
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier.weight(1f)
                ) {
                    Icon(
                        imageVector = Icons.Filled.Wifi,
                        contentDescription = null,
                        tint = MaterialTheme.colorScheme.primary,
                        modifier = Modifier.size(20.dp)
                    )
                    Text(
                        text = deviceInfo.ssid.ifBlank { "알 수 없음" },
                        style = MaterialTheme.typography.bodyLarge,
                        fontWeight = FontWeight.Bold,
                        color = MaterialTheme.colorScheme.onSecondaryContainer
                    )
                }
                SignalIcon(bars = deviceInfo.signalBars)
            }
            Spacer(modifier = Modifier.height(6.dp))

            // IP / 주파수 / 보안
            Row(
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                if (deviceInfo.ip.isNotBlank()) {
                    Text(
                        text = deviceInfo.ip,
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.7f)
                    )
                }
                if (deviceInfo.frequency.isNotBlank()) {
                    SuggestionChip(
                        onClick = {},
                        label = {
                            Text(
                                text = deviceInfo.frequency,
                                style = MaterialTheme.typography.labelSmall
                            )
                        },
                        colors = SuggestionChipDefaults.suggestionChipColors(
                            containerColor = if (deviceInfo.frequency == "5GHz")
                                MaterialTheme.colorScheme.primaryContainer
                            else
                                MaterialTheme.colorScheme.surfaceVariant
                        )
                    )
                }
                if (deviceInfo.security.isNotBlank()) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(2.dp)
                    ) {
                        Icon(
                            imageVector = if (deviceInfo.security == "open")
                                Icons.Filled.LockOpen else Icons.Filled.Lock,
                            contentDescription = null,
                            modifier = Modifier.size(14.dp),
                            tint = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.6f)
                        )
                        Text(
                            text = deviceInfo.security,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.6f)
                        )
                    }
                }
            }
        }
    }
}

// =============================================================================
// WifiScanButton
// =============================================================================

/**
 * Wi-Fi 스캔 버튼.
 * [isScanning]이 true일 때 로딩 인디케이터로 대체된다.
 */
@Composable
fun WifiScanButton(
    isScanning: Boolean,
    onScanClick: () -> Unit,
    modifier: Modifier = Modifier
) {
    Button(
        onClick = onScanClick,
        enabled = !isScanning,
        modifier = modifier.fillMaxWidth()
    ) {
        if (isScanning) {
            CircularProgressIndicator(
                modifier = Modifier.size(18.dp),
                strokeWidth = 2.dp,
                color = MaterialTheme.colorScheme.onPrimary
            )
            Spacer(modifier = Modifier.width(8.dp))
            Text("스캔 중...")
        } else {
            Icon(
                imageVector = Icons.Filled.Wifi,
                contentDescription = null,
                modifier = Modifier.size(18.dp)
            )
            Spacer(modifier = Modifier.width(8.dp))
            Text("Wi-Fi 스캔")
        }
    }
}

// =============================================================================
// WifiNetworkList
// =============================================================================

/**
 * 스캔된 Wi-Fi 네트워크 목록.
 * [networks]가 비어있으면 아무것도 렌더링하지 않는다.
 */
@Composable
fun WifiNetworkList(
    networks: List<WifiNetwork>,
    onNetworkClick: (WifiNetwork) -> Unit,
    modifier: Modifier = Modifier
) {
    if (networks.isEmpty()) return

    Column(
        modifier = modifier.fillMaxWidth(),
        verticalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        Text(
            text = "주변 네트워크 (${networks.size}개)",
            style = MaterialTheme.typography.labelMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
        networks.forEach { network ->
            WifiNetworkCard(
                network = network,
                onClick = { onNetworkClick(network) }
            )
        }
    }
}

// =============================================================================
// WifiNetworkCard
// =============================================================================

/**
 * 개별 Wi-Fi 네트워크 카드.
 * 탭하면 [onClick]을 호출한다.
 */
@Composable
fun WifiNetworkCard(
    network: WifiNetwork,
    onClick: () -> Unit,
    modifier: Modifier = Modifier
) {
    Card(
        modifier = modifier
            .fillMaxWidth()
            .clickable(onClick = onClick),
        colors = CardDefaults.cardColors(
            containerColor = if (network.connected)
                MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.4f)
            else
                MaterialTheme.colorScheme.surface
        ),
        elevation = CardDefaults.cardElevation(defaultElevation = 1.dp)
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            // 왼쪽: 신호 아이콘 + SSID
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                modifier = Modifier.weight(1f)
            ) {
                SignalIcon(bars = network.signalBars)
                Column {
                    Text(
                        text = network.ssid,
                        style = MaterialTheme.typography.bodyLarge,
                        fontWeight = FontWeight.Bold,
                        color = MaterialTheme.colorScheme.onSurface
                    )
                    Row(
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        // 주파수 배지
                        SuggestionChip(
                            onClick = {},
                            label = {
                                Text(
                                    text = network.frequency.ifBlank { "-" },
                                    style = MaterialTheme.typography.labelSmall
                                )
                            },
                            colors = SuggestionChipDefaults.suggestionChipColors(
                                containerColor = if (network.frequency == "5GHz")
                                    MaterialTheme.colorScheme.primaryContainer
                                else
                                    MaterialTheme.colorScheme.surfaceVariant
                            )
                        )
                        // 보안 아이콘
                        Icon(
                            imageVector = if (network.security == "open")
                                Icons.Filled.LockOpen else Icons.Filled.Lock,
                            contentDescription = if (network.security == "open") "오픈 네트워크" else "보안 네트워크",
                            modifier = Modifier.size(14.dp),
                            tint = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                        if (network.security != "open") {
                            Text(
                                text = network.security,
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                    }
                }
            }

            // 오른쪽: 현재 연결됨 표시
            if (network.connected) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(2.dp)
                ) {
                    Icon(
                        imageVector = Icons.Filled.CheckCircle,
                        contentDescription = "현재 연결됨",
                        tint = Color(0xFF4CAF50),
                        modifier = Modifier.size(18.dp)
                    )
                    Text(
                        text = "연결됨",
                        style = MaterialTheme.typography.labelSmall,
                        color = Color(0xFF4CAF50)
                    )
                }
            }
        }
    }
}

// =============================================================================
// WifiConnectDialog
// =============================================================================

/**
 * Wi-Fi 연결 확인 다이얼로그.
 * 보안 네트워크이면 비밀번호 입력 필드를 표시하고,
 * 오픈 네트워크이면 즉시 연결 버튼만 표시한다.
 */
@Composable
fun WifiConnectDialog(
    network: WifiNetwork,
    onConfirm: (password: String) -> Unit,
    onDismiss: () -> Unit
) {
    val isOpen = network.security == "open"
    var password by rememberSaveable { mutableStateOf("") }
    var passwordVisible by remember { mutableStateOf(false) }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = {
            Text(
                text = network.ssid,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.Bold
            )
        },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                // 보안 방식 + 주파수 뱃지
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    SuggestionChip(
                        onClick = {},
                        label = { Text(network.frequency.ifBlank { "-" }) }
                    )
                    SuggestionChip(
                        onClick = {},
                        label = {
                            Text(if (isOpen) "오픈 네트워크" else network.security)
                        }
                    )
                }

                if (!isOpen) {
                    Spacer(modifier = Modifier.height(4.dp))
                    OutlinedTextField(
                        value = password,
                        onValueChange = { password = it },
                        label = { Text("비밀번호") },
                        singleLine = true,
                        visualTransformation = if (passwordVisible)
                            VisualTransformation.None
                        else
                            PasswordVisualTransformation(),
                        trailingIcon = {
                            IconButton(onClick = { passwordVisible = !passwordVisible }) {
                                Icon(
                                    imageVector = if (passwordVisible)
                                        Icons.Filled.Visibility
                                    else
                                        Icons.Filled.VisibilityOff,
                                    contentDescription = if (passwordVisible) "비밀번호 숨기기" else "비밀번호 표시"
                                )
                            }
                        },
                        modifier = Modifier.fillMaxWidth()
                    )
                }
            }
        },
        confirmButton = {
            Button(
                onClick = { onConfirm(if (isOpen) "" else password) },
                enabled = isOpen || password.isNotBlank()
            ) {
                Text("연결")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text("취소")
            }
        }
    )
}

// =============================================================================
// WifiConnectProgress
// =============================================================================

/**
 * Wi-Fi 연결 진행 상황 표시 카드.
 * phase에 따라 진행 중 / 성공 / 실패 상태를 다르게 렌더링한다.
 */
@Composable
fun WifiConnectProgress(
    status: WifiStatus,
    modifier: Modifier = Modifier
) {
    val isInProgress = status.phase in setOf(
        "connecting", "authenticating", "obtaining_ip", "testing_internet", "scanning"
    )
    val isSuccess = status.phase == "connected"
    val isFailed  = status.phase == "failed"

    val containerColor = when {
        isSuccess -> Color(0xFF4CAF50).copy(alpha = 0.15f)
        isFailed  -> MaterialTheme.colorScheme.errorContainer
        else      -> MaterialTheme.colorScheme.surfaceVariant
    }

    Card(
        modifier = modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = containerColor)
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                when {
                    isInProgress -> {
                        CircularProgressIndicator(
                            modifier = Modifier.size(20.dp),
                            strokeWidth = 2.dp
                        )
                    }
                    isSuccess -> {
                        Icon(
                            imageVector = Icons.Filled.CheckCircle,
                            contentDescription = null,
                            tint = Color(0xFF4CAF50),
                            modifier = Modifier.size(20.dp)
                        )
                    }
                    isFailed -> {
                        Icon(
                            imageVector = Icons.Filled.Error,
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.error,
                            modifier = Modifier.size(20.dp)
                        )
                    }
                }

                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = phaseToKorean(status.phase),
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = FontWeight.SemiBold,
                        color = when {
                            isSuccess -> Color(0xFF2E7D32)
                            isFailed  -> MaterialTheme.colorScheme.error
                            else      -> MaterialTheme.colorScheme.onSurfaceVariant
                        }
                    )
                    if (status.message.isNotBlank()) {
                        Text(
                            text = status.message,
                            style = MaterialTheme.typography.bodySmall,
                            color = when {
                                isSuccess -> Color(0xFF388E3C)
                                isFailed  -> MaterialTheme.colorScheme.error.copy(alpha = 0.8f)
                                else      -> MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.7f)
                            }
                        )
                    }
                    if (isFailed && status.errorCode.isNotBlank()) {
                        Text(
                            text = errorCodeToKorean(status.errorCode),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.error.copy(alpha = 0.8f)
                        )
                    }
                    if (isSuccess && status.ip.isNotBlank()) {
                        Text(
                            text = "IP: ${status.ip}${if (status.internet) "  |  인터넷 사용 가능" else "  |  인터넷 불가"}",
                            style = MaterialTheme.typography.bodySmall,
                            color = Color(0xFF388E3C)
                        )
                    }
                }
            }

            if (isInProgress) {
                Spacer(modifier = Modifier.height(8.dp))
                LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
            }
        }
    }
}

// =============================================================================
// Preview
// =============================================================================

private val previewDeviceInfoConnected = WifiDeviceInfo(
    wifiConnected = true,
    ssid = "HomeNetwork_5G",
    ip = "192.168.1.100",
    signal = -52,
    signalBars = 4,
    security = "WPA2",
    frequency = "5GHz",
    hostname = "emotionalchat",
    mac = "B8:27:EB:xx:xx:xx"
)

private val previewDeviceInfoDisconnected = WifiDeviceInfo(
    wifiConnected = false,
    ssid = "",
    ip = "",
    signal = 0,
    signalBars = 0,
    security = "",
    frequency = "",
    hostname = "emotionalchat",
    mac = ""
)

private val previewNetworks = listOf(
    WifiNetwork("HomeNetwork_5G", -45, 4, "WPA2", "5GHz", true),
    WifiNetwork("OfficeWifi",     -72, 2, "WPA2", "2.4GHz", false),
    WifiNetwork("OpenHotspot",    -65, 3, "open", "2.4GHz", false),
    WifiNetwork("Neighbor_Net",   -82, 1, "WPA3", "2.4GHz", false)
)

@Preview(showBackground = true, name = "WifiStatusCard - 연결됨")
@Composable
private fun WifiStatusCardConnectedPreview() {
    EmotionalChatTheme {
        WifiStatusCard(
            deviceInfo = previewDeviceInfoConnected,
            modifier = Modifier.padding(16.dp)
        )
    }
}

@Preview(showBackground = true, name = "WifiStatusCard - 연결 안됨")
@Composable
private fun WifiStatusCardDisconnectedPreview() {
    EmotionalChatTheme {
        WifiStatusCard(
            deviceInfo = previewDeviceInfoDisconnected,
            modifier = Modifier.padding(16.dp)
        )
    }
}

@Preview(showBackground = true, name = "WifiStatusCard - 정보 없음 (null)")
@Composable
private fun WifiStatusCardNullPreview() {
    EmotionalChatTheme {
        WifiStatusCard(
            deviceInfo = null,
            modifier = Modifier.padding(16.dp)
        )
    }
}

@Preview(showBackground = true, name = "WifiScanButton - 기본")
@Composable
private fun WifiScanButtonPreview() {
    EmotionalChatTheme {
        WifiScanButton(
            isScanning = false,
            onScanClick = {},
            modifier = Modifier.padding(16.dp)
        )
    }
}

@Preview(showBackground = true, name = "WifiScanButton - 스캔 중")
@Composable
private fun WifiScanButtonScanningPreview() {
    EmotionalChatTheme {
        WifiScanButton(
            isScanning = true,
            onScanClick = {},
            modifier = Modifier.padding(16.dp)
        )
    }
}

@Preview(showBackground = true, name = "WifiNetworkList")
@Composable
private fun WifiNetworkListPreview() {
    EmotionalChatTheme {
        WifiNetworkList(
            networks = previewNetworks,
            onNetworkClick = {},
            modifier = Modifier.padding(16.dp)
        )
    }
}

@Preview(showBackground = true, name = "WifiNetworkCard - 연결됨")
@Composable
private fun WifiNetworkCardConnectedPreview() {
    EmotionalChatTheme {
        WifiNetworkCard(
            network = previewNetworks[0],
            onClick = {},
            modifier = Modifier.padding(16.dp)
        )
    }
}

@Preview(showBackground = true, name = "WifiNetworkCard - 오픈 네트워크")
@Composable
private fun WifiNetworkCardOpenPreview() {
    EmotionalChatTheme {
        WifiNetworkCard(
            network = previewNetworks[2],
            onClick = {},
            modifier = Modifier.padding(16.dp)
        )
    }
}

@Preview(showBackground = true, name = "WifiConnectDialog - 보안 네트워크")
@Composable
private fun WifiConnectDialogSecurePreview() {
    EmotionalChatTheme {
        WifiConnectDialog(
            network = previewNetworks[1],
            onConfirm = {},
            onDismiss = {}
        )
    }
}

@Preview(showBackground = true, name = "WifiConnectDialog - 오픈 네트워크")
@Composable
private fun WifiConnectDialogOpenPreview() {
    EmotionalChatTheme {
        WifiConnectDialog(
            network = previewNetworks[2],
            onConfirm = {},
            onDismiss = {}
        )
    }
}

@Preview(showBackground = true, name = "WifiConnectProgress - 연결 중")
@Composable
private fun WifiConnectProgressInProgressPreview() {
    EmotionalChatTheme {
        WifiConnectProgress(
            status = WifiStatus("HomeNetwork", "authenticating", "인증 진행 중..."),
            modifier = Modifier.padding(16.dp)
        )
    }
}

@Preview(showBackground = true, name = "WifiConnectProgress - 성공")
@Composable
private fun WifiConnectProgressSuccessPreview() {
    EmotionalChatTheme {
        WifiConnectProgress(
            status = WifiStatus(
                ssid = "HomeNetwork",
                phase = "connected",
                message = "Wi-Fi 연결 성공, 인터넷 사용 가능",
                ip = "192.168.1.100",
                internet = true
            ),
            modifier = Modifier.padding(16.dp)
        )
    }
}

@Preview(showBackground = true, name = "WifiConnectProgress - 실패")
@Composable
private fun WifiConnectProgressFailedPreview() {
    EmotionalChatTheme {
        WifiConnectProgress(
            status = WifiStatus(
                ssid = "HomeNetwork",
                phase = "failed",
                message = "연결에 실패했습니다",
                errorCode = "WRONG_PASSWORD"
            ),
            modifier = Modifier.padding(16.dp)
        )
    }
}
```

---

### 5.2 SettingsScreen.kt 수정 스펙

#### 5.2.1 추가할 import 목록

아래 import를 기존 import 블록에 추가한다.

```kotlin
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import kotlinx.coroutines.flow.MutableStateFlow
```

#### 5.2.2 SettingsScreen 함수 시그니처 변경

**변경 전**:
```kotlin
@Composable
fun SettingsScreen(
    settings: StateFlow<AppSettings>,
    saveStatus: StateFlow<SaveStatus>,
    onSettingChange: (String, String) -> Unit,
    onSave: () -> Unit,
    onLoadFromDevice: () -> Unit,
    onResetSaveStatus: () -> Unit,
    onNavigateBack: () -> Unit
)
```

**변경 후**:
```kotlin
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsScreen(
    settings: StateFlow<AppSettings>,
    saveStatus: StateFlow<SaveStatus>,
    onSettingChange: (String, String) -> Unit,
    onSave: () -> Unit,
    onLoadFromDevice: () -> Unit,
    onResetSaveStatus: () -> Unit,
    onNavigateBack: () -> Unit,
    // Wi-Fi 관련 파라미터 (A2 ViewModel 연동)
    wifiDeviceInfo: StateFlow<WifiDeviceInfo?>,
    wifiNetworks: StateFlow<List<WifiNetwork>>,
    isScanning: StateFlow<Boolean>,
    wifiConnectStatus: StateFlow<WifiStatus?>,
    onScanClick: () -> Unit,
    onConnectClick: (ssid: String, password: String) -> Unit
)
```

#### 5.2.3 함수 본문 — collectAsState 추가

기존 `val currentSettings`, `val currentSaveStatus` 아래에 추가:

```kotlin
val currentWifiInfo     by wifiDeviceInfo.collectAsState()
val currentNetworks     by wifiNetworks.collectAsState()
val currentIsScanning   by isScanning.collectAsState()
val currentConnectStatus by wifiConnectStatus.collectAsState()
var selectedNetwork     by remember { mutableStateOf<WifiNetwork?>(null) }
```

#### 5.2.4 "섹션 1: 네트워크" 교체 코드

기존 코드(줄 104-119)를 아래 코드로 **전체 교체**한다.

```kotlin
// 섹션 1: 네트워크 (Wi-Fi 관리 전체 UI)
item {
    SettingsSection(title = "네트워크") {

        // ① 연결 진행 상황 (연결 중 / 완료 / 실패 시만 표시)
        val status = currentConnectStatus
        if (status != null) {
            WifiConnectProgress(status = status)
            Spacer(modifier = Modifier.height(12.dp))
        }

        // ② 현재 RPi Wi-Fi 상태 카드 (항상 표시)
        WifiStatusCard(deviceInfo = currentWifiInfo)
        Spacer(modifier = Modifier.height(12.dp))

        // ③ 스캔 버튼
        WifiScanButton(
            isScanning = currentIsScanning,
            onScanClick = onScanClick
        )

        // ④ 스캔 결과 네트워크 목록 (결과가 있을 때만 표시)
        if (currentNetworks.isNotEmpty()) {
            Spacer(modifier = Modifier.height(12.dp))
            WifiNetworkList(
                networks = currentNetworks,
                onNetworkClick = { network -> selectedNetwork = network }
            )
        }
    }
}

// Wi-Fi 연결 다이얼로그 (네트워크 선택 시 표시)
selectedNetwork?.let { network ->
    WifiConnectDialog(
        network = network,
        onConfirm = { password ->
            onConnectClick(network.ssid, password)
            selectedNetwork = null
        },
        onDismiss = { selectedNetwork = null }
    )
}
```

#### 5.2.5 NavGraph.kt 호출부 변경

`NavGraph.kt`에서 `SettingsScreen`을 호출하는 부분에 새로운 파라미터를 전달해야 한다.

```kotlin
// NavGraph.kt — SettingsScreen 호출부 변경 예시
// A2 ViewModel 완성 전 임시: MutableStateFlow로 기본값 전달
SettingsScreen(
    settings = settingsViewModel.settings,
    saveStatus = settingsViewModel.saveStatus,
    onSettingChange = settingsViewModel::onSettingChange,
    onSave = settingsViewModel::saveAllSettings,
    onLoadFromDevice = settingsViewModel::loadFromDevice,
    onResetSaveStatus = settingsViewModel::resetSaveStatus,
    onNavigateBack = { navController.popBackStack() },
    // Wi-Fi 파라미터 (A2 완성 전 임시 기본값)
    wifiDeviceInfo = settingsViewModel.wifiDeviceInfo,
    wifiNetworks = settingsViewModel.wifiNetworks,
    isScanning = settingsViewModel.isScanning,
    wifiConnectStatus = settingsViewModel.wifiConnectStatus,
    onScanClick = settingsViewModel::requestWifiScan,
    onConnectClick = settingsViewModel::connectToWifi
)
```

A2 팀 완성 전 임시 방법 (NavGraph.kt에서 직접 StateFlow 생성):

```kotlin
// A2 미완성 시 임시 처리 — NavGraph.kt 내부
val dummyWifiDeviceInfo = remember { MutableStateFlow<WifiDeviceInfo?>(null) }
val dummyWifiNetworks = remember { MutableStateFlow<List<WifiNetwork>>(emptyList()) }
val dummyIsScanning = remember { MutableStateFlow(false) }
val dummyWifiStatus = remember { MutableStateFlow<WifiStatus?>(null) }
```

---

## 6. ViewModel 연동 방법

A2 팀이 `SettingsViewModel.kt`에 아래 StateFlow/함수를 추가하면, A3 팀 코드는 수정 없이 바로 연결된다.

### 6.1 A2 팀이 제공해야 할 ViewModel 멤버

```kotlin
// SettingsViewModel.kt — A2 팀이 추가할 내용
class SettingsViewModel(...) : ViewModel() {

    // 기존 멤버 유지 ...

    // Wi-Fi 신규 StateFlow
    val wifiDeviceInfo: StateFlow<WifiDeviceInfo?>  // A1: wifiDeviceInfo Flow 수신
    val wifiNetworks: StateFlow<List<WifiNetwork>>  // A1: wifiScanResult 수신 후 변환
    val isScanning: StateFlow<Boolean>              // 스캔 요청 후 결과 수신까지 true
    val wifiConnectStatus: StateFlow<WifiStatus?>   // A1: wifiStatus 수신 후 변환

    // Wi-Fi 신규 함수
    fun requestWifiScan()           // A1: sendWifiScanRequest() 호출
    fun connectToWifi(ssid: String, password: String)  // A1: sendWifiConnectRequest() 호출
}
```

### 6.2 연동 단계

1. A1 팀 완성 → `IBluetoothRepository`에 `wifiDeviceInfo`, `wifiScanResult`, `wifiStatus` Flow 추가
2. A2 팀 완성 → `SettingsViewModel`에서 위 Flow를 collect하여 UI 전용 StateFlow로 변환
3. A3 팀 연동 → NavGraph.kt 호출부에 실제 ViewModel 멤버 전달 (더미 StateFlow 제거)
4. A1 완성 후 → `WifiComponents.kt` 상단의 임시 데이터 클래스 블록 삭제, import 추가

### 6.3 WifiStatus 완료/실패 후 자동 초기화

`wifiConnectStatus`는 연결 성공/실패 후 일정 시간(예: 5초) 뒤 null로 초기화되어야 UI에서 자동으로 사라진다. 이 로직은 A2 팀이 ViewModel에서 처리한다.

```kotlin
// A2 팀 ViewModel 구현 힌트
viewModelScope.launch {
    btRepo.wifiStatus.collect { status ->
        _wifiConnectStatus.value = status
        if (status.phase == "connected" || status.phase == "failed") {
            delay(5_000)
            _wifiConnectStatus.value = null
        }
    }
}
```

---

## 7. 완료 기준 체크리스트

### 7.1 코드 완성 기준

- [ ] `WifiComponents.kt` 신규 생성 (600줄 이내)
- [ ] `SettingsScreen.kt` 시그니처 변경 (Wi-Fi 파라미터 추가)
- [ ] `SettingsScreen.kt` 네트워크 섹션 교체 코드 적용
- [ ] `SettingsScreen.kt` 전체 줄 수 600줄 이내 유지
- [ ] 모든 컴포저블에 `@Preview` 어노테이션 포함
- [ ] 임시 데이터 클래스에 `TODO(A1 완성 후)` 주석 명시

### 7.2 UI 동작 기준 (Preview 확인)

- [ ] `WifiStatusCard` — 연결됨 / 연결 안됨 / null(정보 없음) 3가지 상태 Preview 정상
- [ ] `WifiScanButton` — 기본 / 스캔 중 2가지 상태 Preview 정상
- [ ] `WifiNetworkCard` — 연결됨 / 미연결 / 오픈 네트워크 Preview 정상
- [ ] `WifiConnectDialog` — 보안 / 오픈 네트워크 2가지 Preview 정상
- [ ] `WifiConnectProgress` — 진행 중 / 성공 / 실패 3가지 상태 Preview 정상

### 7.3 통합 준비 기준

- [ ] A2 ViewModel과 연결 시 수정 없이 동작하는 파라미터 설계
- [ ] `NavGraph.kt` 호출부에 임시 기본값 전달 방법 문서화 완료
- [ ] A1 완성 후 임시 데이터 클래스 교체 절차 주석으로 명시

### 7.4 코드 품질 기준

- [ ] Material3 컴포넌트만 사용 (Material2 혼용 금지)
- [ ] 하드코딩 색상 최소화 (`MaterialTheme.colorScheme` 우선 사용)
- [ ] 다크 모드 대응 확인 (dark theme Preview 추가 권장)
- [ ] 한국어 문자열 직접 포함 (strings.xml 미사용이 현재 프로젝트 관례이므로 유지)

---

## 부록: 주요 파일 경로 참조

```
android/app/src/main/java/com/emotionalchat/
├── ui/
│   └── screens/
│       ├── SettingsScreen.kt           ← 수정 파일
│       └── WifiComponents.kt           ← 신규 파일
├── data/model/
│   └── BtMessage.kt                    ← A1 완성 후 데이터 클래스 위치
└── viewmodel/
    └── SettingsViewModel.kt            ← A2 완성 후 ViewModel 위치
```
