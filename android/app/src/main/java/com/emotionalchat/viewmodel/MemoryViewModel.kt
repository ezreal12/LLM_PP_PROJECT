package com.emotionalchat.viewmodel

import android.util.Log
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.emotionalchat.bluetooth.IBluetoothRepository
import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.MemoryEntry
import com.emotionalchat.data.model.UserProfile
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/**
 * 기억 관리 화면의 UI 상태를 관리하는 ViewModel.
 * IBluetoothRepository를 통해 RPi와 통신하며,
 * 기억 목록/삭제/통계, 대화 삭제, 프로필 조회/삭제 기능을 제공한다.
 *
 * SettingsViewModel의 Wi-Fi 관리 패턴을 따른다:
 *  - init 블록에서 SharedFlow 수집
 *  - viewModelScope.launch로 액션 전송
 */
class MemoryViewModel(private val btRepo: IBluetoothRepository) : ViewModel() {

    companion object {
        private const val TAG = "MemoryVM"
    }

    // ──────────────────────────────────────────────────────────────
    // States
    // ──────────────────────────────────────────────────────────────

    private val _memories = MutableStateFlow<List<MemoryEntry>>(emptyList())
    /** 현재 기억 목록. 카테고리 필터 적용 시 해당 카테고리만 포함. */
    val memories: StateFlow<List<MemoryEntry>> = _memories.asStateFlow()

    private val _stats = MutableStateFlow<IncomingMessage.MemoryStatsResult?>(null)
    /** 기억 통계 정보. null이면 아직 조회 전. */
    val stats: StateFlow<IncomingMessage.MemoryStatsResult?> = _stats.asStateFlow()

    private val _profile = MutableStateFlow<UserProfile?>(null)
    /** 사용자 프로필 정보. null이면 아직 조회 전. */
    val profile: StateFlow<UserProfile?> = _profile.asStateFlow()

    private val _isLoading = MutableStateFlow(false)
    /** 기억 목록 로딩 중 여부. */
    val isLoading: StateFlow<Boolean> = _isLoading.asStateFlow()

    private val _selectedCategory = MutableStateFlow<String?>(null)
    /** 현재 선택된 카테고리 필터. null이면 전체 표시. */
    val selectedCategory: StateFlow<String?> = _selectedCategory.asStateFlow()

    private val _toastMessage = MutableSharedFlow<String>()
    /** 일회성 Toast/Snackbar 메시지 스트림. */
    val toastMessage: SharedFlow<String> = _toastMessage.asSharedFlow()

    // ──────────────────────────────────────────────────────────────
    // init: Flow 수집기 등록
    // ──────────────────────────────────────────────────────────────

