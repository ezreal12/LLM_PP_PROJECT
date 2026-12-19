"""ALSA 시스템 볼륨 제어.

RPi bcm2835 Headphones 카드의 PCM 볼륨을 amixer로 제어한다.
"""
import logging
import re
import subprocess

logger = logging.getLogger(__name__)

_CARD = "Headphones"
_CONTROL = "PCM"


def _parse_volume_percent(amixer_output: str) -> int | None:
    """amixer 출력에서 [XX%] 패턴을 파싱."""
    match = re.search(r"\[(\d+)%\]", amixer_output)
    return int(match.group(1)) if match else None


def set_system_volume(volume_percent: int) -> bool:
    """ALSA 시스템 볼륨 설정 (0~100%). 성공 여부 반환."""
    volume_percent = max(0, min(100, volume_percent))
    try:
        result = subprocess.run(
            ["amixer", "-c", _CARD, "sset", _CONTROL, f"{volume_percent}%"],
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode == 0:
            actual = _parse_volume_percent(result.stdout)
            logger.info("시스템 볼륨 설정: %d%% (실제: %s%%)", volume_percent, actual)
            return True
        else:
            logger.error("시스템 볼륨 설정 실패: %s", result.stderr)
            return False
    except Exception as e:
        logger.error("amixer 실행 오류: %s", e)
        return False


def get_system_volume() -> int | None:
    """현재 ALSA 시스템 볼륨 조회 (0~100%). 실패 시 None."""
    try:
        result = subprocess.run(
            ["amixer", "-c", _CARD, "sget", _CONTROL],
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode == 0:
            return _parse_volume_percent(result.stdout)
        return None
    except Exception as e:
        logger.error("볼륨 조회 오류: %s", e)
        return None
