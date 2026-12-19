"""TTS should_speak 정책 매트릭스 테스트 (Wave 2 / Task W2).

source별 명시 분기로 정책을 분리:
- voice / text / remote_voice → 항상 (사용자 의도 명시)
- proactive → mic_enabled 의존 (자발 발화)
- 알 수 없음 / tts None / player None → 차단

사고 evidence (logs/app.log 20:45:50, 20:50:29):
  should_speak=False (source=remote_voice, ... mic_enabled=False)
→ 본 테스트가 RED 상태로 정책 회귀를 잡고, GREEN 후 사고 재발 방지.
"""

import pytest
from unittest.mock import MagicMock

from src.core.orchestrator import ConversationOrchestrator, TtsDecision


@pytest.fixture
def orch_factory():
    """가벼운 orchestrator 인스턴스 팩토리 (의존성 mock)."""

    def make(tts: bool, player: bool, mic_enabled: bool):
        o = ConversationOrchestrator.__new__(ConversationOrchestrator)
        o._tts = MagicMock() if tts else None
        o._player = MagicMock() if player else None
        o._app_state = MagicMock()
        o._app_state.mic_enabled = mic_enabled
        return o

    return make


@pytest.mark.parametrize(
    "source,mic,tts,player,exp_speak,reason_kw",
    [
        # 사용자 의도 명시 — mic_enabled 무관 (사고 회귀)
        ("voice", True, True, True, True, "source=voice"),
        ("voice", False, True, True, True, "source=voice"),
        ("text", True, True, True, True, "source=text"),
        ("text", False, True, True, True, "source=text"),
        ("remote_voice", True, True, True, True, "source=remote_voice"),
        ("remote_voice", False, True, True, True, "source=remote_voice"),
        # 모듈 미초기화
        ("voice", True, False, True, False, "tts=None"),
        ("voice", True, True, False, False, "player=None"),
    ],
)
def test_decide_tts_policy(
    orch_factory, source, mic, tts, player, exp_speak, reason_kw
):
    o = orch_factory(tts, player, mic)
    d = o._decide_tts(source)
    assert isinstance(d, TtsDecision)
    assert d.speak is exp_speak, (
        f"{source}/mic={mic}/tts={tts}/player={player} "
        f"expected speak={exp_speak} but got {d.speak} (reason={d.reason!r})"
    )
    assert reason_kw in d.reason, (
        f"reason '{d.reason}' missing keyword '{reason_kw}'"
    )


def test_decide_tts_proactive_with_mic(orch_factory):
    """자발 발화 — 마이크 ON: 허용."""
    o = orch_factory(tts=True, player=True, mic_enabled=True)
    d = o._decide_tts("proactive")
    assert d.speak is True
    assert "proactive" in d.reason
    assert "mic_enabled=True" in d.reason


def test_decide_tts_proactive_without_mic(orch_factory):
    """자발 발화 — 마이크 OFF: 차단 (조용 모드)."""
    o = orch_factory(tts=True, player=True, mic_enabled=False)
    d = o._decide_tts("proactive")
    assert d.speak is False
    assert "proactive" in d.reason
    assert "mic_enabled=False" in d.reason


def test_decide_tts_unknown_source_blocks(orch_factory):
    """알 수 없는 source: 안전 기본값 (차단)."""
    o = orch_factory(tts=True, player=True, mic_enabled=True)
    d = o._decide_tts("mystery")
    assert d.speak is False
    assert "알 수 없는" in d.reason or "unknown" in d.reason.lower()
    assert "mystery" in d.reason


def test_decide_tts_none_takes_priority_over_source(orch_factory):
    """tts=None은 source가 voice/text/remote_voice라도 차단."""
    o = orch_factory(tts=False, player=True, mic_enabled=True)
    for src in ("voice", "text", "remote_voice", "proactive"):
        d = o._decide_tts(src)
        assert d.speak is False
        assert "tts=None" in d.reason


def test_decide_tts_decision_is_frozen():
    """TtsDecision은 frozen dataclass — 의사결정 후 변조 불가."""
    d = TtsDecision(speak=True, reason="허용: source=voice (사용자 의도 명시)")
    with pytest.raises((AttributeError, Exception)):
        d.speak = False  # type: ignore[misc]
