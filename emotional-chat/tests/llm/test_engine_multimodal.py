"""LLMEngine 멀티모달 입력 단위 테스트 (Wave 4 D1)

검증 범위 (src/llm/engine.py):
- chat() 의 image_data_urls 분기:
  * None/빈 리스트 → HumanMessage(content=str)  (회귀 방지)
  * 1+장      → HumanMessage(content=list[dict] OpenAI vision parts)
- is_vision_model() 모델 ID prefix 매칭 (안드 LlmModelOptions와 짝)
- model_id 프로퍼티 노출

설계:
- 외부 OpenRouter는 호출하지 않음 — engine._llm.ainvoke 를 AsyncMock으로 교체
  (tests/unit/test_cost_integration_record.py 와 동일 패턴 — 회귀 위험 최소)
- ainvoke가 받은 messages 인자를 capture하여 마지막 HumanMessage의 content 형식 검증
- ResponseParser는 통과시켜도 무방하므로 [neutral] tag 형식 응답을 사용

상위 플랜: docs/plans/llm-default-and-image-upload-e2e-verification-plan-2026-04-27.md §7-1
"""
from __future__ import annotations

from typing import Any

import pytest
from unittest.mock import AsyncMock, MagicMock

from langchain_core.messages import HumanMessage, SystemMessage


# ============================================================================
# 헬퍼
# ============================================================================

def _make_lc_response(content: str = "[neutral] 안녕"):
    """LangChain ainvoke 응답을 모방한 객체."""
    resp = MagicMock()
    resp.content = content
    resp.response_metadata = {
        "finish_reason": "stop",
        "model_name": "openai/gpt-5-mini",
        "token_usage": {"prompt_tokens": 10, "completion_tokens": 5},
        "id": "gen-test",
    }
    resp.usage_metadata = {
        "input_tokens": 10,
        "output_tokens": 5,
        "total_tokens": 15,
    }
    return resp


def _make_engine(model: str = "openai/gpt-5-mini"):
    """외부 호출이 일어나지 않도록 ainvoke만 모킹된 LLMEngine 생성."""
    from src.llm.engine import LLMEngine

    config = {
        "api_keys": {"openrouter": "fake-key"},
        "llm": {"model": model, "temperature": 0.7, "max_tokens": 100},
    }
    engine = LLMEngine(config, cost_tracker=None)
    fake_llm = MagicMock()
    fake_llm.ainvoke = AsyncMock(return_value=_make_lc_response())
    engine._llm = fake_llm
    return engine, fake_llm


def _last_human_message(messages: list[Any]) -> HumanMessage:
    """ainvoke에 전달된 messages 리스트에서 마지막 HumanMessage 추출."""
    humans = [m for m in messages if isinstance(m, HumanMessage)]
    assert humans, f"HumanMessage 없음: {messages}"
    return humans[-1]


# ============================================================================
# 케이스 1: image_data_urls=None — content는 str (회귀 방지)
# ============================================================================

class TestChatTextOnlyContentIsString:
    async def test_no_image_uses_string_content(self):
        engine, fake_llm = _make_engine()
        await engine.chat(
            user_message="안녕하세요",
            system_prompt="너는 친구야",
            history=[],
        )
        fake_llm.ainvoke.assert_awaited_once()
        sent_messages = fake_llm.ainvoke.await_args[0][0]
        # 첫 메시지는 SystemMessage
        assert isinstance(sent_messages[0], SystemMessage)
        last_human = _last_human_message(sent_messages)
        assert isinstance(last_human.content, str), \
            f"image_data_urls 미전달 시 content는 str이어야 함 (실제: {type(last_human.content)})"
        assert last_human.content == "안녕하세요"

    async def test_empty_image_list_uses_string_content(self):
        engine, fake_llm = _make_engine()
        await engine.chat(
            user_message="hello",
            system_prompt="sys",
            history=[],
            image_data_urls=[],
        )
        sent_messages = fake_llm.ainvoke.await_args[0][0]
        last_human = _last_human_message(sent_messages)
        # 빈 리스트는 falsy → 텍스트 전용 분기로 들어가야 함
        assert isinstance(last_human.content, str)
        assert last_human.content == "hello"


