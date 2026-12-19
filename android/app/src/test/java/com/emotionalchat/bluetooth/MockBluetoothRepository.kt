package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.CostClearAck
import com.emotionalchat.data.model.CostHistoryPage
import com.emotionalchat.data.model.CostSummary
import com.emotionalchat.data.model.DeviceStatus
import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.Settings
import com.emotionalchat.data.model.ConversationEntryData
import com.emotionalchat.data.model.WifiNetwork
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow

class MockBluetoothRepository : IBluetoothRepository {

    override val connectionState = MutableStateFlow(ConnectionState.DISCONNECTED)
    override val deviceStatus = MutableStateFlow(DeviceStatus())

    val _incomingMessages = MutableSharedFlow<ChatMessage>()
    override val incomingMessages: Flow<ChatMessage> = _incomingMessages

    val _settingAcks = MutableSharedFlow<SettingAck>()
    override val settingAcks: Flow<SettingAck> = _settingAcks

    val _settingsResponse = MutableSharedFlow<Settings>()
    override val settingsResponse: Flow<Settings> = _settingsResponse

    val _errors = MutableSharedFlow<BluetoothError>()
    override val errors: Flow<BluetoothError> = _errors

    override val isReconnecting = MutableStateFlow(false)
    override val pendingMessageCount = MutableStateFlow(0)

    // ── 신규: Wi-Fi Flow ─────────────────────────────────────────
    override val wifiDeviceInfo = MutableStateFlow<IncomingMessage.WifiDeviceInfo?>(null)

    val _wifiScanResult = MutableSharedFlow<IncomingMessage.WifiScanResult>()
    override val wifiScanResult: SharedFlow<IncomingMessage.WifiScanResult> = _wifiScanResult

    val _wifiConnectAck = MutableSharedFlow<IncomingMessage.WifiConnectAck>()
    override val wifiConnectAck: SharedFlow<IncomingMessage.WifiConnectAck> = _wifiConnectAck

    val _wifiStatus = MutableSharedFlow<IncomingMessage.WifiStatus>()
    override val wifiStatus: SharedFlow<IncomingMessage.WifiStatus> = _wifiStatus

    // ── 신규: Pipeline & History Flow ──────────────────────────
    val _pipelineStatus = MutableStateFlow<IncomingMessage.PipelineStatus?>(null)
    override val pipelineStatus: StateFlow<IncomingMessage.PipelineStatus?> = _pipelineStatus

    val _conversationHistory = MutableSharedFlow<IncomingMessage.ConversationHistory>()
    override val conversationHistory: SharedFlow<IncomingMessage.ConversationHistory> = _conversationHistory

    // Phase 3: 스트리밍 partial 응답
    val _streamingPartials = MutableSharedFlow<IncomingMessage.ConversationEntryPartial>()
    override val streamingPartials: SharedFlow<IncomingMessage.ConversationEntryPartial> = _streamingPartials

    // ── 신규: Memory Flow ────────────────────────────────────
    val _memoryListResult = MutableSharedFlow<IncomingMessage.MemoryListResult>()
    override val memoryListResult: SharedFlow<IncomingMessage.MemoryListResult> = _memoryListResult

    val _memoryDeleteAck = MutableSharedFlow<IncomingMessage.MemoryDeleteAck>()
    override val memoryDeleteAck: SharedFlow<IncomingMessage.MemoryDeleteAck> = _memoryDeleteAck

    val _memoryClearAck = MutableSharedFlow<IncomingMessage.MemoryClearAck>()
    override val memoryClearAck: SharedFlow<IncomingMessage.MemoryClearAck> = _memoryClearAck

    val _memoryStatsResult = MutableSharedFlow<IncomingMessage.MemoryStatsResult>()
    override val memoryStatsResult: SharedFlow<IncomingMessage.MemoryStatsResult> = _memoryStatsResult

    val _conversationClearAck = MutableSharedFlow<IncomingMessage.ConversationClearAck>()
    override val conversationClearAck: SharedFlow<IncomingMessage.ConversationClearAck> = _conversationClearAck

