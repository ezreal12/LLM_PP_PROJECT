package com.emotionalchat.viewmodel

import com.emotionalchat.bluetooth.BluetoothError
import com.emotionalchat.bluetooth.ConnectionState
import com.emotionalchat.bluetooth.MockBluetoothRepository
import com.emotionalchat.data.model.ChatMessage
import com.emotionalchat.data.model.DeviceStatus
import com.emotionalchat.data.model.DeviceState
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class ChatViewModelTest {

    private lateinit var mockRepo: MockBluetoothRepository
    private lateinit var viewModel: ChatViewModel
    private val testDispatcher = StandardTestDispatcher()

    @Before
    fun setUp() {
        Dispatchers.setMain(testDispatcher)
        mockRepo = MockBluetoothRepository()
        viewModel = ChatViewModel(mockRepo)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    // ── 초기 상태 테스트 ──

    @Test
    fun `초기 메시지 목록은 비어있다`() = runTest {
        advanceUntilIdle()
        assertTrue(viewModel.messages.value.isEmpty())
    }

    @Test
    fun `초기 연결 상태는 DISCONNECTED이다`() = runTest {
        advanceUntilIdle()
        assertEquals(ConnectionState.DISCONNECTED, viewModel.connectionState.value)
    }

    @Test
    fun `초기 디바이스 상태의 state는 IDLE이다`() = runTest {
        advanceUntilIdle()
        assertEquals(DeviceState.IDLE, viewModel.deviceStatus.value.state)
    }

    @Test
    fun `초기 입력 텍스트는 빈 문자열이다`() = runTest {
        advanceUntilIdle()
        assertEquals("", viewModel.inputText.value)
    }

    // ── inputText 업데이트 테스트 ──

    @Test
    fun `updateInputText로 입력 텍스트를 변경할 수 있다`() = runTest {
        advanceUntilIdle()
        viewModel.updateInputText("안녕하세요")
        assertEquals("안녕하세요", viewModel.inputText.value)
    }

    @Test
    fun `updateInputText를 여러번 호출하면 마지막 값이 유지된다`() = runTest {
        advanceUntilIdle()
        viewModel.updateInputText("첫번째")
        viewModel.updateInputText("두번째")
        viewModel.updateInputText("세번째")
        assertEquals("세번째", viewModel.inputText.value)
    }

    // ── sendMessage 테스트 ──

    @Test
    fun `sendMessage 호출 시 사용자 메시지가 messages에 추가된다`() = runTest {
        advanceUntilIdle()
        viewModel.updateInputText("테스트 메시지")
        viewModel.sendMessage()
        advanceUntilIdle()

        val messages = viewModel.messages.value
        assertEquals(1, messages.size)
        assertEquals("테스트 메시지", messages[0].text)
        assertTrue(messages[0].isFromUser)
    }

    @Test
    fun `sendMessage 호출 시 btRepo의 sendChat이 호출된다`() = runTest {
        advanceUntilIdle()
        viewModel.updateInputText("전송할 텍스트")
        viewModel.sendMessage()
        advanceUntilIdle()

        assertEquals(1, mockRepo.sentChats.size)
        assertEquals("전송할 텍스트", mockRepo.sentChats[0])
    }

    @Test
    fun `sendMessage 호출 후 inputText가 초기화된다`() = runTest {
        advanceUntilIdle()
        viewModel.updateInputText("전송할 텍스트")
        viewModel.sendMessage()
        advanceUntilIdle()

        assertEquals("", viewModel.inputText.value)
    }

    @Test
    fun `inputText가 비어있으면 sendMessage 호출해도 메시지가 추가되지 않는다`() = runTest {
        advanceUntilIdle()
        viewModel.sendMessage()
        advanceUntilIdle()

        assertTrue(viewModel.messages.value.isEmpty())
        assertTrue(mockRepo.sentChats.isEmpty())
    }

    @Test
    fun `inputText가 공백만 있으면 sendMessage 호출해도 메시지가 추가되지 않는다`() = runTest {
        advanceUntilIdle()
        viewModel.updateInputText("   ")
        viewModel.sendMessage()
        advanceUntilIdle()

        assertTrue(viewModel.messages.value.isEmpty())
        assertTrue(mockRepo.sentChats.isEmpty())
    }

    // ── toggleMic 테스트 ──

    @Test
    fun `toggleMic 호출 시 현재 micEnabled의 반대값으로 sendMicControl이 호출된다`() = runTest {
        advanceUntilIdle()
        // 초기 micEnabled = false이므로 true로 호출되어야 함
        viewModel.toggleMic()
        advanceUntilIdle()

        assertEquals(1, mockRepo.sentMicControls.size)
        assertTrue(mockRepo.sentMicControls[0])
    }

    @Test
    fun `toggleMic 호출 시 micEnabled가 true이면 false로 sendMicControl이 호출된다`() = runTest {
        advanceUntilIdle()
        mockRepo.deviceStatus.value = DeviceStatus(micEnabled = true)
        advanceUntilIdle()

        viewModel.toggleMic()
        advanceUntilIdle()

        assertEquals(1, mockRepo.sentMicControls.size)
        assertFalse(mockRepo.sentMicControls[0])
    }

    // ── connect / disconnect 테스트 ──

    @Test
    fun `connect 호출 시 btRepo의 connect가 호출된다`() = runTest {
        advanceUntilIdle()
        viewModel.connect("AA:BB:CC:DD:EE:FF")
        advanceUntilIdle()

        assertEquals("AA:BB:CC:DD:EE:FF", mockRepo.connectAddress)
    }

    // ── connectionState 위임 테스트 ──

    @Test
    fun `btRepo의 connectionState 변경이 viewModel에 반영된다`() = runTest {
        advanceUntilIdle()
        mockRepo.connectionState.value = ConnectionState.CONNECTING
        advanceUntilIdle()

        assertEquals(ConnectionState.CONNECTING, viewModel.connectionState.value)
    }

    @Test
    fun `btRepo 연결 완료 시 connectionState가 CONNECTED로 변경된다`() = runTest {
        advanceUntilIdle()
        mockRepo.connectionState.value = ConnectionState.CONNECTED
        advanceUntilIdle()

        assertEquals(ConnectionState.CONNECTED, viewModel.connectionState.value)
    }

    // ── incomingMessages 수집 테스트 ──

    @Test
    fun `btRepo에서 수신된 메시지가 messages에 추가된다`() = runTest {
        advanceUntilIdle()
        val incoming = ChatMessage.fromConversationEntry(id = "msg_1", role = "assistant", source = "text", text = "안녕! 반가워!", emotion = "happy", timestamp = System.currentTimeMillis())
        mockRepo._incomingMessages.emit(incoming)
        advanceUntilIdle()

        val messages = viewModel.messages.value
        assertEquals(1, messages.size)
        assertEquals("안녕! 반가워!", messages[0].text)
        assertFalse(messages[0].isFromUser)
        assertEquals("happy", messages[0].emotion)
    }

    @Test
    fun `사용자 메시지와 수신 메시지가 순서대로 유지된다`() = runTest {
        advanceUntilIdle()
        viewModel.updateInputText("안녕?")
        viewModel.sendMessage()
        advanceUntilIdle()

        mockRepo._incomingMessages.emit(ChatMessage.fromConversationEntry(id = "msg_2", role = "assistant", source = "text", text = "안녕! 나는 AI야!", emotion = "happy", timestamp = System.currentTimeMillis()))
        advanceUntilIdle()

        val messages = viewModel.messages.value
        assertEquals(2, messages.size)
        assertTrue(messages[0].isFromUser)
        assertEquals("안녕?", messages[0].text)
        assertFalse(messages[1].isFromUser)
        assertEquals("안녕! 나는 AI야!", messages[1].text)
    }

    // ── deviceStatus 수집 테스트 ──

    @Test
    fun `btRepo의 deviceStatus 변경이 viewModel에 반영된다`() = runTest {
        advanceUntilIdle()
        val newStatus = DeviceStatus(
            state = DeviceState.LISTENING,
            micEnabled = true,
            btConnected = true
        )
        mockRepo.deviceStatus.value = newStatus
        advanceUntilIdle()

        assertEquals(DeviceState.LISTENING, viewModel.deviceStatus.value.state)
        assertTrue(viewModel.deviceStatus.value.micEnabled)
        assertTrue(viewModel.deviceStatus.value.btConnected)
    }

    // ── errors 수집 테스트 ──

    @Test
    fun `btRepo의 에러가 messages에 에러 메시지로 추가된다`() = runTest {
        advanceUntilIdle()
        mockRepo._errors.emit(BluetoothError("BT_001", "연결이 끊어졌습니다"))
        advanceUntilIdle()

        val messages = viewModel.messages.value
        assertEquals(1, messages.size)
        assertFalse(messages[0].isFromUser)
        assertTrue(messages[0].text.contains("연결이 끊어졌습니다"))
    }

    // ── pairedDevices / isBluetoothEnabled 테스트 ──

    @Test
    fun `loadPairedDevices populates pairedDevices`() = runTest {
        viewModel.loadPairedDevices()
        advanceUntilIdle()

        val devices = viewModel.pairedDevices.value
        assertEquals(1, devices.size)
        assertEquals("EmotionalChat", devices[0].name)
        assertEquals("AA:BB:CC:DD:EE:FF", devices[0].address)
    }

    @Test
    fun `setBluetoothEnabled updates isBluetoothEnabled`() {
        viewModel.setBluetoothEnabled(true)
        assertTrue(viewModel.isBluetoothEnabled.value)

        viewModel.setBluetoothEnabled(false)
        assertFalse(viewModel.isBluetoothEnabled.value)
    }

    // ── 복합 시나리오 테스트 ──

    @Test
    fun `여러 메시지를 연속으로 보내면 모두 순서대로 추가된다`() = runTest {
        advanceUntilIdle()

        viewModel.updateInputText("첫번째")
        viewModel.sendMessage()
        advanceUntilIdle()

        viewModel.updateInputText("두번째")
        viewModel.sendMessage()
        advanceUntilIdle()

        viewModel.updateInputText("세번째")
        viewModel.sendMessage()
        advanceUntilIdle()

        val messages = viewModel.messages.value
        assertEquals(3, messages.size)
        assertEquals("첫번째", messages[0].text)
        assertEquals("두번째", messages[1].text)
        assertEquals("세번째", messages[2].text)
    }

    // ── sendMessage 크기 검증 테스트 (Task 6-1) ──

    @Test
    fun `4000자까지의 메시지는 정상 전송된다`() = runTest {
        advanceUntilIdle()
        val messageOf4000Chars = "a".repeat(4000)
        viewModel.updateInputText(messageOf4000Chars)
        viewModel.sendMessage()
        advanceUntilIdle()

        val messages = viewModel.messages.value
        assertEquals(1, messages.size)
        assertEquals(messageOf4000Chars, messages[0].text)
        assertEquals(1, mockRepo.sentChats.size)
        assertEquals(messageOf4000Chars, mockRepo.sentChats[0])
    }

    @Test
    fun `4001자 이상의 메시지는 전송되지 않는다`() = runTest {
        advanceUntilIdle()
        val messageOf4001Chars = "a".repeat(4001)
        viewModel.updateInputText(messageOf4001Chars)
        viewModel.sendMessage()
        advanceUntilIdle()

        assertTrue(viewModel.messages.value.isEmpty())
        assertTrue(mockRepo.sentChats.isEmpty())
    }

    @Test
    fun `5000자 메시지는 전송되지 않는다`() = runTest {
        advanceUntilIdle()
        val messageOf5000Chars = "a".repeat(5000)
        viewModel.updateInputText(messageOf5000Chars)
        viewModel.sendMessage()
        advanceUntilIdle()

        assertTrue(viewModel.messages.value.isEmpty())
        assertTrue(mockRepo.sentChats.isEmpty())
    }

    @Test
    fun `한글 4000자 메시지는 정상 전송된다`() = runTest {
        advanceUntilIdle()
        val koreanMessage = "가".repeat(4000)
        viewModel.updateInputText(koreanMessage)
        viewModel.sendMessage()
        advanceUntilIdle()

        val messages = viewModel.messages.value
        assertEquals(1, messages.size)
        assertEquals(koreanMessage, messages[0].text)
        assertEquals(1, mockRepo.sentChats.size)
    }

    @Test
    fun `한글 4001자 메시지는 전송되지 않는다`() = runTest {
        advanceUntilIdle()
        val koreanMessage = "가".repeat(4001)
        viewModel.updateInputText(koreanMessage)
        viewModel.sendMessage()
        advanceUntilIdle()

        assertTrue(viewModel.messages.value.isEmpty())
        assertTrue(mockRepo.sentChats.isEmpty())
    }

    @Test
    fun `여러 메시지가 모두 크기 제한을 따른다`() = runTest {
        advanceUntilIdle()

        // 정상 메시지 (3000자)
        val validMessage1 = "a".repeat(3000)
        viewModel.updateInputText(validMessage1)
        viewModel.sendMessage()
        advanceUntilIdle()

        // 초과 메시지 (4500자)
        val invalidMessage = "b".repeat(4500)
        viewModel.updateInputText(invalidMessage)
        viewModel.sendMessage()
        advanceUntilIdle()

        // 정상 메시지 (4000자)
        val validMessage2 = "c".repeat(4000)
        viewModel.updateInputText(validMessage2)
        viewModel.sendMessage()
        advanceUntilIdle()

        // 결과: 정상 2개, 초과 0개
        val messages = viewModel.messages.value
        assertEquals(2, messages.size)
        assertEquals(3000, messages[0].text.length)
        assertEquals(4000, messages[1].text.length)
        assertEquals(2, mockRepo.sentChats.size)
    }

    // ── Discovery 스캔 테스트 ──

    @Test
    fun `startDeviceScan은 btRepo의 startDiscovery를 호출한다`() = runTest {
        advanceUntilIdle()
        viewModel.startDeviceScan()
        advanceUntilIdle()

        assertEquals(1, mockRepo.startDiscoveryCount)
    }

    @Test
    fun `stopDeviceScan은 btRepo의 stopDiscovery를 호출한다`() = runTest {
        advanceUntilIdle()
        viewModel.stopDeviceScan()
        advanceUntilIdle()

        assertEquals(1, mockRepo.stopDiscoveryCount)
    }

    @Test
    fun `startDeviceScan 호출 후 isDiscovering이 true로 변경된다`() = runTest {
        advanceUntilIdle()
        viewModel.startDeviceScan()
        advanceUntilIdle()

        assertTrue(viewModel.isDiscovering.value)
    }

    @Test
    fun `stopDeviceScan 호출 후 isDiscovering이 false로 변경된다`() = runTest {
        advanceUntilIdle()
        viewModel.startDeviceScan()
        advanceUntilIdle()
        assertTrue(viewModel.isDiscovering.value)

        viewModel.stopDeviceScan()
        advanceUntilIdle()

        assertFalse(viewModel.isDiscovering.value)
    }

    @Test
    fun `discoveredDevices 초기값은 빈 목록이다`() = runTest {
        advanceUntilIdle()
        assertTrue(viewModel.discoveredDevices.value.isEmpty())
    }

    @Test
    fun `발견된 기기가 discoveredDevices에 추가된다`() = runTest {
        advanceUntilIdle()
        mockRepo.simulateDiscoveredDevice(
            com.emotionalchat.bluetooth.BluetoothDeviceInfo(
                name = "Test Device",
                address = "AA:BB:CC:DD:EE:00"
            )
        )
        advanceUntilIdle()

        val devices = viewModel.discoveredDevices.value
        assertEquals(1, devices.size)
        assertEquals("Test Device", devices[0].name)
        assertEquals("AA:BB:CC:DD:EE:00", devices[0].address)
    }

    // ── pipelinePhase 테스트 (Task 10) ──

    @Test
    fun `pipelinePhase는 초기값이 null이다`() = runTest {
        advanceUntilIdle()
        assertEquals(null, viewModel.pipelinePhase.value)
    }

    @Test
    fun `pipelineStatus가 변경되면 pipelinePhase가 업데이트된다`() = runTest {
        advanceUntilIdle()
        mockRepo.simulatePipelineStatus("listening", "음성 수신 대기 중...")
        advanceUntilIdle()

        assertEquals("listening", viewModel.pipelinePhase.value)
    }

    @Test
    fun `pipelineStatus가 여러번 변경되면 마지막 phase가 반영된다`() = runTest {
        advanceUntilIdle()
        mockRepo.simulatePipelineStatus("listening", "음성 수신 대기 중...")
        advanceUntilIdle()
        assertEquals("listening", viewModel.pipelinePhase.value)

        mockRepo.simulatePipelineStatus("transcribing", "음성 변환 중...")
        advanceUntilIdle()
        assertEquals("transcribing", viewModel.pipelinePhase.value)

        mockRepo.simulatePipelineStatus("thinking", "응답 생성 중...")
        advanceUntilIdle()
        assertEquals("thinking", viewModel.pipelinePhase.value)
    }

    // ── loadMoreHistory / historyLoading / hasMoreHistory 테스트 (Task 10) ──

    @Test
    fun `historyLoading 초기값은 false이다`() = runTest {
        advanceUntilIdle()
        assertFalse(viewModel.historyLoading.value)
    }

    @Test
    fun `hasMoreHistory 초기값은 false이다`() = runTest {
        advanceUntilIdle()
        assertFalse(viewModel.hasMoreHistory.value)
    }

    @Test
    fun `loadMoreHistory를 호출하면 historyLoading이 true가 된다`() = runTest {
        advanceUntilIdle()
        // hasMoreHistory를 true로 설정해야 loadMoreHistory가 실행됨
        mockRepo.simulateConversationHistory(
            entries = emptyList(),
            total = 100,
            hasMore = true
        )
        advanceUntilIdle()
        assertTrue(viewModel.hasMoreHistory.value)

        viewModel.loadMoreHistory()
        // loadMoreHistory 내부에서 _historyLoading.value = true가 동기적으로 설정됨
        assertTrue(viewModel.historyLoading.value)

        advanceUntilIdle()
    }

    @Test
    fun `loadMoreHistory를 호출하면 sendConversationHistoryRequest가 호출된다`() = runTest {
        advanceUntilIdle()
        // hasMoreHistory를 true로 설정
        mockRepo.simulateConversationHistory(
            entries = emptyList(),
            total = 100,
            hasMore = true
        )
        advanceUntilIdle()

        viewModel.loadMoreHistory()
        advanceUntilIdle()

        assertEquals(1, mockRepo.sentHistoryRequests.size)
        assertEquals(null, mockRepo.sentHistoryRequests[0].first) // beforeId: 메시지가 없으므로 null
        assertEquals(50, mockRepo.sentHistoryRequests[0].second) // limit 기본값 50
    }

    @Test
    fun `hasMoreHistory가 false이면 loadMoreHistory가 무시된다`() = runTest {
        advanceUntilIdle()
        // 초기 hasMoreHistory = false
        assertFalse(viewModel.hasMoreHistory.value)

        viewModel.loadMoreHistory()
        advanceUntilIdle()

        // sendConversationHistoryRequest가 호출되지 않아야 함
        assertTrue(mockRepo.sentHistoryRequests.isEmpty())
        assertFalse(viewModel.historyLoading.value)
    }

    @Test
    fun `이미 historyLoading 중이면 loadMoreHistory가 무시된다`() = runTest {
        advanceUntilIdle()
        // hasMoreHistory를 true로 설정
        mockRepo.simulateConversationHistory(
            entries = emptyList(),
            total = 100,
            hasMore = true
        )
        advanceUntilIdle()

        // 첫 번째 호출: historyLoading = true가 됨
        viewModel.loadMoreHistory()
        assertTrue(viewModel.historyLoading.value)

        // 두 번째 호출: historyLoading이 true이므로 무시됨
        viewModel.loadMoreHistory()
        advanceUntilIdle()

        // sendConversationHistoryRequest는 1번만 호출됨
        assertEquals(1, mockRepo.sentHistoryRequests.size)
    }

    @Test
    fun `conversationHistory 수신 시 historyLoading이 false로 복구되고 hasMoreHistory가 업데이트된다`() = runTest {
        advanceUntilIdle()
        // hasMoreHistory를 true로 설정
        mockRepo.simulateConversationHistory(
            entries = emptyList(),
            total = 100,
            hasMore = true
        )
        advanceUntilIdle()
        assertTrue(viewModel.hasMoreHistory.value)
        assertFalse(viewModel.historyLoading.value) // history 수신으로 false 복구

        // loadMoreHistory 호출
        viewModel.loadMoreHistory()
        assertTrue(viewModel.historyLoading.value)
        advanceUntilIdle()

        // 서버 응답 시뮬레이션: hasMore = false
        mockRepo.simulateConversationHistory(
            entries = listOf(
                com.emotionalchat.data.model.ConversationEntryData(
                    id = "msg_old_1",
                    role = "assistant",
                    source = "text",
                    text = "이전 대화 메시지",
                    emotion = "neutral",
                    timestamp = 1000L
                )
            ),
            total = 1,
            hasMore = false
        )
        advanceUntilIdle()

        // historyLoading이 false로 복구됨
        assertFalse(viewModel.historyLoading.value)
        // hasMoreHistory가 false로 업데이트됨
        assertFalse(viewModel.hasMoreHistory.value)
    }
}
