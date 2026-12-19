# 서브팀 C: LLM/Memory 구현 계획서

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** OpenRouter LLM 연동, 프롬프트 빌더, 응답 파서, 단기/장기 메모리, 사용자 프로필 관리를 구현한다.

**담당 파일:**
- `emotional-chat/src/llm/__init__.py`
- `emotional-chat/src/llm/engine.py`
- `emotional-chat/src/llm/prompts.py`
- `emotional-chat/src/llm/response_parser.py`
- `emotional-chat/src/memory/__init__.py`
- `emotional-chat/src/memory/short_term.py`
- `emotional-chat/src/memory/long_term.py`
- `emotional-chat/src/memory/user_profile.py`

**Mock 전략:**
- config: dict 직접 주입
- OpenRouter API: Mock 응답 (실제 API 호출 안 함)
- SQLite: 임시 DB 파일 사용 (실제 SQLite, 테스트 후 삭제)
- character/persona: dict 직접 주입

---

### Task 1: 프로젝트 구조 설정

**Files:**
- Create: `emotional-chat/src/llm/__init__.py`
- Create: `emotional-chat/src/memory/__init__.py`

**Step 1: 디렉토리 및 __init__.py 생성**

```bash
mkdir -p emotional-chat/src/llm emotional-chat/src/memory
```

Create: `emotional-chat/src/llm/__init__.py`
```python
from src.llm.engine import LLMEngine
from src.llm.prompts import PromptBuilder
from src.llm.response_parser import ResponseParser

__all__ = ["LLMEngine", "PromptBuilder", "ResponseParser"]
```

Create: `emotional-chat/src/memory/__init__.py`
```python
from src.memory.short_term import ShortTermMemory
from src.memory.long_term import LongTermMemory
from src.memory.user_profile import UserProfileManager

__all__ = ["ShortTermMemory", "LongTermMemory", "UserProfileManager"]
```

**Step 2: Commit**

```bash
git add emotional-chat/src/llm/ emotional-chat/src/memory/
git commit -m "chore: LLM/Memory 모듈 구조 설정 (서브팀 C)"
```

---

### Task 2: ResponseParser - LLM 응답 JSON 파싱

**Files:**
- Create: `emotional-chat/src/llm/response_parser.py`
- Create: `emotional-chat/tests/test_response_parser.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_response_parser.py`
```python
"""ResponseParser 테스트 - LLM 응답 JSON 파싱"""
import pytest
from src.llm.response_parser import ResponseParser, LLMResponse


class TestResponseParserValid:
    """유효한 JSON 응답 파싱 테스트"""

    def test_parse_valid_json(self):
        """유효한 JSON 응답을 파싱한다"""
        parser = ResponseParser()
        raw = '{"text": "안녕!", "emotion": "happy", "voice_settings": {"pitch_variance": 1.3, "speed": 1.1}}'
        result = parser.parse(raw)
        assert isinstance(result, LLMResponse)
        assert result.text == "안녕!"
        assert result.emotion == "happy"
        assert result.voice_settings["pitch_variance"] == 1.3
        assert result.voice_settings["speed"] == 1.1

    def test_parse_minimal_json(self):
        """text만 있는 JSON도 파싱한다"""
        parser = ResponseParser()
        raw = '{"text": "반가워~"}'
        result = parser.parse(raw)
        assert result.text == "반가워~"
        assert result.emotion == "neutral"  # 기본값
        assert result.voice_settings == {"pitch_variance": 1.0, "speed": 1.0}

    def test_parse_json_in_markdown(self):
        """마크다운 코드 블록 안의 JSON도 파싱한다"""
        parser = ResponseParser()
        raw = '```json\n{"text": "테스트", "emotion": "sad"}\n```'
        result = parser.parse(raw)
        assert result.text == "테스트"
        assert result.emotion == "sad"


class TestResponseParserInvalid:
    """유효하지 않은 응답 파싱 테스트"""

    def test_parse_plain_text(self):
        """일반 텍스트를 text로 변환한다"""
        parser = ResponseParser()
        raw = "그냥 일반 텍스트 응답입니다."
        result = parser.parse(raw)
        assert result.text == "그냥 일반 텍스트 응답입니다."
        assert result.emotion == "neutral"

    def test_parse_empty_string(self):
        """빈 문자열은 기본 응답을 반환한다"""
        parser = ResponseParser()
        result = parser.parse("")
        assert result.text == ""
        assert result.emotion == "neutral"

    def test_parse_invalid_json(self):
        """잘못된 JSON은 텍스트로 처리한다"""
        parser = ResponseParser()
        raw = '{"text": "미완성 JSON'
        result = parser.parse(raw)
        assert result.text == raw
        assert result.emotion == "neutral"

    def test_parse_invalid_emotion(self):
        """유효하지 않은 emotion은 neutral로 대체한다"""
        parser = ResponseParser()
        raw = '{"text": "테스트", "emotion": "invalid_emotion"}'
        result = parser.parse(raw)
        assert result.emotion == "neutral"


class TestLLMResponse:
    """LLMResponse 데이터 클래스 테스트"""

    def test_to_dict(self):
        """LLMResponse를 dict로 변환한다"""
        resp = LLMResponse(text="안녕", emotion="happy", voice_settings={"pitch_variance": 1.2, "speed": 1.0})
        d = resp.to_dict()
        assert d["text"] == "안녕"
        assert d["emotion"] == "happy"
        assert d["voice_settings"]["pitch_variance"] == 1.2

    def test_to_bt_message(self):
        """BT chat_response 메시지 형식으로 변환한다"""
        resp = LLMResponse(text="반가워~", emotion="happy", voice_settings={"pitch_variance": 1.0, "speed": 1.0})
        msg = resp.to_bt_message()
        assert msg["type"] == "chat_response"
        assert msg["text"] == "반가워~"
        assert msg["emotion"] == "happy"
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_response_parser.py -v`
Expected: FAIL (ImportError)

