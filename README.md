# AI Audio Remaster

Suno 등 AI 생성 음원의 특성을 분석하고 자동으로 리마스터링하는 Windows용 Python MVP입니다.

## 현재 기능

- WAV, FLAC, MP3, M4A, AAC, OGG 입력
- Integrated LUFS, Loudness Range, True Peak 분석
- RMS, Crest Factor, 클리핑, 스테레오 상관도, 주파수 대역 분석
- AI 음원의 고역 거칠기와 저중역 뭉침 자동 진단
- AI Clean, K-POP Punch, Ballad Warm, Streaming Safe, YouTube/SNS Loud 프리셋
- FFmpeg 2-Pass loudnorm 기반 리마스터링
- 24-bit WAV, FLAC, 320kbps MP3 출력
- PySide6 Windows GUI

## 실행

1. Python 3.11~3.13과 FFmpeg를 설치합니다.
2. `run_windows.bat`을 실행합니다.
3. 음원을 선택한 뒤 분석 및 리마스터링을 진행합니다.

```bat
py -3 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

## Codex 작업 시작점

저장소 루트의 `AGENTS.md`와 `CODEX_TASKS.md`를 먼저 읽고 작업합니다. 1차 목표는 Loudness-Matched A/B 미리듣기와 파형·스펙트럼 시각화가 포함된 v0.2입니다.

자세한 설치·사용법은 `docs/README_KO.md`, 기능 범위는 `docs/MVP_기능명세서.md`를 참고하세요.
