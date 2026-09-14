from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Any

import numpy as np


class AudioEngineError(RuntimeError):
    """Raised when FFmpeg/FFprobe processing fails."""


@dataclass
class AudioAnalysis:
    path: str
    duration_sec: float
    sample_rate: int
    channels: int
    codec: str
    bit_rate_kbps: float
    integrated_lufs: float | None
    loudness_range_lu: float | None
    true_peak_dbtp: float | None
    sample_peak_dbfs: float
    rms_dbfs: float
    crest_factor_db: float
    clipping_percent: float
    stereo_correlation: float | None
    spectral_centroid_hz: float
    sub_bass_percent: float
    low_mid_percent: float
    mid_percent: float
    presence_percent: float
    high_percent: float
    diagnosis: list[str]
    recommendations: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


PRESETS: dict[str, dict[str, float | str]] = {
    "AI Clean": {
        "target_i": -12.0,
        "target_tp": -1.0,
        "target_lra": 7.0,
        "description": "AI 음원의 금속성 고역, 치찰음, 저중역 뭉침을 부드럽게 정리",
    },
    "K-POP Punch": {
        "target_i": -9.5,
        "target_tp": -1.0,
        "target_lra": 5.0,
        "description": "킥·베이스·보컬 존재감을 강화한 현대적 K-POP 음압",
    },
    "Ballad Warm": {
        "target_i": -12.5,
        "target_tp": -1.0,
        "target_lra": 9.0,
        "description": "보컬과 리버브를 살리면서 따뜻하고 자연스럽게 정리",
    },
    "Streaming Safe": {
        "target_i": -14.0,
        "target_tp": -1.0,
        "target_lra": 11.0,
        "description": "스트리밍 재생 안정성과 인코딩 후 피크 여유를 우선",
    },
    "YouTube / SNS Loud": {
        "target_i": -10.5,
        "target_tp": -1.0,
        "target_lra": 6.0,
        "description": "모바일 스피커에서 보컬과 리듬이 또렷하게 들리는 홍보용",
    },
}


def _binary(name: str) -> str:
    path = shutil.which(name)
    if path:
        return path

    executable_dir = Path(sys.executable).resolve().parent
    source_dir = Path(__file__).resolve().parent
    candidates = [
        executable_dir / name,
        executable_dir / f"{name}.exe",
        source_dir / name,
        source_dir / f"{name}.exe",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)

    raise AudioEngineError(
        f"{name} 실행 파일을 찾을 수 없습니다. FFmpeg를 PATH에 추가하거나 "
        "프로그램 실행 파일과 같은 폴더에 ffmpeg.exe와 ffprobe.exe를 넣으세요."
    )


def _run(cmd: list[str], timeout: int | None = None) -> subprocess.CompletedProcess[bytes]:
    try:
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=timeout,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
    except subprocess.TimeoutExpired as exc:
        raise AudioEngineError("오디오 처리 시간이 초과되었습니다.") from exc
    except OSError as exc:
        raise AudioEngineError(f"프로그램 실행 오류: {exc}") from exc

    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace")[-3000:]
        raise AudioEngineError(f"FFmpeg 처리 실패:\n{detail}")
    return result


def check_environment(progress: Callable[[int, str], None] | None = None) -> dict[str, str]:
    ffmpeg = _binary("ffmpeg")
    ffprobe = _binary("ffprobe")
    version = _run([ffmpeg, "-version"], timeout=10).stdout.decode("utf-8", errors="replace")
    return {
        "ffmpeg": ffmpeg,
        "ffprobe": ffprobe,
        "version": version.splitlines()[0] if version else "unknown",
    }


def _probe(path: str) -> dict[str, Any]:
    ffprobe = _binary("ffprobe")
    result = _run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=codec_name,sample_rate,channels,bit_rate:format=duration,bit_rate",
            "-of",
            "json",
            path,
        ],
        timeout=30,
    )
    data = json.loads(result.stdout.decode("utf-8", errors="replace"))
    streams = data.get("streams") or []
    if not streams:
        raise AudioEngineError("오디오 스트림을 찾을 수 없습니다.")
    stream = streams[0]
    fmt = data.get("format") or {}
    return {
        "codec": str(stream.get("codec_name") or "unknown"),
        "sample_rate": int(float(stream.get("sample_rate") or 0)),
        "channels": int(stream.get("channels") or 0),
        "duration": float(fmt.get("duration") or 0.0),
        "bit_rate": float(stream.get("bit_rate") or fmt.get("bit_rate") or 0.0),
    }


