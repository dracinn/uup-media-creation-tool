#!/bin/bash
set -u
base=/Volumes/Storage/AppleSiliconWin11/windows-arm64
mon=$base/vm-monitor
while true; do
  {
    date '+time %H:%M:%S'
    echo '--- winiso 26H1 build ---'
    if pgrep -f 'winiso.*build.*35a4876a' >/dev/null; then echo 'winiso: running'; else echo 'winiso: not running'; fi
    tail -n 45 "$base/winiso-26h1.log" 2>/dev/null || echo 'no winiso log yet'
    echo '--- build directory sizes ---'
    du -sh "$base/winiso-work/builds/28000.3779_arm64_en-us"/* 2>/dev/null | sort -h | tail -n 12
    echo '--- helper vm/progress ---'
    pgrep -fl 'qemu-system-aarch64|wimlib-imagex|cabextract' 2>/dev/null | sed -n '1,12p'
    find "$base/winiso-work/builds/28000.3779_arm64_en-us/vm" -maxdepth 3 -type f 2>/dev/null | sed -n '1,30p'
  } > "$mon/pipeline-status.txt.tmp" 2>&1
  mv "$mon/pipeline-status.txt.tmp" "$mon/pipeline-status.txt"
  sleep 20
done
