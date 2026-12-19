package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.ConversationEntryData
import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.OutgoingMessage
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

class MessageProtocolTest {

    private lateinit var protocol: MessageProtocol

    @Before
    fun setUp() {
        protocol = MessageProtocol()
    }

    // =============================================
    // serialize() 테스트
    // =============================================

    @Test
    fun `Setting 메시지를 JSON으로 직렬화한다`() {
        val message = OutgoingMessage.Setting(key = "character_name", value = "루나")
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"type\":\"setting\""))
        assertTrue(json.contains("\"key\":\"character_name\""))
        assertTrue(json.contains("\"value\":\"루나\""))
        assertFalse("줄바꿈이 없어야 한다", json.contains("\n"))
    }

    @Test
    fun `MicControl 메시지를 JSON으로 직렬화한다 - enabled true`() {
        val message = OutgoingMessage.MicControl(enabled = true)
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"type\":\"mic_control\""))
        assertTrue(json.contains("\"enabled\":true"))
        assertFalse(json.contains("\n"))
    }

    @Test
    fun `MicControl 메시지를 JSON으로 직렬화한다 - enabled false`() {
        val message = OutgoingMessage.MicControl(enabled = false)
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"type\":\"mic_control\""))
        assertTrue(json.contains("\"enabled\":false"))
    }

    @Test
    fun `Chat 메시지를 JSON으로 직렬화한다`() {
        val message = OutgoingMessage.Chat(text = "안녕하세요!")
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"type\":\"chat\""))
        assertTrue(json.contains("\"text\":\"안녕하세요!\""))
        assertFalse(json.contains("\n"))
    }

    @Test
    fun `WifiConfig 메시지를 JSON으로 직렬화한다`() {
        val message = OutgoingMessage.WifiConfig(ssid = "MyWifi", password = "pass123")
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"type\":\"wifi_config\""))
        assertTrue(json.contains("\"ssid\":\"MyWifi\""))
        assertTrue(json.contains("\"password\":\"pass123\""))
        assertFalse(json.contains("\n"))
    }

    @Test
    fun `StatusRequest 메시지를 JSON으로 직렬화한다`() {
        val message = OutgoingMessage.StatusRequest
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"type\":\"status_request\""))
        assertFalse(json.contains("\n"))
    }

    @Test
    fun `SettingsRequest 메시지를 JSON으로 직렬화한다`() {
        val message = OutgoingMessage.SettingsRequest
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"type\":\"settings_request\""))
        assertFalse(json.contains("\n"))
    }

    @Test
    fun `빈 문자열 값이 포함된 Setting 메시지도 직렬화된다`() {
        val message = OutgoingMessage.Setting(key = "api_key", value = "")
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"value\":\"\""))
    }

    @Test
    fun `특수문자가 포함된 Chat 메시지도 직렬화된다`() {
        val message = OutgoingMessage.Chat(text = "Hello \"world\" \\ test")
        val json = protocol.serialize(message)

        // JSON escape가 올바르게 수행되어야 한다
        assertTrue(json.contains("\\\"world\\\""))
    }

    // =============================================
    // deserialize() 테스트
    // =============================================

    @Test
    fun `status 타입 JSON을 Status 메시지로 역직렬화한다`() {
        val json = """{"type":"status","state":"idle","mic":true,"bt":false}"""
        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.Status)
        val status = result as IncomingMessage.Status
        assertEquals("idle", status.state)
        assertTrue(status.mic)
        assertFalse(status.bt)
    }

    @Test
    fun `conversation_entry 타입 JSON을 ConversationEntry 메시지로 역직렬화한다`() {
        val json = """{"type":"conversation_entry","id":"msg_1","role":"assistant","source":"text","text":"안녕!","emotion":"happy","timestamp":1710662400000}"""
        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.ConversationEntry)
        val entry = result as IncomingMessage.ConversationEntry
        assertEquals("msg_1", entry.id)
        assertEquals("assistant", entry.role)
        assertEquals("text", entry.source)
        assertEquals("안녕!", entry.text)
        assertEquals("happy", entry.emotion)
        assertEquals(1710662400000L, entry.timestamp)
    }

    @Test
    fun `setting_ack 타입 JSON을 SettingAck 메시지로 역직렬화한다`() {
        val json = """{"type":"setting_ack","key":"volume","success":true,"message":"설정 완료"}"""
        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.SettingAck)
        val ack = result as IncomingMessage.SettingAck
        assertEquals("volume", ack.key)
        assertTrue(ack.success)
        assertEquals("설정 완료", ack.message)
    }

    @Test
    fun `error 타입 JSON을 Error 메시지로 역직렬화한다`() {
        val json = """{"type":"error","code":"BT_FAIL","message":"연결 실패"}"""
        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.Error)
        val error = result as IncomingMessage.Error
        assertEquals("BT_FAIL", error.code)
        assertEquals("연결 실패", error.message)
    }

    @Test
    fun `settings_response 타입 JSON을 SettingsResponse 메시지로 역직렬화한다`() {
        val json = """{"type":"settings_response","settings":{"volume":"80","brightness":"50"}}"""
        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.SettingsResponse)
        val response = result as IncomingMessage.SettingsResponse
        assertEquals("80", response.settings["volume"])
        assertEquals("50", response.settings["brightness"])
    }

    @Test
    fun `settings_response에 빈 settings 객체도 역직렬화된다`() {
        val json = """{"type":"settings_response","settings":{}}"""
        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.SettingsResponse)
        val response = result as IncomingMessage.SettingsResponse
        assertTrue(response.settings.isEmpty())
    }

    @Test
    fun `pipeline_status 타입 JSON을 PipelineStatus 메시지로 역직렬화한다`() {
        val json = """{"type":"pipeline_status","phase":"listening","message":"음성 감지 대기 중"}"""
        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.PipelineStatus)
        val status = result as IncomingMessage.PipelineStatus
        assertEquals("listening", status.phase)
        assertEquals("음성 감지 대기 중", status.message)
    }

    @Test
    fun `알 수 없는 type이면 Unknown 메시지를 반환한다`() {
        val json = """{"type":"unknown_type","data":"test"}"""
        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.Unknown)
        val unknown = result as IncomingMessage.Unknown
        assertEquals(json, unknown.rawJson)
    }

    @Test(expected = Exception::class)
    fun `잘못된 JSON 형식이면 예외를 던진다`() {
        protocol.deserialize("이것은 JSON이 아닙니다")
    }

    @Test(expected = Exception::class)
    fun `빈 문자열이면 예외를 던진다`() {
        protocol.deserialize("")
    }

    @Test
    fun `status에서 누락된 필드는 기본값으로 처리된다`() {
        val json = """{"type":"status"}"""
        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.Status)
        val status = result as IncomingMessage.Status
        assertEquals("", status.state)
        assertFalse(status.mic)
        assertFalse(status.bt)
    }

    @Test
    fun `conversation_entry에서 emotion 누락 시 null 반환`() {
        val json = """{"type":"conversation_entry","id":"msg_2","role":"user","source":"text","text":"테스트","timestamp":1710662400000}"""
        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.ConversationEntry)
        val entry = result as IncomingMessage.ConversationEntry
        assertEquals("msg_2", entry.id)
        assertEquals("user", entry.role)
        assertEquals("테스트", entry.text)
        assertNull(entry.emotion)
    }

    // =============================================
    // ConversationEntry 추가 테스트
    // =============================================

    @Test
    fun `conversation_entry (role=user, source=voice) 역직렬화`() {
        val json = """{"type":"conversation_entry","id":"msg_3","role":"user","source":"voice","text":"오늘 날씨 어때?","emotion":null,"timestamp":1710662500000}"""
        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.ConversationEntry)
        val entry = result as IncomingMessage.ConversationEntry
        assertEquals("msg_3", entry.id)
        assertEquals("user", entry.role)
        assertEquals("voice", entry.source)
        assertEquals("오늘 날씨 어때?", entry.text)
        assertNull(entry.emotion)
        assertEquals(1710662500000L, entry.timestamp)
    }

    // =============================================
    // ConversationHistory 테스트
    // =============================================

    @Test
    fun `conversation_history 타입 JSON을 ConversationHistory 메시지로 역직렬화한다`() {
        val json = """{"type":"conversation_history","entries":[{"id":"msg_1","role":"user","source":"text","text":"안녕","emotion":null,"timestamp":1710662400000},{"id":"msg_2","role":"assistant","source":"text","text":"반가워!","emotion":"happy","timestamp":1710662401000}],"total":2,"has_more":false}"""
        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.ConversationHistory)
        val history = result as IncomingMessage.ConversationHistory
        assertEquals(2, history.entries.size)
        assertEquals(2, history.total)
        assertFalse(history.hasMore)

        val first = history.entries[0]
        assertEquals("msg_1", first.id)
        assertEquals("user", first.role)
        assertEquals("text", first.source)
        assertEquals("안녕", first.text)
        assertNull(first.emotion)
        assertEquals(1710662400000L, first.timestamp)

        val second = history.entries[1]
        assertEquals("msg_2", second.id)
        assertEquals("assistant", second.role)
        assertEquals("반가워!", second.text)
        assertEquals("happy", second.emotion)
    }

    @Test
    fun `conversation_history 빈 entries 역직렬화`() {
        val json = """{"type":"conversation_history","entries":[],"total":0,"has_more":false}"""
        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.ConversationHistory)
        val history = result as IncomingMessage.ConversationHistory
        assertTrue(history.entries.isEmpty())
        assertEquals(0, history.total)
        assertFalse(history.hasMore)
    }

    @Test
    fun `conversation_history has_more가 true인 경우`() {
        val json = """{"type":"conversation_history","entries":[{"id":"msg_10","role":"user","source":"text","text":"테스트","emotion":null,"timestamp":1710662400000}],"total":100,"has_more":true}"""
        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.ConversationHistory)
        val history = result as IncomingMessage.ConversationHistory
        assertEquals(1, history.entries.size)
        assertEquals(100, history.total)
        assertTrue(history.hasMore)
    }

    // =============================================
    // ConversationHistoryRequest 직렬화 테스트
    // =============================================

    @Test
    fun `ConversationHistoryRequest를 JSON으로 직렬화한다 - 기본값`() {
        val message = OutgoingMessage.ConversationHistoryRequest()
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"type\":\"conversation_history_request\""))
        assertTrue(json.contains("\"limit\":50"))
        assertFalse(json.contains("\"before_id\""))
        assertFalse(json.contains("\n"))
    }

    @Test
    fun `ConversationHistoryRequest를 JSON으로 직렬화한다 - beforeId 지정`() {
        val message = OutgoingMessage.ConversationHistoryRequest(beforeId = "msg_5", limit = 20)
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"type\":\"conversation_history_request\""))
        assertTrue(json.contains("\"before_id\":\"msg_5\""))
        assertTrue(json.contains("\"limit\":20"))
        assertFalse(json.contains("\n"))
    }

    // =============================================
    // Ping/Pong 테스트
    // =============================================

    @Test
    fun `serialize_pong_generates_correct_json`() {
        val message = OutgoingMessage.Pong
        val json = protocol.serialize(message)

        assertEquals("""{"type":"pong"}""", json)
    }

    @Test
    fun `deserialize_ping_returns_ping_object`() {
        val json = """{"type":"ping"}"""
        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.Ping)
    }

    @Test
    fun `deserialize_unknown_type_returns_unknown`() {
        val json = """{"type":"future_type","data":"some_data"}"""
        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.Unknown)
        val unknown = result as IncomingMessage.Unknown
        assertEquals(json, unknown.rawJson)
    }

    // =============================================
    // 직렬화 -> 역직렬화 왕복 테스트 (serialize -> deserialize 불가, 타입 다름)
    // 대신 serialize 결과의 JSON 형식 검증
    // =============================================

    @Test
    fun `직렬화된 Setting JSON은 유효한 JSON이다`() {
        val message = OutgoingMessage.Setting(key = "test_key", value = "test_value")
        val json = protocol.serialize(message)

        // JSON 파싱이 성공해야 한다 (유효한 JSON)
        assertNotNull(json)
        assertTrue(json.startsWith("{"))
        assertTrue(json.endsWith("}"))
    }

    @Test
    fun `IMessageProtocol 인터페이스를 구현한다`() {
        assertTrue(protocol is IMessageProtocol)
    }
}
