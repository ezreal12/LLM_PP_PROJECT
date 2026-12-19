"""오디오 플레이어 (스피커 재생)

TTS 결과 오디오를 USB 스피커로 재생한다.
WAV 바이트 또는 raw PCM 데이터를 재생할 수 있다.
"""
import asyncio
import concurrent.futures
import io
import logging
import threading
import time
import wave
from typing import Optional

import numpy as np
import sounddevice as sd

from src.audio._alsa_stderr import AlsaStderrCapture
from src.audio.chime import generate_chime
from src.audio.device_detector import detect_audio_devices

logger = logging.getLogger(__name__)

# Dedicated executor for blocking audio playback.
# - max_workers=1: 동시 재생 자연 직렬화 (sounddevice 자체도 한 stream만 안전)
# - 별도 풀로 분리: default executor를 점유하지 않아 80초 재생 동안에도
#   다른 blocking task / asyncio heartbeat 처리에 영향을 주지 않음
_audio_executor = concurrent.futures.ThreadPoolExecutor(
    max_workers=1,
    thread_name_prefix="audio_player",
)

# Sentinel for lazy-resolved output device cache.
_UNRESOLVED = object()


class AudioPlayer:
    """오디오 플레이어

    Args:
        audio_config: {"output_device": str, "sample_rate": int}
    """

    def __init__(self, audio_config: dict) -> None:
        self._output_device = audio_config.get("output_device", "default")
        self._default_sample_rate = audio_config.get("sample_rate", 16000)
        self._is_playing = False
        self._resolved_device: object = _UNRESOLVED

    def _resolve_device(self):
        """settings.output_device → sd.play(device=...) 인자로 lazy 변환.

        정책:
          - "default" → None (ALSA default; asound.conf의 잭 plug)
          - "auto"    → device_detector로 잭(Headphones) 인덱스 결정.
                         미발견 시 None + 경고 (USB 스피커 미지원)
          - 숫자 문자열 → int
          - 기타 문자열 → 그대로 (PortAudio device 이름 매칭)
        """
        if self._resolved_device is not _UNRESOLVED:
            return self._resolved_device

        cfg = self._output_device
        device: object
        source: str
        card_id: object = None
        if cfg == "default":
            device = None
            source = "default"
        elif cfg == "auto":
            source = "auto"
            try:
                sel = detect_audio_devices(config_output="auto")
                for note in sel.notes:
                    logger.info("[audio.detect] %s", note)
                if sel.output_pa_index is not None:
                    device = int(sel.output_pa_index)
                    card_id = getattr(sel.output_card, "card_id", None)
                    logger.info(
                        "[audio] output_device=auto → 잭(card_id=%s) PA index=%d 선택",
                        card_id if card_id is not None else "?",
                        device,
                    )
                else:
                    logger.warning(
                        "[audio] output_device=auto: USB 스피커 미지원, "
                        "잭 폴백 실패 — ALSA default로 시도"
                    )
                    device = None
            except Exception as e:  # detector 자체 실패 시 안전 폴백
                logger.warning(
                    "[audio] detect_audio_devices 실패(%s) — ALSA default로 폴백", e
                )
                device = None
        elif isinstance(cfg, str) and cfg.lstrip("-").isdigit():
            device = int(cfg)
            source = "numeric"
        else:
            device = cfg
            source = "name"

        logger.info(
            "[audio] resolved output: source=%s device=%s card_id=%s",
            source, device, card_id,
        )
        self._resolved_device = device
        return device

    @property
    def is_playing(self) -> bool:
        return self._is_playing

    async def play_wav(self, wav_bytes: bytes) -> None:
        """WAV 바이트 데이터를 재생 (backward-compat shim).

        내부적으로 ``play_wav_async``에 위임한다. 신규 코드는 직접
        ``play_wav_async``를 호출하는 것을 권장한다.
        """
        await self.play_wav_async(wav_bytes)

    async def play_wav_async(self, wav_bytes: bytes) -> None:
        """WAV 바이트 데이터를 dedicated audio executor에서 재생.

        sounddevice.play()/sd.wait()는 동기 blocking API이므로
        asyncio 이벤트 루프에서 직접 호출하면 모든 코루틴이 starve된다.
        본 메서드는 dedicated ThreadPoolExecutor(max_workers=1)에서
        blocking 재생을 수행해 heartbeat 등 다른 코루틴이 정상 진행되게 한다.
        """
        logger.info("=== play_wav 시작 (wav_size=%d bytes) ===", len(wav_bytes))
        self._is_playing = True
        try:
            buf = io.BytesIO(wav_bytes)
            with wave.open(buf, "rb") as wf:
                sample_rate = wf.getframerate()
                raw_data = wf.readframes(wf.getnframes())
                sample_width = wf.getsampwidth()
                logger.info("WAV 파싱: sample_rate=%d, sample_width=%d, channels=%d, frames=%d", sample_rate, sample_width, wf.getnchannels(), wf.getnframes())

            WIDTH_TO_DTYPE = {1: np.int8, 2: np.int16, 4: np.int32}
            dtype = WIDTH_TO_DTYPE.get(sample_width)
            if dtype is None:
                logger.error("지원하지 않는 sample_width: %d, 재생 중단", sample_width)
                return
            audio_array = np.frombuffer(raw_data, dtype=dtype)

            device = self._resolve_device()
            logger.info(
                "오디오 재생 시작 (길이: %.1f초, sample_rate: %d)",
                len(audio_array) / sample_rate,
                sample_rate,
            )

            # Dedicated audio executor에서 blocking 재생 실행
            # (default executor와 분리되어 다른 to_thread 작업에 영향 없음)
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(
                _audio_executor, self._play_blocking, audio_array, sample_rate, device
            )
            logger.info("=== play_wav 완료 ===")
        except Exception as e:
            logger.error("WAV 재생 오류: %s", e)
        finally:
            self._is_playing = False

    async def play_raw(
        self, raw_data: bytes, sample_rate: Optional[int] = None
    ) -> None:
        """raw PCM 16bit 데이터를 재생"""
        logger.info("=== play_raw 시작 (raw_size=%d bytes, sample_rate=%s) ===", len(raw_data), sample_rate)
        self._is_playing = True
        try:
            sr = sample_rate or self._default_sample_rate
            audio_array = np.frombuffer(raw_data, dtype=np.int16)
            device = self._resolve_device()

            loop = asyncio.get_running_loop()
            await loop.run_in_executor(
                _audio_executor, self._play_blocking, audio_array, sr, device
            )
        except Exception as e:
            logger.error("PCM 재생 오류: %s", e)
        finally:
            self._is_playing = False

    async def play_chime(self, volume: float = 0.2) -> None:
        """알림음 재생 (STT 성공 알림)."""
        try:
            wav_bytes = generate_chime(volume=volume)
            logger.info("알림음 재생 (chime_volume=%.2f)", volume)
            await self.play_wav(wav_bytes)
        except Exception as e:
            logger.error("알림음 재생 오류: %s", e)

    def _play_blocking(
        self, audio_array: np.ndarray, sample_rate: int, device
    ) -> None:
        """blocking 방식 오디오 재생 (audio_player 스레드에서 실행)"""
        thread_name = threading.current_thread().name
        wav_size = int(audio_array.nbytes)
        t0 = time.time()
        logger.info(
            "[audio] executor=audio_player thread=%s _play_blocking 시작 "
            "wav_size=%d samples=%d duration=%.1fs ts=%.0f",
            thread_name, wav_size, len(audio_array),
            len(audio_array) / sample_rate, t0 * 1000,
        )
        # output 채널 수: 1D 배열이면 mono(1), 2D면 second axis
        channels = 1 if audio_array.ndim == 1 else int(audio_array.shape[1])
        # 1) 디바이스/포맷 사전 검증 — silent failure 방지
        try:
            sd.check_output_settings(
                device=device, samplerate=sample_rate, channels=channels
            )
        except sd.PortAudioError as e:
            logger.error(
                "[audio] check_output_settings 실패 device=%s sr=%d ch=%d: %s",
                device, sample_rate, channels, e,
            )
            raise

        # 2) ALSA stderr 캡처 with 블록으로 sd.play+wait 감싸기
        with AlsaStderrCapture() as cap:
            sd.play(audio_array, samplerate=sample_rate, device=device)
            sd.wait()

        if cap.lines:
            logger.warning(
                "[audio] _play_blocking 종료 시 ALSA stderr %d lines 발생",
                len(cap.lines),
            )

        t1 = time.time()
        logger.info(
            "[audio] _play_blocking 완료 thread=%s durMs=%.0f ts=%.0f",
            thread_name, (t1 - t0) * 1000, t1 * 1000,
        )

    def stop(self) -> None:
        """재생 중단"""
        sd.stop()
        self._is_playing = False
        logger.info("오디오 재생 중단")
