#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
base="$(cd "${DEMO_HOME:-$HOME/Documents}" && pwd -P)"
W="$base/agent-demo-$(date +%Y%m%d-%H%M%S)-$$"
python3 -B -S daily_queue.py --workspace "$W" init >/dev/null
python3 -B -S daily_queue.py --workspace "$W" work >/dev/null
printf '合成队列已创建，等待明确审批。\n浏览器只读入口: http://127.0.0.1:8765/\n'
printf '另开终端运行以下命令，再使用网页提供的复制命令：\ncd %q; export W=%q\n' "$(pwd -P)" "$W"
printf '按 Ctrl+C 关闭网页服务（不删除该合成工作区）。\n'
exec python3 -B -S monitor.py --workspace "$W" --port 8765