# ============================================================================
# 케이스 2: image_data_urls=[1장] — content는 list[dict] (OpenAI vision parts)
# ============================================================================

class TestChatMultimodalContentIsListOfParts:
    async def test_single_image_builds_text_then_image_parts(self):
        engine, fake_llm = _make_engine()
        data_url = "data:image/jpeg;base64,/9j/4AAQSkZJRg=="
        await engine.chat(
            user_message="이 사진 봐줘",
            system_prompt="sys",
            history=[],
            image_data_urls=[data_url],
        )
        sent_messages = fake_llm.ainvoke.await_args[0][0]
        last_human = _last_human_message(sent_messages)
        assert isinstance(last_human.content, list), \
            f"이미지 포함 시 content는 list여야 함 (실제: {type(last_human.content)})"
        parts = last_human.content
        assert len(parts) == 2, f"text + image_url 2개 part 기대, got {len(parts)}: {parts}"

        # 첫 part: text
        assert parts[0]["type"] == "text"
        assert parts[0]["text"] == "이 사진 봐줘"

        # 두 번째 part: image_url with detail=low
        assert parts[1]["type"] == "image_url"
        img = parts[1]["image_url"]
        assert img["url"] == data_url
        assert img.get("detail") == "low"


# ============================================================================
# 케이스 3-9: is_vision_model() 모델 ID 매칭
# ============================================================================

class TestIsVisionModel:
    """OpenAI gpt-5 / gpt-4.1 prefix만 True, 그 외는 False."""

    def test_openai_gpt_5_mini_is_vision(self):
        from src.llm.engine import is_vision_model
        assert is_vision_model("openai/gpt-5-mini") is True

    def test_openai_gpt_5_is_vision(self):
        from src.llm.engine import is_vision_model
        assert is_vision_model("openai/gpt-5") is True

    def test_openai_gpt_4_1_mini_is_vision(self):
        from src.llm.engine import is_vision_model
        assert is_vision_model("openai/gpt-4.1-mini") is True

    def test_openai_gpt_4_1_nano_is_vision(self):
        from src.llm.engine import is_vision_model
        assert is_vision_model("openai/gpt-4.1-nano") is True

    def test_openai_gpt_5_nano_is_vision(self):
        from src.llm.engine import is_vision_model
        assert is_vision_model("openai/gpt-5-nano") is True

    def test_gemini_flash_lite_is_not_vision(self):
        from src.llm.engine import is_vision_model
        assert is_vision_model("google/gemini-2.5-flash-lite") is False

    def test_empty_string_returns_false(self):
        from src.llm.engine import is_vision_model
        assert is_vision_model("") is False

    def test_none_returns_false_without_typeerror(self):
        from src.llm.engine import is_vision_model
        # None을 넘겨도 TypeError 없이 False를 반환해야 (안드 클라가 model 미설정 시 보호)
        assert is_vision_model(None) is False  # type: ignore[arg-type]


# ============================================================================
# 케이스 10: model_id 프로퍼티
# ============================================================================

class TestEngineModelIdProperty:
    def test_model_id_returns_internal_model(self):
        engine, _ = _make_engine(model="openai/gpt-5-mini")
        assert engine.model_id == "openai/gpt-5-mini"

    def test_model_id_reflects_update_model(self):
        engine, _ = _make_engine(model="openai/gpt-5-mini")
        # update_model이 _create_llm을 다시 호출하지만, 본 테스트의 관심사는
        # _model 프로퍼티 노출 여부이므로 ChatOpenAI 인스턴스 차이는 무관.
        engine.update_model("openai/gpt-4.1-nano")
        assert engine.model_id == "openai/gpt-4.1-nano"
