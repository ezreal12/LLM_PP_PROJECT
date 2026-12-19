# 서브팀 D: Character/Evolution 구현 계획서

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 캐릭터 성격/페르소나 관리, 진화 엔진, 선제 대화 엔진을 구현한다.

**담당 파일:**
- `emotional-chat/src/character/__init__.py`
- `emotional-chat/src/character/character.py`
- `emotional-chat/src/character/persona.py`
- `emotional-chat/src/character/evolution.py`
- `emotional-chat/src/character/proactive.py`

**Mock 전략:**
- config: dict 직접 주입
- LLM: Mock 응답 (진화 분석 결과를 직접 지정)
- EventBus: 실제 사용
- character.json/persona.json: 임시 파일 사용

---

### Task 1: 프로젝트 구조 설정

**Files:**
- Create: `emotional-chat/src/character/__init__.py`

**Step 1: 디렉토리 및 __init__.py 생성**

```bash
mkdir -p emotional-chat/src/character
```

Create: `emotional-chat/src/character/__init__.py`
```python
from src.character.character import CharacterManager
from src.character.persona import PersonaManager
from src.character.evolution import EvolutionEngine
from src.character.proactive import ProactiveEngine

__all__ = ["CharacterManager", "PersonaManager", "EvolutionEngine", "ProactiveEngine"]
```

**Step 2: Commit**

```bash
git add emotional-chat/src/character/
git commit -m "chore: Character 모듈 구조 설정 (서브팀 D)"
```

---

### Task 2: CharacterManager - 캐릭터 성격 관리

**Files:**
- Create: `emotional-chat/src/character/character.py`
- Create: `emotional-chat/tests/test_character.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_character.py`
```python
"""CharacterManager 테스트 - 캐릭터 성격 관리"""
import json
import os
import tempfile
import pytest
from src.character.character import CharacterManager


@pytest.fixture
def temp_config_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        char = {
            "version": 1,
            "name": "미유",
            "traits": {
                "warmth": 0.5, "energy": 0.5, "humor": 0.5,
                "empathy": 0.5, "curiosity": 0.5, "assertiveness": 0.5,
            },
            "speech_style": {"formality": 0.5, "verbosity": 0.5, "emotionality": 0.5},
            "interests": [],
            "quirks": [],
            "evolution_log": [],
        }
        with open(os.path.join(tmpdir, "character.json"), "w", encoding="utf-8") as f:
            json.dump(char, f, ensure_ascii=False)
        yield tmpdir


class TestCharacterManagerLoad:
    """캐릭터 로드 테스트"""

    def test_load_character(self, temp_config_dir):
        """character.json을 로드한다"""
        mgr = CharacterManager(temp_config_dir)
        assert mgr.name == "미유"

    def test_load_traits(self, temp_config_dir):
        """성격 특성을 로드한다"""
        mgr = CharacterManager(temp_config_dir)
        traits = mgr.get_traits()
        assert traits["warmth"] == 0.5
        assert traits["energy"] == 0.5

    def test_load_missing_creates_default(self):
        """파일이 없으면 기본값을 사용한다"""
        with tempfile.TemporaryDirectory() as tmpdir:
            mgr = CharacterManager(tmpdir)
            assert mgr.get_traits()["warmth"] == 0.5


class TestCharacterManagerUpdate:
    """캐릭터 업데이트 테스트"""

    def test_update_trait(self, temp_config_dir):
        """성격 특성을 업데이트한다"""
        mgr = CharacterManager(temp_config_dir)
        mgr.update_trait("warmth", 0.7)
        assert mgr.get_traits()["warmth"] == 0.7

    def test_trait_clamped_to_range(self, temp_config_dir):
        """성격 특성은 0.0~1.0 범위로 클램핑된다"""
        mgr = CharacterManager(temp_config_dir)
        mgr.update_trait("warmth", 1.5)
        assert mgr.get_traits()["warmth"] == 1.0
        mgr.update_trait("warmth", -0.3)
        assert mgr.get_traits()["warmth"] == 0.0

    def test_apply_trait_changes(self, temp_config_dir):
        """여러 성격 변화를 한 번에 적용한다"""
        mgr = CharacterManager(temp_config_dir)
        changes = {"warmth": 0.02, "humor": -0.01, "energy": 0.03}
        mgr.apply_trait_changes(changes)
        traits = mgr.get_traits()
        assert abs(traits["warmth"] - 0.52) < 0.001
        assert abs(traits["humor"] - 0.49) < 0.001
        assert abs(traits["energy"] - 0.53) < 0.001

    def test_add_interest(self, temp_config_dir):
        """관심사를 추가한다"""
        mgr = CharacterManager(temp_config_dir)
        mgr.add_interest("음악")
        assert "음악" in mgr.get_interests()

    def test_no_duplicate_interest(self, temp_config_dir):
        """중복 관심사는 추가하지 않는다"""
        mgr = CharacterManager(temp_config_dir)
        mgr.add_interest("음악")
        mgr.add_interest("음악")
        assert mgr.get_interests().count("음악") == 1

    def test_update_name(self, temp_config_dir):
        """캐릭터 이름을 변경한다"""
        mgr = CharacterManager(temp_config_dir)
        mgr.update_name("하나")
        assert mgr.name == "하나"

    def test_save_persists(self, temp_config_dir):
        """변경사항이 파일에 저장된다"""
        mgr = CharacterManager(temp_config_dir)
        mgr.update_trait("warmth", 0.8)
        mgr.save()

        mgr2 = CharacterManager(temp_config_dir)
        assert abs(mgr2.get_traits()["warmth"] - 0.8) < 0.001


class TestCharacterManagerPrompt:
    """프롬프트 변환 테스트"""

    def test_to_prompt_dict(self, temp_config_dir):
        """프롬프트용 dict를 반환한다"""
        mgr = CharacterManager(temp_config_dir)
        data = mgr.to_dict()
        assert "name" in data
        assert "traits" in data
        assert "speech_style" in data
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_character.py -v`
Expected: FAIL (ImportError)