**Step 3: 최소 구현**

Create: `emotional-chat/src/llm/response_parser.py`
```python
"""LLM 응답 파서

LLM이 반환한 텍스트를 파싱하여 text, emotion, voice_settings를 추출한다.
JSON 형식이 아닌 경우에도 안전하게 처리한다.
"""
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)

VALID_EMOTIONS = {"neutral", "happy", "sad", "angry", "surprised", "worried"}
DEFAULT_VOICE_SETTINGS = {"pitch_variance": 1.0, "speed": 1.0}


@dataclass
class LLMResponse:
    """LLM 응답 데이터"""

    text: str
    emotion: str = "neutral"
    voice_settings: dict = field(default_factory=lambda: DEFAULT_VOICE_SETTINGS.copy())

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "emotion": self.emotion,
            "voice_settings": self.voice_settings,
        }

    def to_bt_message(self) -> dict:
        """BT chat_response 메시지 형식"""
        return {
            "type": "chat_response",
            "text": self.text,
            "emotion": self.emotion,
        }


class ResponseParser:
    """LLM 응답 파서"""

    def parse(self, raw: str) -> LLMResponse:
        """LLM 응답 텍스트를 파싱

        Args:
            raw: LLM이 반환한 원본 텍스트

        Returns:
            LLMResponse 객체
        """
        if not raw:
            return LLMResponse(text="", emotion="neutral")

        # 마크다운 코드 블록 내 JSON 추출 시도
        json_str = self._extract_json(raw)
        if json_str:
            try:
                data = json.loads(json_str)
                return self._from_dict(data)
            except json.JSONDecodeError:
                pass

        # 직접 JSON 파싱 시도
        try:
            data = json.loads(raw)
            return self._from_dict(data)
        except json.JSONDecodeError:
            pass

        # JSON이 아닌 경우 일반 텍스트로 처리
        logger.debug("JSON 파싱 실패, 일반 텍스트로 처리: %s", raw[:50])
        return LLMResponse(text=raw, emotion="neutral")

    def _extract_json(self, text: str) -> Optional[str]:
        """마크다운 코드 블록에서 JSON 추출"""
        pattern = r"```(?:json)?\s*\n?(.*?)\n?```"
        match = re.search(pattern, text, re.DOTALL)
        if match:
            return match.group(1).strip()
        return None

    def _from_dict(self, data: dict) -> LLMResponse:
        """dict에서 LLMResponse 생성"""
        text = data.get("text", "")
        emotion = data.get("emotion", "neutral")
        if emotion not in VALID_EMOTIONS:
            logger.warning("유효하지 않은 emotion: %s -> neutral", emotion)
            emotion = "neutral"

        voice_settings = data.get("voice_settings", DEFAULT_VOICE_SETTINGS.copy())
        if not isinstance(voice_settings, dict):
            voice_settings = DEFAULT_VOICE_SETTINGS.copy()

        return LLMResponse(
            text=text,
            emotion=emotion,
            voice_settings=voice_settings,
        )
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_response_parser.py -v`
Expected: 9 passed

**Step 5: Commit**

```bash
git add emotional-chat/src/llm/response_parser.py emotional-chat/tests/test_response_parser.py
git commit -m "feat: ResponseParser LLM 응답 JSON 파싱 구현"
```

---

### Task 3: PromptBuilder - 시스템 프롬프트 조합

**Files:**
- Create: `emotional-chat/src/llm/prompts.py`
- Create: `emotional-chat/tests/test_prompts.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_prompts.py`
```python
"""PromptBuilder 테스트 - 시스템 프롬프트 조합"""
import pytest
from src.llm.prompts import PromptBuilder


@pytest.fixture
def character_data():
    return {
        "name": "미유",
        "traits": {"warmth": 0.7, "energy": 0.8, "humor": 0.6, "empathy": 0.9, "curiosity": 0.5, "assertiveness": 0.3},
        "speech_style": {"formality": 0.3, "verbosity": 0.4, "emotionality": 0.8},
        "interests": ["음악", "그림"],
        "quirks": ["자주 웃음"],
    }


@pytest.fixture
def persona_data():
    return {
        "identity": "밝고 상냥한 소녀",
        "background": "어딘가에서 온 신비로운 존재",
        "relationship_with_user": "친한 친구",
        "emotional_baseline": "happy",
        "catchphrases": ["에헤헤~", "그치그치?"],
    }


@pytest.fixture
def user_profile():
    return {
        "nickname": "철수",
        "known_facts": ["프로그래머", "고양이를 좋아함"],
    }


@pytest.fixture
def memories():
    return [
        {"content": "철수는 오늘 회사에서 힘든 하루를 보냈다", "importance": 0.8},
        {"content": "철수는 고양이 이름이 나비라고 했다", "importance": 0.7},
    ]


class TestPromptBuilderSystem:
    """시스템 프롬프트 빌드 테스트"""

    def test_build_system_prompt(self, character_data, persona_data, user_profile, memories):
        """시스템 프롬프트를 조합한다"""
        builder = PromptBuilder()
        prompt = builder.build_system_prompt(character_data, persona_data, user_profile, memories)

        assert "미유" in prompt
        assert "밝고 상냥한 소녀" in prompt
        assert "철수" in prompt
        assert "고양이" in prompt
        assert "JSON" in prompt

    def test_build_with_empty_data(self):
        """빈 데이터로도 프롬프트를 빌드한다"""
        builder = PromptBuilder()
        prompt = builder.build_system_prompt({}, {}, {}, [])
        assert isinstance(prompt, str)
        assert len(prompt) > 0

    def test_build_includes_response_format(self, character_data, persona_data, user_profile, memories):
        """응답 형식 지시가 포함된다"""
        builder = PromptBuilder()
        prompt = builder.build_system_prompt(character_data, persona_data, user_profile, memories)
        assert "emotion" in prompt
        assert "text" in prompt


class TestPromptBuilderEvolution:
    """진화 분석 프롬프트 빌드 테스트"""

    def test_build_evolution_prompt(self, character_data, persona_data):
        """진화 분석 프롬프트를 빌드한다"""
        builder = PromptBuilder()
        conversation = [
            {"role": "user", "content": "오늘 너무 웃긴 일이 있었어"},
            {"role": "assistant", "content": "진짜? 뭔데뭔데? 알려줘!"},
        ]
        prompt = builder.build_evolution_prompt(character_data, persona_data, conversation)
        assert "trait" in prompt.lower() or "성격" in prompt
        assert "0.03" in prompt or "변화" in prompt


class TestPromptBuilderMemoryExtraction:
    """기억 추출 프롬프트 빌드 테스트"""

    def test_build_memory_extraction_prompt(self):
        """기억 추출 프롬프트를 빌드한다"""
        builder = PromptBuilder()
        conversation = [
            {"role": "user", "content": "나 고양이 이름 나비로 지었어"},
            {"role": "assistant", "content": "나비! 예쁜 이름이다~"},
        ]
        prompt = builder.build_memory_extraction_prompt(conversation)
        assert "기억" in prompt or "정보" in prompt


class TestPromptBuilderProactive:
    """선제 대화 프롬프트 빌드 테스트"""

    def test_build_proactive_prompt(self, character_data, persona_data):
        """선제 대화 프롬프트를 빌드한다"""
        builder = PromptBuilder()
        prompt = builder.build_proactive_prompt(
            character_data, persona_data,
            elapsed_seconds=120,
            recent_summary="고양이에 대해 이야기했다",
        )
        assert "120" in prompt or "침묵" in prompt
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_prompts.py -v`
Expected: FAIL (ImportError)

