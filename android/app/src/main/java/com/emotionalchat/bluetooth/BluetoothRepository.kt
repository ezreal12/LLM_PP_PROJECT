package com.emotionalchat.bluetooth

import android.content.Context
import android.util.Log
import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.CostClearAck
import com.emotionalchat.data.model.CostHistoryPage
import com.emotionalchat.data.model.CostSummary
import com.emotionalchat.data.model.DeviceStatus
import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.OutgoingMessage
import com.emotionalchat.data.model.Settings
import com.emotionalchat.ui.BT_INIT_TIMEOUT_MS
import com.emotionalchat.ui.BT_READ_TIMEOUT_MS
import com.emotionalchat.ui.BT_SEND_TIMEOUT_MS
import com.emotionalchat.ui.HEARTBEAT_INTERVAL_MS
import com.emotionalchat.ui.RESEND_DELAY_MS
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.coroutines.TimeoutCancellationException
import java.io.IOException
import java.util.concurrent.TimeoutException
import java.util.concurrent.atomic.AtomicLong

/**
 * IBluetoothRepository 구현체.
 *
 * BluetoothService와 BluetoothConnectionManager를 사용하여
 * 실제 블루투스 통신을 수행하며, 수신 메시지를 적절한 Flow로 라우팅한다.
 */
