#!/usr/bin/env python3
"""마이크 테스트 스크립트

USB 마이크에서 지정된 시간만큼 녹음하여 WAV 파일로 저장한다.
저장된 파일을 재생하여 마이크 동작 여부를 확인할 수 있다.

사용법:
    sudo python3 tools/test_mic.py              # 5초 녹음
    sudo python3 tools/test_mic.py --seconds 10  # 10초 녹음
    sudo python3 tools/test_mic.py --play        # 녹음 후 바로 재생
"""
import argparse
import io
import os
import sys
import wave
from datetime import datetime

import numpy as np
import sounddevice as sd


def list_devices():
    """사용 가능한 오디오 디바이스 목록 출력"""
    print("=== 오디오 디바이스 목록 ===")
    devices = sd.query_devices()
    for i, d in enumerate(devices):
        marker = ""
        if d["max_input_channels"] > 0:
            marker += " [IN]"
        if d["max_output_channels"] > 0:
            marker += " [OUT]"
        print(f"  [{i}] {d['name']}{marker}  (sr={d['default_samplerate']})")
    di, do = sd.default.device
    print(f"\n  Default: input={di}, output={do}")
    print()


def record(seconds: int, sample_rate: int = 16000) -> np.ndarray:
    """마이크에서 녹음"""
    print(f"녹음 시작... ({seconds}초, {sample_rate}Hz)")
    print(">>> 지금 마이크에 말씀하세요! <<<")
    data = sd.rec(
        int(seconds * sample_rate),
        samplerate=sample_rate,
        channels=1,
        dtype="int16",
    )
    sd.wait()
    print("녹음 완료!")
    return data


def save_wav(data: np.ndarray, filepath: str, sample_rate: int = 16000):
    """녹음 데이터를 WAV 파일로 저장"""
    with wave.open(filepath, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(data.tobytes())
    print(f"파일 저장: {filepath} ({os.path.getsize(filepath):,} bytes)")


def analyze(data: np.ndarray, sample_rate: int = 16000):
    """녹음 데이터 기본 분석"""
    peak = np.max(np.abs(data))
    rms = np.sqrt(np.mean(data.astype(np.float64) ** 2))
    duration = len(data) / sample_rate
    silence_ratio = np.sum(np.abs(data) < 100) / len(data) * 100

    print(f"\n=== 녹음 분석 ===")
    print(f"  길이: {duration:.1f}초")
    print(f"  Peak amplitude: {peak}")
    print(f"  RMS amplitude: {rms:.1f}")
    print(f"  침묵 비율: {silence_ratio:.1f}% (|amplitude| < 100)")

    if peak < 200:
        print("  ⚠️  매우 낮은 진폭 - 마이크가 연결되지 않았거나 음소거 상태일 수 있습니다.")
    elif peak < 1000:
        print("  ⚠️  낮은 진폭 - 마이크 볼륨을 높이거나 가까이 대고 말씀해보세요.")
    else:
        print("  ✅ 정상적인 오디오 입력이 감지됩니다.")


def play_wav(filepath: str):
    """WAV 파일 재생"""
    with wave.open(filepath, "rb") as wf:
        sr = wf.getframerate()
        data = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
    print(f"재생 중... ({filepath})")
    sd.play(data, samplerate=sr)
    sd.wait()
    print("재생 완료!")


def main():
    parser = argparse.ArgumentParser(description="마이크 테스트 (녹음 → WAV 저장)")
    parser.add_argument("--seconds", type=int, default=5, help="녹음 시간 (초, 기본값: 5)")
    parser.add_argument("--rate", type=int, default=16000, help="샘플레이트 (기본값: 16000)")
    parser.add_argument("--play", action="store_true", help="녹음 후 바로 재생")
    parser.add_argument("--list", action="store_true", help="오디오 디바이스 목록만 출력")
    args = parser.parse_args()

    if args.list:
        list_devices()
        return

    list_devices()

    # 녹음
    data = record(args.seconds, args.rate)

    # 분석
    analyze(data, args.rate)

    # 저장
    os.makedirs("data", exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filepath = f"data/mic_test_{timestamp}.wav"
    save_wav(data, filepath, args.rate)

    # 재생
    if args.play:
        print()
        play_wav(filepath)


if __name__ == "__main__":
    main()
