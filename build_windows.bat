@echo off
chcp 65001 > nul
cd /d %~dp0
if not exist .venv (
  py -3 -m venv .venv
)
call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
pyinstaller --noconfirm --clean --windowed --name AI_Audio_Remaster --collect-all PySide6 main.py

echo.
echo 빌드 결과: dist\AI_Audio_Remaster\AI_Audio_Remaster.exe
echo FFmpeg의 ffmpeg.exe와 ffprobe.exe를 같은 폴더에 넣거나 시스템 PATH에 등록하세요.
pause
