// BluetoothConnectionManager.kt
package com.emotionalchat.bluetooth

import android.annotation.SuppressLint
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothSocket
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.Build
import android.os.Parcelable
import android.util.Log
import com.emotionalchat.ui.BT_CONNECT_INSECURE_TIMEOUT_MS
import com.emotionalchat.ui.BT_CONNECT_REFLECTION_TIMEOUT_MS
import com.emotionalchat.ui.BT_CONNECT_TIMEOUT_MS
import com.emotionalchat.ui.BT_SPP_UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.util.UUID

/**
 * 실제 Android Bluetooth API를 사용한 연결 관리자.
 *
 * BluetoothAdapter와 BluetoothSocket의 생명주기를 관리하며,
 * RFCOMM/SPP 연결을 설정하고 I/O 스트림을 제공한다.
 * startDiscovery()로 주변 기기를 스캔하는 기능도 포함한다.
 */
class BluetoothConnectionManager(
    private val adapter: BluetoothAdapter?
) {
    companion object {
        private const val TAG = "BTConnectionManager"
        private val SPP_UUID = UUID.fromString(BT_SPP_UUID)
        /** Bluetooth SPP UUID (Serial Port Profile) */
        val BT_SPP_UUID_FULL: UUID = UUID.fromString("00001101-0000-1000-8000-00805F9B34FB")
        /** RSSI 하한선 — 이 값 이하는 너무 멀어 노이즈로 간주 */
        private const val RSSI_THRESHOLD_DBM = -80
    }

    private val _connectionState = MutableStateFlow(ConnectionState.DISCONNECTED)
    val connectionState: StateFlow<ConnectionState> = _connectionState.asStateFlow()

    private val _discoveredDevices = MutableStateFlow<List<BluetoothDeviceInfo>>(emptyList())
    /** Discovery로 발견된 주변 기기 목록 */
    val discoveredDevices: StateFlow<List<BluetoothDeviceInfo>> = _discoveredDevices.asStateFlow()

    private val _isDiscovering = MutableStateFlow(false)
    /** 현재 Discovery(스캔) 진행 여부 */
    val isDiscovering: StateFlow<Boolean> = _isDiscovering.asStateFlow()

    private var socket: BluetoothSocket? = null
    private var inputStream: InputStream? = null
    private var outputStream: OutputStream? = null

    /** Discovery BroadcastReceiver (등록/해제 쌍 관리) */
    private var discoveryReceiver: BroadcastReceiver? = null
    private var registeredContext: Context? = null

    /** 블루투스 어댑터가 존재하는지 */
    fun isBluetoothAvailable(): Boolean = adapter != null

    /** 블루투스가 활성화되어 있는지 */
    fun isBluetoothEnabled(): Boolean = adapter?.isEnabled == true

    /**
     * 페어링된 블루투스 디바이스 목록을 반환한다.
     */
    @SuppressLint("MissingPermission")
    fun getPairedDevices(): List<BluetoothDeviceInfo> {
        Log.i(TAG, "===== getPairedDevices 시작 =====")
        Log.d(TAG, "adapter null 여부: ${adapter == null}")
        if (adapter == null) {
            Log.w(TAG, "getPairedDevices: adapter가 null → 빈 리스트 반환")
            Log.i(TAG, "===== getPairedDevices 완료 (adapter null) =====")
            return emptyList()
        }
        Log.d(TAG, "adapter.isEnabled: ${adapter.isEnabled}")
        return try {
            val bondedDevices = adapter.bondedDevices
            Log.d(TAG, "bondedDevices null 여부: ${bondedDevices == null}, 개수: ${bondedDevices?.size ?: 0}")
            val result = bondedDevices?.map { device ->
                val info = BluetoothDeviceInfo(
                    name = device.name ?: "Unknown",
                    address = device.address
                )
                Log.d(TAG, "  페어링 디바이스: name='${info.name}', address='${info.address}', bondState=${device.bondState}")
                info
            } ?: emptyList()
            Log.i(TAG, "===== getPairedDevices 완료: ${result.size}개 디바이스 =====")
            result
        } catch (e: SecurityException) {
            Log.e(TAG, "getPairedDevices 권한 없음: ${e.message}", e)
            Log.i(TAG, "===== getPairedDevices 완료 (권한 오류) =====")
            emptyList()
        }
    }

    /**
     * Bluetooth Discovery(스캔)를 시작한다.
     * ACTION_FOUND BroadcastReceiver를 등록하여 발견된 기기를 _discoveredDevices에 추가한다.
     *
     * @param context BroadcastReceiver 등록에 사용할 Context
     */
    @SuppressLint("MissingPermission")
    fun startDiscovery(context: Context) {
        Log.i(TAG, "===== startDiscovery 시작 =====")
        Log.d(TAG, "adapter null 여부: ${adapter == null}")
        if (adapter == null) {
            Log.w(TAG, "startDiscovery: BluetoothAdapter가 null - 스캔 불가")
            Log.i(TAG, "===== startDiscovery 중단 (adapter null) =====")
            return
        }
        Log.d(TAG, "adapter.isEnabled: ${adapter.isEnabled}")
        Log.d(TAG, "adapter.isDiscovering (이전 스캔 상태): ${adapter.isDiscovering}")

        // 이전 스캔 정리
        Log.d(TAG, "이전 스캔 정리 → stopDiscovery() 호출")
        stopDiscovery()
        // 발견 목록 초기화
        _discoveredDevices.value = emptyList()
        Log.d(TAG, "발견된 디바이스 목록 초기화 완료")

        val receiver = object : BroadcastReceiver() {
            @SuppressLint("MissingPermission")
            override fun onReceive(ctx: Context, intent: Intent) {
                when (intent.action) {
                    BluetoothDevice.ACTION_FOUND -> {
                        val device: BluetoothDevice? =
                            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                                intent.getParcelableExtra(BluetoothDevice.EXTRA_DEVICE, BluetoothDevice::class.java)
                            } else {
                                @Suppress("DEPRECATION")
                                intent.getParcelableExtra(BluetoothDevice.EXTRA_DEVICE)
                            }
                        val rssi: Short = intent.getShortExtra(BluetoothDevice.EXTRA_RSSI, Short.MIN_VALUE)
                        @Suppress("DEPRECATION")
                        val uuids: Array<Parcelable>? = intent.getParcelableArrayExtra(BluetoothDevice.EXTRA_UUID)
                        device?.let { d ->
                            try {
                                // RSSI ≤ -80dBm은 거리 기반 노이즈 컷
                                if (rssi != Short.MIN_VALUE && rssi.toInt() <= RSSI_THRESHOLD_DBM) {
                                    Log.d(TAG, "RSSI cut: addr=${d.address} rssi=$rssi")
                                    return@let
                                }
                                val rawName = try { d.name } catch (e: SecurityException) { null }
                                val hasSpp = uuids?.any { p ->
                                    (p as? android.os.ParcelUuid)?.uuid == BT_SPP_UUID_FULL
                                } == true
                                val category = when {
                                    rawName?.startsWith("EmotionalChat", ignoreCase = true) == true -> DeviceCategory.LIKELY_TARGET
                                    hasSpp -> DeviceCategory.LIKELY_TARGET
                                    rawName != null -> DeviceCategory.OTHER_NAMED
                                    else -> DeviceCategory.UNKNOWN
                                }
                                val info = BluetoothDeviceInfo(
                                    name = rawName ?: "Unknown",
                                    address = d.address,
                                    rssi = rssi.takeIf { it != Short.MIN_VALUE }?.toInt(),
                                    category = category,
                                )
                                upsertDiscovered(info)
                            } catch (e: SecurityException) {
                                Log.e(TAG, "기기 정보 접근 권한 없음: ${e.message}")
                            }
                        }
                    }
                    BluetoothDevice.ACTION_NAME_CHANGED -> {
                        val device: BluetoothDevice? =
                            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                                intent.getParcelableExtra(BluetoothDevice.EXTRA_DEVICE, BluetoothDevice::class.java)
                            } else {
                                @Suppress("DEPRECATION")
                                intent.getParcelableExtra(BluetoothDevice.EXTRA_DEVICE)
                            }
                        val newName = intent.getStringExtra(BluetoothDevice.EXTRA_NAME)
                        if (device != null && !newName.isNullOrBlank()) {
                            Log.i(TAG, "ACTION_NAME_CHANGED: addr=${device.address} name=$newName")
                            renameDiscovered(device.address, newName)
                        }
                    }
                    BluetoothDevice.ACTION_UUID -> {
                        val device: BluetoothDevice? =
                            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                                intent.getParcelableExtra(BluetoothDevice.EXTRA_DEVICE, BluetoothDevice::class.java)
                            } else {
                                @Suppress("DEPRECATION")
                                intent.getParcelableExtra(BluetoothDevice.EXTRA_DEVICE)
                            }
                        @Suppress("DEPRECATION")
                        val uuids = intent.getParcelableArrayExtra(BluetoothDevice.EXTRA_UUID)
                        if (device != null && uuids?.any { p ->
                                (p as? android.os.ParcelUuid)?.uuid == BT_SPP_UUID_FULL
                            } == true) {
                            Log.i(TAG, "ACTION_UUID: SPP UUID 발견 → LIKELY_TARGET 승격: ${device.address}")
                            promoteCategory(device.address, DeviceCategory.LIKELY_TARGET)
                        }
                    }
                    BluetoothAdapter.ACTION_DISCOVERY_STARTED -> {
                        Log.i(TAG, "Discovery 시작됨")
                        _isDiscovering.value = true
                    }
                    BluetoothAdapter.ACTION_DISCOVERY_FINISHED -> {
                        Log.i(TAG, "Discovery 완료됨")
                        _isDiscovering.value = false
                    }
                }
            }
        }

        val filter = IntentFilter().apply {
            addAction(BluetoothDevice.ACTION_FOUND)
            addAction(BluetoothDevice.ACTION_NAME_CHANGED)
            addAction(BluetoothDevice.ACTION_UUID)
            addAction(BluetoothAdapter.ACTION_DISCOVERY_STARTED)
            addAction(BluetoothAdapter.ACTION_DISCOVERY_FINISHED)
        }
        Log.d(TAG, "BroadcastReceiver 등록 시도 (context=${context::class.java.simpleName})")
        context.registerReceiver(receiver, filter)
        discoveryReceiver = receiver
        registeredContext = context
        Log.d(TAG, "BroadcastReceiver 등록 완료 (ACTION_FOUND, DISCOVERY_STARTED, DISCOVERY_FINISHED)")

        try {
            if (adapter.isDiscovering) {
                Log.d(TAG, "이미 Discovery 진행 중 → cancelDiscovery() 호출")
                adapter.cancelDiscovery()
            }
            Log.d(TAG, "adapter.startDiscovery() 호출...")
            val started = adapter.startDiscovery()
            Log.i(TAG, "adapter.startDiscovery() 결과: $started")
            if (started) {
                _isDiscovering.value = true
                Log.i(TAG, "Discovery 시작 성공 → isDiscovering=true")
            } else {
                Log.w(TAG, "Discovery 시작 실패 (adapter.startDiscovery()=false)")
            }
        } catch (e: SecurityException) {
            Log.e(TAG, "Discovery 시작 권한 없음: ${e.message}", e)
            stopDiscovery()
        }
        Log.i(TAG, "===== startDiscovery 완료 =====")
    }

    /**
     * Bluetooth Discovery(스캔)를 중지하고 BroadcastReceiver를 해제한다.
     */
    @SuppressLint("MissingPermission")
    fun stopDiscovery() {
        Log.i(TAG, "===== stopDiscovery 시작 =====")
        val ctx = registeredContext
        val receiver = discoveryReceiver
        Log.d(TAG, "registeredContext null 여부: ${ctx == null}, discoveryReceiver null 여부: ${receiver == null}")
        if (ctx != null && receiver != null) {
            try {
                ctx.unregisterReceiver(receiver)
                Log.d(TAG, "BroadcastReceiver 해제 성공")
            } catch (e: IllegalArgumentException) {
                Log.w(TAG, "BroadcastReceiver 이미 해제됨: ${e.message}", e)
            }
        } else {
            Log.d(TAG, "해제할 BroadcastReceiver 없음 (이미 null)")
        }
        discoveryReceiver = null
        registeredContext = null

        try {
            val isCurrentlyDiscovering = adapter?.isDiscovering == true
            Log.d(TAG, "adapter.isDiscovering: $isCurrentlyDiscovering")
            if (isCurrentlyDiscovering) {
                adapter?.cancelDiscovery()
                Log.i(TAG, "adapter.cancelDiscovery() 호출 완료")
            } else {
                Log.d(TAG, "Discovery가 진행 중이 아님 → cancelDiscovery() 스킵")
            }
        } catch (e: SecurityException) {
            Log.e(TAG, "Discovery 중지 권한 없음: ${e.message}", e)
        }
        _isDiscovering.value = false
        Log.i(TAG, "===== stopDiscovery 완료: isDiscovering=false =====")
    }

    /**
     * 지정된 주소의 디바이스에 RFCOMM/SPP 연결을 시도한다.
     * IO 디스패처에서 블로킹 소켓 연결을 수행한다.
     *
     * @param address MAC 주소 (예: "AA:BB:CC:DD:EE:FF")
     * @return 성공 시 Result.success, 실패 시 Result.failure
     */
    @SuppressLint("MissingPermission")
    suspend fun connect(address: String): Result<Unit> = withContext(Dispatchers.IO) {
        val connectStartTs = System.currentTimeMillis()
        // INFO: 연결 시도 시작 시각 — 사용자 클릭부터 RFCOMM 성공까지 소요시간 추적의 기준점
        Log.i(TAG, "[connect] start address=$address, ts=$connectStartTs")
        Log.d(TAG, "adapter null 여부: ${adapter == null}")
        if (adapter == null) {
            Log.e(TAG, "블루투스 어댑터가 null! 블루투스를 사용할 수 없습니다")
            Log.i(TAG, "===== connect 중단 (adapter null) =====")
            return@withContext Result.failure(IllegalStateException("블루투스를 사용할 수 없습니다"))
        }

        _connectionState.value = ConnectionState.CONNECTING
        Log.i(TAG, "========== RFCOMM 연결 시도: $address ==========")
        Log.d(TAG, "블루투스 활성화 상태: ${adapter.isEnabled}")
        Log.d(TAG, "현재 스레드: ${Thread.currentThread().name}")

        try {
            // 기존 연결 정리
            Log.d(TAG, "기존 연결 정리 중...")
            closeConnectionInternal()

            val device: BluetoothDevice = adapter.getRemoteDevice(address)
            Log.d(TAG, "원격 디바이스 획득: name=${device.name}, address=${device.address}, bondState=${device.bondState}")

            // 검색 중지 (연결 성능 향상)
            try {
                adapter.cancelDiscovery()
                Log.d(TAG, "블루투스 검색 중지 완료")
            } catch (e: SecurityException) {
                Log.w(TAG, "블루투스 검색 중지 실패 (권한): ${e.message}")
            }

            // === 1단계: Secure RFCOMM 연결 시도 ===
            var btSocket: BluetoothSocket? = null
            var connected = false

            Log.i(TAG, "--- 1단계: Secure RFCOMM 연결 시도 (timeout=${BT_CONNECT_TIMEOUT_MS}ms) ---")
            val secureStartTs = System.currentTimeMillis()
            var secureEx: Exception? = null
            val secureSocket = device.createRfcommSocketToServiceRecord(SPP_UUID)
            btSocket = secureSocket
            val secureTimeoutResult = withTimeoutOrNull(BT_CONNECT_TIMEOUT_MS) {
                try {
                    Log.d(TAG, "Secure RFCOMM 소켓 연결 시도 (블로킹)...")
                    secureSocket.connect()
                    Result.success(Unit)
                } catch (e: Exception) {
                    secureEx = e
                    Result.failure<Unit>(e)
                }
            }
            if (secureTimeoutResult == null) {
                // 타임아웃 — native connect를 깨우기 위해 직접 close
                val secureDurMs = System.currentTimeMillis() - secureStartTs
                val timeoutEx = IOException("Secure RFCOMM connect timeout (${BT_CONNECT_TIMEOUT_MS}ms)")
                secureEx = timeoutEx
                Log.e(TAG, "[connect] 1단계 secure RFCOMM 타임아웃 durMs=$secureDurMs — socket.close()로 native 깨우기", timeoutEx)
                try { secureSocket.close() } catch (_: Exception) {}
                btSocket = null
            } else if (secureTimeoutResult.isSuccess) {
                val secureDurMs = System.currentTimeMillis() - secureStartTs
                Log.i(TAG, "[connect] secure RFCOMM 성공 durMs=$secureDurMs")
                connected = true
            } else {
                val secureDurMs = System.currentTimeMillis() - secureStartTs
                Log.e(TAG, "[connect] 1단계 secure RFCOMM 실패 durMs=$secureDurMs err=${secureEx?.javaClass?.simpleName}: ${secureEx?.message}", secureEx)
                try { btSocket?.close() } catch (_: Exception) {}
                btSocket = null
            }

            if (!connected) {
                // === 2단계: Insecure RFCOMM 폴백 ===
                Log.i(TAG, "--- 2단계: Insecure RFCOMM 폴백 시도 (timeout=${BT_CONNECT_INSECURE_TIMEOUT_MS}ms) ---")
                var insecureEx: Exception? = null
                val insecureStartTs = System.currentTimeMillis()
                val insecureSocket = device.createInsecureRfcommSocketToServiceRecord(SPP_UUID)
                btSocket = insecureSocket
                val insecureTimeoutResult = withTimeoutOrNull(BT_CONNECT_INSECURE_TIMEOUT_MS) {
                    try {
                        Log.d(TAG, "Insecure RFCOMM 소켓 연결 시도 (블로킹)...")
                        insecureSocket.connect()
                        Result.success(Unit)
                    } catch (e: Exception) {
                        insecureEx = e
                        Result.failure<Unit>(e)
                    }
                }
                if (insecureTimeoutResult == null) {
                    val insecureDurMs = System.currentTimeMillis() - insecureStartTs
                    val timeoutEx = IOException("Insecure RFCOMM connect timeout (${BT_CONNECT_INSECURE_TIMEOUT_MS}ms)")
                    insecureEx = timeoutEx
                    Log.e(TAG, "[connect] 2단계 insecure RFCOMM 타임아웃 durMs=$insecureDurMs — socket.close()", timeoutEx)
                    try { insecureSocket.close() } catch (_: Exception) {}
                    btSocket = null
                } else if (insecureTimeoutResult.isSuccess) {
                    val insecureDurMs = System.currentTimeMillis() - insecureStartTs
                    Log.i(TAG, "[connect] 2단계 insecure RFCOMM 성공 durMs=$insecureDurMs")
                    connected = true
                } else {
                    val insecureDurMs = System.currentTimeMillis() - insecureStartTs
                    Log.e(TAG, "[connect] 2단계 insecure RFCOMM 실패 durMs=$insecureDurMs err=${insecureEx?.javaClass?.simpleName}: ${insecureEx?.message}", insecureEx)
                    try { btSocket?.close() } catch (_: Exception) {}
                    btSocket = null
                }

                if (!connected) {
                    // === 3단계: 리플렉션 기반 RFCOMM 폴백 (다중 채널 순차 시도) ===
                    Log.i(TAG, "--- 3단계: 리플렉션 기반 RFCOMM 폴백 시도 (채널당 ${BT_CONNECT_REFLECTION_TIMEOUT_MS}ms) ---")
                    val rfcommChannels = intArrayOf(2, 1, 3, 4, 5)
                    var lastReflectionEx: Exception? = null

                    for (channel in rfcommChannels) {
                        var chEx: Exception? = null
                        val reflSocketOrNull: BluetoothSocket? = try {
                            val method = device.javaClass.getMethod("createRfcommSocket", Int::class.javaPrimitiveType)
                            method.invoke(device, channel) as BluetoothSocket
                        } catch (e: Exception) {
                            Log.e(TAG, "[connect] 3단계 리플렉션 RFCOMM 소켓 생성 실패 채널=$channel err=${e.javaClass.simpleName}: ${e.message}", e)
                            lastReflectionEx = e
                            continue
                        }
                        val reflSocket = reflSocketOrNull ?: continue
                        btSocket = reflSocket
                        val reflStartTs = System.currentTimeMillis()
                        val reflTimeoutResult = withTimeoutOrNull(BT_CONNECT_REFLECTION_TIMEOUT_MS) {
                            try {
                                Log.d(TAG, "리플렉션 RFCOMM 소켓 연결 시도 (채널 $channel, 블로킹)...")
                                reflSocket.connect()
                                Result.success(Unit)
                            } catch (e: Exception) {
                                chEx = e
                                Result.failure<Unit>(e)
                            }
                        }
                        if (reflTimeoutResult == null) {
                            val reflDurMs = System.currentTimeMillis() - reflStartTs
                            val timeoutEx = IOException("Reflection RFCOMM timeout ch=$channel")
                            lastReflectionEx = timeoutEx
                            Log.e(TAG, "[connect] 3단계 리플렉션 RFCOMM 채널=$channel 타임아웃 durMs=$reflDurMs", timeoutEx)
                            try { reflSocket.close() } catch (_: Exception) {}
                            btSocket = null
                        } else if (reflTimeoutResult.isSuccess) {
                            val reflDurMs = System.currentTimeMillis() - reflStartTs
                            Log.i(TAG, "[connect] 3단계 리플렉션 RFCOMM 성공 채널=$channel durMs=$reflDurMs")
                            connected = true
                            break
                        } else {
                            val reflDurMs = System.currentTimeMillis() - reflStartTs
                            Log.e(TAG, "[connect] 3단계 리플렉션 RFCOMM 채널=$channel 실패 durMs=$reflDurMs err=${chEx?.javaClass?.simpleName}: ${chEx?.message}", chEx)
                            lastReflectionEx = chEx
                            try { reflSocket.close() } catch (_: Exception) {}
                            btSocket = null
                        }
                    }

                    if (!connected) {
                        val totalAttemptMs = System.currentTimeMillis() - connectStartTs
                        Log.e(TAG, "[connect] 3단계 폴백 전체 실패 — 모든 채널(${rfcommChannels.toList()}) 시도 완료 totalMs=$totalAttemptMs")
                        Log.e(TAG, "  1단계 sec  : ${secureEx?.javaClass?.simpleName}: ${secureEx?.message}", secureEx)
                        Log.e(TAG, "  2단계 ins  : ${insecureEx?.javaClass?.simpleName}: ${insecureEx?.message}", insecureEx)
                        Log.e(TAG, "  3단계 refl : ${lastReflectionEx?.javaClass?.simpleName}: ${lastReflectionEx?.message}", lastReflectionEx)
                        throw IOException(
                            "3단 폴백 전체 실패 — " +
                            "sec=${secureEx?.javaClass?.simpleName}(${secureEx?.message}), " +
                            "ins=${insecureEx?.javaClass?.simpleName}(${insecureEx?.message}), " +
                            "refl=${lastReflectionEx?.javaClass?.simpleName}(${lastReflectionEx?.message})"
                        )
                    }
                }
            }

            if (!connected || btSocket == null) {
                throw IllegalStateException("RFCOMM 연결 실패: 모든 시도가 실패했습니다")
            }

            // 스트림 획득
            socket = btSocket
            inputStream = btSocket.inputStream
            outputStream = btSocket.outputStream
            Log.d(TAG, "I/O 스트림 획득: inputStream=${inputStream != null}, outputStream=${outputStream != null}")

            _connectionState.value = ConnectionState.CONNECTED
            val totalDurMs = System.currentTimeMillis() - connectStartTs
            // INFO: 전체 RFCOMM 연결 소요 — 사용자 체감 연결 시간
            Log.i(TAG, "[connect] success address=$address, totalDurMs=$totalDurMs, ts=$connectStartTs")
            Result.success(Unit)
        } catch (e: Exception) {
            val totalDurMs = System.currentTimeMillis() - connectStartTs
            Log.e(
                TAG,
                "[connect] fail address=$address, totalDurMs=$totalDurMs, ts=$connectStartTs, " +
                    "err=${e::class.simpleName}: ${e.message}",
                e
            )
            closeConnectionInternal()
            _connectionState.value = ConnectionState.ERROR
            Result.failure(e)
        }
    }

    /**
     * 현재 연결을 해제한다.
     */
    fun closeConnection() {
        Log.i(TAG, "연결 해제 요청")
        closeConnectionInternal()
        _connectionState.value = ConnectionState.DISCONNECTED
        Log.i(TAG, "연결 해제 완료")
    }

    /** InputStream 반환 (수신 루프용) */
    fun getInputStream(): InputStream? {
        val result = inputStream
        Log.d(TAG, "getInputStream(): ${result != null}")
        return result
    }

    /** OutputStream 반환 (송신용) */
    fun getOutputStream(): OutputStream? {
        val result = outputStream
        Log.d(TAG, "getOutputStream(): ${result != null}")
        return result
    }

    /**
     * 테스트 전용 스트림 설정.
     * 프로덕션 코드에서 호출하지 말 것.
     */
    @androidx.annotation.VisibleForTesting
    fun setTestStreams(input: InputStream, output: OutputStream) {
        inputStream = input
        outputStream = output
    }

    /** 발견된 기기 추가 또는 갱신 (address 기준 upsert) */
    private fun upsertDiscovered(info: BluetoothDeviceInfo) {
        val current = _discoveredDevices.value.toMutableList()
        val idx = current.indexOfFirst { it.address == info.address }
        if (idx >= 0) {
            current[idx] = info
        } else {
            current.add(info)
            Log.d(TAG, "기기 발견: ${info.name} (${info.address}) rssi=${info.rssi} category=${info.category}")
        }
        _discoveredDevices.value = current
    }

    /** 이미 발견된 기기의 이름 갱신 및 카테고리 재계산 */
    private fun renameDiscovered(address: String, newName: String) {
        val current = _discoveredDevices.value.toMutableList()
        val idx = current.indexOfFirst { it.address == address }
        if (idx >= 0) {
            val old = current[idx]
            val newCategory = when {
                newName.startsWith("EmotionalChat", ignoreCase = true) -> DeviceCategory.LIKELY_TARGET
                else -> DeviceCategory.OTHER_NAMED
            }
            current[idx] = old.copy(name = newName, category = newCategory)
            Log.d(TAG, "renameDiscovered: $address → $newName (category=$newCategory)")
            _discoveredDevices.value = current
        }
    }

    /** 이미 발견된 기기의 카테고리 승격 */
    private fun promoteCategory(address: String, newCategory: DeviceCategory) {
        val current = _discoveredDevices.value.toMutableList()
        val idx = current.indexOfFirst { it.address == address }
        if (idx >= 0 && current[idx].category != newCategory) {
            current[idx] = current[idx].copy(category = newCategory)
            Log.d(TAG, "promoteCategory: $address → $newCategory")
            _discoveredDevices.value = current
        }
    }

    private fun closeConnectionInternal() {
        Log.d(TAG, "내부 연결 정리: socket=${socket != null}, in=${inputStream != null}, out=${outputStream != null}")
        try { inputStream?.close() } catch (e: Exception) { Log.w(TAG, "입력 스트림 닫기 오류: ${e.message}") }
        try { outputStream?.close() } catch (e: Exception) { Log.w(TAG, "출력 스트림 닫기 오류: ${e.message}") }
        try { socket?.close() } catch (e: Exception) { Log.w(TAG, "소켓 닫기 오류: ${e.message}") }
        inputStream = null
        outputStream = null
        socket = null
        Log.d(TAG, "내부 연결 정리 완료")
    }
}