**Step 3: 최소 구현**

Create: `emotional-chat/src/character/character.py`
```python
"""캐릭터 성격 관리

character.json을 로드/저장하고, 성격 특성을 관리한다.
진화 엔진에서 호출하는 trait 변경 메서드를 제공한다.
"""
import json
import logging
import os
from copy import deepcopy

logger = logging.getLogger(__name__)

DEFAULT_CHARACTER = {
    "version": 1,
    "name": "",
    "traits": {
        "warmth": 0.5, "energy": 0.5, "humor": 0.5,
        "empathy": 0.5, "curiosity": 0.5, "assertiveness": 0.5,
    },
    "speech_style": {"formality": 0.5, "verbosity": 0.5, "emotionality": 0.5},
    "interests": [],
    "quirks": [],
    "evolution_log": [],
}


class CharacterManager:
    """캐릭터 성격 관리자

    Args:
        config_dir: 설정 파일 디렉토리 경로
    """

    def __init__(self, config_dir: str) -> None:
        self._file_path = os.path.join(config_dir, "character.json")
        self._data = self._load()
        logger.info("캐릭터 로드: %s", self.name)

    def _load(self) -> dict:
        if os.path.exists(self._file_path):
            with open(self._file_path, "r", encoding="utf-8") as f:
                return json.load(f)
        return deepcopy(DEFAULT_CHARACTER)

    def save(self) -> None:
        """파일에 저장"""
        with open(self._file_path, "w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False, indent=2)

    @property
    def name(self) -> str:
        return self._data.get("name", "")

    def update_name(self, name: str) -> None:
        self._data["name"] = name
        self.save()

    def get_traits(self) -> dict:
        return deepcopy(self._data.get("traits", {}))

    def update_trait(self, trait_name: str, value: float) -> None:
        """성격 특성 업데이트 (0.0~1.0 클램핑)"""
        clamped = max(0.0, min(1.0, value))
        self._data["traits"][trait_name] = clamped
        self.save()

    def apply_trait_changes(self, changes: dict[str, float]) -> None:
        """여러 성격 변화를 한 번에 적용 (delta 값)"""
        for trait, delta in changes.items():
            if trait in self._data["traits"]:
                current = self._data["traits"][trait]
                self._data["traits"][trait] = max(0.0, min(1.0, current + delta))
        self.save()

    def get_interests(self) -> list[str]:
        return list(self._data.get("interests", []))

    def add_interest(self, interest: str) -> None:
        if interest not in self._data["interests"]:
            self._data["interests"].append(interest)
            self.save()

    def add_quirk(self, quirk: str) -> None:
        if quirk not in self._data["quirks"]:
            self._data["quirks"].append(quirk)
            self.save()

    def add_evolution_log(self, log_entry: dict) -> None:
        """진화 로그 추가"""
        self._data["evolution_log"].append(log_entry)
        # 로그가 너무 길어지면 오래된 것 제거 (최대 100개)
        if len(self._data["evolution_log"]) > 100:
            self._data["evolution_log"] = self._data["evolution_log"][-100:]
        self.save()

    def to_dict(self) -> dict:
        """프롬프트용 dict 반환 (evolution_log 제외)"""
        return {
            "name": self._data.get("name", ""),
            "traits": deepcopy(self._data.get("traits", {})),
            "speech_style": deepcopy(self._data.get("speech_style", {})),
            "interests": list(self._data.get("interests", [])),
            "quirks": list(self._data.get("quirks", [])),
        }
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_character.py -v`
Expected: 10 passed