**Step 3: 최소 구현**

Create: `emotional-chat/src/llm/prompts.py`
```python
"""프롬프트 빌더

캐릭터, 페르소나, 사용자 프로필, 기억을 조합하여 LLM 시스템 프롬프트를 생성한다.
"""
import json
import logging
from typing import Any

logger = logging.getLogger(__name__)


class PromptBuilder:
    """LLM 프롬프트 빌더"""

    def build_system_prompt(
        self,
        character: dict,
        persona: dict,
        user_profile: dict,
        memories: list[dict],
    ) -> str:
        """시스템 프롬프트 조합"""
        parts = []

        # 캐릭터 정보
        parts.append(self._build_character_section(character))

        # 페르소나
        parts.append(self._build_persona_section(persona))

        # 사용자 정보
        parts.append(self._build_user_section(user_profile))

        # 관련 기억
        if memories:
            parts.append(self._build_memories_section(memories))

        # 대화 규칙 및 응답 형식
        parts.append(self._build_rules_section())

        return "\n\n".join(parts)

    def _build_character_section(self, character: dict) -> str:
        name = character.get("name", "캐릭터")
        traits = character.get("traits", {})
        style = character.get("speech_style", {})
        interests = character.get("interests", [])
        quirks = character.get("quirks", [])

        trait_desc = ", ".join(f"{k}: {v}" for k, v in traits.items()) if traits else "미설정"
        style_desc = ", ".join(f"{k}: {v}" for k, v in style.items()) if style else "미설정"

        section = f"""# 캐릭터 정보
이름: {name}
성격 특성 (0.0~1.0): {trait_desc}
말투 스타일 (0.0~1.0): {style_desc}"""

        if interests:
            section += f"\n관심사: {', '.join(interests)}"
        if quirks:
            section += f"\n특이 습관: {', '.join(quirks)}"
        return section

    def _build_persona_section(self, persona: dict) -> str:
        identity = persona.get("identity", "")
        background = persona.get("background", "")
        relationship = persona.get("relationship_with_user", "")
        catchphrases = persona.get("catchphrases", [])

        section = "# 페르소나"
        if identity:
            section += f"\n정체성: {identity}"
        if background:
            section += f"\n배경: {background}"
        if relationship:
            section += f"\n사용자와의 관계: {relationship}"
        if catchphrases:
            section += f"\n자주 쓰는 표현: {', '.join(catchphrases)}"
        return section

    def _build_user_section(self, user_profile: dict) -> str:
        nickname = user_profile.get("nickname", "사용자")
        known_facts = user_profile.get("known_facts", [])

        section = f"# 사용자 정보\n이름: {nickname}"
        if known_facts:
            section += f"\n알려진 정보: {', '.join(known_facts)}"
        return section

    def _build_memories_section(self, memories: list[dict]) -> str:
        section = "# 관련 기억"
        for mem in memories[:10]:  # 최대 10개
            content = mem.get("content", "")
            importance = mem.get("importance", 0.5)
            section += f"\n- [{importance:.1f}] {content}"
        return section

    def _build_rules_section(self) -> str:
        return """# 대화 규칙
- 한국어로만 대화한다
- 감정을 풍부하게 표현한다
- 사용자의 감정에 공감한다
- 응답은 1-3문장으로 짧고 자연스럽게
- 캐릭터의 성격과 말투에 맞게 응답한다

# 응답 형식 (반드시 JSON)
{"text": "대화 내용", "emotion": "neutral|happy|sad|angry|surprised|worried", "voice_settings": {"pitch_variance": 1.0, "speed": 1.0}}

감정에 따라 voice_settings를 조절하라:
- happy: pitch_variance 1.2~1.4, speed 1.0~1.2
- sad: pitch_variance 0.7~0.9, speed 0.8~0.9
- angry: pitch_variance 1.1~1.3, speed 1.1~1.3
- surprised: pitch_variance 1.3~1.5, speed 1.1~1.2
- worried: pitch_variance 0.8~1.0, speed 0.9~1.0
- neutral: pitch_variance 1.0, speed 1.0"""

    def build_evolution_prompt(
        self, character: dict, persona: dict, conversation: list[dict]
    ) -> str:
        """캐릭터 진화 분석 프롬프트"""
        conv_text = "\n".join(
            f"{'사용자' if m['role'] == 'user' else '캐릭터'}: {m['content']}"
            for m in conversation
        )

        return f"""현재 캐릭터 성격:
{json.dumps(character.get("traits", {}), ensure_ascii=False, indent=2)}

현재 페르소나:
{json.dumps({k: v for k, v in persona.items() if k != "evolution_log"}, ensure_ascii=False, indent=2)}

최근 대화:
{conv_text}

위 대화를 분석하여 캐릭터 성격의 변화를 제안해주세요.
규칙:
1. 각 trait 변화는 최대 ±0.03
2. 사용자와의 상호작용에 기반한 자연스러운 변화만
3. 급격한 변화는 금지
4. 반드시 아래 JSON 형식으로만 응답

응답 형식:
{{"trait_changes": {{"warmth": 0.01, "humor": -0.01}}, "new_interests": [], "new_quirks": [], "persona_updates": {{}}}}"""

    def build_memory_extraction_prompt(self, conversation: list[dict]) -> str:
        """대화에서 기억할 만한 정보를 추출하는 프롬프트"""
        conv_text = "\n".join(
            f"{'사용자' if m['role'] == 'user' else '캐릭터'}: {m['content']}"
            for m in conversation
        )

        return f"""아래 대화에서 기억해둘 만한 중요한 정보를 추출해주세요.

대화:
{conv_text}

규칙:
1. 사용자에 대한 사실 정보 (이름, 취미, 직업, 가족 등)
2. 사용자의 감정 상태나 중요한 경험
3. 대화의 핵심 주제 요약
4. 각 정보의 중요도를 0.0~1.0으로 평가

반드시 아래 JSON 형식으로만 응답:
{{"memories": [{{"category": "fact|preference|event|summary", "content": "내용", "importance": 0.7}}]}}"""

    def build_proactive_prompt(
        self,
        character: dict,
        persona: dict,
        elapsed_seconds: int,
        recent_summary: str,
    ) -> str:
        """선제 대화 프롬프트"""
        name = character.get("name", "캐릭터")
        return f"""사용자가 {elapsed_seconds}초 동안 아무 말이 없습니다.
{name}(으)로서 자연스럽게 먼저 말을 걸어주세요.

최근 대화 요약: {recent_summary if recent_summary else "없음"}

규칙:
- 자연스럽고 부담 없는 대화 시작
- 캐릭터의 성격에 맞게
- 1-2문장으로 짧게

반드시 JSON 형식으로 응답:
{{"text": "대화 내용", "emotion": "neutral|happy|sad|angry|surprised|worried", "voice_settings": {{"pitch_variance": 1.0, "speed": 1.0}}}}"""
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_prompts.py -v`
Expected: 6 passed

