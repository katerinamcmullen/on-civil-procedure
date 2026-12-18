"""Atomic, no-replace publication of a completed filesystem path."""

from __future__ import annotations

import ctypes
import errno
import os
import sys
from pathlib import Path

_AT_FDCWD = -100
_RENAME_NOREPLACE = 1
_RENAME_EXCL = 0x00000004


def publish_directory(source: Path, destination: Path) -> None:
    """Atomically rename one directory, refusing an existing destination."""

    publish_path(source, destination)


def publish_path(source: Path, destination: Path) -> None:
    """Atomically rename one filesystem path, refusing an existing destination."""

    if sys.platform == "darwin":
        _rename_darwin(source, destination)
    elif sys.platform.startswith("linux"):
        _rename_linux(source, destination)
    elif os.name == "nt":
        os.rename(source, destination)
    else:
        raise OSError(
            errno.ENOTSUP,
            "atomic no-replace publication is unsupported",
            destination,
        )


def _rename_darwin(source: Path, destination: Path) -> None:
    library = ctypes.CDLL(None, use_errno=True)
    try:
        rename = library.renamex_np
    except AttributeError as error:
        raise OSError(errno.ENOSYS, "renamex_np is unavailable", destination) from error
    rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    result = rename(os.fsencode(source), os.fsencode(destination), _RENAME_EXCL)
    _raise_rename_error(result, destination)


def _rename_linux(source: Path, destination: Path) -> None:
    library = ctypes.CDLL(None, use_errno=True)
    try:
        rename = library.renameat2
    except AttributeError as error:
        raise OSError(errno.ENOSYS, "renameat2 is unavailable", destination) from error
    rename.argtypes = [
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_uint,
    ]
    rename.restype = ctypes.c_int
    result = rename(
        _AT_FDCWD,
        os.fsencode(source),
        _AT_FDCWD,
        os.fsencode(destination),
        _RENAME_NOREPLACE,
    )
    _raise_rename_error(result, destination)


def _raise_rename_error(result: int, destination: Path) -> None:
    if result == 0:
        return
    error_number = ctypes.get_errno()
    if error_number == errno.EEXIST:
        raise FileExistsError(
            error_number,
            os.strerror(error_number),
            destination,
        )
    raise OSError(error_number, os.strerror(error_number), destination)