**Step 5: Commit**

```bash
git add emotional-chat/src/character/character.py emotional-chat/tests/test_character.py
git commit -m "feat: CharacterManager 캐릭터 성격 관리 구현"
```

---

### Task 3: PersonaManager - 페르소나 관리

**Files:**
- Create: `emotional-chat/src/character/persona.py`
- Create: `emotional-chat/tests/test_persona.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_persona.py`
```python
"""PersonaManager 테스트 - 페르소나 관리"""
import json
import os
import tempfile
import pytest
from src.character.persona import PersonaManager


@pytest.fixture
def temp_config_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        persona = {
            "version": 1,
            "identity": "밝은 성격의 소녀",
            "background": "어딘가에서 온 존재",
            "relationship_with_user": "",
            "emotional_baseline": "neutral",
            "vocabulary_preferences": [],
            "topics_of_interest": [],
            "avoidance_topics": [],
            "catchphrases": [],
            "evolution_log": [],
        }
        with open(os.path.join(tmpdir, "persona.json"), "w", encoding="utf-8") as f:
            json.dump(persona, f, ensure_ascii=False)
        yield tmpdir


class TestPersonaManagerLoad:
    """페르소나 로드 테스트"""

    def test_load_persona(self, temp_config_dir):
        """persona.json을 로드한다"""
        mgr = PersonaManager(temp_config_dir)
        assert mgr.identity == "밝은 성격의 소녀"

    def test_load_missing_creates_default(self):
        """파일이 없으면 기본값을 사용한다"""
        with tempfile.TemporaryDirectory() as tmpdir:
            mgr = PersonaManager(tmpdir)
            assert mgr.identity == ""


class TestPersonaManagerUpdate:
    """페르소나 업데이트 테스트"""

    def test_update_identity(self, temp_config_dir):
        """정체성을 업데이트한다"""
        mgr = PersonaManager(temp_config_dir)
        mgr.update_field("identity", "상냥한 소녀")
        assert mgr.identity == "상냥한 소녀"

    def test_update_relationship(self, temp_config_dir):
        """사용자와의 관계를 업데이트한다"""
        mgr = PersonaManager(temp_config_dir)
        mgr.update_field("relationship_with_user", "친한 친구")
        data = mgr.to_dict()
        assert data["relationship_with_user"] == "친한 친구"

    def test_add_catchphrase(self, temp_config_dir):
        """습관적 표현을 추가한다"""
        mgr = PersonaManager(temp_config_dir)
        mgr.add_to_list("catchphrases", "에헤헤~")
        assert "에헤헤~" in mgr.to_dict()["catchphrases"]

    def test_add_topic_of_interest(self, temp_config_dir):
        """관심 주제를 추가한다"""
        mgr = PersonaManager(temp_config_dir)
        mgr.add_to_list("topics_of_interest", "음악")
        assert "음악" in mgr.to_dict()["topics_of_interest"]

    def test_apply_updates(self, temp_config_dir):
        """여러 업데이트를 한 번에 적용한다"""
        mgr = PersonaManager(temp_config_dir)
        updates = {
            "relationship_with_user": "점점 친해지는 중",
            "emotional_baseline": "happy",
        }
        mgr.apply_updates(updates)
        data = mgr.to_dict()
        assert data["relationship_with_user"] == "점점 친해지는 중"
        assert data["emotional_baseline"] == "happy"

    def test_save_persists(self, temp_config_dir):
        """변경사항이 파일에 저장된다"""
        mgr = PersonaManager(temp_config_dir)
        mgr.update_field("identity", "변경된 정체성")

        mgr2 = PersonaManager(temp_config_dir)
        assert mgr2.identity == "변경된 정체성"
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_persona.py -v`
Expected: FAIL (ImportError)

