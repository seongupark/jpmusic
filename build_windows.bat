@echo off
setlocal
chcp 65001 > nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)"
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r requirements-build.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --name AI_Audio_Remaster --collect-all PySide6 main.py
if errorlevel 1 goto failed
echo dist\AI_Audio_Remaster\AI_Audio_Remaster.exe
pause
exit /b 0
:failed
echo Failed: check Python 3.11+, FFmpeg and the error above.
pause
exit /b 1
