# Codex 작업 지침

## 프로젝트 목표
Suno 등 AI 생성 음원의 음질을 분석하고 Windows에서 자동 리마스터링하는 로컬 프로그램을 개발한다.

## 우선 원칙
- 원본 음원을 덮어쓰지 않는다.
- 오디오 처리는 로컬에서 수행한다.
- FFmpeg 명령 실패 시 stderr를 사용자에게 읽기 쉽게 전달한다.
- UI 작업 중 메인 스레드를 막지 않는다.
- 동일 입력·프리셋·강도는 가능한 한 동일한 결과를 생성해야 한다.
- 상용 배포를 고려해 외부 라이브러리와 모델 라이선스를 기록한다.

## 코드 구조
- `main.py`: PySide6 GUI와 작업 스레드
- `audio_engine.py`: 분석, 진단, DSP, 출력 검증
- `test_engine.py`: FFmpeg 합성 음원을 이용한 통합 테스트
- `docs/`: 기능명세와 한국어 사용 설명

## 필수 검증
변경 후 가능하면 다음을 실행한다.

```bash
python -m compileall main.py audio_engine.py
python test_engine.py
```

FFmpeg가 없는 환경에서는 해당 사실을 결과에 명시하고 Python 구문 검증이라도 수행한다.

## 개발 규칙
- Python 3.11 이상을 기준으로 한다.
- 공개 함수에는 타입 힌트를 유지한다.
- 파일 경로는 `pathlib.Path`를 우선한다.
- 임시 파일은 `tempfile`로 관리하고 종료 시 제거한다.
- 오디오 목표값과 프리셋 파라미터는 한곳에서 관리한다.