**Step 3: 최소 구현**

Create: `emotional-chat/src/character/persona.py`
```python
"""페르소나 관리

persona.json을 로드/저장하고, 페르소나 필드를 관리한다.
진화 엔진에서 호출하는 업데이트 메서드를 제공한다.
"""
import json
import logging
import os
from copy import deepcopy

logger = logging.getLogger(__name__)

DEFAULT_PERSONA = {
    "version": 1,
    "identity": "",
    "background": "",
    "relationship_with_user": "",
    "emotional_baseline": "neutral",
    "vocabulary_preferences": [],
    "topics_of_interest": [],
    "avoidance_topics": [],
    "catchphrases": [],
    "evolution_log": [],
}


class PersonaManager:
    """페르소나 관리자

    Args:
        config_dir: 설정 파일 디렉토리 경로
    """

    def __init__(self, config_dir: str) -> None:
        self._file_path = os.path.join(config_dir, "persona.json")
        self._data = self._load()
        logger.info("페르소나 로드: %s", self._file_path)

    def _load(self) -> dict:
        if os.path.exists(self._file_path):
            with open(self._file_path, "r", encoding="utf-8") as f:
                return json.load(f)
        return deepcopy(DEFAULT_PERSONA)

    def save(self) -> None:
        with open(self._file_path, "w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False, indent=2)

    @property
    def identity(self) -> str:
        return self._data.get("identity", "")

    def update_field(self, field: str, value) -> None:
        """단일 필드 업데이트"""
        if field in self._data and field != "evolution_log":
            self._data[field] = value
            self.save()

    def add_to_list(self, field: str, item: str) -> None:
        """리스트 필드에 항목 추가 (중복 방지)"""
        if field in self._data and isinstance(self._data[field], list):
            if item not in self._data[field]:
                self._data[field].append(item)
                self.save()

    def apply_updates(self, updates: dict) -> None:
        """여러 필드를 한 번에 업데이트"""
        for field, value in updates.items():
            if field in self._data and field != "evolution_log":
                self._data[field] = value
        self.save()

    def add_evolution_log(self, log_entry: dict) -> None:
        """진화 로그 추가"""
        self._data["evolution_log"].append(log_entry)
        if len(self._data["evolution_log"]) > 100:
            self._data["evolution_log"] = self._data["evolution_log"][-100:]
        self.save()

    def to_dict(self) -> dict:
        """프롬프트용 dict 반환 (evolution_log 제외)"""
        result = deepcopy(self._data)
        result.pop("evolution_log", None)
        return result
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_persona.py -v`
Expected: 8 passed

**Step 5: Commit**

```bash
git add emotional-chat/src/character/persona.py emotional-chat/tests/test_persona.py
git commit -m "feat: PersonaManager 페르소나 관리 구현"
```

---

### Task 4: EvolutionEngine - 캐릭터 진화 엔진

