import argparse
import os
import shutil
import subprocess
from pathlib import Path

from . import uupdump
from .util import WinIsoError, log, missing_deps

ROOT = Path(__file__).resolve().parents[2]

DEFAULT_VIRTUAL = "Enterprise,Education,ProfessionalWorkstation,ProfessionalEducation,IoTEnterprise"
STAGES = ["fetch", "prepare", "service", "finalize", "iso"]


def host_defaults():
    cpus = max(2, min(8, (os.cpu_count() or 4) - 2))
    try:
        ram_gib = int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout) // 1024**3
    except ValueError:
        ram_gib = 16
    return cpus, max(4, min(10, ram_gib // 2))


def cmd_doctor(args):
    ok = True
    missing = missing_deps()
    for tool, pkg in sorted(missing.items()):
        print(f"  missing  {tool:22} (brew install {pkg})")
        ok = False
    if not missing:
        print("  tools    ok")
    from .helper import QEMU_SHARE
    fw = QEMU_SHARE / "edk2-aarch64-code.fd"
    print(f"  firmware {'ok' if fw.exists() else 'missing: ' + str(fw)}")
    print(f"  zig      {'ok (native helper rebuilt from source)' if shutil.which('zig') else 'not installed (bundled winisohelper-arm64.exe is used)'}")
    ok &= fw.exists()
    import platform
    arm = platform.machine() == "arm64"
    print(f"  host     {platform.machine()} {'(hvf ok)' if arm else '(Apple Silicon required)'}")
    ok &= arm
    free = shutil.disk_usage(args.work if Path(args.work).exists() else ROOT).free / 1024**3
    print(f"  disk     {free:.0f} GiB free (a build needs ~80 GiB)")
    return 0 if ok else 1


def cmd_search(args):
    builds = uupdump.list_builds(args.query or "", arch=args.arch)
    for b in builds[: args.limit]:
        print(f"{b['uuid']}  {b['arch']:6} {b['build']:12} {b['title']}")
    return 0


def cmd_build(args):
    from .build import BuildConfig, run_build

    cfg = BuildConfig(
        build=args.build,
        build_id=args.id,
        arch=args.arch,
        lang=args.lang.lower(),
        editions=[e.strip().lower() for e in args.editions.split(",") if e.strip()],
        virtual_editions=[] if args.no_virtual else [v.strip() for v in args.virtual.split(",") if v.strip()],
        updates=not args.no_updates,
        cleanup=not args.no_cleanup,
        work_dir=Path(args.work).resolve(),
        out_dir=Path(args.out).resolve(),
        cpus=args.cpus,
        mem_gb=args.mem,
        keep_work=args.keep_work,
        from_stage=args.from_stage,
        screenshots=args.screenshots,
    )
    iso = run_build(cfg)
    print(iso)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="winiso", description="Build Windows ISOs from UUP dump on macOS")
    p.add_argument("--work", default=str(ROOT / "work"), help="work/cache directory")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("doctor", help="check dependencies")
    sp.set_defaults(func=cmd_doctor)

    sp = sub.add_parser("search", help="list builds on uupdump")
    sp.add_argument("query", nargs="?")
    sp.add_argument("--arch", default="amd64")
    sp.add_argument("--limit", type=int, default=20)
    sp.set_defaults(func=cmd_search)

    sp = sub.add_parser("build", help="download a UUP set and build an ISO")
    sp.add_argument("--build", help="build number, e.g. 28000.2956 (default: newest Windows 11 release)")
    sp.add_argument("--id", help="uupdump update id (uuid); may be combined with --build for offline use")
    sp.add_argument("--arch", default="amd64", choices=["amd64", "arm64"])
    sp.add_argument("--lang", default="en-us", help="UUP language, e.g. en-us, ko-kr")
    sp.add_argument("--editions", default="core,professional")
    sp.add_argument("--virtual", default=DEFAULT_VIRTUAL, help="virtual editions derived from Pro")
    sp.add_argument("--no-virtual", action="store_true")
    sp.add_argument("--no-updates", action="store_true", help="skip DISM update integration")
    sp.add_argument("--no-cleanup", action="store_true", help="skip StartComponentCleanup")
    sp.add_argument("--out", default=str(ROOT / "out"))
    cpus, mem = host_defaults()
    sp.add_argument("--cpus", type=int, default=cpus, help=f"helper VM cpus (default {cpus})")
    sp.add_argument("--mem", type=int, default=mem, help=f"helper VM memory in GiB (default {mem})")
    sp.add_argument("--from-stage", choices=STAGES, help="redo the build from this stage")
    sp.add_argument("--keep-work", action="store_true", help="keep intermediate images")
    sp.add_argument("--screenshots", type=int, default=0, metavar="SEC",
                    help="save helper VM screenshots every SEC seconds (debug)")
    sp.set_defaults(func=cmd_build)

    args = p.parse_args(argv)
    try:
        return args.func(args)
    except WinIsoError as e:
        log(f"error: {e}", color="1;31")
        return 1
    except KeyboardInterrupt:
        log("interrupted", color="1;31")
        return 130
