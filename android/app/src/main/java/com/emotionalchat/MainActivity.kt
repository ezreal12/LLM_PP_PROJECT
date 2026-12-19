package com.emotionalchat

import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.Build
import android.os.Bundle
import android.util.Log
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.ui.Modifier
import androidx.lifecycle.lifecycleScope
import com.emotionalchat.bluetooth.BluetoothConnectionManager
import com.emotionalchat.bluetooth.BluetoothPermissionHelper
import com.emotionalchat.bluetooth.BluetoothRepository
import com.emotionalchat.bluetooth.BluetoothService
import com.emotionalchat.bluetooth.MessageProtocol
import com.emotionalchat.data.repository.CostRepository
import com.emotionalchat.data.repository.SettingsRepository
import com.emotionalchat.ui.cost.CostViewModel
import com.emotionalchat.ui.screens.MainScreen
import com.emotionalchat.ui.theme.EmotionalChatTheme
import com.emotionalchat.viewmodel.ChatViewModel
import com.emotionalchat.viewmodel.MemoryViewModel
import com.emotionalchat.viewmodel.SettingsViewModel

class MainActivity : ComponentActivity() {

    companion object {
        private const val TAG = "MainActivity"
    }

    private lateinit var chatViewModel: ChatViewModel
    private lateinit var settingsViewModel: SettingsViewModel
    private lateinit var memoryViewModel: MemoryViewModel
    private lateinit var costViewModel: CostViewModel

