@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo ============================================================
echo   YT-DLP PRO - Windows EXE builder
echo ============================================================
echo.

set "PYTHON_CMD=python"
where python >nul 2>nul
if errorlevel 1 (
  where py >nul 2>nul
  if errorlevel 1 (
    echo Python 3.10 or newer was not found.
    echo Install it from https://www.python.org/downloads/windows/
    echo and tick "Add python.exe to PATH", then run this file again.
    echo.
    pause
    exit /b 1
  )
  set "PYTHON_CMD=py -3"
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  %PYTHON_CMD% -m venv .venv
  if errorlevel 1 goto :error
)

set "PYTHON=%~dp0.venv\Scripts\python.exe"

echo Installing Python dependencies...
"%PYTHON%" -m pip install --upgrade pip
if errorlevel 1 goto :error
"%PYTHON%" -m pip install -r requirements.txt
if errorlevel 1 goto :error
"%PYTHON%" -m pip install "pyinstaller>=6.10"
if errorlevel 1 goto :error

echo.
echo Downloading FFmpeg, FFprobe and Deno for the bundle...
powershell -NoProfile -ExecutionPolicy Bypass -File "packaging\download_deps.ps1"
if errorlevel 1 goto :error

echo.
echo Building the one-file executable...
"%PYTHON%" -m PyInstaller --clean --noconfirm "packaging\yt-dlp-pro.spec"
if errorlevel 1 goto :error

if exist "packaging\THIRD_PARTY_NOTICES.md" copy /Y "packaging\THIRD_PARTY_NOTICES.md" "dist\THIRD_PARTY_NOTICES.md" >nul

echo.
echo ============================================================
echo   Build complete
echo ============================================================
echo   %CD%\dist\YT-DLP-PRO.exe
echo   %CD%\dist\THIRD_PARTY_NOTICES.md
echo.
echo Double-click YT-DLP-PRO.exe. It starts the local server and
echo opens the browser automatically. Keep the console window open
echo while downloading; press Ctrl+C or close it to stop the app.
echo.
pause
exit /b 0

:error
echo.
echo Build failed. Review the output above.
echo.
pause
exit /b 1
