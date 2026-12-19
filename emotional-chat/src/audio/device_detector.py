"""USB 마이크 자동 감지 + 잭 출력 폴백 디바이스 디텍터.

`/proc/asound/cards`를 single source of truth로 파싱하고,
sounddevice(PortAudio) 인덱스 매핑을 수행하여 마이크/스피커를 결정한다.

정책:
  - 마이크: USB-Audio 드라이버 + capture 가능 첫 카드 (가장 작은 인덱스)
  - 스피커: ALSA card_id == "Headphones" (RPi 내장 3.5mm 잭) 고정 우선
           없으면 has_playback 가능한 첫 카드 (경고 노트)

본 모듈은 어떤 글로벌 상태도 캐싱하지 않으며, 호출 시마다 매번 enumerate한다.
"""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)

JACK_CARD_ID = "Headphones"  # bcm2835 onboard 3.5mm 잭의 안정적 ID

# /proc/asound/cards 첫 줄 정규식
# 예: " 0 [Headphones     ]: bcm2835_headpho - bcm2835 Headphones"
_CARD_LINE_RE = re.compile(
    r"^\s*(\d+)\s+\[(\S+)\s*\]:\s+(\S+)\s+-\s+(.+?)\s*$"
)

# /proc/asound/cardN/stream0 파싱용 정규식
# "Capture:" / "Playback:" 섹션 헤더 (라인 시작)
_STREAM_SECTION_RE = re.compile(r"^(Capture|Playback):\s*$")
# "    Rates: 48000, 44100" 형태 (들여쓰기 있음)
_STREAM_RATES_RE = re.compile(r"^\s+Rates:\s*([\d,\s]+?)\s*$")


def _parse_stream0(content: str) -> dict[str, tuple[int, ...]]:
    """`/proc/asound/cardN/stream0` 텍스트에서 Capture/Playback 섹션의 Rates 추출.

    - 한 섹션 내 여러 Altset의 Rates는 union
    - 결과는 내림차순 정렬 (native rate 우선)
    - 섹션이 없거나 Rates 라인이 없으면 빈 튜플
    """
    capture: set[int] = set()
    playback: set[int] = set()
    current: Optional[str] = None  # "capture" | "playback" | None

    for line in content.splitlines():
        sec_m = _STREAM_SECTION_RE.match(line)
        if sec_m:
            current = sec_m.group(1).lower()
            continue
        if current is None:
            continue
        rates_m = _STREAM_RATES_RE.match(line)
        if not rates_m:
            continue
        for token in rates_m.group(1).split(","):
            token = token.strip()
            if not token.isdigit():
                continue
            rate = int(token)
            if current == "capture":
                capture.add(rate)
            elif current == "playback":
                playback.add(rate)

    return {
        "capture": tuple(sorted(capture, reverse=True)),
        "playback": tuple(sorted(playback, reverse=True)),
    }


@dataclass(frozen=True)
class AudioCard:
    index: int
    card_id: str
    driver: str
    description: str
    has_capture: bool
    has_playback: bool
    is_usb: bool
    supported_capture_rates: tuple[int, ...] = ()
    supported_playback_rates: tuple[int, ...] = ()


@dataclass(frozen=True)
class AudioDeviceSelection:
    input_card: Optional[AudioCard]
    output_card: Optional[AudioCard]
    input_pa_index: Optional[int]
    output_pa_index: Optional[int]
    notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Card enumeration
# ---------------------------------------------------------------------------

