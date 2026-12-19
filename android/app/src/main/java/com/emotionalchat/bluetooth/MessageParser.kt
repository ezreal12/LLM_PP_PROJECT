package com.emotionalchat.bluetooth

import android.util.Log
import com.emotionalchat.data.model.IncomingMessage
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

/**
 * RFCOMM 소켓에서 수신된 데이터를 \n 기준으로 분리하여
 * 완성된 메시지만 반환하는 스트림 파서.
 *
 * Integration Guide 섹션 3.2 구현.
 *
 * 동시성 보장:
 * - feed()와 reset() 메서드는 Mutex로 동기화되어
 *   재연결 중 데이터 손실/메모리 오류 방지
 */
class MessageParser(
    private val protocol: IMessageProtocol
) {
    companion object {
        private const val TAG = "BTMessageParser"
    }

    private val buffer = StringBuilder()
    private val mutex = Mutex()  // feed()와 reset() 동기화용

    // 누적 통계 (디버깅용 — feed/reset 횟수와 처리 메시지 수)
    private var totalFeedCount = 0L
    private var totalLinesProcessed = 0L
    private var totalParseFailures = 0L

    /**
     * 수신 데이터를 버퍼에 추가하고, 완성된 메시지(줄)를 파싱하여 반환한다.
     * 아직 \n이 없는 나머지 데이터는 버퍼에 보관한다.
     *
     * suspend 함수로 변경되었으므로, 코루틴 스코프에서 호출해야 한다.
     * feed()와 reset()은 Mutex로 동기화되어 경쟁 조건이 제거된다.
     *
     * @param data 수신된 문자열 데이터 (일부 또는 전체)
     * @return 파싱 완료된 IncomingMessage 목록
     */
    suspend fun feed(data: String): List<IncomingMessage> = mutex.withLock {
        val feedStartTs = System.currentTimeMillis()
        totalFeedCount++
        Log.d(
            TAG,
            "feed(): 진입 ts=$feedStartTs, ${data.length}자 수신, 버퍼=${buffer.length}자, " +
                "누적feed=$totalFeedCount, 누적lines=$totalLinesProcessed"
        )
        buffer.append(data)
        val messages = mutableListOf<IncomingMessage>()

        while (true) {
            val idx = buffer.indexOf('\n')
            if (idx < 0) {
                if (buffer.isNotEmpty()) {
                    Log.v(TAG, "feed(): 불완전한 데이터 버퍼 보관 (${buffer.length}자): '${buffer.toString().take(200)}'")
                }
                break
            }

            val line = buffer.substring(0, idx).trim()
            buffer.delete(0, idx + 1)

            if (line.isNotEmpty()) {
                val lineStartTs = System.currentTimeMillis()
                try {
                    val msg = protocol.deserialize(line)
                    val lineDurMs = System.currentTimeMillis() - lineStartTs
                    totalLinesProcessed++
                    Log.d(
                        TAG,
                        "feed(): 라인 파싱 성공 type=${msg::class.simpleName}, " +
                            "bytes=${line.toByteArray(Charsets.UTF_8).size}, durMs=$lineDurMs, ts=$lineStartTs"
                    )
                    messages.add(msg)
                } catch (e: Exception) {
                    totalParseFailures++
                    Log.e(
                        TAG,
                        "feed(): 라인 파싱 실패! ts=$lineStartTs, 누적실패=$totalParseFailures, " +
                            "원본(첫 200자)='${line.take(200)}', 오류=${e::class.simpleName}: ${e.message}",
                        e
                    )
                }
            }
        }
        val feedDurMs = System.currentTimeMillis() - feedStartTs
        // INFO 한 줄 요약 (메시지 1+개일 때만 — 빈 feed 노이즈 방지)
        if (messages.isNotEmpty()) {
            Log.i(
                TAG,
                "[feed] msgs=${messages.size}, types=${messages.map { it::class.simpleName }}, " +
                    "durMs=$feedDurMs, ts=$feedStartTs, bufferRemain=${buffer.length}"
            )
        }
        return@withLock messages
    }

    /**
     * 버퍼를 초기화한다.
     * 재연결 시 반드시 호출해야 한다.
     *
     * suspend 함수로 변경되었으므로, 코루틴 스코프에서 호출해야 한다.
     * feed()와 reset()은 Mutex로 동기화되어 경쟁 조건이 제거된다.
     */
    suspend fun reset() = mutex.withLock {
        val oldSize = buffer.length
        buffer.clear()
        Log.d(TAG, "reset(): 버퍼 초기화 (기존 ${oldSize}자 삭제)")
    }
}
