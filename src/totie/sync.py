"""`totie sync` and `totie update`: resolve, verify, then write."""

import os
import tempfile
from contextlib import ExitStack
from pathlib import Path, PurePosixPath
from typing import Literal

from totie import fetch, lock
from totie.config import Config, Spec, load
from totie.errors import IntegrityError
from totie.paths import contained, validate_rel

type Contents = dict[str, bytes]
type Write = tuple[str, Path, bytes, str]
type Mode = Literal['sync', 'update', 'frozen']


def check(root: Path) -> list[str]:
    """Offline: config vs lock vs disk. Empty when everything agrees."""
    config = load(root)
    current = lock.read(root)
    if current is None:
        return [f'{lock.LOCK} missing; run `totie sync`']
    return lock.spec_drift(config, current) + lock.file_drift(root, current)


def run(root: Path, *, mode: Mode = 'sync', force: bool = False) -> list[str]:
    """Syncs the repository; returns what it did, one line per change.

    sync: entries unchanged in the lock stay at their locked commit; new
    or changed entries are resolved. update: every entry is resolved anew.
    frozen: everything must match the lock exactly.
    """
    config = load(root)
    old = lock.read(root)
    if mode == 'frozen':
        old = _require_frozen(config, old)
    entries: list[lock.Locked] = []
    contents: Contents = {}
    with ExitStack() as stack:
        cache: fetch.Cache = {}
        for spec in config.specs:
            locked = _find(old, spec)
            pin = locked if _pinned(mode, spec, locked) else None
            if pin is not None and mode != 'frozen' and _on_disk(root, pin):
                entry, files = pin, {}  # nothing to fetch
            else:
                entry, files = _resolve(spec, pin, stack, cache)
            entries.append(entry)
            contents.update(files)
    _guard_collisions([path for e in entries for path in e.files])
    new = lock.Lock(tuple(entries))
    return _apply(root, old, new, contents, force=force)


def _pinned(mode: Mode, spec: Spec, locked: lock.Locked | None) -> bool:
    if locked is None:
        return False
    return mode == 'frozen' or (mode == 'sync' and locked.spec == spec)


def _require_frozen(config: Config, old: lock.Lock | None) -> lock.Lock:
    if old is None:
        raise IntegrityError(f'{lock.LOCK} missing; --frozen needs it')
    problems = lock.spec_drift(config, old)
    if problems:
        raise IntegrityError('\n'.join(problems))
    return old


def _find(old: lock.Lock | None, spec: Spec) -> lock.Locked | None:
    for entry in old.entries if old else ():
        if entry.spec.to == spec.to:
            return entry
    return None


def _dest(spec: Spec, rel: str) -> str:
    if not spec.is_dir:
        return validate_rel(spec.to).as_posix()
    return validate_rel(spec.to + rel).as_posix()


def _on_disk(root: Path, pin: lock.Locked) -> bool:
    return all(
        lock.disk_sha256(contained(root, PurePosixPath(path))) == digest
        for path, digest in pin.files.items()
    )


def _resolve(
    spec: Spec,
    pin: lock.Locked | None,
    stack: ExitStack,
    cache: fetch.Cache,
) -> tuple[lock.Locked, Contents]:
    """Fetches `spec`; at the locked commit and checked when `pin` is set."""
    commit: str | None = None
    if spec.url is not None:
        raw = {'': fetch.fetch_url(spec.url)}
    else:
        assert spec.git is not None and spec.ref is not None  # noqa: S101
        assert spec.path is not None  # noqa: S101
        rev = pin.commit if pin and pin.commit else spec.ref
        commit, repo = fetch.git_checkout(stack, cache, spec.git, rev)
        raw = fetch.git_files(repo, commit, spec.path)
    files = {_dest(spec, rel): data for rel, data in raw.items()}
    entry = lock.Locked(
        spec, commit, {p: lock.sha256(d) for p, d in files.items()}
    )
    if pin is not None:
        _verify(entry, pin)
    return entry, files


