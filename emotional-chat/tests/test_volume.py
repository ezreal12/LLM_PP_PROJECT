import pytest
from unittest.mock import patch, MagicMock
from src.audio.volume import set_system_volume, get_system_volume, _parse_volume_percent


class TestParseVolumePercent:
    def test_parses_percentage(self):
        output = "Mono: Playback -26 [96%] [-0.26dB] [on]"
        assert _parse_volume_percent(output) == 96

    def test_parses_50_percent(self):
        output = "Mono: Playback -4919 [50%] [-49.19dB] [on]"
        assert _parse_volume_percent(output) == 50

    def test_returns_none_on_no_match(self):
        assert _parse_volume_percent("no percentage here") is None

    def test_returns_none_on_empty(self):
        assert _parse_volume_percent("") is None


class TestSetSystemVolume:
    @patch("src.audio.volume.subprocess.run")
    def test_calls_amixer(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0, stdout="[80%]")
        result = set_system_volume(80)
        assert result is True
        args = mock_run.call_args[0][0]
        assert "amixer" in args
        assert "80%" in args

    @patch("src.audio.volume.subprocess.run")
    def test_clamps_over_100(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0, stdout="[100%]")
        set_system_volume(150)
        args = mock_run.call_args[0][0]
        assert "100%" in args

    @patch("src.audio.volume.subprocess.run")
    def test_clamps_below_0(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0, stdout="[0%]")
        set_system_volume(-10)
        args = mock_run.call_args[0][0]
        assert "0%" in args

    @patch("src.audio.volume.subprocess.run")
    def test_returns_false_on_failure(self, mock_run):
        mock_run.return_value = MagicMock(returncode=1, stderr="error")
        result = set_system_volume(50)
        assert result is False


class TestGetSystemVolume:
    @patch("src.audio.volume.subprocess.run")
    def test_returns_volume(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0, stdout="Mono: Playback -26 [96%] [-0.26dB] [on]")
        assert get_system_volume() == 96

    @patch("src.audio.volume.subprocess.run")
    def test_returns_none_on_failure(self, mock_run):
        mock_run.return_value = MagicMock(returncode=1)
        assert get_system_volume() is None
