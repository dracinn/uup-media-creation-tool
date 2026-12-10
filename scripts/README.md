# Operational research scripts

These scripts are preserved as operational references from the ARM64 research
builds. They are not the supported production interface and may be removed
once equivalent behavior exists in the CLI engine.

They require caller-provided external paths through environment variables,
principally `UUP_WORK_ROOT`, so Microsoft payloads, VM artifacts, keys and
outputs remain outside the repository. Review a script before running it;
several scripts control SSH-accessed disposable virtual machines.

Useful overrides include:

- `UUP_HOST_DIR`, `UUP_OUTPUT_DIR`, `UUP_VM_WORK_DIR`;
- `UUP_VM_SSH_KEY`, `UUP_VM_SSH_PORT`, `UUP_VM_SSH_TARGET`;
- `UUP_MONITOR_DIR`, `UUP_BUILD_DIR`, `UUP_BUILD_LOG`;
- `UUP_EXPECTED_COUNT`, `UUP_EXPECTED_BYTES` for the research payload shape.
