"""Unit tests for src.audio.device_detector.

8 scenarios per Wave 1 / Task W1-A of
docs/plans/2026-04-28-usb-mic-auto-detect-init.md
"""
from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from src.audio.device_detector import (
    AudioCard,
    AudioDeviceSelection,
    JACK_CARD_ID,
    detect_audio_devices,
    find_portaudio_index,
    list_alsa_cards,
    select_input,
    select_output,
)


# ---------------------------------------------------------------------------
# Helpers — proc_root fixture builders
# ---------------------------------------------------------------------------

CARDS_LINE_HEADPHONES = (
    " 0 [Headphones     ]: bcm2835_headpho - bcm2835 Headphones\n"
    "                      bcm2835 Headphones\n"
)
CARDS_LINE_USB = (
    " 1 [Device         ]: USB-Audio - USB PnP Sound Device\n"
    "                      C-Media Electronics Inc. USB PnP Sound Device "
    "at usb-0000:01:00.0-1.4, full spe\n"
)
CARDS_LINE_USB2 = (
    " 2 [Device_1       ]: USB-Audio - Another USB Mic\n"
    "                      Generic USB Mic\n"
)
CARDS_LINE_DUPLEX = (
    " 3 [Duplex         ]: USB-Audio - USB Duplex\n"
    "                      USB Duplex Card\n"
)


def _make_proc_root(tmp_path: Path, cards_text: str, card_dirs: dict[int, list[str]]) -> Path:
    """Create a fake /proc/asound layout under tmp_path."""
    proc = tmp_path / "asound"
    proc.mkdir()
    (proc / "cards").write_text(cards_text)
    for idx, pcm_files in card_dirs.items():
        d = proc / f"card{idx}"
        d.mkdir()
        for f in pcm_files:
            (d / f).mkdir()
    return proc


# ---------------------------------------------------------------------------
# Scenario 1: card0=Headphones playback, card1=USB capture (real RPi setup)
# ---------------------------------------------------------------------------

def test_scenario1_headphones_and_usb(tmp_path):
    proc = _make_proc_root(
        tmp_path,
        CARDS_LINE_HEADPHONES + CARDS_LINE_USB,
        {0: ["pcm0p"], 1: ["pcm0c"]},
    )
    with patch("src.audio.device_detector.find_portaudio_index", return_value=99):
        sel = detect_audio_devices(proc_root=str(proc))

    assert sel.input_card is not None
    assert sel.input_card.is_usb is True
    assert sel.input_card.index == 1
    assert sel.output_card is not None
    assert sel.output_card.card_id == JACK_CARD_ID
    assert sel.output_card.index == 0


# ---------------------------------------------------------------------------
# Scenario 2: USB 카드 없음 (잭만 존재)
# ---------------------------------------------------------------------------

def test_scenario2_jack_only(tmp_path):
    proc = _make_proc_root(
        tmp_path,
        CARDS_LINE_HEADPHONES,
        {0: ["pcm0p"]},
    )
    with patch("src.audio.device_detector.find_portaudio_index", return_value=None):
        sel = detect_audio_devices(proc_root=str(proc))

    assert sel.input_card is None
    assert any("USB 마이크" in n for n in sel.notes)
    assert sel.output_card is not None
    assert sel.output_card.card_id == JACK_CARD_ID


# ---------------------------------------------------------------------------
# Scenario 3: 잭 없음, USB만 (USB는 capture only)
# ---------------------------------------------------------------------------

def test_scenario3_usb_only_capture(tmp_path):
    proc = _make_proc_root(
        tmp_path,
        CARDS_LINE_USB,
        {1: ["pcm0c"]},
    )
    with patch("src.audio.device_detector.find_portaudio_index", return_value=None):
        sel = detect_audio_devices(proc_root=str(proc))

    assert sel.input_card is not None
    assert sel.input_card.is_usb is True
    assert sel.output_card is None
    assert any("재생" in n or "출력" in n for n in sel.notes)


# ---------------------------------------------------------------------------
# Scenario 4: USB 카드 2개, 둘 다 capture 가능
# ---------------------------------------------------------------------------