    init {
        Log.i(TAG, "MemoryViewModel init 시작 - Flow 수집기 등록")

        // 기억 목록 결과 수신
        viewModelScope.launch {
            Log.d(TAG, "memoryListResult collector 시작")
            btRepo.memoryListResult.collect { result ->
                Log.i(TAG, "기억 목록 수신: ${result.memories.size}개 (total=${result.total}, hasMore=${result.hasMore})")
                _memories.value = result.memories
                _isLoading.value = false
                Log.d(TAG, "isLoading -> false, memories 업데이트 완료")
            }
        }

        // 기억 삭제 확인 수신
        viewModelScope.launch {
            Log.d(TAG, "memoryDeleteAck collector 시작")
            btRepo.memoryDeleteAck.collect { ack ->
                Log.d(TAG, "기억 삭제 ACK 수신: memoryId=${ack.memoryId}, success=${ack.success}, msg=${ack.message}")
                _toastMessage.emit(ack.message)
                if (ack.success) {
                    _memories.value = _memories.value.filter { it.id != ack.memoryId }
                    Log.i(TAG, "기억 ID=${ack.memoryId} 로컬 목록에서 제거 완료, 통계 갱신 요청")
                    requestStats()
                }
            }
        }

        // 기억 전체 삭제 확인 수신
        viewModelScope.launch {
            Log.d(TAG, "memoryClearAck collector 시작")
            btRepo.memoryClearAck.collect { ack ->
                val msg = if (ack.success) "${ack.deletedCount}개 기억 삭제 완료" else "기억 삭제 실패"
                Log.d(TAG, "기억 전체 삭제 ACK: success=${ack.success}, deletedCount=${ack.deletedCount}")
                _toastMessage.emit(msg)
                if (ack.success) {
                    _memories.value = emptyList()
                    Log.i(TAG, "기억 목록 초기화 완료, 통계 갱신 요청")
                    requestStats()
                }
            }
        }

        // 기억 통계 결과 수신
        viewModelScope.launch {
            Log.d(TAG, "memoryStatsResult collector 시작")
            btRepo.memoryStatsResult.collect { result ->
                Log.i(TAG, "기억 통계 수신: total=${result.total}, avgImportance=${result.avgImportance}, categories=${result.byCategory.keys}")
                _stats.value = result
            }
        }

        // 대화 기록 삭제 확인 수신
        viewModelScope.launch {
            Log.d(TAG, "conversationClearAck collector 시작")
            btRepo.conversationClearAck.collect { ack ->
                val msg = if (ack.success) "${ack.deletedCount}개 대화 삭제 완료" else "대화 삭제 실패"
                Log.d(TAG, "대화 삭제 ACK: success=${ack.success}, deletedCount=${ack.deletedCount}")
                _toastMessage.emit(msg)
            }
        }

        // 프로필 조회 결과 수신
        viewModelScope.launch {
            Log.d(TAG, "profileResult collector 시작")
            btRepo.profileResult.collect { result ->
                Log.i(TAG, "프로필 수신: nickname=${result.profile.nickname}, identityFacts=${result.profile.identityFacts.size}개, preferenceFacts=${result.profile.preferenceFacts.size}개")
                _profile.value = result.profile
            }
        }

        // 프로필 fact 삭제 확인 수신
        viewModelScope.launch {
            Log.d(TAG, "profileFactDeleteAck collector 시작")
            btRepo.profileFactDeleteAck.collect { ack ->
                Log.d(TAG, "프로필 fact 삭제 ACK: fact='${ack.fact}', success=${ack.success}, msg=${ack.message}")
                _toastMessage.emit(ack.message)
                if (ack.success) {
                    Log.i(TAG, "프로필 fact 삭제 성공, 프로필 새로고침 요청")
                    requestProfile()
                }
            }
        }
    }

    // ──────────────────────────────────────────────────────────────
    // Actions: 기억 관리
    // ──────────────────────────────────────────────────────────────

    /**
     * RPi에 기억 목록을 요청한다.
     * 현재 선택된 카테고리(_selectedCategory)가 있으면 필터링하여 요청.
     * 결과는 init의 memoryListResult collector를 통해 memories에 반영된다.
     */
    fun requestMemoryList() {
        Log.i(TAG, "requestMemoryList() 호출 (category=${_selectedCategory.value})")
        viewModelScope.launch {
            _isLoading.value = true
            try {
                btRepo.sendMemoryListRequest(category = _selectedCategory.value)
                Log.d(TAG, "기억 목록 요청 전송 완료")
            } catch (e: Exception) {
                Log.e(TAG, "기억 목록 요청 실패: ${e::class.simpleName}: ${e.message}", e)
                _isLoading.value = false
            }
        }
    }

    /**
     * 카테고리 필터를 변경하고 목록을 다시 요청한다.
     * @param category 필터할 카테고리. null이면 전체 표시.
     */
    fun selectCategory(category: String?) {
        Log.d(TAG, "selectCategory: '$category' (이전=${_selectedCategory.value})")
        _selectedCategory.value = category
        requestMemoryList()
    }

