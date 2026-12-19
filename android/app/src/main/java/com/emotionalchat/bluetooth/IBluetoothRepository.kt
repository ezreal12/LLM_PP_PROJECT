package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.CostClearAck
import com.emotionalchat.data.model.CostHistoryPage
import com.emotionalchat.data.model.CostSummary
import com.emotionalchat.data.model.DeviceStatus
import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.Settings
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow

/**
 * 블루투스 통신 추상화 인터페이스.
 * Settings UI 팀과 Chat UI 팀은 이 인터페이스의 Mock을 사용한다.
 */
interface IBluetoothRepository {
    /** 현재 연결 상태 */
    val connectionState: StateFlow<ConnectionState>

    /** RPi로부터 수신되는 디바이스 상태 */
    val deviceStatus: StateFlow<DeviceStatus>

    /** RPi로부터 수신되는 채팅 응답 스트림 */
    val incomingMessages: Flow<ChatMessage>

    /** RPi로부터 수신되는 설정 ACK 스트림 */
    val settingAcks: Flow<SettingAck>

    /** RPi로부터 수신되는 전체 설정 응답 */
    val settingsResponse: Flow<Settings>

    /** RPi로부터 수신되는 에러 스트림 */
    val errors: Flow<BluetoothError>

    /** 재연결 시도 중 여부 */
    val isReconnecting: StateFlow<Boolean>

    /** 재연결 대기 중인 메시지 개수 */
    val pendingMessageCount: StateFlow<Int>

    // ── 신규: Wi-Fi 관련 Flow (MASTER-PLAN Section 4.2) ──────────

    /**
     * RPi Wi-Fi 및 디바이스 정보.
     * 블루투스 연결 직후 자동 수신. 최신값 유지 (StateFlow).
     * 아직 수신 전이면 null.
     */
    val wifiDeviceInfo: StateFlow<IncomingMessage.WifiDeviceInfo?>

    /**
     * Wi-Fi 스캔 결과.
     * sendWifiScanRequest() 호출 후 RPi가 응답할 때 emit.
     * SharedFlow (수집자가 없으면 유실됨 -- replay=0).
     */
    val wifiScanResult: SharedFlow<IncomingMessage.WifiScanResult>

    /**
     * Wi-Fi 연결 요청 수락 확인.
     * sendWifiConnectRequest() 호출 직후 RPi가 즉시 emit.
     * SharedFlow (replay=0).
     */
    val wifiConnectAck: SharedFlow<IncomingMessage.WifiConnectAck>

    /**
     * 실시간 Wi-Fi 연결 진행 상황.
     * 연결 시도 중 여러 번 emit될 수 있음 (phase 변화마다).
     * SharedFlow (replay=0).
     */
    val wifiStatus: SharedFlow<IncomingMessage.WifiStatus>

    // ── 신규: PipelineStatus / ConversationHistory Flow ──────────

    /**
     * 음성 파이프라인 진행 상태.
     * RPi에서 listening/thinking/speaking 등의 phase를 실시간 전송.
     * 최신값 유지 (StateFlow). 아직 수신 전이면 null.
     */
    val pipelineStatus: StateFlow<IncomingMessage.PipelineStatus?>

    /**
     * 대화 이력 응답.
     * sendConversationHistoryRequest() 호출 후 RPi가 응답할 때 emit.
     * SharedFlow (replay=0).
     */
    val conversationHistory: SharedFlow<IncomingMessage.ConversationHistory>

    /**
     * Phase 3: LLM 스트리밍 partial 응답.
     * 동일 ``id``로 여러 partial이 도착하며, ChatViewModel이 직접 collect하여
     * ChatRepository.appendStreamingPartial로 누적/렌더한다.
     * SharedFlow (replay=0).
     */
    val streamingPartials: SharedFlow<IncomingMessage.ConversationEntryPartial>

    // ── 신규: 메모리 관리 Flow ──────────────────────────────────

    /** 기억 목록 조회 결과. sendMemoryListRequest() 후 수신. SharedFlow (replay=0). */
    val memoryListResult: SharedFlow<IncomingMessage.MemoryListResult>

    /** 기억 삭제 확인. sendMemoryDeleteRequest() 후 수신. SharedFlow (replay=0). */
    val memoryDeleteAck: SharedFlow<IncomingMessage.MemoryDeleteAck>

    /** 기억 전체 삭제 확인. sendMemoryClearRequest() 후 수신. SharedFlow (replay=0). */
    val memoryClearAck: SharedFlow<IncomingMessage.MemoryClearAck>

    /** 기억 통계 결과. sendMemoryStatsRequest() 후 수신. SharedFlow (replay=0). */
    val memoryStatsResult: SharedFlow<IncomingMessage.MemoryStatsResult>

    /** 대화 기록 삭제 확인. sendConversationClearRequest() 후 수신. SharedFlow (replay=0). */
    val conversationClearAck: SharedFlow<IncomingMessage.ConversationClearAck>

