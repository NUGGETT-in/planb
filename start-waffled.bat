@echo off
rem starts the current waffled V1 app with the database configured in .env
cd /d "%~dp0"
if not exist ".env" (
  echo Copy .env.example to .env and configure your Supabase project first.
  pause
  exit /b 1
)
if not exist ".venv-win\Scripts\python.exe" (
  python -m venv .venv-win
  if errorlevel 1 exit /b 1
  ".venv-win\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 exit /b 1
)
".venv-win\Scripts\python.exe" -c "import uvicorn, cryptography, psycopg" 2>nul
if errorlevel 1 (
  ".venv-win\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 exit /b 1
)
".venv-win\Scripts\python.exe" -c "import json,urllib.request,sys; schema=json.load(urllib.request.urlopen('http://127.0.0.1:8321/openapi.json',timeout=1)); sys.exit(0 if '/connections' in schema.get('paths',{}) else 1)" >nul 2>nul
if not errorlevel 1 (
  start "" "http://127.0.0.1:8321"
  exit /b 0
)
".venv-win\Scripts\python.exe" scripts\setup_supabase.py
if errorlevel 1 (
  pause
  exit /b 1
)
start "" "http://127.0.0.1:8321"
".venv-win\Scripts\python.exe" -m uvicorn app.server:app --port 8321
pause