    val _profileResult = MutableSharedFlow<IncomingMessage.ProfileResult>()
    override val profileResult: SharedFlow<IncomingMessage.ProfileResult> = _profileResult

    val _profileFactDeleteAck = MutableSharedFlow<IncomingMessage.ProfileFactDeleteAck>()
    override val profileFactDeleteAck: SharedFlow<IncomingMessage.ProfileFactDeleteAck> = _profileFactDeleteAck

    // ── 신규: 오디오 스트리밍 Flow ─────────────────────────────
    val _audioStreamAck = MutableSharedFlow<IncomingMessage.AudioStreamAck>()
    override val audioStreamAck: SharedFlow<IncomingMessage.AudioStreamAck> = _audioStreamAck

    // ── 신규: 비용 추적 Flow (Wave 3 — B3) ─────────────────────
    val _costSummary = MutableSharedFlow<CostSummary>()
    override val costSummary: SharedFlow<CostSummary> = _costSummary

    val _costHistoryPage = MutableSharedFlow<CostHistoryPage>()
    override val costHistoryPage: SharedFlow<CostHistoryPage> = _costHistoryPage

    val _costClearAck = MutableSharedFlow<CostClearAck>()
    override val costClearAck: SharedFlow<CostClearAck> = _costClearAck

    // ── 비용 추적 호출 기록 ─────────────────────────────────
    var costSummaryRequestCount = 0
    val sentCostHistoryRequests = mutableListOf<Pair<Int, Int>>()
    var costClearRequestCount = 0

    // ── Discovery Flow ───────────────────────────────────────────
    override val discoveredDevices = MutableStateFlow<List<BluetoothDeviceInfo>>(emptyList())
    override val isDiscovering = MutableStateFlow(false)

    // ── 기존 호출 기록 ───────────────────────────────────────────
    val sentSettings = mutableListOf<Pair<String, String>>()
    val sentMicControls = mutableListOf<Boolean>()
    val sentChats = mutableListOf<String>()
    val sentWifiConfigs = mutableListOf<Pair<String, String>>()
    var settingsRequestCount = 0
    var pongCount = 0
    var connectAddress: String? = null
    var disconnectCount = 0

    // ── 신규 호출 기록 ───────────────────────────────────────────
    var wifiScanRequestCount = 0
    val sentWifiConnectRequests = mutableListOf<Pair<String, String>>()
    val sentHistoryRequests = mutableListOf<Pair<String?, Int>>()

    // ── 메모리 호출 기록 ──────────────────────────────────────
    var memoryListRequestCount = 0
    val sentMemoryDeleteRequests = mutableListOf<Int>()
    var memoryClearRequestCount = 0
    var memoryStatsRequestCount = 0
    var conversationClearRequestCount = 0
    var profileRequestCount = 0
    val sentProfileFactDeleteRequests = mutableListOf<Pair<String, String>>()

    // ── Discovery 호출 기록 ──────────────────────────────────────────
    var startDiscoveryCount = 0
    var stopDiscoveryCount = 0

    // ── 기존 메서드 ──────────────────────────────────────────────

    override suspend fun getPairedDevices(): List<BluetoothDeviceInfo> =
        listOf(BluetoothDeviceInfo("EmotionalChat", "AA:BB:CC:DD:EE:FF"))

    override suspend fun startDiscovery() {
        startDiscoveryCount++
        isDiscovering.value = true
    }

    override suspend fun stopDiscovery() {
        stopDiscoveryCount++
        isDiscovering.value = false
    }

    override suspend fun connect(address: String): Result<Unit> {
        connectAddress = address
        connectionState.value = ConnectionState.CONNECTED
        return Result.success(Unit)
    }

    override suspend fun disconnect() {
        disconnectCount++
        connectionState.value = ConnectionState.DISCONNECTED
    }

