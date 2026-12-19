package com.emotionalchat.bluetooth

import android.util.Log
import com.emotionalchat.data.model.IncomingMessage
import com.emotionalchat.data.model.OutgoingMessage
import com.emotionalchat.ui.BT_SPP_UUID
import com.emotionalchat.ui.BT_MAX_MESSAGE_SIZE
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.io.InputStream
import java.io.OutputStream

/**
 * Bluetooth RFCOMM 통신 서비스.
 *
 * IMessageProtocol을 사용하여 발신/수신 메시지를 직렬화/역직렬화하며,
 * BluetoothConnectionManager를 통해 실제 소켓 연결을 관리한다.
 */
class BluetoothService(
    internal val protocol: IMessageProtocol,
    private val connectionManager: BluetoothConnectionManager? = null
) {
    companion object {
        private const val TAG = "BTService"
    }

    private val _connectionState = MutableStateFlow(ConnectionState.DISCONNECTED)

    /** 현재 블루투스 연결 상태 */
    val connectionState: StateFlow<ConnectionState> = _connectionState.asStateFlow()

    /**
     * 연결 상태를 업데이트한다.
     *
     * @param state 새로운 연결 상태
     */
    fun updateConnectionState(state: ConnectionState) {
        val oldState = _connectionState.value
        _connectionState.value = state
        // INFO: 연결 라이프사이클 추적 — 서버 disconnect 로그(`Heartbeat 3회 미응답 → 연결 끊김`)와 시각 비교
        Log.i(TAG, "[connState] $oldState -> $state, ts=${System.currentTimeMillis()}")
    }

    /**
     * 발신 메시지를 JSON 문자열 + 개행 문자로 변환한다.
     * RFCOMM 프로토콜에서 라인 단위로 메시지를 구분하기 위해 "\n"을 추가한다.
     *
     * @param message 발신할 OutgoingMessage 객체
     * @return JSON 문자열 + "\n"
     */
    fun prepareMessage(message: OutgoingMessage): String {
        val prepareTs = System.currentTimeMillis()
        val json = protocol.serialize(message)
        Log.d(
            TAG,
            "메시지 준비: type=${message.type}, jsonBytes=${json.toByteArray(Charsets.UTF_8).size}, ts=$prepareTs"
        )
        return json + "\n"
    }

    /**
     * 수신 라인을 파싱하여 IncomingMessage로 변환한다.
     *
     * - 빈 라인(공백만 포함 포함) -> null 반환
     * - 잘못된 JSON -> null 반환 (예외를 던지지 않음)
     * - 정상 JSON -> IncomingMessage 반환
     *
     * @param line 수신된 문자열 라인
     * @return 파싱된 IncomingMessage 또는 null
     */
    fun parseReceivedLine(line: String): IncomingMessage? {
        if (line.isBlank()) {
            Log.v(TAG, "수신 라인 파싱: 빈 라인 무시")
            return null
        }

        return try {
            val msg = protocol.deserialize(line)
            Log.d(TAG, "수신 라인 파싱 성공: ${msg::class.simpleName}, 원본=$line")
            msg
        } catch (e: Exception) {
            Log.e(TAG, "수신 라인 파싱 실패: 원본='$line', 오류=${e.message}", e)
            null
        }
    }

    // --- Stream 관리 (ConnectionManager 우선, fallback으로 직접 관리) ---

    private var directOutputStream: OutputStream? = null
    private var directInputStream: InputStream? = null

    /** 송신 동시성 보호 — 다수 코루틴이 동시에 OutputStream에 쓰면 바이트가 인터리브될 수 있음 (T-A-03) */
    private val sendMutex = Mutex()


    /**
     * 준비된 메시지를 소켓 출력 스트림에 전송한다.
     * ConnectionManager의 스트림을 우선 사용하고, 없으면 직접 스트림을 사용한다.
     *
     * @param data prepareMessage()로 생성된 JSON+\n 문자열
     * @throws IllegalStateException 소켓이 연결되지 않은 경우
     * @throws java.io.IOException 소켓 쓰기 실패 시
     */
    suspend fun sendData(data: String) = sendMutex.withLock {
        val sendStartTs = System.currentTimeMillis()
        val connState = _connectionState.value
        Log.d(TAG, "===== sendData 시작: ts=$sendStartTs, connState=$connState =====")
        val bytes = data.toByteArray(Charsets.UTF_8)
        Log.d(TAG, "데이터 전송 시도: ${bytes.size}바이트, 내용(첫 120자)=${data.trim().take(120)}")
        if (bytes.size > BT_MAX_MESSAGE_SIZE) {
            Log.e(TAG, "메시지 크기 초과: ${bytes.size} > $BT_MAX_MESSAGE_SIZE, ts=$sendStartTs")
            throw IllegalArgumentException("메시지 크기 초과: ${bytes.size} > $BT_MAX_MESSAGE_SIZE")
        }
        val cmOut = connectionManager?.getOutputStream()
        val out = cmOut ?: directOutputStream
        Log.d(TAG, "출력 스트림 선택: connectionManager=${cmOut != null}, direct=${directOutputStream != null}, 최종선택=${out != null}")
        if (out == null) {
            Log.e(
                TAG,
                "출력 스트림 없음! connState=$connState, connectionManager=${connectionManager != null}, " +
                    "cmOut=${cmOut != null}, direct=${directOutputStream != null}, ts=$sendStartTs"
            )
            throw IllegalStateException("소켓이 연결되지 않음")
        }
        try {
            val ioStartTs = System.currentTimeMillis()
            out.write(bytes)
            out.flush()
            val ioDurMs = System.currentTimeMillis() - ioStartTs
            val totalDurMs = System.currentTimeMillis() - sendStartTs
            // INFO 한 줄: 서버 수신 로그(`RFCOMM type=chat 수신 (51 bytes)`)와 직접 매칭 가능
            Log.i(
                TAG,
                "[sendData] tx bytes=${bytes.size}, ioMs=$ioDurMs, totalMs=$totalDurMs, " +
                    "connState=$connState, ts=$sendStartTs"
            )
        } catch (e: Exception) {
            val failDurMs = System.currentTimeMillis() - sendStartTs
            Log.e(
                TAG,
                "데이터 전송 중 오류 발생 (durMs=$failDurMs, connState=$connState, ts=$sendStartTs): " +
                    "${e::class.simpleName}: ${e.message}",
                e
            )
            throw e
        }
        Log.d(TAG, "===== sendData 완료 =====")
    }

    /**
     * 테스트 전용: 외부에서 스트림 주입.
     */
    @androidx.annotation.VisibleForTesting
    fun setTestStreams(input: InputStream, output: OutputStream) {
        directInputStream = input
        directOutputStream = output
    }

    /**
     * 소켓의 InputStream을 반환한다. 수신 루프용.
     * ConnectionManager의 스트림을 우선 사용하고, 없으면 직접 스트림을 사용한다.
     */
    fun getInputStream(): InputStream? {
        Log.d(TAG, "===== getInputStream 시작 =====")
        val cmIn = connectionManager?.getInputStream()
        val result = cmIn ?: directInputStream
        Log.d(TAG, "InputStream 요청: connectionManager=${connectionManager != null}, cmIn=${cmIn != null}, direct=${directInputStream != null}, 최종결과=${result != null}")
        if (result == null) {
            Log.w(TAG, "InputStream이 null! 소켓이 연결되지 않았거나 스트림이 아직 준비되지 않음")
        }
        Log.d(TAG, "===== getInputStream 완료 =====")
        return result
    }

    /**
     * 스트림을 닫고 정리한다.
     * 직접 스트림과 ConnectionManager 모두 정리한다.
     */
    fun closeStreams() {
        Log.i(TAG, "스트림 닫기 시작")
        try { directInputStream?.close() } catch (e: Exception) { Log.w(TAG, "입력 스트림 닫기 오류: ${e.message}") }
        try { directOutputStream?.close() } catch (e: Exception) { Log.w(TAG, "출력 스트림 닫기 오류: ${e.message}") }
        directInputStream = null
        directOutputStream = null
        connectionManager?.closeConnection()
        updateConnectionState(ConnectionState.DISCONNECTED)
        Log.i(TAG, "스트림 닫기 완료")
    }
}
