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

자세한 설치·사용법은 `docs/README_KO.md`를 참고하세요.

## v0.2 변경사항

- `A/B · 파형 · 스펙트럼` 탭에서 비교를 준비하고 A/B를 전환합니다. 재생/일시정지 상태와 밀리초 기준 위치를 유지하며 탐색 슬라이더를 지원합니다.
- 두 음원을 전체 길이로 측정한 뒤 일정한 게인만 적용합니다. 기준은 -18 LUFS, 두 입력 LUFS, -2 dBTP 피크 여유 조건 중 가장 낮은 값입니다. 증폭·추가 압축 없이 감쇄하며 실제 기준과 A/B 게인을 표시합니다. 원본과 저장된 마스터는 수정하지 않습니다.
- 비교용 48 kHz 스테레오 PCM 파일 두 개를 미리 로드합니다. 파일 변경·비교 재준비·정상 종료 시 플레이어를 해제한 뒤 임시 파일을 삭제하고, 준비 실패 시에도 정리합니다.
- 전체 음원을 8,192 프레임씩 읽어 최대 1,200개 파형 구간과 20 Hz~20 kHz 평균 스펙트럼을 계산합니다. 파형은 양 채널의 최솟값/최댓값, 스펙트럼은 Hann 윈도우 FFT의 양 채널 평균 파워입니다. 두 그래프 모두 음량 보정 후 비교입니다.
- 환경 확인과 오디오 작업은 작업 스레드에서 실행합니다. 작업 객체 수명을 유지하고 작업 중 파일 변경·중복 실행을 차단합니다. 처리 중 닫으면 작업 완료 후 자동 종료합니다.
- 원본과 동일한 출력 경로(심볼릭 링크·하드 링크 포함)를 차단하고, 무음의 무한대 측정값으로 정규화를 실행하지 않습니다. Windows FFmpeg 콘솔 창을 숨깁니다.
- Windows 배치 파일은 공백 경로, Python 최소 버전, 설치·실행 실패를 확인합니다. 실행 의존성과 PyInstaller 빌드 의존성(`requirements-build.txt`)을 분리했습니다.

### 사용 순서

1. 음원을 선택하고 음질 분석 → 리마스터링 실행으로 결과를 저장합니다.
2. `A/B · 파형 · 스펙트럼` 탭의 `음량 맞춤 A/B 비교 준비`를 누릅니다.
3. 준비 후 `재생 / 일시정지`를 누르고 `A 원본` / `B 결과`로 전환합니다.

FFmpeg의 `ffmpeg.exe`와 `ffprobe.exe`는 PATH 또는 프로그램 폴더에 필요합니다. 실행 파일 빌드는 `build_windows.bat`을 사용합니다.

### 검증 결과 (2026-09-15)

Windows / Python 3.12.14 / PySide6 6.11.2 / NumPy 2.3.5 / FFmpeg 9.0.1 환경에서 확인했습니다.

```text
python -m compileall -q main.py audio_engine.py preview.py comparison_ui.py test_preview.py
  PASS
python test_engine.py
  PASS — Input -30.15 LUFS / Output -12.01 LUFS / TP -8.25 dBTP
python -m unittest -v test_preview
  4 tests PASS
git diff --check
  PASS
```

새 테스트는 6 dB 입력 차이의 보정 후 음량 오차 0.15 LU 이내, 1 kHz 스펙트럼 피크, 파형 크기 제한, 한글·공백 경로, 원본 보호, 실제 Qt 재생 중 위치 유지(150 ms 허용), 정지 상태 전환, 반복 전환, 렌더링, 임시 파일 삭제, 실패 시 정리, 작업 객체 수명과 지연 종료를 검증합니다.

### 현재 제한

- Qt의 두 플레이어를 이용하므로 장치·코덱에 따른 짧은 전환 지연은 있을 수 있습니다. 샘플 단위 동기화나 무중단 크로스페이드는 보장하지 않습니다.
- 비교 파일은 두 개 합계 약 23 MB/분의 임시 디스크 공간을 사용합니다. 일반 WAV의 크기 제한과 FFmpeg 처리 제한 시간이 적용됩니다. 무음·아주 짧은 음원은 비교를 거절합니다.
- 작업 강제 종료·전원 차단 시 임시 디렉터리가 남을 수 있습니다. 처리 중 정상 종료는 현재 작업이 끝날 때까지 기다립니다.
- 실제 AI 음원의 청감 평가, 배포용 EXE 빌드, 다른 Windows/Python 버전은 이번 검증에 포함하지 않았습니다. 문제 구간 타임라인은 다음 백로그입니다.

### 외부 의존성 라이선스

- [PySide6 / Qt for Python](https://doc.qt.io/qtforpython-6/licenses.html): LGPLv3/GPLv3 또는 상용 라이선스 및 포함된 Qt·서드파티 구성요소의 조건을 확인해야 합니다.
- [NumPy](https://numpy.org/doc/stable/license.html): BSD 3-Clause, 배포 wheel에 포함된 라이브러리의 별도 고지 포함.
- [PyInstaller](https://pyinstaller.org/en/stable/license.html): GPL 및 생성 프로그램 배포 예외, 빌드 전용.
- [FFmpeg](https://ffmpeg.org/legal.html): 기본 LGPL 2.1+, 선택한 구성요소·빌드 옵션에 따라 GPL 등이 적용됩니다. 실행 파일은 저장소에 포함하지 않습니다.

상용 배포 시 실제 포함할 바이너리의 라이선스·고지·소스 제공 조건을 확인하세요. AI 모델이나 외부 오디오 전송 서비스는 추가하지 않았습니다.
