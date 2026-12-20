"""Path containment: nothing is read or written outside the repository."""

import re
from pathlib import Path, PurePosixPath

from totie.errors import SecurityError

# Control characters and the characters Windows forbids in file names.
_BAD = re.compile(r'[\x00-\x1f\x7f\\:*?"<>|]')
# `git~1` is the Windows 8.3 short name of `.git`.
_FORBIDDEN_PARTS = frozenset({'.git', 'git~1'})
RESERVED = frozenset({'totie.toml', 'totie.lock'})


def validate_rel(rel: str) -> PurePosixPath:
    """A safe repository-relative POSIX path; a trailing `/` is allowed."""
    body = rel.removesuffix('/')
    if not body or _BAD.search(rel):
        raise SecurityError(f'unsafe path: {rel!r}')
    parts = body.split('/')
    for part in parts:
        if (
            part in ('', '.', '..')
            or part.casefold() in _FORBIDDEN_PARTS
            or part.endswith(('.', ' '))
        ):
            raise SecurityError(f'unsafe path: {rel!r}')
    path = PurePosixPath(*parts)
    if path.as_posix().casefold() in RESERVED:
        raise SecurityError(f"{rel!r} is totie's own file")
    return path


def contained(root: Path, rel: PurePosixPath) -> Path:
    """The absolute path of `rel`, guaranteed to be inside `root`.

    `root` must already be resolved. A symlink as the last component is
    refused; a symlink in a parent must resolve to somewhere inside `root`.
    """
    lexical = root.joinpath(*rel.parts)
    if lexical.is_symlink():
        raise SecurityError(f'{rel} is a symlink')
    dest = lexical.resolve()
    if not dest.is_relative_to(root):
        raise SecurityError(f'{rel} resolves outside the repository')
    return dest
