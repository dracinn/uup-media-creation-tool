# Requirements

This document is the normative product contract. Requirement IDs are stable;
new requirements must receive new IDs rather than reusing old ones.

## 1. Purpose and non-goals

**R-SCOPE-001** The tool must create bootable Windows installation media from
Microsoft/UUP source payloads, beginning with Windows 11 x64 and ARM64.

**R-SCOPE-002** The tool must support Windows 10 and Windows 11 where the
selected metadata and update payloads expose the necessary information, but
Windows 11 is the initial validation target.

**R-SCOPE-003** The production interface must be a CLI engine first. A desktop
UI may be added later only as a shell over the same engine.

**R-SCOPE-004** Hardware installation, device provisioning and OpenBoot
handoff are outside the media-creation engine.

**R-SCOPE-005** The tool must not redistribute Microsoft payloads, ISOs,
WIM/ESD/CAB/MSU/PSF files, signing keys, access tokens or signed CDN URLs.

## 2. Update selection and metadata

**R-SEL-001** The metadata layer must support explicit selection by UUP update
ID and website-like discovery by product/channel/version/build.

**R-SEL-002** It must expose architecture, build, revision where available,
language, edition and supported multi-edition combinations.

**R-SEL-003** It must preserve per-file name, size, hash, download URL,
expiration or refresh metadata and payload classification evidence.

**R-SEL-004** It must distinguish supported capabilities from unavailable or
unsupported capabilities, including update integration, virtual editions,
Store/Appx integration and architecture-specific limitations.

**R-SEL-005** Multi-edition metadata retrieval must preserve behavior
equivalent to the UUP website script flow where the single-edition API is
insufficient.

**R-SEL-006** Metadata responses used by tests must be sanitizable so signed
URLs, machine paths and user-specific data are not committed.

**R-SEL-007** Metadata must be cacheable separately from payloads and must be
refreshable when signed URLs expire.

## 3. Network and payload cache

**R-NET-001** All external network access must be explicit, logged and
disable-able through an offline or cached-input mode.

**R-NET-002** Signed query material and tokens must be redacted from normal
logs and must never be written to the repository.

**R-CACHE-001** Payload downloads must be resumable where the server supports
ranges and must use atomic temporary files.

**R-CACHE-002** A payload may enter preparation only after byte size and every
available required hash have been verified.

**R-CACHE-003** Corrupt, truncated or expired payloads must be detected,
quarantined or refetched safely; verification checks must not be weakened to
force a build to pass.

**R-CACHE-004** Cache entries must carry machine-readable provenance,
including update ID, source URL identity in redacted form, hashes, sizes,
retrieval time and verifier version.

**R-CACHE-005** The cache must live outside the repository and must be safe to
reuse across builds.

## 4. Payload classification and preparation

**R-PREP-001** The engine must classify base edition ESD/WIM files, language
or feature-on-demand CABs, SSU, LCU, SafeOS dynamic update, Setup dynamic
update, .NET/general updates, Edge payloads, virtual-edition inputs and
Store/Appx metadata.

**R-PREP-002** Unsupported payload forms must produce explicit unsupported
capability errors rather than silent omission.

**R-PREP-003** Preparation must use declared, versioned external tools and
record exact tool versions in provenance.

**R-PREP-004** PSF/CIX expansion must validate embedded hashes and reject
unsupported delta forms unless a proven implementation exists.

**R-PREP-005** Native PA19/PA30/PA31 expansion should use the in-repository
Rust `ms-delta` implementation when available, with any fallback governed by
an explicit contract.

**R-PREP-006** Preparation outputs must be deterministic enough to resume and
audit, with per-stage state and forensic logs.

## 5. Servicing

**R-SVC-001** Production servicing must use Microsoft-native DISM/CBS
semantics until a replacement is independently proven equivalent.

**R-SVC-002** Servicing must be hidden behind a backend interface. Initial
backend priority is the WinPE/QEMU helper on macOS ARM64, followed by full
Windows VM and native Windows backends.