def list_alsa_cards(proc_root: str = "/proc/asound") -> list[AudioCard]:
    """`/proc/asound/cards` 파싱 + cardN/pcm*c|pcm*p 존재로 capability 판별."""
    cards_path = os.path.join(proc_root, "cards")
    if not os.path.isfile(cards_path):
        logger.warning("ALSA cards 파일 없음: %s", cards_path)
        return []

    try:
        with open(cards_path, "r", encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        logger.error("ALSA cards 파일 읽기 실패: %s", e)
        return []

    cards: list[AudioCard] = []
    for line in text.splitlines():
        m = _CARD_LINE_RE.match(line)
        if not m:
            continue
        idx = int(m.group(1))
        card_id = m.group(2)
        driver = m.group(3)
        description = m.group(4).strip()

        card_dir = os.path.join(proc_root, f"card{idx}")
        has_capture = False
        has_playback = False
        if os.path.isdir(card_dir):
            try:
                for entry in os.listdir(card_dir):
                    # pcmNc = capture, pcmNp = playback
                    if re.match(r"^pcm\d+c$", entry):
                        has_capture = True
                    elif re.match(r"^pcm\d+p$", entry):
                        has_playback = True
            except OSError as e:
                logger.warning("card%d 디렉토리 읽기 실패: %s", idx, e)

        # stream0 파싱: native sample-rate 추출 (없으면 빈 튜플)
        capture_rates: tuple[int, ...] = ()
        playback_rates: tuple[int, ...] = ()
        stream0_path = os.path.join(card_dir, "stream0")
        if os.path.isfile(stream0_path):
            try:
                with open(stream0_path, "r", encoding="utf-8") as sf:
                    parsed = _parse_stream0(sf.read())
                capture_rates = parsed["capture"]
                playback_rates = parsed["playback"]
            except OSError as e:
                logger.warning("card%d/stream0 읽기 실패: %s", idx, e)

        logger.info(
            "[audio-detect] card=%d driver=%s cap_rates=%s pb_rates=%s",
            idx,
            driver,
            capture_rates,
            playback_rates,
        )

        cards.append(
            AudioCard(
                index=idx,
                card_id=card_id,
                driver=driver,
                description=description,
                has_capture=has_capture,
                has_playback=has_playback,
                is_usb=(driver == "USB-Audio"),
                supported_capture_rates=capture_rates,
                supported_playback_rates=playback_rates,
            )
        )

    return cards


# ---------------------------------------------------------------------------
# PortAudio index mapping
# ---------------------------------------------------------------------------

def find_portaudio_index(card_index: int, kind: str) -> Optional[int]:
    """sounddevice.query_devices()에서 'hw:{card_index},0'을 포함하는 항목 찾기.

    kind == "input"  → max_input_channels > 0 인 항목만
    kind == "output" → max_output_channels > 0 인 항목만
    """
    if kind not in ("input", "output"):
        raise ValueError(f"kind는 'input'|'output' 이어야 함, got {kind!r}")

    try:
        import sounddevice as sd  # 임포트 실패해도 모듈 로딩은 가능해야 함
    except Exception as e:  # pragma: no cover
        logger.error("sounddevice 임포트 실패: %s", e)
        return None

    try:
        devices = sd.query_devices()
    except Exception as e:
        logger.error("sounddevice.query_devices 실패: %s", e)
        return None

    needle = f"hw:{card_index},"
    for i, dev in enumerate(devices):
        # dev는 dict-like (sounddevice는 dict 또는 DeviceList Entry 반환)
        try:
            name = dev["name"] if isinstance(dev, dict) else dev.get("name", "")  # type: ignore[union-attr]
            max_in = dev["max_input_channels"] if isinstance(dev, dict) else dev.get("max_input_channels", 0)
            max_out = dev["max_output_channels"] if isinstance(dev, dict) else dev.get("max_output_channels", 0)
        except Exception:
            continue
        if needle not in name:
            continue
        if kind == "input" and max_in > 0:
            return i
        if kind == "output" and max_out > 0:
            return i
    return None


# ---------------------------------------------------------------------------
# Selection policies
# ---------------------------------------------------------------------------

def select_input(
    cards: list[AudioCard], config_value: str
) -> tuple[Optional[AudioCard], list[str]]:
    """입력 마이크 선택.

    1) config_value != "auto" → 결정 위임 (None) + 노트
    2) USB-Audio + has_capture 인 카드 중 인덱스 최소 선택
    3) 없으면 None + "USB 마이크 미감지" 노트
    """
    notes: list[str] = []
    if config_value != "auto":
        notes.append(
            f"입력 사용자 지정값 통과: '{config_value}' (sounddevice 위임)"
        )
        return None, notes

    usb_capture = sorted(
        [c for c in cards if c.is_usb and c.has_capture],
        key=lambda c: c.index,
    )
    if not usb_capture:
        notes.append("USB 마이크 미감지 — 입력 디바이스 없음")
        return None, notes

    if len(usb_capture) > 1:
        names = ", ".join(f"card{c.index}({c.description})" for c in usb_capture)
        notes.append(f"복수 USB 마이크 감지 — 첫 카드 사용: {names}")

    return usb_capture[0], notes


def select_output(
    cards: list[AudioCard], config_value: str
) -> tuple[Optional[AudioCard], list[str]]:
    """출력 스피커 선택. USB 스피커 미지원, 잭 고정 정책.

    1) config_value != "auto" → None + 노트
    2) card_id == "Headphones" + has_playback → 잭 사용
    3) 없으면 has_playback 가능한 첫 카드 + 경고
    4) 없으면 None + "재생 디바이스 없음"
    """
    notes: list[str] = []
    if config_value != "auto":
        notes.append(
            f"출력 사용자 지정값 통과: '{config_value}' (sounddevice 위임)"
        )
        return None, notes

    jack = next(
        (c for c in cards if c.card_id == JACK_CARD_ID and c.has_playback),
        None,
    )
    if jack is not None:
        return jack, notes

    fallbacks = sorted(
        [c for c in cards if c.has_playback],
        key=lambda c: c.index,
    )
    if fallbacks:
        notes.append(
            f"잭(Headphones) 카드 미감지 — 폴백 사용: card{fallbacks[0].index} "
            f"({fallbacks[0].description})"
        )
        return fallbacks[0], notes

    notes.append("재생 디바이스 없음 — 출력 카드 미감지")
    return None, notes


# ---------------------------------------------------------------------------
# End-to-end detection
# ---------------------------------------------------------------------------

def detect_audio_devices(
    config_input: str = "auto",
    config_output: str = "auto",
    proc_root: str = "/proc/asound",
) -> AudioDeviceSelection:
    """엔드 투 엔드 감지.

    마이크: USB 우선 / 출력: 잭 고정.
    PortAudio 인덱스는 카드 결정 후 sounddevice.query_devices()에서 매핑.
    """
    cards = list_alsa_cards(proc_root=proc_root)
    notes: list[str] = []

    if not cards:
        notes.append(
            f"ALSA 카드 enumerate 실패 또는 0개 — proc_root={proc_root}"
        )
        return AudioDeviceSelection(
            input_card=None,
            output_card=None,
            input_pa_index=None,
            output_pa_index=None,
            notes=notes,
        )

    in_card, in_notes = select_input(cards, config_input)
    out_card, out_notes = select_output(cards, config_output)
    notes.extend(in_notes)
    notes.extend(out_notes)

    in_pa = (
        find_portaudio_index(in_card.index, "input") if in_card is not None else None
    )
    out_pa = (
        find_portaudio_index(out_card.index, "output") if out_card is not None else None
    )

    if in_card is not None and in_pa is None:
        notes.append(
            f"PortAudio input 인덱스 매핑 실패 — card{in_card.index} ({in_card.description})"
        )
    if out_card is not None and out_pa is None:
        notes.append(
            f"PortAudio output 인덱스 매핑 실패 — card{out_card.index} ({out_card.description})"
        )

    return AudioDeviceSelection(
        input_card=in_card,
        output_card=out_card,
        input_pa_index=in_pa,
        output_pa_index=out_pa,
        notes=notes,
    )
