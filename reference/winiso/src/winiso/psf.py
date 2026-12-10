"""Expand a UUP "wim + psf" cumulative update the way uup-converter's psfx.txt does.

The LCU .wim holds update.mum plus express.psf.cix.xml, an index into the .psf container. RAW entries
are written here on macOS (hash-checked); PA30/PA31 entries need Windows' ApplyDeltaB, so they are
copied into a small side container that winisohelper.exe expands inside the helper VM.
"""

import hashlib
import os
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

from .util import WinIsoError, log, run

NS = "{urn:ContainerIndex}"
FILETIME_EPOCH_DIFF = 116444736000000000  # 100ns between 1601-01-01 and 1970-01-01


def _msdelta_cli():
    path = os.environ.get("MS_DELTA")
    if path and Path(path).is_file():
        return path
    return shutil.which("ms-delta")


def _apply_delta_cli(tool, delta: bytes, target: Path, scratch: Path):
    """Apply a baseless PA30/PA31 payload with the native Rust ms-delta CLI."""
    din = scratch / ".msdelta-in.bin"
    dout = scratch / ".msdelta-out.bin"
    for p in (din, dout):
        p.unlink(missing_ok=True)
    din.write_bytes(delta)
    fmt = "pa31" if delta[:4] == b"PA31" else "pa30"
    res = subprocess.run([tool, "apply", "--format", fmt, "--delta", din, "--output", dout],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    din.unlink(missing_ok=True)
    if res.returncode != 0:
        raise WinIsoError(f"ms-delta failed for {target.name}: {res.stderr.decode(errors='replace')[-500:]}")
    os.replace(dout, target)


def expand_lcu(lcu_wim: Path, psf_path: Path, dest: Path, delta_blob: Path, delta_list: Path):
    """Apply lcu_wim to dest, fill RAW files from psf, and emit the delta entries for the VM.

    Returns the number of delta entries left for winisohelper psf-delta.
    """
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    run(["wimlib-imagex", "apply", lcu_wim, "1", dest, "--no-acls", "--no-attributes"],
        capture=True, quiet=True)

    cix = dest / "express.psf.cix.xml"
    if not cix.exists():
        cands = list(dest.glob("*.psf.cix.xml"))
        if not cands:
            raise WinIsoError(f"{lcu_wim.name}: no *.psf.cix.xml inside")
        cands[0].rename(cix)

    raw = deltas = skipped = native_deltas = 0
    delta_off = 0
    msdelta = _msdelta_cli()
    with open(psf_path, "rb") as psf, open(delta_blob, "wb") as blob, \
            open(delta_list, "w", encoding="utf-8", newline="\r\n") as lst:
        for _, el in ET.iterparse(cix, events=("end",)):
            if el.tag != NS + "File":
                continue
            rel = el.get("name")
            target = dest / rel.replace("\\", "/")
            src = el.find(f"{NS}Delta/{NS}Source")
            ftime = int(el.get("time"))
            if target.exists():
                skipped += 1
            elif src.get("type") == "RAW":
                psf.seek(int(src.get("offset")))
                data = psf.read(int(src.get("length")))
                want = el.find(f"{NS}Hash")
                if want is not None and want.get("alg") == "SHA256":
                    if hashlib.sha256(data).hexdigest().upper() != want.get("value").upper():
                        raise WinIsoError(f"psf hash mismatch: {rel}")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                mtime_ns = (ftime - FILETIME_EPOCH_DIFF) * 100
                os.utime(target, ns=(mtime_ns, mtime_ns))
                raw += 1
            elif src.get("type") in ("PA30", "PA31"):
                psf.seek(int(src.get("offset")))
                data = psf.read(int(src.get("length")))
                if msdelta:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    _apply_delta_cli(msdelta, data, target, dest)
                    mtime_ns = (ftime - FILETIME_EPOCH_DIFF) * 100
                    os.utime(target, ns=(mtime_ns, mtime_ns))
                    native_deltas += 1
                else:
                    blob.write(data)
                    lst.write(f"{delta_off}\t{len(data)}\t{ftime}\t{rel}\n")
                    delta_off += len(data)
                    deltas += 1
            else:
                raise WinIsoError(f"unsupported psf source type {src.get('type')} for {rel}")
            el.clear()
    log(f"psf: {raw} raw files written, {native_deltas} native delta files, {deltas} delta entries for the VM, {skipped} from wim")
    return deltas