def _extract_json_object(text: str) -> dict[str, Any]:
    candidates = re.findall(r"\{[^{}]*\}", text, flags=re.DOTALL)
    for candidate in reversed(candidates):
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if "input_i" in value or "output_i" in value:
            return value
    raise AudioEngineError("LUFS 분석 결과를 해석하지 못했습니다.")


def measure_loudness(
    path: str,
    target_i: float = -14.0,
    target_tp: float = -1.0,
    target_lra: float = 11.0,
) -> dict[str, float | str]:
    ffmpeg = _binary("ffmpeg")
    filt = f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}:print_format=json"
    result = _run(
        [ffmpeg, "-hide_banner", "-nostats", "-i", path, "-af", filt, "-f", "null", "-"],
        timeout=600,
    )
    parsed = _extract_json_object(result.stderr.decode("utf-8", errors="replace"))
    output: dict[str, float | str] = {}
    for key, value in parsed.items():
        try:
            output[key] = float(value)
        except (TypeError, ValueError):
            output[key] = str(value)
    return output


def _decode_float_stereo(path: str, max_seconds: int = 300) -> np.ndarray:
    ffmpeg = _binary("ffmpeg")
    result = _run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            path,
            "-t",
            str(max_seconds),
            "-vn",
            "-ac",
            "2",
            "-ar",
            "44100",
            "-f",
            "f32le",
            "-acodec",
            "pcm_f32le",
            "-",
        ],
        timeout=600,
    )
    audio = np.frombuffer(result.stdout, dtype=np.float32)
    if audio.size < 2:
        raise AudioEngineError("분석할 오디오 데이터가 없습니다.")
    audio = audio[: audio.size - (audio.size % 2)]
    return audio.reshape(-1, 2)


def _db(value: float, floor: float = -120.0) -> float:
    if value <= 1e-12:
        return floor
    return 20.0 * math.log10(value)


