# Coding Agent Harness Malformed Settings Safety Design

Status: implemented

Date: 2026-07-11

## Problem

`ConfigLoader` calls `tomllib.loads` directly. Malformed `.coding-agent/settings.toml`
therefore raises `TOMLDecodeError` through the installed CLI and prints a
traceback, parser detail, and local paths. Existing tests validate typed setting
values only after successful TOML parsing and do not cover this bootstrap path.

## Decision

Keep parsing ownership in `config/loader.py`. Add typed `ConfigLoadError` with a
stable content-free `code`. Wrap TOML decode, text decode, and settings-file read
errors as:

```text
configuration_invalid
```

The exception does not retain raw file content or the parser message. CLI catches
it beside other bootstrap-domain errors and emits the existing JSON-only error
shape with exit code 2 and no provider id because provider selection could not
be parsed safely.

Do not catch arbitrary programming exceptions. Only expected settings read/
decode/parse failures are normalized.

## Tests

- ConfigLoader raises `ConfigLoadError(code="configuration_invalid")` for
  malformed TOML.
- `config-check` and `run` return exact safe JSON, exit 2, and no traceback.
- secret-like malformed source and parser details do not appear in output.
- valid settings behavior remains unchanged.

No new module is needed; this is the existing Config adapter boundary.
