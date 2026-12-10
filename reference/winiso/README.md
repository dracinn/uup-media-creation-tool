# winiso

Build up-to-date Windows 11 installation ISOs **on a Mac**, straight from Microsoft's servers via
[UUP dump](https://uupdump.net), with the monthly cumulative update, Setup/SafeOS dynamic updates and
virtual editions integrated — the same result you would get from running the Windows version of the UUP dump
converter, without needing a Windows PC.

[한국어 설명은 아래에 있습니다.](#한국어)

```
$ ./winiso build --build 28000.2956 --lang ko-kr
==> Windows 11, version 26H1 (28000.2956) [amd64] dfc70cae-...
==> Downloading UUP set (ko-kr, core;professional)
==> Preparing images on macOS (wimlib)
==> Servicing images inside the WinPE helper VM (DISM)
[vm 04:12] [Core] cumulative update (slow) Windows11.0-KB5129194-x64
...
==> Creating 28000.2956.260913-0643.BR_RELEASE_SVC_IM_CLIENTMULTI_X64FRE_KO-KR.ISO
```

## Why

UUP dump's macOS/Linux script can only produce the *base* build: integrating updates requires DISM, which only
runs on Windows. winiso closes that gap by running DISM inside a tiny, headless Windows PE virtual machine that it
builds from the same UUP files and boots with QEMU (Apple Hypervisor.framework acceleration). No Windows license,
installation or ISO download is needed.

## How it works

| Stage | Where | What |
|---|---|---|
| `fetch` | macOS | Resolves the build on uupdump.net and downloads the UUP set from Microsoft's CDN with aria2 (resumable, SHA-1 verified). |
| `prepare` | macOS | wimlib assembles the ISO tree, `install.wim` (one image per edition) and `winre.wim`; classifies update packages; expands the LCU's PSF container (RAW parts on macOS). |
| `service` | WinPE VM | An arm64 WinPE built from the target build's own WinRE boots in QEMU/HVF and runs the target's **x64 DISM under x64 emulation**: Edge, SSU, .NET CU, LCU, component cleanup, virtual editions via `Set-Edition`, WinRE (SafeOS DU) — following the order of the Windows converter (`uup-converter-wimlib` v126). |
| `finalize` | macOS | Setup dynamic update overlay, boot files, `winre.wim` in every image, `boot.wim` (WinPE + Setup). |
| `iso` | macOS | Names the ISO like the Windows converter (`<build>.<LCU date>.<branch>_CLIENTMULTI_X64FRE_<LANG>.ISO`) and writes a BIOS+UEFI bootable UDF image. |

Data moves between macOS and the VM on exFAT raw disk images; progress is reported back on a 1 MB "progress disk".
A small native helper (`src/winiso/native/winisohelper.c`) handles what WinPE lacks: applying the few PA30 delta
files of the LCU with `ApplyDeltaB`, writing TrustedInstaller-owned registry values, and publishing progress.

## Requirements

- Apple Silicon Mac (HVF is used for the arm64 helper VM)
- [Homebrew](https://brew.sh) and Python 3.9+
- ~80 GB free disk space during a build (images are sparse and removed afterwards)

```sh
brew install aria2 wimlib cabextract sevenzip cdrtools qemu
# optional: rebuild the native helper from source instead of using the bundled binary
brew install zig
./winiso doctor
```

## Usage

```sh
# list builds
./winiso search 26H1

# newest Windows 11 26H1 release, Korean, Home + Pro + 5 virtual editions
./winiso build --build 28000.2956 --lang ko-kr

# English, only Pro-derived editions you want
./winiso build --build 28000.2956 --lang en-us --virtual Enterprise,Education

# base build only (no DISM, no VM)
./winiso build --build 28000.2956 --lang ko-kr --no-updates
```

Options: `--lang en-us` (default), `--editions core,professional`, `--virtual ...`/`--no-virtual`, `--no-cleanup`, `--cpus`, `--mem`,
`--out DIR`, `--work DIR`, `--keep-work`, `--from-stage fetch|prepare|service|finalize|iso` (resume/redo),
`--screenshots SEC` (save helper VM screenshots for debugging).

A full build of 28000.2956 (Home, Pro + 5 virtual editions) takes about 1–1.5 hours on an M-series Mac after
the ~8 GB download.

Resulting image layout (default options):

| Index | Edition |
|---|---|
| 1 | Windows 11 Home |
| 2 | Windows 11 Pro |
| 3 | Windows 11 Enterprise |
| 4 | Windows 11 IoT Enterprise |
| 5 | Windows 11 Education |
| 6 | Windows 11 Pro Education |
| 7 | Windows 11 Pro for Workstations |

## Scope and limitations

- Tested end to end with Windows 11 26H1 build 28000.2956 (ko-KR): the resulting ISO boots (UEFI) into Windows
  Setup and carries all seven editions at 28000.2956 with Edge, the .NET CU and the SafeOS-updated WinRE.
- Target architecture: **x64** (amd64). The helper VM itself is arm64.
- UUP sets whose LCU ships as `.msu` with a WIM + PSF payload (Windows 11 24H2 and later). Cab-format LCUs and
  RCU packages are rejected rather than handled incorrectly.
- .NET 3.5 is not enabled — the Windows converter also disables it for builds ≥ 27965.
- Store apps are not provisioned (UUP dump's aria2 sets for these builds don't include them).
- The ISO is not bit-identical to one made with `cdimage.exe` on Windows (different UDF writer), but has the same
  contents, boot entries and names.

## Credits

- [UUP dump](https://uupdump.net) for the API and download sets.
- abbodi1406's `uup-converter-wimlib`, whose conversion logic winiso follows. None of its code is included.
- [wimlib](https://wimlib.net), [QEMU](https://www.qemu.org), [aria2](https://aria2.github.io), cabextract, cdrtools.

Windows is a trademark of Microsoft. This project is not affiliated with Microsoft; all Windows files are
downloaded from Microsoft at build time and nothing from Windows is redistributed here.

## License

MIT

---

## 한국어

**winiso**는 Mac에서 최신 Windows 11 설치 ISO를 만드는 도구입니다. [UUP dump](https://uupdump.net)를 통해
Microsoft 서버에서 원본 파일을 받고, 누적 업데이트(LCU), Setup/SafeOS 동적 업데이트, 가상 에디션까지
통합합니다. Windows용 UUP dump 변환기로 만든 "UUP 누적 업데이트 통합판"과 같은 구성을 Windows PC 없이 만들 수 있습니다.

- UUP dump의 macOS 스크립트는 업데이트 통합(DISM)을 지원하지 않습니다.
- winiso는 대상 빌드의 WinRE로 초소형 WinPE를 만들어 QEMU(HVF 가속)에서 헤드리스로 부팅하고, 그 안에서 x64 DISM을
  에뮬레이션으로 실행해 업데이트를 통합합니다. Windows 라이선스나 설치가 필요 없습니다.

### 사용법

```sh
brew install aria2 wimlib cabextract sevenzip cdrtools qemu
./winiso doctor
./winiso build --build 28000.2956 --lang ko-kr
```

결과 ISO는 `out/` 에 생성되며, 이름은 Windows 변환기와 같은 형식입니다
(예: `28000.2956.260913-0643.BR_RELEASE_SVC_IM_CLIENTMULTI_X64FRE_KO-KR.ISO`).
Apple Silicon Mac, 빌드 중 여유 공간 약 80GB가 필요하며, 다운로드 후 빌드에 1~1.5시간 정도 걸립니다.
