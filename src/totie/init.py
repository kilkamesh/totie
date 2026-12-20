"""`totie init`: a starter `totie.toml`."""

from pathlib import Path, PurePosixPath

from totie.config import CONFIG
from totie.errors import ConfigError
from totie.paths import contained

TEMPLATE = """\
# Where files come from. https:// only, no credentials.
# `ref` is a tag, a branch or a commit.
[source.example]
git = "https://example.org/team/presets.git"
ref = "v1.0.0"

# One file: "<source>:<path in the repository>" and where it goes here.
# Replace the example, then run `totie sync`.
[[file]]
from = "example:path/in/repo.toml"
to = "vendor/repo.toml"

# A directory: both sides end with /.
# [[file]]
# from = "example:configs/"
# to = "vendor/configs/"

# A single file over HTTPS.
# [[file]]
# url = "https://example.org/LICENSE.txt"
# to = "vendor/LICENSE.txt"
"""


def run(root: Path) -> list[str]:
    """Writes `totie.toml`; never overwrites an existing one."""
    path = contained(root, PurePosixPath(CONFIG))
    try:
        with path.open('x', encoding='utf-8', newline='\n') as handle:
            handle.write(TEMPLATE)
    except FileExistsError as exc:
        raise ConfigError(f'{CONFIG} already exists') from exc
    return [f'wrote {CONFIG}']