class BluetoothRepository(
    private val service: BluetoothService,
    private val scope: CoroutineScope = CoroutineScope(Dispatchers.IO + SupervisorJob()),
    private val connectionManager: BluetoothConnectionManager? = null,
    private val context: Context? = null,
    private val ioDispatcher: kotlinx.coroutines.CoroutineDispatcher = Dispatchers.IO
) : IBluetoothRepository {

    companion object {
        private const val TAG = "BluetoothRepository"
    }

    // ============================================================
    // 로깅용 상관 ID (페이로드에 포함하지 않음 — 로그에만 사용)
    // ============================================================
    /** 클라이언트 송신 메시지에 부여하는 단조 카운터. 서버 로그와 상관 분석용. */
    private val clientMsgIdCounter = AtomicLong(0L)

    /** 마지막 Ping 수신 시각 (Pong 송신 후 RTT 계산용) */
    @Volatile private var lastPingReceivedTs: Long = 0L

    // ============================================================
    // 재연결 관리
    // ============================================================

    /** 마지막으로 연결한 디바이스 주소 (재연결용) */
    private var lastAddress: String? = null

    /** MessageParser (재연결 시 버퍼 리셋용) */
    private val messageParser = MessageParser(service.protocol)

    /** 수신 루프 코루틴 Job */
    private var receiveJob: Job? = null

    /** 전송 실패한 메시지 큐 (재연결 후 재전송용) */
    private val pendingMessageQueue = PendingMessageQueue()

    /** 초기화 완료 여부 */
    private var initializationComplete = false

    /** 초기화 타임아웃 Job */
    private var initializationTimeout: Job? = null

    /**
     * 펜딩 메시지 큐에 메시지를 추가하고 카운트를 업데이트한다.
     */
    private fun addToPendingQueue(message: OutgoingMessage) {
        if (pendingMessageQueue.add(message)) {
            _pendingMessageCount.value = pendingMessageQueue.size()
        }
    }

    /** 재연결 매니저 */
    private val reconnectionManager = ReconnectionManager(
        scope = scope,
        onReconnectAttempt = {
            val addr = lastAddress
            if (addr != null && connectionManager != null) {
                connectionManager.connect(addr).also { result ->
                    if (result.isSuccess) {
                        service.updateConnectionState(ConnectionState.CONNECTED)
                    }
                }
            } else if (addr != null) {
                Log.e(TAG, "ConnectionManager 없음 - 재연결 불가")
                Result.failure(IllegalStateException("ConnectionManager 필수"))
            } else {
                Result.failure(IllegalStateException("연결할 디바이스 주소가 없음"))
            }
        },
        onReconnected = {
            // reset()은 suspend 함수이므로 코루틴 스코프에서 호출
            scope.launch {
                messageParser.reset()
                startReceiveLoop()
                startInitialization()

                // 이전 송신 실패 메시지 재전송 (순차 실행으로 순서 보장)
                val pendingMessages = pendingMessageQueue.drainAll()
                if (pendingMessages.isNotEmpty()) {
                    Log.i(TAG, "재연결 감지 - ${pendingMessages.size}개 메시지 재전송")

                    pendingMessages.forEachIndexed { idx, message ->
                        val resendStartTs = System.currentTimeMillis()
                        try {
                            when (message) {
                                is OutgoingMessage.Chat -> sendChat(message.text, message.clientMsgId)
                                is OutgoingMessage.Setting -> sendSetting(message.key, message.value)
                                is OutgoingMessage.MicControl -> sendMicControl(message.enabled)
                                is OutgoingMessage.WifiConfig -> sendWifiConfig(message.ssid, message.password)
                                else -> {} // StatusRequest, SettingsRequest, Pong는 재전송하지 않음
                            }
                            delay(RESEND_DELAY_MS)  // 재전송 사이 대기 (네트워크 안정화)
                            val resendDurMs = System.currentTimeMillis() - resendStartTs
                            Log.i(
                                TAG,
                                "[resend] ok idx=${idx + 1}/${pendingMessages.size}, type=${message.javaClass.simpleName}, " +
                                    "durMs=$resendDurMs, ts=$resendStartTs"
                            )
                        } catch (e: Exception) {
                            Log.e(
                                TAG,
                                "[resend] fail idx=${idx + 1}/${pendingMessages.size}, " +
                                    "type=${message.javaClass.simpleName}, ts=$resendStartTs, err=${e.message}",
                                e
                            )
                        }
                    }
                    _pendingMessageCount.value = 0  // 재전송 완료 후 초기화
                }
            }
        },
        onMaxRetriesExceeded = {
            service.updateConnectionState(ConnectionState.ERROR)
        }
    )

    /** 재연결 시도 중 여부 */
    override val isReconnecting: StateFlow<Boolean>
        get() = reconnectionManager.isReconnecting

    // ============================================================
    // StateFlow / SharedFlow 선언
    // ============================================================

    /** 연결 상태는 service에 위임 */
    override val connectionState: StateFlow<ConnectionState>
        get() = service.connectionState

    private val _deviceStatus = MutableStateFlow(DeviceStatus())
    override val deviceStatus: StateFlow<DeviceStatus> = _deviceStatus.asStateFlow()

    private val _incomingMessages = MutableSharedFlow<ChatMessage>()
    override val incomingMessages: Flow<ChatMessage> = _incomingMessages.asSharedFlow()

    private val _settingAcks = MutableSharedFlow<SettingAck>()
    override val settingAcks: Flow<SettingAck> = _settingAcks.asSharedFlow()

    private val _settingsResponse = MutableSharedFlow<Settings>()
    override val settingsResponse: Flow<Settings> = _settingsResponse.asSharedFlow()

    private val _errors = MutableSharedFlow<BluetoothError>()
    override val errors: Flow<BluetoothError> = _errors.asSharedFlow()

    private val _pendingMessageCount = MutableStateFlow(0)
    override val pendingMessageCount: StateFlow<Int> = _pendingMessageCount.asStateFlow()

    // ── 신규: PipelineStatus / ConversationHistory Flow ──────────
    private val _pipelineStatus = MutableStateFlow<IncomingMessage.PipelineStatus?>(null)
    override val pipelineStatus: StateFlow<IncomingMessage.PipelineStatus?> = _pipelineStatus.asStateFlow()

    private val _conversationHistory = MutableSharedFlow<IncomingMessage.ConversationHistory>()
    override val conversationHistory: SharedFlow<IncomingMessage.ConversationHistory> = _conversationHistory.asSharedFlow()

    // ── Phase 3: LLM 스트리밍 partial Flow ────────────────────────
    private val _streamingPartials = MutableSharedFlow<IncomingMessage.ConversationEntryPartial>(
        extraBufferCapacity = 64  // 토큰 burst 흡수
    )
    override val streamingPartials: SharedFlow<IncomingMessage.ConversationEntryPartial> = _streamingPartials.asSharedFlow()

    // ── 신규: Wi-Fi 관련 Flow ────────────────────────────────────
    private val _wifiDeviceInfo = MutableStateFlow<IncomingMessage.WifiDeviceInfo?>(null)
    override val wifiDeviceInfo: StateFlow<IncomingMessage.WifiDeviceInfo?> = _wifiDeviceInfo.asStateFlow()

    private val _wifiScanResult = MutableSharedFlow<IncomingMessage.WifiScanResult>()
    override val wifiScanResult: SharedFlow<IncomingMessage.WifiScanResult> = _wifiScanResult.asSharedFlow()

    private val _wifiConnectAck = MutableSharedFlow<IncomingMessage.WifiConnectAck>()
    override val wifiConnectAck: SharedFlow<IncomingMessage.WifiConnectAck> = _wifiConnectAck.asSharedFlow()

    private val _wifiStatus = MutableSharedFlow<IncomingMessage.WifiStatus>()
    override val wifiStatus: SharedFlow<IncomingMessage.WifiStatus> = _wifiStatus.asSharedFlow()

    // ── 신규: 메모리 관리 Flow ─────────────────────────────────────
    private val _memoryListResult = MutableSharedFlow<IncomingMessage.MemoryListResult>()
    override val memoryListResult: SharedFlow<IncomingMessage.MemoryListResult> = _memoryListResult.asSharedFlow()
    private val _memoryDeleteAck = MutableSharedFlow<IncomingMessage.MemoryDeleteAck>()
    override val memoryDeleteAck: SharedFlow<IncomingMessage.MemoryDeleteAck> = _memoryDeleteAck.asSharedFlow()
    private val _memoryClearAck = MutableSharedFlow<IncomingMessage.MemoryClearAck>()
    override val memoryClearAck: SharedFlow<IncomingMessage.MemoryClearAck> = _memoryClearAck.asSharedFlow()
    private val _memoryStatsResult = MutableSharedFlow<IncomingMessage.MemoryStatsResult>()
    override val memoryStatsResult: SharedFlow<IncomingMessage.MemoryStatsResult> = _memoryStatsResult.asSharedFlow()
    private val _conversationClearAck = MutableSharedFlow<IncomingMessage.ConversationClearAck>()
    override val conversationClearAck: SharedFlow<IncomingMessage.ConversationClearAck> = _conversationClearAck.asSharedFlow()
    private val _profileResult = MutableSharedFlow<IncomingMessage.ProfileResult>()
    override val profileResult: SharedFlow<IncomingMessage.ProfileResult> = _profileResult.asSharedFlow()
    private val _profileFactDeleteAck = MutableSharedFlow<IncomingMessage.ProfileFactDeleteAck>()
    override val profileFactDeleteAck: SharedFlow<IncomingMessage.ProfileFactDeleteAck> = _profileFactDeleteAck.asSharedFlow()

    // ── 신규: 오디오 스트리밍 Flow ─────────────────────────────────
    private val _audioStreamAck = MutableSharedFlow<IncomingMessage.AudioStreamAck>()
    override val audioStreamAck: SharedFlow<IncomingMessage.AudioStreamAck> = _audioStreamAck.asSharedFlow()

    // ── 신규: 비용 추적 Flow (Wave 3 — B3) ─────────────────────────
    private val _costSummary = MutableSharedFlow<CostSummary>()
    override val costSummary: SharedFlow<CostSummary> = _costSummary.asSharedFlow()

    private val _costHistoryPage = MutableSharedFlow<CostHistoryPage>()
    override val costHistoryPage: SharedFlow<CostHistoryPage> = _costHistoryPage.asSharedFlow()

    private val _costClearAck = MutableSharedFlow<CostClearAck>()
    override val costClearAck: SharedFlow<CostClearAck> = _costClearAck.asSharedFlow()

    // ── Discovery 관련 Flow (connectionManager에 위임) ─────────────────
    /** Discovery로 발견된 주변 기기 목록 (connectionManager에 위임) */
    override val discoveredDevices: StateFlow<List<BluetoothDeviceInfo>>
        get() = connectionManager?.discoveredDevices
            ?: MutableStateFlow<List<BluetoothDeviceInfo>>(emptyList()).asStateFlow()

    /** Discovery(스캔) 진행 여부 (connectionManager에 위임) */
    override val isDiscovering: StateFlow<Boolean>
        get() = connectionManager?.isDiscovering
            ?: MutableStateFlow(false).asStateFlow()

    // ============================================================
    // 디바이스 관리
    // ============================================================

    /**
     * 페어링된 블루투스 디바이스 목록을 반환한다.
     * ConnectionManager가 있으면 실제 페어링된 디바이스 반환, 없으면 빈 리스트.
     */
    override suspend fun getPairedDevices(): List<BluetoothDeviceInfo> {
        Log.i(TAG, "===== getPairedDevices 시작 =====")
        Log.d(TAG, "connectionManager null 여부: ${connectionManager == null}")
        val devices = connectionManager?.getPairedDevices() ?: emptyList()
        Log.i(TAG, "getPairedDevices 결과: ${devices.size}개 디바이스")
        devices.forEachIndexed { index, device ->
            Log.d(TAG, "  페어링 디바이스[$index]: name='${device.name}', address='${device.address}'")
        }
        Log.i(TAG, "===== getPairedDevices 완료 =====")
        return devices
    }

    /**
     * Bluetooth Discovery(스캔)를 시작한다.
     * ConnectionManager와 Context가 있을 때만 실제 스캔 동작.
     * 발견된 기기는 connectionManager의 discoveredDevices StateFlow로 관찰 가능.
     */
    override suspend fun startDiscovery() {
        Log.i(TAG, "===== startDiscovery 시작 =====")
        Log.d(TAG, "connectionManager null 여부: ${connectionManager == null}")
        Log.d(TAG, "context null 여부: ${context == null}")
        if (connectionManager == null || context == null) {
            Log.w(TAG, "startDiscovery: ConnectionManager(${connectionManager == null}) 또는 Context(${context == null}) 없음 - 스캔 불가")
            Log.i(TAG, "===== startDiscovery 중단 (의존성 없음) =====")
            return
        }
        Log.i(TAG, "Discovery 시작 요청 → connectionManager.startDiscovery(context) 호출")
        connectionManager.startDiscovery(context)
        Log.i(TAG, "===== startDiscovery 완료 =====")
    }

    /**
     * Bluetooth Discovery(스캔)를 중지한다.
     * isDiscovering은 connectionManager의 BroadcastReceiver가 ACTION_DISCOVERY_FINISHED
     * 수신 시 자동으로 false로 설정된다.
     */
    override suspend fun stopDiscovery() {
        Log.i(TAG, "===== stopDiscovery 시작 =====")
        Log.d(TAG, "connectionManager null 여부: ${connectionManager == null}")
        connectionManager?.stopDiscovery()
        Log.i(TAG, "===== stopDiscovery 완료 =====")
    }

    /**
     * 특정 주소의 디바이스에 연결한다.
     * ConnectionManager가 있으면 실제 RFCOMM 연결, 없으면 상태 전환만.
     *
     * @param address 연결할 블루투스 디바이스 MAC 주소
     */
    override suspend fun connect(address: String): Result<Unit> {
        Log.i(TAG, "========== 블루투스 연결 시작: address=$address ==========")
        Log.d(TAG, "connectionManager null 여부: ${connectionManager == null}")
        Log.d(TAG, "현재 connectionState: ${service.connectionState.value}")
        lastAddress = address

        return if (connectionManager != null) {
            // 실제 블루투스 연결
            Log.d(TAG, "ConnectionManager 사용하여 RFCOMM 연결 시도")
            service.updateConnectionState(ConnectionState.CONNECTING)
            Log.d(TAG, "connectionManager.connect($address) 호출 시작...")
            val result = connectionManager.connect(address)
            Log.d(TAG, "connectionManager.connect($address) 반환: isSuccess=${result.isSuccess}, error=${result.exceptionOrNull()?.message}")
            if (result.isSuccess) {
                Log.i(TAG, "블루투스 연결 성공 → CONNECTED 상태 전환")
                service.updateConnectionState(ConnectionState.CONNECTED)
                // onConnected() -> onReconnected 콜백에서 startReceiveLoop, sendStatusRequest, sendSettingsRequest 호출
                // 여기서 중복 호출하면 수신 루프가 2개 동시 실행되어 InputStream 데이터 경쟁 발생!
                Log.d(TAG, "reconnectionManager.onConnected() 호출")
                reconnectionManager.onConnected()
            } else {
                Log.e(TAG, "블루투스 연결 실패: ${result.exceptionOrNull()?.message}", result.exceptionOrNull())
                service.updateConnectionState(ConnectionState.ERROR)
            }
            Log.i(TAG, "========== 블루투스 연결 완료: address=$address, 결과=${if (result.isSuccess) "성공" else "실패"} ==========")
            result
        } else {
            Log.e(TAG, "ConnectionManager 없음 - 연결 불가")
            service.updateConnectionState(ConnectionState.ERROR)
            Log.i(TAG, "========== 블루투스 연결 완료: address=$address, 결과=실패 (ConnectionManager null) ==========")
            Result.failure(IllegalStateException("ConnectionManager 필수"))
        }
    }

    /**
     * 현재 연결을 해제한다.
     */
    override suspend fun disconnect() {
        Log.i(TAG, "========== 블루투스 연결 해제 시작 ==========")
        receiveJob?.cancel()
        receiveJob = null
        reconnectionManager.cancel()
        service.closeStreams()
        Log.i(TAG, "블루투스 연결 해제 완료")
    }

    /** 연결 손실 시 수신 루프 정지 → 상태 DISCONNECTED → 자동 재연결 스케줄. */
    fun onConnectionLost() {
        val ts = System.currentTimeMillis()
        // WARN: 연결 끊김 — 서버 disconnect 로그 시각과 비교해서 어느 쪽이 먼저 감지했는지 판단
        Log.w(
            TAG,
            "[connLost] 연결 끊김 감지! ts=$ts, lastAddress=$lastAddress, " +
                "pendingQueueDepth=${pendingMessageQueue.size()}, prevState=${service.connectionState.value}"
        )
        receiveJob?.cancel()
        initializationTimeout?.cancel()  // 추가: 초기화 타임아웃 정리
        receiveJob = null
        initializationTimeout = null  // 추가: 명시적 초기화
        service.updateConnectionState(ConnectionState.DISCONNECTED)
        reconnectionManager.scheduleReconnect()
    }

    // ============================================================
    // 수신 루프 (Receive Loop)
    // ============================================================

    /** InputStream에서 데이터를 읽어 MessageParser → processIncomingMessage로 라우팅하는 루프. */
    private fun startReceiveLoop() {
        Log.i(TAG, "========== 수신 루프 시작 ==========")
        receiveJob?.cancel()
        receiveJob = scope.launch {
            try {
                val inputStream = service.getInputStream()
                if (inputStream == null) {
                    Log.e(TAG, "수신 루프 시작 실패: InputStream이 null입니다! 소켓이 제대로 연결되지 않았습니다.")
                    return@launch
                }
                Log.d(TAG, "InputStream 획득 성공: class=${inputStream::class.java.name}")

                // 5초마다 수신 대기 상태 확인 로그 (실제 heartbeat ping/pong과 무관)
                var lastDataTime = System.currentTimeMillis()
                val heartbeatJob = launch {
                    while (isActive) {
                        delay(HEARTBEAT_INTERVAL_MS)
                        val elapsed = (System.currentTimeMillis() - lastDataTime) / 1000
                        Log.d(TAG, "수신 루프 활성 상태 확인: 마지막 데이터 수신으로부터 ${elapsed}초 경과")
                    }
                }

                // 블로킹 read로 데이터 수신 (블루투스 소켓 표준 패턴)
                // 소켓 close() 시 IOException 발생하여 루프 탈출
                Log.d(TAG, "수신 루프 진입 - 블로킹 read 모드 (타임아웃=${BT_READ_TIMEOUT_MS}ms)")
                try {
                    while (isActive) {
                        val data = withTimeoutOrNull(BT_READ_TIMEOUT_MS) {
                            withContext(ioDispatcher) {
                                val buffer = ByteArray(32768)
                                val bytesRead = inputStream.read(buffer)
                                if (bytesRead <= 0) {
                                    Log.w(TAG, "수신 루프: 스트림 끝(EOF) 또는 0바이트 감지 - bytesRead=$bytesRead")
                                    null
                                } else {
                                    lastDataTime = System.currentTimeMillis()
                                    // UTF-8 디코딩 (손상된 바이트 → '?' 대체 처리)
                                    val received = String(buffer, 0, bytesRead, Charsets.UTF_8)

                                    // 손상된 바이트가 포함된 경우 로깅
                                    if (received.contains('?') && bytesRead > 0) {
                                        val hexBytes = buffer.slice(0 until bytesRead)
                                            .joinToString(" ") { "%02X".format(it) }
                                        Log.w(TAG, "손상된 UTF-8 바이트 감지 (대체됨): $hexBytes")
                                    }

                                    Log.d(TAG, "========== 수신 데이터: ${bytesRead}바이트 ==========")
                                    Log.d(TAG, "수신 내용: '${received.trim()}'")
                                    received
                                }
                            }
                        }

                        if (data == null) {
                            Log.e(TAG, "수신 타임아웃 (${BT_READ_TIMEOUT_MS}ms) - native read 깨우기 위해 socket close 후 onConnectionLost")
                            // 코루틴 cancel은 native InputStream.read()를 깨우지 않으므로 직접 close
                            try { service.closeStreams() } catch (e: Exception) {
                                Log.w(TAG, "closeStreams 중 예외 (timeout 경로): ${e.message}")
                            }
                            onConnectionLost()
                            break
                        }

                        // MessageParser를 통해 완성된 메시지 추출
                        // suspend 함수이므로 코루틴 내에서 직접 호출 가능
                        val messages = messageParser.feed(data)
                        Log.d(TAG, "MessageParser 결과: ${messages.size}개 메시지 파싱됨")
                        for (msg in messages) {
                            Log.d(TAG, "파싱된 메시지 처리: ${msg::class.simpleName}")
                            processIncomingMessage(msg)
                        }
                    }
                } catch (e: TimeoutCancellationException) {
                    Log.e(TAG, "수신 루프 타임아웃 예외", e)
                    onConnectionLost()
                    return@launch
                } finally {
                    heartbeatJob.cancel()
                }
            } catch (e: Exception) {
                if (isActive) {
                    Log.e(TAG, "수신 루프 오류: ${e::class.simpleName}: ${e.message}", e)
                }
            }

            // 루프 종료 = 연결 끊김
            if (isActive) {
                Log.w(TAG, "수신 루프 종료 (isActive=true) -> 연결 끊김 처리")
                onConnectionLost()
            } else {
                Log.d(TAG, "수신 루프 정상 종료 (isActive=false)")
            }
        }
    }

    // ============================================================
    // 초기화 (Initialization)
    // ============================================================

    /**
     * 블루투스 연결 후 초기화 단계를 수행한다.
     *
     * 초기화 절차:
     * 1. 초기화 플래그 리셋
     * 2. 15초 타임아웃 설정
     * 3. status_request + settings_request 전송
     * 4. 15초 내에 Status 응답 수신 시 타임아웃 취소
     * 5. 15초 초과 시 경고 표시 (재연결 대신 모니터링 계속)
     */
    private suspend fun startInitialization() {
        Log.i(TAG, "========== 초기화 시작 (${BT_INIT_TIMEOUT_MS}ms 타임아웃) ==========")
        initializationComplete = false

        // 기존 타임아웃 명시적 취소
        initializationTimeout?.cancel()

        // 15초 타임아웃 설정
        initializationTimeout = scope.launch {
            try {
                delay(BT_INIT_TIMEOUT_MS)
                if (!initializationComplete) {
                    Log.w(TAG, "초기화 응답 없음 (${BT_INIT_TIMEOUT_MS}ms) - Heartbeat로 연결 상태 모니터링 계속")
                    // onConnectionLost() 호출하지 않음! → 무한 재연결 방지
                    // 수신 루프는 계속 동작 중이므로, RPi에서 나중에 응답이 오면 처리됨
                    // Heartbeat(ping)이 오면 연결이 살아있는 것으로 판단
                    _errors.emit(BluetoothError(
                        code = "INIT_TIMEOUT",
                        message = "서버 초기화 응답 대기 중..."
                    ))
                }
            } catch (e: CancellationException) {
                Log.d(TAG, "초기화 타임아웃 취소됨 (성공)")
            }
        }

        sendStatusRequest()
        sendSettingsRequest()
    }

    // ============================================================
    // 메시지 전송
    // ============================================================

    /**
     * 메시지 전송 공통 로직.
     * @param message 전송할 메시지
     * @param label 로그용 라벨
     * @param addToQueue 실패 시 재전송 큐에 저장할지 여부
     * @param useTimeout 5초 타임아웃 적용 여부 (StatusRequest/SettingsRequest는 false)
     */
    private suspend fun sendMessageInternal(
        message: OutgoingMessage,
        label: String,
        addToQueue: Boolean = false,
        useTimeout: Boolean = true
    ): Result<Unit> {
        val clientMsgId = clientMsgIdCounter.incrementAndGet()
        val sendStartTs = System.currentTimeMillis()
        val connState = service.connectionState.value
        // INFO: 송신 시작 한 줄 — 서버 RFCOMM 수신 로그와 1-1 매칭 (clientMsgId 부여)
        Log.i(
            TAG,
            "[send] start clientMsgId=$clientMsgId, type=${message.type}, label='$label', " +
                "connState=$connState, addToQueue=$addToQueue, useTimeout=$useTimeout, ts=$sendStartTs"
        )
        return try {
            val data = service.prepareMessage(message)
            if (useTimeout) {
                withTimeoutOrNull(BT_SEND_TIMEOUT_MS) {
                    withContext(ioDispatcher) { service.sendData(data) }
                } ?: throw TimeoutException("송신 타임아웃 (${BT_SEND_TIMEOUT_MS}ms 초과)")
            } else {
                service.sendData(data)
            }
            val durMs = System.currentTimeMillis() - sendStartTs
            // INFO: 송신 완료 — durMs로 클라 측 송신 지연 측정. 서버 수신 시각과 격차로 BT 전송 자체 지연 추정 가능
            Log.i(
                TAG,
                "[send] ok clientMsgId=$clientMsgId, type=${message.type}, label='$label', " +
                    "durMs=$durMs, ts=$sendStartTs"
            )
            Result.success(Unit)
        } catch (e: Exception) {
            val durMs = System.currentTimeMillis() - sendStartTs
            // ERROR: 반드시 throwable 동반 — stack trace 포함
            Log.e(
                TAG,
                "[send] fail clientMsgId=$clientMsgId, type=${message.type}, label='$label', " +
                    "durMs=$durMs, connState=$connState, addToQueue=$addToQueue, " +
                    "err=${e::class.simpleName}: ${e.message}",
                e
            )
            if (addToQueue) {
                Log.w(TAG, "[send] enqueue 펜딩 큐로 이동 clientMsgId=$clientMsgId, type=${message.type}, queueDepth(이전)=${pendingMessageQueue.size()}")
                addToPendingQueue(message)
            }
            // 송신 타임아웃 = dead socket → 스트림 닫아 recv 루프 깨운 뒤 재연결 예약
            if (e is java.util.concurrent.TimeoutException) {
                Log.w(TAG, "[send] 송신 타임아웃 → 연결 끊김 처리 + 재연결 예약 (clientMsgId=$clientMsgId)")
                try { service.closeStreams() } catch (_: Exception) {}
                onConnectionLost()
            }
            Result.failure(e)
        }
    }

    override suspend fun sendSetting(key: String, value: String): Result<Unit> =
        sendMessageInternal(OutgoingMessage.Setting(key = key, value = value), "설정(key=$key)", addToQueue = true)

    override suspend fun sendMicControl(enabled: Boolean): Result<Unit> =
        sendMessageInternal(OutgoingMessage.MicControl(enabled = enabled), "마이크 제어(enabled=$enabled)", addToQueue = true)

    override suspend fun sendChat(text: String, clientMsgId: String?): Result<Unit> =
        sendMessageInternal(
            OutgoingMessage.Chat(text = text, clientMsgId = clientMsgId),
            "채팅('$text', cid=$clientMsgId)",
            addToQueue = true
        )

    override suspend fun sendWifiConfig(ssid: String, password: String): Result<Unit> =
        sendMessageInternal(OutgoingMessage.WifiConfig(ssid = ssid, password = password), "Wi-Fi 설정(ssid=$ssid)", addToQueue = true)

    override suspend fun sendStatusRequest(): Result<Unit> =
        sendMessageInternal(OutgoingMessage.StatusRequest, "상태 요청", useTimeout = false)

    override suspend fun sendSettingsRequest(): Result<Unit> =
        sendMessageInternal(OutgoingMessage.SettingsRequest, "전체 설정 요청", useTimeout = false)

    override suspend fun sendPong(): Result<Unit> {
        val startTime = System.currentTimeMillis()
        return sendMessageInternal(OutgoingMessage.Pong, "Pong").also {
            val duration = System.currentTimeMillis() - startTime
            if (it.isSuccess) Log.d(TAG, "Pong 소요시간: ${duration}ms")
        }
    }

    override suspend fun sendWifiScanRequest(): Result<Unit> =
        sendMessageInternal(OutgoingMessage.WifiScanRequest, "Wi-Fi 스캔 요청")

    override suspend fun sendWifiConnectRequest(ssid: String, password: String): Result<Unit> =
        sendMessageInternal(OutgoingMessage.WifiConnectRequest(ssid = ssid, password = password), "Wi-Fi 연결 요청(ssid=$ssid)")

    override suspend fun sendConversationHistoryRequest(beforeId: String?, limit: Int): Result<Unit> =
        sendMessageInternal(
            OutgoingMessage.ConversationHistoryRequest(beforeId = beforeId, limit = limit),
            "히스토리 요청",
            addToQueue = false
        )

    // ── 신규: 메모리 관리 전송 메서드 ──────────────────────────────
    override suspend fun sendMemoryListRequest(category: String?, limit: Int): Result<Unit> =
        sendMessageInternal(OutgoingMessage.MemoryListRequest(category = category, limit = limit), "기억 목록 요청(category=$category, limit=$limit)")

    override suspend fun sendMemoryDeleteRequest(memoryId: Int): Result<Unit> =
        sendMessageInternal(OutgoingMessage.MemoryDeleteRequest(memoryId = memoryId), "기억 삭제 요청(id=$memoryId)")

    override suspend fun sendMemoryClearRequest(): Result<Unit> =
        sendMessageInternal(OutgoingMessage.MemoryClearRequest, "기억 전체 삭제 요청")

    override suspend fun sendMemoryStatsRequest(): Result<Unit> =
        sendMessageInternal(OutgoingMessage.MemoryStatsRequest, "기억 통계 요청")

    override suspend fun sendConversationClearRequest(): Result<Unit> =
        sendMessageInternal(OutgoingMessage.ConversationClearRequest, "대화 기록 삭제 요청")

    override suspend fun sendProfileRequest(): Result<Unit> =
        sendMessageInternal(OutgoingMessage.ProfileRequest, "프로필 조회 요청")

    override suspend fun sendProfileFactDeleteRequest(fact: String, category: String): Result<Unit> =
        sendMessageInternal(OutgoingMessage.ProfileFactDeleteRequest(fact = fact, category = category), "프로필 fact 삭제 요청(fact='$fact', category='$category')")

    // ── 신규: 오디오 스트리밍 전송 메서드 ──────────────────────────
    override suspend fun sendAudioStreamStart(sampleRate: Int, channels: Int, encoding: String): Result<Unit> =
        sendMessageInternal(OutgoingMessage.AudioStreamStart(sampleRate = sampleRate, channels = channels, encoding = encoding), "오디오 스트림 시작(sr=$sampleRate, ch=$channels)")

    override suspend fun sendAudioChunk(data: String, seq: Int): Result<Unit> =
        sendMessageInternal(OutgoingMessage.AudioChunk(data = data, seq = seq), "오디오 청크(seq=$seq)")

    override suspend fun sendAudioStreamStop(): Result<Unit> =
        sendMessageInternal(OutgoingMessage.AudioStreamStop, "오디오 스트림 종료")

    // ── 신규: 이미지 스트리밍 전송 메서드 (Wave 3 C1) ──────────────────
    override suspend fun sendImageStreamStart(
        imageId: String,
        totalChunks: Int,
        totalBytes: Int,
        mimeType: String,
        text: String,
        width: Int,
        height: Int
    ): Result<Unit> = sendMessageInternal(
        OutgoingMessage.ImageStreamStart(
            imageId = imageId,
            totalChunks = totalChunks,
            totalBytes = totalBytes,
            mimeType = mimeType,
            text = text,
            width = width,
            height = height
        ),
        "이미지 스트림 시작(id=$imageId, chunks=$totalChunks, bytes=$totalBytes, ${width}x${height})"
    )

    override suspend fun sendImageChunk(imageId: String, seq: Int, data: String): Result<Unit> =
        sendMessageInternal(
            OutgoingMessage.ImageChunk(imageId = imageId, seq = seq, data = data),
            "이미지 청크(id=$imageId, seq=$seq, len=${data.length})"
        )

    override suspend fun sendImageStreamStop(imageId: String): Result<Unit> =
        sendMessageInternal(
            OutgoingMessage.ImageStreamStop(imageId = imageId),
            "이미지 스트림 종료(id=$imageId)"
        )

    // ── 신규: 비용 추적 전송 메서드 (Wave 3 — B3) ──────────────────
    override suspend fun sendCostSummaryRequest(): Result<Unit> =
        sendMessageInternal(OutgoingMessage.CostSummaryRequest, "비용 통계 요청")

    override suspend fun sendCostHistoryRequest(page: Int, pageSize: Int): Result<Unit> =
        sendMessageInternal(
            OutgoingMessage.CostHistoryRequest(page = page, pageSize = pageSize),
            "비용 기록 요청(page=$page, pageSize=$pageSize)"
        )

    override suspend fun sendCostClearRequest(): Result<Unit> =
        sendMessageInternal(OutgoingMessage.CostClearRequest, "비용 기록 초기화 요청")

    // ── 신규: 페어링 리셋 (비대칭 페어링 비상 회복) ─────────────────

    override suspend fun sendResetPairingRequest(): Result<Unit> =
        sendMessageInternal(
            OutgoingMessage.ResetPairingRequest,
            "페어링 리셋 요청",
            useTimeout = false,
        )

    override suspend fun removeBondLocally(address: String?): Boolean =
        kotlinx.coroutines.withContext(ioDispatcher) {
            val targetAddr = address ?: lastAddress
            if (targetAddr.isNullOrBlank()) {
                Log.w(TAG, "[reset-pairing] removeBondLocally: 대상 address 없음")
                return@withContext false
            }
            try {
                val ctx = context
                val adapter = if (ctx != null) {
                    val mgr = ctx.getSystemService(Context.BLUETOOTH_SERVICE)
                        as? android.bluetooth.BluetoothManager
                    mgr?.adapter
                } else {
                    @Suppress("DEPRECATION")
                    android.bluetooth.BluetoothAdapter.getDefaultAdapter()
                }
                if (adapter == null) {
                    Log.e(TAG, "[reset-pairing] BluetoothAdapter null — removeBond 불가")
                    return@withContext false
                }
                val device = adapter.getRemoteDevice(targetAddr)
                val bondStateBefore = device.bondState
                Log.i(
                    TAG,
                    "[reset-pairing] removeBond reflection 호출: addr=$targetAddr, " +
                        "bondStateBefore=$bondStateBefore (10=NONE, 11=BONDING, 12=BONDED)"
                )
                val method = device.javaClass.getMethod("removeBond")
                val ok = method.invoke(device) as Boolean
                Log.i(
                    TAG,
                    "[reset-pairing] removeBond reflection 결과: addr=$targetAddr, success=$ok"
                )
                ok
            } catch (e: Exception) {
                Log.e(
                    TAG,
                    "[reset-pairing] removeBond reflection 실패: addr=$targetAddr, " +
                        "err=${e::class.simpleName}: ${e.message}",
                    e
                )
                false
            }
        }

    // ============================================================
    // 수신 메시지 처리
    // ============================================================

    /** 수신된 IncomingMessage를 적절한 Flow로 라우팅한다. */
    private suspend fun processIncomingMessage(message: IncomingMessage) {
        val processStartTs = System.currentTimeMillis()
        // INFO: 수신 메시지 처리 진입 시각 — 서버 송신 시각과 격차로 BT 수신 지연 측정
        Log.i(
            TAG,
            "[recv] start type=${message::class.simpleName}, connState=${service.connectionState.value}, ts=$processStartTs"
        )
        when (message) {
            is IncomingMessage.Status -> {
                Log.d(TAG, "  -> Status: state=${message.state}, mic=${message.mic}, bt=${message.bt}")
                // 초기화 타임아웃 취소
                initializationTimeout?.cancel()
                initializationComplete = true
                Log.i(TAG, "초기화 완료 - Status 수신")
                _deviceStatus.value = DeviceStatus.fromStatusMessage(
                    state = message.state,
                    mic = message.mic,
                    bt = message.bt
                )
            }

            is IncomingMessage.ConversationEntry -> {
                Log.i(TAG, "  -> ConversationEntry: id=${message.id}, role=${message.role}, source=${message.source}, text='${message.text}', emotion=${message.emotion}, echoOfClientMsgId=${message.echoOfClientMsgId}")
                val chatMsg = ChatMessage.fromConversationEntry(
                    id = message.id,
                    role = message.role,
                    source = message.source,
                    text = message.text,
                    emotion = message.emotion,
                    timestamp = message.timestamp,
                    // Phase 2 dedupe: 서버 reflect 키를 ChatMessage.clientMsgId로 패스스루.
                    // ChatRepository.addOrUpdateByServerId가 ID 매칭에 우선 사용한다.
                    echoOfClientMsgId = message.echoOfClientMsgId
                )
                Log.d(TAG, "  -> incomingMessages에 emit 시도 (subscribers=${_incomingMessages.subscriptionCount.value})")
                _incomingMessages.emit(chatMsg)
                Log.d(TAG, "  -> incomingMessages emit 완료")
            }

            is IncomingMessage.ConversationEntryPartial -> {
                // Phase 3: 스트리밍 partial — ChatRepository에서 누적/렌더
                Log.i(
                    TAG,
                    "  -> ConversationEntryPartial: id=${message.id}, role=${message.role}, " +
                        "chunkLen=${message.textChunk.length}, isFinal=${message.isFinal}, emotion=${message.emotion}"
                )
                _streamingPartials.emit(message)
            }

            is IncomingMessage.PipelineStatus -> {
                Log.d(TAG, "  -> PipelineStatus: phase=${message.phase}, message=${message.message}")
                _pipelineStatus.value = message
            }

            is IncomingMessage.ConversationHistory -> {
                Log.d(TAG, "  -> ConversationHistory: ${message.entries.size}개 항목, total=${message.total}, hasMore=${message.hasMore}")
                _conversationHistory.emit(message)
            }

            is IncomingMessage.SettingAck -> {
                Log.d(TAG, "  -> SettingAck: key=${message.key}, success=${message.success}, msg=${message.message}")
                _settingAcks.emit(
                    SettingAck(
                        key = message.key,
                        success = message.success,
                        message = message.message
                    )
                )
            }

            is IncomingMessage.Error -> {
                Log.e(TAG, "  -> Error 수신: code=${message.code}, message=${message.message}")
                _errors.emit(
                    BluetoothError(
                        code = message.code,
                        message = message.message
                    )
                )
            }

            is IncomingMessage.SettingsResponse -> {
                Log.d(TAG, "  -> SettingsResponse: ${message.settings.size}개 설정 수신 - ${message.settings}")
                _settingsResponse.emit(
                    Settings(values = message.settings)
                )
            }

            is IncomingMessage.Ping -> {
                val pingTs = System.currentTimeMillis()
                val timeSinceLastPing = if (lastPingReceivedTs > 0) pingTs - lastPingReceivedTs else -1L
                lastPingReceivedTs = pingTs
                // INFO: Heartbeat 수신 — 직전 ping 간격(서버 송신 주기 ≈ HEARTBEAT_INTERVAL_MS) 추적
                Log.i(
                    TAG,
                    "[heartbeat] ping recv ts=$pingTs, sinceLastPingMs=$timeSinceLastPing"
                )
                val pongStartTs = System.currentTimeMillis()
                val result = sendPong()
                val rttMs = System.currentTimeMillis() - pongStartTs
                if (result.isSuccess) {
                    // INFO: Pong RTT — 클라 처리 지연. 서버에서 ping 송신→pong 수신 간격과 비교하면 BT 라운드트립 측정
                    Log.i(TAG, "[heartbeat] pong sent rttMs=$rttMs (ping→pong send 완료까지)")
                } else {
                    Log.e(
                        TAG,
                        "[heartbeat] pong 실패! rttMs=$rttMs, RPi 하트비트 타임아웃 위험 - ${result.exceptionOrNull()?.message}",
                        result.exceptionOrNull()
                    )
                }
            }

            is IncomingMessage.WifiDeviceInfo -> {
                Log.d(TAG, "  -> WifiDeviceInfo: connected=${message.wifiConnected}, ssid=${message.ssid}")
                _wifiDeviceInfo.value = message
            }

            is IncomingMessage.WifiScanResult -> {
                Log.i(TAG, "  -> WifiScanResult: ${message.networks.size}개 네트워크 수신")
                message.networks.forEachIndexed { idx, net ->
                    Log.d(TAG, "    네트워크[$idx]: ssid='${net.ssid}', signal=${net.signal}dBm, bars=${net.signalBars}, security=${net.security}, freq=${net.frequency}, connected=${net.connected}")
                }
                _wifiScanResult.emit(message)
                Log.d(TAG, "  -> WifiScanResult SharedFlow emit 완료")
            }

            is IncomingMessage.WifiConnectAck -> {
                Log.d(TAG, "  -> WifiConnectAck: ssid=${message.ssid}, accepted=${message.accepted}")
                _wifiConnectAck.emit(message)
            }

            is IncomingMessage.WifiStatus -> {
                Log.d(TAG, "  -> WifiStatus: ssid=${message.ssid}, phase=${message.phase}")
                _wifiStatus.emit(message)
            }

            is IncomingMessage.MemoryListResult -> {
                Log.i(TAG, "  -> MemoryListResult: ${message.memories.size}개, total=${message.total}, hasMore=${message.hasMore}")
                message.memories.forEachIndexed { idx, mem ->
                    Log.d(TAG, "    기억[$idx]: id=${mem.id}, category='${mem.category}', importance=${mem.importance}")
                }
                _memoryListResult.emit(message)
                Log.d(TAG, "  -> MemoryListResult emit 완료")
            }
            is IncomingMessage.MemoryDeleteAck -> {
                Log.d(TAG, "  -> MemoryDeleteAck: id=${message.memoryId}, success=${message.success}")
                _memoryDeleteAck.emit(message)
            }
            is IncomingMessage.MemoryClearAck -> {
                Log.d(TAG, "  -> MemoryClearAck: success=${message.success}, deleted=${message.deletedCount}")
                _memoryClearAck.emit(message)
            }
            is IncomingMessage.MemoryStatsResult -> {
                Log.d(TAG, "  -> MemoryStatsResult: total=${message.total}, avgImportance=${message.avgImportance}, byCategory=${message.byCategory}")
                _memoryStatsResult.emit(message)
            }
            is IncomingMessage.ConversationClearAck -> {
                Log.d(TAG, "  -> ConversationClearAck: success=${message.success}, deleted=${message.deletedCount}")
                _conversationClearAck.emit(message)
            }
            is IncomingMessage.ProfileResult -> {
                Log.d(TAG, "  -> ProfileResult: nickname=${message.profile.nickname}, identityFacts=${message.profile.identityFacts.size}개, preferenceFacts=${message.profile.preferenceFacts.size}개")
                _profileResult.emit(message)
            }
            is IncomingMessage.ProfileFactDeleteAck -> {
                Log.d(TAG, "  -> ProfileFactDeleteAck: fact=${message.fact}, success=${message.success}")
                _profileFactDeleteAck.emit(message)
            }

            is IncomingMessage.AudioStreamAck -> {
                Log.d(TAG, "  -> AudioStreamAck: accepted=${message.accepted}, reason=${message.reason}")
                _audioStreamAck.emit(message)
            }

            // ── 신규: 비용 추적 응답 (Wave 3 — B3) ──────────────────
            is IncomingMessage.CostSummaryResponse -> {
                Log.d(
                    TAG,
                    "  -> CostSummaryResponse: today=${message.summary.todayUsd}, " +
                        "month=${message.summary.monthUsd}, total=${message.summary.totalUsd}, " +
                        "daily30d=${message.summary.daily30d.size}건, " +
                        "byServiceModel=${message.summary.byServiceModel.size}건"
                )
                _costSummary.emit(message.summary)
            }

            is IncomingMessage.CostHistoryResponse -> {
                Log.d(
                    TAG,
                    "  -> CostHistoryResponse: page=${message.page.page}/${message.page.totalPages}, " +
                        "records=${message.page.records.size}건, total=${message.page.totalCount}"
                )
                _costHistoryPage.emit(message.page)
            }

            is IncomingMessage.CostClearAckMessage -> {
                Log.d(
                    TAG,
                    "  -> CostClearAck: success=${message.ack.success}, " +
                        "deletedCount=${message.ack.deletedCount}"
                )
                _costClearAck.emit(message.ack)
            }

            is IncomingMessage.Unknown -> {
                Log.w(TAG, "  -> Unknown 메시지 무시 (첫 200자): ${message.rawJson.take(200)}")
            }
        }
        val processDurMs = System.currentTimeMillis() - processStartTs
        // INFO: 수신 처리 완료 — emit 등 Flow 처리 포함된 총 소요. UI 표시까지의 간접 추적
        Log.i(
            TAG,
            "[recv] done type=${message::class.simpleName}, durMs=$processDurMs, ts=$processStartTs"
        )
    }

    /**
     * 하위 호환용: 문자열 라인으로부터 메시지를 처리한다.
     * 기존 테스트에서 사용.
     *
     * @param line 수신된 문자열 라인
     */
    suspend fun processReceivedLine(line: String) {
        Log.d(TAG, "processReceivedLine: '$line'")
        val message = service.parseReceivedLine(line)
        if (message == null) {
            Log.w(TAG, "processReceivedLine: 파싱 실패 또는 빈 라인 - 무시됨")
            return
        }
        processIncomingMessage(message)
    }
}
