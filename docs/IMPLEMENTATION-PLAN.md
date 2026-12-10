# Implementation plan

This plan turns the documentation-first scaffold into a production tool while
preserving the evidence from the ARM64 research build. Work should generally
proceed in this order, but small vertical slices may be pulled forward when
they reduce risk.

## Phase 0: validation baseline (completed for one configuration)

Status: complete for the exact tested artifact only.

Evidence established outside the repository:

- Windows 11 26H1 build `28000.3779`, ARM64, en-US, Home+Pro;
- virtual editions disabled and component cleanup disabled;
- servicing completed through Microsoft-native DISM/CBS in the WinPE/QEMU
  research backend after adding an 8 GiB WinPE pagefile;
- ISO SHA-256 `019acea27e705d8c075b6ef32680dbc9a370f07a38a3b8f2c2bd2c8ab18270f7`;
- independent static verification passed;
- QEMU boot smoke reached the initial Windows 11 Setup screen after manually
  invoking the ARM64 boot loader from the UEFI shell.

Caveat: the initial QEMU invocation fell through to the UEFI shell even
though the ISO has a UEFI El Torito entry and `efisys.bin` contains
`EFI/BOOT/BOOTAA64.EFI`. Automatic firmware boot selection therefore remains
a compatibility caveat, not a proven artifact defect.

Follow-up engineering work:

1. Reconcile the private research patches, especially the finalize/boot-file
   fix, into the production design rather than blindly copying the research
   implementation.
2. Preserve the research evidence bundle outside the repository.
3. Treat the artifact as validation only for the exact tested configuration.

## Phase 1: contracts and repository hygiene

Deliverables:

- stable requirement IDs in `docs/REQUIREMENTS.md` (done);
- explicit architecture decision ADR-001 (done);
- versioned JSON schemas under `schemas/`;
- schema examples and validation tests;
- generalized or clearly quarantined operational scripts;
- repository checks for forbidden binary payloads, signed URLs/tokens and
  local absolute paths.

Exit condition: every subsequent implementation change can cite requirement
IDs and validate its inputs/outputs against schemas.

## Phase 2: Rust core skeleton

Create a Rust workspace shaped approximately as:

```text
crates/
  uup-core/       shared types, schema-facing models, errors, events
  uup-metadata/   UUP metadata client and fixtures
  uup-cache/      verified cache/download engine
  uup-engine/     pipeline orchestration and stage state
  uup-verify/     independent artifact verifier
  uup-cli/        production CLI
```

Initial commands:

- `doctor`
- `search`
- `info`
- `plan`
- `download`
- `prepare`
- `service`
- `finalize`
- `verify`
- `build`
- `resume`
- `cache`

The CLI should expose human output plus structured JSON events.

## Phase 3: metadata vertical slice

Implement first because it is low-risk and establishes the selection contract.

Requirements covered: R-SEL-001 through R-SEL-007, R-NET-001, R-NET-002,
R-STATE-004, R-OPS-003.

Scope:

1. explicit update-ID lookup;
2. website-like discovery chain;
3. language and edition listing;
4. file metadata retrieval, including multi-edition behavior;
5. signed URL expiration/refresh representation;
6. capability detection and explicit unsupported cases;
7. sanitized recorded fixtures.

Tests:

- recorded sanitized responses;
- malformed response handling;
- unsupported language/edition combinations;
- expired metadata refresh;
- explicit update-ID path;
- optional opt-in live-network test excluded from normal CI.

Exit condition: the CLI can emit a schema-valid build plan for the validated
26H1 ARM64 target and at least one additional target without hardcoding
either.

## Phase 4: verified cache/downloader

Requirements covered: R-CACHE-001 through R-CACHE-005, R-NET-001,
R-NET-002, R-STATE-001.

Scope:

- atomic `.part` downloads;
- range resume;
- retry/backoff;
- size/hash verification;
- corruption quarantine/refetch;
- expired signed URL refresh;
- portable Rust baseline with optional aria2 acceleration later.

Tests must include interrupted downloads, truncation, hash mismatch, servers
without range support and cache reuse.

## Phase 5: preparation engine

Requirements covered: R-PREP-001 through R-PREP-006.

Scope:

- payload classification;
- WIM/ESD conversion and manipulation through explicit tool adapters;
- integration of native `ms-delta` PSF expansion;
- CIX/hash validation;
- deterministic work artifacts and preparation reports;
- explicit unsupported-input failures.

Tests use tiny synthetic fixtures plus the sanitized validated-manifest shape.

## Phase 6: servicing backend interface and WinPE backend

Requirements covered: R-SVC-001 through R-SVC-008, R-STATE-001 through
R-STATE-004.

Scope:

1. define backend trait/interface and machine-readable servicing plan/result;
2. implement WinPE/QEMU helper backend;
3. encode memory/pagefile sizing policy;
4. preserve logs before retry or cleanup;
5. implement heartbeat/stall detection;
6. add structured progress events.

Full Windows VM and native Windows backends follow after the interface is
stable. Any non-Microsoft servicing reimplementation is experimental only
until independently proven equivalent.

## Phase 7: finalization, ISO writing and independent verifier

Requirements covered: R-FIN-001 through R-FIN-005 and R-VER-001 through
R-VER-007.

Implement these together enough that every build is checked immediately.

Verifier checks:

- ISO readability, size and SHA-256;
- El Torito/boot catalog evidence;
- architecture-specific boot files and EFI payload contents;
- `install.wim` parseability, architecture, build/revision and indexes;
- boot WIM structure;
- embedded WinRE evidence;
- representative embedded binary metadata where practical;
- comparison to the original plan and explicit skipped capabilities;
- tool/backend provenance.

Negative tests are mandatory: wrong architecture, missing boot file, corrupt
WIM, wrong edition metadata, truncated ISO and hash mismatch.

Boot-smoke automation should capture screenshots/logs and use no disk unless
an explicit disposable installation test is requested.

## Phase 8: CLI hardening

Requirements covered: R-SCOPE-003, R-STATE-001 through R-STATE-005,
R-OPS-001 through R-OPS-004.

Scope:

- stable errors and exit codes;
- consistent JSON output;
- cache inspection/pruning;
- backend selection;
- dry-run plans;
- offline mode;
- resumable build identifiers;
- documented host requirements and disk/memory expectations.

## Phase 9: UI

Only after the CLI engine is trustworthy, implement a Tauri/React shell over
the same typed commands/events. Screens follow the existing mockup: Home,
media configuration, progress/logs and verified results. The UI must not
duplicate media logic.

## Phase 10: release hardening

Before release claims:

- schema compatibility tests;
- corruption/resume regression suite;
- synthetic end-to-end tests;
- opt-in live-network tests;
- architecture/backend validation matrix;
- license/provenance review;
- token/signed-url scanning;
- documented recovery procedures;
- packaging and dependency inventory.

## Immediate queue

1. Finish schema foundation.
2. Normalize/quarantine machine-specific scripts.
3. Create the Rust workspace and schema-facing models.
4. Implement the metadata client vertical slice with sanitized fixtures.
5. Implement the verified cache/downloader.
6. Port independent verification early, because it is the correctness anchor.
