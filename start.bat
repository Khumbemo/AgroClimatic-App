@echo off
rem Start AgroClimatic (double-click). To update it, double-click update.bat instead.
cd /d "%~dp0"
set "PY=C:\ac\Scripts\python.exe"
if defined AGROCLIMATIC_PYTHON set "PY=%AGROCLIMATIC_PYTHON%"
if not exist "%PY%" (
  echo Python was not found at %PY%. Double-click update.bat once to set it up.
  pause
  exit /b 1
)
echo Starting AgroClimatic at http://localhost:8501 - keep this window open; press Ctrl + C to stop.
"%PY%" -m streamlit run app.py
pause
