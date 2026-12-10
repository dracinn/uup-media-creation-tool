#!/bin/bash
# Wait for the unattended Windows install to expose SSH, stage the 26H1 UUP build
# files, launch conversion inside the VM, and mirror small status artifacts locally.
set -u
base=/Volumes/Storage/AppleSiliconWin11/windows-arm64
work=$base/vm-uup
key=$work/vagrant_insecure_key
log=$base/vm-uup-orchestrate.log
sshopts=(-i "$key" -o Port=2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=5 -o IdentitiesOnly=yes)
say(){ printf '%(%H:%M:%S)T %s\n' -1 "$*" | tee -a "$log"; }
say 'waiting for Windows VM SSH'
for i in $(seq 1 720); do
  if ssh "${sshopts[@]}" vagrant@127.0.0.1 'echo ok' 2>/dev/null | grep -q ok; then break; fi
  sleep 10
  if [ "$i" = 720 ]; then say 'TIMEOUT waiting for SSH'; exit 1; fi
done
say 'SSH is available; staging UUP build files'
scp "${sshopts[@]}" "$base/uupbuild.zip" vagrant@127.0.0.1:uupbuild.zip >>"$log" 2>&1
ssh "${sshopts[@]}" vagrant@127.0.0.1 'powershell -NoProfile -Command "Expand-Archive -LiteralPath C:\Users\vagrant\uupbuild.zip -DestinationPath C:\uupbuild -Force; Get-ChildItem C:\uupbuild"' >>"$log" 2>&1
say 'starting UUP download/conversion in guest'
ssh "${sshopts[@]}" vagrant@127.0.0.1 'powershell -NoProfile -ExecutionPolicy Bypass -File C:\uupbuild\start-uup.ps1' >>"$log" 2>&1
say 'guest conversion launched; polling for completion'
while true; do
  out=$(ssh "${sshopts[@]}" vagrant@127.0.0.1 'cmd /c "if exist C:\uupbuild\*.iso (echo ISO_FOUND) else (echo NO_ISO) & if exist C:\uupbuild\uup-build-console.log (powershell -NoProfile -Command \"Get-Content C:\uupbuild\uup-build-console.log -Tail 3\")"' 2>/dev/null || true)
  printf '%s\n' "$out" > "$base/vm-monitor/guest-uup-tail.txt" 2>/dev/null || true
  printf '%s\n' "$out" | grep -q ISO_FOUND && { say 'ISO_FOUND in guest'; break; }
  printf '%s\n' "$out" | grep -qi 'conversion process finished' && { say 'conversion reports finished'; break; }
  sleep 30
done
say 'orchestrator done'
