"""Totie command line for sync common files."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version('totie')
except PackageNotFoundError:  # running from a source tree
    __version__ = '0.0.0'
