"""Path containment guards data loss and writes outside the repository."""

from pathlib import PurePosixPath

import pytest

from totie.errors import SecurityError
from totie.paths import contained, validate_rel


@pytest.mark.parametrize(
    'rel',
    [
        '../x',
        'a/../../x',
        '/etc/passwd',
        'C:/x',
        'a\\b',
        '.git/config',
        'a/.GIT/hooks',
        'GIT~1/config',
        'a//b',
        '',
        'totie.lock',
        'a/\x00b',
    ],
)
def test_unsafe_paths_are_rejected(rel: str) -> None:
    with pytest.raises(SecurityError):
        validate_rel(rel)


def test_safe_path_is_accepted() -> None:
    assert (
        validate_rel('.platform/ruff.toml').as_posix() == '.platform/ruff.toml'
    )
    assert validate_rel('dir/').as_posix() == 'dir'


def test_symlink_escaping_root_is_rejected(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    root = tmp_path_factory.mktemp('root').resolve()
    outside = tmp_path_factory.mktemp('outside').resolve()
    try:
        (root / 'link').symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip('symlinks are not available')
    with pytest.raises(SecurityError):
        contained(root, PurePosixPath('link/file'))
