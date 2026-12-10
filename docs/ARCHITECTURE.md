# Architecture

## Decision ADR-001: incremental Rust production core

The production implementation will be an incremental Rust core and CLI rather
than an immediate rewrite of every behavior or a long-term Python product.
The existing Python `reference/winiso` pipeline remains the executable
oracle/research implementation while vertical slices are ported into Rust.
The existing Rust `reference/ms-delta` implementation is the preferred native
PA19/PA30/PA31 delta engine where it satisfies the format contract.

A Tauri/React UI may be added only after the CLI engine is reliable. The UI
must call the same engine and must not implement media logic itself.

This decision preserves the working reverse-engineered servicing knowledge
without making the experimental Python orchestration the production contract.
A big-bang rewrite is rejected because the ARM64 servicing path has only one
configuration validated so far.

## Pipeline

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

No partial artifact may skip ahead. Every arrow is represented by explicit,
versioned machine-readable state.

## Components

### CLI/core engine

Owns build plans, stage orchestration, resume decisions, structured events,
error codes and provenance. It is the production interface used by both human
CLI users and a future UI.

### Metadata client

Implements UUP update discovery, explicit update-ID lookup, language/edition
selection, file metadata retrieval, signed URL refresh and capability
discovery. Endpoint behavior is isolated behind a trait/interface so recorded
sanitized fixtures can be used in tests.

### Verified cache/downloader

Provides resumable atomic downloads, size/hash verification, corruption
handling, expired URL refresh and cache provenance. Payloads remain outside
the repository.

### Preparation engine

Classifies payloads, converts/constructs servicing inputs, expands PSF/CIX
payloads and produces deterministic work artifacts and reports. External tool
versions are recorded.

### Servicing backends

A backend interface declares capabilities and limitations, validates host
requirements, executes a servicing plan, streams progress and returns
structured logs/results. The initial production backend is the WinPE/QEMU
helper because it exercises Microsoft-native DISM/CBS semantics. Full Windows
VM and native Windows backends are later implementations.

### Finalizer and ISO writer

Constructs boot/install media layout, handles virtual editions and optional
cleanup only when requested, refreshes architecture-specific boot files,
inserts serviced WinRE content and writes the selected output format.

### Independent verifier

A read-only component inspects the final artifact and compares it against the
original build plan. It does not trust stage success flags or filenames.
Verification is a first-class production stage, not a post-hoc convenience.

## Validation evidence informing the design

A research artifact for Windows 11 26H1 build `28000.3779`, ARM64, en-US,
Home+Pro, no virtual editions and no cleanup was produced outside the
repository. Independent verification found:

- ISO SHA-256 `019acea27e705d8c075b6ef32680dbc9a370f07a38a3b8f2c2bd2c8ab18270f7`;
- two ARM64 `10.0.28000.3779` install indexes (Home and Pro);
- ARM64 boot WIM indexes for Windows PE and Windows Setup;
- embedded ARM64 WinRE evidence;
- native Aarch64 `bootaa64.efi` and `ntoskrnl.exe` evidence;
- a successful QEMU boot-smoke path reaching the initial Windows 11 Setup
  language-selection screen after manual firmware invocation.

This validates only that exact configuration and research backend. It does
not validate x64, other languages, virtual editions, cleanup, all firmware
automatic boot behavior or production-quality error handling.

The first servicing attempt in that research run failed while applying the
expanded LCU and progressed only after the WinPE servicing environment gained
an 8 GiB pagefile. Memory/pagefile sizing is therefore a hard design input,
not a performance tweak.

## Data contracts

Normative schemas live under `schemas/`. The initial schema families are:

- update selection;
- payload manifest/cache entry;
- build plan;
- stage state;
- servicing plan/result;
- verification report;
- structured build events.

Schemas are versioned and changes must preserve compatibility or increment
the version.

## Security boundaries

- The repository contains source, schemas, tests and sanitized fixtures only.
- Payloads and outputs live in user-selected external directories.
- Network access is explicit and logged with credentials redacted.
- The verifier is read-only.
- VM tests use sacrificial disks or no disks unless the user explicitly
  accepts a disposable installation target.

## Reference implementations

- `reference/winiso`: Python research/oracle pipeline.
- `reference/ms-delta`: Rust delta implementation.
- `reference/uup-direct`: UUP API and direct-download reference material.
- `scripts/`: operational research notes/scripts, not a supported production
  interface unless generalized and made configurable.
