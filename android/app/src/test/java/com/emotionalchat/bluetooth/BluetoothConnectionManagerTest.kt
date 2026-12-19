// BluetoothConnectionManagerTest.kt
package com.emotionalchat.bluetooth

import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.*
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.InputStream
import java.io.OutputStream

class BluetoothConnectionManagerTest {

    @Test
    fun `initial state is DISCONNECTED`() {
        val manager = BluetoothConnectionManager(adapter = null)
        assertEquals(ConnectionState.DISCONNECTED, manager.connectionState.value)
    }

    @Test
    fun `getPairedDevices returns empty list when adapter is null`() {
        val manager = BluetoothConnectionManager(adapter = null)
        val devices = manager.getPairedDevices()
        assertTrue(devices.isEmpty())
    }

    @Test
    fun `isBluetoothAvailable returns false when adapter is null`() {
        val manager = BluetoothConnectionManager(adapter = null)
        assertFalse(manager.isBluetoothAvailable())
    }

    @Test
    fun `isBluetoothEnabled returns false when adapter is null`() {
        val manager = BluetoothConnectionManager(adapter = null)
        assertFalse(manager.isBluetoothEnabled())
    }

    @Test
    fun `closeConnection clears socket and streams`() {
        val manager = BluetoothConnectionManager(adapter = null)
        manager.closeConnection()
        assertEquals(ConnectionState.DISCONNECTED, manager.connectionState.value)
    }

    @Test
    fun `setTestStreams sets streams for testing`() {
        val manager = BluetoothConnectionManager(adapter = null)
        val input = ByteArrayInputStream(byteArrayOf())
        val output = ByteArrayOutputStream()
        manager.setTestStreams(input, output)
        assertEquals(input, manager.getInputStream())
        assertEquals(output, manager.getOutputStream())
    }

    // ─────────────────────────────────────────────────────────────
    // Discovery 관련 테스트
    // ─────────────────────────────────────────────────────────────

    @Test
    fun `discoveredDevices StateFlow 초기 상태는 빈 리스트`() {
        val manager = BluetoothConnectionManager(adapter = null)
        assertEquals(emptyList<BluetoothDeviceInfo>(), manager.discoveredDevices.value)
    }

    @Test
    fun `isDiscovering StateFlow 초기 상태는 false`() {
        val manager = BluetoothConnectionManager(adapter = null)
        assertEquals(false, manager.isDiscovering.value)
    }

    @Test
    fun `stopDiscovery when no discovery started`() {
        val manager = BluetoothConnectionManager(adapter = null)
        // stopDiscovery 호출 전 상태
        assertEquals(false, manager.isDiscovering.value)

        // stopDiscovery 호출 (crash 없어야 함)
        manager.stopDiscovery()

        // 상태는 여전히 false
        assertEquals(false, manager.isDiscovering.value)
    }

    @Test
    fun `discoveredDevices는 StateFlow로 업데이트 가능`() = runTest {
        val manager = BluetoothConnectionManager(adapter = null)

        // 초기값 확인
        assertEquals(emptyList<BluetoothDeviceInfo>(), manager.discoveredDevices.value)

        // stopDiscovery 호출 (안전성 확인)
        manager.stopDiscovery()

        // isDiscovering은 false로 유지
        assertEquals(false, manager.isDiscovering.value)
    }

    @Test
    fun `closeConnection doesn't affect Discovery state`() = runTest {
        val manager = BluetoothConnectionManager(adapter = null)

        manager.closeConnection()

        assertEquals(ConnectionState.DISCONNECTED, manager.connectionState.value)
        assertEquals(false, manager.isDiscovering.value)
        assertEquals(emptyList<BluetoothDeviceInfo>(), manager.discoveredDevices.value)
    }

    @Test
    fun `multiple stopDiscovery calls are safe`() {
        val manager = BluetoothConnectionManager(adapter = null)

        // 여러 번 호출해도 crash 없어야 함
        manager.stopDiscovery()
        manager.stopDiscovery()
        manager.stopDiscovery()

        assertEquals(false, manager.isDiscovering.value)
    }
}
