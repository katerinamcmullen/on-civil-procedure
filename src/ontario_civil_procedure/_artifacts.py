"""Shared identities and canonical encoding for generated release artifacts."""

from __future__ import annotations

import hashlib
import json
import unicodedata
from pathlib import Path
from typing import Any

RELEASE_JSON_VERSION = "release-json-v4"
ARTIFACT_MANIFEST_VERSION = "artifact-manifest-v1"
REGISTRY_SCHEMA_VERSION = "registry-schema-v4"
SEARCH_PROFILE_VERSION = "search-profile-v10"
SEARCH_TOKENIZER = "porter unicode61 remove_diacritics 2"


class CanonicalJsonError(ValueError):
    """A file is not one canonical UTF-8 JSON object."""


def canonical_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        allow_nan=False,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def canonical_text(value: object) -> str:
    return canonical_bytes(value).decode("utf-8")


def read_canonical_json(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
        value = json.loads(raw)
        if not isinstance(value, dict) or canonical_bytes(value) != raw:
            raise CanonicalJsonError("expected one canonical JSON object")
    except (OSError, TypeError, ValueError, UnicodeError) as error:
        if isinstance(error, CanonicalJsonError):
            raise
        raise CanonicalJsonError("expected one canonical JSON object") from error
    return value


def digest(value: bytes) -> str:
    return "sha256:" + hashlib.sha256(value).hexdigest()


def file_digest(path: Path) -> str:
    return digest(path.read_bytes())


def text_sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize_search(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())
