# UUP Media Creation Tool

A cross-platform Windows installation-media builder driven by Microsoft Unified Update Platform (UUP) metadata and payloads.

The goal is a reliable command-line tool first and an app second. It must let the user choose the same build, architecture, language, edition and conversion options exposed by the UUP website before downloading anything, then produce verified installation media without hiding failures behind a successful-looking ISO.

## Status

Repository scaffold plus research implementation. A first end-to-end ARM64 26H1 ISO has been produced and independently metadata-verified; see `docs/BUILD-28000.3779-HANDOFF.md`. The production Rust core is still incomplete, but initial schemas and a metadata-client vertical slice now exist. This is not yet a finished downloader or media builder.

The immediate reference target used during bring-up is:

```text
Windows 11, version 26H1
build 28000.3779
architecture arm64
language en-us
editions Home/Core and Pro/Professional
UUP update id 35a4876a-3fa8-4b99-8d7c-75d7e13ff8eb
```

That target is test input, not a hardcoded product limitation.

## Non-negotiable requirements

- Never commit Microsoft payload files, ISOs, WIM/ESD images, update cabinets, keys, signed URL secrets or machine-specific paths.
- Query available choices dynamically; do not show options unsupported by the selected update.
- Verify file sizes and hashes before servicing.
- Keep download, image preparation, servicing and ISO verification as separate resumable stages.
- Treat CBS/DISM servicing semantics as correctness-critical. wimlib alone is not a replacement for Microsoft servicing.
- Produce a verifiable artifact: final ISO path, SHA-256, architecture, build, edition indexes and required boot files.

Read `docs/AI-HANDOFF.md` before changing this repository. Useful verification commands are `python3 tools/check_repo.py` and, with a Rust toolchain available, `cargo test --workspace --locked`.

## Current research snapshot

The repository now includes the current working research logic under `reference/` and `scripts/`:

- patched ARM64/offline-capable `winiso` pipeline;
- native `ms-delta` PSF reconstruction implementation;
- selected UUP direct/API metadata scripts;
- macOS/Windows VM orchestration and monitoring scripts;
- a sanitized 26H1 manifest example with Microsoft delivery URLs removed.

These are reference implementations, not yet the polished portable tool. See `THIRD_PARTY.md` for provenance and licensing.
