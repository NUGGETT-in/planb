#!/bin/bash
# starts waffled on a mac: double-click in finder, or run ./start-waffled.command
#
# unlike start-waffled.bat, this does not run scripts/setup_supabase.py. the
# shared hosted project already has its migrations, and that script writes to
# the database. see AGENTS.md.

cd "$(dirname "$0")" || exit 1

if [ ! -f .env ]; then
  echo "copy .env.example to .env and fill in the shared project's values first."
  read -r -p "press return to close"
  exit 1
fi

PY="$(command -v python3.12 || true)"
if [ ! -x .venv/bin/python ]; then
  if [ -z "$PY" ]; then
    echo "python 3.12 is needed: brew install python@3.12"
    read -r -p "press return to close"
    exit 1
  fi
  "$PY" -m venv .venv || exit 1
fi

.venv/bin/python -c "import uvicorn, cryptography, psycopg" 2>/dev/null \
  || .venv/bin/pip install -r requirements.txt || exit 1

if curl -s -o /dev/null --max-time 1 http://127.0.0.1:8321/login; then
  open http://127.0.0.1:8321
  exit 0
fi

(sleep 3; open http://127.0.0.1:8321) &
exec .venv/bin/python -m uvicorn app.server:app --port 8321