**Files:**
- Create: `emotional-chat/src/character/evolution.py`
- Create: `emotional-chat/tests/test_evolution.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_evolution.py`
```python
"""EvolutionEngine 테스트 - 캐릭터 진화 엔진"""
import json
import os
import tempfile
import pytest
from unittest.mock import MagicMock, AsyncMock
from src.character.evolution import EvolutionEngine
from src.character.character import CharacterManager
from src.character.persona import PersonaManager


@pytest.fixture
def temp_config_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        char = {
            "version": 1, "name": "미유",
            "traits": {"warmth": 0.5, "energy": 0.5, "humor": 0.5, "empathy": 0.5, "curiosity": 0.5, "assertiveness": 0.5},
            "speech_style": {"formality": 0.5, "verbosity": 0.5, "emotionality": 0.5},
            "interests": [], "quirks": [], "evolution_log": [],
        }
        persona = {
            "version": 1, "identity": "", "background": "",
            "relationship_with_user": "", "emotional_baseline": "neutral",
            "vocabulary_preferences": [], "topics_of_interest": [],
            "avoidance_topics": [], "catchphrases": [], "evolution_log": [],
        }
        with open(os.path.join(tmpdir, "character.json"), "w", encoding="utf-8") as f:
            json.dump(char, f, ensure_ascii=False)
        with open(os.path.join(tmpdir, "persona.json"), "w", encoding="utf-8") as f:
            json.dump(persona, f, ensure_ascii=False)
        yield tmpdir


@pytest.fixture
def mock_llm_engine():
    """Mock LLM 엔진"""
    engine = MagicMock()
    engine.chat = AsyncMock(return_value=MagicMock(
        text='{"trait_changes": {"warmth": 0.02, "humor": 0.01}, "new_interests": ["음악"], "new_quirks": [], "persona_updates": {"relationship_with_user": "점점 친해지는 중"}}',
        emotion="neutral",
    ))
    return engine


class TestEvolutionEngineInit:
    """EvolutionEngine 초기화 테스트"""

    def test_create_engine(self, temp_config_dir, mock_llm_engine):
        """EvolutionEngine을 생성할 수 있다"""
        char_mgr = CharacterManager(temp_config_dir)
        persona_mgr = PersonaManager(temp_config_dir)
        engine = EvolutionEngine(char_mgr, persona_mgr, mock_llm_engine)
        assert engine is not None


class TestEvolutionEngineEvolve:
    """진화 실행 테스트"""

    @pytest.mark.asyncio
    async def test_evolve_updates_traits(self, temp_config_dir, mock_llm_engine):
        """진화가 성격 특성을 업데이트한다"""
        char_mgr = CharacterManager(temp_config_dir)
        persona_mgr = PersonaManager(temp_config_dir)
        engine = EvolutionEngine(char_mgr, persona_mgr, mock_llm_engine)

        conversation = [
            {"role": "user", "content": "오늘 재밌는 일이 있었어"},
            {"role": "assistant", "content": "뭔데뭔데? 알려줘!"},
        ]
        await engine.evolve(conversation)

        traits = char_mgr.get_traits()
        assert abs(traits["warmth"] - 0.52) < 0.001
        assert abs(traits["humor"] - 0.51) < 0.001

    @pytest.mark.asyncio
    async def test_evolve_adds_interests(self, temp_config_dir, mock_llm_engine):
        """진화가 관심사를 추가한다"""
        char_mgr = CharacterManager(temp_config_dir)
        persona_mgr = PersonaManager(temp_config_dir)
        engine = EvolutionEngine(char_mgr, persona_mgr, mock_llm_engine)

        conversation = [{"role": "user", "content": "음악 좋아하니?"}]
        await engine.evolve(conversation)

        assert "음악" in char_mgr.get_interests()

    @pytest.mark.asyncio
    async def test_evolve_updates_persona(self, temp_config_dir, mock_llm_engine):
        """진화가 페르소나를 업데이트한다"""
        char_mgr = CharacterManager(temp_config_dir)
        persona_mgr = PersonaManager(temp_config_dir)
        engine = EvolutionEngine(char_mgr, persona_mgr, mock_llm_engine)

        conversation = [{"role": "user", "content": "테스트"}]
        await engine.evolve(conversation)

        data = persona_mgr.to_dict()
        assert data["relationship_with_user"] == "점점 친해지는 중"

    @pytest.mark.asyncio
    async def test_evolve_clamps_large_changes(self, temp_config_dir):
        """±0.05 초과 변화는 클램핑한다"""
        mock_engine = MagicMock()
        mock_engine.chat = AsyncMock(return_value=MagicMock(
            text='{"trait_changes": {"warmth": 0.5}, "new_interests": [], "new_quirks": [], "persona_updates": {}}',
        ))
        char_mgr = CharacterManager(temp_config_dir)
        persona_mgr = PersonaManager(temp_config_dir)
        engine = EvolutionEngine(char_mgr, persona_mgr, mock_engine)

        conversation = [{"role": "user", "content": "테스트"}]
        await engine.evolve(conversation)

        traits = char_mgr.get_traits()
        # 0.5 + clamped(0.5 -> 0.05) = 0.55
        assert traits["warmth"] <= 0.55

    @pytest.mark.asyncio
    async def test_evolve_handles_llm_error(self, temp_config_dir):
        """LLM 오류 시 진화를 건너뛴다"""
        mock_engine = MagicMock()
        mock_engine.chat = AsyncMock(side_effect=Exception("API 오류"))
        char_mgr = CharacterManager(temp_config_dir)
        persona_mgr = PersonaManager(temp_config_dir)
        engine = EvolutionEngine(char_mgr, persona_mgr, mock_engine)

        conversation = [{"role": "user", "content": "테스트"}]
        await engine.evolve(conversation)  # 에러 나도 crash 안 함

        traits = char_mgr.get_traits()
        assert traits["warmth"] == 0.5  # 변화 없음
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_evolution.py -v`
Expected: FAIL (ImportError)