**Step 5: Commit**

```bash
git add emotional-chat/src/llm/prompts.py emotional-chat/tests/test_prompts.py
git commit -m "feat: PromptBuilder 시스템 프롬프트 조합 구현"
```

---

### Task 4: LLMEngine - OpenRouter LLM 연동

**Files:**
- Create: `emotional-chat/src/llm/engine.py`
- Create: `emotional-chat/tests/test_llm_engine.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_llm_engine.py`
```python
"""LLMEngine 테스트 - OpenRouter LLM 연동"""
import pytest
from unittest.mock import patch, MagicMock, AsyncMock
from src.llm.engine import LLMEngine
from src.llm.response_parser import LLMResponse


@pytest.fixture
def llm_config():
    return {
        "api_keys": {"openrouter": "sk-or-test-key"},
        "llm": {"model": "anthropic/claude-3-haiku", "temperature": 0.8, "max_tokens": 500},
    }


class TestLLMEngineInit:
    """LLMEngine 초기화 테스트"""

    def test_create_engine(self, llm_config):
        """LLMEngine을 생성할 수 있다"""
        with patch("src.llm.engine.ChatOpenAI"):
            engine = LLMEngine(llm_config)
            assert engine is not None

    def test_no_api_key_raises(self):
        """API 키가 없으면 ValueError 발생"""
        config = {"api_keys": {"openrouter": ""}, "llm": {"model": "test"}}
        with pytest.raises(ValueError, match="OpenRouter API 키"):
            LLMEngine(config)


class TestLLMEngineChat:
    """대화 생성 테스트"""

    @pytest.mark.asyncio
    async def test_chat_returns_response(self, llm_config):
        """대화 요청이 LLMResponse를 반환한다"""
        with patch("src.llm.engine.ChatOpenAI") as MockLLM:
            mock_llm = MagicMock()
            mock_msg = MagicMock()
            mock_msg.content = '{"text": "안녕!", "emotion": "happy", "voice_settings": {"pitch_variance": 1.2, "speed": 1.0}}'
            mock_llm.ainvoke = AsyncMock(return_value=mock_msg)
            MockLLM.return_value = mock_llm

            engine = LLMEngine(llm_config)
            result = await engine.chat(
                user_message="안녕?",
                system_prompt="테스트 프롬프트",
                history=[],
            )

        assert isinstance(result, LLMResponse)
        assert result.text == "안녕!"
        assert result.emotion == "happy"

    @pytest.mark.asyncio
    async def test_chat_with_history(self, llm_config):
        """대화 히스토리를 포함하여 요청한다"""
        with patch("src.llm.engine.ChatOpenAI") as MockLLM:
            mock_llm = MagicMock()
            mock_msg = MagicMock()
            mock_msg.content = '{"text": "맞아!", "emotion": "neutral", "voice_settings": {"pitch_variance": 1.0, "speed": 1.0}}'
            mock_llm.ainvoke = AsyncMock(return_value=mock_msg)
            MockLLM.return_value = mock_llm

            engine = LLMEngine(llm_config)
            history = [
                {"role": "user", "content": "이전 대화"},
                {"role": "assistant", "content": "이전 응답"},
            ]
            result = await engine.chat(
                user_message="그렇지?",
                system_prompt="프롬프트",
                history=history,
            )

        assert result.text == "맞아!"

    @pytest.mark.asyncio
    async def test_chat_api_error(self, llm_config):
        """API 오류 시 기본 응답을 반환한다"""
        with patch("src.llm.engine.ChatOpenAI") as MockLLM:
            mock_llm = MagicMock()
            mock_llm.ainvoke = AsyncMock(side_effect=Exception("API 오류"))
            MockLLM.return_value = mock_llm

            engine = LLMEngine(llm_config)
            result = await engine.chat(
                user_message="테스트",
                system_prompt="프롬프트",
                history=[],
            )

        assert isinstance(result, LLMResponse)
        assert result.emotion == "neutral"
        # 에러 시에도 text가 있어야 함 (기본 에러 메시지)

    @pytest.mark.asyncio
    async def test_update_model(self, llm_config):
        """모델을 동적으로 변경한다"""
        with patch("src.llm.engine.ChatOpenAI") as MockLLM:
            engine = LLMEngine(llm_config)
            engine.update_model("openai/gpt-4o-mini")
            # ChatOpenAI가 두 번 호출됨 (초기화 + 업데이트)
            assert MockLLM.call_count == 2
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_llm_engine.py -v`
Expected: FAIL (ImportError)

