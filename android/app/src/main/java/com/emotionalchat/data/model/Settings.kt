package com.emotionalchat.data.model

/**
 * RPi로부터 수신한 settings_response의 간단한 래퍼.
 */
data class Settings(
    val values: Map<String, String> = emptyMap()
)
