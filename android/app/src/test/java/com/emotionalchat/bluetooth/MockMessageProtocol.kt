package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.OutgoingMessage
import java.util.LinkedList
import java.util.Queue

/**
 * 테스트용 MessageProtocol Mock.
 * Bluetooth 팀이 Data/Protocol 팀 코드 없이 독립 테스트할 때 사용.
 *
 * E2E 테스트 지원:
 * - enqueueResponse: 응답 큐에 JSON 추가
 * - parseResponse: 다음 응답 가져오기
 * - responseQueue: 응답 저장소
 */
class MockMessageProtocol : IMessageProtocol {

    var lastSerializedMessage: OutgoingMessage? = null
    var serializeResult: String = "{}"
    var deserializeResult: IncomingMessage = IncomingMessage.Status("idle", false, false)
    var shouldThrowOnDeserialize: Boolean = false

    // E2E 테스트용: 응답 큐
    private val responseQueue: Queue<String> = LinkedList()

    override fun serialize(message: OutgoingMessage): String {
        lastSerializedMessage = message
        return when (message) {
            is OutgoingMessage.Setting ->
                """{"type":"setting","key":"${message.key}","value":"${message.value}"}"""
            is OutgoingMessage.MicControl ->
                """{"type":"mic_control","enabled":${message.enabled}}"""
            is OutgoingMessage.Chat ->
                """{"type":"chat","text":"${message.text}"}"""
            is OutgoingMessage.WifiConfig ->
                """{"type":"wifi_config","ssid":"${message.ssid}","password":"${message.password}"}"""
            is OutgoingMessage.StatusRequest ->
                """{"type":"status_request"}"""
            is OutgoingMessage.SettingsRequest ->
                """{"type":"settings_request"}"""
            is OutgoingMessage.Pong ->
                """{"type":"pong"}"""
            is OutgoingMessage.WifiScanRequest ->
                """{"type":"wifi_scan_request"}"""
            is OutgoingMessage.WifiConnectRequest ->
                """{"type":"wifi_connect_request","ssid":"${message.ssid}","password":"${message.password}"}"""
            is OutgoingMessage.ConversationHistoryRequest ->
                """{"type":"conversation_history_request","before_id":${if (message.beforeId != null) "\"${message.beforeId}\"" else "null"},"limit":${message.limit}}"""
            is OutgoingMessage.MemoryListRequest ->
                """{"type":"memory_list_request","category":${if (message.category != null) "\"${message.category}\"" else "null"},"limit":${message.limit}}"""
            is OutgoingMessage.MemoryDeleteRequest ->
                """{"type":"memory_delete_request","memory_id":${message.memoryId}}"""
            is OutgoingMessage.MemoryClearRequest ->
                """{"type":"memory_clear_request"}"""
            is OutgoingMessage.MemoryStatsRequest ->
                """{"type":"memory_stats_request"}"""
            is OutgoingMessage.ConversationClearRequest ->
                """{"type":"conversation_clear_request"}"""
            is OutgoingMessage.ProfileRequest ->
                """{"type":"profile_request"}"""
            is OutgoingMessage.ProfileFactDeleteRequest ->
                """{"type":"profile_fact_delete_request","fact":"${message.fact}","category":"${message.category}"}"""
            is OutgoingMessage.AudioStreamStart ->
                """{"type":"audio_stream_start","sample_rate":${message.sampleRate},"channels":${message.channels},"encoding":"${message.encoding}"}"""
            is OutgoingMessage.AudioChunk ->
                """{"type":"audio_chunk","data":"${message.data}","seq":${message.seq}}"""
            is OutgoingMessage.AudioStreamStop ->
                """{"type":"audio_stream_stop"}"""
            is OutgoingMessage.ImageStreamStart ->
                """{"type":"image_stream_start","image_id":"${message.imageId}"}"""
            is OutgoingMessage.ImageChunk ->
                """{"type":"image_chunk","image_id":"${message.imageId}","seq":${message.seq},"data":"${message.data}"}"""
            is OutgoingMessage.ImageStreamStop ->
                """{"type":"image_stream_stop","image_id":"${message.imageId}"}"""
            is OutgoingMessage.CostSummaryRequest ->
                """{"type":"cost_summary_request"}"""
            is OutgoingMessage.CostHistoryRequest ->
                """{"type":"cost_history_request","page":${message.page},"page_size":${message.pageSize}}"""
            is OutgoingMessage.CostClearRequest ->
                """{"type":"cost_clear_request"}"""
        }
    }

    override fun deserialize(json: String): IncomingMessage {
        if (shouldThrowOnDeserialize) {
            throw IllegalArgumentException("Mock deserialize error")
        }
        return deserializeResult
    }

    // E2E 테스트용 메서드
    fun enqueueResponse(json: String) {
        responseQueue.offer(json)
    }

    fun parseResponse(): String? {
        return responseQueue.poll()
    }

    fun hasMoreResponses(): Boolean {
        return responseQueue.isNotEmpty()
    }

    fun clearResponses() {
        responseQueue.clear()
    }
}
