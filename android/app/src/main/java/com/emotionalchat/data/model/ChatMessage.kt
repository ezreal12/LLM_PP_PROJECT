package com.emotionalchat.data.model

import java.util.UUID

/**
 * 메시지 출처를 나타내는 enum.
 */
enum class MessageSource {
    TEXT,       // 텍스트 입력
    VOICE,      // 음성 인식
    PROACTIVE   // 선제 대화
}

/**
 * 채팅 UI에 표시할 메시지 데이터 모델.
 */
data class ChatMessage(
    val id: String = UUID.randomUUID().toString(),
    val serverMessageId: String? = null,
    val text: String,
    val isFromUser: Boolean,
    val emotion: String = "neutral",
    val source: MessageSource = MessageSource.TEXT,
    val timestamp: Long = System.currentTimeMillis(),
    /**
     * 이미지 첨부 메시지의 경우 사용자 메시지 버블에 표시할 이미지 바이트의 Base64.
     * 텍스트 전용 메시지에서는 null.
     * Wave 3 C1 — 이미지 업로드 기능.
     */
    val imageThumbnailBase64: String? = null,
    /**
     * 송신측에서 발급한 UUID (Phase 2 dedupe).
     * 사용자 메시지 송신 시 부여하고, 서버 user echo 도착 시
     * echo_of_client_msg_id와 매칭하여 자기 ChatMessage에 serverMessageId를 채운다.
     * assistant 메시지나 history 로드 메시지에서는 null.
     */
    val clientMsgId: String? = null,
    /**
     * Phase 3: LLM 스트리밍 partial 응답 누적 중인지 여부.
     * true면 ChatScreen에서 cursor(▋) 또는 점진 fade-in 표시 가능.
     * 첫 partial 도착 시 true로 생성, is_final=true partial 수신 시 false 전환.
     */
    val isStreaming: Boolean = false
) {
    companion object {
        fun fromUser(text: String, clientMsgId: String? = null): ChatMessage =
            ChatMessage(
                text = text,
                isFromUser = true,
                source = MessageSource.TEXT,
                clientMsgId = clientMsgId,
            )

        fun fromConversationEntry(
            id: String,
            role: String,
            source: String,
            text: String,
            emotion: String?,
            timestamp: Long,
            echoOfClientMsgId: String? = null
        ): ChatMessage = ChatMessage(
            serverMessageId = id,
            text = text,
            isFromUser = role == "user",
            emotion = emotion ?: "neutral",
            source = when (source) {
                "voice" -> MessageSource.VOICE
                "proactive" -> MessageSource.PROACTIVE
                else -> MessageSource.TEXT
            },
            timestamp = timestamp,
            // user echo 시에만 reflect되며, ChatRepository가 ID 매칭 dedupe에 사용한다.
            clientMsgId = echoOfClientMsgId,
        )
    }
}
