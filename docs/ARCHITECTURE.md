# Architecture

## High-level pipeline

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

Each stage must be resumable and must write machine-readable state.

## Proposed components

### Metadata client

Talks to the UUP-compatible metadata service, normalizes update/build/language/edition/file information and refreshes expiring signed URLs.

### Payload cache

Stores downloaded payloads outside the repository. The cache records file name, size, hash, update ID, architecture, language and retrieval time. Payloads are content-verified before use.

### Image preparation engine

Extracts and combines edition metadata/payloads, builds initial `install.wim`, prepares WinRE/boot media inputs and classifies updates into SSU, LCU, SafeOS, SetupDU, .NET/general, Edge and virtual-edition inputs.

### Servicing backend

A backend interface with multiple implementations:

1. native Windows host;
2. full Windows VM;
3. temporary WinPE helper VM;
4. future experimental native reimplementation only if it can prove CBS-equivalent behavior.

The backend must use Microsoft-native CBS/DISM unless and until a replacement passes semantic equivalence tests. For the WinPE backend, memory commit must be explicit; large expanded LCUs can fail without a pagefile even when disk space is sufficient.

### Media writer and verifier

Creates the final ISO and then verifies it independently. Verification is read-only and must not trust the build system's own claims.

## Platform strategy

macOS on Apple Silicon is the initial orchestration host. Windows servicing is isolated in a temporary VM/helper environment so the host does not need a full interactive Windows installation merely to integrate updates. Linux and Windows hosts can be added behind the same backend interfaces.

## Security and legal boundary

The repository contains original code and documentation only. Microsoft payloads are downloaded directly from Microsoft URLs at runtime and are never redistributed by this repository. Local reverse-engineered knowledge may be documented; proprietary binaries and scripts must not be copied.
