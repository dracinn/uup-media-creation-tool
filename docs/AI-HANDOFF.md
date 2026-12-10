# AI handoff

This file is the no-context starting point for a fresh AI or human session.

## Why this repository exists

Windows on Apple Silicon bring-up needs reproducible Windows 11 ARM64 installation media. UUP dump and related scripts can download Microsoft update payloads, but the conversion/servicing pipeline is subtle. The purpose of this repository is to turn that knowledge into a maintainable media creation tool rather than a one-off collection of scripts.

## Established reverse-engineering facts

- wimlib can manipulate WIM/ESD images, but it cannot correctly perform cumulative-update integration by itself.
- Correct update integration requires Microsoft CBS/DISM semantics: WinSxS staging, component-store registry mutation, catalogs, hardlinks, ACLs, advanced installers, package applicability, cleanup, edition operations, SafeOS handling and Edge integration.
- `cbsexploder` is not a portable CBS implementation; it is a client around Microsoft servicing DLLs.
- PSF payload extraction is solvable outside Windows for the current target. The pure-Rust `ms-delta` implementation has successfully reconstructed the 16 PA31-labelled payloads in the target LCU from an empty source during research.
- The current 26H1 target LCU is an `MSWIM` container containing an SSU, an inner WIM and a PSF. Its CIX index has 101,195 entries: 101,179 RAW and 16 PA31-labelled blobs. No MumX entries were present in the examined target, so the expanded-loose-files servicing path applied.
- The most reliable near-term architecture is a hybrid: host-side download/preparation plus a temporary Windows/WinPE servicing environment running Microsoft-native DISM/CBS.
- WinPE normally has no pagefile. Large expanded LCUs can fail with `0x8007000e` / error 14 unless the servicing environment has enough memory commit. A scratch-disk pagefile is required in constrained helper VMs.

## Current experimental evidence outside this repository

Research artifacts live outside the repository and must not be copied wholesale into it. The useful outcomes are the facts and interface requirements, not the local paths.

A patched research copy of the open-source `winiso` pipeline demonstrated:

- local UUP payload verification and reuse;
- macOS/wimlib image preparation;
- native PA31 expansion through `ms-delta`;
- an ARM64 WinPE QEMU helper using the target build's own ARM64 DISM;
- successful SSU and .NET integration;
- an initial LCU failure caused by missing WinPE pagefile/memory commit, followed by a retry with an 8 GiB pagefile.

Do not claim that pipeline produces a final valid ISO until the artifact is independently verified.

## Immediate implementation order

1. Implement the UUP metadata client and selection model.
2. Implement a resumable payload downloader with size/hash verification.
3. Implement payload classification and local stage-state persistence.
4. Implement host-side WIM/ESD preparation using a clearly versioned backend.
5. Implement the servicing backend abstraction:
   - native Windows host backend;
   - Windows VM backend;
   - WinPE helper backend.
6. Implement ISO writer and verification.
7. Only then design the app UI around the already-working CLI engine.

## Safety boundary

This tool builds installation media. It does not install Windows, partition disks, alter boot policy or touch firmware. Those actions belong to the OpenBoot installer and require separate approval.
## Implementation plan

Read `IMPLEMENTATION-PLAN.md` before implementation. It is the current phased production plan and immediate work queue.
## Successful build evidence

Read `BUILD-28000.3779-HANDOFF.md` for the first successful end-to-end ARM64 26H1 build, exact failures/fixes, verification evidence and next implementation instructions.
