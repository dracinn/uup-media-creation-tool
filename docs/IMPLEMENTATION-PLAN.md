# Implementation plan

This is the approved preparation plan for turning the research pipeline into the production UUP Media Creation Tool. A fresh implementation session should read this file together with `AI-HANDOFF.md`, `REQUIREMENTS.md` and `ARCHITECTURE.md`.

## North-star architecture

```text
selection metadata
  -> payload manifest
  -> verified payload cache
  -> image preparation
  -> servicing backend
  -> finalize media tree
  -> write ISO
  -> independent verification report
```

Non-negotiables:

- CLI engine first; UI is only a shell.
- Microsoft-native CBS/DISM for servicing until a replacement is proven equivalent.
- Machine-readable, resumable state at every stage.
- Independent verification before calling any ISO valid.
- Payloads, signed URLs, keys, ISOs, WIMs, ESDs, CABs, MSUs and PSFs never enter the repository.
- External network access is explicit and logged.
- OpenBoot installation/handoff is separate from media creation.

## Decision gate 0 — implementation strategy

Recommended strategy: **schema-first incremental Rust core**, with Python `winiso` preserved as the executable oracle/reference and temporary backend.

Alternatives:

1. Productize Python first — fastest short-term path but creates migration debt.
2. Immediate full Rust rewrite — clean long-term architecture but high risk while ARM64 servicing is still being validated.
3. Incremental Rust migration — recommended. Use the existing Rust `ms-delta` crate where possible; use Tauri/React later for the UI.

## Phase 0 — finish current validation evidence

Before production implementation, establish whether the current ARM64 WinPE servicing path is real.

1. Continue monitoring the active 26H1 build.
2. If it fails, preserve `svc/logs`, `run.log`, `run.cmd`, `state.json`, QEMU logs and VM images before retrying or cleaning anything; classify the failure.
3. If the already-running process reaches the expected finalize `NameError`, confirm whether `service` was marked complete, then rerun with the fixed copy and preserve both failure and resume evidence.
4. If an ISO is produced, do not initially call it valid. Independently verify:
   - size and SHA-256;
   - ISO readability and contents;
   - `efi/boot/bootaa64.efi` for ARM64;
   - `sources/install.wim` metadata;
   - architecture, build, edition indexes and names;
   - WinRE/boot images and servicing evidence as far as practical.
5. Optionally boot the ISO in QEMU only as a smoke test, without installing or partitioning.
6. Update handoff/reverse-engineering notes with the exact outcome.

Exit condition: evidence-backed go/no-go for the ARM64 WinPE servicing path.

## Phase 1 — architecture and contract baseline

1. Assign stable requirement IDs in `docs/REQUIREMENTS.md`:
   - `R-SEL`, `R-NET`, `R-CACHE`, `R-PREP`, `R-SVC`, `R-ISO`, `R-VER`, `R-OPS`.
2. Add implementation decisions as architecture decision records.
3. Define versioned schemas:
   - `update-selection.v1.json`
   - `payload-manifest.v1.json`
   - `build-plan.v1.json`
   - `stage-state.v1.json`
   - `service-plan.v1.json`
   - `verification-report.v1.json`
   - `build-event.v1.jsonl`
4. Define cache/work-directory contracts:
   - payload cache outside repo;
   - metadata cache separate from payloads;
   - immutable stage artifacts;
   - forensic retention rules;
   - no machine-specific absolute paths.
5. Normalize or quarantine machine-specific `scripts/`.
6. Add CI checks for schema validation, forbidden payload types, signed-URL/token leakage, local absolute paths, formatting and linting.

Exit condition: implementation changes can be traced to stable requirements.

## Phase 2 — core engine skeleton

Recommended Rust workspace:

```text
crates/
  uup-core/       shared types, schemas, errors, events
  uup-metadata/   UUP metadata clients
  uup-cache/      payload cache/download engine
  uup-engine/     pipeline orchestration
  uup-verify/     independent artifact verification
  uup-cli/        user-facing CLI
schemas/
  versioned JSON schemas and examples
fixtures/
  tiny synthetic or sanitized test inputs
reference/
  oracle/reference implementations
apps/
  desktop UI later
```

Initial CLI commands:

```text
doctor search info plan download prepare service finalize verify build resume cache clean
```

`clean` must be carefully gated and never implicit after failure. The engine must emit human output and stable JSON events for a future UI.

## Phase 3 — metadata client and selection model

Implement the UUP metadata layer behind a trait/interface.

Required operations:

- list/search updates;
- update information;
- language list;
- edition list;
- per-update file metadata;
- signed URL retrieval and refresh;
- capability discovery.

Selection model must represent architecture, product/channel/version/build, exact revision, update ID, language, editions and valid combinations, update integration availability, Store/Appx availability, output/compression choices, file count, total size, hashes and expiration.

Tests: sanitized fixtures, malformed responses, unsupported combinations, expired URL refresh, explicit update-ID selection, and opt-in live-network tests.

Exit condition: reproduce the website's meaningful selection chain for the 26H1 ARM64 target and at least one additional target without hardcoding either.

## Phase 4 — verified payload cache and downloader

Implement downloading as a separate resumable stage.

Requirements:

- atomic `.part` downloads;
- size verification;
- SHA-1 and SHA-256 where available;
- HTTP range resume when supported;
- retry/backoff;
- corruption detection and re-fetch;
- refresh of expired signed URLs;
- no partial or unverified payload may enter preparation;
- explicit network logging with signed query material redacted.

