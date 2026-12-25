@echo off
setlocal
cd /d "%~dp0.."
set "COMFIO_USER_DATA_DIR=%LOCALAPPDATA%\ComfiO-Preview\user_data"
set "COMFIO_LAB_ROOT="
set "COMFIO_UI_DIST="
set "PYTHONDONTWRITEBYTECODE=1"
set "PY=python"
if exist "%USERPROFILE%\miniconda3\python.exe" set "PY=%USERPROFILE%\miniconda3\python.exe"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if defined VIRTUAL_ENV if exist "%VIRTUAL_ENV%\Scripts\python.exe" set "PY=%VIRTUAL_ENV%\Scripts\python.exe"
"%PY%" -c "import fastapi, uvicorn" >nul 2>&1
if errorlevel 1 set "PY=python"
if /i "%~1"=="--check-only" (
    "%PY%" -c "import sys, uvicorn, pathlib; sys.path.insert(0, 'desktop/core'); import main; assert pathlib.Path(main.UI_DIST, 'index.html').is_file(); print(main.api_health()['version'])"
    exit /b
)
echo Opening ComfiO Preview in your browser. Close this window to stop the local service.
"%PY%" desktop\core\main.py
if errorlevel 1 pause
