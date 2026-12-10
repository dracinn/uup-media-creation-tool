"""Generates job\\run.cmd, the servicing script the WinPE helper VM executes.

It mirrors the DISM portion of abbodi1406's uup-converter-wimlib (convert-UUP.cmd v126,
AddUpdates=1 Cleanup=1 ResetBase=0 StartVirtual=1) for a Windows 11 UUP set:
per edition Edge -> SSU -> other updates -> LCU -> StartComponentCleanup -> commit, virtual editions
chained from the serviced Pro image, and WinRE serviced into a SafeOS image and an LCU image.
"""

VIRTUAL_EDITIONS = {
    # EditionID: (display suffix, /Channel) -- order is the converter's creation order
    "Enterprise": ("Enterprise", "Volume"),
    "IoTEnterprise": ("IoT Enterprise", None),
    "Education": ("Education", "Retail"),
    "ProfessionalEducation": ("Pro Education", "Retail"),
    "ProfessionalWorkstation": ("Pro for Workstations", "Retail"),
}

# 0x800f081e, 0x800706be, 0x800706ba, 0x6be, 0x6ba (convert-UUP :chkEC)
LCU_TOLERATED = "-2146498530 -2147023170 -2147023174 1726 1722"

TEMPLATE = r"""@echo off
setlocal EnableExtensions EnableDelayedExpansion
set W=%1
set OUT=%W%\out
set HLP=%W%\bin\winisohelper.exe
set DISM=%W%\dism\dism.exe
set BUILD={build}
set ARCHP={arch_prefix}
set CLEANUP={cleanup}
set EDGE={edge}
set TOLERATE=
mkdir %OUT% 2>nul

call :progress "preparing NTFS scratch volume"
set S=
for %%L in (C D E F G H I J K L M N O P Q R T U V Y Z) do if exist %%L:\WINISO.SCRATCH set S=%%L:
if not defined S (
  echo scratch volume not found> %OUT%\FAILED
  exit /b 1
)
format %S% /FS:NTFS /Q /V:WINISOSCR /Y > nul
rem WinPE normally has no pagefile. Large expanded LCUs can otherwise fail CBS
rem with ERROR_OUTOFMEMORY even when enough scratch disk is available.
wpeutil CreatePageFile /path=%S%\pagefile.sys /size=8192 > nul 2>&1
set M=%S%\mount
set T=%S%\scratch
set LOGS=%S%\logs
mkdir %M% %T% %LOGS% %S%\lcu %S%\hive
set D2=%DISM% /English /ScratchDir:%T%

{lcu_expand}
{install_calls}
call :winre || goto :fail
call :boot_hives || goto :fail

call :progress "copying logs"
call :copy_logs
echo ok> %OUT%\SUCCESS
exit /b 0

:fail
call :copy_logs
if not exist %OUT%\FAILED echo failed> %OUT%\FAILED
call :progress "FAILED - see logs"
exit /b 1

:copy_logs
mkdir %OUT%\logs 2>nul
copy /y %LOGS%\*.log %OUT%\logs\ > nul 2>&1
copy /y X:\Windows\Logs\DISM\dism.log %OUT%\logs\dism-winpe.log > nul 2>&1
exit /b 0

:progress
echo.
echo ==== [%time%] %~1
%HLP% progress "%~1" > nul
exit /b 0

:run
echo [%time%] %*
%*
set RC=!errorlevel!
if "!RC!"=="0" exit /b 0
if "!RC!"=="3010" exit /b 0
for %%c in (%TOLERATE%) do if "!RC!"=="%%c" (
  echo tolerated rc=!RC!
  exit /b 0
)
echo FAILED rc=!RC!: %*
echo rc=!RC! %*> %OUT%\FAILED
exit /b 1

:sbsconfig
rem SupersededActions DisableResetbase DisableComponentBackups (9 = leave alone)
reg load HKLM\uiSOFTWARE %M%\Windows\System32\config\SOFTWARE > nul
set SBS=HKLM\uiSOFTWARE\Microsoft\Windows\CurrentVersion\SideBySide
if not "%1"=="9" if %BUILD% GEQ 26052 %HLP% reg-delete-value "%SBS%" DecompressOverride
if not "%1"=="9" %HLP% reg-set-dword "%SBS%\Configuration" SupersededActions %1
if not "%2"=="9" %HLP% reg-set-dword "%SBS%\Configuration" DisableResetbase %2
if not "%3"=="9" %HLP% reg-set-dword "%SBS%\Configuration" DisableComponentBackups %3
reg unload HKLM\uiSOFTWARE > nul
exit /b 0

:cleanmanual
set MW=%M%\Windows
if exist %MW%\WinSxS\ManifestCache\*.bin (
  takeown /f %MW%\WinSxS\ManifestCache\*.bin /A > nul 2>&1
  icacls %MW%\WinSxS\ManifestCache\*.bin /grant *S-1-5-32-544:F > nul 2>&1
  del /f /q %MW%\WinSxS\ManifestCache\*.bin > nul 2>&1
)
if exist %MW%\WinSxS\Temp\PendingDeletes\* (
  takeown /f %MW%\WinSxS\Temp\PendingDeletes\* /A > nul 2>&1
  icacls %MW%\WinSxS\Temp\PendingDeletes\* /grant *S-1-5-32-544:F > nul 2>&1
  del /f /q %MW%\WinSxS\Temp\PendingDeletes\* > nul 2>&1
)
if exist %MW%\WinSxS\Temp\TransformerRollbackData\* (
  takeown /f %MW%\WinSxS\Temp\TransformerRollbackData\* /R /A > nul 2>&1
  icacls %MW%\WinSxS\Temp\TransformerRollbackData\* /grant *S-1-5-32-544:F /T > nul 2>&1
  del /s /f /q %MW%\WinSxS\Temp\TransformerRollbackData\* > nul 2>&1
)
if exist %MW%\inf\*.log del /f /q %MW%\inf\*.log > nul 2>&1
for /f "tokens=* delims=" %%d in ('dir /b /ad %MW%\CbsTemp\ 2^>nul') do rmdir /s /q "%MW%\CbsTemp\%%d\" > nul 2>&1
del /s /f /q %MW%\CbsTemp\* > nul 2>&1
if not exist %MW%\EnterpriseG*.xml (
  for /f "tokens=* delims=" %%d in ('dir /b /ad %MW%\Temp\ 2^>nul') do rmdir /s /q "%MW%\Temp\%%d\" > nul 2>&1
  del /s /f /q %MW%\Temp\* > nul 2>&1
)
if exist %MW%\WinSxS\pending.xml exit /b 0
for /f "tokens=* delims=" %%d in ('dir /b /ad %MW%\WinSxS\Temp\InFlight\ 2^>nul') do (
  takeown /f "%MW%\WinSxS\Temp\InFlight\%%d" /A > nul 2>&1
  icacls "%MW%\WinSxS\Temp\InFlight\%%d" /grant:r "*S-1-5-32-544:(OI)(CI)(F)" > nul 2>&1
  rmdir /s /q "%MW%\WinSxS\Temp\InFlight\%%d\" > nul 2>&1
)
if exist %MW%\WinSxS\Temp\PendingRenames\* (
  takeown /f %MW%\WinSxS\Temp\PendingRenames\* /A > nul 2>&1
  icacls %MW%\WinSxS\Temp\PendingRenames\* /grant *S-1-5-32-544:F > nul 2>&1
  del /f /q %MW%\WinSxS\Temp\PendingRenames\* > nul 2>&1
)
exit /b 0

:install_index
set IDX=%1
set ED=%2
call :progress "[%ED%] mounting install.wim index %IDX%"
call :run %D2% /Mount-Wim /WimFile:%W%\wim\install.wim /Index:%IDX% /MountDir:%M% || exit /b 1
if "%EDGE%"=="1" (
  call :progress "[%ED%] adding Microsoft Edge"
  %D2% /Image:%M% /LogPath:%LOGS%\DismEdgeWim.log /Add-Edge /SupportPath:%W%\pkg\edge
  echo Add-Edge rc=!errorlevel!
)
{install_packages}
if "%CLEANUP%"=="1" if not exist %M%\Windows\WinSxS\pending.xml (
  call :progress "[%ED%] component store cleanup"
  call :sbsconfig 3 1 9
  call :run %D2% /Image:%M% /LogPath:%LOGS%\DismCleanup.log /Cleanup-Image /StartComponentCleanup || exit /b 1
)
call :cleanmanual
if "%IDX%"=="1" call :collect_info
call :progress "[%ED%] committing image (slow)"
call :run %D2% /Commit-Wim /MountDir:%M% || exit /b 1
{virtual_call}
call :progress "[%ED%] unmounting"
call :run %D2% /Unmount-Wim /MountDir:%M% /Discard || exit /b 1
exit /b 0

:collect_info
mkdir %OUT%\bootfiles %OUT%\setupdlls 2>nul
for %%f in (bootmgfw.efi bootmgr.efi boot.stl boot.pnd.stl) do if exist %M%\Windows\Boot\EFI\%%f copy /y %M%\Windows\Boot\EFI\%%f %OUT%\bootfiles\ > nul
dir /b %M%\Windows\WinSxS\Manifests\%ARCHP%_microsoft-windows-coreos-revision*.manifest > %OUT%\coreos-revision.txt 2>nul
reg load HKLM\uiSOFTWARE %M%\Windows\System32\config\SOFTWARE > nul
reg query "HKLM\uiSOFTWARE\Microsoft\Windows NT\CurrentVersion\Update\TargetingInfo\Installed" /s > %OUT%\targetinginfo.txt 2>nul
reg query "HKLM\uiSOFTWARE\Microsoft\Windows NT\CurrentVersion" /v UBR >> %OUT%\targetinginfo.txt 2>nul
reg unload HKLM\uiSOFTWARE > nul
for %%f in (UpdateAgent.dll Facilitator.dll ServicingCommon.dll) do if exist %M%\Windows\System32\%%f copy /y %M%\Windows\System32\%%f %OUT%\setupdlls\ > nul
if exist %M%\Windows\System32\migwiz\unbcl.dll copy /y %M%\Windows\System32\migwiz\unbcl.dll %OUT%\setupdlls\ > nul
exit /b 0

:virtual_editions
{virtual_steps}
exit /b 0

:ve
call :progress "[virtual] creating %1"
%D2% /Image:%M% /LogPath:%LOGS%\DismVirtualEditions.log /Set-Edition:%1 %2
if not "!errorlevel!"=="0" (
  echo could not set %1
  exit /b 0
)
call :run %D2% /Commit-Image /MountDir:%M% /Append || exit /b 1
echo %1>> %OUT%\virtual-editions.txt
exit /b 0

:winre
call :progress "[WinRE] mounting winre.wim"
call :run %D2% /Mount-Wim /WimFile:%W%\wim\winre.wim /Index:1 /MountDir:%M% || exit /b 1
call :sbsconfig 9 9 1
{winre_ssu}
{winre_safeos}
set TOLERATE={lcu_tolerated}
{winre_lcu}
set TOLERATE=
call :progress "[WinRE] component store cleanup"
call :sbsconfig 3 9 1
call :run %D2% /Image:%M% /LogPath:%LOGS%\DismCleanup_pe.log /Cleanup-Image /StartComponentCleanup || exit /b 1
call :cleanmanual
copy /y %M%\Windows\System32\config\SOFTWARE %S%\hive\boot-SOFTWARE > nul
call :progress "[WinRE] committing"
call :run %D2% /Commit-Wim /MountDir:%M% || exit /b 1
call :run %D2% /Unmount-Wim /MountDir:%M% /Discard || exit /b 1
exit /b 0

:boot_hives
call :progress "editing boot.wim registry hives"
copy /y %S%\hive\boot-SOFTWARE %S%\hive\boot1-SOFTWARE > nul
copy /y %S%\hive\boot-SOFTWARE %S%\hive\boot2-SOFTWARE > nul
set NT=HKLM\WINISOBOOT\Microsoft\Windows NT\CurrentVersion
reg load HKLM\WINISOBOOT %S%\hive\boot1-SOFTWARE > nul || exit /b 1
reg add "%NT%" /v SystemRoot /t REG_SZ /d "X:\$windows.~bt\Windows" /f > nul || exit /b 1
reg add "%NT%\WinPE" /v InstRoot /t REG_SZ /d "X:\$windows.~bt\\" /f > nul || exit /b 1
reg add "%NT%\WinPE" /v CustomBackground /t REG_EXPAND_SZ /d "%%SystemRoot%%\System32\winre.jpg" /f > nul || exit /b 1
reg delete "%NT%\WinPE" /v CustomShell /f > nul 2>&1
reg query "%NT%\WinPE" >> %OUT%\boot-hives.txt
reg unload HKLM\WINISOBOOT > nul
reg load HKLM\WINISOBOOT %S%\hive\boot2-SOFTWARE > nul || exit /b 1
reg add "%NT%\WinPE" /v CustomBackground /t REG_EXPAND_SZ /d "%%SystemRoot%%\System32\setup.bmp" /f > nul || exit /b 1
reg delete "%NT%\WinPE" /v CustomShell /f > nul 2>&1
reg query "%NT%\WinPE" >> %OUT%\boot-hives.txt
reg unload HKLM\WINISOBOOT > nul
copy /y %S%\hive\boot1-SOFTWARE %OUT%\ > nul
copy /y %S%\hive\boot2-SOFTWARE %OUT%\ > nul
exit /b 0
"""


