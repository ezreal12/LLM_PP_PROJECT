package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.OutgoingMessage
import com.emotionalchat.ui.BT_SPP_UUID
import com.emotionalchat.ui.BT_MAX_MESSAGE_SIZE
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

class BluetoothServiceTest {

    private lateinit var mockProtocol: MockMessageProtocol
    private lateinit var service: BluetoothService

    @Before
    fun setUp() {
        mockProtocol = MockMessageProtocol()
        service = BluetoothService(mockProtocol)
    }

    // ============================================================
    // connectionState 테스트
    // ============================================================

    @Test
    fun `초기 연결 상태는 DISCONNECTED이다`() = runTest {
        assertEquals(ConnectionState.DISCONNECTED, service.connectionState.value)
    }

    @Test
    fun `updateConnectionState로 CONNECTING 상태를 설정할 수 있다`() = runTest {
        service.updateConnectionState(ConnectionState.CONNECTING)
        assertEquals(ConnectionState.CONNECTING, service.connectionState.value)
    }

    @Test
    fun `updateConnectionState로 CONNECTED 상태를 설정할 수 있다`() = runTest {
        service.updateConnectionState(ConnectionState.CONNECTED)
        assertEquals(ConnectionState.CONNECTED, service.connectionState.value)
    }

    @Test
    fun `updateConnectionState로 ERROR 상태를 설정할 수 있다`() = runTest {
        service.updateConnectionState(ConnectionState.ERROR)
        assertEquals(ConnectionState.ERROR, service.connectionState.value)
    }

    @Test
    fun `updateConnectionState로 다시 DISCONNECTED로 복원할 수 있다`() = runTest {
        service.updateConnectionState(ConnectionState.CONNECTED)
        service.updateConnectionState(ConnectionState.DISCONNECTED)
        assertEquals(ConnectionState.DISCONNECTED, service.connectionState.value)
    }

    // ============================================================
    // prepareMessage 테스트
    // ============================================================

    @Test
    fun `prepareMessage는 Setting 메시지를 JSON 문자열 + 개행으로 변환한다`() {
        val message = OutgoingMessage.Setting(key = "volume", value = "80")
        mockProtocol.serializeResult = """{"type":"setting","key":"volume","value":"80"}"""

        val result = service.prepareMessage(message)

        assertEquals("""{"type":"setting","key":"volume","value":"80"}""" + "\n", result)
        assertEquals(message, mockProtocol.lastSerializedMessage)
    }

    @Test
    fun `prepareMessage는 MicControl 메시지를 올바르게 변환한다`() {
        val message = OutgoingMessage.MicControl(enabled = true)

        val result = service.prepareMessage(message)

        assertTrue(result.endsWith("\n"))
        assertEquals(message, mockProtocol.lastSerializedMessage)
    }

    @Test
    fun `prepareMessage는 Chat 메시지를 올바르게 변환한다`() {
        val message = OutgoingMessage.Chat(text = "안녕하세요")

        val result = service.prepareMessage(message)

        assertTrue(result.endsWith("\n"))
        assertEquals(message, mockProtocol.lastSerializedMessage)
    }

    @Test
    fun `prepareMessage는 WifiConfig 메시지를 올바르게 변환한다`() {
        val message = OutgoingMessage.WifiConfig(ssid = "myWifi", password = "pass123")

        val result = service.prepareMessage(message)

        assertTrue(result.endsWith("\n"))
        assertEquals(message, mockProtocol.lastSerializedMessage)
    }

    @Test
    fun `prepareMessage는 StatusRequest 메시지를 올바르게 변환한다`() {
        val message = OutgoingMessage.StatusRequest

        val result = service.prepareMessage(message)

        assertTrue(result.endsWith("\n"))
        assertEquals(message, mockProtocol.lastSerializedMessage)
    }

    @Test
    fun `prepareMessage는 SettingsRequest 메시지를 올바르게 변환한다`() {
        val message = OutgoingMessage.SettingsRequest

        val result = service.prepareMessage(message)

        assertTrue(result.endsWith("\n"))
        assertEquals(message, mockProtocol.lastSerializedMessage)
    }

    // ============================================================
    // parseReceivedLine 테스트
    // ============================================================

    @Test
    fun `parseReceivedLine은 빈 라인에 대해 null을 반환한다`() {
        val result = service.parseReceivedLine("")
        assertNull(result)
    }

    @Test
    fun `parseReceivedLine은 공백만 있는 라인에 대해 null을 반환한다`() {
        val result = service.parseReceivedLine("   ")
        assertNull(result)
    }

    @Test
    fun `parseReceivedLine은 정상 JSON을 IncomingMessage로 파싱한다`() {
        val statusMessage = IncomingMessage.Status("idle", false, false)
        mockProtocol.deserializeResult = statusMessage

        val result = service.parseReceivedLine("""{"type":"status","state":"idle","mic":false,"bt":false}""")

        assertNotNull(result)
        assertTrue(result is IncomingMessage.Status)
        assertEquals("idle", (result as IncomingMessage.Status).state)
    }

    @Test
    fun `parseReceivedLine은 ConversationEntry 메시지를 올바르게 파싱한다`() {
        val conversationEntry = IncomingMessage.ConversationEntry(
            id = "msg_1",
            role = "assistant",
            source = "text",
            text = "안녕!",
            emotion = "happy",
            timestamp = System.currentTimeMillis()
        )
        mockProtocol.deserializeResult = conversationEntry

        val result = service.parseReceivedLine("""{"type":"conversation_entry","id":"msg_1","role":"assistant","source":"text","text":"안녕!","emotion":"happy","timestamp":1234567890}""")

        assertNotNull(result)
        assertTrue(result is IncomingMessage.ConversationEntry)
    }

    @Test
    fun `parseReceivedLine은 잘못된 JSON에 대해 null을 반환한다`() {
        mockProtocol.shouldThrowOnDeserialize = true

        val result = service.parseReceivedLine("this is not json")

        assertNull(result)
    }

    @Test
    fun `parseReceivedLine은 예외가 발생해도 null을 반환하고 예외를 던지지 않는다`() {
        mockProtocol.shouldThrowOnDeserialize = true

        val result = service.parseReceivedLine("{invalid json}")

        assertNull(result)
    }

    @Test
    fun `parseReceivedLine은 SettingAck 메시지를 올바르게 파싱한다`() {
        val settingAck = IncomingMessage.SettingAck("volume", true, "OK")
        mockProtocol.deserializeResult = settingAck

        val result = service.parseReceivedLine("""{"type":"setting_ack","key":"volume","success":true,"message":"OK"}""")

        assertNotNull(result)
        assertTrue(result is IncomingMessage.SettingAck)
    }

    @Test
    fun `parseReceivedLine은 Error 메시지를 올바르게 파싱한다`() {
        val error = IncomingMessage.Error("BT_ERR", "Connection lost")
        mockProtocol.deserializeResult = error

        val result = service.parseReceivedLine("""{"type":"error","code":"BT_ERR","message":"Connection lost"}""")

        assertNotNull(result)
        assertTrue(result is IncomingMessage.Error)
    }

    // ============================================================
    // companion object 상수 테스트
    // ============================================================

    @Test
    fun `SPP_UUID는 올바른 값을 가진다`() {
        assertEquals("00001101-0000-1000-8000-00805F9B34FB", BT_SPP_UUID)
    }

    @Test
    fun `MAX_MESSAGE_SIZE는 32768이다`() {
        assertEquals(32768, BT_MAX_MESSAGE_SIZE)
    }
}
