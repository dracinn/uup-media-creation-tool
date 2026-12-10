# Machine-readable contracts

These JSON Schemas define the production data contracts referenced by
`docs/REQUIREMENTS.md` and `docs/ARCHITECTURE.md`. They are draft 2020-12
schemas and are versioned by filename.

Rules for changing them:

1. Do not remove or narrow an existing required field in a versioned schema.
2. Additive compatible changes require a documented migration or
   compatibility test.
3. Breaking changes require a new schema version.
4. Examples under `examples/` are synthetic or sanitized; they must not
   contain signed URLs, access tokens, local absolute paths or Microsoft
   payload content.
5. Runtime paths may be absolute because users choose cache/output
   directories, but committed examples must use placeholders.

The production Rust implementation is expected to validate these contracts
with a JSON Schema implementation. Until that exists, `tools/check_repo.py`
performs basic JSON/schema hygiene and repository forbidden-content checks.