**R-SVC-003** A backend must declare capabilities, limitations, host
requirements and validation status before use.

**R-SVC-004** Servicing order must preserve the reference behavior: Edge,
SSU, applicable general/.NET updates, expanded LCU, optional cleanup, virtual
editions where enabled, WinRE/SafeOS handling and boot-media preparation.

**R-SVC-005** WinPE servicing must explicitly size memory and pagefile commit
for large cumulative updates. The validated 26H1 ARM64 research run required
an 8 GiB WinPE pagefile with the tested inputs.

**R-SVC-006** Servicing logs must be preserved before retry, resume or
cleanup. Cleanup after failure must never be implicit.

**R-SVC-007** Backend progress must be machine-readable and include heartbeat
or stall evidence where practical.

**R-SVC-008** Unsupported optional integrations must be reported as skipped
or unsupported with reasons; required servicing failures must fail the build.

## 6. Finalization and ISO output

**R-FIN-001** Final media layout must preserve correct architecture-specific
boot files, boot catalog structures, boot WIM layout, install image layout,
WinRE placement and Setup dynamic update overlays.

**R-FIN-002** Virtual editions and component-store cleanup are optional
capabilities and must be explicitly represented in the build plan and report.

**R-FIN-003** ISO writing must be adapter-based and validate required boot
inputs before writing output.

**R-FIN-004** WIM, ESD and split-WIM output modes may be supported, but each
must be explicit and validated.

**R-FIN-005** Output paths must be user-selected or configured; no supported
interface may hardcode machine-specific absolute paths.

## 7. Independent verification

**R-VER-001** ISO creation alone must never be treated as success.

**R-VER-002** Verification must be read-only and independent of build-created
success claims or filename-only inspection.

**R-VER-003** Verification must inspect at minimum ISO size, SHA-256,
required architecture boot files, boot catalog/EFI payload evidence,
`install.wim` metadata, architecture, build/revision, edition indexes/names,
boot image structure and embedded WinRE evidence.

**R-VER-004** Verification should extract representative embedded binaries,
such as the kernel, when practical to confirm architecture and version from
content metadata.

**R-VER-005** Verification must compare the artifact against the original
selection/build plan and report skipped optional capabilities explicitly.

**R-VER-006** Verification must emit both machine-readable JSON and a
human-readable summary with strict error/warning separation.

**R-VER-007** Boot-smoke validation is required for release-quality claims
where practical. It must use a sacrificial VM configuration with no real disk
unless the user explicitly accepts an installation test.

## 8. State, resume and observability

**R-STATE-001** Every stage must write versioned machine-readable state
before and after mutation.

**R-STATE-002** Resume must validate inputs, schema versions and prior
artifacts rather than trusting a stage marker alone.

**R-STATE-003** Failures must retain enough forensic evidence to diagnose the
failure without rerunning the build.

**R-STATE-004** Progress events must be structured enough for both CLI and UI
consumers.

**R-STATE-005** Stage schemas must be versioned and compatibility-tested.

## 9. Security, provenance and repository hygiene

**R-OPS-001** Payloads, large binary artifacts and machine-local paths must
remain outside the repository.

**R-OPS-002** Operational research scripts may be kept only as clearly marked
references or generalized into configurable supported interfaces.

**R-OPS-003** The build must record tool versions, backend type/version,
schema versions and sanitizable input provenance.

**R-OPS-004** CI or local checks must detect forbidden payload types, signed
URL/token leakage and local absolute paths in tracked files.

**R-OPS-005** External open-source references may be studied with license
attribution, but proprietary scripts or binaries must not be copied.

## 10. Verification levels

**R-QUAL-001** A unit/synthetic-test pass is not media validation.

**R-QUAL-002** A single successful research artifact is validation evidence
for its exact tested configuration only, not proof of all architectures,
languages, editions, cleanup or virtual-edition modes.

**R-QUAL-003** Release-quality support claims require regression fixtures,
negative tests and at least one independently inspected end-to-end artifact
per supported backend family and architecture where practical.
