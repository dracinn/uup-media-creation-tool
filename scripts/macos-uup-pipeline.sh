#!/bin/bash
# End-to-end 26H1 pipeline: macOS downloads/verifies the Microsoft UUP payload,
# streams it into the Windows VM, then starts and monitors Windows-native conversion.
set -u
set -o pipefail
base=/Volumes/Storage/AppleSiliconWin11/windows-arm64
hostdir=$base/26h1-host
outdir=$base/26h1-output
work=$base/vm-uup
key=$work/vagrant_insecure_key
log=$base/macos-uup-pipeline.log
expected_count=69
expected_bytes=9260873057
mkdir -p "$outdir"
sshopts=(-i "$key" -o Port=2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=8 -o IdentitiesOnly=yes)
say(){ printf '%(%H:%M:%S)T %s\n' -1 "$*" | tee -a "$log"; }
say 'pipeline started; waiting for macOS UUP download'
while pgrep -f 'aria2c .*aria2-26h1.txt' >/dev/null; do sleep 20; done
say 'aria2 stopped; verifying payload manifest'
python3 - "$hostdir" <<'PY' 2>&1 | tee -a "$log"
import json, hashlib, os, sys
root=sys.argv[1]
uup=os.path.join(root,'UUPs')
manifest=json.load(open(os.path.join(root,'uup-manifest.json')))
files=manifest['files']
errors=[]
total=0
for name,meta in sorted(files.items()):
    p=os.path.join(uup,name)
    if not os.path.exists(p):
        errors.append(name+': missing')
        continue
    want=int(meta['size'])
    got=os.path.getsize(p)
    total += got
    if got != want:
        errors.append(f'{name}: size {got} != {want}')
        continue
    h=hashlib.sha1()
    with open(p,'rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):
            h.update(chunk)
    if h.hexdigest() != meta['sha1']:
        errors.append(f'{name}: sha1 mismatch')
extra=[n for n in os.listdir(uup) if n not in files and not n.startswith('.')]
if extra:
    errors.append('unexpected extra files: '+', '.join(extra[:10]))
if any(n.endswith('.aria2') for n in os.listdir(uup)):
    errors.append('incomplete aria2 control files remain')
if errors:
    print('VERIFY_FAIL')
    print('\n'.join(errors[:30]))
    sys.exit(1)
print(f'VERIFY_OK files={len(files)} bytes={total}')
PY
rc=${PIPESTATUS[0]}
if [ "$rc" != 0 ]; then say 'payload verification failed; stopping'; exit 1; fi
say 'staging conversion scripts into VM'
scp "${sshopts[@]}" "$base/vm-uup-staging/ConvertConfig.ini" vagrant@127.0.0.1:ConvertConfig.ini >>"$log" 2>&1
scp "${sshopts[@]}" "$base/vm-uup-staging/run-conversion-only.ps1" vagrant@127.0.0.1:run-conversion-only.ps1 >>"$log" 2>&1
scp "${sshopts[@]}" "$base/vm-uup-staging/start-conversion.ps1" vagrant@127.0.0.1:start-conversion.ps1 >>"$log" 2>&1
ssh "${sshopts[@]}" vagrant@127.0.0.1 'cmd /c "copy /y C:\Users\vagrant\ConvertConfig.ini C:\uupbuild\ConvertConfig.ini >nul & copy /y C:\Users\vagrant\run-conversion-only.ps1 C:\uupbuild\run-conversion-only.ps1 >nul & copy /y C:\Users\vagrant\start-conversion.ps1 C:\uupbuild\start-conversion.ps1 >nul"' >>"$log" 2>&1
say 'clearing old guest UUPs directory'
ssh "${sshopts[@]}" vagrant@127.0.0.1 'cmd /c "rd /s /q C:\uupbuild\UUPs 2>nul & mkdir C:\uupbuild\UUPs"' >>"$log" 2>&1
say 'streaming UUP payload from macOS to VM'
if tar -C "$hostdir" -cf - UUPs | ssh "${sshopts[@]}" vagrant@127.0.0.1 'tar -C C:\uupbuild -xf -' >>"$log" 2>&1; then
  say 'payload transfer stream completed'
else
  say 'payload transfer failed'
  exit 1
fi
say 'checking transferred file count and size'
stats=$(ssh "${sshopts[@]}" vagrant@127.0.0.1 'powershell -NoProfile -Command "$f=Get-ChildItem C:\uupbuild\UUPs -File; Write-Output (\"count=\" + $f.Count + \" sum=\" + ($f | Measure-Object Length -Sum).Sum)"' 2>/dev/null | tr -d '\r' | tail -n 1)
echo "$stats" | tee -a "$log"
if [ "$stats" != "count=$expected_count sum=$expected_bytes" ]; then
  say "guest payload mismatch; expected count=$expected_count sum=$expected_bytes"
  exit 1
fi
say 'guest payload matches; starting Windows-native conversion'
ssh "${sshopts[@]}" vagrant@127.0.0.1 'powershell -NoProfile -ExecutionPolicy Bypass -File C:\uupbuild\start-conversion.ps1' 2>&1 | tee -a "$log"
say 'polling for output ISO'
while true; do
  iso=$(ssh "${sshopts[@]}" vagrant@127.0.0.1 'cmd /c "dir /b C:\uupbuild\*.iso 2>nul"' 2>/dev/null | head -n 1 | tr -d '\r')
  if [ -n "$iso" ]; then
    size1=$(ssh "${sshopts[@]}" vagrant@127.0.0.1 "powershell -NoProfile -Command \"(Get-Item 'C:\\uupbuild\\$iso').Length\"" 2>/dev/null | tr -dc '0-9')
    sleep 20
    size2=$(ssh "${sshopts[@]}" vagrant@127.0.0.1 "powershell -NoProfile -Command \"(Get-Item 'C:\\uupbuild\\$iso').Length\"" 2>/dev/null | tr -dc '0-9')
    if [ -n "$size1" ] && [ "$size1" = "$size2" ]; then
      say "guest ISO appears stable: $iso ($size2 bytes); copying back"
      if scp "${sshopts[@]}" "vagrant@127.0.0.1:C:/uupbuild/$iso" "$outdir/" >>"$log" 2>&1; then
        say "copied to $outdir/$iso"
        break
      else
        say 'ISO copy failed'
        exit 1
      fi
    else
      say "ISO $iso still being written ($size1 -> $size2)"
    fi
  fi
  endline=$(ssh "${sshopts[@]}" vagrant@127.0.0.1 'cmd /c "findstr /c:\"converter exit code\" C:\uupbuild\uup-build-console.log 2>nul"' 2>/dev/null | tail -n 1 | tr -d '\r')
  if [ -n "$endline" ]; then
    say "conversion ended without a stable ISO: $endline"
    exit 1
  fi
  sleep 60
done
say 'pipeline done'