def _display_name(path):
    parts = path.split("\\")
    return parts[-2] if parts[-1].lower() == "update.mum" else parts[-1]


def _pkg_loop(var_list, log, label, ed_var, mount_target):
    lines = []
    for path in var_list:
        lines.append(f'call :progress "[%{ed_var}%] {label} {_display_name(path)}"')
        lines.append(
            f"call :run %D2% /Image:{mount_target} /LogPath:%LOGS%\\{log} /Add-Package "
            f"/PackagePath:{path} || exit /b 1"
        )
    return lines


def render(*, build, arch_prefix, editions, virtual, cleanup, edge, ssu, general, safeos, lcus):
    """Render run.cmd.

    editions: EditionIDs in install.wim index order.
    ssu/general/safeos: package paths relative to the work volume (e.g. pkg\\ssu\\SSU-x.cab).
    lcus: LCU names; each has pkg\\lcu\\<name>.wim (+ optional -deltas.bin/.tsv).
    """
    W = "%W%"
    ssu_paths = [f"{W}\\{p}" for p in ssu]
    general_paths = [f"{W}\\{p}" for p in general]
    safeos_paths = [f"{W}\\{p}" for p in safeos]
    lcu_paths = [f"%S%\\lcu\\{n}\\update.mum" for n in lcus]

    lcu_expand = []
    for n in lcus:
        lcu_expand += [
            f'call :progress "expanding cumulative update {n}"',
            f"mkdir %S%\\lcu\\{n}",
            f"call :run %DISM% /English /Apply-Image /ImageFile:{W}\\pkg\\lcu\\{n}.wim /Index:1 "
            f"/ApplyDir:%S%\\lcu\\{n} || goto :fail",
            f"if exist {W}\\pkg\\lcu\\{n}-deltas.tsv call :run %HLP% psf-delta "
            f"{W}\\pkg\\lcu\\{n}-deltas.bin {W}\\pkg\\lcu\\{n}-deltas.tsv %S%\\lcu\\{n} || goto :fail",
        ]

    install_calls = [
        f"call :install_index {i} {ed} || goto :fail" for i, ed in enumerate(editions, start=1)
    ]

    install_packages = []
    install_packages += _pkg_loop(ssu_paths, "DismSSU.log", "servicing stack", "ED", "%M%")
    if general_paths:
        install_packages.append('call :progress "[%ED%] updates (.NET etc.)"')
        args = " ".join(f"/PackagePath:{p}" for p in general_paths)
        install_packages.append(
            f"call :run %D2% /Image:%M% /LogPath:%LOGS%\\DismUpdt.log /Add-Package {args} || exit /b 1"
        )
    if lcu_paths:
        install_packages.append(f"set TOLERATE={LCU_TOLERATED}")
        install_packages += _pkg_loop(lcu_paths, "DismLCU.log", "cumulative update (slow)", "ED", "%M%")
        install_packages.append("set TOLERATE=")

    virtual_steps = []
    for ed_id, (_, channel) in VIRTUAL_EDITIONS.items():
        if ed_id in virtual:
            virtual_steps.append(f"call :ve {ed_id} {'/Channel:' + channel if channel else ''} || exit /b 1")
    virtual_call = (
        'if /i "%ED%"=="Professional" call :virtual_editions || exit /b 1' if virtual_steps else ""
    )

    winre_ssu = "\n".join(
        f"call :progress \"[WinRE] servicing stack\"\n"
        f"call :run %D2% /Image:%M% /LogPath:%LOGS%\\DismSSU.log /Add-Package /PackagePath:{p} || exit /b 1"
        for p in ssu_paths
    )
    if safeos_paths:
        winre_safeos = "\n".join(
            ["call :run %D2% /Commit-Wim /MountDir:%M% || exit /b 1"]
            + [
                f"call :progress \"[WinRE] SafeOS dynamic update\"\n"
                f"call :run %D2% /Image:%M% /LogPath:%LOGS%\\DismWinPE.log /Add-Package /PackagePath:{p} || exit /b 1"
                for p in safeos_paths
            ]
            + [
                "call :run %D2% /Image:%M% /Cleanup-Image /StartComponentCleanup /ResetBase || exit /b 1",
                'call :progress "[WinRE] saving SafeOS image"',
                "call :run %D2% /Commit-Image /MountDir:%M% /Append || exit /b 1",
                "call :run %D2% /Unmount-Wim /MountDir:%M% /Discard || exit /b 1",
                "call :run %D2% /Mount-Wim /WimFile:%W%\\wim\\winre.wim /Index:1 /MountDir:%M% || exit /b 1",
            ]
        )
    else:
        winre_safeos = "call :run %D2% /Commit-Image /MountDir:%M% /Append || exit /b 1"
    winre_lcu = "\n".join(
        f"call :progress \"[WinRE] cumulative update (for boot.wim)\"\n"
        f"call :run %D2% /Image:%M% /LogPath:%LOGS%\\DismLCU_winpe.log /Add-Package /PackagePath:{p} || exit /b 1"
        for p in lcu_paths
    )

    text = TEMPLATE
    for key, value in {
        "build": str(build),
        "arch_prefix": arch_prefix,
        "cleanup": "1" if cleanup else "0",
        "edge": "1" if edge else "0",
        "lcu_expand": "\n".join(lcu_expand),
        "install_calls": "\n".join(install_calls),
        "install_packages": "\n".join(install_packages),
        "virtual_call": virtual_call,
        "virtual_steps": "\n".join(virtual_steps),
        "winre_ssu": winre_ssu,
        "winre_safeos": winre_safeos,
        "winre_lcu": winre_lcu,
        "lcu_tolerated": LCU_TOLERATED,
    }.items():
        text = text.replace("{" + key + "}", value)
    return text
