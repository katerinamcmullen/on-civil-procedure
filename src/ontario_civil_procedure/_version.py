"""Resolve the installed engine version from package metadata."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

_DISTRIBUTION = "ontario-civil-procedure"
_UNINSTALLED_VERSION = "0+unknown"


def software_version() -> str:
    """Return installed metadata, or an explicit source-only fallback."""

    try:
        return version(_DISTRIBUTION)
    except PackageNotFoundError:
        return _UNINSTALLED_VERSION
