package com.emotionalchat.data.repository

import android.util.Log
import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.MessageSource
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * 채팅 메시지를 메모리에 보관하는 Repository.
 * StateFlow를 통해 메시지 목록의 변경을 구독할 수 있다.
 *
 * 서버 ID 기반 중복 제거, 히스토리 병합, 낙관적 업데이트 매핑을 지원한다.
 */
class ChatRepository {

    companion object {
        private const val TAG = "ChatRepository"
    }

    private val _messages = MutableStateFlow<List<ChatMessage>>(emptyList())

    /** 현재 채팅 메시지 목록 (StateFlow로 구독 가능) */
    val messages: StateFlow<List<ChatMessage>> = _messages.asStateFlow()

    /**
     * 단순 메시지 추가 (낙관적 UI 표시용).
     * 서버 응답을 기다리지 않고 즉시 UI에 표시할 때 사용한다.
     * @param message 추가할 ChatMessage
     */
    fun addMessage(message: ChatMessage) {
        Log.d(TAG, "메시지 추가: isFromUser=${message.isFromUser}, text='${message.text.take(50)}', 현재 메시지 수: ${_messages.value.size}")
        _messages.value = _messages.value + message
    }

    /**
     * 서버 ID 기반 중복 제거/업데이트.
     * - 서버 ID가 이미 존재하면 무시
     * - 낙관적 표시된 user 메시지의 serverMessageId 매핑
     * - 새 메시지면 추가
     * @param message 서버로부터 수신한 ChatMessage (serverMessageId 포함)
     */
    fun addOrUpdateByServerId(message: ChatMessage) {
        val current = _messages.value

        // 서버 ID로 이미 존재하면 무시
        if (message.serverMessageId != null &&
            current.any { it.serverMessageId == message.serverMessageId }) {
            Log.d(TAG, "중복 메시지 무시: serverMessageId=${message.serverMessageId}")
            return
        }

        // 낙관적 표시된 user 메시지 매핑.
        // Phase 2: clientMsgId 기반 ID 매칭을 우선 시도한다.
        // 서버 user echo의 echoOfClientMsgId가 ChatMessage.clientMsgId로 패스스루되어 들어오므로,
        // 동일 텍스트 빠른 연속 송신 시에도 정확한 1:1 매칭이 가능해진다.
        // 매칭 실패 시 기존 텍스트 매칭 fallback (legacy 호환 + 회귀 안전).
        if (message.isFromUser && message.serverMessageId != null) {
            // 1) ID 매칭 우선 (Phase 2 강화)
            if (message.clientMsgId != null) {
                val idxById = current.indexOfLast {
                    it.isFromUser && it.serverMessageId == null && it.clientMsgId == message.clientMsgId
                }
                if (idxById >= 0) {
                    Log.i(TAG, "[dedupe] match clientMsgId=${message.clientMsgId} serverMsgId=${message.serverMessageId} idx=$idxById")
                    _messages.value = current.toMutableList().apply {
                        set(idxById, get(idxById).copy(serverMessageId = message.serverMessageId))
                    }
                    return
                } else {
                    Log.i(TAG, "[dedupe] miss reason=no_local_match_for_clientMsgId clientMsgId=${message.clientMsgId} → fallback to text match")
                }
            } else {
                Log.i(TAG, "[dedupe] miss reason=server_did_not_reflect_clientMsgId text='${message.text.take(40)}' → fallback to text match")
            }

            // 2) 텍스트 매칭 fallback
            val idx = current.indexOfLast {
                it.isFromUser && it.serverMessageId == null && it.text == message.text
            }
            if (idx >= 0) {
                Log.d(TAG, "낙관적 메시지 매핑(text fallback): idx=$idx, serverMessageId=${message.serverMessageId}")
                _messages.value = current.toMutableList().apply {
                    set(idx, get(idx).copy(serverMessageId = message.serverMessageId))
                }
                return
            }
        }

        // 새 메시지 추가
        Log.d(TAG, "새 메시지 추가: serverMessageId=${message.serverMessageId}, isFromUser=${message.isFromUser}, text='${message.text.take(50)}'")
        _messages.value = current + message
    }