def _verify(got: lock.Locked, want: lock.Locked) -> None:
    """A pinned entry must fetch exactly what the lock says."""
    problems: list[str] = []
    if got.commit != want.commit:
        problems.append(
            f'{want.spec.to}: commit is {got.commit}, lock has {want.commit}'
        )
    for path in sorted(got.files.keys() | want.files.keys()):
        if path not in want.files:
            problems.append(f'{path}: not in {lock.LOCK}')
        elif path not in got.files:
            problems.append(f'{path}: in {lock.LOCK} but not in the source')
        elif got.files[path] != want.files[path]:
            problems.append(f'{path}: sha256 does not match {lock.LOCK}')
    if problems:
        raise IntegrityError('\n'.join(problems))


def _guard_collisions(paths: list[str]) -> None:
    """Two files may not share a path, even on a case-folding disk."""
    seen: dict[str, str] = {}
    for path in paths:
        key = path.casefold()
        if key in seen:
            raise IntegrityError(f'{path} collides with {seen[key]}')
        seen[key] = path
    for key, path in seen.items():
        for parent in PurePosixPath(key).parents:
            if str(parent) in seen:
                raise IntegrityError(
                    f'{path} is inside file {seen[str(parent)]}'
                )


def _plan(
    root: Path,
    old: lock.Lock | None,
    wanted: set[str],
    contents: Contents,
    *,
    force: bool,
) -> tuple[list[Write], list[tuple[str, Path]]]:
    """What to write and delete; raises before anything is touched."""
    owned = {
        p: h for e in (old.entries if old else ()) for p, h in e.files.items()
    }
    writes: list[Write] = []
    for rel, data in contents.items():
        dest = contained(root, PurePosixPath(rel))
        have = lock.disk_sha256(dest)
        if have == lock.sha256(data):
            continue
        verb = 'wrote'
        if have is not None and have != owned.get(rel):
            if not force:
                why = (
                    'edited by hand'
                    if rel in owned
                    else 'exists and is not managed by totie'
                )
                msg = f'{rel}: {why}; delete it or use --force'
                raise IntegrityError(msg)
            verb = 'overwrote'
        writes.append((rel, dest, data, verb))
    removes: list[tuple[str, Path]] = []
    for rel, digest in owned.items():
        if rel in wanted:
            continue
        dest = contained(root, PurePosixPath(rel))
        have = lock.disk_sha256(dest)
        if have is not None and have != digest:
            raise IntegrityError(
                f'{rel}: no longer wanted but edited by hand; delete it'
            )
        if have is not None:
            removes.append((rel, dest))
    return writes, removes


def write_atomic(dest: Path, data: bytes) -> None:
    """Temp file next to `dest`, fsync, then replace: never half-written."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix='.totie-')
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        Path(tmp).chmod(0o644)
        Path(tmp).replace(dest)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _prune(root: Path, start: Path) -> None:
    """Removes now-empty parent directories, never `root` itself."""
    for parent in start.parents:
        if parent == root or not parent.is_relative_to(root):
            return
        try:
            parent.rmdir()
        except OSError:
            return


def _apply(
    root: Path,
    old: lock.Lock | None,
    new: lock.Lock,
    contents: Contents,
    *,
    force: bool,
) -> list[str]:
    wanted = {p for e in new.entries for p in e.files}
    writes, removes = _plan(root, old, wanted, contents, force=force)
    done: list[str] = []
    for rel, dest, data, verb in writes:
        write_atomic(dest, data)
        done.append(f'{verb} {rel}')
    for rel, dest in removes:
        dest.unlink()
        _prune(root, dest)
        done.append(f'removed {rel}')
    text = lock.render(new)
    path = contained(root, PurePosixPath(lock.LOCK))
    if not path.exists() or path.read_text(encoding='utf-8') != text:
        write_atomic(path, text.encode('utf-8'))
        done.append(f'wrote {lock.LOCK}')
    return done
