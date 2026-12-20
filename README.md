# totie

Sync remote files (HTTPS or Git) into a repository and prove they still
match. Python 3.13+, standard library only.

```toml
# totie.toml
[source.presets]
git = "https://example.org/team/presets.git"
ref = "v1.0.0"                      # tag, branch or commit

[[file]]
from = "presets:python/ruff.toml"   # one file
to   = ".platform/ruff.toml"

[[file]]
from = "presets:compose/"           # a directory: both sides end with /
to   = ".platform/compose/"

[[file]]
url = "https://example.org/LICENSE.txt"
to  = "vendor/LICENSE.txt"
```

```sh
totie init            # write a starter totie.toml
totie sync            # apply totie.toml; entries in totie.lock stay pinned
totie update          # move every ref to its newest commit, update the lock
totie sync --frozen   # install exactly what totie.lock says (CI, fresh clone)
totie sync --check    # offline: config, lock and files must agree
```

Commit `totie.toml`, `totie.lock` and the synced files. `totie.lock` pins
every git entry to a commit and every file to a sha256 of its raw bytes.

## Rules

- Totie writes only the files named in `totie.toml`, always inside the
  repository. `..`, `.git`, symlinks and absolute paths are refused.
- A file edited by hand, or one that exists but totie does not manage, is
  never overwritten unless you pass `--force`.
- Other files in a synced directory are never touched.
- A file dropped from `totie.toml` is deleted only if it is unchanged.
- Re-running `totie sync` when nothing changed writes nothing.
- Hashes cover raw bytes. On Windows set `* -text` in `.gitattributes` for
  synced paths, or Git's CRLF conversion will look like an edit.

## Network and secrets

- Only `https://` URLs; no credentials in `totie.toml` or `totie.lock`.
- Files over 10 MiB, trees over 1000 files or 100 MiB are refused.
- HTTPS auth comes from the environment: `GITHUB_TOKEN` is sent only to
  GitHub hosts and `GITLAB_TOKEN` only to gitlab.com. A token is never
  forwarded on a redirect. Git uses your Git credential helper. Tokens are
  redacted from error output.

## Docs

- [Configuration](docs/configuration.md): every key, the commands, what
  happens to existing files.
- [Security model](docs/security.md): what totie refuses and why.
- [Development](docs/development.md): checks and releasing to PyPI.

## License

[MIT](LICENSE).
