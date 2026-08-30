@echo off
rem starts the plan B server on http://localhost:8321
rem
rem   start-planb.bat          the default store (your own machine)
rem   start-planb.bat acme     a store of its own for the acme engagement,
rem                            under data\acme\ - nothing else can see it
cd /d "%~dp0"
if not "%~1"=="" (
  set "PLANB_STORE=%~1"
  echo plan B: store "%~1"
) else (
  echo plan B: default store
)
".venv-win\Scripts\python.exe" -m uvicorn app.server:app --port 8321
