@echo off
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo [ERROR] Virtual environment not found in this folder.
  echo Please run this first:
  echo     python -m venv .venv
  echo     .venv\Scripts\python.exe -m pip install -r requirements.txt
  pause
  exit /b 1
)

echo Starting the app, please wait a few seconds...
start /b "" ".venv\Scripts\python.exe" -m streamlit run app.py --server.port 8501 --server.headless true
timeout /t 8 >nul
start "" http://localhost:8501
echo.
echo App is running at: http://localhost:8501
echo Keep this window open. Closing it will stop the app.
pause >nul
