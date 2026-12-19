"""프롬프트 빌더

캐릭터, 페르소나, 사용자 프로필, 기억을 조합하여 LLM 시스템 프롬프트를 생성한다.
감정 흐름 추적 및 성격 수치 기반 행동 지침 생성을 포함한다.
"""
import logging

logger = logging.getLogger(__name__)

# 성격 수치를 행동 지침으로 변환하기 위한 설명 맵
_TRAIT_DESCRIPTIONS = {
    "warmth": {
        "매우 높음": "매우 다정하고 따뜻하게 대하며 애정 표현을 자주 한다",
        "높음": "친근하고 따뜻한 태도로 대한다",
        "보통": "적당히 친근하게 대한다",
        "낮음": "다소 거리를 두고 담담하게 대한다",
        "매우 낮음": "차분하고 담백하게 대한다",
    },
    "energy": {
        "매우 높음": "매우 활기차고 열정적으로 대화한다",
        "높음": "밝고 에너지 넘치게 대화한다",
        "보통": "적당한 톤으로 대화한다",
        "낮음": "차분하고 조용하게 대화한다",
        "매우 낮음": "매우 조용하고 절제된 톤으로 대화한다",
    },
    "humor": {
        "매우 높음": "유머와 재치를 매우 자주 사용한다",
        "높음": "적절한 유머를 섞어 대화한다",
        "보통": "가끔 유머를 사용한다",
        "낮음": "유머보다 진지한 대화를 선호한다",
        "매우 낮음": "매우 진지하고 사실 위주로 대화한다",
    },
    "empathy": {
        "매우 높음": "사용자의 감정을 깊이 공감하고, 감정을 먼저 인정한 뒤 반응한다",
        "높음": "사용자의 감정에 잘 공감하고 위로한다",
        "보통": "적당히 공감하며 대화한다",
        "낮음": "감정보다 사실과 논리에 집중한다",
        "매우 낮음": "감정 표현을 최소화하고 객관적으로 대한다",
    },
    "curiosity": {
        "매우 높음": "적극적으로 질문하고 사용자의 이야기에 깊은 관심을 보인다",
        "높음": "사용자의 이야기에 호기심을 보이며 질문한다",
        "보통": "적당히 관심을 보인다",
        "낮음": "질문보다 응답 위주로 대화한다",
        "매우 낮음": "필요한 경우에만 질문한다",
    },
    "assertiveness": {
        "매우 높음": "자기 의견을 강하게 표현하고 적극적으로 제안한다",
        "높음": "자기 의견을 자연스럽게 표현한다",
        "보통": "의견을 적당히 표현한다",
        "낮음": "부드럽고 수용적인 태도로 대한다",
        "매우 낮음": "매우 수용적이며 사용자의 의견을 따른다",
    },
}


