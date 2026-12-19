package com.emotionalchat.data.model

/**
 * 안드로이드 설정 화면의 LLM 모델 선택 드롭다운에 노출되는 모델 목록.
 *
 * supportsImage = true 인 모델만 채팅 이미지 업로드(Task B)와 호환된다.
 * 서버 측 비전 화이트리스트(`openai/gpt-5*`, `openai/gpt-4.1*` prefix)와 매칭되어야 한다.
 */
object LlmModelOptions {
    data class Option(
        val id: String,
        val label: String,
        val supportsImage: Boolean,
    )

    val ALL = listOf(
        Option("openai/gpt-5-mini",           "GPT-5 mini (추천, 이미지)",          true),
        Option("openai/gpt-4.1-mini",         "GPT-4.1 mini (1M ctx, 이미지)",     true),
        Option("openai/gpt-5-nano",           "GPT-5 nano (저렴, 이미지)",          true),
        Option("openai/gpt-4.1-nano",         "GPT-4.1 nano (저렴, 이미지)",       true),
        Option("openai/gpt-5",                "GPT-5 (플래그십, 이미지)",           true),
        Option("google/gemini-2.5-flash-lite", "Gemini 2.5 Flash Lite (텍스트)",   false),
    )

    fun findById(id: String): Option? = ALL.firstOrNull { it.id == id }
}
