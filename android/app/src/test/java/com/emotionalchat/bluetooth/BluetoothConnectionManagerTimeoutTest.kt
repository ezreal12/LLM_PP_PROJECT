// BluetoothConnectionManagerTimeoutTest.kt
package com.emotionalchat.bluetooth

import com.emotionalchat.ui.BT_CONNECT_TIMEOUT_MS
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * T-A-01: BluetoothConnectionManager.connect() 강제 타임아웃 테스트
 *
 * BluetoothAdapter/BluetoothSocket은 Android 프레임워크 클래스라 unit test에서
 * 직접 mock하기 어려우므로, adapter=null 경로와 타임아웃 상수 존재 여부만 검증한다.
 * 실제 소켓 hang 시나리오는 integration/instrumented test에서 커버.
 */
class BluetoothConnectionManagerTimeoutTest {

    @Test
    fun `BT_CONNECT_TIMEOUT_MS constant must be defined and reasonable`() {
        // Secure RFCOMM: 12초
        assertTrue(
            "BT_CONNECT_TIMEOUT_MS should be between 5000 and 30000ms, got $BT_CONNECT_TIMEOUT_MS",
            BT_CONNECT_TIMEOUT_MS in 5_000L..30_000L
        )
    }

    @Test
    fun `connect with null adapter should fail immediately`() = runTest {
        val manager = BluetoothConnectionManager(adapter = null)
        val started = System.currentTimeMillis()
        val result = manager.connect("AA:BB:CC:DD:EE:FF")
        val durMs = System.currentTimeMillis() - started

        assertTrue("connect with null adapter must fail", result.isFailure)
        // adapter=null은 타임아웃 없이 즉시 실패해야 함 (1초 미만)
        assertTrue("connect with null adapter must fail fast (<1s), took ${durMs}ms", durMs < 1_000)
    }

    @Test
    fun `connect result failure should contain meaningful message`() = runTest {
        val manager = BluetoothConnectionManager(adapter = null)
        val result = manager.connect("AA:BB:CC:DD:EE:FF")

        assertTrue(result.isFailure)
        val msg = result.exceptionOrNull()?.message ?: ""
        assertTrue("failure message must not be empty", msg.isNotEmpty())
    }
}
