"""Download a UUP set with aria2c (resumable, sha-1 verified by the aria2 script checksums)."""

import hashlib
import json
import os
import re
import sys
from pathlib import Path

from . import uupdump
from .util import WinIsoError, log, run, step


def _use_local_uup(uup_dir: Path):
    """Research/offline path: seed from WINISO_SOURCE_UUP and validate against WINISO_MANIFEST."""
    src = os.environ.get("WINISO_SOURCE_UUP")
    manifest_path = os.environ.get("WINISO_MANIFEST")
    if not src or not manifest_path:
        return None
    src = Path(src)
    manifest = json.loads(Path(manifest_path).read_text())
    files = manifest["files"]
    uup_dir.mkdir(parents=True, exist_ok=True)
    for name, meta in sorted(files.items()):
        srcf, dst = src / name, uup_dir / name
        if not srcf.is_file():
            raise WinIsoError(f"local UUP source missing {name}")
        if not dst.exists() or dst.stat().st_size != srcf.stat().st_size:
            try:
                if dst.exists():
                    dst.unlink()
                os.link(srcf, dst)
            except OSError:
                import shutil
                shutil.copy2(srcf, dst)
    errors = []
    for name, meta in files.items():
        p = uup_dir / name
        if not p.is_file():
            errors.append(f"{name}: missing")
            continue
        if p.stat().st_size != int(meta["size"]):
            errors.append(f"{name}: size mismatch")
            continue
        h = hashlib.sha1()
        with p.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        if h.hexdigest() != meta["sha1"]:
            errors.append(f"{name}: sha1 mismatch")
    if errors:
        raise WinIsoError("local UUP validation failed: " + "; ".join(errors[:5]))
    log(f"local UUP set complete: {len(files)} files")
    return list(files)


def fetch_uup(build_id, lang, editions, uup_dir: Path, *, connections=16, jobs=5):
    step(f"Downloading UUP set ({lang}, {';'.join(editions)})")
    uup_dir.mkdir(parents=True, exist_ok=True)
    local = _use_local_uup(uup_dir)
    if local is not None:
        return local
    # Download URLs are signed and expire after a few hours, so always ask for a fresh script;
    # files already complete are skipped by aria2 via -c plus checksum verification.
    script = uupdump.aria2_script(build_id, lang, editions)
    script_path = uup_dir.parent / "aria2_script.txt"
    script_path.write_text(script)
    names = re.findall(r"^\s+out=(.+)$", script, re.M)

    run([
        "aria2c", "--no-conf", "--console-log-level=warn", "--summary-interval=30",
        f"--show-console-readout={str(sys.stderr.isatty()).lower()}",
        "--log-level=notice", f"--log={uup_dir.parent / 'aria2.log'}",
        f"-x{connections}", f"-s{connections}", f"-j{jobs}", "-c", "-R",
        "--file-allocation=none", "--auto-file-renaming=false", "--allow-overwrite=true",
        "--check-integrity=true", "-d", uup_dir, "-i", script_path,
    ])

    missing = [n for n in names if not (uup_dir / n).is_file() or (uup_dir / f"{n}.aria2").exists()]
    if missing:
        raise WinIsoError(f"{len(missing)} UUP files incomplete, e.g. {missing[:3]}")
    log(f"UUP set complete: {len(names)} files")
    return names
