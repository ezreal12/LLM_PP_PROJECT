package com.emotionalchat.bluetooth

import android.util.Log
import com.emotionalchat.ui.RECONNECTION_BASE_DELAY_MS
import com.emotionalchat.ui.RECONNECTION_MAX_DELAY_MS
import com.emotionalchat.ui.MAX_RETRIES
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlin.math.min

/**
 * 블루투스 재연결 관리자.
 * Integration Guide 섹션 10.2 구현.
 *
 * 지수 백오프: 2초 -> 4초 -> 8초 -> 16초 -> 최대 30초
 * 최대 재시도: 10회
 */
class ReconnectionManager(
    private val scope: CoroutineScope,
    private val onReconnectAttempt: suspend () -> Result<Unit>,
    private val onReconnected: suspend () -> Unit,
    private val onMaxRetriesExceeded: () -> Unit
) {
    companion object {
        private const val TAG = "BTReconnection"
    }

    private var retryCount = 0
    private var totalFailures = 0L  // 누적 실패 횟수 (현재 세션)
    private var firstScheduleTs: Long = 0L  // 최초 재연결 트리거 시각 (총 복구 시간 추적용)

    private var reconnectJob: Job? = null

    private val _isReconnecting = MutableStateFlow(false)
    val isReconnecting: StateFlow<Boolean> = _isReconnecting.asStateFlow()

    /**
     * 재연결 시도를 시작한다.
     * 이미 재연결 중이면 무시한다.
     */
    fun scheduleReconnect() {
        if (reconnectJob?.isActive == true) {
            Log.d(TAG, "재연결 스케줄링 무시: 이미 재연결 진행 중")
            return
        }
        if (firstScheduleTs == 0L) firstScheduleTs = System.currentTimeMillis()
        Log.i(TAG, "[reconnect] schedule 시작 ts=${System.currentTimeMillis()}, firstScheduleTs=$firstScheduleTs, totalFailures=$totalFailures")
        startReconnectLoop()
    }

    private fun startReconnectLoop() {
        if (retryCount >= MAX_RETRIES) {
            Log.e(TAG, "최대 재시도 횟수($MAX_RETRIES) 초과! 재연결 포기")
            _isReconnecting.value = false
            reconnectJob = null
            onMaxRetriesExceeded()
            return
        }

        _isReconnecting.value = true
        val delay = min(RECONNECTION_BASE_DELAY_MS * (1L shl retryCount), RECONNECTION_MAX_DELAY_MS)
        retryCount++

        Log.w(TAG, "재연결 예약: 시도 #$retryCount/$MAX_RETRIES, ${delay}ms 후 실행")

        reconnectJob = scope.launch {
            delay(delay)
            val attemptStartTs = System.currentTimeMillis()
            Log.i(TAG, "[reconnect] attempt #$retryCount start ts=$attemptStartTs")
            val result = onReconnectAttempt()
            val attemptDurMs = System.currentTimeMillis() - attemptStartTs
            if (result.isSuccess) {
                val totalRecoveryMs = System.currentTimeMillis() - firstScheduleTs
                Log.i(
                    TAG,
                    "[reconnect] success #$retryCount attemptDurMs=$attemptDurMs, totalRecoveryMs=$totalRecoveryMs (firstSchedule부터)"
                )
                firstScheduleTs = 0L
                onConnected()
            } else {
                totalFailures++
                Log.w(
                    TAG,
                    "[reconnect] fail #$retryCount/$MAX_RETRIES attemptDurMs=$attemptDurMs, " +
                        "totalFailures=$totalFailures, err=${result.exceptionOrNull()?.message}",
                    result.exceptionOrNull()
                )
                reconnectJob = null
                startReconnectLoop()
            }
        }
    }

    /**
     * 연결 성공 시 호출. 카운터를 리셋한다.
     */
    fun onConnected() {
        Log.i(TAG, "연결 확인 - 재시도 카운터 리셋, 재연결 콜백 실행")
        retryCount = 0
        _isReconnecting.value = false
        reconnectJob?.cancel()
        reconnectJob = null
        scope.launch { onReconnected() }
    }

    /**
     * 재연결 시도를 중단한다.
     */
    fun cancel() {
        Log.i(TAG, "재연결 취소 (현재 재시도 횟수: $retryCount)")
        reconnectJob?.cancel()
        reconnectJob = null
        retryCount = 0
        _isReconnecting.value = false
    }

    /** 현재 재시도 횟수 (테스트용) */
    fun getRetryCount(): Int = retryCount
}
