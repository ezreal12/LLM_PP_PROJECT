package com.emotionalchat.data.model

import kotlinx.serialization.*
import kotlinx.serialization.json.*

/**
 * Android -> RPi 발신 메시지.
 * 공유 인터페이스 계약서 섹션 2.2 기반.
 */
@Serializable
sealed class OutgoingMessage {
    abstract val type: String

    @Serializable
    @SerialName("setting")
    data class Setting(
        override val type: String = "setting",
        val key: String,
        val value: String
    ) : OutgoingMessage()

    @Serializable
    @SerialName("mic_control")
    data class MicControl(
        override val type: String = "mic_control",
        val enabled: Boolean
    ) : OutgoingMessage()

    @Serializable
    @SerialName("chat")
    data class Chat(
        override val type: String = "chat",
        val text: String,
        /**
         * 클라이언트가 발급한 UUID v4.
         * 서버는 user echo conversation_entry 페이로드에 echo_of_client_msg_id로 reflect하여
         * 클라이언트가 본인의 ChatMessage와 매칭(dedupe)할 수 있게 한다.
         * null이면 페이로드에 키 자체를 포함하지 않는다 (legacy 호환).
         */
        @SerialName("client_msg_id") val clientMsgId: String? = null
    ) : OutgoingMessage()

    @Serializable
    @SerialName("wifi_config")
    data class WifiConfig(
        override val type: String = "wifi_config",
        val ssid: String,
        val password: String
    ) : OutgoingMessage()

    @Serializable
    @SerialName("status_request")
    data object StatusRequest : OutgoingMessage() {
        override val type: String = "status_request"
    }

    @Serializable
    @SerialName("settings_request")
    data object SettingsRequest : OutgoingMessage() {
        override val type: String = "settings_request"
    }

    @Serializable
    @SerialName("pong")
    data object Pong : OutgoingMessage() {
        override val type: String = "pong"
    }

    // ── 신규: Wi-Fi 스캔 요청 ──────────────────────────────────
    @Serializable
    @SerialName("wifi_scan_request")
    data object WifiScanRequest : OutgoingMessage() {
        override val type: String = "wifi_scan_request"
    }

    // ── 신규: Wi-Fi 연결 요청 ──────────────────────────────────
    @Serializable
    @SerialName("wifi_connect_request")
    data class WifiConnectRequest(
        override val type: String = "wifi_connect_request",
        val ssid: String,
        val password: String
    ) : OutgoingMessage()

    // ── 신규: 대화 이력 요청 ──────────────────────────────────
    @Serializable
    @SerialName("conversation_history_request")
    data class ConversationHistoryRequest(
        override val type: String = "conversation_history_request",
        val beforeId: String? = null,
        val limit: Int = 50
    ) : OutgoingMessage()

    // ── 신규: 메모리 관리 ──────────────────────────────────────
    @Serializable
    @SerialName("memory_list_request")
    data class MemoryListRequest(
        override val type: String = "memory_list_request",
        val category: String? = null,
        val limit: Int = 50
    ) : OutgoingMessage()

    @Serializable
    @SerialName("memory_delete_request")
    data class MemoryDeleteRequest(
        override val type: String = "memory_delete_request",
        val memoryId: Int
    ) : OutgoingMessage()

    @Serializable
    @SerialName("memory_clear_request")
    data object MemoryClearRequest : OutgoingMessage() {
        override val type: String = "memory_clear_request"
    }

    @Serializable
    @SerialName("memory_stats_request")
    data object MemoryStatsRequest : OutgoingMessage() {
        override val type: String = "memory_stats_request"
    }

    @Serializable
    @SerialName("conversation_clear_request")
    data object ConversationClearRequest : OutgoingMessage() {
        override val type: String = "conversation_clear_request"
    }

    @Serializable
    @SerialName("profile_request")
    data object ProfileRequest : OutgoingMessage() {
        override val type: String = "profile_request"
    }

    @Serializable
    @SerialName("profile_fact_delete_request")
    data class ProfileFactDeleteRequest(
        override val type: String = "profile_fact_delete_request",
        val fact: String,
        val category: String
    ) : OutgoingMessage()

