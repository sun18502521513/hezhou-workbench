#!/bin/bash
set -u
cd "$(dirname "$0")" || exit 1
/usr/bin/python3 -B -S launcher.py --workbench docs "$@"
code=$?
if [ "$code" -ne 0 ] && [ -t 0 ]; then
  printf '\n按回车关闭窗口。\n'; read -r _
fi
exit "$code"
