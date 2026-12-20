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
| `totie sync` | only for new or changed entries | files, lock | apply `totie.toml`; entries already in the lock stay where they are |
| `totie update` | yes | files, lock | resolve every ref anew (move branches to their newest commit) |
| `totie sync --frozen` | yes | files only | CI and fresh clones: exactly what the lock says |
| `totie sync --check` | no | nothing | CI: config, lock and files must agree |

Exit code `0` means success. `1` means a failure or drift; the reason is
printed to stderr. `2` is a usage error.

### sync versus update

`totie sync` never moves an entry that the lock already pins. An entry is
pinned when its `from`, `url`, `ref` and `to` are unchanged since the lock was
written. Adding a `[[file]]` fetches only that file; with `ref = "main"` the
other entries stay on their locked commits. A pinned entry whose files are
all on disk is not even fetched. If one of its files is missing or edited,
totie fetches it at the locked commit and checks the hash.

`totie update` resolves every entry anew. Use it when you want the newest
commit of a branch. Review the diff, then commit the files and the lock.

### --force

`--force` (on `sync` and `update`) overwrites a file that was edited by hand
or that exists but is not managed by totie. It only applies to files named in
`totie.toml`, and each one is reported as `overwrote <path>`. It cannot be
combined with `--check`.

## What sync does to files that already exist

| state of the file on disk | result |
|---|---|
| missing, or equal to the new content | written, or left alone |
| listed in the lock and unchanged | replaced |
| listed in the lock but edited | error; `--force` overwrites it |
| not in the lock and different | error; `--force` overwrites it |
| dropped from `totie.toml` and unchanged | deleted, then empty parent directories |
| dropped from `totie.toml` and edited | error: delete it yourself |

Nothing on disk changes if any of these checks fails.

### Your own files in a synced directory

For a directory entry, totie manages only the files that exist in the source.
Any other file in the target directory, such as a local `override.yml`, is
never read, changed or deleted, and `--check` ignores it. The one conflict is
a source that later adds a file with the same name as yours: totie then stops
with an error, and `--force` replaces yours.

## Windows line endings

Hashes are over raw bytes, so Git's CRLF conversion on checkout looks like an
edit. Add the synced paths to `.gitattributes`:

```
.platform/** -text
```
