package com.emotionalchat.bluetooth

import android.util.Log
import com.emotionalchat.data.model.OutgoingMessage
import com.emotionalchat.ui.PENDING_MESSAGE_QUEUE_MAX_SIZE
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.atomic.AtomicInteger

/**
 * 전송 실패한 메시지를 임시 저장하는 큐.
 * 재연결 성공 시 이전 메시지들을 재전송한다.
 *
 * Thread-safe한 구현을 위해 ConcurrentLinkedQueue를 사용한다.
 * 최대 100개의 메시지를 저장할 수 있으며, 초과 시 드롭된다.
 *
 * 동시성 보장: AtomicInteger를 사용하여 크기를 원자적으로 추적하고,
 * ConcurrentLinkedQueue의 내부 동기화와 함께 TOCTOU 레이스 컨디션을 방지한다.
 */
class PendingMessageQueue {
    companion object {
        private const val TAG = "PendingMessageQueue"
    }

    private val queue = ConcurrentLinkedQueue<OutgoingMessage>()
    private val messageCount = AtomicInteger(0)  // 원자적 카운트 유지

    /**
     * 메시지를 큐에 추가한다.
     *
     * @param message 저장할 메시지
     * @return 성공 여부 (큐가 가득 찬 경우 false)
     */
    fun add(message: OutgoingMessage): Boolean {
        // synchronized 블록으로 TOCTOU 레이스 컨디션 방지
        synchronized(this) {
            val currentCount = messageCount.get()
            if (currentCount >= PENDING_MESSAGE_QUEUE_MAX_SIZE) {
                Log.w(TAG, "메시지 큐 가득찬 상태 ($currentCount/$PENDING_MESSAGE_QUEUE_MAX_SIZE)")
                return false
            }

            // queue에 추가 (synchronized 블록 내에서 원자성 보장)
            queue.offer(message)
            messageCount.incrementAndGet()
            val depth = messageCount.get()
            // INFO: 큐 적체 추적 — depth 급증 시 동기화 문제 신호
            Log.i(
                TAG,
                "[enqueue] type=${message.type}, depth=$depth/$PENDING_MESSAGE_QUEUE_MAX_SIZE, ts=${System.currentTimeMillis()}"
            )
            if (depth >= PENDING_MESSAGE_QUEUE_MAX_SIZE / 2) {
                Log.w(TAG, "[enqueue] 큐 적체 경고: depth=$depth (절반 이상)")
            }
            return true
        }
    }

    /**
     * 큐의 모든 메시지를 반환하고 비운다.
     *
     * 동시성 안전성: synchronized 블록으로 감싸서
     * poll()과 messageCount.set() 사이의 TOCTOU 레이스 컨디션을 방지한다.
     *
     * @return 큐의 모든 메시지 리스트 (선입선출 순서)
     */
    fun drainAll(): List<OutgoingMessage> {
        synchronized(this) {
            val messages = mutableListOf<OutgoingMessage>()
            while (true) {
                val msg = queue.poll() ?: break
                messages.add(msg)
            }
            messageCount.set(0)  // 드레인 후 카운트 초기화
            if (messages.isNotEmpty()) {
                // INFO: drain 시각과 메시지 타입 기록 — 재연결 후 일괄 재전송 추적
                Log.i(
                    TAG,
                    "[drain] count=${messages.size}, types=${messages.map { it.type }}, ts=${System.currentTimeMillis()}"
                )
            }
            return messages
        }
    }

    /**
     * 큐의 맨 앞 메시지를 제거 없이 확인한다.
     *
     * @return 큐의 맨 앞 메시지 (빈 경우 null)
     */
    fun peek(): OutgoingMessage? = queue.peek()

    /**
     * 큐의 크기를 반환한다.
     *
     * @return 현재 큐에 저장된 메시지 개수
     */
    fun size(): Int = messageCount.get()  // 원자적 읽기

    /**
     * 큐가 비어있는지 확인한다.
     *
     * @return 비어있으면 true
     */
    fun isEmpty(): Boolean = queue.isEmpty()

    /**
     * 큐를 비운다.
     */
    fun clear() {
        synchronized(this) {
            val previousCount = messageCount.get()
            queue.clear()
            messageCount.set(0)
            Log.d(TAG, "메시지 큐 비움 (이전 크기: $previousCount)")
        }
    }
}
