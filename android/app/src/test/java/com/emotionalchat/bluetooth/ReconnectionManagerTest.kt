package com.emotionalchat.bluetooth

import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.*
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class ReconnectionManagerTest {

    // ============================================================
    // 초기 상태 테스트
    // ============================================================

    @Test
    fun `initial state is not reconnecting`() = runTest {
        val manager = ReconnectionManager(
            scope = this,
            onReconnectAttempt = { Result.failure(Exception("test")) },
            onReconnected = {},
            onMaxRetriesExceeded = {}
        )

        assertFalse(manager.isReconnecting.value)
        assertEquals(0, manager.getRetryCount())
    }

    // ============================================================
    // scheduleReconnect 테스트
    // ============================================================

    @Test
    fun `scheduleReconnect sets reconnecting true`() = runTest {
        val manager = ReconnectionManager(
            scope = this,
            onReconnectAttempt = { Result.failure(Exception("test")) },
            onReconnected = {},
            onMaxRetriesExceeded = {}
        )

        manager.scheduleReconnect()

        assertTrue(manager.isReconnecting.value)
    }

    // ============================================================
    // onConnected 테스트
    // ============================================================

    @Test
    fun `onConnected resets retry count and stops reconnecting`() = runTest {
        val manager = ReconnectionManager(
            scope = this,
            onReconnectAttempt = { Result.failure(Exception("test")) },
            onReconnected = {},
            onMaxRetriesExceeded = {}
        )

        manager.scheduleReconnect()
        assertTrue(manager.isReconnecting.value)

        manager.onConnected()
        advanceUntilIdle()

        assertEquals(0, manager.getRetryCount())
        assertFalse(manager.isReconnecting.value)
    }

    // ============================================================
    // max retries 테스트
    // ============================================================

    @Test
    fun `max retries exceeded calls callback`() = runTest {
        var maxRetriesExceededCalled = false

        val manager = ReconnectionManager(
            scope = this,
            onReconnectAttempt = { Result.failure(Exception("test")) },
            onReconnected = {},
            onMaxRetriesExceeded = { maxRetriesExceededCalled = true }
        )

        // 10회 시도를 모두 소진시킨다
        repeat(10) {
            manager.scheduleReconnect()
            // 각 시도의 지연 시간을 모두 진행
            advanceUntilIdle()
        }

        // 11번째 시도 시 maxRetries 초과
        manager.scheduleReconnect()

        assertTrue(maxRetriesExceededCalled)
        assertFalse(manager.isReconnecting.value)
    }

    // ============================================================
    // cancel 테스트
    // ============================================================

    @Test
    fun `cancel stops reconnection`() = runTest {
        val manager = ReconnectionManager(
            scope = this,
            onReconnectAttempt = { Result.failure(Exception("test")) },
            onReconnected = {},
            onMaxRetriesExceeded = {}
        )

        manager.scheduleReconnect()
        assertTrue(manager.isReconnecting.value)

        manager.cancel()

        assertFalse(manager.isReconnecting.value)
        assertEquals(0, manager.getRetryCount())
    }

    // ============================================================
    // 성공적인 재연결 테스트
    // ============================================================

    @Test
    fun `successful reconnect calls onReconnected callback`() = runTest {
        var reconnectedCalled = false

        val manager = ReconnectionManager(
            scope = this,
            onReconnectAttempt = { Result.success(Unit) },
            onReconnected = { reconnectedCalled = true },
            onMaxRetriesExceeded = {}
        )

        manager.scheduleReconnect()
        advanceUntilIdle()

        assertTrue(reconnectedCalled)
        assertFalse(manager.isReconnecting.value)
        assertEquals(0, manager.getRetryCount())
    }

    // ============================================================
    // 지수 백오프 지연 시간 테스트
    // ============================================================

    @Test
    fun `exponential backoff delays increase correctly`() = runTest {
        var attemptCount = 0
        val attemptTimestamps = mutableListOf<Long>()

        val manager = ReconnectionManager(
            scope = this,
            onReconnectAttempt = {
                attemptCount++
                attemptTimestamps.add(testScheduler.currentTime)
                Result.failure(Exception("test"))
            },
            onReconnected = {},
            onMaxRetriesExceeded = {}
        )

        manager.scheduleReconnect()

        // 모든 재시도 소진 (최대 10회)
        advanceUntilIdle()

        // 10회 시도되었는지 확인
        assertEquals(10, attemptCount)

        // 지수 백오프 지연 시간 확인:
        // 1차: 2초, 2차: 4초, 3차: 8초, 4차: 16초, 5차~: 30초 (최대)
        assertTrue(attemptTimestamps[0] >= 2000)
        assertTrue(attemptTimestamps[1] - attemptTimestamps[0] >= 4000)
        assertTrue(attemptTimestamps[2] - attemptTimestamps[1] >= 8000)
        assertTrue(attemptTimestamps[3] - attemptTimestamps[2] >= 16000)
        // 5차 이후는 30초로 제한
        assertTrue(attemptTimestamps[4] - attemptTimestamps[3] >= 30000)
    }

    // ============================================================
    // 중복 호출 방지 테스트
    // ============================================================

    @Test
    fun `duplicate scheduleReconnect is ignored when already active`() = runTest {
        var attemptCount = 0

        val manager = ReconnectionManager(
            scope = this,
            onReconnectAttempt = {
                attemptCount++
                Result.failure(Exception("test"))
            },
            onReconnected = {},
            onMaxRetriesExceeded = {}
        )

        manager.scheduleReconnect()
        // 이미 재연결 Job이 활성화 상태이므로 중복 호출은 무시됨
        manager.scheduleReconnect()
        manager.scheduleReconnect()

        // 첫 번째 지연(2초)만 진행
        advanceTimeBy(2001)
        testScheduler.runCurrent()

        // 중복 호출에도 불구하고 1회만 실행됨
        assertEquals(1, attemptCount)

        // 정리
        manager.cancel()
    }
}
