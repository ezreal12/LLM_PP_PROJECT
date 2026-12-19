// BluetoothPermissionHelper.kt
package com.emotionalchat.bluetooth

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.util.Log
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat

/**
 * 블루투스 런타임 권한 관리 헬퍼.
 *
 * Android 12+ (API 31): BLUETOOTH_CONNECT, BLUETOOTH_SCAN
 * Android 11 이하: ACCESS_FINE_LOCATION
 */
object BluetoothPermissionHelper {

    private const val TAG = "BTPermissionHelper"

    /**
     * 주어진 API 레벨에 필요한 블루투스 권한 목록을 반환한다.
     */
    fun getRequiredPermissions(apiLevel: Int = Build.VERSION.SDK_INT): Array<String> {
        Log.i(TAG, "===== getRequiredPermissions 시작: apiLevel=$apiLevel =====")
        val permissions = if (apiLevel >= Build.VERSION_CODES.S) {
            // API 31+: BLUETOOTH_SCAN에 neverForLocation 플래그 → FINE_LOCATION 불필요
            arrayOf(
                Manifest.permission.BLUETOOTH_CONNECT,
                Manifest.permission.BLUETOOTH_SCAN
            )
        } else {
            // API 30 이하만 FINE_LOCATION 요구
            arrayOf(Manifest.permission.ACCESS_FINE_LOCATION)
        }
        Log.i(TAG, "필요한 권한 목록 (API $apiLevel): ${permissions.joinToString()}")
        return permissions
    }

    /**
     * 사용자가 거부한 권한 중 rationale 표시가 필요한 것이 있는지.
     * "거부했지만 다시 묻지 않음(영구거부)"이면 false 반환.
     */
    fun shouldShowAnyRationale(activity: Activity): Boolean {
        return getRequiredPermissions().any { perm ->
            ActivityCompat.shouldShowRequestPermissionRationale(activity, perm)
        }
    }

    /**
     * 권한이 영구거부(다시 묻지 않음 체크) 상태인지.
     * 이미 거부했는데 rationale 표시 필요도 false면 영구거부로 판정.
     */
    fun isPermanentlyDenied(activity: Activity): Boolean {
        val perms = getRequiredPermissions()
        val anyDenied = perms.any { perm ->
            ActivityCompat.checkSelfPermission(activity, perm) != PackageManager.PERMISSION_GRANTED
        }
        if (!anyDenied) return false
        val anyRationale = perms.any { perm ->
            ActivityCompat.shouldShowRequestPermissionRationale(activity, perm)
        }
        return !anyRationale
    }

    /**
     * 모든 필요한 블루투스 권한이 부여되었는지 확인한다.
     */
    fun hasAllPermissions(context: Context): Boolean {
        Log.i(TAG, "===== hasAllPermissions 시작 =====")
        val permissions = getRequiredPermissions()
        var allGranted = true
        permissions.forEach { perm ->
            val status = ContextCompat.checkSelfPermission(context, perm)
            val granted = status == PackageManager.PERMISSION_GRANTED
            Log.d(TAG, "  권한 확인: $perm = ${if (granted) "GRANTED" else "DENIED"}")
            if (!granted) allGranted = false
        }
        Log.i(TAG, "전체 권한 허용 여부: $allGranted")
        Log.i(TAG, "===== hasAllPermissions 완료 =====")
        return allGranted
    }
}
