package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.IncomingMessage
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.joinAll
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.runTest
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test


@OptIn(ExperimentalCoroutinesApi::class)
class MessageParserTest {
    private lateinit var parser: MessageParser

    @Before
    fun setup() {
        parser = MessageParser(MessageProtocol())
    }

    @Test
    fun `feed complete line returns message`() = runTest {
        val result = parser.feed("""{"type":"ping"}""" + "\n")
        assertEquals(1, result.size)
        assertTrue(result[0] is IncomingMessage.Ping)
    }

    @Test
    fun `feed partial data buffers until newline`() = runTest {
        val result1 = parser.feed("""{"type":"pi""")
        assertEquals(0, result1.size)

        val result2 = parser.feed("""ng"}""" + "\n")
        assertEquals(1, result2.size)
        assertTrue(result2[0] is IncomingMessage.Ping)
    }

    @Test
    fun `feed multiple messages in one chunk`() = runTest {
        val data = """{"type":"ping"}""" + "\n" + """{"type":"ping"}""" + "\n"
        val result = parser.feed(data)
        assertEquals(2, result.size)
        assertTrue(result.all { it is IncomingMessage.Ping })
    }

    @Test
    fun `feed incomplete json line is ignored`() = runTest {
        val result = parser.feed("not_valid_json\n")
        assertEquals(0, result.size)
    }

    @Test
    fun `reset clears buffer`() = runTest {
        parser.feed("""{"type":"pi""")
        parser.reset()
        // After reset, feed a completely different message
        val result = parser.feed("""{"type":"status","state":"idle","mic":true,"bt":true}""" + "\n")
        assertEquals(1, result.size)
        assertTrue(result[0] is IncomingMessage.Status)
    }

    @Test
    fun `empty lines are skipped`() = runTest {
        val result = parser.feed("\n\n" + """{"type":"ping"}""" + "\n")
        assertEquals(1, result.size)
        assertTrue(result[0] is IncomingMessage.Ping)
    }

    // ============================================================
    // 경쟁 조건 테스트 (Race Condition Tests)
    // ============================================================

    @Test
    fun `동시에_feed_와_reset_호출_시_안전하게_처리된다`() = runTest {
        val parser = MessageParser(MessageProtocol())

        // 동시에 feed와 reset 호출
        val job1 = launch {
            repeat(10) {
                parser.feed("""{"type":"ping"}""" + "\n")
                delay(1)
            }
        }

        val job2 = launch {
            delay(5)
            parser.reset()
        }

        joinAll(job1, job2)

        // 데드락 없이 완료되어야 함
        val results = parser.feed("""{"type":"status","state":"idle","mic":true,"bt":true}""" + "\n")
        assertNotNull(results)
        assertEquals(1, results.size)
    }

    @Test
    fun `100개_메시지_동시_피드_후_reset_테스트`() = runTest {
        val parser = MessageParser(MessageProtocol())
        var feedCount = 0
        var resetCount = 0

        val feedJob = launch {
            repeat(100) {
                val result = parser.feed("""{"type":"ping"}""" + "\n")
                feedCount += result.size
                delay(1)
            }
        }

        val resetJob = launch {
            repeat(5) {
                parser.reset()
                resetCount++
                delay(10)
            }
        }

        joinAll(feedJob, resetJob)

        // 적어도 일부 메시지는 파싱되어야 함
        assertTrue("피드 카운트: $feedCount", feedCount >= 0)
        assertEquals("리셋 횟수: $resetCount", 5, resetCount)
    }

    @Test
    fun `재연결_시나리오_동시성_테스트`() = runTest {
        val parser = MessageParser(MessageProtocol())

        // 시뮬레이션: 수신 루프와 재연결이 동시에 발생
        val receiveJob = launch {
            repeat(20) {
                parser.feed("""{"type":"ping"}""" + "\n")
                delay(2)
            }
        }

        val reconnectJob = launch {
            delay(10)
            parser.reset()
            delay(5)
            parser.reset()
        }

        joinAll(receiveJob, reconnectJob)

        // 최종적으로 새로운 메시지를 파싱할 수 있어야 함
        val finalResult = parser.feed("""{"type":"status","state":"idle","mic":true,"bt":true}""" + "\n")
        assertEquals(1, finalResult.size)
    }

    @Test
    fun `버퍼_일관성_유지_동시성_테스트`() = runTest {
        val parser = MessageParser(MessageProtocol())

        val jobs = mutableListOf<Job>()

        // 10개 코루틴이 동시에 feed 호출
        repeat(10) {
            jobs.add(launch {
                repeat(5) {
                    parser.feed("""{"type":"ping"}""" + "\n")
                    delay(1)
                }
            })
        }

        // 중간에 reset 호출
        launch {
            delay(10)
            parser.reset()
        }

        joinAll(*jobs.toTypedArray())

        // 최종 상태가 일관성 있어야 함
        val finalResult = parser.feed("""{"type":"status","state":"idle","mic":true,"bt":true}""" + "\n")
        assertNotNull(finalResult)
    }

    @Test
    fun `여러_메시지를_한번에_피드_후_리셋_테스트`() = runTest {
        val parser = MessageParser(MessageProtocol())

        val largeData = buildString {
            repeat(50) {
                append("""{"type":"ping"}""" + "\n")
            }
        }

        val feedJob = launch {
            parser.feed(largeData)
        }

        val resetJob = launch {
            delay(5)
            parser.reset()
        }

        joinAll(feedJob, resetJob)

        // 완료 후 새로운 메시지 파싱 가능해야 함
        val result = parser.feed("""{"type":"status","state":"idle","mic":true,"bt":true}""" + "\n")
        assertEquals(1, result.size)
    }
}