    // ── 신규: 오디오 스트리밍 ──────────────────────────────────
    @Serializable
    @SerialName("audio_stream_start")
    data class AudioStreamStart(
        override val type: String = "audio_stream_start",
        val sampleRate: Int = 16000,
        val channels: Int = 1,
        val encoding: String = "pcm_16bit"
    ) : OutgoingMessage()

    @Serializable
    @SerialName("audio_chunk")
    data class AudioChunk(
        override val type: String = "audio_chunk",
        val data: String,  // Base64 encoded PCM
        val seq: Int
    ) : OutgoingMessage()

    @Serializable
    @SerialName("audio_stream_stop")
    data object AudioStreamStop : OutgoingMessage() {
        override val type: String = "audio_stream_stop"
    }

    // ── 신규: 이미지 스트리밍 (Wave 2 B1) ───────────────────────
    // JSON 키는 camelCase로 통일 (서버 B2와 정확히 일치).
    @Serializable
    @SerialName("image_stream_start")
    data class ImageStreamStart(
        override val type: String = "image_stream_start",
        val imageId: String,
        val totalChunks: Int,
        val totalBytes: Int,
        val mimeType: String = "image/jpeg",
        val text: String,
        val width: Int,
        val height: Int
    ) : OutgoingMessage()

    @Serializable
    @SerialName("image_chunk")
    data class ImageChunk(
        override val type: String = "image_chunk",
        val imageId: String,
        val seq: Int,
        val data: String  // Base64
    ) : OutgoingMessage()

    @Serializable
    @SerialName("image_stream_stop")
    data class ImageStreamStop(
        override val type: String = "image_stream_stop",
        val imageId: String
    ) : OutgoingMessage()

    // ── 신규: 비용 추적 ──────────────────────────────────────
    @Serializable
    @SerialName("cost_summary_request")
    data object CostSummaryRequest : OutgoingMessage() {
        override val type: String = "cost_summary_request"
    }

    @Serializable
    @SerialName("cost_history_request")
    data class CostHistoryRequest(
        override val type: String = "cost_history_request",
        val page: Int = 1,
        @SerialName("page_size") val pageSize: Int = 50
    ) : OutgoingMessage()

    @Serializable
    @SerialName("cost_clear_request")
    data object CostClearRequest : OutgoingMessage() {
        override val type: String = "cost_clear_request"
    }

    // ── 신규: 페어링 리셋 (비대칭 페어링 비상 회복) ──────────────
    // 서버는 수신 즉시 ACK 송신 후 ~300ms 뒤 BlueZ Adapter1.RemoveDevice 호출.
    // 폰은 자기 측 BluetoothDevice.removeBond()와 함께 사용한다.
    @Serializable
    @SerialName("reset_pairing_request")
    data object ResetPairingRequest : OutgoingMessage() {
        override val type: String = "reset_pairing_request"
    }
}

/**
 * RPi -> Android 수신 메시지.
 * 공유 인터페이스 계약서 섹션 2.3 기반.
 */
sealed class IncomingMessage {
    data class Status(
        val state: String,
        val mic: Boolean,
        val bt: Boolean
    ) : IncomingMessage()

    data class ConversationEntry(
        val id: String,
        val role: String,
        val source: String,
        val text: String,
        val emotion: String?,
        val timestamp: Long,
        /**
         * 서버가 user echo 송신 시 reflect한 client_msg_id.
         * 클라가 자기 낙관적 ChatMessage와 ID-기반 매칭(dedupe)할 때 사용.
         * 서버가 키를 포함하지 않은 경우 또는 assistant 응답 entry에서는 null.
         */
        val echoOfClientMsgId: String? = null
    ) : IncomingMessage()

    /**
     * Phase 3: LLM 스트리밍 partial 응답.
     *
     * 동일 ``id``로 여러 partial이 도착한다:
     *  - 첫 partial: 새 ChatMessage 생성 (text=textChunk, isStreaming=true)
     *  - 후속 partial: 같은 id의 ChatMessage.text에 textChunk append
     *  - is_final=True: isStreaming=false, emotion/voiceSettings 메타 적용
     *
     * 서버는 streaming 모드(`STREAMING_ENABLED=true`)일 때만 송신한다. 클라가
     * 이 메시지를 처리하지 못하면 Unknown으로 떨어지고 경고만 남는다.
     */
    data class ConversationEntryPartial(
        val id: String,
        val role: String,
        val source: String,
        val textChunk: String,
        val isFinal: Boolean,
        val echoOfClientMsgId: String? = null,
        val emotion: String? = null,
        val voiceSettings: Map<String, Double>? = null,
        val timestamp: Long = 0L
    ) : IncomingMessage()