**Step 3: 최소 구현**

Create: `emotional-chat/src/character/evolution.py`
```python
"""캐릭터 진화 엔진

대화 분석을 통해 캐릭터의 성격과 페르소나를 점진적으로 변화시킨다.
변화 폭은 ±0.05 이내로 제한한다.
"""
import json
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

MAX_TRAIT_CHANGE = 0.05  # 한 번의 진화에서 최대 변화량


class EvolutionEngine:
    """캐릭터 진화 엔진

    Args:
        character_mgr: CharacterManager 인스턴스
        persona_mgr: PersonaManager 인스턴스
        llm_engine: LLMEngine 인스턴스 (진화 분석용)
    """

    def __init__(self, character_mgr, persona_mgr, llm_engine) -> None:
        self._char = character_mgr
        self._persona = persona_mgr
        self._llm = llm_engine
        logger.info("진화 엔진 초기화 완료")

    async def evolve(self, conversation: list[dict]) -> None:
        """대화를 분석하여 캐릭터를 진화시킨다

        Args:
            conversation: 최근 대화 히스토리
        """
        try:
            logger.info("캐릭터 진화 분석 시작 (대화 %d턴)", len(conversation))

            # 진화 분석 프롬프트 생성
            prompt = self._build_evolution_prompt(conversation)

            # LLM에 진화 분석 요청
            response = await self._llm.chat(
                user_message=prompt,
                system_prompt="당신은 캐릭터 성격 분석 전문가입니다. 반드시 JSON으로만 응답하세요.",
                history=[],
            )

            # 응답 파싱
            raw_text = response.text if hasattr(response, 'text') else str(response)
            changes = self._parse_evolution_response(raw_text)
            if not changes:
                logger.warning("진화 분석 결과를 파싱할 수 없음")
                return

            # 변화 적용
            self._apply_changes(changes)
            logger.info("캐릭터 진화 완료: %s", json.dumps(changes.get("trait_changes", {}), ensure_ascii=False))

        except Exception as e:
            logger.error("캐릭터 진화 오류: %s", e)

    def _build_evolution_prompt(self, conversation: list[dict]) -> str:
        """진화 분석 프롬프트 생성"""
        char_data = self._char.to_dict()
        persona_data = self._persona.to_dict()

        conv_text = "\n".join(
            f"{'사용자' if m['role'] == 'user' else '캐릭터'}: {m['content']}"
            for m in conversation
        )

        return f"""현재 캐릭터 성격:
{json.dumps(char_data.get("traits", {}), ensure_ascii=False, indent=2)}

현재 페르소나:
{json.dumps(persona_data, ensure_ascii=False, indent=2)}

최근 대화:
{conv_text}

위 대화를 분석하여 캐릭터 성격의 변화를 제안해주세요.
각 trait 변화는 최대 ±0.03, 급격한 변화 금지.

JSON 형식으로만 응답:
{{"trait_changes": {{}}, "new_interests": [], "new_quirks": [], "persona_updates": {{}}}}"""

    def _parse_evolution_response(self, raw: str) -> dict | None:
        """진화 분석 응답 파싱"""
        try:
            # JSON 추출 시도
            import re
            json_match = re.search(r'\{.*\}', raw, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
            return json.loads(raw)
        except (json.JSONDecodeError, AttributeError):
            logger.error("진화 응답 파싱 실패: %s", raw[:100])
            return None

    def _apply_changes(self, changes: dict) -> None:
        """진화 변화 적용"""
        # 1. trait 변화 적용 (클램핑)
        trait_changes = changes.get("trait_changes", {})
        clamped_changes = {}
        for trait, delta in trait_changes.items():
            clamped = max(-MAX_TRAIT_CHANGE, min(MAX_TRAIT_CHANGE, delta))
            clamped_changes[trait] = clamped
        if clamped_changes:
            self._char.apply_trait_changes(clamped_changes)

        # 2. 관심사 추가
        for interest in changes.get("new_interests", []):
            self._char.add_interest(interest)

        # 3. 특이 습관 추가
        for quirk in changes.get("new_quirks", []):
            self._char.add_quirk(quirk)

        # 4. 페르소나 업데이트
        persona_updates = changes.get("persona_updates", {})
        if persona_updates:
            self._persona.apply_updates(persona_updates)

        # 5. 진화 로그 기록
        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "trait_changes": clamped_changes,
            "new_interests": changes.get("new_interests", []),
            "persona_updates": list(persona_updates.keys()),
        }
        self._char.add_evolution_log(log_entry)
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_evolution.py -v`
Expected: 6 passed

