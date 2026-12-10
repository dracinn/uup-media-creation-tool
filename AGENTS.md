# Agent instructions

This repository is documentation-first until the architecture is agreed. Read `docs/AI-HANDOFF.md`, `docs/REQUIREMENTS.md` and `docs/ARCHITECTURE.md` before implementation.

## Hard rules

- Do not commit Microsoft payloads, ISOs, WIM/ESD/CAB/MSU/PSF files, signing keys, access tokens, signed CDN URLs or local absolute paths.
- Do not copy proprietary scripts or binaries. Public open-source references may be studied and their licenses respected.
- Do not claim a produced ISO is valid without independent architecture/build/edition/boot-file inspection and a SHA-256.
- Do not use filename-only verification.
- Do not weaken hash, size, signature or stage-resume checks to make a build pass.
- Keep external network access explicit and logged. Cache metadata separately from payloads.
- Hardware installation is out of scope for this repository.

## Development discipline

- Prefer end-to-end tests with small synthetic fixtures over low-signal unit tests.
- Test resumability and corruption handling, not just happy-path downloads.
- Every implementation change must say which requirement it satisfies.
- Update the handoff documentation whenever architecture or state changes.

## Licensing

New original code in this repository is MIT-licensed unless a file states otherwise. Third-party components keep their own licenses and attribution.
