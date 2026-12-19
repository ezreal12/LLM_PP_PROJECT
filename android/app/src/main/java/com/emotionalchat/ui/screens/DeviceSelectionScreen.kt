package com.emotionalchat.ui.screens

import android.bluetooth.BluetoothAdapter
import android.content.Intent
import android.provider.Settings
import android.util.Log
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Bluetooth
import androidx.compose.material.icons.filled.BluetoothDisabled
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.emotionalchat.bluetooth.BluetoothDeviceInfo
import com.emotionalchat.bluetooth.ConnectionState
import com.emotionalchat.bluetooth.DeviceCategory
import kotlinx.coroutines.flow.StateFlow

private const val TAG_DEVICE_SELECTION = "DeviceSelection"

/**
 * 블루투스 디바이스 선택 화면.
 *
 * 페어링된 디바이스 목록을 표시하고, 선택하면 연결을 시도한다.
 * 연결 성공 시 onConnected 콜백을 호출하여 ChatScreen으로 네비게이션한다.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DeviceSelectionScreen(
    pairedDevices: StateFlow<List<BluetoothDeviceInfo>>,
    discoveredDevices: StateFlow<List<BluetoothDeviceInfo>>,
    isDiscovering: StateFlow<Boolean>,
    connectionState: StateFlow<ConnectionState>,
    isBluetoothEnabled: StateFlow<Boolean>,
    onDeviceSelected: (String) -> Unit,
    onRefresh: () -> Unit,
    onStartScan: () -> Unit,
    onStopScan: () -> Unit,
    onConnected: () -> Unit
) {
    val devices by pairedDevices.collectAsState()
    val discovered by discoveredDevices.collectAsState()
    val isScanning by isDiscovering.collectAsState()
    val connState by connectionState.collectAsState()
    val btEnabled by isBluetoothEnabled.collectAsState()

    // 연결 성공 시 ChatScreen으로 이동
    LaunchedEffect(connState) {
        if (connState == ConnectionState.CONNECTED) {
            onConnected()
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("디바이스 연결") },
                actions = {
                    IconButton(onClick = {
                        Log.d(TAG_DEVICE_SELECTION, "새로고침 버튼 클릭")
                        onRefresh()
                    }) {
                        Icon(Icons.Default.Refresh, contentDescription = "페어링 목록 재로드")
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.surface
                )
            )
        }
    ) { paddingValues ->
        LazyColumn(
            modifier = Modifier
                .fillMaxSize()
                .padding(paddingValues)
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp)
        ) {
            if (!btEnabled) {
                // 블루투스 비활성화 상태
                item {
                    BluetoothDisabledMessage()
                }
            } else if (connState == ConnectionState.CONNECTING) {
                // 연결 중
                item {
                    ConnectingIndicator()
                }
            } else {
                // 페어링된 디바이스 섹션
                if (devices.isNotEmpty()) {
                    item {
                        Text(
                            text = "페어링된 디바이스",
                            style = MaterialTheme.typography.titleMedium,
                            modifier = Modifier.padding(bottom = 8.dp)
                        )
                    }

                    if (connState == ConnectionState.ERROR) {
                        item {
                            Text(
                                text = "연결에 실패했습니다. 다시 시도해 주세요.",
                                color = MaterialTheme.colorScheme.error,
                                style = MaterialTheme.typography.bodySmall,
                                modifier = Modifier.padding(bottom = 8.dp)
                            )
                        }
                    }

                    items(devices) { device ->
                        DeviceCard(
                            device = device,
                            onClick = {
                                Log.i(TAG_DEVICE_SELECTION, "페어링 디바이스 선택: name=${device.name}, address=${device.address}")
                                onDeviceSelected(device.address)
                            }
                        )
                    }
                }

                // 주변 기기 섹션
                item {
                    Text(
                        text = "주변 기기",
                        style = MaterialTheme.typography.titleMedium,
                        modifier = Modifier.padding(bottom = 8.dp)
                    )
                }

                if (isScanning) {
                    // 스캔 중 상태
                    item {
                        Box(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(vertical = 24.dp),
                            contentAlignment = Alignment.Center
                        ) {
                            Column(
                                horizontalAlignment = Alignment.CenterHorizontally,
                                verticalArrangement = Arrangement.spacedBy(12.dp)
                            ) {
                                CircularProgressIndicator()
                                Text(
                                    "스캔 중...",
                                    style = MaterialTheme.typography.bodyMedium
                                )
                                Button(onClick = onStopScan) {
                                    Text("중지")
                                }
                            }
                        }
                    }
                } else if (discovered.isEmpty()) {
                    if (devices.isEmpty()) {
                        // 페어링도 없고 발견된 기기도 없음 → 온보딩 카드 표시
                        item {
                            val context = LocalContext.current
                            EmptyOnboardingCard(
                                onOpenSystemBtSettings = {
                                    Log.i(TAG_DEVICE_SELECTION, "시스템 BT 설정 인텐트 호출")
                                    val intent = Intent(Settings.ACTION_BLUETOOTH_SETTINGS)
                                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                                    try {
                                        context.startActivity(intent)
                                    } catch (e: Exception) {
                                        Log.e(TAG_DEVICE_SELECTION, "시스템 BT 설정 인텐트 실패: ${e.message}", e)
                                    }
                                },
                                onStartScan = onStartScan,
                                onRefresh = onRefresh
                            )
                        }
                    } else {
                        // 페어링은 있지만 발견된 미페어링 기기는 0
                        item {
                            Box(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(vertical = 24.dp),
                                contentAlignment = Alignment.Center
                            ) {
                                Column(
                                    horizontalAlignment = Alignment.CenterHorizontally,
                                    verticalArrangement = Arrangement.spacedBy(12.dp)
                                ) {
                                    Text(
                                        "주변에 새 기기가 없습니다",
                                        style = MaterialTheme.typography.bodyMedium,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant
                                    )
                                    Button(onClick = onStartScan) { Text("스캔하기") }
                                }
                            }
                        }
                    }
                } else {
                    // 발견된 기기 목록 — 카테고리별 섹션 분리
                    val likely = discovered.filter { it.category == DeviceCategory.LIKELY_TARGET }
                    val otherNamed = discovered.filter { it.category == DeviceCategory.OTHER_NAMED }
                    val unknown = discovered.filter { it.category == DeviceCategory.UNKNOWN }

                    if (likely.isNotEmpty()) {
                        item {
                            Text(
                                text = "EmotionalChat 후보",
                                style = MaterialTheme.typography.titleSmall,
                                color = MaterialTheme.colorScheme.primary,
                                modifier = Modifier.padding(bottom = 4.dp)
                            )
                        }
                        items(likely) { device ->
                            DeviceCard(
                                device = device,
                                onClick = {
                                    Log.i(TAG_DEVICE_SELECTION, "후보 디바이스 선택: name=${device.name}, address=${device.address}")
                                    onDeviceSelected(device.address)
                                }
                            )
                        }
                    }
                    if (otherNamed.isNotEmpty()) {
                        item {
                            Text(
                                text = "기타 기기",
                                style = MaterialTheme.typography.titleSmall,
                                modifier = Modifier.padding(top = 8.dp, bottom = 4.dp)
                            )
                        }
                        items(otherNamed) { device ->
                            DeviceCard(
                                device = device,
                                onClick = {
                                    Log.i(TAG_DEVICE_SELECTION, "발견 디바이스 선택: name=${device.name}, address=${device.address}")
                                    onDeviceSelected(device.address)
                                }
                            )
                        }
                    }
                    if (unknown.isNotEmpty()) {
                        // Unknown 토글 상태는 item 내부의 Composable 상태로 관리
                        item {
                            var showUnknown by rememberSaveable { mutableStateOf(false) }
                            Column {
                                TextButton(onClick = { showUnknown = !showUnknown }) {
                                    Text(if (showUnknown) "Unknown ${unknown.size}개 숨기기" else "Unknown ${unknown.size}개 보기")
                                }
                                if (showUnknown) {
                                    unknown.forEach { device ->
                                        DeviceCard(
                                            device = device,
                                            onClick = {
                                                Log.i(TAG_DEVICE_SELECTION, "Unknown 디바이스 선택: address=${device.address}")
                                                onDeviceSelected(device.address)
                                            }
                                        )
                                        Spacer(modifier = Modifier.height(8.dp))
                                    }
                                }
                            }
                        }
                    }

                    item {
                        Button(
                            onClick = onStartScan,
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(vertical = 8.dp)
                        ) {
                            Text("다시 스캔")
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun DeviceCard(
    device: BluetoothDeviceInfo,
    onClick: () -> Unit
) {
    Card(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick),
        elevation = CardDefaults.cardElevation(defaultElevation = 2.dp)
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(16.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Icon(
                imageVector = Icons.Default.Bluetooth,
                contentDescription = null,
                tint = MaterialTheme.colorScheme.primary,
                modifier = Modifier.size(32.dp)
            )
            Spacer(modifier = Modifier.width(16.dp))
            Column {
                Text(
                    text = device.name,
                    style = MaterialTheme.typography.bodyLarge
                )
                Text(
                    text = device.address,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
        }
    }
}

@Composable
private fun BluetoothDisabledMessage() {
    val context = LocalContext.current
    Box(
        modifier = Modifier.fillMaxSize(),
        contentAlignment = Alignment.Center
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Icon(
                imageVector = Icons.Default.BluetoothDisabled,
                contentDescription = null,
                modifier = Modifier.size(64.dp),
                tint = MaterialTheme.colorScheme.error
            )
            Spacer(modifier = Modifier.height(16.dp))
            Text(
                text = "블루투스가 꺼져 있습니다",
                style = MaterialTheme.typography.titleMedium
            )
            Text(
                text = "블루투스를 켜야 디바이스에 연결할 수 있어요.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Spacer(modifier = Modifier.height(16.dp))
            Button(onClick = {
                Log.i(TAG_DEVICE_SELECTION, "ACTION_REQUEST_ENABLE 인텐트 호출")
                @Suppress("DEPRECATION")
                val intent = Intent(BluetoothAdapter.ACTION_REQUEST_ENABLE)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                try {
                    context.startActivity(intent)
                } catch (e: SecurityException) {
                    // BLUETOOTH_CONNECT 미허용 시 SecurityException 가능 — fallback 시스템 설정
                    Log.w(TAG_DEVICE_SELECTION, "REQUEST_ENABLE 권한 부족 → 시스템 설정 fallback: ${e.message}")
                    val fallback = Intent(Settings.ACTION_BLUETOOTH_SETTINGS)
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    context.startActivity(fallback)
                }
            }) {
                Text("블루투스 켜기")
            }
        }
    }
}

@Composable
private fun ConnectingIndicator() {
    Box(
        modifier = Modifier.fillMaxSize(),
        contentAlignment = Alignment.Center
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            CircularProgressIndicator()
            Spacer(modifier = Modifier.height(16.dp))
            Text(
                text = "연결 중...",
                style = MaterialTheme.typography.titleMedium
            )
        }
    }
}

private const val EXPECTED_PEER_NAME = "EmotionalChat"

@Composable
private fun EmptyOnboardingCard(
    onOpenSystemBtSettings: () -> Unit,
    onStartScan: () -> Unit,
    onRefresh: () -> Unit,
    modifier: Modifier = Modifier
) {
    Card(
        modifier = modifier.fillMaxWidth(),
        elevation = CardDefaults.cardElevation(defaultElevation = 2.dp)
    ) {
        Column(
            modifier = Modifier.padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text(
                text = "디바이스를 페어링해주세요",
                style = MaterialTheme.typography.titleLarge
            )
            Text(
                text = "1. RPi 디바이스 전원이 켜져 있는지 확인하세요.",
                style = MaterialTheme.typography.bodyMedium
            )
            Text(
                text = "2. 시스템 설정 → 블루투스에서 \"$EXPECTED_PEER_NAME\" 디바이스를 선택해 페어링하세요.",
                style = MaterialTheme.typography.bodyMedium
            )
            Text(
                text = "3. 페어링이 완료되면 이 화면으로 돌아오세요. 자동으로 갱신됩니다.",
                style = MaterialTheme.typography.bodyMedium
            )
            Spacer(modifier = Modifier.height(8.dp))
            Button(
                onClick = onOpenSystemBtSettings,
                modifier = Modifier.fillMaxWidth()
            ) {
                Text("시스템 설정에서 페어링하기")
            }
            Spacer(modifier = Modifier.height(4.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                OutlinedButton(
                    onClick = onRefresh,
                    modifier = Modifier.weight(1f)
                ) {
                    Text("새로고침")
                }
                OutlinedButton(
                    onClick = onStartScan,
                    modifier = Modifier.weight(1f)
                ) {
                    Text("주변 기기 스캔")
                }
            }
        }
    }
}
