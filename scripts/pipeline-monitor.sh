#!/bin/bash
set -u
base=${UUP_WORK_ROOT:?set UUP_WORK_ROOT to the external windows-arm64 work directory}
mon=${UUP_MONITOR_DIR:-$base/vm-monitor}
build_log=${UUP_BUILD_LOG:-$base/winiso-26h1.log}
build_dir=${UUP_BUILD_DIR:-$base/winiso-work/builds/28000.3779_arm64_en-us}
mkdir -p "$mon"
while true; do
  {
    date '+time %H:%M:%S'
    echo '--- winiso 26H1 build ---'
    if pgrep -f 'winiso.*build.*35a4876a' >/dev/null; then echo 'winiso: running'; else echo 'winiso: not running'; fi
    tail -n 45 "$build_log" 2>/dev/null || echo 'no winiso log yet'
    echo '--- build directory sizes ---'
    du -sh "$build_dir"/* 2>/dev/null | sort -h | tail -n 12
    echo '--- helper vm/progress ---'
    pgrep -fl 'qemu-system-aarch64|wimlib-imagex|cabextract' 2>/dev/null | sed -n '1,12p'
    find "$build_dir/vm" -maxdepth 3 -type f 2>/dev/null | sed -n '1,30p'
  } > "$mon/pipeline-status.txt.tmp" 2>&1
  mv "$mon/pipeline-status.txt.tmp" "$mon/pipeline-status.txt"
  sleep 20
done
