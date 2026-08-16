@echo off
rem starts the plan B server on http://localhost:8321
rem double-click this file, or run it from a terminal. ctrl+c stops it.
cd /d "%~dp0"
".venv-win\Scripts\python.exe" -m uvicorn app.server:app --port 8321
