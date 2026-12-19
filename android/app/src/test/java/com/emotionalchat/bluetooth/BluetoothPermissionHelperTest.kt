// BluetoothPermissionHelperTest.kt
package com.emotionalchat.bluetooth

import org.junit.Assert.*
import org.junit.Test

class BluetoothPermissionHelperTest {

    @Test
    fun `getRequiredPermissions returns BLUETOOTH_CONNECT and BLUETOOTH_SCAN for API 31+`() {
        // M1-A-01: neverForLocation 플래그 적용으로 API 31+에서는 FINE_LOCATION 불필요
        val permissions = BluetoothPermissionHelper.getRequiredPermissions(31)
        assertTrue(permissions.contains("android.permission.BLUETOOTH_CONNECT"))
        assertTrue(permissions.contains("android.permission.BLUETOOTH_SCAN"))
        assertFalse("API 31+에서는 FINE_LOCATION 불필요 (neverForLocation)", permissions.contains("android.permission.ACCESS_FINE_LOCATION"))
    }

    @Test
    fun `getRequiredPermissions returns ACCESS_FINE_LOCATION for API below 31`() {
        val permissions = BluetoothPermissionHelper.getRequiredPermissions(30)
        assertTrue(permissions.contains("android.permission.ACCESS_FINE_LOCATION"))
        assertFalse(permissions.contains("android.permission.BLUETOOTH_CONNECT"))
    }

    @Test
    fun `getRequiredPermissions returns non-empty for any API level`() {
        for (api in 26..35) {
            val permissions = BluetoothPermissionHelper.getRequiredPermissions(api)
            assertTrue("API $api should have permissions", permissions.isNotEmpty())
        }
    }
}
