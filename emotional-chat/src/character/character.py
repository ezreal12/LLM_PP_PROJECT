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
    "speech_style": {"formality": 0.5, "emotionality": 0.5},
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
