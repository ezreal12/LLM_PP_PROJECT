package com.emotionalchat.data.model

/**
 * RPi 디바이스 상태 모델.
 */
data class DeviceStatus(
    val state: DeviceState = DeviceState.IDLE,
    val micEnabled: Boolean = false,
    val btConnected: Boolean = false
) {
    companion object {
        fun fromStatusMessage(state: String, mic: Boolean, bt: Boolean): DeviceStatus =
            DeviceStatus(
                state = DeviceState.fromString(state),
                micEnabled = mic,
                btConnected = bt
            )
    }
}

enum class DeviceState(val value: String) {
    IDLE("idle"),
    LISTENING("listening"),
    PROCESSING("processing"),
    THINKING("thinking"),
    SPEAKING("speaking"),
    ERROR("error");

    fun toDisplayText(): String = when (this) {
        IDLE -> "대기 중"
        LISTENING -> "듣는 중"
        PROCESSING -> "처리 중"
        THINKING -> "생각 중"
        SPEAKING -> "말하는 중"
        ERROR -> "오류"
    }

    companion object {
        fun fromString(value: String): DeviceState =
            entries.find { it.value == value.lowercase() } ?: IDLE
    }
}