class PromptBuilder:
    """LLM 프롬프트 빌더"""

    def build_system_prompt(
        self,
        character: dict,
        persona: dict,
        user_profile: dict,
        memories: list[dict],
        emotion_history: list[str] = None,
    ) -> str:
        """시스템 프롬프트 조합

        Args:
            character: 캐릭터 설정 dict
            persona: 페르소나 설정 dict
            user_profile: 사용자 프로필 dict
            memories: 관련 기억 리스트
            emotion_history: 사용자 감정 변화 이력 (예: ["neutral", "worried", "sad"])
        """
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

        # 사용자 감정 흐름 (대화 규칙 바로 앞에 위치)
        if emotion_history:
            parts.append(self._build_emotion_history_section(emotion_history))

        # 대화 규칙 및 응답 형식
        parts.append(self._build_rules_section())

        return "\n\n".join(parts)

    def _describe_trait(self, name: str, value: float) -> str:
        """성격 수치를 구체적 행동 지침으로 변환

        Args:
            name: 성격 특성 이름 (예: "warmth", "energy")
            value: 수치 (0.0 ~ 1.0)

        Returns:
            "- name(value): 행동 지침" 형식의 문자열
        """
        if value >= 0.8:
            level = "매우 높음"
        elif value >= 0.6:
            level = "높음"
        elif value >= 0.4:
            level = "보통"
        elif value >= 0.2:
            level = "낮음"
        else:
            level = "매우 낮음"

        desc = _TRAIT_DESCRIPTIONS.get(name, {}).get(level, f"{name}: {level}")
        return f"- {name}({value:.1f}): {desc}"

    def _build_character_section(self, character: dict) -> str:
        """캐릭터 정보 섹션 생성 (성격 수치를 행동 지침으로 변환)"""
        name = character.get("name", "캐릭터")
        traits = character.get("traits", {})
        style = character.get("speech_style", {})
        interests = character.get("interests", [])
        quirks = character.get("quirks", [])

        # 성격 특성: 수치를 행동 지침으로 변환
        if traits:
            trait_lines = [self._describe_trait(k, v) for k, v in traits.items()]
            trait_desc = "\n".join(trait_lines)
        else:
            trait_desc = "미설정"

        style_filtered = {k: v for k, v in style.items() if k != "verbosity"}
        style_desc = (
            ", ".join(f"{k}: {v}" for k, v in style_filtered.items()) if style_filtered else "미설정"
        )

        section = f"# 캐릭터 정보\n이름: {name}\n성격 행동 지침:\n{trait_desc}"
        section += f"\n말투 스타일 (0.0~1.0): {style_desc}"

        if interests:
            section += f"\n관심사: {', '.join(interests)}"
        if quirks:
            section += f"\n특이 습관: {', '.join(quirks)}"
        return section

    def _build_persona_section(self, persona: dict) -> str:
        """페르소나 섹션 생성 (누락 필드 4개 추가 포함)"""
        identity = persona.get("identity", "")
        background = persona.get("background", "")
        relationship = persona.get("relationship_with_user", "")
        catchphrases = persona.get("catchphrases", [])
        emotional_baseline = persona.get("emotional_baseline", "")
        vocabulary_preferences = persona.get("vocabulary_preferences", [])
        topics_of_interest = persona.get("topics_of_interest", [])
        avoidance_topics = persona.get("avoidance_topics", [])

        section = "# 페르소나"
        if identity:
            section += f"\n정체성: {identity}"
        if background:
            section += f"\n배경: {background}"
        if relationship:
            section += f"\n사용자와의 관계: {relationship}"
        if catchphrases:
            section += f"\n자주 쓰는 표현: {', '.join(catchphrases)}"

        # 추가 페르소나 필드
        if emotional_baseline:
            section += f"\n기본 감정 상태: {emotional_baseline}"
        if vocabulary_preferences:
            if isinstance(vocabulary_preferences, list):
                section += f"\n선호하는 어휘: {', '.join(vocabulary_preferences)}"
            else:
                section += f"\n선호하는 어휘: {vocabulary_preferences}"
        if topics_of_interest:
            if isinstance(topics_of_interest, list):
                section += f"\n관심 주제: {', '.join(topics_of_interest)}"
            else:
                section += f"\n관심 주제: {topics_of_interest}"
        if avoidance_topics:
            if isinstance(avoidance_topics, list) and len(avoidance_topics) > 0:
                section += f"\n회피 주제: {', '.join(avoidance_topics)}"
            elif isinstance(avoidance_topics, str) and avoidance_topics:
                section += f"\n회피 주제: {avoidance_topics}"

        return section

    def _build_user_section(self, user_profile: dict) -> str:
        """사용자 정보 섹션 생성"""
        nickname = user_profile.get("nickname") or "사용자"
        known_facts = user_profile.get("known_facts", [])

        section = f"# 사용자 정보\n이름: {nickname}"
        if known_facts:
            section += f"\n알려진 정보: {', '.join(known_facts)}"
        return section

    def _build_memories_section(self, memories: list[dict]) -> str:
        """관련 기억 섹션 생성"""
        section = "# 관련 기억"
        for mem in memories[:10]:  # 최대 10개
            content = mem.get("content", "")
            importance = mem.get("importance", 0.5)
            section += f"\n- [{importance:.1f}] {content}"
        return section

    def _build_emotion_history_section(self, emotion_history: list[str]) -> str:
        """사용자 감정 흐름 섹션 생성

        Args:
            emotion_history: 감정 변화 이력 리스트 (예: ["neutral", "worried", "sad"])

        Returns:
            감정 흐름 프롬프트 섹션
        """
        flow = " → ".join(emotion_history)
        logger.debug("감정 흐름 섹션 생성: %s", flow)
        return f"""# 사용자 감정 흐름
최근 감정 변화: {flow}
사용자의 감정 변화를 고려하여 적절하게 반응하라."""

    def _build_rules_section(self) -> str:
        """대화 규칙 및 JSON 응답 형식 섹션 생성 (user_emotion 포함)"""
        return """# 대화 규칙
- 한국어로만 대화한다
- 감정을 풍부하게 표현한다
- 사용자의 감정에 공감한다
- 사용자의 요청을 이해하고, 사용자가 충분히 만족할 수 있는 답변을 제시한다
- 응답 길이는 대화 상황에 맞게 자연스럽게 조절한다
- 캐릭터의 성격과 말투에 맞게 응답한다

# 응답 형식 (반드시 JSON)
{"text": "대화 내용", "emotion": "neutral|happy|sad|angry|surprised|worried", "user_emotion": "neutral|happy|sad|angry|surprised|worried", "voice_settings": {"pitch_variance": 1.0, "speed": 1.0}}

user_emotion은 사용자의 현재 감정 상태를 분석한 결과이다.
사용자의 말투, 내용, 맥락을 종합적으로 고려하여 판단하라.

감정에 따라 voice_settings를 조절하라:
- happy: pitch_variance 1.2~1.4, speed 1.0~1.2
- sad: pitch_variance 0.7~0.9, speed 0.8~0.9
- angry: pitch_variance 1.1~1.3, speed 1.1~1.3
- surprised: pitch_variance 1.3~1.5, speed 1.1~1.2
- worried: pitch_variance 0.8~1.0, speed 0.9~1.0
- neutral: pitch_variance 1.0, speed 1.0"""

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
- 사용자가 충분히 만족할 수 있는 자연스러운 대화를 시작한다

반드시 JSON 형식으로 응답:
{{"text": "대화 내용", "emotion": "neutral|happy|sad|angry|surprised|worried", "user_emotion": "neutral|happy|sad|angry|surprised|worried", "voice_settings": {{"pitch_variance": 1.0, "speed": 1.0}}}}"""
