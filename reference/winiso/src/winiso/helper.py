"""Headless Windows PE helper VM (QEMU + HVF on Apple Silicon).

Everything that genuinely needs DISM runs here. The helper is built from the target build's own
arm64 metadata ESD: index 1 (setup media) supplies the UEFI boot files, index 2 (WinRE) becomes
sources/boot.wim with a startnet.cmd that runs <work volume>\\job\\run.cmd and powers off.

Two exFAT raw disk images carry data in and out. The Mac writes inputs into "WINISOWORK", the VM
writes results back to it; "WINISOSCR" is reformatted as NTFS inside the VM for DISM mount/scratch
dirs. Volumes are located by marker files, never by disk number.
"""

import contextlib
import os
import plistlib
import shutil
import socket
import subprocess
import time
from pathlib import Path

from . import uupdump
from .util import WinIsoError, log, output, run, step, warn

QEMU_SHARE = Path("/opt/homebrew/share/qemu")
WORK_LABEL = "WINISOWORK"
SCRATCH_LABEL = "WINISOSCR"

STARTNET = r"""@echo off
wpeinit
set W=
for %%L in (C D E F G H I J K L M N O P Q R S T U V W Y Z) do if exist %%L:\WINISO.TAG set W=%%L:
if not defined W goto :halt
echo started %date% %time%> %W%\job\STARTED
if exist %W%\job\run.cmd call %W%\job\run.cmd %W% > %W%\job\run.log 2>&1
echo %errorlevel%> %W%\job\EXITCODE
:halt
wpeutil shutdown
"""


def crlf(text):
    return text.replace("\r\n", "\n").replace("\n", "\r\n")


NATIVE_DIR = Path(__file__).resolve().parent / "native"


def native_helper(cache_dir: Path):
    """winisohelper.exe for arm64 WinPE: rebuilt with zig when available, else the bundled binary."""
    src = NATIVE_DIR / "winisohelper.c"
    bundled = NATIVE_DIR / "winisohelper-arm64.exe"
    if shutil.which("zig"):
        out = cache_dir / "native" / "winisohelper.exe"
        if not out.exists() or out.stat().st_mtime < src.stat().st_mtime:
            out.parent.mkdir(parents=True, exist_ok=True)
            run(["zig", "cc", "-target", "aarch64-windows-gnu", "-O2", "-s", "-o", out, src],
                capture=True, quiet=True)
        return out
    if bundled.exists():
        return bundled
    raise WinIsoError("winisohelper.exe missing: install zig (brew install zig) to build it")


def helper_iso_path(cache_dir: Path, build_major: str):
    return cache_dir / "helper" / f"winpe-{build_major}-arm64" / "helper.iso"


def ensure_helper(cache_dir: Path, build: str):
    """Build (or reuse) the arm64 WinPE helper ISO matching the target build's major version."""
    major = build.split(".")[0]
    iso = helper_iso_path(cache_dir, major)
    if iso.exists():
        return iso
    step(f"Preparing arm64 WinPE helper for build {major}")
    hdir = iso.parent
    hdir.mkdir(parents=True, exist_ok=True)
    esd = hdir / "setup-arm64.esd"
    helper_esd = os.environ.get("WINISO_HELPER_ESD")
    if not esd.exists() and helper_esd:
        src = Path(helper_esd)
        if not src.is_file():
            raise WinIsoError(f"WINISO_HELPER_ESD does not exist: {src}")
        try:
            os.link(src, esd)
        except OSError:
            shutil.copy2(src, esd)
    if not esd.exists():
        try:
            listing = uupdump.find_build(build, arch="arm64")
        except WinIsoError:
            # any arm64 release of the same major build carries a compatible WinRE
            listing = uupdump.find_build(major, arch="arm64")
        files = uupdump.get_files(listing["uuid"], "en-us", "PROFESSIONAL")["files"]
        name = next(n for n in files if n.lower().startswith("professional_") and n.endswith(".esd"))
        f = files[name]
        run(["aria2c", "--no-conf", "-x16", "-s16", "--console-log-level=warn",
             "--summary-interval=0", "--file-allocation=none", f"--checksum=sha-1={f['sha1']}",
             "-d", hdir, "-o", esd.name + ".part", f["url"]])
        (hdir / (esd.name + ".part")).rename(esd)

    media = hdir / "media"
    if media.exists():
        shutil.rmtree(media)
    (media / "sources").mkdir(parents=True)
    run(["wimlib-imagex", "extract", esd, "1", "/efi", "/boot", "/bootmgr.efi",
         f"--dest-dir={media}", "--preserve-dir-structure", "--no-acls"], quiet=True)
    bootwim = media / "sources" / "boot.wim"
    run(["wimlib-imagex", "export", esd, "2", bootwim, "WinISO Helper PE", "--boot",
         "--compress=LZX"])
    startnet = hdir / "startnet.cmd"
    startnet.write_bytes(crlf(STARTNET).encode("ascii"))
    wim_update(bootwim, 1, [
        "delete --force /Windows/System32/winpeshl.ini",
        f"add '{startnet}' /Windows/System32/startnet.cmd",
    ])
    make_iso(media, iso, "WINISO_HELPER", uefi_only=True)
    shutil.rmtree(media)
    return iso


