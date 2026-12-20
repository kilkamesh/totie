# Configuration

Totie reads `totie.toml` from the current directory. Run it at the
repository root.

## Sources

A source names a Git repository and a ref. Several files can share one
source, and each source is fetched once per run.

```toml
[source.presets]
git = "https://example.org/team/presets.git"   # https:// only
ref = "v1.0.0"                                  # tag, branch or commit
```

Rules: the URL must be `https://` with no credentials; a ref starts with a
letter or digit and contains only `A-Z a-z 0-9 . _ / + @ -`.

## Files

Each `[[file]]` has `to` and exactly one of `from` and `url`.

```toml
[[file]]
from = "presets:python/ruff.toml"   # <source>:<path in the repository>
to   = ".platform/ruff.toml"

[[file]]
from = "presets:compose/"           # directory: both sides end with /
to   = ".platform/compose/"

[[file]]
url = "https://example.org/LICENSE.txt"   # one file, never a directory
to  = "vendor/LICENSE.txt"
```

- `to` is relative to the repository root. It may not contain `..`, a
  `.git` component, backslashes, `:` or control characters, and it may not
  be `totie.toml` or `totie.lock`.
- Two entries may not share a `to`.
- A directory entry copies every regular file under it and locks each file
  separately. Symlinks and submodules in the source tree are refused.

## The lock file

`totie.lock` is generated. For each entry it records the source, the commit
a Git ref resolved to, and the sha256 of every file written. Hashes cover raw
bytes. Commit the lock together with the synced files.

## Commands

| command | network | writes | use |
|---|---|---|---|
| `totie init` | no | `totie.toml` | start a new config; refuses if one exists |
| `totie sync` | yes | files, lock | add or update files |
| `totie sync --frozen` | yes | files only | CI and fresh clones: exactly what the lock says |
| `totie sync --check` | no | nothing | CI: config, lock and files must agree |

Exit code `0` means success. `1` means a failure or drift; the reason is
printed to stderr. `2` is a usage error.

## What sync does to files that already exist

| state of the file on disk | result |
|---|---|
| missing, or equal to the new content | written, or left alone |
| listed in the lock and unchanged | replaced |
| listed in the lock but edited | error: delete it and run again |
| not in the lock and different | error: delete it and run again |
| dropped from `totie.toml` and unchanged | deleted, then empty parent directories |
| dropped from `totie.toml` and edited | error: delete it yourself |

Nothing on disk changes if any of these checks fails.

## Windows line endings

Hashes are over raw bytes, so Git's CRLF conversion on checkout looks like an
edit. Add the synced paths to `.gitattributes`:

```
.platform/** -text
```
