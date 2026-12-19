package com.emotionalchat.viewmodel

import com.emotionalchat.bluetooth.MockBluetoothRepository
import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.MemoryEntry
import com.emotionalchat.data.model.UserProfile
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.junit.runners.JUnit4

@OptIn(ExperimentalCoroutinesApi::class)
@RunWith(JUnit4::class)
class MemoryViewModelTest {

    private val testDispatcher = StandardTestDispatcher()
    private lateinit var mockBtRepo: MockBluetoothRepository
    private lateinit var viewModel: MemoryViewModel

    @Before
    fun setUp() {
        Dispatchers.setMain(testDispatcher)
        mockBtRepo = MockBluetoothRepository()
        viewModel = MemoryViewModel(mockBtRepo)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    // ── Initial State (3) ───────────────────────────────────────────

    @Test
    fun initialState_memoriesEmpty() = runTest {
        val memories = viewModel.memories.first()
        assertTrue(memories.isEmpty())
    }

    @Test
    fun initialState_statsNull() = runTest {
        val stats = viewModel.stats.first()
        assertNull(stats)
    }

    @Test
    fun initialState_profileNull() = runTest {
        val profile = viewModel.profile.first()
        assertNull(profile)
    }

    // ── Memory List (3) ─────────────────────────────────────────────

    @Test
    fun requestMemoryList_sendsRequest() = runTest {
        advanceUntilIdle()

        viewModel.requestMemoryList()
        advanceUntilIdle()

        assertEquals(1, mockBtRepo.memoryListRequestCount)
    }

    @Test
    fun memoryListResult_updatesMemories() = runTest {
        advanceUntilIdle()

        val entries = listOf(
            MemoryEntry(
                id = 1,
                category = "personal",
                content = "사용자 이름은 홍길동",
                importance = 0.9,
                createdAt = "2025-01-01T00:00:00Z",
                lastAccessed = null,
                accessCount = 3
            ),
            MemoryEntry(
                id = 2,
                category = "preference",
                content = "좋아하는 색은 파란색",
                importance = 0.5,
                createdAt = "2025-01-02T00:00:00Z",
                lastAccessed = "2025-01-03T00:00:00Z",
                accessCount = 1
            )
        )
        mockBtRepo._memoryListResult.emit(
            IncomingMessage.MemoryListResult(memories = entries, total = 2, hasMore = false)
        )
        advanceUntilIdle()

        val result = viewModel.memories.first()
        assertEquals(2, result.size)
        assertEquals("사용자 이름은 홍길동", result[0].content)
        assertEquals("좋아하는 색은 파란색", result[1].content)
    }

    @Test
    fun selectCategory_updatesAndReloads() = runTest {
        advanceUntilIdle()

        viewModel.selectCategory("personal")
        advanceUntilIdle()

        assertEquals("personal", viewModel.selectedCategory.first())
        assertEquals(1, mockBtRepo.memoryListRequestCount)
    }

    // ── Memory Delete (3) ───────────────────────────────────────────

    @Test
    fun deleteMemory_sendsRequest() = runTest {
        advanceUntilIdle()

        viewModel.deleteMemory(42)
        advanceUntilIdle()

        assertTrue(mockBtRepo.sentMemoryDeleteRequests.contains(42))
    }

    @Test
    fun memoryDeleteAck_success_removesFromList() = runTest {
        advanceUntilIdle()

        // 먼저 메모리 목록 설정
        val entries = listOf(
            MemoryEntry(1, "personal", "기억1", 0.8, "2025-01-01T00:00:00Z", null, 0),
            MemoryEntry(2, "preference", "기억2", 0.5, "2025-01-02T00:00:00Z", null, 0)
        )
        mockBtRepo._memoryListResult.emit(
            IncomingMessage.MemoryListResult(memories = entries, total = 2, hasMore = false)
        )
        advanceUntilIdle()
        assertEquals(2, viewModel.memories.first().size)

        // 삭제 성공 ACK 수신
        mockBtRepo._memoryDeleteAck.emit(
            IncomingMessage.MemoryDeleteAck(memoryId = 1, success = true, message = "삭제 완료")
        )
        advanceUntilIdle()

        val remaining = viewModel.memories.first()
        assertEquals(1, remaining.size)
        assertEquals(2, remaining[0].id)
    }

    @Test
    fun memoryDeleteAck_failure_showsToast() = runTest {
        advanceUntilIdle()

        val toastMessages = mutableListOf<String>()
        val collectJob = launch {
            viewModel.toastMessage.collect { toastMessages.add(it) }
        }

        mockBtRepo._memoryDeleteAck.emit(
            IncomingMessage.MemoryDeleteAck(memoryId = 99, success = false, message = "삭제 실패: 존재하지 않는 기억")
        )
        advanceUntilIdle()

        assertTrue(toastMessages.isNotEmpty())
        assertEquals("삭제 실패: 존재하지 않는 기억", toastMessages.last())

        collectJob.cancel()
    }

    // ── Clear All (2) ───────────────────────────────────────────────

    @Test
    fun clearAllMemories_sendsRequest() = runTest {
        advanceUntilIdle()

        viewModel.clearAllMemories()
        advanceUntilIdle()

        assertEquals(1, mockBtRepo.memoryClearRequestCount)
    }

    @Test
    fun memoryClearAck_success_clearsListAndRefreshesStats() = runTest {
        advanceUntilIdle()

        // 먼저 메모리 목록 설정
        val entries = listOf(
            MemoryEntry(1, "personal", "기억1", 0.8, "2025-01-01T00:00:00Z", null, 0)
        )
        mockBtRepo._memoryListResult.emit(
            IncomingMessage.MemoryListResult(memories = entries, total = 1, hasMore = false)
        )
        advanceUntilIdle()
        assertEquals(1, viewModel.memories.first().size)

        // 전체 삭제 성공 ACK 수신
        val statsCountBefore = mockBtRepo.memoryStatsRequestCount
        mockBtRepo._memoryClearAck.emit(
            IncomingMessage.MemoryClearAck(success = true, deletedCount = 5)
        )
        advanceUntilIdle()

        assertTrue(viewModel.memories.first().isEmpty())
        // 통계 갱신 요청 확인
        assertTrue(mockBtRepo.memoryStatsRequestCount > statsCountBefore)
    }

    // ── Conversation Clear (2) ──────────────────────────────────────

    @Test
    fun clearConversations_sendsRequest() = runTest {
        advanceUntilIdle()

        viewModel.clearConversations()
        advanceUntilIdle()

        assertEquals(1, mockBtRepo.conversationClearRequestCount)
    }

    @Test
    fun conversationClearAck_showsToast() = runTest {
        advanceUntilIdle()

        val toastMessages = mutableListOf<String>()
        val collectJob = launch {
            viewModel.toastMessage.collect { toastMessages.add(it) }
        }

        mockBtRepo._conversationClearAck.emit(
            IncomingMessage.ConversationClearAck(success = true, deletedCount = 10)
        )
        advanceUntilIdle()

        assertTrue(toastMessages.isNotEmpty())
        assertEquals("10개 대화 삭제 완료", toastMessages.last())

        collectJob.cancel()
    }

    // ── Stats (1) ───────────────────────────────────────────────────

    @Test
    fun requestStats_receivesResult() = runTest {
        advanceUntilIdle()

        viewModel.requestStats()
        advanceUntilIdle()

        assertEquals(1, mockBtRepo.memoryStatsRequestCount)

        // 통계 결과 수신 시뮬레이션
        val statsResult = IncomingMessage.MemoryStatsResult(
            total = 25,
            byCategory = mapOf("personal" to 10, "preference" to 15),
            avgImportance = 0.72
        )
        mockBtRepo._memoryStatsResult.emit(statsResult)
        advanceUntilIdle()

        val stats = viewModel.stats.first()
        assertEquals(25, stats!!.total)
        assertEquals(0.72, stats.avgImportance, 0.001)
        assertEquals(10, stats.byCategory["personal"])
        assertEquals(15, stats.byCategory["preference"])
    }

    // ── Profile (3) ─────────────────────────────────────────────────

    @Test
    fun requestProfile_receivesResult() = runTest {
        advanceUntilIdle()

        viewModel.requestProfile()
        advanceUntilIdle()

        assertEquals(1, mockBtRepo.profileRequestCount)

        // 프로필 결과 수신 시뮬레이션
        val profile = UserProfile(
            nickname = "홍길동",
            identityFacts = listOf("25세 남성", "서울 거주"),
            preferenceFacts = listOf("파란색 좋아함"),
            preferences = mapOf("language" to "ko"),
            lastInteraction = "2025-01-15T12:00:00Z"
        )
        mockBtRepo._profileResult.emit(IncomingMessage.ProfileResult(profile = profile))
        advanceUntilIdle()

        val result = viewModel.profile.first()
        assertEquals("홍길동", result!!.nickname)
        assertEquals(2, result.identityFacts.size)
        assertEquals("25세 남성", result.identityFacts[0])
        assertEquals(1, result.preferenceFacts.size)
    }

    @Test
    fun deleteProfileFact_sendsRequest() = runTest {
        advanceUntilIdle()

        viewModel.deleteProfileFact("25세 남성", "identity")
        advanceUntilIdle()

        assertTrue(mockBtRepo.sentProfileFactDeleteRequests.contains("25세 남성" to "identity"))
    }

    @Test
    fun profileFactDeleteAck_success_refreshesProfile() = runTest {
        advanceUntilIdle()

        val profileCountBefore = mockBtRepo.profileRequestCount

        mockBtRepo._profileFactDeleteAck.emit(
            IncomingMessage.ProfileFactDeleteAck(
                fact = "25세 남성",
                success = true,
                message = "삭제 완료"
            )
        )
        advanceUntilIdle()

        // 성공 시 프로필 새로고침 요청 확인
        assertTrue(mockBtRepo.profileRequestCount > profileCountBefore)
    }
}
