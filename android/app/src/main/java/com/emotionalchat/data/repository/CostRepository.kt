package com.emotionalchat.data.repository

import android.util.Log
import com.emotionalchat.bluetooth.IBluetoothRepository
import com.emotionalchat.data.model.CostClearAck
import com.emotionalchat.data.model.CostHistoryPage
import com.emotionalchat.data.model.CostSummary
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/**
 * 비용 추적 데이터 리포지토리.
 *
 * IBluetoothRepository로부터 비용 관련 응답 Flow(costSummary, costHistoryPage, costClearAck)를
 * 구독하여 자체 StateFlow/SharedFlow로 노출하고, 송신은 IBluetoothRepository에 위임한다.
 *
 * 동작 모델:
 *   - summary       : StateFlow<CostSummary?>     — 마지막으로 수신한 통계 (없으면 null)
 *   - historyPage   : StateFlow<CostHistoryPage?> — 마지막으로 수신한 페이지 (없으면 null)
 *   - clearAck      : SharedFlow<CostClearAck>    — 일회성 ACK 이벤트 (replay=0)
 *
 * 컬렉션 시작은 init 블록에서 즉시 수행되며, scope는 호출자(보통 ViewModel) 또는
 * 별도 Application/Service 스코프를 사용해야 한다. ViewModel에서 직접 collect하는
 * 패턴을 피하고 Repository 단에서 한 번만 collect하도록 한다.
 */
class CostRepository(
    private val btRepo: IBluetoothRepository,
    scope: CoroutineScope
) {
    companion object {
        private const val TAG = "CostRepository"
    }

    private val _summary = MutableStateFlow<CostSummary?>(null)
    /** 마지막으로 수신한 비용 통계. 없으면 null. */
    val summary: StateFlow<CostSummary?> = _summary.asStateFlow()

    private val _historyPage = MutableStateFlow<CostHistoryPage?>(null)
    /** 마지막으로 수신한 비용 기록 페이지. 없으면 null. */
    val historyPage: StateFlow<CostHistoryPage?> = _historyPage.asStateFlow()

    private val _clearAck = MutableSharedFlow<CostClearAck>()
    /** 비용 기록 초기화 ACK 이벤트 스트림. replay=0이므로 수집자가 없으면 유실됨. */
    val clearAck: SharedFlow<CostClearAck> = _clearAck.asSharedFlow()

    init {
        Log.d(TAG, "CostRepository init — btRepo Flow 구독 시작")

        scope.launch {
            btRepo.costSummary.collect { s ->
                Log.d(TAG, "costSummary 수신: today=${s.todayUsd}, month=${s.monthUsd}, total=${s.totalUsd}")
                _summary.value = s
            }
        }
        scope.launch {
            btRepo.costHistoryPage.collect { p ->
                Log.d(TAG, "costHistoryPage 수신: page=${p.page}/${p.totalPages}, records=${p.records.size}")
                _historyPage.value = p
            }
        }
        scope.launch {
            btRepo.costClearAck.collect { a ->
                Log.d(TAG, "costClearAck 수신: success=${a.success}, deleted=${a.deletedCount}")
                _clearAck.emit(a)
            }
        }
    }

    // ── 송신 메서드 ────────────────────────────────────────────

    /**
     * 비용 통계 요청 전송.
     * 응답은 summary StateFlow를 통해 비동기로 수신된다.
     */
    suspend fun requestSummary(): Result<Unit> {
        Log.i(TAG, "비용 통계 요청 전송")
        return btRepo.sendCostSummaryRequest()
    }

    /**
     * 비용 기록 페이지 요청 전송.
     * 응답은 historyPage StateFlow를 통해 비동기로 수신된다.
     *
     * @param page 1-base 페이지 번호 (1 이상)
     * @param pageSize 페이지당 레코드 수 (기본 50)
     */
    suspend fun requestHistory(page: Int, pageSize: Int = 50): Result<Unit> {
        require(page >= 1) { "page는 1 이상이어야 합니다: $page" }
        require(pageSize >= 1) { "pageSize는 1 이상이어야 합니다: $pageSize" }
        Log.i(TAG, "비용 기록 페이지 요청: page=$page, pageSize=$pageSize")
        return btRepo.sendCostHistoryRequest(page = page, pageSize = pageSize)
    }

    /**
     * 비용 기록 전체 초기화 요청 전송.
     * 결과는 clearAck SharedFlow를 통해 비동기로 수신된다.
     */
    suspend fun requestClear(): Result<Unit> {
        Log.i(TAG, "비용 기록 초기화 요청 전송")
        return btRepo.sendCostClearRequest()
    }
}
