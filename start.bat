@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run setup.bat first.
  pause
  exit /b 1
)
if /i "%1"=="qa" goto qa
if /i "%1"=="replay" goto replay
if /i "%1"=="rules" goto rules
".venv\Scripts\python.exe" run_local.py --mode live --device cpu --whisper-model models/small --sherpa-model models/sherpa-ko --embedding-model handoff/models/embeddinggemma-2-text-270m.litertlm %*
goto end
:rules
shift
".venv\Scripts\python.exe" run_local.py --mode live --judge rules --device cpu --whisper-model models/small --sherpa-model models/sherpa-ko
goto end
:qa
".venv\Scripts\python.exe" run_local.py --mode qa
goto end
:replay
".venv\Scripts\python.exe" run_local.py --mode replay
:end
if errorlevel 1 pause
