@echo off
setlocal
title Meeting Assistant v0.4.0
cd /d "%~dp0"
echo Starting Meeting Assistant v0.4.0
echo Folder: %~dp0
where py >nul 2>nul
if errorlevel 1 (
    echo Python 3.10 or newer is required. Install Python from python.org.
    pause
    exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
    py -3 -m venv .venv
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -c "import PySide6, pypdf, docx" >nul 2>nul
if errorlevel 1 (
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto failed
)
"%~dp0.venv\Scripts\python.exe" -u "%~dp0app.py" %*
if errorlevel 1 goto failed
exit /b 0
:failed
echo Could not start the application. Check the error above.
pause
exit /b 1
