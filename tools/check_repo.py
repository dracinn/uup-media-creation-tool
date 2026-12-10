#!/usr/bin/env python3
"""Dependency-light repository hygiene and contract-example checker.

This is a development gate, not the production schema validator. It validates
the small JSON Schema subset used by the schemas in this repository and scans
tracked text files for forbidden machine-local or payload artifacts.
"""
from __future__ import annotations
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "schemas"
FORBIDDEN_EXTS = {".iso", ".wim", ".esd", ".cab", ".msu", ".psf"}
SKIP_DIRS = {".git", "target", "__pycache__"}

class ValidationError(Exception):
    pass

def type_ok(value, typ):
    if typ == "object": return isinstance(value, dict)
    if typ == "array": return isinstance(value, list)
    if typ == "string": return isinstance(value, str)
    if typ == "integer": return isinstance(value, int) and not isinstance(value, bool)
    if typ == "number": return isinstance(value, (int, float)) and not isinstance(value, bool)
    if typ == "boolean": return isinstance(value, bool)
    return True

def validate(value, schema, path="$", errors=None):
    if errors is None: errors = []
    typ = schema.get("type")
    if typ and not type_ok(value, typ):
        errors.append(f"{path}: expected {typ}, got {type(value).__name__}")
        return errors
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: expected const {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: value {value!r} not in enum")
    if isinstance(value, str) and "pattern" in schema and not re.fullmatch(schema["pattern"], value):
        errors.append(f"{path}: string does not match {schema['pattern']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: below minimum {schema['minimum']}")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path}: fewer than {schema['minItems']} items")
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for i, item in enumerate(value): validate(item, item_schema, f"{path}[{i}]", errors)
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value: errors.append(f"{path}: missing required property {key!r}")
        props = schema.get("properties", {})
        for key, subschema in props.items():
            if key in value and isinstance(subschema, dict):
                validate(value[key], subschema, f"{path}.{key}", errors)
        additional = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in props: continue
            if additional is False:
                errors.append(f"{path}: additional property {key!r}")
            elif isinstance(additional, dict):
                validate(item, additional, f"{path}.{key}", errors)
    return errors

def load_json(path):
    try:
        return json.loads(path.read_text()), None
    except Exception as exc:
        return None, str(exc)

def schema_examples(schema_path):
    stem = schema_path.name[:-len(".schema.json")]
    family = stem.split(".v")[0]
    return sorted((SCHEMAS / "examples").glob(f"{family}*.example.json"))

def check_contracts():
    errors = []
    schema_files = sorted(SCHEMAS.glob("*.schema.json"))
    if not schema_files: errors.append("no schema files found")
    for schema_path in schema_files:
        schema, err = load_json(schema_path)
        if err:
            errors.append(f"{schema_path.relative_to(ROOT)}: invalid JSON: {err}"); continue
        for key in ("$schema", "$id", "title", "type", "required", "properties"):
            if key not in schema: errors.append(f"{schema_path.name}: missing schema key {key}")
        examples = schema_examples(schema_path)
        if not examples:
            errors.append(f"{schema_path.name}: no example found"); continue
        for example in examples:
            value, err = load_json(example)
            if err:
                errors.append(f"{example.relative_to(ROOT)}: invalid JSON: {err}"); continue
            for problem in validate(value, schema):
                errors.append(f"{example.relative_to(ROOT)}: {problem}")
    return errors

def tracked_files():
    files = []
    for path in ROOT.rglob("*"):
        rel = path.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if path.is_file():
            files.append(path)
    return files

def check_hygiene():
    errors = []
    for path in tracked_files():
        rel = path.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in rel.parts): continue
        if path.suffix.lower() in FORBIDDEN_EXTS:
            errors.append(f"{rel}: forbidden payload artifact type")
            continue
        if not path.is_file() or path.stat().st_size > 10_000_000: continue
        try: text = path.read_text(errors="strict")
        except (UnicodeDecodeError, UnicodeError): continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if ("/" + "Volumes" + "/") in line or re.search("/" + "Users" + r"/[^/\s]+", line):
                errors.append(f"{rel}:{lineno}: machine-local absolute path")
            if re.search(r"[?&](sig|se|sp|sv|token)=", line, re.I):
                errors.append(f"{rel}:{lineno}: possible signed URL or token material")
    return errors

def main():
    errors = check_contracts() + check_hygiene()
    if errors:
        print("repository checks failed")
        for error in errors: print(f"  {error}")
        return 1
    print("repository checks passed")
    return 0

if __name__ == "__main__":
    sys.exit(main())