    override suspend fun sendSetting(key: String, value: String): Result<Unit> {
        sentSettings.add(key to value)
        return Result.success(Unit)
    }

    override suspend fun sendMicControl(enabled: Boolean): Result<Unit> {
        sentMicControls.add(enabled)
        return Result.success(Unit)
    }

    override suspend fun sendChat(text: String, clientMsgId: String?): Result<Unit> {
        sentChats.add(text)
        return Result.success(Unit)
    }

    override suspend fun sendWifiConfig(ssid: String, password: String): Result<Unit> {
        sentWifiConfigs.add(ssid to password)
        return Result.success(Unit)
    }

    override suspend fun sendStatusRequest(): Result<Unit> =
        Result.success(Unit)

    override suspend fun sendSettingsRequest(): Result<Unit> {
        settingsRequestCount++
        return Result.success(Unit)
    }

    override suspend fun sendPong(): Result<Unit> {
        pongCount++
        return Result.success(Unit)
    }

    // ── 신규 메서드 ──────────────────────────────────────────────

    override suspend fun sendWifiScanRequest(): Result<Unit> {
        wifiScanRequestCount++
        return Result.success(Unit)
    }

    override suspend fun sendWifiConnectRequest(ssid: String, password: String): Result<Unit> {
        sentWifiConnectRequests.add(ssid to password)
        return Result.success(Unit)
    }

    override suspend fun sendConversationHistoryRequest(beforeId: String?, limit: Int): Result<Unit> {
        sentHistoryRequests.add(beforeId to limit)
        return Result.success(Unit)
    }

    // ── 메모리 전송 메서드 ────────────────────────────────────
    override suspend fun sendMemoryListRequest(category: String?, limit: Int): Result<Unit> {
        memoryListRequestCount++
        return Result.success(Unit)
    }
    override suspend fun sendMemoryDeleteRequest(memoryId: Int): Result<Unit> {
        sentMemoryDeleteRequests.add(memoryId)
        return Result.success(Unit)
    }
    override suspend fun sendMemoryClearRequest(): Result<Unit> {
        memoryClearRequestCount++
        return Result.success(Unit)
    }
    override suspend fun sendMemoryStatsRequest(): Result<Unit> {
        memoryStatsRequestCount++
        return Result.success(Unit)
    }
    override suspend fun sendConversationClearRequest(): Result<Unit> {
        conversationClearRequestCount++
        return Result.success(Unit)
    }
    override suspend fun sendProfileRequest(): Result<Unit> {
        profileRequestCount++
        return Result.success(Unit)
    }
    override suspend fun sendProfileFactDeleteRequest(fact: String, category: String): Result<Unit> {
        sentProfileFactDeleteRequests.add(fact to category)
        return Result.success(Unit)
    }

    // ── 오디오 스트리밍 전송 메서드 ────────────────────────────────
    var audioStreamStartCount = 0
    var audioStreamStopCount = 0
    val sentAudioChunks = mutableListOf<Pair<String, Int>>()

    override suspend fun sendAudioStreamStart(sampleRate: Int, channels: Int, encoding: String): Result<Unit> {
        audioStreamStartCount++
        return Result.success(Unit)
    }

    override suspend fun sendAudioChunk(data: String, seq: Int): Result<Unit> {
        sentAudioChunks.add(data to seq)
        return Result.success(Unit)
    }

    override suspend fun sendAudioStreamStop(): Result<Unit> {
        audioStreamStopCount++
        return Result.success(Unit)
    }

    // ── 이미지 스트리밍 전송 메서드 (Wave 3 C1) ────────────────
    /** 시작 호출 기록: imageId, totalChunks, totalBytes, mimeType, text, w, h */
    val sentImageStreamStarts =
        mutableListOf<Triple<String, Int, Int>>()  // (imageId, totalChunks, totalBytes)
    val sentImageStreamStartsFull =
        mutableListOf<ImageStreamStartCall>()
    val sentImageChunks = mutableListOf<ImageChunkCall>()
    val sentImageStreamStops = mutableListOf<String>()

