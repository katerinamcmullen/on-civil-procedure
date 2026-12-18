"""JSON scalar comparisons used by reviewed conditions."""

from __future__ import annotations

from .model import JsonScalar


def json_scalars_equal(left: JsonScalar, right: JsonScalar) -> bool:
    """Compare JSON scalars without treating booleans as numbers."""

    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left == right
    return left == right