    /** 프로필 조회 결과. sendProfileRequest() 후 수신. SharedFlow (replay=0). */
    val profileResult: SharedFlow<IncomingMessage.ProfileResult>

    /** 프로필 fact 삭제 확인. sendProfileFactDeleteRequest() 후 수신. SharedFlow (replay=0). */
    val profileFactDeleteAck: SharedFlow<IncomingMessage.ProfileFactDeleteAck>

    // ── 신규: 오디오 스트리밍 Flow ──────────────────────────────

    /** 오디오 스트리밍 ACK. SharedFlow (replay=0). */
    val audioStreamAck: SharedFlow<IncomingMessage.AudioStreamAck>

    /** 오디오 스트리밍 시작 요청 전송 */
    suspend fun sendAudioStreamStart(
        sampleRate: Int = 16000, channels: Int = 1, encoding: String = "pcm_16bit"
    ): Result<Unit>

    /** 오디오 청크 전송 (Base64 인코딩 PCM) */
    suspend fun sendAudioChunk(data: String, seq: Int): Result<Unit>

    /** 오디오 스트리밍 종료 요청 전송 */
    suspend fun sendAudioStreamStop(): Result<Unit>

    // ── 신규: 이미지 스트리밍 (Wave 3 C1) ───────────────────────────
    /**
     * 이미지 스트리밍 시작 요청 전송.
     * @param imageId 이미지 고유 ID (UUID)
     * @param totalChunks 청크 총 개수
     * @param totalBytes 원본 JPEG 바이트 크기
     * @param mimeType MIME 타입 (기본 image/jpeg)
     * @param text 사용자가 함께 입력한 텍스트
     * @param width 이미지 너비
     * @param height 이미지 높이
     */
    suspend fun sendImageStreamStart(
        imageId: String,
        totalChunks: Int,
        totalBytes: Int,
        mimeType: String = "image/jpeg",
        text: String,
        width: Int,
        height: Int
    ): Result<Unit>

    /** 이미지 청크 전송 (Base64 인코딩 JPEG 부분) */
    suspend fun sendImageChunk(imageId: String, seq: Int, data: String): Result<Unit>

    /** 이미지 스트리밍 종료 요청 전송 */
    suspend fun sendImageStreamStop(imageId: String): Result<Unit>

    /**
     * Bluetooth Discovery로 발견된 주변 기기 목록.
     * startDiscovery() 호출 후 ACTION_FOUND 수신 시 갱신된다.
     */
    val discoveredDevices: StateFlow<List<BluetoothDeviceInfo>>

    /** Discovery(스캔) 진행 여부 */
    val isDiscovering: StateFlow<Boolean>

    /** 페어링된 디바이스 목록 조회 */
    suspend fun getPairedDevices(): List<BluetoothDeviceInfo>

    /**
     * Bluetooth Discovery(스캔)를 시작한다.
     * BroadcastReceiver를 통해 주변 기기를 발견하여 discoveredDevices에 추가한다.
     */
    suspend fun startDiscovery()

    /** Bluetooth Discovery(스캔)를 중지한다. */
    suspend fun stopDiscovery()

    /** 특정 디바이스에 연결 */
    suspend fun connect(address: String): Result<Unit>

    /** 연결 해제 */
    suspend fun disconnect()

    /** 설정값 전송 */
    suspend fun sendSetting(key: String, value: String): Result<Unit>

    /** 마이크 ON/OFF 전송 */
    suspend fun sendMicControl(enabled: Boolean): Result<Unit>

    /**
     * 텍스트 채팅 메시지 전송.
     *
     * @param text 사용자 입력 텍스트
     * @param clientMsgId 클라이언트 측에서 발급한 UUID (Phase 2 dedupe).
     *                    not-null이면 페이로드에 client_msg_id로 포함되며,
     *                    서버는 user echo conversation_entry에 echo_of_client_msg_id로 reflect한다.
     *                    null이면 페이로드에 키 자체를 포함하지 않는다 (legacy 호환).
     */
    suspend fun sendChat(text: String, clientMsgId: String? = null): Result<Unit>

    /** Wi-Fi 설정 전송 */
    suspend fun sendWifiConfig(ssid: String, password: String): Result<Unit>

    /** 상태 요청 전송 */
    suspend fun sendStatusRequest(): Result<Unit>

    /** 전체 설정 요청 전송 */
    suspend fun sendSettingsRequest(): Result<Unit>

    /** Pong 응답 전송 (heartbeat) */
    suspend fun sendPong(): Result<Unit>

    // ── 신규: Wi-Fi 메서드 (MASTER-PLAN Section 4.2) ─────────────

    /**
     * Wi-Fi 스캔 요청 전송.
     * RPi는 수신 즉시 스캔 후 wifiScanResult로 응답.
     */
    suspend fun sendWifiScanRequest(): Result<Unit>

