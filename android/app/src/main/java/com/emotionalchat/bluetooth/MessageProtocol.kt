package com.emotionalchat.bluetooth

import android.util.Log
import com.emotionalchat.data.model.ConversationEntryData
import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.MemoryEntry
import com.emotionalchat.data.model.OutgoingMessage
import com.emotionalchat.data.model.UserProfile
import com.emotionalchat.data.model.WifiNetwork
import com.emotionalchat.data.remote.CostMessageParser
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.double
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.long
import kotlinx.serialization.json.put

/**
 * IMessageProtocol 구현체.
 * OutgoingMessage를 JSON 문자열로 직렬화하고,
 * JSON 문자열을 IncomingMessage로 역직렬화한다.
 *
 * kotlinx.serialization.json의 buildJsonObject, Json.parseToJsonElement 사용.
 */
class MessageProtocol : IMessageProtocol {
    companion object {
        private const val TAG = "BTMessageProtocol"
    }

    private val json = Json {
        ignoreUnknownKeys = true
        encodeDefaults = true
    }

    // 비용 추적 메시지 전용 파서 — Wave 2 B2 통합
    private val costParser = CostMessageParser()

    /**
     * OutgoingMessage를 JSON 문자열로 직렬화한다.
     * 줄바꿈 없이 한 줄로 출력한다.
     */
    override fun serialize(message: OutgoingMessage): String {
        val serializeStartTs = System.currentTimeMillis()
        Log.d(TAG, "serialize(): type=${message.type}, ts=$serializeStartTs")
        val jsonObject = when (message) {
            is OutgoingMessage.Setting -> buildJsonObject {
                put("type", "setting")
                put("key", message.key)
                put("value", message.value)
            }
            is OutgoingMessage.MicControl -> buildJsonObject {
                put("type", "mic_control")
                put("enabled", message.enabled)
            }
            is OutgoingMessage.Chat -> buildJsonObject {
                put("type", "chat")
                put("text", message.text)
                // clientMsgId가 not-null일 때만 키 포함 — 서버는 echo_of_client_msg_id로 reflect.
                // null이면 legacy 페이로드와 동일 (서버 backward-compat 보장).
                message.clientMsgId?.let { put("client_msg_id", it) }
            }
            is OutgoingMessage.WifiConfig -> buildJsonObject {
                put("type", "wifi_config")
                put("ssid", message.ssid)
                put("password", message.password)
            }
            is OutgoingMessage.StatusRequest -> buildJsonObject {
                put("type", "status_request")
            }
            is OutgoingMessage.SettingsRequest -> buildJsonObject {
                put("type", "settings_request")
            }
            is OutgoingMessage.Pong -> buildJsonObject {
                put("type", "pong")
            }
            // ── 신규: Wi-Fi 스캔 요청 ──────────────────────────
            is OutgoingMessage.WifiScanRequest -> buildJsonObject {
                put("type", "wifi_scan_request")
            }
            // ── 신규: Wi-Fi 연결 요청 ──────────────────────────
            is OutgoingMessage.WifiConnectRequest -> buildJsonObject {
                put("type", "wifi_connect_request")
                put("ssid", message.ssid)
                put("password", message.password)
            }
            // ── 신규: 대화 이력 요청 ────────────────────────────
            is OutgoingMessage.ConversationHistoryRequest -> buildJsonObject {
                put("type", "conversation_history_request")
                message.beforeId?.let { put("before_id", it) }
                put("limit", message.limit)
            }
            // ── 신규: 메모리 관리 ──────────────────────────────
            is OutgoingMessage.MemoryListRequest -> buildJsonObject {
                put("type", "memory_list_request")
                message.category?.let { put("category", it) }
                put("limit", message.limit)
            }
            is OutgoingMessage.MemoryDeleteRequest -> buildJsonObject {
                put("type", "memory_delete_request")
                put("memory_id", message.memoryId)
            }
            is OutgoingMessage.MemoryClearRequest -> buildJsonObject {
                put("type", "memory_clear_request")
            }
            is OutgoingMessage.MemoryStatsRequest -> buildJsonObject {
                put("type", "memory_stats_request")
            }
            is OutgoingMessage.ConversationClearRequest -> buildJsonObject {
                put("type", "conversation_clear_request")
            }
            is OutgoingMessage.ProfileRequest -> buildJsonObject {
                put("type", "profile_request")
            }
            is OutgoingMessage.ProfileFactDeleteRequest -> buildJsonObject {
                put("type", "profile_fact_delete_request")
                put("fact", message.fact)
                put("category", message.category)
            }
            // ── 신규: 오디오 스트리밍 ──────────────────────────
            is OutgoingMessage.AudioStreamStart -> buildJsonObject {
                put("type", "audio_stream_start")
                put("sample_rate", message.sampleRate)
                put("channels", message.channels)
                put("encoding", message.encoding)
            }
            is OutgoingMessage.AudioChunk -> buildJsonObject {
                put("type", "audio_chunk")
                put("data", message.data)
                put("seq", message.seq)
            }
            is OutgoingMessage.AudioStreamStop -> buildJsonObject {
                put("type", "audio_stream_stop")
            }
            // ── 신규: 이미지 스트리밍 (Wave 2 B1) ─────────────────
            // JSON 키는 camelCase로 통일 (서버 B2와 정확히 일치).
            is OutgoingMessage.ImageStreamStart -> buildJsonObject {
                put("type", "image_stream_start")
                put("imageId", message.imageId)
                put("totalChunks", message.totalChunks)
                put("totalBytes", message.totalBytes)
                put("mimeType", message.mimeType)
                put("text", message.text)
                put("width", message.width)
                put("height", message.height)
            }
            is OutgoingMessage.ImageChunk -> buildJsonObject {
                put("type", "image_chunk")
                put("imageId", message.imageId)
                put("seq", message.seq)
                put("data", message.data)
            }
            is OutgoingMessage.ImageStreamStop -> buildJsonObject {
                put("type", "image_stream_stop")
                put("imageId", message.imageId)
            }
            // ── 신규: 비용 추적 요청 ────────────────────────────
            is OutgoingMessage.CostSummaryRequest -> buildJsonObject {
                put("type", "cost_summary_request")
            }
            is OutgoingMessage.CostHistoryRequest -> buildJsonObject {
                put("type", "cost_history_request")
                put("page", message.page)
                put("page_size", message.pageSize)
            }
            is OutgoingMessage.CostClearRequest -> buildJsonObject {
                put("type", "cost_clear_request")
            }
            // ── 신규: 페어링 리셋 (비대칭 페어링 비상 회복) ──────
            is OutgoingMessage.ResetPairingRequest -> buildJsonObject {
                put("type", "reset_pairing_request")
            }
        }
        val result = jsonObject.toString()
        val logSafe = result.replace(Regex(""""password"\s*:\s*"[^"]*""""), """"password":"***"""")
        val serializeDurMs = System.currentTimeMillis() - serializeStartTs
        // INFO: 서버 로그와 1-1로 매칭 가능한 한 줄 요약 (type, bytes, ts, durMs)
        Log.i(
            TAG,
            "[serialize] type=${message.type}, bytes=${result.toByteArray(Charsets.UTF_8).size}, " +
                "durMs=$serializeDurMs, ts=$serializeStartTs"
        )
        Log.d(TAG, "serialize(): 결과(첫 200자)=${logSafe.take(200)}")
        return result
    }

    /**
     * JSON 문자열을 IncomingMessage로 역직렬화한다.
     * 알 수 없는 type인 경우 IncomingMessage.Unknown을 반환한다.
     *
     * @throws kotlinx.serialization.json.internal.JsonDecodingException 잘못된 JSON 형식인 경우
     */
    override fun deserialize(jsonStr: String): IncomingMessage {
        val deserializeStartTs = System.currentTimeMillis()
        val byteSize = jsonStr.toByteArray(Charsets.UTF_8).size
        val logSafeInput = jsonStr.replace(Regex(""""password"\s*:\s*"[^"]*""""), """"password":"***"""")
        Log.d(TAG, "deserialize(): bytes=$byteSize, ts=$deserializeStartTs, 입력(첫 200자)='${logSafeInput.take(200)}'")
        val element = json.parseToJsonElement(jsonStr)
        val obj = element.jsonObject
        val type = obj["type"]?.jsonPrimitive?.content
        if (type == null) {
            Log.e(TAG, "deserialize(): type 필드가 없습니다! 원본=$logSafeInput")
            throw IllegalArgumentException("type 필드가 없습니다: $logSafeInput")
        }
        Log.d(TAG, "deserialize(): type='$type'")

        return when (type) {
            "status" -> IncomingMessage.Status(
                state = obj["state"]?.jsonPrimitive?.content ?: "",
                mic = obj["mic"]?.jsonPrimitive?.boolean ?: false,
                bt = obj["bt"]?.jsonPrimitive?.boolean ?: false
            )
            // ── 신규: 대화 항목 (chat_response/voice_transcript 대체) ──
            "conversation_entry" -> {
                val id = obj["id"]?.jsonPrimitive?.content ?: ""
                val role = obj["role"]?.jsonPrimitive?.content ?: ""
                val source = obj["source"]?.jsonPrimitive?.content ?: ""
                val text = obj["text"]?.jsonPrimitive?.content ?: ""
                val emotion = obj["emotion"]?.jsonPrimitive?.contentOrNull
                val timestamp = obj["timestamp"]?.jsonPrimitive?.long ?: 0L
                // 서버가 user echo에 동봉한 reflect 키 (없거나 assistant entry면 null).
                val echoOfClientMsgId = obj["echo_of_client_msg_id"]?.jsonPrimitive?.contentOrNull
                IncomingMessage.ConversationEntry(id, role, source, text, emotion, timestamp, echoOfClientMsgId)
            }
            // ── Phase 3: LLM 스트리밍 partial 응답 ────────────────
            "conversation_entry_partial" -> {
                val id = obj["id"]?.jsonPrimitive?.content ?: ""
                val role = obj["role"]?.jsonPrimitive?.content ?: ""
                val source = obj["source"]?.jsonPrimitive?.content ?: ""
                val textChunk = obj["text_chunk"]?.jsonPrimitive?.content ?: ""
                val isFinal = obj["is_final"]?.jsonPrimitive?.boolean ?: false
                val echoOfClientMsgId = obj["echo_of_client_msg_id"]?.jsonPrimitive?.contentOrNull
                val emotion = obj["emotion"]?.jsonPrimitive?.contentOrNull
                val voiceSettingsObj = obj["voice_settings"]?.jsonObject
                val voiceSettings = voiceSettingsObj?.mapValues { entry ->
                    // 안전한 변환 — 문자열일 수도 있는 케이스 방지
                    runCatching { entry.value.jsonPrimitive.double }.getOrDefault(0.0)
                }
                val timestamp = obj["timestamp"]?.jsonPrimitive?.long ?: 0L
                IncomingMessage.ConversationEntryPartial(
                    id = id,
                    role = role,
                    source = source,
                    textChunk = textChunk,
                    isFinal = isFinal,
                    echoOfClientMsgId = echoOfClientMsgId,
                    emotion = emotion,
                    voiceSettings = voiceSettings,
                    timestamp = timestamp
                )
            }
            // ── 신규: 파이프라인 상태 ────────────────────────────────
            "pipeline_status" -> {
                val phase = obj["phase"]?.jsonPrimitive?.content ?: ""
                val message = obj["message"]?.jsonPrimitive?.content ?: ""
                IncomingMessage.PipelineStatus(phase, message)
            }
            "setting_ack" -> IncomingMessage.SettingAck(
                key = obj["key"]?.jsonPrimitive?.content ?: "",
                success = obj["success"]?.jsonPrimitive?.boolean ?: false,
                message = obj["message"]?.jsonPrimitive?.content ?: ""
            )
            "error" -> IncomingMessage.Error(
                code = obj["code"]?.jsonPrimitive?.content ?: "",
                message = obj["message"]?.jsonPrimitive?.content ?: ""
            )
            "settings_response" -> {
                val settingsObj = obj["settings"]?.jsonObject ?: JsonObject(emptyMap())
                val settingsMap = settingsObj.mapValues { it.value.jsonPrimitive.content }
                IncomingMessage.SettingsResponse(settings = settingsMap)
            }
            // ── 신규: 대화 이력 ─────────────────────────────────────
            "conversation_history" -> {
                val entriesArray = obj["entries"]?.jsonArray ?: kotlinx.serialization.json.JsonArray(emptyList())
                val entries = entriesArray.map { elem ->
                    val e = elem.jsonObject
                    ConversationEntryData(
                        id = e["id"]?.jsonPrimitive?.content ?: "",
                        role = e["role"]?.jsonPrimitive?.content ?: "",
                        source = e["source"]?.jsonPrimitive?.content ?: "",
                        text = e["text"]?.jsonPrimitive?.content ?: "",
                        emotion = e["emotion"]?.jsonPrimitive?.contentOrNull,
                        timestamp = e["timestamp"]?.jsonPrimitive?.long ?: 0L
                    )
                }
                val total = obj["total"]?.jsonPrimitive?.int ?: 0
                val hasMore = obj["has_more"]?.jsonPrimitive?.boolean ?: false
                IncomingMessage.ConversationHistory(entries, total, hasMore)
            }
            "ping" -> IncomingMessage.Ping
            // ── 신규: Wi-Fi 디바이스 정보 ────────────────────────
            "wifi_device_info" -> IncomingMessage.WifiDeviceInfo(
                wifiConnected = obj["wifi_connected"]?.jsonPrimitive?.boolean ?: false,
                ssid = obj["ssid"]?.jsonPrimitive?.content ?: "",
                ip = obj["ip"]?.jsonPrimitive?.content ?: "",
                signal = obj["signal"]?.jsonPrimitive?.int ?: 0,
                security = obj["security"]?.jsonPrimitive?.content ?: "",
                frequency = obj["frequency"]?.jsonPrimitive?.content ?: "",
                hostname = obj["hostname"]?.jsonPrimitive?.content ?: "",
                mac = obj["mac"]?.jsonPrimitive?.content ?: ""
            )
            // ── 신규: Wi-Fi 스캔 결과 ────────────────────────────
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
                IncomingMessage.WifiScanResult(networks = networks)
            }
            // ── 신규: Wi-Fi 연결 수락 확인 ───────────────────────
            "wifi_connect_ack" -> IncomingMessage.WifiConnectAck(
                ssid = obj["ssid"]?.jsonPrimitive?.content ?: "",
                accepted = obj["accepted"]?.jsonPrimitive?.boolean ?: false
            )
            // ── 신규: Wi-Fi 실시간 상태 ──────────────────────────
            "wifi_status" -> IncomingMessage.WifiStatus(
                ssid = obj["ssid"]?.jsonPrimitive?.content ?: "",
                phase = obj["phase"]?.jsonPrimitive?.content ?: "",
                message = obj["message"]?.jsonPrimitive?.content ?: "",
                ip = obj["ip"]?.jsonPrimitive?.content ?: "",
                internet = obj["internet"]?.jsonPrimitive?.boolean ?: false,
                errorCode = obj["error_code"]?.jsonPrimitive?.content ?: ""
            )
            // ── 신규: 메모리 관리 ──────────────────────────────────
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
                IncomingMessage.MemoryListResult(
                    memories = memories,
                    total = obj["total"]?.jsonPrimitive?.int ?: 0,
                    hasMore = obj["has_more"]?.jsonPrimitive?.boolean ?: false
                )
            }
            "memory_delete_ack" -> IncomingMessage.MemoryDeleteAck(
                memoryId = obj["memory_id"]?.jsonPrimitive?.int ?: 0,
                success = obj["success"]?.jsonPrimitive?.boolean ?: false,
                message = obj["message"]?.jsonPrimitive?.content ?: ""
            )
            "memory_clear_ack" -> IncomingMessage.MemoryClearAck(
                success = obj["success"]?.jsonPrimitive?.boolean ?: false,
                deletedCount = obj["deleted_count"]?.jsonPrimitive?.int ?: 0
            )
            "memory_stats_result" -> {
                val byCategoryObj = obj["by_category"]?.jsonObject ?: JsonObject(emptyMap())
                val byCategoryMap = byCategoryObj.mapValues { it.value.jsonPrimitive.int }
                IncomingMessage.MemoryStatsResult(
                    total = obj["total"]?.jsonPrimitive?.int ?: 0,
                    byCategory = byCategoryMap,
                    avgImportance = obj["avg_importance"]?.jsonPrimitive?.double ?: 0.0
                )
            }
            "conversation_clear_ack" -> IncomingMessage.ConversationClearAck(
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
                IncomingMessage.ProfileResult(
                    profile = UserProfile(
                        nickname = profileObj["nickname"]?.jsonPrimitive?.content ?: "",
                        identityFacts = identityFacts,
                        preferenceFacts = preferenceFacts,
                        preferences = preferencesMap,
                        lastInteraction = profileObj["last_interaction"]?.jsonPrimitive?.contentOrNull
                    )
                )
            }
            "profile_fact_delete_ack" -> IncomingMessage.ProfileFactDeleteAck(
                fact = obj["fact"]?.jsonPrimitive?.content ?: "",
                success = obj["success"]?.jsonPrimitive?.boolean ?: false,
                message = obj["message"]?.jsonPrimitive?.content ?: ""
            )
            // ── 신규: 오디오 스트리밍 ──────────────────────────
            "audio_stream_ack" -> IncomingMessage.AudioStreamAck(
                accepted = obj["accepted"]?.jsonPrimitive?.boolean ?: false,
                reason = obj["reason"]?.jsonPrimitive?.contentOrNull ?: ""
            )
            // ── 신규: 비용 추적 응답 (Wave 2 B2) ──────────────
            "cost_summary_response" -> {
                Log.d(TAG, "deserialize(): cost_summary_response 진입")
                // TODO: Wave 3 — B3 will wire ViewModel callback
                val summary = costParser.parseCostSummaryResponse(jsonStr)
                IncomingMessage.CostSummaryResponse(summary)
            }
            "cost_history_response" -> {
                Log.d(TAG, "deserialize(): cost_history_response 진입")
                // TODO: Wave 3 — B3 will wire ViewModel callback
                val page = costParser.parseCostHistoryResponse(jsonStr)
                IncomingMessage.CostHistoryResponse(page)
            }
            "cost_clear_ack" -> {
                Log.d(TAG, "deserialize(): cost_clear_ack 진입")
                // TODO: Wave 3 — B3 will wire ViewModel callback
                val ack = costParser.parseCostClearAck(jsonStr)
                IncomingMessage.CostClearAckMessage(ack)
            }
            else -> {
                Log.w(TAG, "deserialize(): 알 수 없는 type='$type', Unknown 반환")
                IncomingMessage.Unknown(jsonStr)
            }
        }.also { result ->
            val durMs = System.currentTimeMillis() - deserializeStartTs
            // INFO: 서버 송신 메시지 한 줄 요약 (type, bytes, ts, durMs) — 서버 타임라인과 비교
            Log.i(
                TAG,
                "[deserialize] type=$type, result=${result::class.simpleName}, " +
                    "bytes=$byteSize, durMs=$durMs, ts=$deserializeStartTs"
            )
        }
    }
}