**Step 5: Commit**

```bash
git add emotional-chat/src/character/evolution.py emotional-chat/tests/test_evolution.py
git commit -m "feat: EvolutionEngine 캐릭터 진화 엔진 구현"
```

---

### Task 5: ProactiveEngine - 선제 대화 엔진

**Files:**
- Create: `emotional-chat/src/character/proactive.py`
- Create: `emotional-chat/tests/test_proactive.py`

**Step 1: 실패하는 테스트 작성**

Create: `emotional-chat/tests/test_proactive.py`
```python
"""ProactiveEngine 테스트 - 선제 대화 (침묵 시 캐릭터가 먼저 말걸기)"""
import asyncio
import time
import pytest
from unittest.mock import MagicMock, AsyncMock
from src.character.proactive import ProactiveEngine


@pytest.fixture
def conv_config():
    return {
        "silence_timeout_seconds": 2,  # 테스트용 짧은 타임아웃
        "proactive_talk_min_delay": 1,
        "proactive_talk_max_delay": 2,
    }


@pytest.fixture
def mock_callback():
    return AsyncMock()


class TestProactiveEngineInit:
    """ProactiveEngine 초기화 테스트"""

    def test_create_engine(self, conv_config, mock_callback):
        """ProactiveEngine을 생성할 수 있다"""
        engine = ProactiveEngine(conv_config, mock_callback)
        assert engine is not None
        assert engine.is_running is False


class TestProactiveEngineActivity:
    """활동 추적 테스트"""

    def test_record_activity(self, conv_config, mock_callback):
        """활동을 기록하면 타이머가 리셋된다"""
        engine = ProactiveEngine(conv_config, mock_callback)
        engine.record_activity()
        assert engine.last_activity_time > 0

    def test_elapsed_seconds(self, conv_config, mock_callback):
        """경과 시간을 계산한다"""
        engine = ProactiveEngine(conv_config, mock_callback)
        engine.record_activity()
        elapsed = engine.get_elapsed_seconds()
        assert elapsed >= 0
        assert elapsed < 1  # 방금 기록했으므로


class TestProactiveEngineEnable:
    """활성화/비활성화 테스트"""

    def test_enable_disable(self, conv_config, mock_callback):
        """활성화/비활성화를 전환한다"""
        engine = ProactiveEngine(conv_config, mock_callback)
        engine.enabled = True
        assert engine.enabled is True
        engine.enabled = False
        assert engine.enabled is False

    @pytest.mark.asyncio
    async def test_should_trigger(self, conv_config, mock_callback):
        """타임아웃 후 트리거 조건을 판정한다"""
        conv_config["silence_timeout_seconds"] = 0  # 즉시 트리거
        engine = ProactiveEngine(conv_config, mock_callback)
        engine.enabled = True
        engine._last_activity = time.time() - 10  # 10초 전 활동

        assert engine.should_trigger() is True

    @pytest.mark.asyncio
    async def test_should_not_trigger_when_disabled(self, conv_config, mock_callback):
        """비활성화 상태에서는 트리거하지 않는다"""
        engine = ProactiveEngine(conv_config, mock_callback)
        engine.enabled = False
        engine._last_activity = time.time() - 100

        assert engine.should_trigger() is False

    @pytest.mark.asyncio
    async def test_should_not_trigger_before_timeout(self, conv_config, mock_callback):
        """타임아웃 전에는 트리거하지 않는다"""
        engine = ProactiveEngine(conv_config, mock_callback)
        engine.enabled = True
        engine.record_activity()  # 방금 활동

        assert engine.should_trigger() is False
```

