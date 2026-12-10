# AI handoff notes

Read this file first when resuming work.

## Current repository state

This is still a documentation-first scaffold, but the first ARM64 research
artifact has now been produced and independently inspected outside the
repository. The production implementation has not yet been written.

Start with these files:

1. `docs/REQUIREMENTS.md` for stable requirement IDs.
2. `docs/ARCHITECTURE.md` for ADR-001 and component boundaries.
3. `docs/IMPLEMENTATION-PLAN.md` for the milestone sequence.
4. `schemas/` for machine-readable contracts once present.
5. `reference/winiso` and `reference/ms-delta` for implementation evidence.

## Validated research artifact

A research build created Windows 11 26H1 build `28000.3779` media for ARM64,
en-US, Home+Pro, with virtual editions and component cleanup disabled.

Independent inspection outside the repository established:

- ISO SHA-256 `019acea27e705d8c075b6ef32680dbc9a370f07a38a3b8f2c2bd2c8ab18270f7`;
- install image indexes for Windows 11 Home and Pro, both ARM64 and
  `10.0.28000.3779`;
- boot image indexes for ARM64 Windows PE and Windows Setup;
- embedded ARM64 WinRE evidence;
- native Aarch64 `bootaa64.efi` and kernel evidence;
- successful QEMU boot smoke to the initial Windows 11 Setup language screen
  after manual boot-loader invocation from the UEFI shell.

This is not blanket validation. It does not validate x64, other languages,
virtual editions, cleanup, production error handling or automatic firmware
boot selection on every implementation. The first servicing attempt failed at
the expanded LCU until the WinPE environment was given an 8 GiB pagefile.

All large artifacts, payload caches, verification reports and evidence bundles
remain outside the repository. Do not commit them.

## Key architectural decision

ADR-001 selects an incremental Rust core and CLI. Python `reference/winiso`
is the executable oracle/research implementation, not the production product.
`reference/ms-delta` should be reused where it satisfies the delta contract.
A UI is deferred until the CLI engine is reliable.

## Immediate next work

1. Continue the metadata vertical slice: schema-conformance tests, richer
   capability modeling, expiration/refresh behavior and sanitized fixtures.
2. Implement the verified cache/downloader next.
3. Port the independent verifier early; it is the correctness anchor.
4. Then implement preparation state/classification and the servicing backend
   interface.

Completed since the validation artifact:

- schemas and schema examples now exist under `schemas/`;
- machine-specific operational scripts were parameterized and quarantined as
  research references;
- the private and repository `winiso` research copies were diffed and are
  currently identical after the finalize fix;
- a Rust workspace now exists with `uup-core`, `uup-metadata` and `uup-cli`;
- the metadata client can search updates, inspect languages/editions and emit
  redacted schema-shaped selection/payload manifests;
- a redacted live smoke of the validated target produced 69 files totaling
  9,260,873,057 bytes, matching the research payload shape, with no signed
  URLs persisted.

## Hard rules reminders

- Never commit Microsoft payloads, ISOs, WIM/ESD/CAB/MSU/PSF files, signed
  URLs, tokens, keys or machine-local absolute paths.
- Never claim an ISO is valid merely because it was created.
- Verification must inspect content metadata independently.
- Preserve servicing logs before retry or cleanup.
- Keep network access explicit and logged.
- Hardware installation/OpenBoot handoff remains outside the media-creation
  engine.
