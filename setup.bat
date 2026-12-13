@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" py -3.11 -m venv .venv
if errorlevel 1 goto fail
set REQ=requirements-live.txt
if /i "%1"=="qa" set REQ=requirements-rag.txt
if /i "%1"=="rules" set REQ=requirements-rules.txt
if /i "%1"=="replay" set REQ=requirements-local.txt
".venv\Scripts\python.exe" -m pip install -r %REQ%
if errorlevel 1 goto fail
if /i "%1"=="replay" exit /b 0
ollama pull qwen3:4b
if errorlevel 1 goto fail
ollama pull bge-m3
if errorlevel 1 goto fail
if /i "%1"=="qa" exit /b 0
if /i "%1"=="rules" (
  ".venv\Scripts\python.exe" download_models.py --rules
) else (
  ".venv\Scripts\python.exe" download_models.py
)
if errorlevel 1 goto fail
exit /b 0
:fail
echo Setup failed. Check the error above.
pause
exit /b 1
