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

            # LLM에 진화 분석 요청 (raw 응답 사용 - JSON 포맷이므로 파싱 불필요)
            raw_text = await self._llm.raw_chat(
                user_message=prompt,
                system_prompt="당신은 캐릭터 성격 분석 전문가입니다. 반드시 JSON으로만 응답하세요.",
                history=[],
            )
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
        import re

        try:
            # 마크다운 코드 블록 제거
            code_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", raw, re.DOTALL)
            if code_match:
                raw = code_match.group(1).strip()
            # **{...}** 래핑 제거
            raw = raw.strip()
            if raw.startswith("**") and raw.endswith("**"):
                raw = raw[2:-2].strip()
            # JSON 추출 시도
            json_match = re.search(r"\{.*\}", raw, re.DOTALL)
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
