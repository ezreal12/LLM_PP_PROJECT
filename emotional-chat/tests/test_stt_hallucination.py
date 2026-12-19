import pytest
from src.speech.stt_whisper import is_hallucination, is_no_speech


class TestHallucinationFilter:
    def test_normal_text_passes(self):
        blacklist = ["시청해주셔서 감사합니다", "구독과 좋아요"]
        assert not is_hallucination("오늘 날씨가 좋아요", blacklist)

    def test_blacklisted_text_blocked(self):
        blacklist = ["시청해주셔서 감사합니다", "구독과 좋아요"]
        assert is_hallucination("시청해주셔서 감사합니다", blacklist)

    def test_partial_match_blocked(self):
        blacklist = ["감사합니다"]
        assert is_hallucination("네 시청해주셔서 감사합니다 여러분", blacklist)

    def test_empty_text_blocked(self):
        assert is_hallucination("", [])

    def test_whitespace_only_blocked(self):
        assert is_hallucination("   ", [])

    def test_empty_blacklist_passes_normal(self):
        assert not is_hallucination("안녕하세요", [])


class TestNoSpeechProbFilter:
    def test_high_prob_rejected(self):
        assert is_no_speech(0.8, threshold=0.6)

    def test_low_prob_accepted(self):
        assert not is_no_speech(0.3, threshold=0.6)

    def test_boundary_accepted(self):
        assert not is_no_speech(0.6, threshold=0.6)

    def test_exact_above_rejected(self):
        assert is_no_speech(0.601, threshold=0.6)