def test_scenario4_multiple_usb(tmp_path):
    proc = _make_proc_root(
        tmp_path,
        CARDS_LINE_HEADPHONES + CARDS_LINE_USB + CARDS_LINE_USB2,
        {0: ["pcm0p"], 1: ["pcm0c"], 2: ["pcm0c"]},
    )
    with patch("src.audio.device_detector.find_portaudio_index", return_value=None):
        sel = detect_audio_devices(proc_root=str(proc))

    assert sel.input_card is not None
    assert sel.input_card.index == 1  # smallest index wins
    assert any("복수" in n or "다수" in n or "여러" in n for n in sel.notes)


# ---------------------------------------------------------------------------
# Scenario 5: config_input="2" (사용자 명시) → sounddevice 위임
# ---------------------------------------------------------------------------

def test_scenario5_user_specified_input(tmp_path):
    proc = _make_proc_root(
        tmp_path,
        CARDS_LINE_HEADPHONES + CARDS_LINE_USB,
        {0: ["pcm0p"], 1: ["pcm0c"]},
    )
    with patch("src.audio.device_detector.find_portaudio_index", return_value=99):
        sel = detect_audio_devices(config_input="2", proc_root=str(proc))

    assert sel.input_card is None
    assert sel.input_pa_index is None
    assert any("사용자" in n or "지정" in n for n in sel.notes)


# ---------------------------------------------------------------------------
# Scenario 6: 양방향 카드 (pcm0c + pcm0p 둘 다 존재)
# ---------------------------------------------------------------------------

def test_scenario6_duplex_card(tmp_path):
    proc = _make_proc_root(
        tmp_path,
        CARDS_LINE_DUPLEX,
        {3: ["pcm0c", "pcm0p"]},
    )
    cards = list_alsa_cards(proc_root=str(proc))
    assert len(cards) == 1
    c = cards[0]
    assert c.has_capture is True
    assert c.has_playback is True
    assert c.is_usb is True


# ---------------------------------------------------------------------------
# Scenario 7: find_portaudio_index가 hw:1,0 매칭 → 인덱스 반환
# ---------------------------------------------------------------------------

def test_scenario7_find_portaudio_index_match():
    fake_devices = [
        {"name": "bcm2835 Headphones: - (hw:0,0)", "max_input_channels": 0, "max_output_channels": 8},
        {"name": "USB PnP Sound Device: Audio (hw:1,0)", "max_input_channels": 1, "max_output_channels": 0},
        {"name": "sysdefault", "max_input_channels": 0, "max_output_channels": 2},
    ]
    with patch("sounddevice.query_devices", return_value=fake_devices):
        idx_in = find_portaudio_index(1, "input")
        idx_out = find_portaudio_index(0, "output")
        idx_none = find_portaudio_index(1, "output")  # USB has no output

    assert idx_in == 1
    assert idx_out == 0
    assert idx_none is None


# ---------------------------------------------------------------------------
# Scenario 8: 빈 cards 파일 (sound 모듈 미로드)
# ---------------------------------------------------------------------------

def test_scenario8_empty_cards(tmp_path):
    proc = tmp_path / "asound"
    proc.mkdir()
    (proc / "cards").write_text("--- no soundcards ---\n")

    with patch("src.audio.device_detector.find_portaudio_index", return_value=None):
        sel = detect_audio_devices(proc_root=str(proc))

    assert sel.input_card is None
    assert sel.output_card is None
    assert len(sel.notes) >= 1


# ---------------------------------------------------------------------------
# Extra sanity: select_input / select_output 단독 동작
# ---------------------------------------------------------------------------

def test_select_input_user_specified_returns_none():
    cards = [
        AudioCard(1, "Device", "USB-Audio", "USB PnP", True, False, True),
    ]
    card, notes = select_input(cards, "default")
    assert card is None
    card2, _ = select_input(cards, "auto")
    assert card2 is not None


# ---------------------------------------------------------------------------
# Wave 1 / Task W1-A: stream0 sample-rate parsing
# ---------------------------------------------------------------------------

