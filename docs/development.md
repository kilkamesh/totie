# Development

```sh
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run pyright
```

All three must pass. The runtime has no dependencies; keep it that way.

Tests guard data loss, writes outside the repository and hash integrity.
They do not cover wiring.

## Releasing

Releases are published to PyPI by `.github/workflows/release.yml` using
trusted publishing, so no token is stored in the repository.

One-time setup:

1. On PyPI, add a pending publisher for project `totie`: owner
   `kilkamesh`, repository `totie`, workflow `release.yml`, environment
   `pypi`.
2. In the GitHub repository, create an environment named `pypi`. Add a
   required reviewer if you want a manual approval before each release.

Each release:

1. Change `version` in `pyproject.toml` and merge it.
2. Push a tag `vX.Y.Z` that matches the version.

The workflow refuses to publish if the tag and the version differ.