def _spectral_metrics(mono: np.ndarray, sample_rate: int = 44100) -> dict[str, float]:
    if mono.size < 2048:
        return {"centroid": 0.0, "sub": 0.0, "low_mid": 0.0, "mid": 0.0, "presence": 0.0, "high": 0.0}

    frame_size = 8192
    mono = mono[: min(mono.size, sample_rate * 90)]
    max_frames = 160
    possible = max(1, (mono.size - frame_size) // (frame_size // 2) + 1)
    indices = np.linspace(0, max(0, mono.size - frame_size), min(max_frames, possible), dtype=int)
    window = np.hanning(frame_size).astype(np.float32)
    power = np.zeros(frame_size // 2 + 1, dtype=np.float64)
    used = 0
    for start in indices:
        frame = mono[start : start + frame_size]
        if frame.size != frame_size:
            continue
        spectrum = np.fft.rfft(frame * window)
        power += np.abs(spectrum) ** 2
        used += 1
    if used == 0:
        return {"centroid": 0.0, "sub": 0.0, "low_mid": 0.0, "mid": 0.0, "presence": 0.0, "high": 0.0}
    power /= used
    freqs = np.fft.rfftfreq(frame_size, 1.0 / sample_rate)
    audible = (freqs >= 20) & (freqs <= 20000)
    total = float(power[audible].sum()) + 1e-20

    def band(lo: float, hi: float) -> float:
        mask = (freqs >= lo) & (freqs < hi)
        return float(power[mask].sum() / total * 100.0)

    centroid = float((freqs[audible] * power[audible]).sum() / total)
    return {
        "centroid": centroid,
        "sub": band(20, 120),
        "low_mid": band(120, 500),
        "mid": band(500, 2000),
        "presence": band(2000, 6000),
        "high": band(6000, 16000),
    }


def _diagnose(metrics: dict[str, float | None]) -> tuple[list[str], list[str]]:
    diagnosis: list[str] = []
    recommendations: list[str] = []
    lufs = metrics.get("lufs")
    tp = metrics.get("true_peak")
    clipping = float(metrics.get("clipping") or 0.0)
    crest = float(metrics.get("crest") or 0.0)
    corr = metrics.get("correlation")
    low_mid = float(metrics.get("low_mid") or 0.0)
    high = float(metrics.get("high") or 0.0)
    centroid = float(metrics.get("centroid") or 0.0)

    if isinstance(tp, (int, float)) and tp > -0.3:
        diagnosis.append("True Peak 여유가 부족해 재인코딩 시 클리핑 위험이 있습니다.")
        recommendations.append("최종 True Peak를 -1.0 dBTP 이하로 제한")
    if clipping > 0.001:
        diagnosis.append("클리핑 또는 0 dBFS 근접 샘플이 검출되었습니다.")
        recommendations.append("입력 게인을 낮추고 소프트 리미팅 적용")
    if crest < 7.0:
        diagnosis.append("다이내믹이 강하게 눌려 있어 피로감이 생길 수 있습니다.")
        recommendations.append("추가 압축을 최소화하고 트랜지언트 보존")
    elif crest > 18.0:
        diagnosis.append("피크 대비 평균 음량 차이가 커서 일부 재생 환경에서 작게 들릴 수 있습니다.")
        recommendations.append("완만한 버스 컴프레션 적용")
    if low_mid > 46.0:
        diagnosis.append("120~500Hz 저중역 에너지가 많아 소리가 뭉칠 가능성이 있습니다.")
        recommendations.append("250~350Hz를 약하게 다이내믹 컷")
    if high > 12.0 or centroid > 4300:
        diagnosis.append("고역 에너지가 강해 AI 음원 특유의 금속성·치찰음이 두드러질 수 있습니다.")
        recommendations.append("6~9kHz De-esser와 완만한 고역 정리")
    if isinstance(corr, (int, float)) and corr < 0.05:
        diagnosis.append("좌우 위상 상관도가 낮아 모노 재생에서 일부 소리가 약해질 수 있습니다.")
        recommendations.append("과도한 사이드 신호를 줄이고 모노 호환성 점검")
    if isinstance(lufs, (int, float)) and lufs > -8.0:
        diagnosis.append("음압이 매우 높아 스트리밍 정규화 시 크게 감쇄될 수 있습니다.")
        recommendations.append("음압보다 선명도와 다이내믹을 우선하는 마스터 검토")
    if not diagnosis:
        diagnosis.append("치명적인 기술 오류는 검출되지 않았습니다.")
        recommendations.append("장르와 사용 플랫폼에 맞춰 음색과 목표 LUFS만 조정")
    return diagnosis, recommendations


def analyze_audio(path: str, progress: Callable[[int, str], None] | None = None) -> AudioAnalysis:
    file_path = Path(path)
    if not file_path.exists():
        raise AudioEngineError("선택한 음원 파일이 존재하지 않습니다.")
    if progress:
        progress(10, "파일 정보를 확인하는 중")
    probe = _probe(str(file_path))
    if progress:
        progress(30, "LUFS와 True Peak를 측정하는 중")
    loudness = measure_loudness(str(file_path))
    if progress:
        progress(55, "파형과 스테레오 상태를 분석하는 중")
    audio = _decode_float_stereo(str(file_path))
    peak = float(np.max(np.abs(audio)))
    rms = float(np.sqrt(np.mean(np.square(audio, dtype=np.float64))))
    peak_db = _db(peak)
    rms_db = _db(rms)
    crest = peak_db - rms_db
    clipping = float(np.mean(np.abs(audio) >= 0.999) * 100.0)
    left = audio[:, 0].astype(np.float64)
    right = audio[:, 1].astype(np.float64)
    correlation = None if np.std(left) < 1e-10 or np.std(right) < 1e-10 else float(np.corrcoef(left, right)[0, 1])
    if progress:
        progress(75, "주파수 밸런스를 분석하는 중")
    mono = audio.mean(axis=1)
    spectral = _spectral_metrics(mono)
    input_i = loudness.get("input_i")
    input_lra = loudness.get("input_lra")
    input_tp = loudness.get("input_tp")
    lufs = float(input_i) if isinstance(input_i, (float, int)) else None
    lra = float(input_lra) if isinstance(input_lra, (float, int)) else None
    tp = float(input_tp) if isinstance(input_tp, (float, int)) else None
    diagnosis, recommendations = _diagnose({
        "lufs": lufs,
        "true_peak": tp,
        "clipping": clipping,
        "crest": crest,
        "correlation": correlation,
        "low_mid": spectral["low_mid"],
        "high": spectral["high"],
        "centroid": spectral["centroid"],
    })
    if progress:
        progress(100, "분석 완료")
    return AudioAnalysis(
        path=str(file_path),
        duration_sec=probe["duration"],
        sample_rate=probe["sample_rate"],
        channels=probe["channels"],
        codec=probe["codec"],
        bit_rate_kbps=probe["bit_rate"] / 1000.0,
        integrated_lufs=lufs,
        loudness_range_lu=lra,
        true_peak_dbtp=tp,
        sample_peak_dbfs=peak_db,
        rms_dbfs=rms_db,
        crest_factor_db=crest,
        clipping_percent=clipping,
        stereo_correlation=correlation,
        spectral_centroid_hz=spectral["centroid"],
        sub_bass_percent=spectral["sub"],
        low_mid_percent=spectral["low_mid"],
        mid_percent=spectral["mid"],
        presence_percent=spectral["presence"],
        high_percent=spectral["high"],
        diagnosis=diagnosis,
        recommendations=recommendations,
    )


def _scaled(value: float, strength: int) -> float:
    return value * max(0, min(100, strength)) / 100.0


def build_filter_chain(preset_name: str, strength: int = 60) -> str:
    if preset_name not in PRESETS:
        raise AudioEngineError(f"지원하지 않는 프리셋입니다: {preset_name}")
    s = max(0, min(100, int(strength)))
    filters: list[str] = ["highpass=f=25:p=2"]
    if preset_name == "AI Clean":
        filters += [
            f"equalizer=f=300:t=q:w=1.0:g={_scaled(-1.6, s):.2f}",
            f"equalizer=f=7600:t=q:w=1.1:g={_scaled(-1.4, s):.2f}",
            f"deesser=i={0.15 + _scaled(0.35, s):.3f}:m=0.55:f=0.55",
            "compand=attacks=0.01:decays=0.20:points=-80/-80|-24/-24|-12/-10|0/-2:soft-knee=6",
            f"stereotools=base={_scaled(-0.04, s):.3f}",
        ]
    elif preset_name == "K-POP Punch":
        filters += [
            f"equalizer=f=95:t=q:w=0.8:g={_scaled(1.1, s):.2f}",
            f"equalizer=f=320:t=q:w=1.0:g={_scaled(-1.2, s):.2f}",
            f"equalizer=f=3400:t=q:w=0.9:g={_scaled(1.0, s):.2f}",
            f"deesser=i={0.12 + _scaled(0.28, s):.3f}:m=0.50:f=0.56",
            "compand=attacks=0.005:decays=0.16:points=-80/-80|-22/-22|-12/-9|0/-2.5:soft-knee=5",
            f"stereotools=base={_scaled(0.08, s):.3f}",
        ]
    elif preset_name == "Ballad Warm":
        filters += [
            f"equalizer=f=180:t=q:w=0.8:g={_scaled(0.8, s):.2f}",
            f"equalizer=f=420:t=q:w=1.0:g={_scaled(-0.6, s):.2f}",
            f"equalizer=f=7200:t=q:w=1.0:g={_scaled(-0.7, s):.2f}",
            f"deesser=i={0.08 + _scaled(0.20, s):.3f}:m=0.42:f=0.55",
            "compand=attacks=0.02:decays=0.30:points=-80/-80|-20/-20|-8/-7|0/-1.5:soft-knee=8",
            f"stereotools=base={_scaled(0.025, s):.3f}",
        ]
    elif preset_name == "Streaming Safe":
        filters += [
            f"equalizer=f=280:t=q:w=1.0:g={_scaled(-0.7, s):.2f}",
            f"deesser=i={0.06 + _scaled(0.16, s):.3f}:m=0.40:f=0.55",
            "compand=attacks=0.02:decays=0.30:points=-80/-80|-18/-18|-6/-5.5|0/-1:soft-knee=8",
        ]
    elif preset_name == "YouTube / SNS Loud":
        filters += [
            f"equalizer=f=110:t=q:w=0.9:g={_scaled(0.6, s):.2f}",
            f"equalizer=f=350:t=q:w=1.0:g={_scaled(-1.0, s):.2f}",
            f"equalizer=f=2800:t=q:w=0.9:g={_scaled(1.2, s):.2f}",
            f"deesser=i={0.12 + _scaled(0.24, s):.3f}:m=0.48:f=0.56",
            "compand=attacks=0.005:decays=0.14:points=-80/-80|-24/-24|-14/-10|-6/-4|0/-2.5:soft-knee=5",
            f"stereotools=base={_scaled(0.04, s):.3f}",
        ]
    return ",".join(filters)


def _codec_args(output_path: str) -> list[str]:
    ext = Path(output_path).suffix.lower()
    if ext == ".wav":
        return ["-c:a", "pcm_s24le"]
    if ext == ".flac":
        return ["-c:a", "flac", "-compression_level", "8"]
    if ext == ".mp3":
        return ["-c:a", "libmp3lame", "-b:a", "320k"]
    raise AudioEngineError("출력 형식은 WAV, FLAC, MP3만 지원합니다.")


def remaster_audio(
    input_path: str,
    output_path: str,
    preset_name: str = "AI Clean",
    strength: int = 60,
    progress: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    if preset_name not in PRESETS:
        raise AudioEngineError("올바른 프리셋을 선택하세요.")
    if not Path(input_path).exists():
        raise AudioEngineError("입력 파일이 존재하지 않습니다.")
    source, destination = Path(input_path), Path(output_path)
    if source.resolve() == destination.resolve() or (destination.exists() and source.samefile(destination)):
        raise AudioEngineError("원본 음원을 덮어쓸 수 없습니다. 다른 출력 경로를 선택하세요.")
    _codec_args(output_path)
    ffmpeg = _binary("ffmpeg")
    preset = PRESETS[preset_name]
    target_i = float(preset["target_i"])
    target_tp = float(preset["target_tp"])
    target_lra = float(preset["target_lra"])
    dsp_chain = build_filter_chain(preset_name, strength)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ai_remaster_") as temp_dir:
        pre_master = str(Path(temp_dir) / "premaster.wav")
        if progress:
            progress(10, "EQ·De-esser·다이내믹 보정 중")
        _run([
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", input_path,
            "-vn", "-af", dsp_chain, "-ar", "48000", "-c:a", "pcm_f32le", pre_master,
        ], timeout=1800)
        if progress:
            progress(48, "1차 LUFS 측정 중")
        measured = measure_loudness(pre_master, target_i, target_tp, target_lra)
        required = ["input_i", "input_lra", "input_tp", "input_thresh", "target_offset"]
        if not all(isinstance(measured.get(k), (int, float)) and math.isfinite(measured[k]) for k in required):
            raise AudioEngineError("2-Pass 정규화에 필요한 측정값이 부족합니다.")
        loudnorm = (
            f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}:"
            f"measured_I={measured['input_i']}:measured_LRA={measured['input_lra']}:"
            f"measured_TP={measured['input_tp']}:measured_thresh={measured['input_thresh']}:"
            f"offset={measured['target_offset']}:linear=true:print_format=summary"
        )
        if progress:
            progress(67, "True Peak 제한과 최종 마스터 출력 중")
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", pre_master,
            "-af", loudnorm, "-ar", "48000", *_codec_args(str(output)), str(output),
        ]
        _run(cmd, timeout=1800)
        if progress:
            progress(88, "출력 음원을 검증하는 중")
        final_loudness = measure_loudness(str(output), target_i, target_tp, target_lra)
    if progress:
        progress(100, "리마스터링 완료")
    return {
        "output_path": str(output),
        "preset": preset_name,
        "strength": strength,
        "target_i": target_i,
        "target_tp": target_tp,
        "target_lra": target_lra,
        "premaster_measurement": measured,
        "final_measurement": final_loudness,
        "filter_chain": dsp_chain,
    }


def save_analysis_report(analysis: AudioAnalysis, output_path: str) -> None:
    Path(output_path).write_text(
        json.dumps(analysis.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
