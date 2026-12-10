# Roadmap

## Milestone 0 — specification

- Capture website-parity requirements.
- Capture servicing semantics and known failure modes.
- Define artifact verification contract.

## Milestone 1 — metadata and download engine

- Query update/build/language/edition choices.
- Produce a verified local manifest.
- Resume interrupted downloads.
- Refresh expired signed URLs.

## Milestone 2 — media pipeline engine

- Classify payloads.
- Prepare base media images.
- Preserve service-stage logs and state.
- Produce deterministic work directories.

## Milestone 3 — servicing backends

- Native Windows backend.
- WinPE helper backend.
- Full Windows VM fallback backend.
- Memory/pagefile sizing policy.

## Milestone 4 — verified ISO output

- ISO writer.
- Independent image/architecture/edition verification.
- SHA-256 manifest and build report.

## Milestone 5 — app

A native UI can expose the same selection and conversion choices as the website, but it must be a shell around the tested CLI engine rather than a separate implementation.
