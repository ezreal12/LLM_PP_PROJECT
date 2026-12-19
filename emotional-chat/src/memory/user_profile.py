"""사용자 프로필 관리

사용자의 닉네임, 핵심 프로필(identity/preference), 선호도 등을 관리하고 파일에 저장한다.
v2: known_facts를 identity_facts + preference_facts로 분리하여 무한 증가를 방지한다.
"""
import json
import logging
import os
from copy import deepcopy
from datetime import datetime

logger = logging.getLogger(__name__)

# 카테고리별 최대 항목 수
_MAX_FACTS_PER_CATEGORY = 10

DEFAULT_PROFILE = {
    "version": 2,
    "nickname": "",
    "identity_facts": [],    # 최대 10개: 이름, 직업, 가족 등 불변 정보
    "preference_facts": [],  # 최대 10개: 좋아하는 것, 취향 등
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
        logger.info("[user-profile] load 시작 path=%s", self._file_path)
        self._profile = self._load()
        logger.info(
            "[user-profile] load 완료 path=%s nickname=%r identity=%d preference=%d",
            self._file_path,
            self._profile.get("nickname", ""),
            len(self._profile.get("identity_facts", [])),
            len(self._profile.get("preference_facts", [])),
        )

    def _load(self) -> dict:
        """프로필 파일 로드 (v1→v2 마이그레이션 포함)"""
        if os.path.exists(self._file_path):
            with open(self._file_path, "r", encoding="utf-8") as f:
                profile = json.load(f)

            # v1→v2 마이그레이션: known_facts → identity_facts + preference_facts
            if profile.get("version", 1) < 2:
                profile = self._migrate_v1_to_v2(profile)

            return profile
        return deepcopy(DEFAULT_PROFILE)

    def _migrate_v1_to_v2(self, old_profile: dict) -> dict:
        """v1 프로필을 v2로 마이그레이션

        기존 known_facts를 모두 identity_facts로 이관한다.
        (카테고리 분류가 없으므로 identity로 기본 처리)
        """
        new_profile = deepcopy(DEFAULT_PROFILE)
        new_profile["nickname"] = old_profile.get("nickname", "")
        new_profile["preferences"] = old_profile.get("preferences", {})
        new_profile["last_interaction"] = old_profile.get("last_interaction")

        # 기존 known_facts → identity_facts (최대 10개)
        old_facts = old_profile.get("known_facts", [])
        new_profile["identity_facts"] = old_facts[:_MAX_FACTS_PER_CATEGORY]

        logger.info(
            "[user-profile] migrate v1→v2 완료 known_facts=%d identity_facts=%d",
            len(old_facts),
            len(new_profile["identity_facts"]),
        )
        return new_profile

    def _save(self) -> None:
        """프로필 파일 저장"""
        self._profile["last_interaction"] = datetime.now().isoformat()
        try:
            with open(self._file_path, "w", encoding="utf-8") as f:
                json.dump(self._profile, f, ensure_ascii=False, indent=2)
            logger.debug("[user-profile] save 완료 path=%s", self._file_path)
        except OSError as e:
            logger.error(
                "[user-profile] save 실패: %s path=%s", e, self._file_path
            )
            raise

    def get_profile(self) -> dict:
        """프로필 반환 (하위 호환성: known_facts = identity + preference 합침)"""
        profile = deepcopy(self._profile)
        profile["known_facts"] = (
            profile.get("identity_facts", [])
            + profile.get("preference_facts", [])
        )
        return profile

    def update_nickname(self, nickname: str) -> None:
        """닉네임 업데이트"""
        self._profile["nickname"] = nickname
        self._save()
        logger.info("[user-profile] update_nickname 완료 nickname=%r", nickname)

    def add_known_fact(self, fact: str, category: str = "identity") -> None:
        """알려진 사실 추가 (중복 방지, 카테고리별 최대 10개 제한)

        Args:
            fact: 추가할 사실 문자열
            category: "identity" 또는 "preference"
        """
        key = self._category_key(category)
        facts_list = self._profile.get(key, [])

        # 중복 방지
        if fact in facts_list:
            logger.debug(
                "[user-profile] add_fact skip 중복 key=%s fact=%r",
                key, fact[:30],
            )
            return

        facts_list.append(fact)

        # 최대 개수 초과 시 가장 오래된 것 제거
        if len(facts_list) > _MAX_FACTS_PER_CATEGORY:
            removed = facts_list.pop(0)
            logger.debug(
                "[user-profile] add_fact overflow key=%s removed=%r",
                key, removed,
            )

        self._profile[key] = facts_list
        self._save()
        logger.debug(
            "[user-profile] add_fact 완료 key=%s fact=%r size=%d",
            key, fact, len(facts_list),
        )

    def update_core_profile(self, facts: list[dict]) -> None:
        """기억 추출기에서 핵심 프로필 업데이트 시 사용

        Args:
            facts: [{"content": str, "category": "identity"|"preference"}, ...]
        """
        logger.info(
            "[user-profile] update_core 시작 requested=%d", len(facts)
        )
        applied = 0
        for item in facts:
            content = item.get("content", "")
            category = item.get("category", "identity")
            if content:
                self.add_known_fact(content, category=category)
                applied += 1
        logger.info(
            "[user-profile] update_core 완료 requested=%d applied=%d",
            len(facts), applied,
        )

    def update_preference(self, key: str, value: str) -> None:
        """선호도 업데이트"""
        self._profile["preferences"][key] = value
        self._save()

    def remove_known_fact(self, fact: str, category: str = "identity") -> bool:
        """특정 사실 삭제

        Args:
            fact: 삭제할 사실 문자열
            category: "identity" 또는 "preference"

        Returns:
            삭제 성공 시 True, 해당 사실이 없으면 False
        """
        key = self._category_key(category)
        facts = self._profile.get(key, [])
        if fact in facts:
            facts.remove(fact)
            self._save()
            logger.debug(
                "[user-profile] remove_fact 완료 key=%s fact=%r", key, fact[:30]
            )
            return True
        logger.debug(
            "[user-profile] remove_fact 실패: 미존재 key=%s fact=%r",
            key, fact[:30],
        )
        return False

    def remove_preference(self, key: str) -> bool:
        """특정 선호도 항목 삭제

        Args:
            key: 삭제할 선호도 키

        Returns:
            삭제 성공 시 True, 해당 키가 없으면 False
        """
        prefs = self._profile.get("preferences", {})
        if key in prefs:
            del prefs[key]
            self._save()
            logger.debug("[user-profile] remove_preference 완료 key=%s", key)
            return True
        logger.debug(
            "[user-profile] remove_preference 실패: 미존재 key=%s", key
        )
        return False

    def reset_profile(self) -> None:
        """프로필을 기본값으로 초기화

        모든 사용자 데이터를 삭제하고 DEFAULT_PROFILE로 복원한다.
        """
        old_identity = len(self._profile.get("identity_facts", []))
        old_preference = len(self._profile.get("preference_facts", []))
        old_prefs = len(self._profile.get("preferences", {}))
        self._profile = deepcopy(DEFAULT_PROFILE)
        self._save()
        logger.warning(
            "[user-profile] reset 완료 path=%s identity=%d preference=%d prefs=%d",
            self._file_path, old_identity, old_preference, old_prefs,
        )

    @staticmethod
    def _category_key(category: str) -> str:
        """카테고리 문자열을 프로필 dict 키로 변환"""
        if category == "preference":
            return "preference_facts"
        return "identity_facts"
