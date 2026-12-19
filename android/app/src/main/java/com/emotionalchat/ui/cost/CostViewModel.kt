package com.emotionalchat.ui.cost

import android.util.Log
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.emotionalchat.data.model.CostHistoryPage
import com.emotionalchat.data.model.CostSummary
import com.emotionalchat.data.repository.CostRepository
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/**
 * 비용 통계 화면 ViewModel.
 *
 * CostRepository를 통해 비용 통계/기록/초기화 ACK 데이터를 구독하고
 * 화면에 노출할 단일 UiState로 결합한다.
 *
 * UiState 필드:
 *   - summary        : 누적 통계 (today/month/total + daily30d + byServiceModel)
 *   - historyPage    : 페이지네이션된 기록 목록
 *   - currentPage    : 현재 보여주는 페이지 (1-base, 사용자가 요청한 페이지)
 *   - pageSize       : 페이지당 레코드 수 (기본 50)
 *   - isLoading      : 요청 진행 중 여부
 *   - error          : 마지막 에러 메시지 (성공 시 null)
 *   - clearMessage   : 초기화 ACK 결과를 한 번 보여주기 위한 일회성 메시지
 *                      (UI에서 표시 후 acknowledgeClearMessage()로 비울 것)
 */
class CostViewModel(
    private val repo: CostRepository
) : ViewModel() {

    companion object {
        private const val TAG = "CostViewModel"
        const val DEFAULT_PAGE_SIZE = 50
    }

    /**
     * 비용 통계 화면의 UI 상태.
     */
    data class UiState(
        val summary: CostSummary? = null,
        val historyPage: CostHistoryPage? = null,
        val currentPage: Int = 1,
        val pageSize: Int = DEFAULT_PAGE_SIZE,
        val isLoading: Boolean = false,
        val error: String? = null,
        val clearMessage: String? = null
    )

    private val _uiState = MutableStateFlow(UiState())
    val uiState: StateFlow<UiState> = _uiState.asStateFlow()

    init {
        viewModelScope.launch {
            repo.summary.collect { s ->
                Log.d(TAG, "summary 수신 → uiState 업데이트: hasSummary=${s != null}")
                _uiState.update { it.copy(summary = s) }
            }
        }
        viewModelScope.launch {
            repo.historyPage.collect { p ->
                Log.d(TAG, "historyPage 수신 → uiState 업데이트: page=${p?.page}/${p?.totalPages}")
                _uiState.update {
                    if (p == null) {
                        it.copy(historyPage = null, isLoading = false)
                    } else {
                        it.copy(
                            historyPage = p,
                            currentPage = p.page,
                            isLoading = false
                        )
                    }
                }
            }
        }
        viewModelScope.launch {
            repo.clearAck.collect { ack ->
                Log.i(TAG, "clearAck 수신: success=${ack.success}, deleted=${ack.deletedCount}")
                _uiState.update {
                    if (ack.success) {
                        it.copy(
                            clearMessage = "비용 기록 ${ack.deletedCount}건이 삭제되었습니다.",
                            error = null,
                            isLoading = false
                        )
                    } else {
                        it.copy(
                            error = "비용 기록 초기화에 실패했습니다.",
                            isLoading = false
                        )
                    }
                }
                // 초기화 후 통계와 기록을 다시 로드하여 화면 갱신
                if (ack.success) {
                    refresh()
                }
            }
        }
    }

    /**
     * 화면 진입 시 호출. 통계와 첫 페이지 기록을 동시에 요청한다.
     */
    fun loadInitial() {
        Log.i(TAG, "loadInitial 호출")
        _uiState.update { it.copy(isLoading = true, error = null) }
        viewModelScope.launch {
            val summaryResult = repo.requestSummary()
            val historyResult = repo.requestHistory(page = 1, pageSize = _uiState.value.pageSize)
            val firstFailure = listOf(summaryResult, historyResult).firstOrNull { it.isFailure }
            if (firstFailure != null) {
                val msg = firstFailure.exceptionOrNull()?.message ?: "요청 실패"
                Log.e(TAG, "loadInitial 실패: $msg")
                _uiState.update { it.copy(isLoading = false, error = msg) }
            }
        }
    }

    /**
     * 새로고침. loadInitial과 동일한 동작.
     */
    fun refresh() {
        Log.i(TAG, "refresh 호출")
        loadInitial()
    }

    /**
     * 특정 페이지로 이동.
     *
     * @param page 1-base 페이지 번호. 1 미만이면 무시.
     */
    fun goToPage(page: Int) {
        if (page < 1) {
            Log.w(TAG, "goToPage 무시: page=$page (1 미만)")
            return
        }
        Log.i(TAG, "goToPage($page) 호출")
        _uiState.update { it.copy(isLoading = true, error = null, currentPage = page) }
        viewModelScope.launch {
            val result = repo.requestHistory(page = page, pageSize = _uiState.value.pageSize)
            if (result.isFailure) {
                val msg = result.exceptionOrNull()?.message ?: "페이지 요청 실패"
                Log.e(TAG, "goToPage($page) 실패: $msg")
                _uiState.update { it.copy(isLoading = false, error = msg) }
            }
        }
    }

    /**
     * 비용 기록 전체 초기화 요청.
     * 결과는 clearAck collector에서 처리되어 uiState.clearMessage 또는 error로 반영된다.
     */
    fun clearAll() {
        Log.i(TAG, "clearAll 호출")
        _uiState.update { it.copy(isLoading = true, error = null) }
        viewModelScope.launch {
            val result = repo.requestClear()
            if (result.isFailure) {
                val msg = result.exceptionOrNull()?.message ?: "초기화 요청 실패"
                Log.e(TAG, "clearAll 실패: $msg")
                _uiState.update { it.copy(isLoading = false, error = msg) }
            }
        }
    }

    /**
     * UI에서 clearMessage를 한 번 표시한 뒤 호출하여 상태를 비운다.
     */
    fun acknowledgeClearMessage() {
        _uiState.update { it.copy(clearMessage = null) }
    }

    /**
     * UI에서 error를 한 번 표시한 뒤 호출하여 상태를 비운다.
     */
    fun acknowledgeError() {
        _uiState.update { it.copy(error = null) }
    }
}