Use native Rust `reqwest`/`tokio` as the portable baseline; optional `aria2c` acceleration may be an adapter.

Tests: local fixture server, interrupted/resumed downloads, truncation, hash mismatch, no-range server, expired URL refresh and cache reuse.

## Phase 5 — payload classification and preparation

Classify payloads into base edition ESDs, language/FOD cabs, SSU, LCU MSU/WIM/PSF, SafeOS dynamic update, Setup dynamic update, .NET/general updates, Edge, Store/Appx metadata and unknown/unsupported inputs.

Tasks:

- use clearly versioned `wimlib-imagex` as the initial WIM backend;
- integrate `ms-delta` for PSF expansion;
- validate CIX hashes;
- reject unsupported PSF/delta forms explicitly;
- produce deterministic work directories and machine-readable preparation reports;
- treat unsupported update forms as explicit unsupported capabilities, not silent skips.

Tests: tiny synthetic WIM/CAB/PSF fixtures, classification matrix, corrupted CIX/hash cases, sanitized 26H1 manifest and comparison against the Python reference pipeline.

## Phase 6 — servicing backend abstraction

Define backend operations before adding implementations:

- declare capabilities and limitations;
- validate host requirements;
- prepare inputs;
- execute a servicing plan;
- stream progress events;
- preserve logs;
- return structured success/failure;
- support forensic inspection before cleanup.

Backend priority:

1. WinPE helper/QEMU backend — first priority because it is the current proof path; needs explicit memory/pagefile sizing, heartbeat/stall detection and progress disk.
2. Full Windows VM backend — reliable fallback.
3. Native Windows host backend — for Windows users with native DISM.
4. Experimental native reimplementation — only behind tests proving CBS-equivalent behavior; not a near-term production path.

Progress reporting should preferably use the DISM API `DismProgressCallback(Current, Total, UserData)` where possible. If `dism.exe` remains the execution mechanism, parse redirected carriage-return progress and always provide heartbeat/elapsed/log-activity information.

Tests: capability validation, no-op synthetic plan, failure injection, log preservation, retry behavior, memory/pagefile policy and gated full 26H1 ARM64 validation.

## Phase 7 — finalization and ISO writing

Port/generalize finalization:

- virtual edition creation and metadata;
- Setup dynamic update overlay;
- serviced WinRE insertion;
- boot.wim construction;
- boot-file refresh;
- architecture-specific boot paths;
- deterministic timestamps where appropriate;
- WIM/ESD/SWM output choices;
- skip-ISO mode.

ISO writing should be behind an adapter: `mkisofs`/cdrtools initially on macOS/Linux, suitable native writer on Windows, with explicit validation of resulting boot entries. No ISO may be written if required inputs are missing or unverified.

## Phase 8 — independent verifier

Verification is a first-class read-only component and must not trust build-generated claims.

It must independently inspect:

- final ISO exists/readable;
- size and SHA-256;
- required boot files including `efi/boot/bootaa64.efi` for ARM64;
- `sources/install.wim` presence and parseability;
- architecture, build/version/revision and edition indexes/names from image metadata;
- WinRE presence inside install images;
- boot image structure;
- servicing evidence where technically inspectable;
- tool versions and backend used;
- comparison against the original selection/build plan.

Outputs: machine-readable JSON report and human-readable summary with strict failure/warning distinctions.

Mandatory negative tests: truncated ISO, wrong architecture, missing boot file, wrong edition metadata, corrupt WIM and mismatched hash.

## Phase 9 — CLI productization

Harden the CLI after vertical slices work:

- consistent machine-readable output;
- stable error codes;
- structured logs;
- resumable build IDs;
- explicit network/offline mode;
- cache inspection/pruning;
- backend selection;
- dry-run planning;
- clear unsupported-option explanations;
- documented host memory/disk requirements, especially Apple Silicon WinPE servicing.

## Phase 10 — UI

Only after the CLI engine is reliable:

- Tauri 2 shell;
- React/TypeScript frontend;
- typed JSON commands/events;
- screens based on `docs/assets/uup-tool-ui-mockup.png`: Home, media configuration, build progress and verified results;
- expandable logs per stage;
- resume/failure recovery UI;
- advanced servicing backend options;
- optional OpenBoot handoff as a separate explicit action.

The UI must invoke the same engine as the CLI and must not implement media logic itself.

## Phase 11 — release hardening

Before any release claim:

- schema compatibility tests;
- corrupted-download/resume tests;
- synthetic end-to-end tests;
- gated live-network tests;
- full ARM64 validation report;
- cross-platform dependency matrix;
- license/provenance review;
- secret/token scanning;
- deterministic cache/workdir behavior;
- documented recovery procedures;
- release packaging.

## Immediate work queue

1. Finish monitoring the current build.
2. Handle the expected finalize failure/resume correctly if it occurs.
3. Independently verify any produced ISO before making validity claims.
4. Confirm the implementation strategy: incremental Rust core versus Python-first.
5. Turn requirements into stable IDs.
6. Clean up or quarantine machine-specific scripts.
7. Build the schema/contract foundation.
8. Implement the metadata client as the first production vertical slice.
9. Implement the verified cache/downloader.
10. Build the independent verifier early because it is the correctness anchor.

## Current validation note

The active research build had reached Professional LCU servicing when this plan was recorded. Home/Core had completed LCU, commit and unmount. A finalize-stage `ctx` parameter bug in the Python reference was found and fixed in both the repository reference copy and the running research copy, but the already-running Python process may still carry the old in-memory code. If it fails in finalize, resume with the fixed code rather than treating that as a servicing failure.