    data class PipelineStatus(
        val phase: String,
        val message: String
    ) : IncomingMessage()

    data class ConversationHistory(
        val entries: List<ConversationEntryData>,
        val total: Int,
        val hasMore: Boolean
    ) : IncomingMessage()

    data class SettingAck(
        val key: String,
        val success: Boolean,
        val message: String
    ) : IncomingMessage()

    data class Error(
        val code: String,
        val message: String
    ) : IncomingMessage()

    data class SettingsResponse(
        val settings: Map<String, String>
    ) : IncomingMessage()

    data object Ping : IncomingMessage()

    // ── 신규: Wi-Fi 디바이스 정보 ─────────────────────────────
    data class WifiDeviceInfo(
        val wifiConnected: Boolean,
        val ssid: String,
        val ip: String,
        val signal: Int,
        val security: String,
        val frequency: String,
        val hostname: String,
        val mac: String
    ) : IncomingMessage()

    // ── 신규: Wi-Fi 스캔 결과 ─────────────────────────────────
    data class WifiScanResult(
        val networks: List<WifiNetwork>
    ) : IncomingMessage()

    // ── 신규: Wi-Fi 연결 수락 확인 ────────────────────────────
    data class WifiConnectAck(
        val ssid: String,
        val accepted: Boolean
    ) : IncomingMessage()

    // ── 신규: Wi-Fi 실시간 상태 ──────────────────────────────
    data class WifiStatus(
        val ssid: String,
        val phase: String,
        val message: String,
        val ip: String = "",
        val internet: Boolean = false,
        val errorCode: String = ""
    ) : IncomingMessage()

    // ── 신규: 메모리 관리 ─────────────────────────────────────
    data class MemoryListResult(
        val memories: List<MemoryEntry>,
        val total: Int,
        val hasMore: Boolean
    ) : IncomingMessage()

    data class MemoryDeleteAck(
        val memoryId: Int,
        val success: Boolean,
        val message: String
    ) : IncomingMessage()

    data class MemoryClearAck(
        val success: Boolean,
        val deletedCount: Int
    ) : IncomingMessage()

    data class MemoryStatsResult(
        val total: Int,
        val byCategory: Map<String, Int>,
        val avgImportance: Double
    ) : IncomingMessage()

    data class ConversationClearAck(
        val success: Boolean,
        val deletedCount: Int
    ) : IncomingMessage()

    data class ProfileResult(
        val profile: UserProfile
    ) : IncomingMessage()

    data class ProfileFactDeleteAck(
        val fact: String,
        val success: Boolean,
        val message: String
    ) : IncomingMessage()

    // ── 신규: 오디오 스트리밍 ACK ────────────────────────────────
    data class AudioStreamAck(
        val accepted: Boolean,
        val reason: String = ""
    ) : IncomingMessage()

    // ── 신규: 비용 추적 응답 ──────────────────────────────────
    /** cost_summary_response 페이로드 래퍼 */
    data class CostSummaryResponse(
        val summary: CostSummary
    ) : IncomingMessage()

    /** cost_history_response 페이로드 래퍼 */
    data class CostHistoryResponse(
        val page: CostHistoryPage
    ) : IncomingMessage()

    /** cost_clear_ack 페이로드 래퍼 */
    data class CostClearAckMessage(
        val ack: CostClearAck
    ) : IncomingMessage()

    data class Unknown(val rawJson: String) : IncomingMessage()

