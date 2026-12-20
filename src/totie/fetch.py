"""Getting bytes from the network: HTTPS files and git trees.

Limits are fixed on purpose: a config cannot raise them.
"""

import http.client
import os
import re
import ssl
import subprocess
import tempfile
import urllib.request
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import urlsplit

from totie.errors import FetchError, SecurityError

MAX_FILE = 10 * 1024 * 1024
MAX_FILES = 1000
MAX_TOTAL = 100 * 1024 * 1024
TIMEOUT = 30
GIT_TIMEOUT = 300

_COMMIT = re.compile(r'[0-9a-f]{40}|[0-9a-f]{64}')
_REGULAR_MODES = frozenset({'100644', '100755'})
# https is the only git transport; pathspecs are never globs.
_GIT_ENV = {
    'GIT_TERMINAL_PROMPT': '0',
    'GIT_ALLOW_PROTOCOL': 'https',
    'GIT_LITERAL_PATHSPECS': '1',
}
# A token goes only to the hosts it belongs to, never to any other host.
_HOST_TOKENS = {
    'github.com': 'GITHUB_TOKEN',
    'raw.githubusercontent.com': 'GITHUB_TOKEN',
    'api.github.com': 'GITHUB_TOKEN',
    'gitlab.com': 'GITLAB_TOKEN',
}

type Cache = dict[tuple[str, str], tuple[str, Path]]


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(  # noqa: PLR0913, PLR0917
        self,
        req: urllib.request.Request,
        fp: object,
        code: int,
        msg: str,
        headers: object,
        newurl: str,
    ) -> urllib.request.Request | None:
        if urlsplit(newurl).scheme != 'https':
            raise FetchError(f'{req.full_url}: redirect to a non-https URL')
        return super().redirect_request(
            req,
            fp,  # pyright: ignore[reportArgumentType]
            code,
            msg,
            headers,  # pyright: ignore[reportArgumentType]
            newurl,
        )


def _token(host: str | None) -> str | None:
    name = _HOST_TOKENS.get(host or '')
    return os.environ.get(name) if name else None


def fetch_url(url: str) -> bytes:
    """One file over HTTPS, at most MAX_FILE bytes."""
    if urlsplit(url).scheme != 'https':
        raise SecurityError(f'{url}: only https:// is allowed')
    request = urllib.request.Request(url, headers={'User-Agent': 'totie'})  # noqa: S310 (https only, checked above)
    token = _token(urlsplit(url).hostname)
    if token:
        # Unredirected: never forwarded when the server redirects.
        request.add_unredirected_header('Authorization', f'Bearer {token}')
    opener = urllib.request.build_opener(
        _HttpsOnly,
        urllib.request.HTTPSHandler(context=ssl.create_default_context()),
    )
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            length = response.headers.get('Content-Length', '')
            if length.isdigit() and int(length) > MAX_FILE:
                raise FetchError(f'{url}: larger than {MAX_FILE} bytes')
            data: bytes = response.read(MAX_FILE + 1)
    except (OSError, http.client.HTTPException) as exc:
        raise FetchError(f'{url}: {exc}') from exc
    if len(data) > MAX_FILE:
        raise FetchError(f'{url}: larger than {MAX_FILE} bytes')
    return data


def _git(args: list[str], cwd: Path) -> bytes:
    try:
        done = subprocess.run(  # noqa: S603
            ['git', *args],  # noqa: S607
            cwd=cwd,
            env={**os.environ, **_GIT_ENV},
            shell=False,
            check=True,
            capture_output=True,
            timeout=GIT_TIMEOUT,
        )
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.decode(errors='replace').strip()
        raise FetchError(f'git {args[0]} failed: {detail}') from exc
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise FetchError(f'git {args[0]}: {exc}') from exc
    return done.stdout


def git_checkout(
    stack: ExitStack, cache: Cache, url: str, rev: str
) -> tuple[str, Path]:
    """Fetches `rev` (depth 1, no checkout); returns its commit and repo."""
    key = (url, rev)
    if key not in cache:
        repo = Path(
            stack.enter_context(
                tempfile.TemporaryDirectory(
                    prefix='totie-', ignore_cleanup_errors=True
                )
            )
        )
        _git(['init', '-q'], repo)
        _git(['fetch', '-q', '--depth=1', '--no-tags', '--', url, rev], repo)
        out = _git(['rev-parse', '--verify', 'FETCH_HEAD^{commit}'], repo)
        commit = out.decode().strip()
        if not _COMMIT.fullmatch(commit):
            raise FetchError(f'{url}: unexpected commit id {commit!r}')
        cache[key] = (commit, repo)
    return cache[key]


def _tree(repo: Path, commit: str, spec: str) -> list[tuple[str, str, int]]:
    """(blob id, path, size) of every regular file under `spec`."""
    out = _git(
        ['ls-tree', '-r', '-l', '-z', '--full-tree', commit, '--', spec], repo
    )
    found: list[tuple[str, str, int]] = []
    for record in out.split(b'\0'):
        if not record:
            continue
        meta, _, raw_name = record.partition(b'\t')
        mode, _, blob, size = meta.decode().split()
        try:
            name = raw_name.decode()
        except UnicodeDecodeError as exc:
            raise FetchError(f'{spec}: a path is not UTF-8') from exc
        if mode not in _REGULAR_MODES:
            raise SecurityError(f'{name}: mode {mode} (symlink or submodule)')
        if int(size) > MAX_FILE:
            raise FetchError(f'{name}: larger than {MAX_FILE} bytes')
        found.append((blob, name, int(size)))
    return found


def git_files(repo: Path, commit: str, path: str) -> dict[str, bytes]:
    """Files at `path` of `commit`, keyed relative to `path`.

    A path ending in `/` is a directory; the key of a single file is ''.
    """
    entries = _tree(repo, commit, path)
    is_dir = path.endswith('/')
    if not entries:
        raise FetchError(f'{path}: not found in {commit}')
    if not is_dir and [name for _, name, _ in entries] != [path]:
        raise FetchError(f'{path}: is a directory; end it with /')
    if len(entries) > MAX_FILES or sum(s for _, _, s in entries) > MAX_TOTAL:
        raise FetchError(f'{path}: too many or too large files')
    return {
        name.removeprefix(path) if is_dir else '': _git(
            ['cat-file', 'blob', blob], repo
        )
        for blob, name, _ in entries
    }
