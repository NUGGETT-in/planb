@echo off
rem starts the plan B server on http://localhost:8321
rem needs a local Supabase stack running first: npx supabase start
cd /d "%~dp0"
".venv-win\Scripts\python.exe" -m uvicorn app.server:app --port 8321
