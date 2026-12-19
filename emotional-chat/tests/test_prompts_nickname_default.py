"""PromptBuilder nickname 기본값 처리 테스트"""
import sys
sys.path.insert(0, "/home/ubuntu/first/emotional-chat")

from src.llm.prompts import PromptBuilder


def test_nickname_empty_string_uses_default():
    """nickname이 빈 문자열일 때 '사용자' 기본값 사용"""
    builder = PromptBuilder()
    user_profile = {"nickname": "", "known_facts": []}
    result = builder._build_user_section(user_profile)
    assert "이름: 사용자" in result, f"Expected '이름: 사용자' in result, got: {result!r}"


def test_nickname_set_value_uses_it():
    """nickname이 설정된 경우 해당 값 사용"""
    builder = PromptBuilder()
    user_profile = {"nickname": "홍길동", "known_facts": []}
    result = builder._build_user_section(user_profile)
    assert "이름: 홍길동" in result


def test_nickname_missing_key_uses_default():
    """nickname 키가 없을 때 '사용자' 기본값 사용"""
    builder = PromptBuilder()
    user_profile = {"known_facts": []}
    result = builder._build_user_section(user_profile)
    assert "이름: 사용자" in result


def test_known_facts_injected_into_prompt():
    """known_facts가 프롬프트에 포함됨"""
    builder = PromptBuilder()
    user_profile = {"nickname": "홍길동", "known_facts": ["30세", "개발자"]}
    result = builder._build_user_section(user_profile)
    assert "30세" in result
    assert "개발자" in result


def test_empty_known_facts_not_in_prompt():
    """known_facts가 비어있으면 '알려진 정보' 섹션 없음"""
    builder = PromptBuilder()
    user_profile = {"nickname": "홍길동", "known_facts": []}
    result = builder._build_user_section(user_profile)
    assert "알려진 정보" not in result