    companion object {
        fun fromJson(json: Json, jsonStr: String): IncomingMessage {
            val obj = json.parseToJsonElement(jsonStr).jsonObject
            val type = obj["type"]?.jsonPrimitive?.content ?: return Unknown(jsonStr)

            return when (type) {
                "status" -> Status(
                    state = obj["state"]?.jsonPrimitive?.content ?: "",
                    mic = obj["mic"]?.jsonPrimitive?.boolean ?: false,
                    bt = obj["bt"]?.jsonPrimitive?.boolean ?: false
                )
                "conversation_entry" -> ConversationEntry(
                    id = obj["id"]?.jsonPrimitive?.content ?: "",
                    role = obj["role"]?.jsonPrimitive?.content ?: "",
                    source = obj["source"]?.jsonPrimitive?.content ?: "",
                    text = obj["text"]?.jsonPrimitive?.content ?: "",
                    emotion = obj["emotion"]?.jsonPrimitive?.contentOrNull,
                    timestamp = obj["timestamp"]?.jsonPrimitive?.long ?: 0L,
                    echoOfClientMsgId = obj["echo_of_client_msg_id"]?.jsonPrimitive?.contentOrNull
                )
                "conversation_entry_partial" -> {
                    val voiceSettingsObj = obj["voice_settings"]?.jsonObject
                    val voiceSettings = voiceSettingsObj?.mapValues {
                        it.value.jsonPrimitive.double
                    }
                    ConversationEntryPartial(
                        id = obj["id"]?.jsonPrimitive?.content ?: "",
                        role = obj["role"]?.jsonPrimitive?.content ?: "",
                        source = obj["source"]?.jsonPrimitive?.content ?: "",
                        textChunk = obj["text_chunk"]?.jsonPrimitive?.content ?: "",
                        isFinal = obj["is_final"]?.jsonPrimitive?.boolean ?: false,
                        echoOfClientMsgId = obj["echo_of_client_msg_id"]?.jsonPrimitive?.contentOrNull,
                        emotion = obj["emotion"]?.jsonPrimitive?.contentOrNull,
                        voiceSettings = voiceSettings,
                        timestamp = obj["timestamp"]?.jsonPrimitive?.long ?: 0L
                    )
                }
                "pipeline_status" -> PipelineStatus(
                    phase = obj["phase"]?.jsonPrimitive?.content ?: "",
                    message = obj["message"]?.jsonPrimitive?.content ?: ""
                )
                "conversation_history" -> {
                    val entriesArray = obj["entries"]?.jsonArray ?: buildJsonArray {}
                    val entries = entriesArray.map { element ->
                        val entry = element.jsonObject
                        ConversationEntryData(
                            id = entry["id"]?.jsonPrimitive?.content ?: "",
                            role = entry["role"]?.jsonPrimitive?.content ?: "",
                            source = entry["source"]?.jsonPrimitive?.content ?: "",
                            text = entry["text"]?.jsonPrimitive?.content ?: "",
                            emotion = entry["emotion"]?.jsonPrimitive?.contentOrNull,
                            timestamp = entry["timestamp"]?.jsonPrimitive?.long ?: 0L
                        )
                    }
                    ConversationHistory(
                        entries = entries,
                        total = obj["total"]?.jsonPrimitive?.int ?: 0,
                        hasMore = obj["has_more"]?.jsonPrimitive?.boolean ?: false
                    )
                }
                "setting_ack" -> SettingAck(
                    key = obj["key"]?.jsonPrimitive?.content ?: "",
                    success = obj["success"]?.jsonPrimitive?.boolean ?: false,
                    message = obj["message"]?.jsonPrimitive?.content ?: ""
                )
                "error" -> Error(
                    code = obj["code"]?.jsonPrimitive?.content ?: "",
                    message = obj["message"]?.jsonPrimitive?.content ?: ""
                )
                "settings_response" -> {
                    val settingsObj = obj["settings"]?.jsonObject ?: JsonObject(emptyMap())
                    val settingsMap = settingsObj.mapValues { it.value.jsonPrimitive.content }
                    SettingsResponse(settings = settingsMap)
                }
                "ping" -> Ping
                "wifi_device_info" -> WifiDeviceInfo(
                    wifiConnected = obj["wifi_connected"]?.jsonPrimitive?.boolean ?: false,
                    ssid = obj["ssid"]?.jsonPrimitive?.content ?: "",
                    ip = obj["ip"]?.jsonPrimitive?.content ?: "",
                    signal = obj["signal"]?.jsonPrimitive?.int ?: 0,
                    security = obj["security"]?.jsonPrimitive?.content ?: "",
                    frequency = obj["frequency"]?.jsonPrimitive?.content ?: "",
                    hostname = obj["hostname"]?.jsonPrimitive?.content ?: "",
                    mac = obj["mac"]?.jsonPrimitive?.content ?: ""
                )
                "wifi_scan_result" -> {
                    val networksArray = obj["networks"]?.jsonArray ?: buildJsonArray {}
                    val networks = networksArray.map { element ->
                        val net = element.jsonObject
                        WifiNetwork(
                            ssid = net["ssid"]?.jsonPrimitive?.content ?: "",
                            signal = net["signal"]?.jsonPrimitive?.int ?: 0,
                            signalBars = net["signal_bars"]?.jsonPrimitive?.int ?: 0,
                            security = net["security"]?.jsonPrimitive?.content ?: "",
                            frequency = net["frequency"]?.jsonPrimitive?.content ?: "",
                            connected = net["connected"]?.jsonPrimitive?.boolean ?: false
                        )
                    }
                    WifiScanResult(networks = networks)
                }
                "wifi_connect_ack" -> WifiConnectAck(
                    ssid = obj["ssid"]?.jsonPrimitive?.content ?: "",
                    accepted = obj["accepted"]?.jsonPrimitive?.boolean ?: false
                )
                "wifi_status" -> WifiStatus(
                    ssid = obj["ssid"]?.jsonPrimitive?.content ?: "",
                    phase = obj["phase"]?.jsonPrimitive?.content ?: "",
                    message = obj["message"]?.jsonPrimitive?.content ?: "",
                    ip = obj["ip"]?.jsonPrimitive?.content ?: "",
                    internet = obj["internet"]?.jsonPrimitive?.boolean ?: false,
                    errorCode = obj["error_code"]?.jsonPrimitive?.content ?: ""
                )
                // ── 메모리 관리 ────────────────────────────────
                "memory_list_result" -> {
                    val memoriesArray = obj["memories"]?.jsonArray ?: buildJsonArray {}
                    val memories = memoriesArray.map { element ->
                        val mem = element.jsonObject
                        MemoryEntry(
                            id = mem["id"]?.jsonPrimitive?.int ?: 0,
                            category = mem["category"]?.jsonPrimitive?.content ?: "",
                            content = mem["content"]?.jsonPrimitive?.content ?: "",
                            importance = mem["importance"]?.jsonPrimitive?.double ?: 0.0,
                            createdAt = mem["created_at"]?.jsonPrimitive?.content ?: "",
                            lastAccessed = mem["last_accessed"]?.jsonPrimitive?.contentOrNull,
                            accessCount = mem["access_count"]?.jsonPrimitive?.int ?: 0
                        )
                    }
                    MemoryListResult(
                        memories = memories,
                        total = obj["total"]?.jsonPrimitive?.int ?: 0,
                        hasMore = obj["has_more"]?.jsonPrimitive?.boolean ?: false
                    )
                }
                "memory_delete_ack" -> MemoryDeleteAck(
                    memoryId = obj["memory_id"]?.jsonPrimitive?.int ?: 0,
                    success = obj["success"]?.jsonPrimitive?.boolean ?: false,
                    message = obj["message"]?.jsonPrimitive?.content ?: ""
                )
                "memory_clear_ack" -> MemoryClearAck(
                    success = obj["success"]?.jsonPrimitive?.boolean ?: false,
                    deletedCount = obj["deleted_count"]?.jsonPrimitive?.int ?: 0
                )
                "memory_stats_result" -> {
                    val byCategoryObj = obj["by_category"]?.jsonObject ?: JsonObject(emptyMap())
                    val byCategoryMap = byCategoryObj.mapValues { it.value.jsonPrimitive.int }
                    MemoryStatsResult(
                        total = obj["total"]?.jsonPrimitive?.int ?: 0,
                        byCategory = byCategoryMap,
                        avgImportance = obj["avg_importance"]?.jsonPrimitive?.double ?: 0.0
                    )
                }
                "conversation_clear_ack" -> ConversationClearAck(
                    success = obj["success"]?.jsonPrimitive?.boolean ?: false,
                    deletedCount = obj["deleted_count"]?.jsonPrimitive?.int ?: 0
                )
                "profile_result" -> {
                    val profileObj = obj["profile"]?.jsonObject ?: JsonObject(emptyMap())
                    val identityFacts = profileObj["identity_facts"]?.jsonArray
                        ?.map { it.jsonPrimitive.content } ?: emptyList()
                    val preferenceFacts = profileObj["preference_facts"]?.jsonArray
                        ?.map { it.jsonPrimitive.content } ?: emptyList()
                    val preferencesObj = profileObj["preferences"]?.jsonObject ?: JsonObject(emptyMap())
                    val preferencesMap = preferencesObj.mapValues { it.value.jsonPrimitive.content }
                    ProfileResult(
                        profile = UserProfile(
                            nickname = profileObj["nickname"]?.jsonPrimitive?.content ?: "",
                            identityFacts = identityFacts,
                            preferenceFacts = preferenceFacts,
                            preferences = preferencesMap,
                            lastInteraction = profileObj["last_interaction"]?.jsonPrimitive?.contentOrNull
                        )
                    )
                }
                "profile_fact_delete_ack" -> ProfileFactDeleteAck(
                    fact = obj["fact"]?.jsonPrimitive?.content ?: "",
                    success = obj["success"]?.jsonPrimitive?.boolean ?: false,
                    message = obj["message"]?.jsonPrimitive?.content ?: ""
                )
                // ── 신규: 오디오 스트리밍 ──────────────────────────
                "audio_stream_ack" -> AudioStreamAck(
                    accepted = obj["accepted"]?.jsonPrimitive?.boolean ?: false,
                    reason = obj["reason"]?.jsonPrimitive?.contentOrNull ?: ""
                )
                else -> Unknown(jsonStr)
            }
        }

        fun fromJsonOrNull(json: Json, jsonStr: String): IncomingMessage? {
            return try {
                fromJson(json, jsonStr)
            } catch (e: Exception) {
                null
            }
        }
    }
}