_STREAM0_USB_CAPTURE_SINGLE_ALTSET = """\
C-Media Electronics Inc. ... USB PnP Sound Device : USB Audio

Capture:
  Status: Stop
  Interface 1
    Altset 1
    Format: S16_LE
    Channels: 1
    Endpoint: 0x82 (2 IN) (ADAPTIVE)
    Rates: 48000, 44100
    Bits: 16
    Channel map: MONO
"""

_STREAM0_USB_PLAYBACK_SINGLE = """\
USB Audio

Playback:
  Status: Stop
  Interface 2
    Altset 1
    Format: S16_LE
    Channels: 2
    Endpoint: 0x01 (1 OUT) (ASYNC)
    Rates: 44100, 48000
    Bits: 16
"""

_STREAM0_MULTIPLE_ALTSETS = """\
USB PnP Sound Device : USB Audio

Capture:
  Status: Stop
  Interface 1
    Altset 1
    Format: S16_LE
    Channels: 1
    Endpoint: 0x82 (2 IN) (ADAPTIVE)
    Rates: 48000
    Bits: 16
  Interface 1
    Altset 2
    Format: S16_LE
    Channels: 1
    Endpoint: 0x82 (2 IN) (ADAPTIVE)
    Rates: 44100, 32000
    Bits: 16
"""


def test_supported_capture_rates_parsed(tmp_path):
    proc = _make_proc_root(tmp_path, CARDS_LINE_USB, {1: ["pcm0c"]})
    (proc / "card1" / "stream0").write_text(_STREAM0_USB_CAPTURE_SINGLE_ALTSET)

    cards = list_alsa_cards(proc_root=str(proc))
    assert len(cards) == 1
    c = cards[0]
    assert c.supported_capture_rates == (48000, 44100)
    assert c.supported_playback_rates == ()


def test_supported_playback_rates_parsed(tmp_path):
    proc = _make_proc_root(tmp_path, CARDS_LINE_DUPLEX, {3: ["pcm0p"]})
    (proc / "card3" / "stream0").write_text(_STREAM0_USB_PLAYBACK_SINGLE)

    cards = list_alsa_cards(proc_root=str(proc))
    assert len(cards) == 1
    c = cards[0]
    # sorted descending: 48000, 44100
    assert c.supported_playback_rates == (48000, 44100)
    assert c.supported_capture_rates == ()


def test_no_stream0_file_returns_empty_tuples(tmp_path):
    proc = _make_proc_root(
        tmp_path,
        CARDS_LINE_HEADPHONES + CARDS_LINE_USB,
        {0: ["pcm0p"], 1: ["pcm0c"]},
    )
    # neither card0 nor card1 has a stream0 file
    cards = list_alsa_cards(proc_root=str(proc))
    by_idx = {c.index: c for c in cards}
    assert by_idx[0].supported_capture_rates == ()
    assert by_idx[0].supported_playback_rates == ()
    assert by_idx[1].supported_capture_rates == ()
    assert by_idx[1].supported_playback_rates == ()


def test_multiple_altsets_unioned_and_sorted(tmp_path):
    proc = _make_proc_root(tmp_path, CARDS_LINE_USB, {1: ["pcm0c"]})
    (proc / "card1" / "stream0").write_text(_STREAM0_MULTIPLE_ALTSETS)

    cards = list_alsa_cards(proc_root=str(proc))
    assert len(cards) == 1
    c = cards[0]
    # Altset1: 48000, Altset2: 44100, 32000 → union desc
    assert c.supported_capture_rates == (48000, 44100, 32000)
    assert c.supported_playback_rates == ()


def test_existing_audio_card_fields_unchanged(tmp_path):
    """Regression: ensure the original 7 fields still work and AudioCard
    can be constructed without the new fields (they default to ())."""
    # positional construction with original 7 fields must keep working
    c = AudioCard(1, "Device", "USB-Audio", "USB PnP", True, False, True)
    assert c.index == 1
    assert c.card_id == "Device"
    assert c.driver == "USB-Audio"
    assert c.description == "USB PnP"
    assert c.has_capture is True
    assert c.has_playback is False
    assert c.is_usb is True
    # new fields default to empty tuple
    assert c.supported_capture_rates == ()
    assert c.supported_playback_rates == ()
