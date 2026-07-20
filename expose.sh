#!/usr/bin/env bash
# 一键建立 Cloudflare 公网隧道并打印对外演示地址。
# 前提：前后端已在运行（前端监听 5173）——即另一个窗口已跑 ./start_all.sh。
# 用法：./expose.sh
#   - 保持本窗口开着；关闭窗口或按 Ctrl+C 即停止隧道。
#   - 每次重新运行，公网地址都会变（quick tunnel 特性）。

PORT="${FRONTEND_PORT:-5173}"

if ! curl -s -o /dev/null "http://localhost:$PORT/"; then
  echo "⚠ 前端 $PORT 端口没响应，请先在另一个窗口运行 ./start_all.sh 把前后端起来。" >&2
  exit 1
fi

LOG="$(mktemp)"
echo "正在建立 Cloudflare 隧道 → localhost:$PORT ..."
cloudflared tunnel --url "http://localhost:$PORT" >"$LOG" 2>&1 &
CF_PID=$!
trap 'kill "$CF_PID" 2>/dev/null; rm -f "$LOG"' EXIT INT TERM

URL=""
for _ in $(seq 1 30); do
  URL="$(grep -oE 'https://[a-zA-Z0-9-]+\.trycloudflare\.com' "$LOG" | head -1)"
  [ -n "$URL" ] && break
  sleep 1
done

if [ -z "$URL" ]; then
  echo "隧道启动失败，日志末尾：" >&2
  tail -20 "$LOG" >&2
  exit 1
fi

echo
echo "===================================================="
echo "  公网演示地址： $URL"
echo "===================================================="
echo "  保持本窗口开着；关闭或 Ctrl+C 即停止隧道。"
echo "  每次重新运行本脚本，地址都会变。"
echo
wait "$CF_PID"
