"""The `totie` command line."""

import argparse
import io
import os
import re
import sys
from pathlib import Path

from totie import __version__, init, sync
from totie.errors import TotieError

_TOKEN_VARS = ('GITHUB_TOKEN', 'GITLAB_TOKEN')
_USERINFO = re.compile(r'(?<=//)[^/@\s]+@')


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='totie',
        description='Sync remote files into this repo, pinned in totie.lock.',
    )
    parser.add_argument('--version', action='version', version=__version__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('init', help='write a starter totie.toml')
    sync_parser = sub.add_parser(
        'sync',
        help='fetch what totie.toml names that totie.lock does not pin yet',
    )
    update_parser = sub.add_parser(
        'update',
        help='resolve every ref anew and update totie.lock and the files',
    )
    for each in (sync_parser, update_parser):
        each.add_argument(
            '--force',
            action='store_true',
            help='overwrite files edited by hand (only those in totie.toml)',
        )
    mode = sync_parser.add_mutually_exclusive_group()
    mode.add_argument(
        '--frozen',
        action='store_true',
        help='install exactly what totie.lock says; fail on any drift',
    )
    mode.add_argument(
        '--check',
        action='store_true',
        help='offline: fail if config, lock and files disagree',
    )
    return parser


def redact(text: str) -> str:
    """Hides tokens from the environment and credentials in URLs."""
    for name in _TOKEN_VARS:
        value = os.environ.get(name)
        if value:
            text = text.replace(value, '***')
    return _USERINFO.sub('***@', text)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):  # not when captured
            stream.reconfigure(encoding='utf-8')
    parser = _parser()
    args = parser.parse_args(argv)
    if getattr(args, 'check', False) and args.force:
        parser.error('--force cannot be used with --check')
    root = Path.cwd().resolve()
    try:
        if args.command == 'init':
            done = init.run(root)
        elif args.command == 'update':
            done = sync.run(root, mode='update', force=args.force)
        elif args.check:
            problems = sync.check(root)
            for line in problems:
                print(redact(line), file=sys.stderr)
            return 1 if problems else 0
        else:
            mode = 'frozen' if args.frozen else 'sync'
            done = sync.run(root, mode=mode, force=args.force)
    except TotieError as exc:
        print(f'totie: {redact(str(exc))}', file=sys.stderr)
        return 1
    print('\n'.join(done) if done else 'up to date')
    return 0