**Step 3: 최소 구현**

Create: `emotional-chat/src/llm/engine.py`
```python
"""LLM 대화 엔진 (OpenRouter 연동)

OpenRouter API를 통해 LLM과 대화를 생성한다.
LangChain ChatOpenAI를 사용하여 OpenRouter의 OpenAI 호환 API에 연결한다.
"""
import asyncio
import logging
from typing import Optional

from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

from src.llm.response_parser import ResponseParser, LLMResponse

logger = logging.getLogger(__name__)

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


class LLMEngine:
    """OpenRouter 기반 LLM 대화 엔진

    Args:
        config: {"api_keys": {"openrouter": str}, "llm": {"model": str, "temperature": float, "max_tokens": int}}
    """

    def __init__(self, config: dict) -> None:
        api_key = config.get("api_keys", {}).get("openrouter", "")
        if not api_key:
            raise ValueError("OpenRouter API 키가 설정되지 않았습니다")

        self._api_key = api_key
        llm_config = config.get("llm", {})
        self._model = llm_config.get("model", "anthropic/claude-3-haiku")
        self._temperature = llm_config.get("temperature", 0.8)
        self._max_tokens = llm_config.get("max_tokens", 500)

        self._llm = self._create_llm()
        self._parser = ResponseParser()
        logger.info("LLMEngine 초기화 완료 (model=%s)", self._model)

    def _create_llm(self) -> ChatOpenAI:
        """ChatOpenAI 인스턴스 생성"""
        return ChatOpenAI(
            model=self._model,
            openai_api_key=self._api_key,
            openai_api_base=OPENROUTER_BASE_URL,
            temperature=self._temperature,
            max_tokens=self._max_tokens,
        )

    def update_model(self, model_name: str) -> None:
        """모델 동적 변경"""
        self._model = model_name
        self._llm = self._create_llm()
        logger.info("LLM 모델 변경: %s", model_name)

    async def chat(
        self,
        user_message: str,
        system_prompt: str,
        history: list[dict],
    ) -> LLMResponse:
        """대화 생성

        Args:
            user_message: 사용자 메시지
            system_prompt: 시스템 프롬프트
            history: 대화 히스토리 [{"role": "user"|"assistant", "content": str}]

        Returns:
            LLMResponse 객체
        """
        try:
            messages = [SystemMessage(content=system_prompt)]

            for msg in history:
                if msg["role"] == "user":
                    messages.append(HumanMessage(content=msg["content"]))
                elif msg["role"] == "assistant":
                    messages.append(AIMessage(content=msg["content"]))

            messages.append(HumanMessage(content=user_message))

            logger.info("LLM 요청: '%s' (히스토리 %d개)", user_message[:30], len(history))
            response = await self._llm.ainvoke(messages)
            raw = response.content

            logger.debug("LLM 응답 원본: %s", raw[:100])
            return self._parser.parse(raw)

        except Exception as e:
            logger.error("LLM 대화 오류: %s", e)
            return LLMResponse(
                text="잠깐, 생각이 잘 안 나... 다시 말해줄래?",
                emotion="neutral",
            )
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_llm_engine.py -v`
Expected: 5 passed

**Step 5: Commit**

```bash
git add emotional-chat/src/llm/engine.py emotional-chat/tests/test_llm_engine.py
git commit -m "feat: LLMEngine OpenRouter LLM 연동 구현"
```

---

### Task 5: LongTermMemory - SQLite 기반 장기 기억

