"""`totie.toml`: what to fetch and where it goes."""

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import cast
from urllib.parse import urlsplit

from totie.errors import ConfigError
from totie.paths import contained, validate_rel

CONFIG = 'totie.toml'
_REF = re.compile(r'[A-Za-z0-9][A-Za-z0-9._/+@-]*')
_NAME = re.compile(r'[A-Za-z0-9_-]+')
_BAD_URL = re.compile(r'[\x00-\x20\x7f]')


@dataclass(frozen=True, slots=True)
class Spec:
    """One `[[file]]` of the config, with its source resolved."""

    to: str
    git: str | None = None
    ref: str | None = None
    path: str | None = None
    url: str | None = None

    @property
    def is_dir(self) -> bool:
        return self.to.endswith('/')


@dataclass(frozen=True, slots=True)
class Config:
    specs: tuple[Spec, ...]


def _table(value: object, where: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ConfigError(f'{where}: must be a table')
    return cast(dict[str, object], value)


def _str(table: dict[str, object], key: str, where: str) -> str:
    value = table.get(key)
    if not isinstance(value, str) or not value:
        raise ConfigError(f'{where}: "{key}" must be a non-empty string')
    return value


def _only(table: dict[str, object], allowed: set[str], where: str) -> None:
    unknown = sorted(set(table) - allowed)
    if unknown:
        raise ConfigError(f'{where}: unknown key(s) {", ".join(unknown)}')


def _https(url: str, where: str) -> str:
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError as exc:
        raise ConfigError(f'{where}: invalid URL') from exc
    if (
        _BAD_URL.search(url)
        or parts.scheme != 'https'
        or not host
        or '@' in parts.netloc
        or parts.fragment
    ):
        msg = f'{where}: must be an https:// URL without credentials'
        raise ConfigError(msg)
    return url


def _sources(raw: object) -> dict[str, tuple[str, str]]:
    found: dict[str, tuple[str, str]] = {}
    for name, value in _table(raw, 'source').items():
        where = f'source.{name}'
        if not _NAME.fullmatch(name):
            raise ConfigError(f'{where}: invalid name')
        table = _table(value, where)
        _only(table, {'git', 'ref'}, where)
        ref = _str(table, 'ref', where)
        if not _REF.fullmatch(ref) or '..' in ref:
            raise ConfigError(f'{where}: invalid ref {ref!r}')
        found[name] = (_https(_str(table, 'git', where), where), ref)
    return found


def _spec(
    table: dict[str, object],
    sources: dict[str, tuple[str, str]],
    where: str,
) -> Spec:
    _only(table, {'from', 'to', 'url'}, where)
    to = _str(table, 'to', where)
    validate_rel(to)
    if ('from' in table) == ('url' in table):
        raise ConfigError(f'{where}: give exactly one of "from" and "url"')
    if 'url' in table:
        if to.endswith('/'):
            raise ConfigError(
                f'{where}: a url is one file; "to" must not end with /'
            )
        return Spec(to=to, url=_https(_str(table, 'url', where), where))
    name, _, path = _str(table, 'from', where).partition(':')
    if name not in sources:
        raise ConfigError(f'{where}: unknown source {name!r}')
    if path.endswith('/') != to.endswith('/'):
        raise ConfigError(
            f'{where}: "from" and "to" must both end with / or neither'
        )
    validate_rel(path)
    git, ref = sources[name]
    return Spec(to=to, git=git, ref=ref, path=path)


def parse(data: dict[str, object]) -> Config:
    _only(data, {'source', 'file'}, CONFIG)
    sources = _sources(data.get('source', {}))
    raw = data.get('file')
    if not isinstance(raw, list) or not raw:
        raise ConfigError(f'{CONFIG}: at least one [[file]] is required')
    items = cast(list[object], raw)
    specs = tuple(
        _spec(_table(item, f'file[{i}]'), sources, f'file[{i}]')
        for i, item in enumerate(items)
    )
    seen: set[str] = set()
    for spec in specs:
        key = spec.to.rstrip('/').casefold()
        if key in seen:
            raise ConfigError(f'{CONFIG}: "to" {spec.to!r} is used twice')
        seen.add(key)
    return Config(specs)


def load(root: Path) -> Config:
    path = contained(root, PurePosixPath(CONFIG))
    try:
        data = tomllib.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError as exc:
        raise ConfigError(f'{CONFIG} not found in {root}') from exc
    except (tomllib.TOMLDecodeError, UnicodeDecodeError, OSError) as exc:
        raise ConfigError(f'{CONFIG}: {exc}') from exc
    return parse(data)
