// BluetoothServiceSendMutexTest.kt
package com.emotionalchat.bluetooth

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.OutputStream

/**
 * T-A-03: sendData에 Mutex 적용 — OutputStream 인터리브 차단 테스트
 */
class BluetoothServiceSendMutexTest {

    /**
     * 두 코루틴이 동시에 sendData를 호출할 때 출력 스트림의 바이트가 인터리브되지 않아야 한다.
     * sendData가 suspend + Mutex.withLock이면, 각 메시지가 원자적으로 기록된다.
     */
    @Test
    fun `concurrent sendData calls must not interleave bytes on output stream`() = runTest {
        val captured = ByteArrayOutputStream()
        // 매 바이트마다 1ms delay 없이도 단순히 바이트를 기록하는 스트림
        val mockOut = object : OutputStream() {
            override fun write(b: Int) {
                captured.write(b)
            }
            override fun write(b: ByteArray, off: Int, len: Int) {
                // 인터리브를 시뮬레이션하기 위해 바이트 단위로 기록
                for (i in off until off + len) write(b[i].toInt())
            }
        }

        val protocol = MockMessageProtocol()
        val service = BluetoothService(protocol)
        service.setTestStreams(ByteArrayInputStream(byteArrayOf()), mockOut)

        val msgA = "A".repeat(20) + "\n"
        val msgB = "B".repeat(20) + "\n"

        // 두 suspend 함수 병렬 실행
        awaitAll(
            async(Dispatchers.Default) { service.sendData(msgA) },
            async(Dispatchers.Default) { service.sendData(msgB) }
        )

        val text = captured.toString(Charsets.UTF_8)
        val lines = text.lines().filter { it.isNotEmpty() }
        // Mutex가 있으면: 각 라인은 동일 문자만 포함 (인터리브 없음)
        assertEquals("두 메시지가 모두 전송되어야 함", 2, lines.size)
        for (line in lines) {
            val chars = line.toCharArray().toSet()
            assertTrue(
                "라인이 단일 문자로만 구성되어야 함 (Mutex 보장), 실제: '$line'",
                chars.size == 1
            )
        }
    }

    @Test
    fun `sendData with oversized message should throw`() = runTest {
        val protocol = MockMessageProtocol()
        val service = BluetoothService(protocol)
        val bigMsg = "X".repeat(40000) + "\n"
        val mockOut = ByteArrayOutputStream()
        service.setTestStreams(ByteArrayInputStream(byteArrayOf()), mockOut)

        var threw = false
        try {
            service.sendData(bigMsg)
        } catch (e: IllegalArgumentException) {
            threw = true
        }
        assertTrue("oversized message must throw IllegalArgumentException", threw)
    }
}
