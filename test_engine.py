from pathlib import Path
import subprocess
import tempfile

from audio_engine import analyze_audio, build_filter_chain, remaster_audio


def main() -> None:
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        source = root / "source.wav"
        output = root / "master.wav"
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "sine=frequency=220:duration=4:sample_rate=48000",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=4:sample_rate=48000",
                "-filter_complex", "[0:a][1:a]amix=inputs=2:normalize=1,volume=0.55",
                "-c:a", "pcm_s24le", str(source),
            ],
            check=True,
        )
        analysis = analyze_audio(str(source))
        assert analysis.duration_sec > 3.5
        assert analysis.integrated_lufs is not None
        assert "deesser" in build_filter_chain("AI Clean", 60)
        result = remaster_audio(str(source), str(output), "AI Clean", 60)
        assert output.exists() and output.stat().st_size > 1000
        assert result["final_measurement"].get("input_i") is not None
        print("PASS")
        print(f"Input LUFS: {analysis.integrated_lufs}")
        print(f"Output LUFS: {result['final_measurement'].get('input_i')}")
        print(f"Output TP: {result['final_measurement'].get('input_tp')}")


if __name__ == "__main__":
    main()
