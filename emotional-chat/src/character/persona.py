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
