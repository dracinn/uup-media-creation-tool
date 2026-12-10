import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

BREW_DEPS = {
    "aria2c": "aria2",
    "wimlib-imagex": "wimlib",
    "cabextract": "cabextract",
    "7zz": "sevenzip",
    "mkisofs": "cdrtools",
    "qemu-system-aarch64": "qemu",
}


class WinIsoError(Exception):
    pass


def log(msg, *, color="36"):
    stamp = time.strftime("%H:%M:%S")
    if sys.stderr.isatty():
        print(f"\033[2m{stamp}\033[0m \033[{color}m{msg}\033[0m", file=sys.stderr, flush=True)
    else:
        print(f"{stamp} {msg}", file=sys.stderr, flush=True)


def step(msg):
    log(f"==> {msg}", color="1;34")


def warn(msg):
    log(f"warning: {msg}", color="33")


def run(cmd, *, cwd=None, capture=False, check=True, env=None, input=None, quiet=False):
    cmd = [str(c) for c in cmd]
    if not quiet:
        log("$ " + " ".join(cmd), color="2")
    res = subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        input=input,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.STDOUT if capture else None,
    )
    if check and res.returncode != 0:
        out = f"\n{res.stdout}" if capture and res.stdout else ""
        raise WinIsoError(f"command failed ({res.returncode}): {' '.join(cmd)}{out}")
    return res


def output(cmd, **kw):
    return run(cmd, capture=True, quiet=kw.pop("quiet", True), **kw).stdout


def missing_deps():
    return {tool: pkg for tool, pkg in BREW_DEPS.items() if shutil.which(tool) is None}


def require_deps():
    missing = missing_deps()
    if missing:
        pkgs = " ".join(sorted(set(missing.values())))
        raise WinIsoError(f"missing tools: {', '.join(missing)}\n  install: brew install {pkgs}")


class State:
    """Tiny JSON file recording which pipeline stages finished, so a build can resume."""

    def __init__(self, path: Path):
        self.path = path
        self.data = json.loads(path.read_text()) if path.exists() else {}

    def done(self, stage):
        return self.data.get("stages", {}).get(stage) is not None

    def mark(self, stage, info=True):
        self.data.setdefault("stages", {})[stage] = info
        self.save()

    def clear_from(self, stages, first):
        stages_map = self.data.get("stages", {})
        for s in stages[stages.index(first):]:
            stages_map.pop(s, None)
        self.save()

    def __getitem__(self, key):
        return self.data[key]

    def get(self, key, default=None):
        return self.data.get(key, default)

    def __setitem__(self, key, value):
        self.data[key] = value
        self.save()

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False))
        os.replace(tmp, self.path)


def human_size(n):
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if n < 1024 or unit == "TiB":
            return f"{n:.1f}{unit}" if unit != "B" else f"{n}B"
        n /= 1024