**Files:**
- Create: `emotional-chat/src/memory/long_term.py`
- Create: `emotional-chat/tests/test_long_term_memory.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_long_term_memory.py`
```python
"""LongTermMemory 테스트 - SQLite 기반 장기 기억"""
import os
import tempfile
import pytest
from src.memory.long_term import LongTermMemory


@pytest.fixture
def temp_db():
    """임시 DB 파일"""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "memories.db")
        yield db_path


class TestLongTermMemoryInit:
    """LongTermMemory 초기화 테스트"""

    def test_create_memory(self, temp_db):
        """LongTermMemory를 생성하고 테이블이 생성된다"""
        mem = LongTermMemory(temp_db)
        assert mem is not None
        mem.close()


class TestLongTermMemoryStore:
    """기억 저장 테스트"""

    def test_store_memory(self, temp_db):
        """기억을 저장한다"""
        mem = LongTermMemory(temp_db)
        mem_id = mem.store("fact", "철수는 프로그래머이다", importance=0.8)
        assert mem_id > 0
        mem.close()

    def test_store_multiple(self, temp_db):
        """여러 기억을 저장한다"""
        mem = LongTermMemory(temp_db)
        id1 = mem.store("fact", "기억1", importance=0.5)
        id2 = mem.store("preference", "기억2", importance=0.7)
        assert id1 != id2
        mem.close()


class TestLongTermMemoryRetrieve:
    """기억 조회 테스트"""

    def test_get_by_importance(self, temp_db):
        """중요도 순으로 기억을 조회한다"""
        mem = LongTermMemory(temp_db)
        mem.store("fact", "낮은 중요도", importance=0.3)
        mem.store("fact", "높은 중요도", importance=0.9)
        mem.store("fact", "중간 중요도", importance=0.6)

        results = mem.get_by_importance(limit=3)
        assert len(results) == 3
        assert results[0]["importance"] == 0.9
        mem.close()

    def test_get_by_category(self, temp_db):
        """카테고리별로 기억을 조회한다"""
        mem = LongTermMemory(temp_db)
        mem.store("fact", "사실1", importance=0.5)
        mem.store("preference", "선호1", importance=0.5)
        mem.store("fact", "사실2", importance=0.7)

        facts = mem.get_by_category("fact")
        assert len(facts) == 2
        mem.close()

    def test_get_all(self, temp_db):
        """모든 기억을 조회한다"""
        mem = LongTermMemory(temp_db)
        mem.store("fact", "기억1", importance=0.5)
        mem.store("event", "기억2", importance=0.6)

        all_mems = mem.get_all()
        assert len(all_mems) == 2
        mem.close()


class TestLongTermMemoryDelete:
    """기억 삭제 테스트"""

    def test_delete_by_id(self, temp_db):
        """ID로 기억을 삭제한다"""
        mem = LongTermMemory(temp_db)
        mem_id = mem.store("fact", "삭제할 기억", importance=0.5)
        mem.delete(mem_id)
        all_mems = mem.get_all()
        assert len(all_mems) == 0
        mem.close()

    def test_clear_all(self, temp_db):
        """모든 기억을 삭제한다"""
        mem = LongTermMemory(temp_db)
        mem.store("fact", "기억1")
        mem.store("fact", "기억2")
        mem.clear_all()
        assert len(mem.get_all()) == 0
        mem.close()
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_long_term_memory.py -v`
Expected: FAIL (ImportError)

**Step 3: 최소 구현**

Create: `emotional-chat/src/memory/long_term.py`
```python
"""장기 기억 (SQLite 기반)

대화에서 추출한 핵심 정보를 SQLite에 영구 저장한다.
카테고리: fact, preference, event, summary
"""
import logging
import sqlite3
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)


class LongTermMemory:
    """SQLite 기반 장기 기억 저장소

    Args:
        db_path: SQLite 데이터베이스 파일 경로
    """

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._create_tables()
        logger.info("장기 기억 DB 초기화: %s", db_path)

    def _create_tables(self) -> None:
        """테이블 생성"""
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                content TEXT NOT NULL,
                importance REAL DEFAULT 0.5,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_accessed TIMESTAMP,
                access_count INTEGER DEFAULT 0
            )
        """)
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(category)"
        )
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_memories_importance ON memories(importance DESC)"
        )
        self._conn.commit()

    def store(
        self,
        category: str,
        content: str,
        importance: float = 0.5,
    ) -> int:
        """기억 저장

        Args:
            category: fact, preference, event, summary
            content: 기억 내용
            importance: 중요도 (0.0~1.0)

        Returns:
            저장된 기억의 ID
        """
        cursor = self._conn.execute(
            "INSERT INTO memories (category, content, importance) VALUES (?, ?, ?)",
            (category, content, importance),
        )
        self._conn.commit()
        mem_id = cursor.lastrowid
        logger.debug("기억 저장: [%s] %s (중요도: %.1f)", category, content[:30], importance)
        return mem_id

    def get_by_importance(self, limit: int = 10) -> list[dict]:
        """중요도 순으로 기억 조회"""
        cursor = self._conn.execute(
            "SELECT * FROM memories ORDER BY importance DESC, last_accessed DESC LIMIT ?",
            (limit,),
        )
        rows = cursor.fetchall()
        # 접근 시 last_accessed 업데이트
        for row in rows:
            self._conn.execute(
                "UPDATE memories SET last_accessed = ?, access_count = access_count + 1 WHERE id = ?",
                (datetime.now().isoformat(), row["id"]),
            )
        self._conn.commit()
        return [dict(row) for row in rows]

    def get_by_category(self, category: str, limit: int = 20) -> list[dict]:
        """카테고리별 기억 조회"""
        cursor = self._conn.execute(
            "SELECT * FROM memories WHERE category = ? ORDER BY importance DESC LIMIT ?",
            (category, limit),
        )
        return [dict(row) for row in cursor.fetchall()]

    def get_all(self, limit: int = 100) -> list[dict]:
        """모든 기억 조회"""
        cursor = self._conn.execute(
            "SELECT * FROM memories ORDER BY importance DESC LIMIT ?",
            (limit,),
        )
        return [dict(row) for row in cursor.fetchall()]

    def delete(self, memory_id: int) -> None:
        """기억 삭제"""
        self._conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        self._conn.commit()

    def clear_all(self) -> None:
        """모든 기억 삭제"""
        self._conn.execute("DELETE FROM memories")
        self._conn.commit()
        logger.info("모든 장기 기억 삭제됨")

    def close(self) -> None:
        """DB 연결 종료"""
        self._conn.close()
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_long_term_memory.py -v`
Expected: 8 passed