// =============================================
// 대화 보조 데이터 클래스
// =============================================

/**
 * 대화 이력 항목 데이터.
 * IncomingMessage.ConversationHistory의 entries 배열 요소.
 */
data class ConversationEntryData(
    val id: String,
    val role: String,
    val source: String,
    val text: String,
    val emotion: String?,
    val timestamp: Long
)

// =============================================
// Wi-Fi 보조 데이터 클래스
// =============================================

/**
 * Wi-Fi 네트워크 단일 항목.
 * IncomingMessage.WifiScanResult의 networks 배열 요소.
 *
 * JSON 필드 매핑:
 *   ssid         -> ssid
 *   signal       -> signal       (dBm 단위, 낮을수록 강함)
 *   signal_bars  -> signalBars   (1~4, UI 막대 표시용)
 *   security     -> security     ("open" | "WPA" | "WPA2" | "WPA3")
 *   frequency    -> frequency    ("2.4GHz" | "5GHz" | "6GHz" | "")
 *   connected    -> connected    (현재 연결 여부)
 */
data class WifiNetwork(
    val ssid: String,
    val signal: Int,
    val signalBars: Int,
    val security: String,
    val frequency: String,
    val connected: Boolean
)

// =============================================
// 메모리 관리 보조 데이터 클래스
// =============================================

