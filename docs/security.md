# Security model

Totie fetches content from the network and writes it to disk, so it is
strict about both.

## Paths

- Every path is checked before any read or write: no `..`, no `.git` (also
  as the Windows short name `GIT~1`), no absolute or drive paths, no
  backslashes, no control characters, no trailing dot or space.
- The resolved destination must stay inside the repository root. A symlink
  as the last component is refused, and so is a symlinked parent that leads
  outside the root.
- Paths from a Git tree are checked the same way as paths from the config.
- Two files that differ only in case, or a file that sits inside another
  file's path, are refused.

## Network

- Only `https://`. A redirect to another scheme is refused.
- Timeouts on every request; files over 10 MiB and trees over 1000 files or
  100 MiB are refused. A config cannot raise these limits.
- Git runs without a shell, without prompts, and with `https` as the only
  allowed transport. Nothing is checked out, so no hooks or filters run.
  Symlinks (mode 120000) and submodules (160000) in a tree are refused.

## Secrets

- No credentials in `totie.toml` or `totie.lock`; a URL with a user or
  password is rejected.
- `GITHUB_TOKEN` is sent only to `github.com`, `api.github.com` and
  `raw.githubusercontent.com`; `GITLAB_TOKEN` only to `gitlab.com`. It is
  not forwarded on a redirect.
- Git authenticates through your Git credential helpers.
- Tokens and URL credentials are removed from error output.

## Integrity

- A file is written to a temporary file in its directory, flushed, synced,
  and then moved into place.
- `--frozen` fails on a missing lock, on drift between config and lock, and
  on any hash or commit that differs from the lock.
- Totie never overwrites a file you edited by hand.

## Reporting a vulnerability

Please use GitHub's private vulnerability reporting on the repository
(Security tab, "Report a vulnerability"). Do not open a public issue.
