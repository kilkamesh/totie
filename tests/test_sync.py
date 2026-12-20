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
    assert sync.run(repo) == [
        'wrote .platform/ruff.toml',
        'wrote totie.lock',
    ]
    assert sync.check(repo) == []
    assert sync.run(repo) == []  # zero writes


def test_frozen_fails_when_remote_content_changed(
    repo: Path, remote: dict[str, bytes]
) -> None:
    sync.run(repo)
    remote[URL] = b'line-length = 120\n'
    with pytest.raises(IntegrityError, match='sha256 does not match'):
        sync.run(repo, mode='frozen')


def test_frozen_needs_a_lock(repo: Path) -> None:
    with pytest.raises(IntegrityError, match='missing'):
        sync.run(repo, mode='frozen')


def test_hand_edit_is_never_overwritten(
    repo: Path, remote: dict[str, bytes]
) -> None:
    sync.run(repo)
    target = repo / '.platform' / 'ruff.toml'
    target.write_text('mine\n', encoding='utf-8')
    remote[URL] = b'new\n'
    with pytest.raises(IntegrityError, match='edited by hand'):
        sync.run(repo, mode='update')
    assert target.read_text(encoding='utf-8') == 'mine\n'
    assert sync.check(repo)  # drift is reported


def test_unmanaged_existing_file_is_not_overwritten(repo: Path) -> None:
    target = repo / '.platform' / 'ruff.toml'
    target.parent.mkdir()
    target.write_text('mine\n', encoding='utf-8')
    with pytest.raises(IntegrityError, match='not managed'):
        sync.run(repo)
    assert target.read_text(encoding='utf-8') == 'mine\n'


def test_check_reports_config_drift(repo: Path) -> None:
    sync.run(repo)
    (repo / 'totie.toml').write_text(
        CONFIG.replace('.platform/ruff.toml', '.platform/other.toml'),
        encoding='utf-8',
    )
    problems = sync.check(repo)
    assert any('not in totie.lock' in p for p in problems)
    assert any('not in totie.toml' in p for p in problems)


def test_dropped_entry_removes_unchanged_file(repo: Path) -> None:
    sync.run(repo)
    (repo / 'totie.toml').write_text(
        f'[[file]]\nurl = "{URL}"\nto = "ruff.toml"\n', encoding='utf-8'
    )
    done = sync.run(repo)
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


def _two_files(repo: Path) -> None:
    (repo / 'totie.toml').write_text(
        CONFIG + f'\n[[file]]\nurl = "{URL2}"\nto = "b.txt"\n',
        encoding='utf-8',
    )


URL2 = 'https://example.org/b.txt'


def test_sync_does_not_touch_entries_the_lock_pins(
    repo: Path, remote: dict[str, bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    sync.run(repo)
    remote[URL] = b'upstream moved\n'
    remote[URL2] = b'b\n'
    _two_files(repo)
    asked: list[str] = []

    def spy(url: str) -> bytes:
        asked.append(url)
        return remote[url]

    monkeypatch.setattr(fetch, 'fetch_url', spy)
    sync.run(repo)
    assert asked == [URL2]  # the pinned entry made no request
    assert (repo / '.platform/ruff.toml').read_bytes() == b'line-length = 79\n'


def test_update_moves_every_entry(
    repo: Path, remote: dict[str, bytes]
) -> None:
    sync.run(repo)
    remote[URL] = b'upstream moved\n'
    assert 'wrote .platform/ruff.toml' in sync.run(repo, mode='update')
    assert (repo / '.platform/ruff.toml').read_bytes() == b'upstream moved\n'


def test_pinned_entry_with_a_missing_file_is_restored(
    repo: Path, remote: dict[str, bytes]
) -> None:
    sync.run(repo)
    (repo / '.platform/ruff.toml').unlink()
    remote[URL] = b'upstream moved\n'
    with pytest.raises(IntegrityError, match='sha256 does not match'):
        sync.run(repo)  # the lock still says the old content


def test_force_overwrites_only_with_the_flag(repo: Path) -> None:
    sync.run(repo)
    target = repo / '.platform/ruff.toml'
    target.write_text('mine\n', encoding='utf-8')
    with pytest.raises(IntegrityError, match='--force'):
        sync.run(repo)
    assert sync.run(repo, force=True) == ['overwrote .platform/ruff.toml']
    assert target.read_bytes() == b'line-length = 79\n'


def test_foreign_file_in_a_synced_directory_is_left_alone(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / 'totie.toml').write_text(
        '[source.s]\ngit = "https://example.org/p.git"\nref = "main"\n'
        '[[file]]\nfrom = "s:cfg/"\nto = "vendor/"\n',
        encoding='utf-8',
    )
    sha = 'a' * 40

    def checkout(*_args: object) -> tuple[str, Path]:
        return sha, Path()

    def files(*_args: object) -> dict[str, bytes]:
        return {'one.yml': b'1\n'}

    monkeypatch.setattr(fetch, 'git_checkout', checkout)
    monkeypatch.setattr(fetch, 'git_files', files)
    sync.run(repo)
    (repo / 'vendor/override.yml').write_text('local\n', encoding='utf-8')
    assert sync.run(repo, mode='update') == []
    assert sync.check(repo) == []
    assert (repo / 'vendor/override.yml').read_text('utf-8') == 'local\n'
