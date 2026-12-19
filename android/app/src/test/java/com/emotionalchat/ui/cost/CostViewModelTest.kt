package com.emotionalchat.ui.cost

import com.emotionalchat.bluetooth.MockBluetoothRepository
import com.emotionalchat.data.model.CostClearAck
import com.emotionalchat.data.model.CostHistoryPage
import com.emotionalchat.data.model.CostRecord
import com.emotionalchat.data.model.CostServiceTotal
import com.emotionalchat.data.model.CostSummary
import com.emotionalchat.data.model.DailyCost
import com.emotionalchat.data.repository.CostRepository
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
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

/**
 * CostViewModel 단위 테스트.
 *
 * MockBluetoothRepository를 통해 IBluetoothRepository를 시뮬레이션하고,
 * 실제 CostRepository 인스턴스를 거쳐 ViewModel을 검증한다.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class CostViewModelTest {

    private lateinit var mockBt: MockBluetoothRepository
    private lateinit var repo: CostRepository
    private lateinit var viewModel: CostViewModel
    private val testDispatcher = StandardTestDispatcher()
    private lateinit var repoScope: CoroutineScope

    private fun sampleSummary(today: Double = 1.23): CostSummary = CostSummary(
        todayUsd = today,
        monthUsd = 12.34,
        totalUsd = 100.0,
        daily30d = listOf(DailyCost(date = "2026-04-26", costUsd = today)),
        byServiceModel = listOf(
            CostServiceTotal(service = "llm", models = emptyList(), subtotalUsd = 50.0)
        )
    )

    private fun samplePage(page: Int, totalPages: Int = 3): CostHistoryPage = CostHistoryPage(
        page = page,
        pageSize = 50,
        totalCount = 150,
        totalPages = totalPages,
        records = listOf(
            CostRecord(
                id = page * 100L,
                timestamp = "2026-04-26T10:00:00Z",
                service = "llm",
                model = "gpt-4o",
                inputTokens = 100,
                outputTokens = 50,
                durationSec = null,
                costUsd = 0.001,
                costUnknown = false
            )
        )
    )

    @Before
    fun setUp() {
        Dispatchers.setMain(testDispatcher)
        mockBt = MockBluetoothRepository()
        repoScope = TestScope(testDispatcher)
        repo = CostRepository(btRepo = mockBt, scope = repoScope)
        viewModel = CostViewModel(repo)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    // ── 초기 상태 ──

    @Test
    fun `초기 UiState는 모두 기본값이다`() = runTest {
        advanceUntilIdle()
        val state = viewModel.uiState.value
        assertNull(state.summary)
        assertNull(state.historyPage)
        assertEquals(1, state.currentPage)
        assertEquals(50, state.pageSize)
        assertFalse(state.isLoading)
        assertNull(state.error)
        assertNull(state.clearMessage)
    }

    // ── loadInitial: 송신 검증 ──

    @Test
    fun `loadInitial 호출 시 sendCostSummaryRequest와 sendCostHistoryRequest 모두 호출된다`() = runTest {
        viewModel.loadInitial()
        advanceUntilIdle()

        assertEquals(1, mockBt.costSummaryRequestCount)
        assertEquals(1, mockBt.sentCostHistoryRequests.size)
        assertEquals(1, mockBt.sentCostHistoryRequests[0].first)   // page
        assertEquals(50, mockBt.sentCostHistoryRequests[0].second) // pageSize
    }

    @Test
    fun `loadInitial 호출 직후 isLoading이 true이다`() = runTest {
        viewModel.loadInitial()
        // advanceUntilIdle 호출 전: 동기적으로 _uiState.update가 호출되어 isLoading=true가 즉시 반영
        assertTrue(viewModel.uiState.value.isLoading)
    }

    // ── summary StateFlow 반영 ──

    @Test
    fun `summary 수신 시 uiState_summary가 업데이트된다`() = runTest {
        advanceUntilIdle()
        val s = sampleSummary(today = 5.5)
        mockBt.simulateCostSummary(s)
        advanceUntilIdle()

        assertNotNull(viewModel.uiState.value.summary)
        assertEquals(5.5, viewModel.uiState.value.summary!!.todayUsd, 0.0001)
        assertEquals(12.34, viewModel.uiState.value.summary!!.monthUsd, 0.0001)
    }

    // ── historyPage StateFlow 반영 ──

    @Test
    fun `historyPage 수신 시 uiState_historyPage와 currentPage가 업데이트된다`() = runTest {
        advanceUntilIdle()
        mockBt.simulateCostHistoryPage(samplePage(page = 2))
        advanceUntilIdle()

        val state = viewModel.uiState.value
        assertNotNull(state.historyPage)
        assertEquals(2, state.historyPage!!.page)
        assertEquals(2, state.currentPage)
        assertFalse(state.isLoading)
    }

    // ── 페이지네이션 ──

    @Test
    fun `goToPage_2_호출 시 sendCostHistoryRequest가 page=2로 호출된다`() = runTest {
        advanceUntilIdle()
        viewModel.goToPage(2)
        advanceUntilIdle()

        assertEquals(1, mockBt.sentCostHistoryRequests.size)
        assertEquals(2, mockBt.sentCostHistoryRequests[0].first)
        assertEquals(50, mockBt.sentCostHistoryRequests[0].second)
        // 응답 도착 전에도 현재 요청한 페이지로 즉시 반영됨
        assertEquals(2, viewModel.uiState.value.currentPage)
    }

    @Test
    fun `goToPage_0_호출 시 무시되어 요청이 발생하지 않는다`() = runTest {
        advanceUntilIdle()
        viewModel.goToPage(0)
        advanceUntilIdle()

        assertTrue(mockBt.sentCostHistoryRequests.isEmpty())
    }

    @Test
    fun `goToPage_음수_호출 시 무시되어 요청이 발생하지 않는다`() = runTest {
        advanceUntilIdle()
        viewModel.goToPage(-3)
        advanceUntilIdle()

        assertTrue(mockBt.sentCostHistoryRequests.isEmpty())
    }

    // ── clearAll → 성공 ACK 흐름 ──

    @Test
    fun `clearAll 호출 시 sendCostClearRequest가 호출된다`() = runTest {
        viewModel.clearAll()
        advanceUntilIdle()

        assertEquals(1, mockBt.costClearRequestCount)
    }

    @Test
    fun `clearAck success=true 수신 시 clearMessage가 설정되고 자동으로 refresh가 발생한다`() = runTest {
        viewModel.clearAll()
        advanceUntilIdle()

        // 송신 카운트 초기 상태 확인
        val summaryBefore = mockBt.costSummaryRequestCount
        val historyBefore = mockBt.sentCostHistoryRequests.size

        mockBt.simulateCostClearAck(CostClearAck(success = true, deletedCount = 7))
        advanceUntilIdle()

        val state = viewModel.uiState.value
        assertNotNull(state.clearMessage)
        assertTrue(state.clearMessage!!.contains("7"))
        assertNull(state.error)
        // ack 성공 직후 자동 refresh()가 트리거되므로 isLoading은 다시 true가 됨.

        // 자동 refresh로 인해 summary/history 송신이 한 번씩 추가 발생
        assertEquals(summaryBefore + 1, mockBt.costSummaryRequestCount)
        assertEquals(historyBefore + 1, mockBt.sentCostHistoryRequests.size)
    }

    @Test
    fun `clearAck success=false 수신 시 error 메시지가 설정된다`() = runTest {
        viewModel.clearAll()
        advanceUntilIdle()

        mockBt.simulateCostClearAck(CostClearAck(success = false, deletedCount = 0))
        advanceUntilIdle()

        val state = viewModel.uiState.value
        assertNotNull(state.error)
        assertNull(state.clearMessage)
        assertFalse(state.isLoading)
    }

    // ── ack 메시지 비우기 ──

    @Test
    fun `acknowledgeClearMessage는 clearMessage를 null로 비운다`() = runTest {
        viewModel.clearAll()
        advanceUntilIdle()
        mockBt.simulateCostClearAck(CostClearAck(success = true, deletedCount = 1))
        advanceUntilIdle()
        assertNotNull(viewModel.uiState.value.clearMessage)

        viewModel.acknowledgeClearMessage()
        assertNull(viewModel.uiState.value.clearMessage)
    }

    @Test
    fun `acknowledgeError는 error를 null로 비운다`() = runTest {
        viewModel.clearAll()
        advanceUntilIdle()
        mockBt.simulateCostClearAck(CostClearAck(success = false, deletedCount = 0))
        advanceUntilIdle()
        assertNotNull(viewModel.uiState.value.error)

        viewModel.acknowledgeError()
        assertNull(viewModel.uiState.value.error)
    }

    // ── 통합 흐름: loadInitial → summary/history 모두 수신 ──

    @Test
    fun `loadInitial 후 summary와 historyPage 모두 수신 시 uiState가 일관되게 갱신된다`() = runTest {
        viewModel.loadInitial()
        advanceUntilIdle()

        mockBt.simulateCostSummary(sampleSummary(today = 0.7))
        mockBt.simulateCostHistoryPage(samplePage(page = 1))
        advanceUntilIdle()

        val state = viewModel.uiState.value
        assertNotNull(state.summary)
        assertEquals(0.7, state.summary!!.todayUsd, 0.0001)
        assertNotNull(state.historyPage)
        assertEquals(1, state.historyPage!!.page)
        assertEquals(1, state.currentPage)
        assertFalse(state.isLoading)
        assertNull(state.error)
    }

    // ── refresh는 loadInitial과 동일한 효과 ──

    @Test
    fun `refresh는 sendCostSummaryRequest와 sendCostHistoryRequest를 다시 호출한다`() = runTest {
        viewModel.loadInitial()
        advanceUntilIdle()
        val sumBefore = mockBt.costSummaryRequestCount
        val histBefore = mockBt.sentCostHistoryRequests.size

        viewModel.refresh()
        advanceUntilIdle()

        assertEquals(sumBefore + 1, mockBt.costSummaryRequestCount)
        assertEquals(histBefore + 1, mockBt.sentCostHistoryRequests.size)
    }
}