**Step 2: 테스트 실행하여 실패 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_proactive.py -v`
Expected: FAIL (ImportError)

**Step 3: 최소 구현**

Create: `emotional-chat/src/character/proactive.py`
```python
"""선제 대화 엔진 (ProactiveEngine)

일정 시간 침묵하면 캐릭터가 먼저 말을 건다.
타임아웃 + 랜덤 지연으로 자연스러운 타이밍을 구현한다.
"""
import asyncio
import logging
import random
import time
from typing import Callable, Coroutine

logger = logging.getLogger(__name__)

AsyncCallback = Callable[[], Coroutine]


class ProactiveEngine:
    """선제 대화 엔진

    Args:
        conv_config: {"silence_timeout_seconds": int,
                      "proactive_talk_min_delay": int,
                      "proactive_talk_max_delay": int}
        on_trigger: 트리거 시 호출할 async 콜백
    """

    def __init__(self, conv_config: dict, on_trigger: AsyncCallback) -> None:
        self._timeout = conv_config.get("silence_timeout_seconds", 60)
        self._min_delay = conv_config.get("proactive_talk_min_delay", 30)
        self._max_delay = conv_config.get("proactive_talk_max_delay", 120)
        self._on_trigger = on_trigger

        self._last_activity = time.time()
        self._enabled = False
        self._running = False
        self._task: asyncio.Task | None = None

        logger.info(
            "선제 대화 엔진 초기화 (timeout=%ds, delay=%d~%ds)",
            self._timeout, self._min_delay, self._max_delay,
        )

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = value
        logger.info("선제 대화: %s", "활성화" if value else "비활성화")

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def last_activity_time(self) -> float:
        return self._last_activity

    def record_activity(self) -> None:
        """활동 기록 (타이머 리셋)"""
        self._last_activity = time.time()

    def get_elapsed_seconds(self) -> float:
        """마지막 활동 이후 경과 시간 (초)"""
        return time.time() - self._last_activity

    def should_trigger(self) -> bool:
        """트리거 조건 판정"""
        if not self._enabled:
            return False
        return self.get_elapsed_seconds() >= self._timeout

    async def start(self) -> None:
        """모니터링 루프 시작"""
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._monitor_loop())
        logger.info("선제 대화 모니터링 시작")

    async def stop(self) -> None:
        """모니터링 루프 중지"""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("선제 대화 모니터링 중지")

    async def _monitor_loop(self) -> None:
        """침묵 모니터링 루프"""
        while self._running:
            try:
                await asyncio.sleep(1)
                if self.should_trigger():
                    # 랜덤 지연
                    delay = random.uniform(self._min_delay, self._max_delay)
                    remaining = delay - self.get_elapsed_seconds() + self._timeout
                    if remaining > 0:
                        await asyncio.sleep(remaining)

                    # 트리거 조건 재확인 (지연 중 활동 있었을 수 있음)
                    if self.should_trigger():
                        logger.info("선제 대화 트리거 (침묵 %.0f초)", self.get_elapsed_seconds())
                        await self._on_trigger()
                        self.record_activity()  # 선제 대화 후 타이머 리셋

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("선제 대화 모니터링 오류: %s", e)
                await asyncio.sleep(5)
```

**Step 4: 테스트 실행하여 통과 확인**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_proactive.py -v`
Expected: 7 passed

**Step 5: Commit**

```bash
git add emotional-chat/src/character/proactive.py emotional-chat/tests/test_proactive.py
git commit -m "feat: ProactiveEngine 선제 대화 엔진 구현"
```

---

### Task 6: Character 모듈 export 정리 및 전체 테스트

**Files:**
- Modify: `emotional-chat/src/character/__init__.py`

**Step 1: __init__.py 확인**

`emotional-chat/src/character/__init__.py`는 Task 1에서 이미 작성됨. 확인만.

**Step 2: 전체 테스트 실행**

Run: `cd emotional-chat && source venv/bin/activate && python -m pytest tests/test_character.py tests/test_persona.py tests/test_evolution.py tests/test_proactive.py -v`
Expected: 모든 테스트 PASS

**Step 3: Commit**

```bash
git add emotional-chat/src/character/__init__.py
git commit -m "refactor: Character 모듈 export 정리"
```