**Step 5: Commit**

```bash
git add emotional-chat/src/memory/long_term.py emotional-chat/tests/test_long_term_memory.py
git commit -m "feat: LongTermMemory SQLite 기반 장기 기억 구현"
```

---

### Task 6: ShortTermMemory - 대화 히스토리 관리

**Files:**
- Create: `emotional-chat/src/memory/short_term.py`
- Create: `emotional-chat/tests/test_short_term_memory.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_short_term_memory.py`
```python
"""ShortTermMemory 테스트 - 대화 히스토리 관리"""
import pytest
from src.memory.short_term import ShortTermMemory


@pytest.fixture
def conv_config():
    return {"context_window_size": 5}


class TestShortTermMemoryInit:
    """ShortTermMemory 초기화 테스트"""

    def test_create_memory(self, conv_config):
        """ShortTermMemory를 생성할 수 있다"""
        mem = ShortTermMemory(conv_config)
        assert mem is not None
        assert len(mem.get_history()) == 0


class TestShortTermMemoryAddGet:
    """메시지 추가/조회 테스트"""

    def test_add_user_message(self, conv_config):
        """사용자 메시지를 추가한다"""
        mem = ShortTermMemory(conv_config)
        mem.add_user_message("안녕!")
        history = mem.get_history()
        assert len(history) == 1
        assert history[0]["role"] == "user"
        assert history[0]["content"] == "안녕!"

    def test_add_assistant_message(self, conv_config):
        """어시스턴트 메시지를 추가한다"""
        mem = ShortTermMemory(conv_config)
        mem.add_assistant_message("반가워~")
        history = mem.get_history()
        assert len(history) == 1
        assert history[0]["role"] == "assistant"

    def test_context_window_limit(self, conv_config):
        """컨텍스트 윈도우 크기를 초과하면 오래된 메시지를 제거한다"""
        mem = ShortTermMemory(conv_config)  # window_size=5
        for i in range(10):
            mem.add_user_message(f"메시지 {i}")

        history = mem.get_history()
        assert len(history) == 5
        assert history[0]["content"] == "메시지 5"  # 5~9만 남음

    def test_get_recent(self, conv_config):
        """최근 N개 메시지만 조회한다"""
        mem = ShortTermMemory(conv_config)
        mem.add_user_message("1")
        mem.add_assistant_message("2")
        mem.add_user_message("3")

        recent = mem.get_recent(2)
        assert len(recent) == 2
        assert recent[0]["content"] == "2"
        assert recent[1]["content"] == "3"


class TestShortTermMemoryClear:
    """히스토리 초기화 테스트"""

    def test_clear(self, conv_config):
        """히스토리를 초기화한다"""
        mem = ShortTermMemory(conv_config)
        mem.add_user_message("테스트")
        mem.clear()
        assert len(mem.get_history()) == 0


class TestShortTermMemoryTurnCount:
    """대화 턴 카운트 테스트"""

    def test_turn_count(self, conv_config):
        """대화 턴 수를 추적한다"""
        mem = ShortTermMemory(conv_config)
        assert mem.turn_count == 0
        mem.add_user_message("안녕")
        mem.add_assistant_message("응 안녕")
        assert mem.turn_count == 1  # user+assistant = 1턴
        mem.add_user_message("뭐해?")
        mem.add_assistant_message("놀고 있어~")
        assert mem.turn_count == 2
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_short_term_memory.py -v`
Expected: FAIL (ImportError)

**Step 3: 최소 구현**

Create: `emotional-chat/src/memory/short_term.py`
```python
"""단기 기억 (대화 히스토리 관리)

현재 대화 세션의 메시지 히스토리를 관리한다.
컨텍스트 윈도우 크기를 초과하면 오래된 메시지를 제거한다.
"""
import logging
from collections import deque
from typing import Optional

logger = logging.getLogger(__name__)


class ShortTermMemory:
    """대화 히스토리 관리

    Args:
        conv_config: {"context_window_size": int}
    """

    def __init__(self, conv_config: dict) -> None:
        self._window_size = conv_config.get("context_window_size", 20)
        self._history: deque[dict] = deque(maxlen=self._window_size)
        self._turn_count = 0
        logger.info("단기 기억 초기화 (window_size=%d)", self._window_size)

    @property
    def turn_count(self) -> int:
        return self._turn_count

    def add_user_message(self, content: str) -> None:
        """사용자 메시지 추가"""
        self._history.append({"role": "user", "content": content})
        logger.debug("사용자 메시지 추가: %s", content[:30])

    def add_assistant_message(self, content: str) -> None:
        """어시스턴트 메시지 추가 + 턴 카운트 증가"""
        self._history.append({"role": "assistant", "content": content})
        self._turn_count += 1
        logger.debug("어시스턴트 메시지 추가 (턴 %d): %s", self._turn_count, content[:30])

    def get_history(self) -> list[dict]:
        """전체 히스토리 반환"""
        return list(self._history)

    def get_recent(self, n: int) -> list[dict]:
        """최근 N개 메시지 반환"""
        history = list(self._history)
        return history[-n:] if n < len(history) else history

    def clear(self) -> None:
        """히스토리 초기화"""
        self._history.clear()
        self._turn_count = 0
        logger.info("단기 기억 초기화됨")

    def get_last_user_message(self) -> Optional[str]:
        """마지막 사용자 메시지 반환"""
        for msg in reversed(self._history):
            if msg["role"] == "user":
                return msg["content"]
        return None
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_short_term_memory.py -v`
Expected: 6 passed

