package com.emotionalchat.audio

import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.util.Base64
import android.util.Log
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlin.math.sqrt

/**
 * 안드로이드 마이크 오디오 캡처 및 VAD 기반 연속 발화 감지 매니저.
 *
 * 마이크 ON 동안 16kHz/mono/16bit PCM으로 상시 녹음하며,
 * RMS 기반 VAD로 발화 구간을 감지한다.
 * 발화 감지 시 onStreamStart → onChunk(반복) → onStreamStop 순서로 콜백 호출.
 * 발화 종료 후 자동으로 다음 발화를 대기한다 (마이크 OFF까지 무한 반복).
 */
class AudioStreamManager(
    private val sampleRate: Int = 16000,
    private val silenceThresholdMs: Int = 800,
    private val maxRecordingSeconds: Int = 30,
    private val rmsThreshold: Float = 300f,
    private val chunkDurationMs: Int = 100
) {
    companion object {
        private const val TAG = "AudioStreamMgr"
        private const val RMS_LOG_INTERVAL = 20  // 20프레임(2초)마다 RMS 로그
    }

    private var audioRecord: AudioRecord? = null
    private var recordingJob: Job? = null

    private val _isRecording = MutableStateFlow(false)
    val isRecording: StateFlow<Boolean> = _isRecording.asStateFlow()

    // 콜백
    var onStreamStart: (suspend () -> Unit)? = null
    var onChunk: (suspend (data: String, seq: Int) -> Unit)? = null
    var onStreamStop: (suspend () -> Unit)? = null

    fun startRecording(scope: CoroutineScope) {
        Log.i(TAG, "===== startRecording 요청 =====")
        Log.i(TAG, "  현재 isRecording=${_isRecording.value}")
        Log.i(TAG, "  설정: sr=$sampleRate, chunkMs=$chunkDurationMs, silenceMs=$silenceThresholdMs")
        Log.i(TAG, "  rmsThreshold=$rmsThreshold, maxRecordingSec=$maxRecordingSeconds")
        Log.i(TAG, "  콜백: onStreamStart=${onStreamStart != null}, onChunk=${onChunk != null}, onStreamStop=${onStreamStop != null}")

        if (_isRecording.value) {
            Log.w(TAG, "이미 녹음 중 — startRecording 무시")
            return
        }

        val bufferSize = AudioRecord.getMinBufferSize(
            sampleRate,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT
        )
        Log.i(TAG, "AudioRecord.getMinBufferSize=$bufferSize")
        if (bufferSize == AudioRecord.ERROR_BAD_VALUE || bufferSize == AudioRecord.ERROR) {
            Log.e(TAG, "AudioRecord 버퍼 크기 오류: $bufferSize — 녹음 시작 불가")
            return
        }

        val chunkSamples = sampleRate * chunkDurationMs / 1000
        val chunkBytes = chunkSamples * 2  // 16bit = 2bytes
        val actualBufferSize = maxOf(bufferSize, chunkBytes * 4)
        Log.i(TAG, "chunkSamples=$chunkSamples, chunkBytes=$chunkBytes, actualBufferSize=$actualBufferSize")

        try {
            audioRecord = AudioRecord(
                MediaRecorder.AudioSource.MIC,
                sampleRate,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                actualBufferSize
            )
            Log.i(TAG, "AudioRecord 생성 성공: state=${audioRecord?.state}")
        } catch (e: SecurityException) {
            Log.e(TAG, "RECORD_AUDIO 권한 없음 — AudioRecord 생성 실패", e)
            return
        } catch (e: Exception) {
            Log.e(TAG, "AudioRecord 생성 중 예기치 않은 오류", e)
            return
        }

        if (audioRecord?.state != AudioRecord.STATE_INITIALIZED) {
            Log.e(TAG, "AudioRecord 초기화 실패 (state=${audioRecord?.state}) — 녹음 시작 불가")
            audioRecord?.release()
            audioRecord = null
            return
        }

        audioRecord?.startRecording()
        _isRecording.value = true
        Log.i(TAG, "===== AudioRecord.startRecording() 호출 완료 — 녹음 루프 시작 =====")

        recordingJob = scope.launch(Dispatchers.IO) {
            Log.i(TAG, "[녹음 루프] 코루틴 시작 (thread=${Thread.currentThread().name})")
            val buffer = ShortArray(chunkSamples)
            val silenceFrameThreshold = silenceThresholdMs / chunkDurationMs
            val maxUtteranceFrames = maxRecordingSeconds * 1000 / chunkDurationMs
            Log.i(TAG, "[녹음 루프] silenceFrameThreshold=$silenceFrameThreshold, maxUtteranceFrames=$maxUtteranceFrames")

            var speechDetected = false
            var silenceCount = 0
            var seq = 0
            var utteranceFrames = 0
            var utteranceCount = 0
            var totalFrames = 0
            var rmsLogCounter = 0

            try {
                // 마이크 OFF까지 무한 루프 — 여러 발화를 연속 감지
                while (isActive && _isRecording.value) {
                    val readCount = audioRecord?.read(buffer, 0, chunkSamples)
                    if (readCount == null) {
                        Log.e(TAG, "[녹음 루프] audioRecord?.read() → null (audioRecord 해제됨?) — 루프 종료")
                        break
                    }
                    if (readCount <= 0) {
                        Log.w(TAG, "[녹음 루프] readCount=$readCount — 스킵")
                        continue
                    }
                    totalFrames++
                    rmsLogCounter++

                    val rms = calculateRms(buffer, readCount)
                    val isSpeech = rms >= rmsThreshold

                    // 주기적 RMS 로그 (2초마다)
                    if (rmsLogCounter >= RMS_LOG_INTERVAL) {
                        rmsLogCounter = 0
                        Log.d(TAG, "[녹음 루프] RMS=%.1f (threshold=%.1f), speech=%s, speechDetected=%s, totalFrames=%d, utterances=%d".format(
                            rms, rmsThreshold, isSpeech, speechDetected, totalFrames, utteranceCount
                        ))
                    }

                    if (isSpeech) {
                        if (!speechDetected) {
                            speechDetected = true
                            silenceCount = 0
                            utteranceFrames = 0
                            utteranceCount++
                            val utterStartTs = System.currentTimeMillis()
                            // INFO: 발화 시작 시각 — 서버 STT 시작 시각과 비교 가능
                            Log.i(TAG, "[audio] utterance #$utteranceCount start ts=$utterStartTs rms=%.1f, totalFrame=$totalFrames".format(rms))
                            val cbStartTs = System.currentTimeMillis()
                            try {
                                onStreamStart?.invoke()
                                val cbDurMs = System.currentTimeMillis() - cbStartTs
                                Log.d(TAG, "  onStreamStart 콜백 완료 durMs=$cbDurMs")
                                if (cbDurMs > 200) Log.w(TAG, "  onStreamStart 콜백 지연 경고: durMs=$cbDurMs (>200ms)")
                            } catch (e: Exception) {
                                Log.e(TAG, "  onStreamStart 콜백 오류 ts=$cbStartTs", e)
                            }
                        }
                        silenceCount = 0
                        utteranceFrames++

                        val pcmBytes = shortsToBytes(buffer, readCount)
                        val b64 = Base64.encodeToString(pcmBytes, Base64.NO_WRAP)
                        val chunkCbStartTs = System.currentTimeMillis()
                        try {
                            onChunk?.invoke(b64, seq++)
                            val chunkCbDurMs = System.currentTimeMillis() - chunkCbStartTs
                            // chunkDurationMs(=100ms) 넘는 청크 콜백은 BT 송신이 read 주기를 따라가지 못한다는 신호 → 동기화 문제
                            if (chunkCbDurMs > chunkDurationMs) {
                                Log.w(TAG, "[audio] chunk 콜백 지연 (BT underrun 위험) seq=${seq - 1}, durMs=$chunkCbDurMs (>${chunkDurationMs}ms)")
                            }
                        } catch (e: Exception) {
                            Log.e(TAG, "  onChunk 콜백 오류 (seq=${seq - 1})", e)
                        }
                    } else if (speechDetected) {
                        silenceCount++
                        utteranceFrames++

                        // 침묵 중에도 데이터 전송 (발화 마무리 포함)
                        val pcmBytes = shortsToBytes(buffer, readCount)
                        val b64 = Base64.encodeToString(pcmBytes, Base64.NO_WRAP)
                        try {
                            onChunk?.invoke(b64, seq++)
                        } catch (e: Exception) {
                            Log.e(TAG, "  onChunk 콜백 오류 (침묵, seq=${seq - 1})", e)
                        }

                        if (silenceCount >= silenceFrameThreshold) {
                            val stopTs = System.currentTimeMillis()
                            // INFO: 발화 종료 시각 — 서버 STT 완료 시각과 비교
                            Log.i(TAG, "[audio] utterance #$utteranceCount end ts=$stopTs (침묵 ${silenceCount * chunkDurationMs}ms, frames=$utteranceFrames, totalChunks=$seq)")
                            val cbStartTs = System.currentTimeMillis()
                            try {
                                onStreamStop?.invoke()
                                val cbDurMs = System.currentTimeMillis() - cbStartTs
                                Log.d(TAG, "  onStreamStop 콜백 완료 durMs=$cbDurMs")
                            } catch (e: Exception) {
                                Log.e(TAG, "  onStreamStop 콜백 오류 ts=$cbStartTs", e)
                            }

                            // 다음 발화 대기를 위해 초기화
                            speechDetected = false
                            silenceCount = 0
                            seq = 0
                            utteranceFrames = 0
                            Log.i(TAG, "  → 다음 발화 대기 상태로 전환 (isActive=$isActive, isRecording=${_isRecording.value})")
                        }
                    }

                    // 발화 1건의 최대 길이 초과 시 강제 종료 후 다음 발화 대기
                    if (speechDetected && utteranceFrames >= maxUtteranceFrames) {
                        Log.w(TAG, "⚠ 발화 #$utteranceCount 최대 길이 초과 (${maxRecordingSeconds}초) — 강제 종료")
                        try {
                            onStreamStop?.invoke()
                        } catch (e: Exception) {
                            Log.e(TAG, "  onStreamStop 콜백 오류 (강제 종료)", e)
                        }
                        speechDetected = false
                        silenceCount = 0
                        seq = 0
                        utteranceFrames = 0
                        Log.i(TAG, "  → 다음 발화 대기 상태로 전환")
                    }
                }

                Log.i(TAG, "[녹음 루프] while 루프 종료: isActive=$isActive, isRecording=${_isRecording.value}")

            } catch (e: CancellationException) {
                Log.i(TAG, "[녹음 루프] CancellationException — 코루틴 취소됨")
                if (speechDetected) {
                    Log.i(TAG, "  진행 중인 발화 #$utteranceCount 강제 종료")
                    try {
                        onStreamStop?.invoke()
                    } catch (ex: Exception) {
                        Log.e(TAG, "  onStreamStop 콜백 오류 (취소)", ex)
                    }
                }
                throw e
            } catch (e: Exception) {
                Log.e(TAG, "[녹음 루프] 예기치 않은 오류", e)
            } finally {
                Log.i(TAG, "[녹음 루프] finally — totalFrames=$totalFrames, utteranceCount=$utteranceCount")
            }
        }
    }

    fun stopRecording() {
        Log.i(TAG, "===== stopRecording 요청 (isRecording=${_isRecording.value}) =====")
        _isRecording.value = false
        recordingJob?.cancel()
        recordingJob = null
        try {
            audioRecord?.stop()
            audioRecord?.release()
            Log.i(TAG, "AudioRecord stop+release 완료")
        } catch (e: Exception) {
            Log.e(TAG, "AudioRecord 중지 오류", e)
        }
        audioRecord = null
        Log.i(TAG, "===== stopRecording 완료 =====")
    }

    private fun calculateRms(buffer: ShortArray, count: Int): Float {
        var sum = 0.0
        for (i in 0 until count) {
            sum += buffer[i].toDouble() * buffer[i].toDouble()
        }
        return sqrt(sum / count).toFloat()
    }

    private fun shortsToBytes(shorts: ShortArray, count: Int): ByteArray {
        val bytes = ByteArray(count * 2)
        for (i in 0 until count) {
            bytes[i * 2] = (shorts[i].toInt() and 0xFF).toByte()
            bytes[i * 2 + 1] = (shorts[i].toInt() shr 8 and 0xFF).toByte()
        }
        return bytes
    }
}
