"""A symlink or submodule in a source tree must never be written."""

import shutil
import subprocess
from pathlib import Path

import pytest

from totie import fetch
from totie.errors import SecurityError

pytestmark = pytest.mark.skipif(shutil.which('git') is None, reason='no git')


def _git(repo: Path, *args: str, stdin: str | None = None) -> str:
    done = subprocess.run(
        ['git', *args],
        cwd=repo,
        input=stdin,
        text=True,
        check=True,
        capture_output=True,
    )
    return done.stdout.strip()


def test_symlink_entry_is_rejected(tmp_path: Path) -> None:
    _git(tmp_path, 'init', '-q')
    blob = _git(tmp_path, 'hash-object', '-w', '--stdin', stdin='/etc/passwd')
    _git(
        tmp_path,
        'update-index',
        '--add',
        '--cacheinfo',
        f'120000,{blob},d/link',
    )
    tree = _git(tmp_path, 'write-tree')
    commit = _git(
        tmp_path,
        '-c',
        'user.name=t',
        '-c',
        'user.email=t@t',
        'commit-tree',
        tree,
        '-m',
        'x',
    )
    with pytest.raises(SecurityError, match='symlink'):
        fetch.git_files(tmp_path, commit, 'd/')


def test_directory_without_slash_is_an_error(tmp_path: Path) -> None:
    _git(tmp_path, 'init', '-q')
    blob = _git(tmp_path, 'hash-object', '-w', '--stdin', stdin='x')
    _git(
        tmp_path, 'update-index', '--add', '--cacheinfo', f'100644,{blob},d/f'
    )
    tree = _git(tmp_path, 'write-tree')
    commit = _git(
        tmp_path,
        '-c',
        'user.name=t',
        '-c',
        'user.email=t@t',
        'commit-tree',
        tree,
        '-m',
        'x',
    )
    assert fetch.git_files(tmp_path, commit, 'd/') == {'f': b'x'}
    with pytest.raises(fetch.FetchError, match='directory'):
        fetch.git_files(tmp_path, commit, 'd')
