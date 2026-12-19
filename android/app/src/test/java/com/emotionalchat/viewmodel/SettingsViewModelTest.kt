package com.emotionalchat.viewmodel

import com.emotionalchat.bluetooth.MockBluetoothRepository
import com.emotionalchat.data.model.AppSettings
import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.Settings
import com.emotionalchat.data.model.WifiNetwork
import com.emotionalchat.data.repository.SettingsRepository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class SettingsViewModelTest {

    private val testDispatcher = StandardTestDispatcher()
    private lateinit var mockBtRepo: MockBluetoothRepository
    private lateinit var settingsRepo: SettingsRepository
    private lateinit var viewModel: SettingsViewModel

    @Before
    fun setUp() {
        Dispatchers.setMain(testDispatcher)
        mockBtRepo = MockBluetoothRepository()
        settingsRepo = SettingsRepository(mockBtRepo)
        viewModel = SettingsViewModel(settingsRepo, mockBtRepo)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun `초기 settings는 기본 AppSettings이다`() = runTest {
        val initial = viewModel.settings.first()
        assertEquals(AppSettings(), initial)
    }

    @Test
    fun `초기 saveStatus는 IDLE이다`() = runTest {
        val initial = viewModel.saveStatus.first()
        assertEquals(SaveStatus.IDLE, initial)
    }

    @Test
    fun `updateSetting 호출 시 settings에 즉시 반영된다`() = runTest {
        viewModel.updateSetting("character_name", "미유")
        val updated = viewModel.settings.first()
        assertEquals("미유", updated.characterName)
    }

    @Test
    fun `updateSetting 호출 시 pendingChanges에 추가된다`() = runTest {
        viewModel.updateSetting("character_name", "미유")
        viewModel.updateSetting("user_nickname", "유저1")
        assertTrue(viewModel.pendingChanges.containsKey("character_name"))
        assertTrue(viewModel.pendingChanges.containsKey("user_nickname"))
        assertEquals("미유", viewModel.pendingChanges["character_name"])
        assertEquals("유저1", viewModel.pendingChanges["user_nickname"])
    }

    @Test
    fun `saveAllSettings 호출 시 pendingChanges를 모두 전송한다`() = runTest {
        viewModel.updateSetting("character_name", "미유")
        viewModel.updateSetting("user_nickname", "유저1")

        viewModel.saveAllSettings()
        advanceUntilIdle()

        // btRepo에 전송 확인
        assertTrue(mockBtRepo.sentSettings.contains("character_name" to "미유"))
        assertTrue(mockBtRepo.sentSettings.contains("user_nickname" to "유저1"))
    }

    @Test
    fun `saveAllSettings 성공 시 saveStatus가 SUCCESS가 된다`() = runTest {
        viewModel.updateSetting("character_name", "미유")

        viewModel.saveAllSettings()
        advanceUntilIdle()

        assertEquals(SaveStatus.SUCCESS, viewModel.saveStatus.first())
    }

    @Test
    fun `saveAllSettings 후 pendingChanges가 비워진다`() = runTest {
        viewModel.updateSetting("character_name", "미유")

        viewModel.saveAllSettings()
        advanceUntilIdle()

        assertTrue(viewModel.pendingChanges.isEmpty())
    }

    @Test
    fun `loadFromDevice 호출 시 btRepo의 sendSettingsRequest가 호출된다`() = runTest {
        viewModel.loadFromDevice()
        advanceUntilIdle()

        assertEquals(1, mockBtRepo.settingsRequestCount)
    }

    @Test
    fun `resetSaveStatus 호출 시 saveStatus가 IDLE로 변경된다`() = runTest {
        // 먼저 SUCCESS 상태로 만들기
        viewModel.updateSetting("character_name", "미유")
        viewModel.saveAllSettings()
        advanceUntilIdle()
        assertEquals(SaveStatus.SUCCESS, viewModel.saveStatus.first())

        // IDLE로 리셋
        viewModel.resetSaveStatus()
        assertEquals(SaveStatus.IDLE, viewModel.saveStatus.first())
    }

    @Test
    fun `btRepo의 settingsResponse가 emit되면 applyRemoteSettings가 호출된다`() = runTest {
        advanceUntilIdle() // init의 collect 시작 대기

        val remoteSettings = Settings(
            values = mapOf(
                "character_name" to "원격캐릭터",
                "user_nickname" to "원격유저"
            )
        )
        mockBtRepo._settingsResponse.emit(remoteSettings)
        advanceUntilIdle()

        val updated = viewModel.settings.first()
        assertEquals("원격캐릭터", updated.characterName)
        assertEquals("원격유저", updated.userNickname)
    }

    @Test
    fun `여러 설정을 변경하고 저장하면 모든 변경사항이 전송된다`() = runTest {
        viewModel.updateSetting("wifi_ssid", "MyWifi")
        viewModel.updateSetting("wifi_password", "pw123")
        viewModel.updateSetting("openrouter_api_key", "sk-key")

        viewModel.saveAllSettings()
        advanceUntilIdle()

        // wifi_ssid/wifi_password는 sendWifiConfig로, openrouter_api_key만 sendSetting으로 전송됨
        assertEquals(1, mockBtRepo.sentSettings.size)
        assertTrue(mockBtRepo.sentSettings.contains("openrouter_api_key" to "sk-key"))
        assertEquals(1, mockBtRepo.sentWifiConfigs.size)
        assertEquals("MyWifi" to "pw123", mockBtRepo.sentWifiConfigs[0])
        assertEquals(SaveStatus.SUCCESS, viewModel.saveStatus.first())
    }

    @Test
    fun `pendingChanges가 없을 때 saveAllSettings 호출하면 SUCCESS가 된다`() = runTest {
        viewModel.saveAllSettings()
        advanceUntilIdle()

        assertEquals(SaveStatus.SUCCESS, viewModel.saveStatus.first())
        assertEquals(0, mockBtRepo.sentSettings.size)
    }

    @Test
    fun `saveAllSettings 성공 시 loadFromDevice를 자동 호출한다`() = runTest {
        viewModel.updateSetting("character_name", "미유")

        viewModel.saveAllSettings()
        advanceUntilIdle()

        // 성공 후 settingsRepo.loadFromDevice() → btRepo.sendSettingsRequest() 호출 검증
        assertEquals(1, mockBtRepo.settingsRequestCount)
    }

    // ── Wi-Fi 신규 기능 테스트 ──

    @Test
    fun `초기 wifiDeviceInfo는 null이다`() = runTest {
        assertNull(viewModel.wifiDeviceInfo.first())
    }

    @Test
    fun `초기 wifiNetworks는 빈 목록이다`() = runTest {
        assertTrue(viewModel.wifiNetworks.first().isEmpty())
    }

    @Test
    fun `초기 isScanning은 false이다`() = runTest {
        assertFalse(viewModel.isScanning.first())
    }

    @Test
    fun `초기 wifiConnectPhase는 null이다`() = runTest {
        assertNull(viewModel.wifiConnectPhase.first())
    }

    @Test
    fun `requestWifiScan 호출 시 isScanning이 true가 된다`() = runTest {
        advanceUntilIdle() // init collect 시작 대기

        viewModel.requestWifiScan()
        advanceUntilIdle()

        assertTrue(viewModel.isScanning.first())
        assertEquals(1, mockBtRepo.wifiScanRequestCount)
    }

    @Test
    fun `wifiScanResult를 수신하면 wifiNetworks가 업데이트되고 isScanning이 false가 된다`() = runTest {
        advanceUntilIdle()

        // 스캔 요청 → isScanning = true
        viewModel.requestWifiScan()
        advanceUntilIdle()
        assertTrue(viewModel.isScanning.first())

        // 스캔 결과 수신
        val networks = listOf(
            WifiNetwork(
                ssid = "HomeNetwork",
                signal = -45,
                signalBars = 4,
                security = "WPA2",
                frequency = "5GHz",
                connected = false
            ),
            WifiNetwork(
                ssid = "OfficeWifi",
                signal = -72,
                signalBars = 2,
                security = "WPA2",
                frequency = "2.4GHz",
                connected = true
            )
        )
        mockBtRepo._wifiScanResult.emit(IncomingMessage.WifiScanResult(networks))
        advanceUntilIdle()

        val result = viewModel.wifiNetworks.first()
        assertEquals(2, result.size)
        assertEquals("HomeNetwork", result[0].ssid)
        assertEquals("OfficeWifi", result[1].ssid)
        assertFalse(viewModel.isScanning.first())
    }

    @Test
    fun `wifiDeviceInfo 수신 시 wifiDeviceInfo StateFlow가 업데이트된다`() = runTest {
        advanceUntilIdle()

        val deviceInfo = IncomingMessage.WifiDeviceInfo(
            wifiConnected = true,
            ssid = "CurrentNetwork",
            ip = "192.168.1.100",
            signal = -52,
            security = "WPA2",
            frequency = "5GHz",
            hostname = "emotionalchat",
            mac = "B8:27:EB:xx:xx:xx"
        )
        mockBtRepo.wifiDeviceInfo.value = deviceInfo
        advanceUntilIdle()

        val received = viewModel.wifiDeviceInfo.first()
        assertNotNull(received)
        assertEquals("CurrentNetwork", received!!.ssid)
        assertEquals("192.168.1.100", received.ip)
        assertTrue(received.wifiConnected)
    }

    @Test
    fun `wifiDeviceInfo에서 Wi-Fi 미연결 상태를 수신할 수 있다`() = runTest {
        advanceUntilIdle()

        val deviceInfo = IncomingMessage.WifiDeviceInfo(
            wifiConnected = false,
            ssid = "",
            ip = "",
            signal = 0,
            security = "",
            frequency = "",
            hostname = "emotionalchat",
            mac = "B8:27:EB:xx:xx:xx"
        )
        mockBtRepo.wifiDeviceInfo.value = deviceInfo
        advanceUntilIdle()

        val received = viewModel.wifiDeviceInfo.first()
        assertNotNull(received)
        assertFalse(received!!.wifiConnected)
        assertEquals("", received.ssid)
    }

    @Test
    fun `connectToWifi 호출 시 wifiConnectPhase가 AwaitingAck이 된다`() = runTest {
        advanceUntilIdle()

        viewModel.connectToWifi("HomeNetwork", "password123")
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.AwaitingAck)
        assertEquals(1, mockBtRepo.sentWifiConnectRequests.size)
        assertEquals("HomeNetwork" to "password123", mockBtRepo.sentWifiConnectRequests[0])
    }

    @Test
    fun `connectToWifi 오픈 네트워크 호출 시 빈 비밀번호로 전송된다`() = runTest {
        advanceUntilIdle()

        viewModel.connectToWifi("OpenHotspot", "")
        advanceUntilIdle()

        assertEquals(1, mockBtRepo.sentWifiConnectRequests.size)
        assertEquals("OpenHotspot" to "", mockBtRepo.sentWifiConnectRequests[0])
    }

    @Test
    fun `wifi_connect_ack accepted=false 수신 시 wifiConnectPhase가 Failed가 된다`() = runTest {
        advanceUntilIdle()

        viewModel.connectToWifi("HomeNetwork", "pw")
        advanceUntilIdle()

        mockBtRepo._wifiConnectAck.emit(IncomingMessage.WifiConnectAck(ssid = "HomeNetwork", accepted = false))
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.Failed)
        assertEquals("REQUEST_REJECTED", (phase as WifiConnectPhase.Failed).errorCode)
    }

    @Test
    fun `wifi_status connecting 수신 시 wifiConnectPhase가 InProgress가 된다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            IncomingMessage.WifiStatus(
                ssid = "HomeNetwork",
                phase = "connecting",
                message = "연결 시도 중..."
            )
        )
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.InProgress)
        assertEquals("connecting", (phase as WifiConnectPhase.InProgress).phase)
        assertEquals("연결 시도 중...", phase.message)
    }

    @Test
    fun `wifi_status authenticating 수신 시 wifiConnectPhase가 InProgress가 된다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            IncomingMessage.WifiStatus(
                ssid = "HomeNetwork",
                phase = "authenticating",
                message = "인증 진행 중..."
            )
        )
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.InProgress)
        assertEquals("authenticating", (phase as WifiConnectPhase.InProgress).phase)
    }

    @Test
    fun `wifi_status obtaining_ip 수신 시 wifiConnectPhase가 InProgress가 된다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            IncomingMessage.WifiStatus(
                ssid = "HomeNetwork",
                phase = "obtaining_ip",
                message = "IP 주소 획득 중..."
            )
        )
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.InProgress)
        assertEquals("obtaining_ip", (phase as WifiConnectPhase.InProgress).phase)
    }

    @Test
    fun `wifi_status testing_internet 수신 시 wifiConnectPhase가 InProgress가 된다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            IncomingMessage.WifiStatus(
                ssid = "HomeNetwork",
                phase = "testing_internet",
                message = "인터넷 연결 테스트 중..."
            )
        )
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.InProgress)
        assertEquals("testing_internet", (phase as WifiConnectPhase.InProgress).phase)
    }

    @Test
    fun `wifi_status connected 수신 시 wifiConnectPhase가 Connected가 된다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            IncomingMessage.WifiStatus(
                ssid = "HomeNetwork",
                phase = "connected",
                message = "Wi-Fi 연결 성공, 인터넷 사용 가능",
                ip = "192.168.1.100",
                internet = true
            )
        )
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.Connected)
        val connected = phase as WifiConnectPhase.Connected
        assertEquals("192.168.1.100", connected.ip)
        assertTrue(connected.internet)
        assertEquals("Wi-Fi 연결 성공, 인터넷 사용 가능", connected.message)
    }

    @Test
    fun `wifi_status connected 인터넷 불가 수신 시 internet이 false이다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            IncomingMessage.WifiStatus(
                ssid = "HomeNetwork",
                phase = "connected",
                message = "Wi-Fi 연결됨, 인터넷 불가",
                ip = "192.168.1.100",
                internet = false
            )
        )
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.Connected)
        assertFalse((phase as WifiConnectPhase.Connected).internet)
    }

    @Test
    fun `wifi_status failed WRONG_PASSWORD 수신 시 wifiConnectPhase가 Failed가 된다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            IncomingMessage.WifiStatus(
                ssid = "HomeNetwork",
                phase = "failed",
                message = "비밀번호가 올바르지 않습니다",
                errorCode = "WRONG_PASSWORD"
            )
        )
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.Failed)
        val failed = phase as WifiConnectPhase.Failed
        assertEquals("WRONG_PASSWORD", failed.errorCode)
        assertEquals("비밀번호가 올바르지 않습니다", failed.message)
    }

    @Test
    fun `wifi_status failed SSID_NOT_FOUND 수신 시 errorCode가 올바르다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            IncomingMessage.WifiStatus(
                ssid = "GhostNetwork",
                phase = "failed",
                message = "해당 SSID를 찾을 수 없습니다",
                errorCode = "SSID_NOT_FOUND"
            )
        )
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.Failed)
        assertEquals("SSID_NOT_FOUND", (phase as WifiConnectPhase.Failed).errorCode)
    }

    @Test
    fun `wifi_status failed TIMEOUT 수신 시 errorCode가 올바르다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            IncomingMessage.WifiStatus(
                ssid = "HomeNetwork",
                phase = "failed",
                message = "연결 타임아웃",
                errorCode = "TIMEOUT"
            )
        )
        advanceUntilIdle()

        val phase = viewModel.wifiConnectPhase.first()
        assertTrue(phase is WifiConnectPhase.Failed)
        assertEquals("TIMEOUT", (phase as WifiConnectPhase.Failed).errorCode)
    }

    @Test
    fun `wifi_status disconnected 수신 시 wifiConnectPhase가 null이 된다`() = runTest {
        advanceUntilIdle()

        // 먼저 connected 상태로 만들기
        mockBtRepo._wifiStatus.emit(
            IncomingMessage.WifiStatus(ssid = "HomeNetwork", phase = "connected", message = "연결됨", ip = "192.168.1.1", internet = true)
        )
        advanceUntilIdle()
        assertTrue(viewModel.wifiConnectPhase.first() is WifiConnectPhase.Connected)

        // disconnected 수신
        mockBtRepo._wifiStatus.emit(
            IncomingMessage.WifiStatus(ssid = "HomeNetwork", phase = "disconnected", message = "연결 해제됨")
        )
        advanceUntilIdle()

        assertNull(viewModel.wifiConnectPhase.first())
    }

    @Test
    fun `resetWifiConnectPhase 호출 시 wifiConnectPhase가 null이 된다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            IncomingMessage.WifiStatus(
                ssid = "HomeNetwork",
                phase = "connected",
                message = "연결됨",
                ip = "192.168.1.1",
                internet = true
            )
        )
        advanceUntilIdle()
        assertNotNull(viewModel.wifiConnectPhase.first())

        viewModel.resetWifiConnectPhase()
        assertNull(viewModel.wifiConnectPhase.first())
    }

    @Test
    fun `연결 완료 후 새 스캔 요청 시 isScanning이 true가 된다`() = runTest {
        advanceUntilIdle()

        // 연결 완료 상태
        mockBtRepo._wifiStatus.emit(
            IncomingMessage.WifiStatus(ssid = "HomeNetwork", phase = "connected", message = "연결됨", ip = "192.168.1.1", internet = true)
        )
        advanceUntilIdle()

        // 새 스캔 요청
        viewModel.requestWifiScan()
        advanceUntilIdle()

        assertTrue(viewModel.isScanning.first())
        assertEquals(1, mockBtRepo.wifiScanRequestCount)
    }

    @Test
    fun `연속 wifi_status 수신 시 마지막 상태가 반영된다`() = runTest {
        advanceUntilIdle()

        mockBtRepo._wifiStatus.emit(
            IncomingMessage.WifiStatus(ssid = "HomeNetwork", phase = "connecting", message = "연결 시도 중...")
        )
        advanceUntilIdle()
        assertTrue(viewModel.wifiConnectPhase.first() is WifiConnectPhase.InProgress)

        mockBtRepo._wifiStatus.emit(
            IncomingMessage.WifiStatus(ssid = "HomeNetwork", phase = "authenticating", message = "인증 중...")
        )
        advanceUntilIdle()
        assertEquals("authenticating", (viewModel.wifiConnectPhase.first() as WifiConnectPhase.InProgress).phase)

        mockBtRepo._wifiStatus.emit(
            IncomingMessage.WifiStatus(ssid = "HomeNetwork", phase = "obtaining_ip", message = "IP 획득 중...")
        )
        advanceUntilIdle()
        assertEquals("obtaining_ip", (viewModel.wifiConnectPhase.first() as WifiConnectPhase.InProgress).phase)

        mockBtRepo._wifiStatus.emit(
            IncomingMessage.WifiStatus(ssid = "HomeNetwork", phase = "testing_internet", message = "인터넷 테스트 중...")
        )
        advanceUntilIdle()
        assertEquals("testing_internet", (viewModel.wifiConnectPhase.first() as WifiConnectPhase.InProgress).phase)

        mockBtRepo._wifiStatus.emit(
            IncomingMessage.WifiStatus(ssid = "HomeNetwork", phase = "connected", message = "연결됨", ip = "192.168.1.1", internet = true)
        )
        advanceUntilIdle()
        assertTrue(viewModel.wifiConnectPhase.first() is WifiConnectPhase.Connected)
    }
}
