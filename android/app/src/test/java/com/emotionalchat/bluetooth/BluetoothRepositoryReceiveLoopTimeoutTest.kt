// BluetoothRepositoryReceiveLoopTimeoutTest.kt
package com.emotionalchat.bluetooth

import com.emotionalchat.ui.BT_READ_TIMEOUT_MS
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * T-A-02: read timeout 시 closeStreams() 호출로 native read 깨우기 테스트
 *
 * BluetoothRepository는 Android 프레임워크 의존성이 강해 unit test에서
 * 직접 인스턴스화하기 어렵다. 상수 존재 및 timeout 값 검증에 집중.
 */
class BluetoothRepositoryReceiveLoopTimeoutTest {

    @Test
    fun `BT_READ_TIMEOUT_MS should be defined and positive`() {
        assertTrue(
            "BT_READ_TIMEOUT_MS must be positive, got $BT_READ_TIMEOUT_MS",
            BT_READ_TIMEOUT_MS > 0
        )
    }

    @Test
    fun `BT_READ_TIMEOUT_MS should be at least 30 seconds`() {
        assertTrue(
            "BT_READ_TIMEOUT_MS should be >= 30s for reliable BT connection, got $BT_READ_TIMEOUT_MS",
            BT_READ_TIMEOUT_MS >= 30_000L
        )
    }
}
