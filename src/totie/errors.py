"""Every error totie raises on purpose; the CLI prints them and exits 1."""


class TotieError(Exception):
    """Base of all expected failures."""


class ConfigError(TotieError):
    """`totie.toml` is missing or invalid."""


class SecurityError(TotieError):
    """A path, URL or tree entry that totie refuses to touch."""


class FetchError(TotieError):
    """A remote file or repository could not be fetched within limits."""


class IntegrityError(TotieError):
    """Disk, lock and config disagree, or a hash does not match."""
