# AI Audio Remaster MVP 0.1

Suno 등 AI 생성 음원을 대상으로 음질 분석과 자동 리마스터링을 수행하는 Windows용 프로토타입입니다.

## 설치 전 준비
- Windows 10/11 64-bit
- Python 3.11~3.13
- FFmpeg 및 FFprobe

## 실행
`run_windows.bat`을 더블클릭합니다. 처음 실행할 때 `.venv`를 만들고 필요한 패키지를 설치합니다.

## 사용 순서
1. 음원 선택 또는 드래그앤드롭
2. 음질 분석
3. 진단 결과 확인
4. 프리셋과 보정 강도 선택
5. 리마스터링 실행
6. WAV, FLAC 또는 MP3 저장
7. 원본과 결과 비교

## 프리셋
- AI Clean: 금속성 고역, 치찰음, 저중역 뭉침 정리
- K-POP Punch: 킥·베이스·보컬 존재감 강화
- Ballad Warm: 보컬과 리버브, 자연스러운 다이내믹 보존
- Streaming Safe: -14 LUFS, -1 dBTP 중심
- YouTube / SNS Loud: 모바일·홍보 영상용

## 현재 한계
- 딥러닝 기반 AI 생성 여부 판별은 포함하지 않습니다.
- 소스 분리와 생성형 음질 복원은 포함하지 않습니다.
- 자동 Loudness-Matched A/B는 v0.2 개발 항목입니다.
- 손실 압축으로 사라진 원정보는 완전히 복구할 수 없습니다.

## EXE 빌드
`build_windows.bat`을 실행합니다. 결과는 `dist\AI_Audio_Remaster\AI_Audio_Remaster.exe`에 생성됩니다.