    /**
     * Wi-Fi 연결 요청 전송.
     * 오픈 네트워크인 경우 password에 빈 문자열("") 전달.
     * RPi는 즉시 wifiConnectAck로 수락 여부를 알리고,
     * 이후 wifiStatus로 진행 상황을 순차 전송.
     */
    suspend fun sendWifiConnectRequest(ssid: String, password: String): Result<Unit>

    // ── 신규: 대화 이력 요청 ─────────────────────────────────────

    /**
     * 대화 이력 요청 전송.
     * @param beforeId 이 ID 이전의 메시지를 요청 (페이지네이션). null이면 최신부터.
     * @param limit 요청할 최대 메시지 수 (기본 50).
     */
    suspend fun sendConversationHistoryRequest(beforeId: String?, limit: Int = 50): Result<Unit>

    // ── 신규: 메모리 관리 메서드 ────────────────────────────────────

    /** 기억 목록 요청. @param category 카테고리 필터 (null이면 전체). @param limit 최대 건수. */
    suspend fun sendMemoryListRequest(category: String? = null, limit: Int = 50): Result<Unit>

    /** 기억 삭제 요청. @param memoryId 삭제할 기억 ID. */
    suspend fun sendMemoryDeleteRequest(memoryId: Int): Result<Unit>

    /** 기억 전체 삭제 요청. */
    suspend fun sendMemoryClearRequest(): Result<Unit>

    /** 기억 통계 요청. */
    suspend fun sendMemoryStatsRequest(): Result<Unit>

    /** 대화 기록 삭제 요청. */
    suspend fun sendConversationClearRequest(): Result<Unit>

    /** 프로필 조회 요청. */
    suspend fun sendProfileRequest(): Result<Unit>

    /** 프로필 fact 삭제 요청. @param fact 삭제할 fact 텍스트. @param category fact 카테고리. */
    suspend fun sendProfileFactDeleteRequest(fact: String, category: String): Result<Unit>

    // ── 신규: 비용 추적 Flow / 메서드 (Wave 3 — B3) ─────────────────

    /** 비용 통계 응답. sendCostSummaryRequest() 후 수신. SharedFlow (replay=0). */
    val costSummary: SharedFlow<CostSummary>

    /** 비용 기록 페이지 응답. sendCostHistoryRequest() 후 수신. SharedFlow (replay=0). */
    val costHistoryPage: SharedFlow<CostHistoryPage>

    /** 비용 기록 초기화 ACK. sendCostClearRequest() 후 수신. SharedFlow (replay=0). */
    val costClearAck: SharedFlow<CostClearAck>

    /** 비용 통계 요청 전송. */
    suspend fun sendCostSummaryRequest(): Result<Unit>

    /**
     * 비용 기록 페이지 요청 전송.
     * @param page 1-base 페이지 번호 (1 이상)
     * @param pageSize 페이지당 레코드 수 (기본 50)
     */
    suspend fun sendCostHistoryRequest(page: Int = 1, pageSize: Int = 50): Result<Unit>

    /** 비용 기록 전체 초기화 요청 전송. */
    suspend fun sendCostClearRequest(): Result<Unit>

    // ── 신규: 페어링 리셋 (비대칭 페어링 비상 회복) ─────────────────
    /**
     * 서버에 페어링 리셋 요청을 송신한다.
     * 서버는 ACK 송신 → ~300ms 대기 → 자기 BD_ADDR을 BlueZ에서 RemoveDevice 호출.
     * 호출자는 이 메서드 호출 후 폰 측에서도 removeBondLocally()를 호출해야
     * 양쪽 페어링 상태가 일치한다.
     */
    suspend fun sendResetPairingRequest(): Result<Unit>

    /**
     * 폰 측 페어링(BluetoothDevice bond)을 reflection으로 해제한다.
     * Android는 BluetoothDevice.removeBond()가 hidden API라 리플렉션이 필요하다.
     *
     * @param address 해제할 디바이스 BD_ADDR (null이면 현재 연결된 디바이스)
     * @return true=성공, false=reflection 실패 또는 디바이스 미발견
     */
    suspend fun removeBondLocally(address: String? = null): Boolean
}

enum class ConnectionState {
    DISCONNECTED,
    CONNECTING,
    CONNECTED,
    ERROR
}

data class SettingAck(
    val key: String,
    val success: Boolean,
    val message: String
)

data class BluetoothError(
    val code: String,
    val message: String
)

enum class DeviceCategory {
    /** 이름이 "EmotionalChat" prefix이거나 SPP UUID(0x1101)를 가진 기기 — 최우선 표시 */
    LIKELY_TARGET,
    /** 이름은 받았으나 EmotionalChat이 아님 — 기타 known */
    OTHER_NAMED,
    /** name == null 인 모든 기기 (BLE Random NRPA 포함) — 기본 숨김 */
    UNKNOWN,
}

data class BluetoothDeviceInfo(
    val name: String,
    val address: String,
    val rssi: Int? = null,
    val category: DeviceCategory = DeviceCategory.UNKNOWN,
)
