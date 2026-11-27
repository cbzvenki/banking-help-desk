#!/usr/bin/env sh
# macOS / Linux launcher: creates .venv on first run, then starts the app.
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv || exit 1
  .venv/bin/python -m pip install -r requirements.txt || exit 1
fi
[ -f .env ] || cp .env.example .env
exec .venv/bin/python app.py "$@"