**Step 5: Commit**

```bash
git add emotional-chat/src/memory/short_term.py emotional-chat/tests/test_short_term_memory.py
git commit -m "feat: ShortTermMemory 대화 히스토리 관리 구현"
```

---

### Task 7: UserProfileManager - 사용자 프로필 관리

**Files:**
- Create: `emotional-chat/src/memory/user_profile.py`
- Create: `emotional-chat/tests/test_user_profile.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_user_profile.py`
```python
"""UserProfileManager 테스트 - 사용자 프로필 관리"""
import json
import os
import tempfile
import pytest
from src.memory.user_profile import UserProfileManager


@pytest.fixture
def temp_profile_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        profile = {
            "version": 1,
            "nickname": "철수",
            "known_facts": ["프로그래머"],
            "preferences": {"color": "파란색"},
            "last_interaction": None,
        }
        with open(os.path.join(tmpdir, "user_profile.json"), "w", encoding="utf-8") as f:
            json.dump(profile, f, ensure_ascii=False)
        yield tmpdir


class TestUserProfileManagerLoad:
    """프로필 로드 테스트"""

    def test_load_profile(self, temp_profile_dir):
        """프로필을 로드한다"""
        mgr = UserProfileManager(temp_profile_dir)
        profile = mgr.get_profile()
        assert profile["nickname"] == "철수"

    def test_load_missing_creates_default(self):
        """프로필 파일이 없으면 기본값을 생성한다"""
        with tempfile.TemporaryDirectory() as tmpdir:
            mgr = UserProfileManager(tmpdir)
            profile = mgr.get_profile()
            assert profile["version"] == 1
            assert profile["nickname"] == ""


class TestUserProfileManagerUpdate:
    """프로필 업데이트 테스트"""

    def test_update_nickname(self, temp_profile_dir):
        """닉네임을 업데이트한다"""
        mgr = UserProfileManager(temp_profile_dir)
        mgr.update_nickname("영희")
        assert mgr.get_profile()["nickname"] == "영희"

    def test_add_known_fact(self, temp_profile_dir):
        """알려진 사실을 추가한다"""
        mgr = UserProfileManager(temp_profile_dir)
        mgr.add_known_fact("고양이를 좋아함")
        facts = mgr.get_profile()["known_facts"]
        assert "고양이를 좋아함" in facts
        assert "프로그래머" in facts

    def test_no_duplicate_facts(self, temp_profile_dir):
        """중복 사실은 추가하지 않는다"""
        mgr = UserProfileManager(temp_profile_dir)
        mgr.add_known_fact("프로그래머")
        facts = mgr.get_profile()["known_facts"]
        assert facts.count("프로그래머") == 1

    def test_update_preference(self, temp_profile_dir):
        """선호도를 업데이트한다"""
        mgr = UserProfileManager(temp_profile_dir)
        mgr.update_preference("food", "피자")
        prefs = mgr.get_profile()["preferences"]
        assert prefs["food"] == "피자"

    def test_save_persists(self, temp_profile_dir):
        """변경사항이 파일에 저장된다"""
        mgr = UserProfileManager(temp_profile_dir)
        mgr.update_nickname("영희")

        mgr2 = UserProfileManager(temp_profile_dir)
        assert mgr2.get_profile()["nickname"] == "영희"
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_user_profile.py -v`
Expected: FAIL (ImportError)

**Step 3: 최소 구현**

Create: `emotional-chat/src/memory/user_profile.py`
```python
"""사용자 프로필 관리

사용자의 닉네임, 알려진 사실, 선호도 등을 관리하고 파일에 저장한다.
"""
import json
import logging
import os
from copy import deepcopy
from datetime import datetime

logger = logging.getLogger(__name__)

DEFAULT_PROFILE = {
    "version": 1,
    "nickname": "",
    "known_facts": [],
    "preferences": {},
    "last_interaction": None,
}


class UserProfileManager:
    """사용자 프로필 관리자

    Args:
        config_dir: 설정 파일 디렉토리 경로
    """

    def __init__(self, config_dir: str) -> None:
        self._file_path = os.path.join(config_dir, "user_profile.json")
        self._profile = self._load()
        logger.info("사용자 프로필 로드: %s", self._file_path)

    def _load(self) -> dict:
        """프로필 파일 로드"""
        if os.path.exists(self._file_path):
            with open(self._file_path, "r", encoding="utf-8") as f:
                return json.load(f)
        return deepcopy(DEFAULT_PROFILE)

    def _save(self) -> None:
        """프로필 파일 저장"""
        self._profile["last_interaction"] = datetime.now().isoformat()
        with open(self._file_path, "w", encoding="utf-8") as f:
            json.dump(self._profile, f, ensure_ascii=False, indent=2)

    def get_profile(self) -> dict:
        """프로필 반환"""
        return deepcopy(self._profile)

    def update_nickname(self, nickname: str) -> None:
        """닉네임 업데이트"""
        self._profile["nickname"] = nickname
        self._save()

    def add_known_fact(self, fact: str) -> None:
        """알려진 사실 추가 (중복 방지)"""
        if fact not in self._profile["known_facts"]:
            self._profile["known_facts"].append(fact)
            self._save()

    def update_preference(self, key: str, value: str) -> None:
        """선호도 업데이트"""
        self._profile["preferences"][key] = value
        self._save()
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_user_profile.py -v`
Expected: 7 passed

**Step 5: Commit**

```bash
git add emotional-chat/src/memory/user_profile.py emotional-chat/tests/test_user_profile.py
git commit -m "feat: UserProfileManager 사용자 프로필 관리 구현"
```
