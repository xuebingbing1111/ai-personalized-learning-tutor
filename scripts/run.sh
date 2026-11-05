#!/usr/bin/env bash
# AI 个性化学习规划与辅导系统 —— 启动脚本（macOS / Linux）
#
# 用法：
#   ./scripts/run.sh              # 默认 8000 端口
#   ./scripts/run.sh 8080         # 自定义端口
#   RELOAD=1 ./scripts/run.sh     # 开发模式（改代码自动重载）
set -euo pipefail

# 切到项目根目录（脚本在 scripts/ 下，根目录是上一级）
cd "$(dirname "$0")/.."

PORT="${1:-8000}"
RELOAD_FLAG=""
if [ "${RELOAD:-0}" = "1" ]; then
  RELOAD_FLAG="--reload"
fi

# ---------- 定位 Python ----------
PYTHON=""
if [ -n "${PYTHON_BIN:-}" ]; then
  PYTHON="$PYTHON_BIN"
elif [ -x ".venv/bin/python" ]; then
  PYTHON=".venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON="python3"
elif command -v python >/dev/null 2>&1; then
  PYTHON="python"
fi

if [ -z "$PYTHON" ]; then
  echo "[错误] 找不到 Python 解释器。"
  echo "请先创建虚拟环境并安装依赖："
  echo "  python3 -m venv .venv"
  echo "  source .venv/bin/activate"
  echo "  pip install -r requirements.txt"
  exit 1
fi

# ---------- 检查 .env ----------
if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "[提示] 已从 .env.example 生成 .env，请先填入 API Key 再重新运行。"
  exit 1
fi

echo "Python : $PYTHON"
echo "地址   : http://127.0.0.1:$PORT"
echo "文档   : http://127.0.0.1:$PORT/docs"

exec "$PYTHON" -m uvicorn app:app --host 127.0.0.1 --port "$PORT" $RELOAD_FLAG