/**
 * 메모리 항목 단일 엔트리.
 * IncomingMessage.MemoryListResult의 memories 배열 요소.
 *
 * JSON 필드 매핑:
 *   id             -> id
 *   category       -> category       ("personal" | "preference" | "event" | ...)
 *   content        -> content        (메모리 내용 텍스트)
 *   importance     -> importance     (0.0~1.0, 중요도)
 *   created_at     -> createdAt      (ISO 8601 문자열)
 *   last_accessed  -> lastAccessed   (ISO 8601 문자열, nullable)
 *   access_count   -> accessCount    (조회 횟수)
 */
data class MemoryEntry(
    val id: Int,
    val category: String,
    val content: String,
    val importance: Double,
    val createdAt: String,
    val lastAccessed: String?,
    val accessCount: Int
)

/**
 * 사용자 프로필 정보.
 * IncomingMessage.ProfileResult의 profile 필드.
 *
 * JSON 필드 매핑:
 *   nickname          -> nickname
 *   identity_facts    -> identityFacts    (신원 관련 사실 목록)
 *   preference_facts  -> preferenceFacts  (선호도 관련 사실 목록)
 *   preferences       -> preferences     (설정 키-값 맵)
 *   last_interaction  -> lastInteraction  (ISO 8601 문자열, nullable)
 */
data class UserProfile(
    val nickname: String,
    val identityFacts: List<String>,
    val preferenceFacts: List<String>,
    val preferences: Map<String, String>,
    val lastInteraction: String?
)
