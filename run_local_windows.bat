@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -c "import PySide6, numpy, pypdf, docx" >nul 2>nul
if errorlevel 1 ".venv\Scripts\python.exe" -m pip install -r requirements-local.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -u run_local.py %*
if errorlevel 1 goto failed
exit /b 0
:failed
echo Could not start. Check the error above.
pause
exit /b 1