    data class ImageStreamStartCall(
        val imageId: String,
        val totalChunks: Int,
        val totalBytes: Int,
        val mimeType: String,
        val text: String,
        val width: Int,
        val height: Int
    )

    data class ImageChunkCall(val imageId: String, val seq: Int, val data: String)

    override suspend fun sendImageStreamStart(
        imageId: String,
        totalChunks: Int,
        totalBytes: Int,
        mimeType: String,
        text: String,
        width: Int,
        height: Int
    ): Result<Unit> {
        sentImageStreamStarts.add(Triple(imageId, totalChunks, totalBytes))
        sentImageStreamStartsFull.add(
            ImageStreamStartCall(imageId, totalChunks, totalBytes, mimeType, text, width, height)
        )
        return Result.success(Unit)
    }

    override suspend fun sendImageChunk(imageId: String, seq: Int, data: String): Result<Unit> {
        sentImageChunks.add(ImageChunkCall(imageId, seq, data))
        return Result.success(Unit)
    }

    override suspend fun sendImageStreamStop(imageId: String): Result<Unit> {
        sentImageStreamStops.add(imageId)
        return Result.success(Unit)
    }

    // ── 비용 추적 전송 메서드 ────────────────────────────────
    override suspend fun sendCostSummaryRequest(): Result<Unit> {
        costSummaryRequestCount++
        return Result.success(Unit)
    }

    override suspend fun sendCostHistoryRequest(page: Int, pageSize: Int): Result<Unit> {
        sentCostHistoryRequests.add(page to pageSize)
        return Result.success(Unit)
    }

    override suspend fun sendCostClearRequest(): Result<Unit> {
        costClearRequestCount++
        return Result.success(Unit)
    }

    // ── 비용 추적 시뮬레이션 헬퍼 ─────────────────────────
    suspend fun simulateCostSummary(summary: CostSummary) {
        _costSummary.emit(summary)
    }

    suspend fun simulateCostHistoryPage(page: CostHistoryPage) {
        _costHistoryPage.emit(page)
    }

    suspend fun simulateCostClearAck(ack: CostClearAck) {
        _costClearAck.emit(ack)
    }

    // ── 테스트 시뮬레이션 헬퍼 ──────────────────────────────────

    /**
     * 블루투스 연결 직후 RPi가 자동 전송하는 Wi-Fi 디바이스 정보를 시뮬레이션.
     */
    fun simulateWifiDeviceInfo(
        wifiConnected: Boolean = true,
        ssid: String = "TestNetwork",
        ip: String = "192.168.1.100",
        signal: Int = -52,
        security: String = "WPA2",
        frequency: String = "5GHz",
        hostname: String = "emotionalchat",
        mac: String = "B8:27:EB:00:00:00"
    ) {
        wifiDeviceInfo.value = IncomingMessage.WifiDeviceInfo(
            wifiConnected = wifiConnected,
            ssid = ssid,
            ip = ip,
            signal = signal,
            security = security,
            frequency = frequency,
            hostname = hostname,
            mac = mac
        )
    }

    /**
     * Wi-Fi 미연결 상태의 디바이스 정보를 시뮬레이션.
     * R1 요구사항: 미연결 시 빈값 표시 테스트용.
     */
    fun simulateWifiDeviceInfoDisconnected() {
        wifiDeviceInfo.value = IncomingMessage.WifiDeviceInfo(
            wifiConnected = false,
            ssid = "",
            ip = "",
            signal = 0,
            security = "",
            frequency = "",
            hostname = "emotionalchat",
            mac = "B8:27:EB:00:00:00"
        )
    }

    /**
     * Wi-Fi 스캔 결과를 시뮬레이션.
     */
    suspend fun simulateWifiScanResult(networks: List<WifiNetwork>) {
        _wifiScanResult.emit(IncomingMessage.WifiScanResult(networks = networks))
    }

