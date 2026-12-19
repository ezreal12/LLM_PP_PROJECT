package com.emotionalchat.data.model

import com.emotionalchat.ui.DEFAULT_LLM_MAX_TOKENS
import com.emotionalchat.ui.DEFAULT_STT_SILENCE_THRESHOLD_MS
import com.emotionalchat.ui.DEFAULT_PROACTIVE_TALK_MIN_DELAY

/**
 * 앱에서 관리하는 설정값 모델.
 * 공유 인터페이스 계약서의 설정 key 목록과 일치한다.
 */
data class AppSettings(
    val openrouterApiKey: String = "",
    val openaiApiKey: String = "",
    val geminiApiKey: String = "",
    val ttsVoiceName: String = "Aoede",
    val llmModel: String = "openai/gpt-5-mini",
    val characterName: String = "",
    val userNickname: String = "",
    val ttsSpeed: Float = 1.0f,
    val silenceTimeout: Int = 60,
    val proactiveTalkEnabled: Boolean = true,
    val wifiSsid: String = "",
    val wifiPassword: String = "",
    // LLM 추가
    val llmTemperature: Float = 0.8f,
    val llmMaxTokens: Int = DEFAULT_LLM_MAX_TOKENS,
    // TTS 추가
    val ttsModel: String = "gemini-2.5-flash-preview-tts",
    val ttsDefaultStyle: String = "neutral",
    // STT
    val sttLanguage: String = "ko",
    val sttVadAggressiveness: Int = 2,
    val sttSilenceThresholdMs: Int = DEFAULT_STT_SILENCE_THRESHOLD_MS,
    val sttMaxRecordingSeconds: Int = 30,
    val whisperModel: String = "whisper-1",
    // 대화 추가
    val proactiveTalkMinDelay: Int = DEFAULT_PROACTIVE_TALK_MIN_DELAY,
    val proactiveTalkMaxDelay: Int = 120,
    val contextWindowSize: Int = 20,
    val memoryExtractionInterval: Int = 5,
    val evolutionInterval: Int = 10,
    // 마이크 소스 ("server" | "android")
    val micSource: String = "server"
) {
    fun toSettingPairs(): List<Pair<String, String>> = listOf(
        "openrouter_api_key" to openrouterApiKey,
        "openai_api_key" to openaiApiKey,
        "gemini_api_key" to geminiApiKey,
        "tts_voice_name" to ttsVoiceName,
        "llm_model" to llmModel,
        "character_name" to characterName,
        "user_nickname" to userNickname,
        "tts_speed" to ttsSpeed.toString(),
        "silence_timeout" to silenceTimeout.toString(),
        "proactive_talk_enabled" to proactiveTalkEnabled.toString(),
        "llm_temperature" to llmTemperature.toString(),
        "llm_max_tokens" to llmMaxTokens.toString(),
        "tts_model" to ttsModel,
        "tts_default_style" to ttsDefaultStyle,
        "stt_language" to sttLanguage,
        "stt_vad_aggressiveness" to sttVadAggressiveness.toString(),
        "stt_silence_threshold_ms" to sttSilenceThresholdMs.toString(),
        "stt_max_recording_seconds" to sttMaxRecordingSeconds.toString(),
        "whisper_model" to whisperModel,
        "proactive_talk_min_delay" to proactiveTalkMinDelay.toString(),
        "proactive_talk_max_delay" to proactiveTalkMaxDelay.toString(),
        "context_window_size" to contextWindowSize.toString(),
        "memory_extraction_interval" to memoryExtractionInterval.toString(),
        "evolution_interval" to evolutionInterval.toString(),
        "mic_source" to micSource
    )

    fun toMap(): Map<String, String> = mapOf(
        "wifi_ssid" to wifiSsid,
        "wifi_password" to wifiPassword,
        "character_name" to characterName,
        "user_nickname" to userNickname,
        "openrouter_api_key" to openrouterApiKey,
        "llm_model" to llmModel,
        "openai_api_key" to openaiApiKey,
        "gemini_api_key" to geminiApiKey,
        "tts_voice_name" to ttsVoiceName,
        "proactive_talk_enabled" to proactiveTalkEnabled.toString(),
        "silence_timeout" to silenceTimeout.toString(),
        "tts_speed" to ttsSpeed.toString(),
        "llm_temperature" to llmTemperature.toString(),
        "llm_max_tokens" to llmMaxTokens.toString(),
        "tts_model" to ttsModel,
        "tts_default_style" to ttsDefaultStyle,
        "stt_language" to sttLanguage,
        "stt_vad_aggressiveness" to sttVadAggressiveness.toString(),
        "stt_silence_threshold_ms" to sttSilenceThresholdMs.toString(),
        "stt_max_recording_seconds" to sttMaxRecordingSeconds.toString(),
        "whisper_model" to whisperModel,
        "proactive_talk_min_delay" to proactiveTalkMinDelay.toString(),
        "proactive_talk_max_delay" to proactiveTalkMaxDelay.toString(),
        "context_window_size" to contextWindowSize.toString(),
        "memory_extraction_interval" to memoryExtractionInterval.toString(),
        "evolution_interval" to evolutionInterval.toString(),
        "mic_source" to micSource
    )

    companion object {
        fun fromMap(map: Map<String, String>): AppSettings {
            val defaults = AppSettings()
            return AppSettings(
                openrouterApiKey = map["openrouter_api_key"] ?: defaults.openrouterApiKey,
                openaiApiKey = map["openai_api_key"] ?: defaults.openaiApiKey,
                geminiApiKey = map["gemini_api_key"] ?: defaults.geminiApiKey,
                ttsVoiceName = map["tts_voice_name"] ?: defaults.ttsVoiceName,
                llmModel = map["llm_model"] ?: defaults.llmModel,
                characterName = map["character_name"] ?: defaults.characterName,
                userNickname = map["user_nickname"] ?: defaults.userNickname,
                ttsSpeed = map["tts_speed"]?.toFloatOrNull() ?: defaults.ttsSpeed,
                silenceTimeout = map["silence_timeout"]?.toIntOrNull() ?: defaults.silenceTimeout,
                proactiveTalkEnabled = map["proactive_talk_enabled"]?.toBooleanStrictOrNull()
                    ?: defaults.proactiveTalkEnabled,
                wifiSsid = map["wifi_ssid"] ?: defaults.wifiSsid,
                wifiPassword = map["wifi_password"] ?: defaults.wifiPassword,
                llmTemperature = map["llm_temperature"]?.toFloatOrNull() ?: defaults.llmTemperature,
                llmMaxTokens = map["llm_max_tokens"]?.toIntOrNull() ?: defaults.llmMaxTokens,
                ttsModel = map["tts_model"] ?: defaults.ttsModel,
                ttsDefaultStyle = map["tts_default_style"] ?: defaults.ttsDefaultStyle,
                sttLanguage = map["stt_language"] ?: defaults.sttLanguage,
                sttVadAggressiveness = map["stt_vad_aggressiveness"]?.toIntOrNull() ?: defaults.sttVadAggressiveness,
                sttSilenceThresholdMs = map["stt_silence_threshold_ms"]?.toIntOrNull() ?: defaults.sttSilenceThresholdMs,
                sttMaxRecordingSeconds = map["stt_max_recording_seconds"]?.toIntOrNull() ?: defaults.sttMaxRecordingSeconds,
                whisperModel = map["whisper_model"] ?: defaults.whisperModel,
                proactiveTalkMinDelay = map["proactive_talk_min_delay"]?.toIntOrNull() ?: defaults.proactiveTalkMinDelay,
                proactiveTalkMaxDelay = map["proactive_talk_max_delay"]?.toIntOrNull() ?: defaults.proactiveTalkMaxDelay,
                contextWindowSize = map["context_window_size"]?.toIntOrNull() ?: defaults.contextWindowSize,
                memoryExtractionInterval = map["memory_extraction_interval"]?.toIntOrNull() ?: defaults.memoryExtractionInterval,
                evolutionInterval = map["evolution_interval"]?.toIntOrNull() ?: defaults.evolutionInterval,
                micSource = map["mic_source"] ?: defaults.micSource
            )
        }
    }
}
