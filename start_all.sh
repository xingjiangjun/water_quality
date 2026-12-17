#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"

if [[ ! -x "$BACKEND_DIR/.venv/bin/python" ]]; then
  echo "backend/.venv 不存在或不可执行，请先在 backend 下创建虚拟环境并安装 requirements.txt" >&2
  exit 1
fi

if [[ ! -d "$FRONTEND_DIR/node_modules" ]]; then
  echo "frontend/node_modules 不存在，请先在 frontend 下运行 npm install" >&2
  exit 1
fi

cleanup() {
  if [[ -n "${BACKEND_PID:-}" ]]; then
    kill "$BACKEND_PID" 2>/dev/null || true
  fi
  if [[ -n "${FRONTEND_PID:-}" ]]; then
    kill "$FRONTEND_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

cd "$BACKEND_DIR"
".venv/bin/python" -m uvicorn app.main:app --host 0.0.0.0 --reload --reload-dir app --port "${BACKEND_PORT:-8000}" &
BACKEND_PID=$!

cd "$FRONTEND_DIR"
npm run dev -- --host 0.0.0.0 --port "${FRONTEND_PORT:-5173}" &
FRONTEND_PID=$!

echo "后端：http://127.0.0.1:${BACKEND_PORT:-8000}"
echo "前端：http://127.0.0.1:${FRONTEND_PORT:-5173}"
echo "按 Ctrl+C 同时停止前后端。"

wait -n "$BACKEND_PID" "$FRONTEND_PID"