    private val bluetoothStateReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            if (intent.action == BluetoothAdapter.ACTION_STATE_CHANGED) {
                val state = intent.getIntExtra(BluetoothAdapter.EXTRA_STATE, BluetoothAdapter.ERROR)
                when (state) {
                    BluetoothAdapter.STATE_ON -> {
                        Log.d(TAG, "블루투스 ON")
                        chatViewModel.setBluetoothEnabled(true)
                    }
                    BluetoothAdapter.STATE_OFF,
                    BluetoothAdapter.STATE_TURNING_OFF,
                    BluetoothAdapter.ERROR -> {
                        Log.d(TAG, "블루투스 OFF/ERROR (state=$state)")
                        chatViewModel.setBluetoothEnabled(false)
                    }
                    BluetoothAdapter.STATE_TURNING_ON -> {
                        Log.d(TAG, "블루투스 켜는 중...")
                        // 선택사항: STATE_TURNING_ON은 무시 가능
                    }
                    else -> Log.w(TAG, "알 수 없는 블루투스 상태: $state")
                }
            }
        }
    }

    private val permissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { results ->
        Log.i(TAG, "===== permissionLauncher 콜백 수신 =====")
        results.forEach { (permission, granted) ->
            Log.i(TAG, "  권한 결과: $permission = ${if (granted) "허용" else "거부"}")
        }
        val allGranted = results.values.all { it }
        Log.i(TAG, "  전체 권한 허용 여부: $allGranted")
        if (allGranted) {
            Log.i(TAG, "  모든 권한 허용됨 → onPermissionsGranted() 호출")
            onPermissionsGranted()
        } else {
            Log.w(TAG, "  일부 권한 거부됨 → 블루투스 기능 제한")
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Log.i(TAG, "===== onCreate 시작 =====")
        enableEdgeToEdge()

        // 블루투스 어댑터 획득
        val bluetoothManager = getSystemService(Context.BLUETOOTH_SERVICE) as? BluetoothManager
        val bluetoothAdapter: BluetoothAdapter? = bluetoothManager?.adapter
        Log.i(TAG, "BluetoothManager: ${if (bluetoothManager != null) "획득 성공" else "null"}")
        Log.i(TAG, "BluetoothAdapter: ${if (bluetoothAdapter != null) "획득 성공" else "null (블루투스 미지원 기기)"}")
        Log.i(TAG, "BluetoothAdapter.isEnabled: ${bluetoothAdapter?.isEnabled}")

        // 의존성 체인 구성
        Log.d(TAG, "의존성 체인 구성 시작...")
        val protocol = MessageProtocol()
        val connectionManager = BluetoothConnectionManager(bluetoothAdapter)
        val btService = BluetoothService(protocol, connectionManager)
        val btRepo = BluetoothRepository(btService, lifecycleScope, connectionManager, applicationContext)
        val settingsRepo = SettingsRepository(btRepo)

        chatViewModel = ChatViewModel(btRepo, settingsRepo)
        settingsViewModel = SettingsViewModel(settingsRepo, btRepo)
        memoryViewModel = MemoryViewModel(btRepo)
        val costRepo = CostRepository(btRepo, lifecycleScope)
        costViewModel = CostViewModel(costRepo)
        Log.d(TAG, "의존성 체인 구성 완료: ChatViewModel, SettingsViewModel, MemoryViewModel, CostViewModel 생성됨")

        // 블루투스 활성화 상태 설정
        val isEnabled = bluetoothAdapter?.isEnabled == true
        chatViewModel.setBluetoothEnabled(isEnabled)
        Log.i(TAG, "블루투스 초기 활성화 상태 설정: $isEnabled")

        // 블루투스 상태 변경 리스너 등록
        val intentFilter = IntentFilter(BluetoothAdapter.ACTION_STATE_CHANGED)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            registerReceiver(bluetoothStateReceiver, intentFilter, Context.RECEIVER_EXPORTED)
            Log.d(TAG, "블루투스 상태 변경 리스너 등록 완료 (RECEIVER_EXPORTED, API ${Build.VERSION.SDK_INT})")
        } else {
            @Suppress("DEPRECATION")
            registerReceiver(bluetoothStateReceiver, intentFilter)
            Log.d(TAG, "블루투스 상태 변경 리스너 등록 완료 (Legacy, API ${Build.VERSION.SDK_INT})")
        }

        setContent {
            EmotionalChatTheme {
                Surface(
                    modifier = Modifier.fillMaxSize(),
                    color = MaterialTheme.colorScheme.background
                ) {
                    MainScreen(
                        chatViewModel = chatViewModel,
                        settingsViewModel = settingsViewModel,
                        memoryViewModel = memoryViewModel,
                        costViewModel = costViewModel
                    )
                }
            }
        }

        // 권한 요청
        Log.d(TAG, "블루투스 권한 요청 시작...")
        requestBluetoothPermissions()
        Log.i(TAG, "===== onCreate 완료 =====")
    }

    private fun requestBluetoothPermissions() {
        Log.i(TAG, "===== requestBluetoothPermissions 시작 =====")
        if (BluetoothPermissionHelper.hasAllPermissions(this)) {
            Log.i(TAG, "모든 블루투스 권한 이미 허용 상태 → onPermissionsGranted() 바로 호출")
            onPermissionsGranted()
        } else {
            val requiredPermissions = BluetoothPermissionHelper.getRequiredPermissions()
            Log.i(TAG, "권한 요청 필요 → permissionLauncher.launch() 호출, 요청 권한: ${requiredPermissions.joinToString()}")
            permissionLauncher.launch(requiredPermissions)
        }
        Log.i(TAG, "===== requestBluetoothPermissions 완료 =====")
    }

    private fun onPermissionsGranted() {
        Log.i(TAG, "===== onPermissionsGranted 시작 =====")
        Log.i(TAG, "권한 허용 완료 → chatViewModel.loadPairedDevices() 호출")
        chatViewModel.loadPairedDevices()
        Log.i(TAG, "===== onPermissionsGranted 완료 =====")
    }

    override fun onDestroy() {
        Log.i(TAG, "===== onDestroy 시작 =====")
        super.onDestroy()
        try {
            unregisterReceiver(bluetoothStateReceiver)
            Log.d(TAG, "블루투스 상태 변경 리스너 해제 완료")
        } catch (e: IllegalArgumentException) {
            Log.w(TAG, "블루투스 상태 변경 리스너가 등록되지 않음: ${e.message}", e)
        }
        Log.i(TAG, "===== onDestroy 완료 =====")
    }
}
