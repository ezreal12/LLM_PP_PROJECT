"""chime.py 진입/종료/에러 로그 일관성 테스트 (W1-D)."""
import logging
import re

import pytest

from src.audio import chime


def test_chime_logs_entry_on_play(caplog):
    """진입 로그: '[chime] generate start volume=...' INFO 라인 검증."""
    with caplog.at_level(logging.INFO, logger="src.audio.chime"):
        chime.generate_chime(volume=0.3)

    entry_records = [
        r for r in caplog.records
        if r.levelno == logging.INFO
        and "[chime]" in r.getMessage()
        and "generate start" in r.getMessage()
    ]
    assert entry_records, f"진입 INFO 로그 누락. records={[r.getMessage() for r in caplog.records]}"
    assert "volume=" in entry_records[0].getMessage()


def test_chime_logs_complete_with_duration_ms(caplog):
    """종료 로그: '[chime] generate complete duration_ms=<int>' 검증."""
    with caplog.at_level(logging.INFO, logger="src.audio.chime"):
        chime.generate_chime(volume=0.2)

    complete_records = [
        r for r in caplog.records
        if r.levelno == logging.INFO
        and "[chime] generate complete" in r.getMessage()
    ]
    assert complete_records, f"종료 INFO 로그 누락. records={[r.getMessage() for r in caplog.records]}"
    msg = complete_records[0].getMessage()
    m = re.search(r"duration_ms=(\d+)", msg)
    assert m, f"duration_ms=<int> 패턴 누락: {msg}"
    assert int(m.group(1)) >= 0


def test_chime_logs_error_on_failure(caplog, monkeypatch):
    """실패 로그: 내부 톤 생성이 예외 던지면 'ERROR [chime] ... failed:' 라인 검증."""
    def _boom(*args, **kwargs):
        raise RuntimeError("synthetic-tone-failure")

    monkeypatch.setattr(chime, "_generate_tone", _boom)

    with caplog.at_level(logging.ERROR, logger="src.audio.chime"):
        with pytest.raises(RuntimeError, match="synthetic-tone-failure"):
            chime.generate_chime(volume=0.2)

    error_records = [
        r for r in caplog.records
        if r.levelno == logging.ERROR
        and "[chime]" in r.getMessage()
        and "failed" in r.getMessage()
    ]
    assert error_records, f"ERROR 로그 누락. records={[(r.levelname, r.getMessage()) for r in caplog.records]}"
    assert "synthetic-tone-failure" in error_records[0].getMessage()
