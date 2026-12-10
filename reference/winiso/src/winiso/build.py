"""Build pipeline: fetch -> prepare (macOS) -> service (WinPE VM) -> finalize (macOS) -> iso."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from . import helper, jobscript, psf, uupdump
from .fetch import fetch_uup
from .util import State, WinIsoError, human_size, log, output, require_deps, run, step, warn

STAGES = ["fetch", "prepare", "service", "finalize", "iso"]

# Edition ESD order used by convert-UUP.cmd when it builds a multi-edition install.wim.
EDITION_ORDER = [
    "core", "coren", "coresinglelanguage", "corecountryspecific",
    "professional", "professionaln", "professionaleducation", "professionaleducationn",
    "professionalworkstation", "professionalworkstationn", "education", "educationn",
    "enterprise", "enterprisen", "enterpriseg", "enterprisegn", "cloudedition", "cloudeditionn",
]

# File names convert-UUP.cmd copies from ISO\sources into boot.wim index 2 (bin\bootwim.txt,
# bin\bootmui.txt), i.e. what Windows Setup needs to run from the boot image.
BOOT_WIM_FILES = """alert.gif api-ms-win-core-apiquery-l1-1-0.dll api-ms-win-downlevel-advapi32-l1-1-0.dll
api-ms-win-downlevel-advapi32-l1-1-1.dll api-ms-win-downlevel-advapi32-l2-1-0.dll api-ms-win-downlevel-advapi32-l2-1-1.dll
api-ms-win-downlevel-advapi32-l3-1-0.dll api-ms-win-downlevel-advapi32-l4-1-0.dll api-ms-win-downlevel-kernel32-l1-1-0.dll
api-ms-win-downlevel-kernel32-l2-1-0.dll api-ms-win-downlevel-ole32-l1-1-0.dll api-ms-win-downlevel-ole32-l1-1-1.dll
api-ms-win-downlevel-shlwapi-l1-1-0.dll api-ms-win-downlevel-shlwapi-l1-1-1.dll api-ms-win-downlevel-user32-l1-1-0.dll
api-ms-win-downlevel-user32-l1-1-1.dll api-ms-win-downlevel-version-l1-1-0.dll appcompat.xsl appcompat_bidi.xsl
appcompat_detailed_bidi_txt.xsl appcompat_detailed_txt.xsl appraiser.dll ARUNIMG.dll arunres.dll autorun.dll bcd.dll
bootsvc.dll cmisetup.dll compatctrl.dll compatprovider.dll compliance.ini cryptosetup.dll diager.dll diagnostic.dll
diagtrack.dll diagtrackrunner.exe dism.exe dismapi.dll dismcore.dll dismcoreps.dll dismprov.dll
ext-ms-win-advapi32-encryptedfile-l1-1-0.dll folderprovider.dll hwcompat.dll hwcompat.txt hwcompatPE.txt hwexclude.txt
hwexcludePE.txt hwreqchk.dll idwbinfo.txt imagelib.dll imagingprovider.dll input.dll lang.ini locale.nls logprovider.dll
MediaSetupUIMgr.dll ndiscompl.dll nlsbres.dll ntdsupg.dll offline.xml pnpibs.dll reagent.admx reagent.dll reagent.xml
rollback.exe schema.dat segoeui.ttf ServicingCommon.dll setup.exe setupcompat.dll SetupCore.dll SetupHost.exe SetupMgr.dll
SetupPlatform.cfg SetupPlatform.dll SetupPlatform.exe SetupPrep.exe SmiEngine.dll spflvrnt.dll spprgrss.dll spwizeng.dll
spwizimg.dll spwizres.dll sqmapi.dll testplugin.dll unattend.dll unbcl.dll upgloader.dll upgrade_frmwrk.xml utcapi.dll
uxlib.dll uxlibres.dll vhdprovider.dll w32uiimg.dll w32uires.dll warning.gif wdsclient.dll wdsclientapi.dll
wdscommonlib.dll wdscore.dll wdscsl.dll wdsimage.dll wdstptc.dll wdsutil.dll wimgapi.dll wimprovider.dll win32ui.dll
WinDlp.dll winsetup.dll wpx.dll xmllite.dll deployprovider.dll osimageprovider.dll pnppropmig.dll UnattendMgr.dll
UpdateCompression.dll WinSetupBoot.hiv WinSetupBoot.sys WinSetupMon.hiv WinSetupMon.sys""".split()

BOOT_MUI_FILES = """appraiser.dll.mui arunres.dll.mui cmisetup.dll.mui compatctrl.dll.mui compatprovider.dll.mui
deployprovider.dll.mui dism.exe.mui dismapi.dll.mui dismcore.dll.mui dismprov.dll.mui folderprovider.dll.mui
imagingprovider.dll.mui input.dll.mui logprovider.dll.mui MediaSetupUIMgr.dll.mui nlsbres.dll.mui osimageprovider.dll.mui
pnpibs.dll.mui reagent.adml reagent.dll.mui rollback.exe.mui setup.exe.mui setup_help_upgrade_or_custom.rtf
setupcompat.dll.mui SetupCore.dll.mui SetupMgr.dll.mui setupplatform.exe.mui SetupPrep.exe.mui smiengine.dll.mui
spwizres.dll.mui upgloader.dll.mui uxlibres.dll.mui vhdprovider.dll.mui vofflps.rtf vofflps_server.rtf w32uires.dll.mui
wdsclient.dll.mui wdsimage.dll.mui wimgapi.dll.mui wimprovider.dll.mui WinDlp.dll.mui winsetup.dll.mui""".split()

ARCH = {
    "amd64": {"label": "X64", "prefix": "amd64", "wim": "x64", "bootefi": "bootx64.efi"},
    "arm64": {"label": "ARM64", "prefix": "arm64", "wim": "arm64", "bootefi": "bootaa64.efi"},
}

os.environ["WIMLIB_IMAGEX_IGNORE_CASE"] = "1"


@dataclass
class BuildConfig:
    build: str | None
    build_id: str | None
    arch: str
    lang: str
    editions: list
    virtual_editions: list
    updates: bool
    cleanup: bool
    work_dir: Path
    out_dir: Path
    cpus: int = 8
    mem_gb: int = 10
    keep_work: bool = False
    from_stage: str | None = None
    screenshots: int = 0


@dataclass
class Ctx:
    cfg: BuildConfig
    listing: dict
    bdir: Path
    uup: Path
    state: State
    meta: dict = field(default_factory=dict)

    def save_meta(self):
        self.state["meta"] = self.meta


# ---------------------------------------------------------------------------------------------


def run_build(cfg: BuildConfig):
    require_deps()
    if cfg.from_stage and cfg.from_stage not in STAGES:
        raise WinIsoError(f"unknown stage {cfg.from_stage}; stages: {', '.join(STAGES)}")

    if cfg.build_id:
        listing = {"uuid": cfg.build_id, "build": cfg.build or "unknown", "arch": cfg.arch,
                   "title": cfg.build or cfg.build_id}
    else:
        listing = uupdump.find_build(cfg.build, arch=cfg.arch)
    if listing["arch"] != cfg.arch:
        raise WinIsoError(f"{listing['uuid']} is {listing['arch']}, expected {cfg.arch}")
    step(f"{listing['title']} [{listing['arch']}] {listing['uuid']}")

    name = f"{listing['build']}_{cfg.arch}_{cfg.lang}"
    bdir = cfg.work_dir / "builds" / name
    ctx = Ctx(cfg, listing, bdir, cfg.work_dir / "uup" / name / "UUPs", State(bdir / "state.json"))
    if cfg.from_stage:
        ctx.state.clear_from(STAGES, cfg.from_stage)
    ctx.meta = ctx.state.get("meta", {})

    for stage, fn in [("fetch", stage_fetch), ("prepare", stage_prepare), ("service", stage_service),
                      ("finalize", stage_finalize), ("iso", stage_iso)]:
        if ctx.state.done(stage):
            log(f"stage {stage}: already done")
            continue
        if stage == "service" and not cfg.updates:
            ctx.state.mark(stage, "skipped")
            continue
        fn(ctx)
        ctx.save_meta()
        ctx.state.mark(stage)
    return Path(ctx.meta["iso_path"])


# ---------------------------------------------------------------------------------------------
# fetch


def stage_fetch(ctx: Ctx):
    editions = sorted(ctx.cfg.editions, key=lambda e: EDITION_ORDER.index(e) if e in EDITION_ORDER else 99)
    import os
    if not (os.environ.get("WINISO_SOURCE_UUP") and os.environ.get("WINISO_MANIFEST")):
        available, _ = uupdump.list_editions(ctx.listing["uuid"], ctx.cfg.lang)
        missing = [e for e in editions if e.upper() not in available]
        if missing:
            raise WinIsoError(f"editions not available for this build/lang: {missing} (have {available})")
    fetch_uup(ctx.listing["uuid"], ctx.cfg.lang, editions, ctx.uup)


# ---------------------------------------------------------------------------------------------
# prepare (macOS): ISO tree, install.wim, winre.wim, update payloads


def wim_image_info(wim, index):
    info = {}
    for line in output(["wimlib-imagex", "info", wim, str(index)]).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            info.setdefault(k.strip(), v.strip())
    return info


def cab_names(cab):
    res = subprocess.run(["cabextract", "-l", str(cab)], capture_output=True, text=True)
    names = []
    for line in res.stdout.splitlines():
        parts = line.split(" | ")
        if len(parts) == 3:
            names.append(parts[2].strip())
    return names


def cab_file(cab, name, dest):
    run(["cabextract", "-q", "-F", name, "-d", dest, cab], capture=True, quiet=True, check=False)
    hits = [p for p in Path(dest).rglob("*") if p.name.lower() == name.lower()]
    return hits[0] if hits else None


def classify_cab(cab: Path, tmp: Path):
    """Return (kind, detail) for a Windows1x.0-KB*.cab following convert-UUP :cab2/:procmum."""
    names = cab_names(cab)
    lower = [n.lower() for n in names]
    if "update.mum" not in lower:
        return "setupdu", None
    mum_dir = tmp / cab.stem
    shutil.rmtree(mum_dir, ignore_errors=True)
    mum_dir.mkdir(parents=True)
    mum = cab_file(cab, "update.mum", mum_dir).read_text(errors="replace")
    if "Package_for_RollupFix" in mum:
        return "lcu", mum
    if "Package_for_SafeOSDU" in mum:
        return "safeos", mum
    if any(re.search(r"_microsoft-windows-(sysreset|winpe_tools|winre-tools|i\.\.dsetup-rejuvenation)_", n) for n in lower):
        return "safeos", mum
    if any("_microsoft-windows-servicingstack_" in n for n in lower):
        return "ssu", mum
    if "WinPE" in mum and 'Edition"' not in mum:
        return "winpe", mum
    return "general", mum


def stage_prepare(ctx: Ctx):
    cfg, bdir, uup = ctx.cfg, ctx.bdir, ctx.uup
    step("Preparing images on macOS (wimlib)")
    for d in ("iso", "stage", "refs", "pkg", "tmp"):
        shutil.rmtree(bdir / d, ignore_errors=True)
        (bdir / d).mkdir(parents=True)

    metas = []
    for esd in sorted(uup.glob("*.esd"), key=lambda p: p.name.lower()):
        m = re.match(r"^([a-z]+)_[a-z]{2,3}-[a-z-]+\.esd$", esd.name.lower())
        if m and m.group(1) in cfg.editions:
            metas.append((EDITION_ORDER.index(m.group(1)) if m.group(1) in EDITION_ORDER else 99, esd))
    metas = [e for _, e in sorted(metas)]
    if not metas:
        raise WinIsoError(f"no edition metadata ESDs for {cfg.editions} in {uup}")
    first = metas[0]
    info3 = wim_image_info(first, 3)
    build = int(info3["Build"])
    ctx.meta.update(build=build, spbuild=int(info3.get("Service Pack Build", 0)),
                    lang=info3.get("Default Language", cfg.lang), metadata_esds=[str(p) for p in metas])

    log("converting FOD/language cabs to reference ESDs")
    skip = re.compile(r"(windows.*-kb|ssu-|retaildemo|holographic-desktop-fod|desktopdeployment|aggregatedmetadata)", re.I)
    for cab in sorted(uup.glob("*.cab")):
        if skip.search(cab.name):
            continue
        if "update.mum" not in [n.lower() for n in cab_names(cab)]:
            continue
        tmp = bdir / "tmp" / cab.stem
        run(["cabextract", "-q", "-k", "-d", tmp, cab], capture=True, quiet=True)
        run(["wimlib-imagex", "capture", tmp, bdir / "refs" / f"{cab.stem}.esd", "Edition Package",
             "Edition Package", "--compress=XPRESS", "--no-acls", "--norpfix"], capture=True, quiet=True)
        shutil.rmtree(tmp)
    refs = [f"--ref={uup}/*.esd", f"--ref={bdir}/refs/*.esd"]

    log("creating ISO layout")
    iso = bdir / "iso"
    run(["wimlib-imagex", "apply", first, "1", iso, "--no-acls", "--no-attributes"], capture=True, quiet=True)
    (iso / "MediaMeta.xml").unlink(missing_ok=True)

    install = bdir / "stage" / "install.wim"
    editions = []
    for esd in metas:
        i3 = wim_image_info(esd, 3)
        name, ed = i3["Name"], i3["Edition ID"]
        log(f"exporting {name} to install.wim")
        run(["wimlib-imagex", "export", esd, "3", install, *refs, "--compress=LZX"], capture=True, quiet=True)
        editions.append({"edition": ed, "name": name, "description": i3.get("Description", name)})
        run(["wimlib-imagex", "info", install, str(len(editions)),
             "--image-property", f"DISPLAYNAME={name}", "--image-property", f"DISPLAYDESCRIPTION={name}",
             "--image-property", f"FLAGS={ed}"], capture=True, quiet=True)
    ctx.meta["editions"] = editions

    log("exporting winre.wim")
    run(["wimlib-imagex", "export", first, "2", bdir / "stage" / "winre.wim", "--compress=LZX", "--boot"],
        capture=True, quiet=True)

    if cfg.updates:
        prepare_updates(ctx)
    ctx.meta["virtual"] = [v for v in jobscript.VIRTUAL_EDITIONS if v in cfg.virtual_editions] \
        if any(e["edition"] == "Professional" for e in editions) else []
    shutil.rmtree(bdir / "tmp", ignore_errors=True)


def prepare_updates(ctx: Ctx):
    bdir, uup = ctx.bdir, ctx.uup
    pkg = bdir / "pkg"
    tmp = bdir / "tmp" / "updates"
    tmp.mkdir(parents=True, exist_ok=True)
    kinds = {"ssu": [], "general": [], "safeos": [], "setupdu": [], "lcu": [], "lcu_cab": []}
    ctx.meta["lcu"] = []

    for msu in sorted(uup.glob("*.msu")):
        with open(msu, "rb") as f:
            magic = f.read(5)
        if magic != b"MSWIM":
            raise WinIsoError(f"{msu.name}: only WIM-format .msu files are supported")
        listing = [l.strip().lstrip("/") for l in output(["wimlib-imagex", "dir", msu, "1"]).splitlines()]
        mdir = tmp / msu.stem
        mdir.mkdir(parents=True, exist_ok=True)
        agg = [n for n in listing if n.lower().endswith(".aggregatedmetadata.cab")]
        if agg:
            run(["wimlib-imagex", "extract", msu, "1", "/" + agg[0], f"--dest-dir={mdir}", "--no-acls"],
                capture=True, quiet=True)
            if any("hotpatchcompdb" in n.lower() for n in cab_names(mdir / agg[0])):
                warn(f"{msu.name} is a hotpatch update; the converter skips it, so do we")
                continue
        wanted = [n for n in listing if re.match(r"^(SSU-.*|RCU-.*)\.cab$", n, re.I)
                  or re.match(r"^.*Windows.*-KB.*\.(wim|psf)$", n, re.I)]
        run(["wimlib-imagex", "extract", msu, "1", *["/" + n for n in wanted], f"--dest-dir={mdir}",
             "--no-acls"], capture=True, quiet=True)
        for n in wanted:
            if n.upper().startswith("RCU-"):
                raise WinIsoError(f"{msu.name} carries an RCU ({n}); not supported yet")
            if n.upper().startswith("SSU-"):
                (pkg / "ssu").mkdir(exist_ok=True)
                shutil.move(mdir / n, pkg / "ssu" / n)
                kinds["ssu"].append(f"pkg\\ssu\\{n}")
        lcu_wim = next((mdir / n for n in wanted if n.lower().endswith(".wim")), None)
        lcu_psf = next((mdir / n for n in wanted if n.lower().endswith(".psf")), None)
        if not (lcu_wim and lcu_psf):
            raise WinIsoError(f"{msu.name}: LCU wim/psf pair not found")
        kb = lcu_wim.stem
        log(f"expanding {kb} (psf)")
        expanded = tmp / "expanded" / kb
        (pkg / "lcu").mkdir(exist_ok=True)
        psf.expand_lcu(lcu_wim, lcu_psf, expanded, pkg / "lcu" / f"{kb}-deltas.bin",
                       pkg / "lcu" / f"{kb}-deltas.tsv")
        mum_path = expanded / "update.mum"
        mum = mum_path.read_text(errors="replace")
        ctx.meta.setdefault("lcu", []).append({
            "name": kb,
            "mum_mtime": mum_path.stat().st_mtime,
            "version": (re.search(r'Package_for_RollupFix"[^>]*version="([^"]+)"', mum) or [None, None])[1],
        })
        for ed in ("CoreEdition", "ProfessionalEdition"):
            if f"Microsoft-Windows-{ed}" not in mum:
                warn(f"{kb}: update.mum lacks Microsoft-Windows-{ed}; the converter would skip that edition")
        if "Baseline" in mum:
            warn(f"{kb}: Baseline LCU; CBS Baseline registry marking is not implemented")
        log(f"packing expanded {kb}")
        run(["wimlib-imagex", "capture", expanded, pkg / "lcu" / f"{kb}.wim", kb, "--compress=XPRESS",
             "--no-acls", "--norpfix"], capture=True, quiet=True)
        shutil.rmtree(expanded)
        kinds["lcu"].append(kb)
        shutil.rmtree(mdir)

    for cab in sorted(uup.glob("*.cab")):
        if not re.search(r"windows1\d?\.\d-kb", cab.name, re.I):
            continue
        kind, _ = classify_cab(cab, tmp)
        log(f"{cab.name}: {kind}")
        if kind == "setupdu":
            kinds["setupdu"].append(str(cab))
            continue
        if kind == "winpe":
            continue
        target = {"lcu": "lcu_cab"}.get(kind, kind)
        (pkg / kind).mkdir(exist_ok=True)
        dest = pkg / kind / cab.name
        try:
            os.link(cab, dest)
        except OSError:
            shutil.copyfile(cab, dest)
        kinds[target].append(f"pkg\\{kind}\\{cab.name}")
    if kinds["lcu_cab"]:
        raise WinIsoError("cab-format LCUs are not supported yet (expected wim+psf .msu)")

    edge = uup / "Edge.wim"
    if not edge.exists():
        edge = next(iter(uup.glob("*Edge*.wim")), None)
    if edge:
        (pkg / "edge").mkdir(exist_ok=True)
        shutil.copyfile(edge, pkg / "edge" / "Edge.wim")
    ctx.meta["updates"] = {k: v for k, v in kinds.items() if k != "lcu_cab"}
    ctx.meta["edge"] = edge is not None

    dism = pkg / "dism"
    dism.mkdir()
    for f in (bdir / "iso" / "sources").iterdir():
        if f.is_file():
            shutil.copy2(f, dism / f.name)
        elif re.match(r"^[a-z]{2}-[a-z]{2}$", f.name, re.I):
            shutil.copytree(f, dism / f.name)


# ---------------------------------------------------------------------------------------------
# service (WinPE VM)


def stage_service(ctx: Ctx):
    cfg, bdir, meta = ctx.cfg, ctx.bdir, ctx.meta
    step("Servicing images inside the WinPE helper VM (DISM)")
    helper_iso = helper.ensure_helper(cfg.work_dir / "cache", ctx.listing["build"])
    native = helper.native_helper(cfg.work_dir / "cache")
    vm = bdir / "vm"
    vm.mkdir(exist_ok=True)
    work_img, scratch_img = vm / "work.img", vm / "scratch.img"

    upd = meta["updates"]
    script = jobscript.render(
        build=meta["build"], arch_prefix=ARCH[cfg.arch]["prefix"],
        editions=[e["edition"] for e in meta["editions"]], virtual=meta["virtual"],
        cleanup=cfg.cleanup, edge=meta["edge"], ssu=upd["ssu"], general=upd["general"],
        safeos=upd["safeos"], lcus=upd["lcu"],
    )
    (bdir / "run.cmd").write_text(script)

    log("creating VM disks")
    helper.create_disk(work_img, "160g", helper.WORK_LABEL, "WINISO.TAG")
    helper.create_disk(scratch_img, "240g", helper.SCRATCH_LABEL, "WINISO.SCRATCH")
    with helper.mounted(work_img, helper.WORK_LABEL) as mp:
        log(f"copying inputs to the work disk ({mp})")
        for d in ("job", "bin", "wim"):
            (mp / d).mkdir()
        shutil.copyfile(native, mp / "bin" / "winisohelper.exe")
        for w in ("install.wim", "winre.wim"):
            shutil.copyfile(bdir / "stage" / w, mp / "wim" / w)
        shutil.copytree(bdir / "pkg", mp / "pkg", copy_function=shutil.copyfile)
        shutil.move(mp / "pkg" / "dism", mp / "dism")
        (mp / "job" / "run.cmd").write_bytes(helper.crlf(script).encode("ascii"))
        _strip_appledouble(mp)

    helper.run_job(helper_iso, work_img, scratch_img, bdir / "vm" / "run", cpus=cfg.cpus,
                   mem_gb=cfg.mem_gb, screenshot_every=cfg.screenshots)

    svc = bdir / "svc"
    shutil.rmtree(svc, ignore_errors=True)
    with helper.mounted(work_img, helper.WORK_LABEL) as mp:
        shutil.copytree(mp / "out", svc, copy_function=shutil.copyfile) if (mp / "out").exists() else svc.mkdir()
        if (mp / "job" / "run.log").exists():
            shutil.copyfile(mp / "job" / "run.log", svc / "run.log")
        if not (svc / "SUCCESS").exists():
            reason = (svc / "FAILED").read_text(errors="replace").strip() if (svc / "FAILED").exists() else "no result"
            raise WinIsoError(f"servicing failed: {reason}\n  logs: {svc}")
        log("copying serviced images back")
        serviced = bdir / "serviced"
        serviced.mkdir(exist_ok=True)
        for w in ("install.wim", "winre.wim"):
            shutil.copyfile(mp / "wim" / w, serviced / w)
    if not cfg.keep_work:
        shutil.rmtree(vm)


def _strip_appledouble(root: Path):
    for p in root.rglob("._*"):
        p.unlink(missing_ok=True)


# ---------------------------------------------------------------------------------------------
# finalize (macOS): virtual edition metadata, Setup DU, winre, boot.wim


def stage_finalize(ctx: Ctx):
    cfg, bdir, meta = ctx.cfg, ctx.bdir, ctx.meta
    step("Finalizing install.wim, winre.wim and boot.wim")
    iso = bdir / "iso"
    svc = bdir / "svc"
    serviced = bdir / ("serviced" if cfg.updates else "stage")
    install = serviced / "install.wim"
    winre_src = serviced / "winre.wim"
    final = bdir / "final"
    shutil.rmtree(final, ignore_errors=True)
    final.mkdir()

    count = len(meta["editions"])
    ve_done = (svc / "virtual-editions.txt").read_text().split() if (svc / "virtual-editions.txt").exists() else []
    pro_name = next((e["name"] for e in meta["editions"] if e["edition"] == "Professional"), "Windows 11 Pro")
    prefix = pro_name.rsplit(" ", 1)[0]
    for ed in ve_done:
        count += 1
        title = f"{prefix} {jobscript.VIRTUAL_EDITIONS[ed][0]}"
        run(["wimlib-imagex", "info", install, str(count), title, title,
             "--image-property", f"FLAGS={ed}", "--image-property", f"DISPLAYNAME={title}",
             "--image-property", f"DISPLAYDESCRIPTION={title}"], capture=True, quiet=True)
    if not cfg.updates and meta.get("virtual"):
        warn("virtual editions need DISM (Set-Edition); skipped with --no-updates")
    meta["image_count"] = count

    if cfg.updates:
        log("optimizing install.wim")
        run(["wimlib-imagex", "optimize", install], capture=True, quiet=True)
        fix_creation_times(install)
        apply_setup_du(ctx, iso)
        refresh_boot_files(ctx, svc / "bootfiles", iso)

    log("splitting winre.wim / boot image")
    tempboot = final / "tempboot.wim"
    shutil.copyfile(winre_src, tempboot)
    winre = final / "winre.wim"
    if cfg.updates:
        run(["wimlib-imagex", "export", tempboot, "2", winre, "--compress=LZX", "--boot"], capture=True, quiet=True)
        run(["wimlib-imagex", "delete", tempboot, "2", "--soft"], capture=True, quiet=True)
    else:
        shutil.copyfile(winre_src, winre)
    for i in range(1, count + 1):
        helper.wim_update(install, i, [f"add '{winre}' '/Windows/System32/Recovery/winre.wim'"])

    build_boot_wim(ctx, tempboot, iso, final)
    log("moving install.wim into the ISO tree")
    shutil.move(install, iso / "sources" / "install.wim")
    tempboot.unlink(missing_ok=True)


def fix_creation_times(install: Path):
    xml_text = subprocess.run(["wimlib-imagex", "info", str(install), "--xml"], capture_output=True).stdout
    root = ET.fromstring(xml_text.decode("utf-16"))
    for image in root.findall("IMAGE"):
        idx = image.get("INDEX")
        lm = image.find("LASTMODIFICATIONTIME")
        if lm is None:
            continue
        run(["wimlib-imagex", "info", install, idx,
             "--image-property", f"CREATIONTIME/HIGHPART={lm.findtext('HIGHPART')}",
             "--image-property", f"CREATIONTIME/LOWPART={lm.findtext('LOWPART')}"], capture=True, quiet=True)


def _ci_child(directory: Path, name: str):
    if not directory.is_dir():
        return None
    low = name.lower()
    return next((p for p in directory.iterdir() if p.name.lower() == low), None)


def apply_setup_du(ctx: Ctx, iso: Path):
    """convert-UUP :addDU -- xcopy /CDRUY semantics: only refresh existing, older setup files."""
    dus = ctx.meta["updates"].get("setupdu", [])
    if not dus:
        return
    sources = iso / "sources"
    du = ctx.bdir / "tmp" / "du"
    shutil.rmtree(du, ignore_errors=True)
    du.mkdir(parents=True)
    for cab in dus:
        log(f"applying Setup dynamic update {Path(cab).name}")
        run(["cabextract", "-q", "-d", du, cab], capture=True, quiet=True)
    if ctx.meta["build"] >= 26100:
        for name in ("ServicingCommon.dll", "unbcl.dll"):
            src = ctx.bdir / "svc" / "setupdlls" / name
            if not _ci_child(du, name) and src.exists():
                shutil.copy2(src, du / name)

    def newer(src, dst):
        return dst is None or src.stat().st_mtime > dst.stat().st_mtime

    for f in du.iterdir():
        if f.is_file():
            dst = _ci_child(sources, f.name)
            if dst is not None and newer(f, dst):
                shutil.copy2(f, dst)
            elif dst is None and f.suffix.lower() == ".ini":
                shutil.copy2(f, sources / f.name)
            elif dst is not None and f.suffix.lower() == ".ini" and newer(f, dst):
                shutil.copy2(f, dst)
        elif f.is_dir() and "-" in f.name:
            dst_dir = _ci_child(sources, f.name)
            if dst_dir and any(p.suffix.lower() == ".mui" for p in dst_dir.iterdir()):
                for g in f.iterdir():
                    if g.is_file():
                        existing = _ci_child(dst_dir, g.name)
                        shutil.copy2(g, existing or dst_dir / g.name)
        elif f.is_dir() and f.name.lower() == "replacementmanifests":
            dst_dir = _ci_child(sources, f.name) or sources / "replacementmanifests"
            shutil.copytree(f, dst_dir, dirs_exist_ok=True, copy_function=shutil.copy2)
    shutil.rmtree(du)


def refresh_boot_files(ctx: Ctx, bootfiles: Path, iso: Path):
    """convert-UUP :nonewboot -- xcopy /D: take the serviced boot manager files when newer."""
    pairs = [("bootmgfw.efi", "efi/boot/bootmgfw.efi", True), ("bootmgfw.efi", f"efi/boot/{ARCH[ctx.cfg.arch]['bootefi']}", False),
             ("bootmgr.efi", "bootmgr.efi", False), ("boot.stl", "efi/microsoft/boot/boot.stl", False),
             ("boot.pnd.stl", "efi/microsoft/boot/boot.pnd.stl", False)]
    for src_name, dst_rel, only_existing in pairs:
        src = bootfiles / src_name
        dst = iso / dst_rel
        if not src.exists() or (only_existing and not dst.exists()):
            continue
        if not dst.exists() or src.stat().st_mtime > dst.stat().st_mtime:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            log(f"updated {dst_rel} from serviced image")


def build_boot_wim(ctx: Ctx, tempboot: Path, iso: Path, final: Path):
    """convert-UUP :BakISO/:BootPE/:BootST (ForceDism=0)."""
    meta = ctx.meta
    arch = ARCH[ctx.cfg.arch]["wim"]
    sources = iso / "sources"
    svc = ctx.bdir / "svc"
    boot = sources / "boot.wim"
    log("building boot.wim")
    shutil.copyfile(tempboot, boot)
    pe_name = f"Microsoft Windows PE ({arch})"
    run(["wimlib-imagex", "info", boot, "1", pe_name, pe_name, "--image-property", "FLAGS=9"], capture=True, quiet=True)
    helper.wim_update(boot, 1, ["delete --force '/Windows/System32/winpeshl.ini'"])
    cmds1 = []
    if (svc / "boot1-SOFTWARE").exists():
        cmds1.append(f"add '{svc / 'boot1-SOFTWARE'}' '/Windows/System32/config/SOFTWARE'")
    else:
        warn("no edited boot hive (updates disabled); boot.wim index 1 keeps the WinRE registry")
    for jpg in ("winpe.jpg", "winre.jpg"):
        (sources / jpg).unlink(missing_ok=True)
    run(["wimlib-imagex", "extract", boot, "1", "/Windows/System32/winpe.jpg", "/Windows/System32/winre.jpg",
         f"--dest-dir={sources}", "--no-acls", "--no-attributes", "--nullglob"], capture=True, quiet=True, check=False)
    bkimg = next((sources / n for n in ("background_cli.bmp", "background_svr.bmp", "background_cli.png",
                                        "background_svr.png", "winpe.jpg") if (sources / n).exists()), None)
    if bkimg and not (sources / "winre.jpg").exists():
        cmds1.append(f"add '{bkimg}' '/Windows/System32/winre.jpg'")
    if cmds1:
        helper.wim_update(boot, 1, cmds1)

    run(["wimlib-imagex", "extract", meta["metadata_esds"][0], "3", "/Windows/System32/xmllite.dll",
         f"--dest-dir={sources}", "--no-acls", "--no-attributes"], capture=True, quiet=True)
    cmds2 = ["delete --force '/Windows/System32/winpeshl.ini'",
             f"add '{iso / 'setup.exe'}' '/setup.exe'",
             f"add '{sources / 'inf' / 'setup.cfg'}' '/sources/inf/setup.cfg'"]
    if bkimg:
        cmds2 += [f"add '{bkimg}' '/sources/background.bmp'", f"add '{bkimg}' '/Windows/System32/setup.bmp'"]
    for jpg in ("winpe.jpg", "winre.jpg"):
        if bkimg and not (sources / jpg).exists():
            cmds2.append(f"add '{bkimg}' '/Windows/System32/{jpg}'")
    for name in BOOT_WIM_FILES:
        f = _ci_child(sources, name)
        if f and f.is_file():
            cmds2.append(f"add '{f}' '/sources/{name}'")
    lang_dir = _ci_child(sources, meta["lang"])
    for name in BOOT_MUI_FILES:
        f = _ci_child(lang_dir, name) if lang_dir else None
        if f and f.is_file():
            cmds2.append(f"add '{f}' '/sources/{meta['lang'].upper()}/{name}'")
    if (svc / "boot2-SOFTWARE").exists():
        cmds2.append(f"add '{svc / 'boot2-SOFTWARE'}' '/Windows/System32/config/SOFTWARE'")
    setup_name = f"Microsoft Windows Setup ({arch})"
    run(["wimlib-imagex", "export", tempboot, "1", boot, setup_name, setup_name, "--boot"], capture=True, quiet=True)
    helper.wim_update(boot, 2, cmds2)
    run(["wimlib-imagex", "info", boot, "2", "--image-property", "FLAGS=2"], capture=True, quiet=True)
    if bkimg:
        helper.wim_update(boot, 1, [f"add '{bkimg}' '/Windows/System32/winpe.jpg'"])
    run(["wimlib-imagex", "optimize", boot], capture=True, quiet=True)
    for n in ("xmllite.dll", "winpe.jpg", "winre.jpg"):
        (sources / n).unlink(missing_ok=True)


# ---------------------------------------------------------------------------------------------
# iso


def targeting_branch(path: Path):
    """Branch value of ...\\TargetingInfo\\Installed\\Client.OS.* from `reg query /s` output."""
    if not path.exists():
        return None
    key = None
    for line in path.read_bytes().decode("cp949", errors="replace").splitlines():
        if line.startswith("HKEY_"):
            key = line.strip()
            continue
        parts = line.split()
        if key and "\\Client.OS." in key and len(parts) >= 3 and parts[0] == "Branch":
            return parts[-1]
    return None


def iso_names(ctx: Ctx):
    meta, cfg = ctx.meta, ctx.cfg
    archl = ARCH[cfg.arch]["label"]
    lang = meta["lang"].upper()
    svc = ctx.bdir / "svc"
    version = f"{meta['build']}.{meta['spbuild']}"
    rev = svc / "coreos-revision.txt"
    if rev.exists():
        versions = []
        for line in rev.read_text(errors="replace").splitlines():
            m = re.search(r"_10\.0\.(\d+)\.(\d+)_", line)
            if m:
                versions.append((int(m.group(1)), int(m.group(2))))
        if versions:
            version = "%d.%d" % max(versions)
    branch = targeting_branch(svc / "targetinginfo.txt")
    lcus = meta.get("lcu") or []
    stamp = dt.datetime.fromtimestamp(max(l["mum_mtime"] for l in lcus)) if lcus else None
    branch = branch or "unknown"
    stamp = stamp or dt.datetime.now()
    label = f"{version}.{stamp:%y%m%d-%H%M}.{branch}_CLIENT".upper()
    if meta["image_count"] > 1:
        iso_name = f"{label}MULTI_{archl}FRE_{lang}"
    else:
        iso_name = f"{label}{meta['editions'][0]['edition'].upper()}_{archl}FRE_{lang}"
    dv = "DV9" if meta["build"] >= 22621 else "DV5"
    return f"{iso_name}.ISO", f"CCSA_{archl}FRE_{lang}_{dv}", stamp


def stage_iso(ctx: Ctx):
    cfg, bdir = ctx.cfg, ctx.bdir
    iso_tree = bdir / "iso"
    name, label, stamp = iso_names(ctx)
    step(f"Creating {name}")
    cfg.out_dir.mkdir(parents=True, exist_ok=True)
    target = cfg.out_dir / name
    tmp = target.with_suffix(".ISO.part")
    ts = stamp.timestamp()
    for p in [iso_tree, *iso_tree.rglob("*")]:
        os.utime(p, (ts, ts), follow_symlinks=False)
    run(["mkisofs", "-quiet", "-iso-level", "3", "-udf", "-D", "-N", "-relaxed-filenames", "-allow-lowercase",
         "-allow-multidot", "-hide", "*", "-hide-udf", "boot.catalog",
         "-b", "boot/etfsboot.com", "-no-emul-boot", "-boot-load-size", "8",
         "-eltorito-alt-boot", "-eltorito-platform", "efi",
         "-b", "efi/microsoft/boot/efisys.bin", "-no-emul-boot",
         "-V", label, "-o", tmp, iso_tree])
    tmp.rename(target)
    ctx.meta["iso_path"] = str(target)
    log(f"ISO ready: {target} ({human_size(target.stat().st_size)})", color="1;32")
    if not cfg.keep_work:
        for d in ("serviced", "final", "stage", "pkg", "refs", "iso"):
            shutil.rmtree(bdir / d, ignore_errors=True)
