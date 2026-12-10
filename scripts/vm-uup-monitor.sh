#!/bin/bash
# Poll the Windows VM's UUP conversion state over SSH and mirror small artifacts
# into the local realtime monitor directory. The large ISO is not copied here.
set -u
base=${UUP_WORK_ROOT:?set UUP_WORK_ROOT to the external windows-arm64 work directory}
work=${UUP_VM_WORK_DIR:-$base/vm-uup}
mon=${UUP_MONITOR_DIR:-$base/vm-monitor}
key=${UUP_VM_SSH_KEY:-$work/vagrant_insecure_key}
ssh_port=${UUP_VM_SSH_PORT:-2222}
ssh_target=${UUP_VM_SSH_TARGET:-vagrant@127.0.0.1}
sshopts=(-i "$key" -o Port="$ssh_port" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=5 -o IdentitiesOnly=yes)
mkdir -p "$mon"
while true; do
  if ssh "${sshopts[@]}" "$ssh_target" 'echo ok' 2>/dev/null | grep -q ok; then
    ssh "${sshopts[@]}" "$ssh_target" 'powershell -NoProfile -Command "if (Test-Path C:\uupbuild\uup-build-console.log) { Get-Content C:\uupbuild\uup-build-console.log -Tail 100 } else { Write-Output ''uup build log not present'' }"' >"$mon/guest-uup-tail.txt.tmp" 2>/dev/null || true
    mv "$mon/guest-uup-tail.txt.tmp" "$mon/guest-uup-tail.txt" 2>/dev/null || true
    ssh "${sshopts[@]}" "$ssh_target" 'cmd /c "dir /b C:\uupbuild\*.iso 2>nul & dir /b C:\uupbuild\UUPs 2>nul | findstr /m /c:".esd" /c:".cab" /c:".msu" /c:".wim" /c:".psf" >nul & echo ---"' >"$mon/guest-files.txt.tmp" 2>/dev/null || true
    mv "$mon/guest-files.txt.tmp" "$mon/guest-files.txt" 2>/dev/null || true
    # Keep the QMP screenshot fresh too; it shows any elevated console/terminal activity if visible.
    python3 -I - "$work/qmp.sock" "$work/progress.png" <<'PY' >/dev/null 2>&1 || true
import json,socket,sys
s=socket.socket(socket.AF_UNIX); s.connect(sys.argv[1]); f=s.makefile('rw')
def cmd(x):
    f.write(json.dumps(x)+'\n'); f.flush()
    while True:
        m=json.loads(f.readline())
        if 'return' in m or 'error' in m: return m
f.readline(); cmd({'execute':'qmp_capabilities'})
cmd({'execute':'screendump','arguments':{'filename':sys.argv[2],'format':'png'}})
PY
  fi
  sleep 20
done