    /**
     * 히스토리 동기화 — 기존 메시지와 병합, 서버 ID 기반 중복 제거.
     * 재연결 시 서버에서 받은 히스토리를 기존 메시지에 병합한다.
     * @param entries 서버에서 수신한 히스토리 메시지 목록
     */
    fun syncFromHistory(entries: List<ChatMessage>) {
        val current = _messages.value
        val existingServerIds = current.mapNotNull { it.serverMessageId }.toSet()
        val newEntries = entries.filter {
            it.serverMessageId != null && it.serverMessageId !in existingServerIds
        }
        if (newEntries.isEmpty()) {
            Log.d(TAG, "히스토리 동기화: 새 메시지 없음 (수신 ${entries.size}개, 모두 중복)")
            return
        }
        Log.d(TAG, "히스토리 동기화: ${newEntries.size}개 새 메시지 병합 (수신 ${entries.size}개 중)")
        // 시간순 정렬로 병합
        _messages.value = (newEntries + current).sortedBy { it.timestamp }
    }

    /**
     * 더 보기 — 이전 히스토리를 앞에 추가.
     * 서버 ID 기반 중복 제거.
     * @param entries 이전 히스토리 메시지 목록
     */
    fun prependHistory(entries: List<ChatMessage>) {
        val current = _messages.value
        val existingServerIds = current.mapNotNull { it.serverMessageId }.toSet()
        val newEntries = entries.filter {
            it.serverMessageId != null && it.serverMessageId !in existingServerIds
        }
        Log.d(TAG, "이전 히스토리 추가: ${newEntries.size}개 (수신 ${entries.size}개 중, 기존 ${current.size}개)")
        _messages.value = newEntries + current
    }

    /**
     * Phase 3: LLM 스트리밍 partial 응답을 ChatMessage에 누적한다.
     *
     * 동일 ``serverId``로 여러 partial이 도착할 수 있으며, 동작 규칙:
     *  - serverId가 처음 보이면 → 새 ChatMessage 생성 (text=textChunk, isStreaming=true)
     *  - serverId가 이미 있으면 → 기존 ChatMessage.text 끝에 textChunk append, StateFlow emit
     *  - isFinal=true → isStreaming=false, emotion 적용 (필요 시)
     *
     * @param serverId partial의 ``id`` 필드 (스트리밍 동안 안정적으로 동일)
     * @param textChunk 새로 추가된 텍스트 조각 (final partial은 빈 문자열일 수 있음)
     * @param isFinal 마지막 partial 여부
     * @param emotion final 시점의 감정 (final이 아니거나 미수신이면 null)
     */
    fun appendStreamingPartial(
        serverId: String,
        textChunk: String,
        isFinal: Boolean,
        emotion: String? = null,
        timestamp: Long = System.currentTimeMillis()
    ) {
        val current = _messages.value
        val idx = current.indexOfLast { it.serverMessageId == serverId }
        if (idx < 0) {
            // 첫 partial → 새 ChatMessage 생성
            val newMsg = ChatMessage(
                serverMessageId = serverId,
                text = textChunk,
                isFromUser = false,
                emotion = emotion ?: "neutral",
                source = MessageSource.TEXT,
                timestamp = timestamp,
                isStreaming = !isFinal
            )
            Log.i(TAG, "[partial] new streaming msg serverId=$serverId len=${textChunk.length} isFinal=$isFinal")
            _messages.value = current + newMsg
            return
        }
        val existing = current[idx]
        val updated = existing.copy(
            text = existing.text + textChunk,
            emotion = emotion ?: existing.emotion,
            isStreaming = !isFinal
        )
        Log.d(TAG, "[partial] append serverId=$serverId chunkLen=${textChunk.length} totalLen=${updated.text.length} isFinal=$isFinal")
        _messages.value = current.toMutableList().apply { set(idx, updated) }
    }

    /**
     * 모든 메시지를 초기화한다.
     */
    fun clearMessages() {
        Log.i(TAG, "모든 메시지 삭제: 기존 ${_messages.value.size}개")
        _messages.value = emptyList()
    }
}
