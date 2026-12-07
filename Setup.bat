@echo off
cd /d "%~dp0"
python -m pip install --upgrade --target "%~dp0.deps" yt-dlp[default] imageio-ffmpeg
if errorlevel 1 (echo Setup failed. Check your internet connection. & pause & exit /b 1)
echo Setup complete. Open Start.bat to run the converter.
pause
