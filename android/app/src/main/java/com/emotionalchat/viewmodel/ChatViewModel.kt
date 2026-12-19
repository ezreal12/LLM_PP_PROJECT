package com.emotionalchat.viewmodel

import android.util.Base64
import android.util.Log
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.emotionalchat.audio.AudioStreamManager
import com.emotionalchat.bluetooth.BluetoothDeviceInfo
import com.emotionalchat.bluetooth.ConnectionState
import com.emotionalchat.bluetooth.IBluetoothRepository
import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.DeviceStatus
import com.emotionalchat.data.repository.ChatRepository
import com.emotionalchat.data.repository.SettingsRepository
import com.emotionalchat.ui.MESSAGE_MAX_LENGTH
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import java.util.UUID

/**
 * 채팅 UI 상태를 관리하는 ViewModel.
 *
 * IBluetoothRepository를 통해 블루투스 통신 상태를 관찰하고,
 * 사용자 입력 메시지를 전송하며, 수신 메시지를 채팅 목록에 추가한다.
 */
class ChatViewModel(
    private val btRepo: IBluetoothRepository,
    private val settingsRepo: SettingsRepository? = null
) : ViewModel() {

    companion object {
        private const val TAG = "ChatViewModel"

        /** 이미지 스트리밍 청크 크기 (원본 16KB → Base64 약 22KB). */
        private const val IMAGE_CHUNK_BYTES = 16 * 1024
    }

    private val chatRepository = ChatRepository()
    private val audioStreamManager = AudioStreamManager()

    /** 안드로이드 마이크 녹음 상태 (UI에서 안드로이드 마이크 모드 표시용) */
    val isAndroidMicRecording: StateFlow<Boolean> = audioStreamManager.isRecording

    /**
     * micSource 설정에 따라 실제 활성 마이크 상태를 반영하는 StateFlow (BUG-4 수정).
     * - micSource == "android" → audioStreamManager.isRecording 값 반환
     * - 그 외(server/기본값) → devStatus.micEnabled 반환
     *
     * NavGraph Phase 2에서 ChatScreen에 주입되어 ChatInputBar의 마이크 버튼 아이콘에 사용된다.
     */
    val effectiveMicEnabled: StateFlow<Boolean> = combine(
        settingsRepo?.settings ?: MutableStateFlow(null as com.emotionalchat.data.model.AppSettings?),
        audioStreamManager.isRecording,
        btRepo.deviceStatus
    ) { settings, isAndroidRec, devStatus ->
        val source = settings?.micSource ?: "server"
        when (source) {
            "android" -> isAndroidRec
            else -> devStatus.micEnabled
        }
    }.stateIn(viewModelScope, SharingStarted.Eagerly, false)

    /** 채팅 메시지 목록 (ChatRepository에서 위임) */
    val messages: StateFlow<List<ChatMessage>> = chatRepository.messages

    /** 음성 파이프라인 진행 상태 (listening, transcribing, thinking, speaking 등) */
    private val _pipelinePhase = MutableStateFlow<String?>(null)
    val pipelinePhase: StateFlow<String?> = _pipelinePhase.asStateFlow()

    /**
     * 어시스턴트 응답 대기 중 여부 (UI에서 "입력 중..." TypingIndicator 표시용).
     *
     * 토글 신호:
     *  - true: sendMessage()/sendImageMessage()로 사용자 메시지가 BT 송신 큐에 들어간 직후
     *  - false: incomingMessages에서 isFromUser=false 인 어시스턴트 ChatMessage가 도착한 시점
     *           또는 sendChat 실패(send fail) 안전망에서 즉시 해제
     *  - 사용자 echo(isFromUser=true) 도착 시에는 유지 (assistant 응답이 와야 종료)
     *
     * pipeline_status도 thinking/speaking phase를 보내지만, 텍스트 송신 경로에서 항상 떨어진다는
     * 보장이 없어 가장 단순/확실한 sendMessage→assistant_arrival 토글을 1차 신호로 사용한다.
     */
    private val _isThinking = MutableStateFlow(false)
    val isThinking: StateFlow<Boolean> = _isThinking.asStateFlow()

    /** isThinking 시작 시각 — 종료 로그에서 durMs 계산용 */
    @Volatile
    private var thinkingStartTs: Long = 0L

    /** 히스토리 로딩 진행 여부 */
    private val _historyLoading = MutableStateFlow(false)
    val historyLoading: StateFlow<Boolean> = _historyLoading.asStateFlow()

    /** 더 불러올 이전 대화가 있는지 여부 */
    private val _hasMoreHistory = MutableStateFlow(false)
    val hasMoreHistory: StateFlow<Boolean> = _hasMoreHistory.asStateFlow()

    /** 블루투스 연결 상태 (btRepo에서 위임) */
    val connectionState: StateFlow<ConnectionState> = btRepo.connectionState

    /** 디바이스 상태 (btRepo에서 위임) */
    val deviceStatus: StateFlow<DeviceStatus> = btRepo.deviceStatus

    private val _inputText = MutableStateFlow("")
    /** 현재 입력 텍스트 */
    val inputText: StateFlow<String> = _inputText.asStateFlow()

    private val _pairedDevices = MutableStateFlow<List<BluetoothDeviceInfo>>(emptyList())
    /** 페어링된 디바이스 목록 */
    val pairedDevices: StateFlow<List<BluetoothDeviceInfo>> = _pairedDevices.asStateFlow()

    private val _isBluetoothEnabled = MutableStateFlow(false)
    /** 블루투스 활성화 여부 */
    val isBluetoothEnabled: StateFlow<Boolean> = _isBluetoothEnabled.asStateFlow()

    private val _pendingMessageCount = MutableStateFlow(0)
    /** 재연결 대기 중인 메시지 개수 */
    val pendingMessageCount: StateFlow<Int> = _pendingMessageCount.asStateFlow()

    /** 발견된 주변 기기 목록 (btRepo에서 위임) */
    val discoveredDevices: StateFlow<List<BluetoothDeviceInfo>> = btRepo.discoveredDevices

    /** 블루투스 디바이스 스캔 진행 여부 (btRepo에서 위임) */
    val isDiscovering: StateFlow<Boolean> = btRepo.isDiscovering

    init {
        collectIncomingMessages()
        collectErrors()
        collectPendingMessageCount()
        collectPipelineStatus()
        collectConversationHistory()
        collectStreamingPartials()
    }

    /** sendMessage()의 클릭 시각 — partial 첫 도착까지 sinceClickMs 측정용 */
    @Volatile
    private var lastClickTs: Long = 0L

    /** 입력 텍스트를 업데이트한다. */
    fun updateInputText(text: String) {
        Log.d(TAG, "updateInputText: length=${text.length}")
        _inputText.value = text
    }

    /**
     * 현재 inputText를 사용자 메시지로 추가하고,
     * btRepo.sendChat()을 호출한 뒤 inputText를 초기화한다.
     * 입력이 비어있거나 공백만 있으면 무시한다.
     * MESSAGE_MAX_LENGTH를 초과하면 무시한다.
     */
    fun sendMessage() {
        val clickTs = System.currentTimeMillis()
        lastClickTs = clickTs
        val text = _inputText.value.trim()
        if (text.isBlank()) {
            Log.d(TAG, "sendMessage(): 빈 입력 무시 ts=$clickTs")
            return
        }

        if (text.length > MESSAGE_MAX_LENGTH) {
            Log.w(TAG, "sendMessage(): 메시지 길이 초과 무시 (${text.length}/${MESSAGE_MAX_LENGTH}) ts=$clickTs")
            return
        }

        // Phase 2 dedupe: 페이로드에 동봉할 정식 client_msg_id (UUID v4 full).
        // 서버가 user echo conversation_entry에 echo_of_client_msg_id로 reflect하면
        // ChatRepository.addOrUpdateByServerId가 동일 ID로 낙관적 ChatMessage와 매칭한다.
        val clientMsgId = UUID.randomUUID().toString()
        // 로그용 짧은 식별자 (페이로드에는 포함하지 않음 — 가독성 위주)
        val uiMsgId = clientMsgId.take(8)
        // INFO: 사용자가 전송 버튼 누른 시각 — End-to-End 타임라인의 시작점
        Log.i(
            TAG,
            "[sendMessage] click uiMsgId=$uiMsgId clientMsgId=$clientMsgId, textLen=${text.length}, " +
                "preview='${text.take(80)}', connState=${btRepo.connectionState.value}, ts=$clickTs"
        )
        // 낙관적 UI 표시 (serverMessageId=null, clientMsgId=발급된 UUID)
        val uiAddTs = System.currentTimeMillis()
        chatRepository.addMessage(ChatMessage.fromUser(text, clientMsgId = clientMsgId))
        Log.i(
            TAG,
            "[sendMessage] ui-added uiMsgId=$uiMsgId, total=${chatRepository.messages.value.size}, " +
                "uiAddDurMs=${uiAddTs - clickTs}, ts=$uiAddTs"
        )
        _inputText.value = ""

        // "입력 중..." 인디케이터 ON — 어시스턴트 응답(assistant_arrival)까지 유지
        thinkingStartTs = uiAddTs
        _isThinking.value = true
        Log.i(TAG, "[thinkingState] start uiMsgId=$uiMsgId ts=$uiAddTs")

        viewModelScope.launch {
            val callStartTs = System.currentTimeMillis()
            Log.d(TAG, "[sendMessage] btRepo.sendChat() 호출 uiMsgId=$uiMsgId clientMsgId=$clientMsgId, ts=$callStartTs, connState=${btRepo.connectionState.value}")
            val result = btRepo.sendChat(text, clientMsgId)
            val callDurMs = System.currentTimeMillis() - callStartTs
            val totalE2EMs = System.currentTimeMillis() - clickTs
            if (result.isSuccess) {
                // INFO: 클릭→BT 송신 완료 wallclock — 응답 지연 추적의 첫 구간
                Log.i(
                    TAG,
                    "[sendMessage] send ok uiMsgId=$uiMsgId, sendDurMs=$callDurMs, " +
                        "clickToSentMs=$totalE2EMs, ts=$callStartTs"
                )
            } else {
                Log.e(
                    TAG,
                    "[sendMessage] send fail uiMsgId=$uiMsgId, sendDurMs=$callDurMs, " +
                        "clickToFailMs=$totalE2EMs, err=${result.exceptionOrNull()?.message}",
                    result.exceptionOrNull()
                )
                // 송신 실패 시 인디케이터 안전망 해제 (assistant 응답이 영원히 안 올 수 있음)
                if (_isThinking.value) {
                    val failTs = System.currentTimeMillis()
                    val dur = failTs - thinkingStartTs
                    _isThinking.value = false
                    Log.i(TAG, "[thinkingState] end durMs=$dur reason=send_fail ts=$failTs")
                }
            }
        }
    }

    /**
     * 이미지 첨부 메시지를 전송한다 (Wave 3 C1).
     *
     * 흐름:
     *   1) 낙관적 UI: 사용자 메시지 버블에 텍스트 + 썸네일(Base64) 추가
     *   2) image_stream_start 송신
     *   3) 16KB 단위로 자른 원본 JPEG 청크들을 Base64.NO_WRAP 인코딩하여 image_chunk로 연속 송신
     *   4) image_stream_stop 송신
     *
     * 송신 도중 실패 시 에러 로그 출력 (낙관적 UI 메시지는 그대로 유지하여
     * 사용자가 본인이 보낸 시도를 시각적으로 인지할 수 있도록 한다).
     *
     * @param jpeg ImageCompressor가 산출한 JPEG 바이트 (단변 1024px, q85, ≤5MB)
     * @param text 사용자가 입력한 함께 보낼 텍스트 (빈 문자열 허용)
     * @param width 이미지 너비 (압축 후)
     * @param height 이미지 높이 (압축 후)
     */
    fun sendImageMessage(jpeg: ByteArray, text: String, width: Int, height: Int) {
        val imageId = UUID.randomUUID().toString()
        val totalBytes = jpeg.size
        val totalChunks = (totalBytes + IMAGE_CHUNK_BYTES - 1) / IMAGE_CHUNK_BYTES
        Log.i(
            TAG,
            "========== 이미지 메시지 전송: id=$imageId, bytes=$totalBytes, chunks=$totalChunks, ${width}x${height}, text='$text' =========="
        )

        // 낙관적 UI: 사용자 버블에 텍스트 + 첨부 이미지 표시
        val thumb = Base64.encodeToString(jpeg, Base64.NO_WRAP)
        chatRepository.addMessage(
            ChatMessage.fromUser(text).copy(imageThumbnailBase64 = thumb)
        )
        Log.d(TAG, "낙관적 UI: 사용자 이미지 메시지 추가 (총 ${chatRepository.messages.value.size}개)")

        // "입력 중..." 인디케이터 ON (이미지 메시지도 동일 처리)
        val imgThinkStartTs = System.currentTimeMillis()
        thinkingStartTs = imgThinkStartTs
        _isThinking.value = true
        Log.i(TAG, "[thinkingState] start uiMsgId=$imageId(image) ts=$imgThinkStartTs")

        viewModelScope.launch {
            try {
                // 1) start
                val startResult = btRepo.sendImageStreamStart(
                    imageId = imageId,
                    totalChunks = totalChunks,
                    totalBytes = totalBytes,
                    text = text,
                    width = width,
                    height = height
                )
                if (startResult.isFailure) {
                    Log.e(
                        TAG,
                        "이미지 스트림 시작 실패: ${startResult.exceptionOrNull()?.message}",
                        startResult.exceptionOrNull()
                    )
                    clearThinkingForFailure("image_start_fail")
                    return@launch
                }

                // 2) chunks
                for (i in 0 until totalChunks) {
                    val from = i * IMAGE_CHUNK_BYTES
                    val to = minOf(from + IMAGE_CHUNK_BYTES, totalBytes)
                    val b64 = Base64.encodeToString(jpeg, from, to - from, Base64.NO_WRAP)
                    val chunkResult = btRepo.sendImageChunk(imageId = imageId, seq = i, data = b64)
                    if (chunkResult.isFailure) {
                        Log.e(
                            TAG,
                            "이미지 청크 전송 실패 (seq=$i/$totalChunks): ${chunkResult.exceptionOrNull()?.message}",
                            chunkResult.exceptionOrNull()
                        )
                        clearThinkingForFailure("image_chunk_fail")
                        return@launch
                    }
                }

                // 3) stop
                val stopResult = btRepo.sendImageStreamStop(imageId = imageId)
                if (stopResult.isSuccess) {
                    Log.i(TAG, "이미지 메시지 전송 성공: id=$imageId, chunks=$totalChunks")
                } else {
                    Log.e(
                        TAG,
                        "이미지 스트림 종료 실패: ${stopResult.exceptionOrNull()?.message}",
                        stopResult.exceptionOrNull()
                    )
                    clearThinkingForFailure("image_stop_fail")
                }
            } catch (e: Exception) {
                Log.e(TAG, "이미지 메시지 전송 중 예외: ${e.message}", e)
                clearThinkingForFailure("image_exception")
            }
        }
    }

    /**
     * 이전 대화 이력을 더 불러온다.
     * 이미 로딩 중이거나 더 이상 이력이 없으면 무시한다.
     */
    fun loadMoreHistory() {
        if (_historyLoading.value || !_hasMoreHistory.value) return
        _historyLoading.value = true

        val oldestServerId = chatRepository.messages.value.firstOrNull()?.serverMessageId
        Log.i(TAG, "===== loadMoreHistory 시작: beforeId=$oldestServerId =====")

        viewModelScope.launch {
            val result = btRepo.sendConversationHistoryRequest(
                beforeId = oldestServerId,
                limit = 50
            )
            if (result.isFailure) {
                Log.e(TAG, "대화 이력 요청 실패: ${result.exceptionOrNull()?.message}")
                _historyLoading.value = false
            }
        }
    }

    /**
     * 현재 설정된 마이크 소스를 반환한다.
     * settingsRepo가 없으면 기본값 "server"를 반환한다.
     */
    fun getCurrentMicSource(): String {
        return settingsRepo?.settings?.value?.micSource ?: "server"
    }

    /**
     * 마이크 토글: micSource 설정에 따라 서버 마이크 또는 안드로이드 마이크를 제어한다.
     * - "server": 기존 btRepo.sendMicControl() 호출
     * - "android": AudioStreamManager를 통해 안드로이드 마이크 녹음 시작/중지
     */
    fun toggleMic() {
        val settingsValue = settingsRepo?.settings?.value
        val micSource = settingsValue?.micSource ?: "server"
        Log.i(TAG, "===== toggleMic 시작 =====")
        Log.i(TAG, "  settingsRepo=${if (settingsRepo != null) "있음" else "null"}")
        Log.i(TAG, "  settingsValue=${if (settingsValue != null) "있음(micSource=${settingsValue.micSource})" else "null"}")
        Log.i(TAG, "  최종 micSource='$micSource'")
        Log.i(TAG, "  audioStreamManager.isRecording=${audioStreamManager.isRecording.value}")
        Log.i(TAG, "  deviceStatus.micEnabled=${btRepo.deviceStatus.value.micEnabled}")

        when (micSource) {
            "android" -> {
                val isCurrentlyRecording = audioStreamManager.isRecording.value
                Log.i(TAG, "  → 안드로이드 마이크 모드: isRecording=$isCurrentlyRecording")
                if (isCurrentlyRecording) {
                    Log.i(TAG, "  → 녹음 중지 요청")
                    audioStreamManager.stopRecording()
                } else {
                    Log.i(TAG, "  → 녹음 시작 요청 (콜백 설정 + startRecording)")
                    setupAudioStreamCallbacks()
                    audioStreamManager.startRecording(viewModelScope)
                }
                Log.i(TAG, "===== toggleMic 완료 (android) =====")
            }
            else -> {
                val currentMicEnabled = btRepo.deviceStatus.value.micEnabled
                Log.i(TAG, "  → 서버 마이크 모드: micEnabled=$currentMicEnabled → ${!currentMicEnabled}")
                viewModelScope.launch {
                    val result = btRepo.sendMicControl(!currentMicEnabled)
                    if (result.isSuccess) {
                        Log.i(TAG, "  서버 마이크 토글 전송 성공: ${!currentMicEnabled}")
                    } else {
                        Log.e(TAG, "  서버 마이크 토글 전송 실패", result.exceptionOrNull())
                    }
                    Log.i(TAG, "===== toggleMic 완료 (server) =====")
                }
            }
        }
    }

    /**
     * AudioStreamManager의 콜백을 설정한다.
     * 발화 시작/청크/종료 시 블루투스를 통해 서버에 전송한다.
     */
    private fun setupAudioStreamCallbacks() {
        audioStreamManager.onStreamStart = {
            Log.i(TAG, "오디오 스트림 시작 → 서버 전송")
            btRepo.sendAudioStreamStart()
        }
        audioStreamManager.onChunk = { data, seq ->
            Log.d(TAG, "오디오 청크 전송: seq=$seq, dataLen=${data.length}")
            btRepo.sendAudioChunk(data, seq)
        }
        audioStreamManager.onStreamStop = {
            Log.i(TAG, "오디오 스트림 종료 → 서버 전송")
            btRepo.sendAudioStreamStop()
        }
    }

    /** 안드로이드 마이크가 녹음 중이면 즉시 중지 (UX-5: cross-mode disable) */
    fun stopAndroidMicIfRunning() {
        if (audioStreamManager.isRecording.value) {
            Log.i(TAG, "stopAndroidMicIfRunning: 녹음 중지")
            audioStreamManager.stopRecording()
        } else {
            Log.d(TAG, "stopAndroidMicIfRunning: 이미 중지 상태")
        }
    }

    /** 서버 마이크가 켜져 있으면 mic_control(false) 전송 (UX-5: cross-mode disable) */
    fun stopServerMicIfEnabled() {
        if (btRepo.deviceStatus.value.micEnabled) {
            Log.i(TAG, "stopServerMicIfEnabled: mic_control(false) 전송")
            viewModelScope.launch {
                btRepo.sendMicControl(false)
            }
        } else {
            Log.d(TAG, "stopServerMicIfEnabled: 이미 OFF 상태")
        }
    }

    /** 페어링된 디바이스 목록을 로드한다. */
    fun loadPairedDevices() {
        Log.i(TAG, "===== loadPairedDevices 시작 =====")
        viewModelScope.launch {
            val devices = btRepo.getPairedDevices()
            Log.i(TAG, "페어링된 디바이스 수: ${devices.size}")
            devices.forEachIndexed { index, device ->
                Log.d(TAG, "  페어링 디바이스[$index]: name='${device.name}', address='${device.address}'")
            }
            _pairedDevices.value = devices
            Log.i(TAG, "===== loadPairedDevices 완료 =====")
        }
    }

    /** 블루투스 디바이스 스캔을 시작한다. */
    fun startDeviceScan() {
        Log.i(TAG, "===== startDeviceScan 시작 =====")
        Log.d(TAG, "스캔 시작 전 isDiscovering=${isDiscovering.value}")
        viewModelScope.launch {
            btRepo.startDiscovery()
            Log.d(TAG, "스캔 시작 후 isDiscovering=${isDiscovering.value}")
            Log.i(TAG, "===== startDeviceScan 완료 =====")
        }
    }

    /** 블루투스 디바이스 스캔을 중지한다. */
    fun stopDeviceScan() {
        Log.i(TAG, "===== stopDeviceScan 시작 =====")
        Log.d(TAG, "스캔 중지 전 isDiscovering=${isDiscovering.value}")
        viewModelScope.launch {
            btRepo.stopDiscovery()
            Log.d(TAG, "스캔 중지 후 isDiscovering=${isDiscovering.value}")
            Log.i(TAG, "===== stopDeviceScan 완료 =====")
        }
    }

    /** 블루투스 활성화 상태를 설정한다. */
    fun setBluetoothEnabled(enabled: Boolean) {
        val oldValue = _isBluetoothEnabled.value
        _isBluetoothEnabled.value = enabled
        Log.i(TAG, "setBluetoothEnabled: $oldValue -> $enabled")
    }

    /** 지정한 주소의 디바이스에 블루투스 연결을 시도한다. */
    fun connect(address: String) {
        Log.i(TAG, "===== connect 시작: address=$address =====")
        Log.d(TAG, "연결 시도 전 connectionState=${connectionState.value}")
        viewModelScope.launch {
            val result = btRepo.connect(address)
            if (result.isSuccess) {
                Log.i(TAG, "디바이스 연결 성공: $address, connectionState=${connectionState.value}")
            } else {
                Log.e(TAG, "디바이스 연결 실패: $address, connectionState=${connectionState.value}, error=${result.exceptionOrNull()?.message}", result.exceptionOrNull())
            }
            Log.i(TAG, "===== connect 완료: address=$address =====")
        }
    }

    /** 송신 실패 등으로 더 이상 어시스턴트 응답을 기대할 수 없을 때 인디케이터를 안전하게 끈다. */
    private fun clearThinkingForFailure(reason: String) {
        if (_isThinking.value) {
            val ts = System.currentTimeMillis()
            val dur = ts - thinkingStartTs
            _isThinking.value = false
            Log.i(TAG, "[thinkingState] end durMs=$dur reason=$reason ts=$ts")
        }
    }

    /** btRepo.incomingMessages를 collect하여 ChatRepository에 추가/업데이트 */
    private fun collectIncomingMessages() {
        viewModelScope.launch {
            Log.i(TAG, "수신 메시지 collect 시작 (incomingMessages)")
            btRepo.incomingMessages.collect { message ->
                val arrivalTs = System.currentTimeMillis()
                // INFO: 응답 도착 시각 — 사용자 클릭(clickTs)부터 여기까지가 End-to-End 응답 지연
                Log.i(
                    TAG,
                    "[recvMessage] arrival isFromUser=${message.isFromUser}, " +
                        "textLen=${message.text.length}, preview='${message.text.take(80)}', " +
                        "emotion=${message.emotion}, serverMsgId=${message.serverMessageId}, ts=$arrivalTs"
                )
                chatRepository.addOrUpdateByServerId(message)
                val displayTs = System.currentTimeMillis()
                // INFO: 화면 표시 완료 시각 (StateFlow emit) — UI 반영 지연 추적
                Log.i(
                    TAG,
                    "[recvMessage] displayed serverMsgId=${message.serverMessageId}, " +
                        "displayDurMs=${displayTs - arrivalTs}, total=${chatRepository.messages.value.size}, ts=$displayTs"
                )
                // 어시스턴트 응답이 진짜로 도착한 경우에만 "입력 중..." 인디케이터 종료
                // (사용자 echo isFromUser=true 도착 시는 유지)
                if (!message.isFromUser && _isThinking.value) {
                    val endTs = System.currentTimeMillis()
                    val dur = endTs - thinkingStartTs
                    _isThinking.value = false
                    Log.i(TAG, "[thinkingState] end durMs=$dur reason=assistant_arrival ts=$endTs")
                }
            }
        }
    }

    /** btRepo.errors를 collect하여 에러 메시지를 ChatRepository에 추가 */
    private fun collectErrors() {
        viewModelScope.launch {
            Log.i(TAG, "에러 collect 시작 (errors)")
            btRepo.errors.collect { error ->
                Log.e(TAG, "에러 수신: code=${error.code}, message=${error.message}")
                val errorMessage = ChatMessage(
                    text = "[오류] ${error.message}",
                    isFromUser = false,
                    emotion = "neutral"
                )
                chatRepository.addMessage(errorMessage)
            }
        }
    }

    /** 대기 중인 메시지 개수를 collect하여 UI에 반영 */
    private fun collectPendingMessageCount() {
        viewModelScope.launch {
            Log.i(TAG, "펜딩 메시지 개수 collect 시작 (pendingMessageCount)")
            btRepo.pendingMessageCount.collect { count ->
                Log.d(TAG, "펜딩 메시지 개수 업데이트: $count")
                _pendingMessageCount.value = count
            }
        }
    }

    /** btRepo.pipelineStatus를 collect하여 파이프라인 phase를 추적 */
    private fun collectPipelineStatus() {
        viewModelScope.launch {
            Log.i(TAG, "파이프라인 상태 collect 시작 (pipelineStatus)")
            var lastPhase: String? = null
            var lastPhaseTs: Long = 0L
            btRepo.pipelineStatus.collect { status ->
                val nowTs = System.currentTimeMillis()
                val sincePrev = if (lastPhaseTs > 0) nowTs - lastPhaseTs else -1L
                // INFO: 파이프라인 phase 전이 — 서버의 LLM/TTS 단계와 클라 표시 간격 추적
                Log.i(
                    TAG,
                    "[pipeline] phase=${status?.phase}, msg='${status?.message}', " +
                        "prev=$lastPhase, sincePrevMs=$sincePrev, ts=$nowTs"
                )
                lastPhase = status?.phase
                lastPhaseTs = nowTs
                _pipelinePhase.value = status?.phase
            }
        }
    }

    /**
     * Phase 3: btRepo.streamingPartials를 collect하여 ChatRepository에 누적.
     *
     * 첫 partial 도착 시점에 isThinking=false 전환 (TypingIndicator 즉시 사라짐 →
     * Phase 1.A의 효과 유지). 이후 후속 partial은 텍스트만 누적, is_final=true는
     * isStreaming=false 전환.
     */
    private fun collectStreamingPartials() {
        viewModelScope.launch {
            Log.i(TAG, "스트리밍 partial collect 시작 (streamingPartials)")
            var firstPartialSeenForId: String? = null
            btRepo.streamingPartials.collect { p ->
                val nowTs = System.currentTimeMillis()
                if (firstPartialSeenForId != p.id) {
                    val sinceClickMs = if (lastClickTs > 0) nowTs - lastClickTs else -1L
                    Log.i(
                        TAG,
                        "[partial] first textChunkLen=${p.textChunk.length} serverMsgId=${p.id} sinceClickMs=$sinceClickMs ts=$nowTs"
                    )
                    firstPartialSeenForId = p.id
                    // 첫 partial 도착 = assistant가 말하기 시작 → typing indicator 종료
                    if (_isThinking.value) {
                        val dur = nowTs - thinkingStartTs
                        _isThinking.value = false
                        Log.i(TAG, "[thinkingState] end durMs=$dur reason=partial_arrival ts=$nowTs")
                    }
                } else if (p.isFinal) {
                    Log.i(
                        TAG,
                        "[partial] final emotion=${p.emotion} serverMsgId=${p.id} ts=$nowTs"
                    )
                } else {
                    Log.d(
                        TAG,
                        "[partial] append textChunkLen=${p.textChunk.length} serverMsgId=${p.id}"
                    )
                }
                chatRepository.appendStreamingPartial(
                    serverId = p.id,
                    textChunk = p.textChunk,
                    isFinal = p.isFinal,
                    emotion = p.emotion,
                    timestamp = if (p.timestamp > 0) p.timestamp else nowTs
                )
            }
        }
    }

    /** btRepo.conversationHistory를 collect하여 대화 이력 동기화 */
    private fun collectConversationHistory() {
        viewModelScope.launch {
            Log.i(TAG, "대화 이력 collect 시작 (conversationHistory)")
            btRepo.conversationHistory.collect { history ->
                Log.i(TAG, "대화 이력 수신: entries=${history.entries.size}, total=${history.total}, hasMore=${history.hasMore}")
                val chatMessages = history.entries.map { entry ->
                    ChatMessage.fromConversationEntry(
                        id = entry.id,
                        role = entry.role,
                        source = entry.source,
                        text = entry.text,
                        emotion = entry.emotion,
                        timestamp = entry.timestamp
                    )
                }
                if (_historyLoading.value) {
                    // loadMoreHistory()로 요청한 이전 이력 → 앞에 추가
                    chatRepository.prependHistory(chatMessages)
                } else {
                    // 재연결 시 자동 수신된 이력 → 동기화 병합
                    chatRepository.syncFromHistory(chatMessages)
                }
                _hasMoreHistory.value = history.hasMore
                _historyLoading.value = false
            }
        }
    }
}