    /**
     * 기본 테스트용 Wi-Fi 스캔 결과를 시뮬레이션 (3개 네트워크).
     */
    suspend fun simulateWifiScanResultDefault() {
        simulateWifiScanResult(
            listOf(
                WifiNetwork(
                    ssid = "HomeNetwork",
                    signal = -45,
                    signalBars = 4,
                    security = "WPA2",
                    frequency = "5GHz",
                    connected = false
                ),
                WifiNetwork(
                    ssid = "OfficeWifi",
                    signal = -72,
                    signalBars = 2,
                    security = "WPA2",
                    frequency = "2.4GHz",
                    connected = true
                ),
                WifiNetwork(
                    ssid = "OpenHotspot",
                    signal = -65,
                    signalBars = 3,
                    security = "open",
                    frequency = "2.4GHz",
                    connected = false
                )
            )
        )
    }

    /**
     * Wi-Fi 연결 수락 확인을 시뮬레이션.
     */
    suspend fun simulateWifiConnectAck(ssid: String, accepted: Boolean = true) {
        _wifiConnectAck.emit(IncomingMessage.WifiConnectAck(ssid = ssid, accepted = accepted))
    }

    /**
     * Wi-Fi 연결 진행 상황을 시뮬레이션.
     */
    suspend fun simulateWifiStatus(
        ssid: String,
        phase: String,
        message: String,
        ip: String = "",
        internet: Boolean = false,
        errorCode: String = ""
    ) {
        _wifiStatus.emit(
            IncomingMessage.WifiStatus(
                ssid = ssid,
                phase = phase,
                message = message,
                ip = ip,
                internet = internet,
                errorCode = errorCode
            )
        )
    }

    /**
     * Wi-Fi 연결 성공 시나리오 전체를 시뮬레이션.
     * A2, A3 팀이 성공 플로우 테스트 시 한 번에 호출 가능.
     */
    suspend fun simulateWifiConnectSuccess(ssid: String, ip: String = "192.168.1.100") {
        simulateWifiConnectAck(ssid, accepted = true)
        simulateWifiStatus(ssid, "connecting", "연결 시도 중...")
        simulateWifiStatus(ssid, "authenticating", "인증 진행 중...")
        simulateWifiStatus(ssid, "obtaining_ip", "IP 주소 획득 중...")
        simulateWifiStatus(ssid, "testing_internet", "인터넷 연결 테스트 중...")
        simulateWifiStatus(ssid, "connected", "Wi-Fi 연결 성공", ip = ip, internet = true)
    }

    /**
     * Wi-Fi 연결 실패 시나리오를 시뮬레이션.
     * A2, A3 팀이 실패 플로우 테스트 시 한 번에 호출 가능.
     */
    suspend fun simulateWifiConnectFailure(
        ssid: String,
        errorCode: String = "WRONG_PASSWORD",
        message: String = "비밀번호가 올바르지 않습니다"
    ) {
        simulateWifiConnectAck(ssid, accepted = true)
        simulateWifiStatus(ssid, "connecting", "연결 시도 중...")
        simulateWifiStatus(ssid, "failed", message, errorCode = errorCode)
    }

    /**
     * 발견된 주변 기기를 시뮬레이션.
     * BroadcastReceiver의 ACTION_FOUND를 시뮬레이션하여 discoveredDevices에 추가.
     */
    suspend fun simulatePipelineStatus(phase: String, message: String) {
        _pipelineStatus.value = IncomingMessage.PipelineStatus(phase, message)
    }

    suspend fun simulateConversationHistory(
        entries: List<ConversationEntryData>,
        total: Int,
        hasMore: Boolean
    ) {
        _conversationHistory.emit(
            IncomingMessage.ConversationHistory(entries, total, hasMore)
        )
    }

    fun simulateDiscoveredDevice(device: BluetoothDeviceInfo) {
        val currentList = discoveredDevices.value.toMutableList()
        if (!currentList.any { it.address == device.address }) {
            currentList.add(device)
            discoveredDevices.value = currentList
        }
    }
}