def wim_update(wim, index, commands):
    run(["wimlib-imagex", "update", wim, str(index)], input="\n".join(commands) + "\n",
        capture=True, quiet=True)


def make_iso(src: Path, iso: Path, label: str, *, uefi_only=False):
    tmp = iso.with_suffix(".iso.part")
    boot = ["-eltorito-platform", "efi", "-b", "efi/microsoft/boot/efisys_noprompt.bin", "-no-emul-boot"]
    if not uefi_only:
        boot = ["-b", "boot/etfsboot.com", "-no-emul-boot", "-boot-load-size", "8",
                "-eltorito-alt-boot"] + boot
    run(["mkisofs", "-quiet", "-iso-level", "3", "-udf", "-D", "-N", "-relaxed-filenames",
         "-allow-lowercase", "-allow-multidot", "-hide", "boot.catalog", "-hide-udf", "boot.catalog",
         *boot, "-V", label, "-o", tmp, src])
    tmp.rename(iso)


# ---------------------------------------------------------------------------------------------
# exFAT raw disk images shared with the VM


def create_disk(path: Path, size: str, label: str, marker: str):
    if path.exists():
        path.unlink()
    run(["mkfile", "-n", size, path], quiet=True)
    dev = _attach(path, mount=False)[0]
    try:
        run(["diskutil", "eraseDisk", "ExFAT", label, "GPT", dev], capture=True, quiet=True)
        mp = _mount_point_of(label)
        (mp / marker).touch()
    finally:
        _eject(dev)


@contextlib.contextmanager
def mounted(path: Path, label: str):
    dev, mp = _attach(path, mount=True)
    if mp is None:
        _eject(dev)
        raise WinIsoError(f"{path.name}: no mountable volume")
    try:
        yield mp
    finally:
        _eject(dev)


def _attach(path, mount):
    args = ["diskutil", "image", "attach", "--plist", "--nobrowse"]
    if not mount:
        args.append("--noMount")
    res = subprocess.run(args + [str(path)], capture_output=True)
    if res.returncode != 0:
        raise WinIsoError(f"attach {path} failed: {res.stderr.decode(errors='replace')}")
    ents = plistlib.loads(res.stdout)["system-entities"]
    whole = min((e["dev-entry"] for e in ents), key=len)
    mp = next((Path(e["mount-point"]) for e in ents if e.get("mount-point")), None)
    return whole, mp


def _mount_point_of(label):
    for _ in range(20):
        mp = Path("/Volumes") / label
        if mp.is_dir():
            return mp
        time.sleep(0.5)
    raise WinIsoError(f"volume {label} did not mount")


def _eject(dev):
    for attempt in range(5):
        if subprocess.run(["diskutil", "eject", dev], capture_output=True).returncode == 0:
            return
        time.sleep(2)
    subprocess.run(["diskutil", "unmountDisk", "force", dev], capture_output=True)
    subprocess.run(["diskutil", "eject", dev], capture_output=True)


# ---------------------------------------------------------------------------------------------
# VM runner


PROGRESS_MAGIC = b"WINISO-PROGRESS1"


def create_progress_disk(path: Path):
    path.write_bytes(PROGRESS_MAGIC + b"\n0\nwaiting for helper VM\n".ljust(1024 * 1024 - len(PROGRESS_MAGIC), b"\0"))


