#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../../backend"
exec .venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port "${BACKEND_PORT:-8000}"
