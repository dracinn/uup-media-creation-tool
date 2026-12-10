# Third-party provenance

This repository currently carries reference implementations so the working research pipeline is preserved instead of existing only on one machine.

## `reference/winiso`

Copied from the public MIT-licensed `winiso` project by hulryung, with local experimental patches for ARM64 targets, offline/local UUP payload reuse, native PA30/PA31 expansion integration and WinPE helper fixes. The original MIT license is preserved in that directory.

Upstream: https://github.com/hulryung/winiso

## `reference/ms-delta`

Copied from the public MIT-licensed `ms-delta` project. It provides PA19/PA30/PA31/MS-PATCH delta reconstruction used to expand UUP PSF payload files outside Windows. The original license and validation material are preserved in that directory.

Upstream: https://github.com/CaddyGlow/ms-delta

## `reference/uup-direct`

Selected UUP dump API/direct-download PHP files. The root direct-download scripts are MIT-licensed by the UUP dump authors. The `api/` subtree carries its own Apache-2.0 license. Cached fileinfo data, generated pack data, payloads, logs and signed Microsoft delivery URLs are intentionally excluded.

Upstream project family: https://git.uupdump.net/uup-dump

## `scripts/`

Session-created orchestration and monitoring scripts. They are operational references, not a polished portable interface. They contain machine-layout assumptions and must be generalized before becoming supported user-facing commands.