    /**
     * 특정 기억을 삭제 요청한다.
     * 결과는 init의 memoryDeleteAck collector를 통해 처리된다.
     * @param memoryId 삭제할 기억 ID
     */
    fun deleteMemory(memoryId: Int) {
        Log.i(TAG, "deleteMemory() 호출: memoryId=$memoryId")
        viewModelScope.launch {
            try {
                btRepo.sendMemoryDeleteRequest(memoryId)
                Log.d(TAG, "기억 삭제 요청 전송 완료: memoryId=$memoryId")
            } catch (e: Exception) {
                Log.e(TAG, "기억 삭제 요청 실패: ${e::class.simpleName}: ${e.message}", e)
                _toastMessage.emit("기억 삭제 요청 실패")
            }
        }
    }

    /**
     * 모든 기억을 삭제 요청한다.
     * 결과는 init의 memoryClearAck collector를 통해 처리된다.
     */
    fun clearAllMemories() {
        Log.i(TAG, "clearAllMemories() 호출")
        viewModelScope.launch {
            try {
                btRepo.sendMemoryClearRequest()
                Log.d(TAG, "기억 전체 삭제 요청 전송 완료")
            } catch (e: Exception) {
                Log.e(TAG, "기억 전체 삭제 요청 실패: ${e::class.simpleName}: ${e.message}", e)
                _toastMessage.emit("기억 전체 삭제 요청 실패")
            }
        }
    }

    /**
     * RPi에 기억 통계를 요청한다.
     * 결과는 init의 memoryStatsResult collector를 통해 stats에 반영된다.
     */
    fun requestStats() {
        Log.d(TAG, "requestStats() 호출")
        viewModelScope.launch {
            try {
                btRepo.sendMemoryStatsRequest()
                Log.d(TAG, "기억 통계 요청 전송 완료")
            } catch (e: Exception) {
                Log.e(TAG, "기억 통계 요청 실패: ${e::class.simpleName}: ${e.message}", e)
            }
        }
    }

    // ──────────────────────────────────────────────────────────────
    // Actions: 대화 기록 관리
    // ──────────────────────────────────────────────────────────────

    /**
     * 모든 대화 기록을 삭제 요청한다.
     * 결과는 init의 conversationClearAck collector를 통해 처리된다.
     */
    fun clearConversations() {
        Log.i(TAG, "clearConversations() 호출")
        viewModelScope.launch {
            try {
                btRepo.sendConversationClearRequest()
                Log.d(TAG, "대화 삭제 요청 전송 완료")
            } catch (e: Exception) {
                Log.e(TAG, "대화 삭제 요청 실패: ${e::class.simpleName}: ${e.message}", e)
                _toastMessage.emit("대화 삭제 요청 실패")
            }
        }
    }

    // ──────────────────────────────────────────────────────────────
    // Actions: 프로필 관리
    // ──────────────────────────────────────────────────────────────

    /**
     * RPi에 사용자 프로필을 요청한다.
     * 결과는 init의 profileResult collector를 통해 profile에 반영된다.
     */
    fun requestProfile() {
        Log.d(TAG, "requestProfile() 호출")
        viewModelScope.launch {
            try {
                btRepo.sendProfileRequest()
                Log.d(TAG, "프로필 요청 전송 완료")
            } catch (e: Exception) {
                Log.e(TAG, "프로필 요청 실패: ${e::class.simpleName}: ${e.message}", e)
            }
        }
    }

    /**
     * 프로필에서 특정 fact를 삭제 요청한다.
     * 결과는 init의 profileFactDeleteAck collector를 통해 처리된다.
     * 삭제 성공 시 자동으로 프로필을 새로고침한다.
     *
     * @param fact 삭제할 fact 텍스트
     * @param category fact 카테고리 (예: "identity", "preference")
     */
    fun deleteProfileFact(fact: String, category: String) {
        Log.i(TAG, "deleteProfileFact() 호출: fact='$fact', category='$category'")
        viewModelScope.launch {
            try {
                btRepo.sendProfileFactDeleteRequest(fact, category)
                Log.d(TAG, "프로필 fact 삭제 요청 전송 완료")
            } catch (e: Exception) {
                Log.e(TAG, "프로필 fact 삭제 요청 실패: ${e::class.simpleName}: ${e.message}", e)
                _toastMessage.emit("프로필 fact 삭제 요청 실패")
            }
        }
    }
}
