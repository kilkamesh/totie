"""Integrity: the lock, --frozen, and never overwriting a hand edit."""

from pathlib import Path

import pytest

from totie import config, fetch, init, lock, sync
from totie.errors import ConfigError, IntegrityError

URL = 'https://example.org/ruff.toml'
CONFIG = f'[[file]]\nurl = "{URL}"\nto = ".platform/ruff.toml"\n'


@pytest.fixture
def remote(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    files = {URL: b'line-length = 79\n'}

    def fake(url: str) -> bytes:
        return files[url]

    monkeypatch.setattr(fetch, 'fetch_url', fake)
    return files


@pytest.fixture
def repo(tmp_path: Path, remote: dict[str, bytes]) -> Path:
    (tmp_path / 'totie.toml').write_text(CONFIG, encoding='utf-8')
    return tmp_path.resolve()


def test_sync_writes_file_and_lock_then_is_idempotent(repo: Path) -> None:
    assert sync.run(repo, frozen=False) == [
        'wrote .platform/ruff.toml',
        'wrote totie.lock',
    ]
    assert sync.check(repo) == []
    assert sync.run(repo, frozen=False) == []  # zero writes


def test_frozen_fails_when_remote_content_changed(
    repo: Path, remote: dict[str, bytes]
) -> None:
    sync.run(repo, frozen=False)
    remote[URL] = b'line-length = 120\n'
    with pytest.raises(IntegrityError, match='sha256 does not match'):
        sync.run(repo, frozen=True)


def test_frozen_needs_a_lock(repo: Path) -> None:
    with pytest.raises(IntegrityError, match='missing'):
        sync.run(repo, frozen=True)


def test_hand_edit_is_never_overwritten(
    repo: Path, remote: dict[str, bytes]
) -> None:
    sync.run(repo, frozen=False)
    target = repo / '.platform' / 'ruff.toml'
    target.write_text('mine\n', encoding='utf-8')
    remote[URL] = b'new\n'
    with pytest.raises(IntegrityError, match='edited by hand'):
        sync.run(repo, frozen=False)
    assert target.read_text(encoding='utf-8') == 'mine\n'
    assert sync.check(repo)  # drift is reported


def test_unmanaged_existing_file_is_not_overwritten(repo: Path) -> None:
    target = repo / '.platform' / 'ruff.toml'
    target.parent.mkdir()
    target.write_text('mine\n', encoding='utf-8')
    with pytest.raises(IntegrityError, match='not managed'):
        sync.run(repo, frozen=False)
    assert target.read_text(encoding='utf-8') == 'mine\n'


def test_check_reports_config_drift(repo: Path) -> None:
    sync.run(repo, frozen=False)
    (repo / 'totie.toml').write_text(
        CONFIG.replace('.platform/ruff.toml', '.platform/other.toml'),
        encoding='utf-8',
    )
    problems = sync.check(repo)
    assert any('not in totie.lock' in p for p in problems)
    assert any('not in totie.toml' in p for p in problems)


def test_dropped_entry_removes_unchanged_file(repo: Path) -> None:
    sync.run(repo, frozen=False)
    (repo / 'totie.toml').write_text(
        f'[[file]]\nurl = "{URL}"\nto = "ruff.toml"\n', encoding='utf-8'
    )
    done = sync.run(repo, frozen=False)
    assert 'removed .platform/ruff.toml' in done
    assert not (repo / '.platform').exists()
    assert lock.read(repo) is not None


def test_init_template_loads_and_never_overwrites(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    assert init.run(root) == ['wrote totie.toml']
    assert len(config.load(root).specs) == 1  # the template is valid
    (root / 'totie.toml').write_text('mine\n', encoding='utf-8')
    with pytest.raises(ConfigError, match='already exists'):
        init.run(root)
    assert (root / 'totie.toml').read_text(encoding='utf-8') == 'mine\n'
