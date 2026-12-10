# Requirements

## Selection and discovery

The CLI/UI must expose the same meaningful choices as the UUP website before download:

1. architecture (`amd64`, `arm64`, and any other architecture exposed by the source);
2. product/channel/version/build listing;
3. exact build number and revision where available;
4. update ID/UUID;
5. language;
6. available editions and supported multi-edition combinations;
7. update integration availability;
8. Store Apps/Appx metadata availability;
9. download-only versus download-and-convert;
10. output format and compression choices supported by that update;
11. file count, total size, hashes and URL expiration.

The user must be able to select by explicit update ID or navigate the same discovery chain as the website. Do not hardcode one Windows version.

## UUP API surface

The implementation should isolate these endpoint families behind a metadata client:

- update/build listing;
- update information;
- language listing;
- edition listing;
- per-file download metadata and signed Microsoft CDN URLs;
- metadata refresh when URLs expire.

The exact endpoint names and transport are implementation details; the required behavior is stable discovery, refresh and validation.

## Converter options to preserve

The eventual UI may use friendly names, but it must preserve the semantics of the established converter options where applicable:

- integrate updates;
- component-store cleanup;
- reset base;
- .NET 3.5 enablement;
- virtual edition creation and source-edition handling;
- WIM/ESD/SWM output selection;
- skip ISO creation;
- skip or service WinRE;
- integrate LCU into WinRE;
- expand combined MSU/PSF payloads;
- refresh boot files;
- force/select DISM backend;
- skip Edge integration;
- driver integration;
- Store Apps level and custom app list;
- automatic non-interactive operation.

Unsupported options must be hidden or disabled with an explanation rather than silently ignored.

## Verification contract

A build is complete only when verification records:

- final ISO path and size;
- SHA-256;
- architecture taken from image metadata, not filenames;
- build/version taken from image metadata;
- edition indexes and names;
- presence of required boot files, including `efi/boot/bootaa64.efi` for ARM64 media;
- servicing status of Home/Core, Pro/Professional, WinRE and boot images as applicable;
- tool versions and backend used.

## Failure handling

- Downloaded files must be verified before use.
- Interrupted downloads must resume when the server and metadata permit it.
- Stage state must distinguish fetch, prepare, service, finalize and verify.
- A failed service stage must preserve logs before any retry or cleanup.
- Temporary VM images and mounted disks must not be deleted before forensic log capture.