def read_progress(path: Path):
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return None
    if not head.startswith(PROGRESS_MAGIC):
        return None
    parts = head.split(b"\0", 1)[0].decode("utf-8", "replace").split("\n")
    if len(parts) < 3 or not parts[1].isdigit():
        return None
    return int(parts[1]), parts[2]


def run_job(helper_iso: Path, work_img: Path, scratch_img: Path, run_dir: Path, *,
            cpus=8, mem_gb=10, timeout_h=12, screenshot_every=0, on_progress=None):
    """Boot the helper, let it execute job\\run.cmd from the work disk, wait for power-off."""
    code = QEMU_SHARE / "edk2-aarch64-code.fd"
    if not code.exists():
        raise WinIsoError(f"QEMU UEFI firmware not found: {code}")
    run_dir.mkdir(parents=True, exist_ok=True)
    vars_fd = run_dir / "efivars.fd"
    if vars_fd.exists():
        vars_fd.unlink()
    run(["mkfile", "-n", "64m", vars_fd], quiet=True)
    # macOS UNIX socket paths are limited to about 104 bytes; external-drive
    # build paths with spaces quickly exceed that. Keep the control socket in /tmp.
    mon = Path("/tmp") / f"winiso-{os.getpid()}-monitor.sock"
    if mon.exists():
        mon.unlink()
    progress_img = run_dir / "progress.img"
    create_progress_disk(progress_img)

    cmd = [
        "qemu-system-aarch64",
        "-machine", "virt,highmem=on,gic-version=3", "-accel", "hvf", "-cpu", "host",
        "-smp", str(cpus), "-m", f"{mem_gb}G",
        "-drive", f"if=pflash,format=raw,readonly=on,file={code}",
        "-drive", f"if=pflash,format=raw,file={vars_fd}",
        "-device", "ramfb", "-device", "qemu-xhci", "-device", "usb-kbd",
        "-drive", f"if=none,id=cd0,media=cdrom,readonly=on,file={helper_iso}",
        "-device", "usb-storage,drive=cd0,removable=on",
        "-drive", f"if=none,id=work,format=raw,cache=unsafe,file={work_img}",
        "-device", "nvme,drive=work,serial=WINISOWORK",
        "-drive", f"if=none,id=scratch,format=raw,cache=unsafe,discard=unmap,file={scratch_img}",
        "-device", "nvme,drive=scratch,serial=WINISOSCR",
        "-drive", f"if=none,id=progress,format=raw,cache=directsync,file={progress_img}",
        "-device", "nvme,drive=progress,serial=WINISOPROG",
        "-display", "none", "-monitor", f"unix:{mon},server,nowait",
        "-nic", "none",
    ]
    log(f"booting helper VM (qemu-system-aarch64, hvf, {cpus} cpus, {mem_gb} GiB)")
    qlog = open(run_dir / "qemu.log", "w")
    proc = subprocess.Popen(cmd, stdout=qlog, stderr=subprocess.STDOUT)
    started = time.time()
    last_shot = 0
    shots = 0
    last_seq = 0
    try:
        while proc.poll() is None:
            elapsed = time.time() - started
            if elapsed > timeout_h * 3600:
                screendump(mon, run_dir / "timeout.ppm")
                proc.kill()
                raise WinIsoError(f"helper VM timed out after {timeout_h}h (see {run_dir})")
            if screenshot_every and elapsed - last_shot >= screenshot_every:
                shots += 1
                screendump(mon, run_dir / f"screen-{shots:04d}.ppm")
                last_shot = elapsed
            p = read_progress(progress_img)
            if p and p[0] != last_seq:
                last_seq = p[0]
                m, s = divmod(int(elapsed), 60)
                log(f"[vm {m:02d}:{s:02d}] {p[1]}", color="35")
                if on_progress:
                    on_progress(p[1])
            time.sleep(2)
    except KeyboardInterrupt:
        proc.kill()
        raise
    finally:
        qlog.close()
    log(f"helper VM powered off after {int(time.time() - started)}s")
    if proc.returncode != 0:
        raise WinIsoError(f"qemu exited with {proc.returncode}; see {run_dir / 'qemu.log'}")


def screendump(mon: Path, dest: Path):
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(5)
        s.connect(str(mon))
        s.sendall(f"screendump {dest}\n".encode())
        time.sleep(1)
        s.close()
    except OSError as e:
        warn(f"screendump failed: {e}")
