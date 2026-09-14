"""Local, constant-gain comparison audio and bounded-memory plot data."""
from __future__ import annotations

import math
import tempfile
import wave
from pathlib import Path
from typing import Callable

import numpy as np

from audio_engine import AudioEngineError, _binary, _run, measure_loudness

PREVIEW_LUFS = -18.0
PREVIEW_PEAK = -2.0
SAMPLE_RATE = 48000


def matching_gains(measurements: list[dict]) -> tuple[float, list[float]]:
    """Only attenuate; lower the shared target when peak headroom requires it."""
    values = [(float(m['input_i']), float(m['input_tp'])) for m in measurements]
    if len(values) != 2 or not all(math.isfinite(v) for pair in values for v in pair):
        raise AudioEngineError("무음 또는 너무 짧은 음원은 음량 비교를 준비할 수 없습니다.")
    target = min(PREVIEW_LUFS, *(i for i, _ in values),
                 *(i + PREVIEW_PEAK - peak for i, peak in values))
    return target, [target - i for i, _ in values]


def plot_data(path: Path, max_points: int = 1200) -> dict:
    """Scan full stereo PCM in bounded blocks; preserve peaks in each time bin."""
    with wave.open(str(path), 'rb') as stream:
        rate, count = stream.getframerate(), stream.getnframes()
        if stream.getsampwidth() != 2 or stream.getnchannels() != 2 or count == 0:
            raise AudioEngineError("비교용 PCM 형식이 올바르지 않습니다.")
        points = min(max_points, count)
        lows, highs = np.ones(points), -np.ones(points)
        power = np.zeros(4097)
        window = np.hanning(8192)
        frames = 0
        offset = 0
        while raw := stream.readframes(8192):
            samples = np.frombuffer(raw, dtype='<i2').reshape(-1, 2) / 32768.0
            bins = np.minimum((np.arange(len(samples)) + offset) * points // count, points - 1)
            np.minimum.at(lows, bins, samples.min(axis=1))
            np.maximum.at(highs, bins, samples.max(axis=1))
            padded = np.zeros((8192, 2))
            padded[:len(samples)] = samples
            power += (np.abs(np.fft.rfft(padded * window[:, None], axis=0)) ** 2).mean(axis=1)
            frames += 1
            offset += len(samples)
        frequency = np.fft.rfftfreq(8192, 1 / rate)
        mask = (frequency >= 20) & (frequency <= 20000)
        db = 10 * np.log10(np.maximum(power / frames / (window.sum() ** 2) * 4, 1e-12))
        return dict(duration=count / rate, low=lows, high=highs,
                    frequency=frequency[mask], db=db[mask])


class PreviewSession:
    def __init__(self) -> None:
        self._temp = tempfile.TemporaryDirectory(prefix='ai_remaster_ab_')
        self.paths = [Path(self._temp.name) / f'{name}.wav' for name in ('a', 'b')]
        self.target = PREVIEW_LUFS
        self.gains: list[float] = []
        self.plots: list[dict] = []

    def cleanup(self) -> None:
        self._temp.cleanup()


def prepare_preview(original: str, result: str,
                    progress: Callable[[int, str], None] | None = None) -> PreviewSession:
    session = PreviewSession()
    try:
        measurements = [measure_loudness(p) for p in (original, result)]
        session.target, session.gains = matching_gains(measurements)
        for index, (source, output, gain) in enumerate(zip(
                (original, result), session.paths, session.gains)):
            if progress:
                progress(20 + index * 35, "음량 비교와 파형·스펙트럼 준비 중")
            _run([_binary('ffmpeg'), '-nostdin', '-y', '-v', 'error', '-i', source,
                  '-map', '0:a:0', '-vn', '-af', f'volume={gain:.8f}dB',
                  '-ar', str(SAMPLE_RATE), '-ac', '2', '-c:a', 'pcm_s16le', str(output)], timeout=1800)
            session.plots.append(plot_data(output))
        if progress:
            progress(100, "A/B 비교 준비 완료")
        return session
    except BaseException:
        session.cleanup()
        raise
