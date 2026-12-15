@echo off
rem GeneFunctionExplorer one-click launcher (Windows)
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo [1/2] Virtual environment not found, creating it...
  python -m venv .venv
  if errorlevel 1 goto :err
  echo [2/2] Installing dependencies...
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
  if errorlevel 1 goto :err
)

echo.
echo Starting GeneFunctionExplorer ...
echo Open this in your browser: http://127.0.0.1:5000
echo Press Ctrl+C to stop.
echo.
".venv\Scripts\python.exe" app.py
goto :end

:err
echo.
echo Setup failed. Please make sure Python 3.10+ is installed and on PATH.
echo Download: https://www.python.org/downloads/

:end
pause
