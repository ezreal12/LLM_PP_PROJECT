package com.emotionalchat.bluetooth

import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.OutgoingMessage
import com.emotionalchat.data.model.WifiNetwork
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

/**
 * Wi-Fi 관련 신규 메시지 타입의 직렬화/역직렬화 테스트.
 * MASTER-PLAN Section 3의 프로토콜 계약 준수 여부를 검증한다.
 */
class WifiProtocolTest {

    private lateinit var protocol: MessageProtocol

    @Before
    fun setUp() {
        protocol = MessageProtocol()
    }

    // =============================================
    // serialize() — 신규 OutgoingMessage 테스트
    // =============================================

    @Test
    fun `WifiScanRequest를 JSON으로 직렬화한다`() {
        val message = OutgoingMessage.WifiScanRequest
        val json = protocol.serialize(message)

        assertEquals("""{"type":"wifi_scan_request"}""", json)
        assertFalse("줄바꿈이 없어야 한다", json.contains("\n"))
    }

    @Test
    fun `WifiConnectRequest를 JSON으로 직렬화한다 - 보안 네트워크`() {
        val message = OutgoingMessage.WifiConnectRequest(ssid = "HomeNetwork", password = "mypassword123")
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"type\":\"wifi_connect_request\""))
        assertTrue(json.contains("\"ssid\":\"HomeNetwork\""))
        assertTrue(json.contains("\"password\":\"mypassword123\""))
        assertFalse(json.contains("\n"))
    }

    @Test
    fun `WifiConnectRequest를 JSON으로 직렬화한다 - 오픈 네트워크`() {
        val message = OutgoingMessage.WifiConnectRequest(ssid = "OpenHotspot", password = "")
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"type\":\"wifi_connect_request\""))
        assertTrue(json.contains("\"ssid\":\"OpenHotspot\""))
        assertTrue(json.contains("\"password\":\"\""))
    }

    @Test
    fun `WifiConnectRequest에 한글 SSID가 포함되어도 직렬화된다`() {
        val message = OutgoingMessage.WifiConnectRequest(ssid = "집와이파이", password = "pw1234")
        val json = protocol.serialize(message)

        assertTrue(json.contains("\"ssid\":\"집와이파이\""))
    }

    // =============================================
    // deserialize() — wifi_device_info 테스트
    // =============================================

    @Test
    fun `wifi_device_info를 WifiDeviceInfo로 역직렬화한다 - 연결됨`() {
        val json = """
            {
              "type": "wifi_device_info",
              "wifi_connected": true,
              "ssid": "CurrentNetwork",
              "ip": "192.168.1.100",
              "signal": -52,
              "security": "WPA2",
              "frequency": "5GHz",
              "hostname": "emotionalchat",
              "mac": "B8:27:EB:xx:xx:xx"
            }
        """.trimIndent()

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiDeviceInfo)
        val info = result as IncomingMessage.WifiDeviceInfo
        assertTrue(info.wifiConnected)
        assertEquals("CurrentNetwork", info.ssid)
        assertEquals("192.168.1.100", info.ip)
        assertEquals(-52, info.signal)
        assertEquals("WPA2", info.security)
        assertEquals("5GHz", info.frequency)
        assertEquals("emotionalchat", info.hostname)
        assertEquals("B8:27:EB:xx:xx:xx", info.mac)
    }

    @Test
    fun `wifi_device_info를 WifiDeviceInfo로 역직렬화한다 - 미연결`() {
        val json = """
            {
              "type": "wifi_device_info",
              "wifi_connected": false,
              "ssid": "",
              "ip": "",
              "signal": 0,
              "security": "",
              "frequency": "",
              "hostname": "emotionalchat",
              "mac": "B8:27:EB:xx:xx:xx"
            }
        """.trimIndent()

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiDeviceInfo)
        val info = result as IncomingMessage.WifiDeviceInfo
        assertFalse(info.wifiConnected)
        assertEquals("", info.ssid)
        assertEquals("", info.ip)
        assertEquals(0, info.signal)
    }

    @Test
    fun `wifi_device_info에서 선택적 필드 누락 시 기본값 처리`() {
        val json = """{"type":"wifi_device_info","wifi_connected":false}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiDeviceInfo)
        val info = result as IncomingMessage.WifiDeviceInfo
        assertFalse(info.wifiConnected)
        assertEquals("", info.ssid)
        assertEquals("", info.ip)
        assertEquals(0, info.signal)
        assertEquals("", info.security)
        assertEquals("", info.frequency)
        assertEquals("", info.hostname)
        assertEquals("", info.mac)
    }

    // =============================================
    // deserialize() — wifi_scan_result 테스트
    // =============================================

    @Test
    fun `wifi_scan_result를 WifiScanResult로 역직렬화한다`() {
        val json = """
            {
              "type": "wifi_scan_result",
              "networks": [
                {
                  "ssid": "HomeNetwork",
                  "signal": -45,
                  "signal_bars": 4,
                  "security": "WPA2",
                  "frequency": "5GHz",
                  "connected": false
                },
                {
                  "ssid": "OfficeWifi",
                  "signal": -72,
                  "signal_bars": 2,
                  "security": "WPA2",
                  "frequency": "2.4GHz",
                  "connected": true
                }
              ]
            }
        """.trimIndent()

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiScanResult)
        val scanResult = result as IncomingMessage.WifiScanResult
        assertEquals(2, scanResult.networks.size)

        val first = scanResult.networks[0]
        assertEquals("HomeNetwork", first.ssid)
        assertEquals(-45, first.signal)
        assertEquals(4, first.signalBars)
        assertEquals("WPA2", first.security)
        assertEquals("5GHz", first.frequency)
        assertFalse(first.connected)

        val second = scanResult.networks[1]
        assertEquals("OfficeWifi", second.ssid)
        assertEquals(-72, second.signal)
        assertEquals(2, second.signalBars)
        assertTrue(second.connected)
    }

    @Test
    fun `wifi_scan_result에 오픈 네트워크도 역직렬화된다`() {
        val json = """
            {
              "type": "wifi_scan_result",
              "networks": [
                {
                  "ssid": "OpenHotspot",
                  "signal": -65,
                  "signal_bars": 3,
                  "security": "open",
                  "frequency": "2.4GHz",
                  "connected": false
                }
              ]
            }
        """.trimIndent()

        val result = protocol.deserialize(json)
        val scanResult = result as IncomingMessage.WifiScanResult
        assertEquals("open", scanResult.networks[0].security)
    }

    @Test
    fun `wifi_scan_result에 빈 networks 배열도 역직렬화된다`() {
        val json = """{"type":"wifi_scan_result","networks":[]}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiScanResult)
        val scanResult = result as IncomingMessage.WifiScanResult
        assertTrue(scanResult.networks.isEmpty())
    }

    @Test
    fun `wifi_scan_result에 networks 필드 누락 시 빈 리스트로 처리`() {
        val json = """{"type":"wifi_scan_result"}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiScanResult)
        val scanResult = result as IncomingMessage.WifiScanResult
        assertTrue(scanResult.networks.isEmpty())
    }

    // =============================================
    // deserialize() — wifi_connect_ack 테스트
    // =============================================

    @Test
    fun `wifi_connect_ack를 WifiConnectAck로 역직렬화한다 - 수락`() {
        val json = """{"type":"wifi_connect_ack","ssid":"HomeNetwork","accepted":true}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiConnectAck)
        val ack = result as IncomingMessage.WifiConnectAck
        assertEquals("HomeNetwork", ack.ssid)
        assertTrue(ack.accepted)
    }

    @Test
    fun `wifi_connect_ack를 WifiConnectAck로 역직렬화한다 - 거절`() {
        val json = """{"type":"wifi_connect_ack","ssid":"","accepted":false}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiConnectAck)
        val ack = result as IncomingMessage.WifiConnectAck
        assertFalse(ack.accepted)
    }

    // =============================================
    // deserialize() — wifi_status 테스트
    // =============================================

    @Test
    fun `wifi_status를 WifiStatus로 역직렬화한다 - connecting 단계`() {
        val json = """
            {
              "type": "wifi_status",
              "ssid": "HomeNetwork",
              "phase": "connecting",
              "message": "연결 시도 중..."
            }
        """.trimIndent()

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiStatus)
        val status = result as IncomingMessage.WifiStatus
        assertEquals("HomeNetwork", status.ssid)
        assertEquals("connecting", status.phase)
        assertEquals("연결 시도 중...", status.message)
        assertEquals("", status.ip)
        assertFalse(status.internet)
        assertEquals("", status.errorCode)
    }

    @Test
    fun `wifi_status를 WifiStatus로 역직렬화한다 - connected 단계`() {
        val json = """
            {
              "type": "wifi_status",
              "ssid": "HomeNetwork",
              "phase": "connected",
              "ip": "192.168.1.100",
              "internet": true,
              "message": "Wi-Fi 연결 성공, 인터넷 사용 가능"
            }
        """.trimIndent()

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiStatus)
        val status = result as IncomingMessage.WifiStatus
        assertEquals("connected", status.phase)
        assertEquals("192.168.1.100", status.ip)
        assertTrue(status.internet)
    }

    @Test
    fun `wifi_status를 WifiStatus로 역직렬화한다 - failed 단계`() {
        val json = """
            {
              "type": "wifi_status",
              "ssid": "HomeNetwork",
              "phase": "failed",
              "error_code": "WRONG_PASSWORD",
              "message": "비밀번호가 올바르지 않습니다"
            }
        """.trimIndent()

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiStatus)
        val status = result as IncomingMessage.WifiStatus
        assertEquals("failed", status.phase)
        assertEquals("WRONG_PASSWORD", status.errorCode)
        assertEquals("비밀번호가 올바르지 않습니다", status.message)
    }

    @Test
    fun `wifi_status의 모든 phase 값이 역직렬화된다`() {
        val phases = listOf(
            "scanning", "connecting", "authenticating",
            "obtaining_ip", "testing_internet", "connected",
            "failed", "disconnected"
        )

        phases.forEach { phase ->
            val json = """{"type":"wifi_status","ssid":"Test","phase":"$phase","message":"테스트"}"""
            val result = protocol.deserialize(json)

            assertTrue("phase='$phase' 역직렬화 실패", result is IncomingMessage.WifiStatus)
            val status = result as IncomingMessage.WifiStatus
            assertEquals(phase, status.phase)
        }
    }

    @Test
    fun `wifi_status에서 선택적 필드 누락 시 기본값 처리`() {
        val json = """{"type":"wifi_status","ssid":"Test","phase":"connecting","message":""}"""

        val result = protocol.deserialize(json)

        assertTrue(result is IncomingMessage.WifiStatus)
        val status = result as IncomingMessage.WifiStatus
        assertEquals("", status.ip)
        assertFalse(status.internet)
        assertEquals("", status.errorCode)
    }

    // =============================================
    // 통합 테스트 — 기존 타입과 공존 확인
    // =============================================

    @Test
    fun `기존 ping 타입은 여전히 정상 역직렬화된다`() {
        val json = """{"type":"ping"}"""
        val result = protocol.deserialize(json)
        assertTrue(result is IncomingMessage.Ping)
    }

    @Test
    fun `기존 status 타입은 여전히 정상 역직렬화된다`() {
        val json = """{"type":"status","state":"idle","mic":false,"bt":true}"""
        val result = protocol.deserialize(json)
        assertTrue(result is IncomingMessage.Status)
    }

    @Test
    fun `신규 Wi-Fi 타입이 unknown으로 분류되지 않는다`() {
        val wifiTypes = listOf(
            """{"type":"wifi_device_info","wifi_connected":false}""",
            """{"type":"wifi_scan_result","networks":[]}""",
            """{"type":"wifi_connect_ack","ssid":"Test","accepted":true}""",
            """{"type":"wifi_status","ssid":"Test","phase":"connecting","message":""}"""
        )

        wifiTypes.forEach { json ->
            val result = protocol.deserialize(json)
            assertFalse(
                "Wi-Fi 타입이 Unknown으로 분류됨: $json",
                result is IncomingMessage.Unknown
            )
        }
    }
}
