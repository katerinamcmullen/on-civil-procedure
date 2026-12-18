"""Validate and open one matching generated registry artifact set."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Any

from pydantic import BaseModel, ValidationError

from ._artifacts import (
    ARTIFACT_MANIFEST_VERSION,
    REGISTRY_SCHEMA_VERSION,
    RELEASE_JSON_VERSION,
    SEARCH_PROFILE_VERSION,
    CanonicalJsonError,
    canonical_bytes,
    digest,
    file_digest,
    read_canonical_json,
)
from ._record_types import RECORD_MODELS
from ._registry_database import (
    RegistryDatabaseError,
    logical_registry_value,
    validate_registry_storage,
)
from .model import (
    CoverageStatus,
    IssueRoom,
    ReleaseManifest,
    VerificationStatus,
    VerifiedRecord,
)


class RegistryIntegrityFailure(StrEnum):
    """Stable reasons an immutable registry is refused."""

    MISSING_ARTIFACT = "missing_artifact"
    MANIFEST_INVALID = "manifest_invalid"
    UNSUPPORTED_VERSION = "unsupported_version"
    DIGEST_MISMATCH = "digest_mismatch"
    DATABASE_INVALID = "database_invalid"
    RECORD_INVALID = "record_invalid"


class RegistryIntegrityError(RuntimeError):
    """A generated artifact set is incomplete or inconsistent."""

    def __init__(self, reason: RegistryIntegrityFailure, message: str):
        self.reason = reason
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class OpenedRegistry:
    connection: sqlite3.Connection
    release_id: str
    jurisdiction: str
    release_digest: str
    registry_logical_digest: str


def open_registry(directory: str | Path) -> OpenedRegistry:
    root = Path(directory)
    release_path = root / "release.json"
    manifest_path = root / "manifest.json"
    registry_path = root / "registry.sqlite3"
    for path in (release_path, manifest_path, registry_path):
        if path.is_symlink() or not path.is_file():
            raise RegistryIntegrityError(
                RegistryIntegrityFailure.MISSING_ARTIFACT,
                f"required release artifact is missing: {path.name}",
            )

    manifest = _read_canonical_json(
        manifest_path,
        RegistryIntegrityFailure.MANIFEST_INVALID,
    )
    _validate_artifact_manifest(manifest)
    _validate_versions(manifest)
    release_digest = _manifest_text(manifest, "release_digest")
    registry_file_digest = _manifest_text(manifest, "registry_file_sha256")
    registry_logical_digest = _manifest_text(manifest, "registry_logical_digest")
    if file_digest(release_path) != release_digest:
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.DIGEST_MISMATCH,
            "release.json does not match its manifest digest",
        )
    if file_digest(registry_path) != registry_file_digest:
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.DIGEST_MISMATCH,
            "registry.sqlite3 does not match its manifest digest",
        )

    release = _read_canonical_json(
        release_path,
        RegistryIntegrityFailure.RECORD_INVALID,
    )
    if release.get("schema_version") != RELEASE_JSON_VERSION:
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.UNSUPPORTED_VERSION,
            "release JSON version is not supported",
        )
    source_manifest = _validate_release_manifest(release)
    release_id = _manifest_text(manifest, "release_id")
    if source_manifest.release_id != release_id:
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.DIGEST_MISMATCH,
            "release identity does not match the artifact manifest",
        )

    uri = f"{registry_path.resolve().as_uri()}?mode=ro&immutable=1"
    connection: sqlite3.Connection | None = None
    try:
        connection = sqlite3.connect(uri, uri=True)
        _validate_database(
            connection,
            manifest=manifest,
            release=release,
            release_id=release_id,
            release_digest=release_digest,
            registry_logical_digest=registry_logical_digest,
        )
        connection.execute("PRAGMA query_only = ON")
    except RegistryIntegrityError:
        if connection is not None:
            connection.close()
        raise
    except (OSError, sqlite3.Error) as error:
        if connection is not None:
            connection.close()
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.DATABASE_INVALID,
            "SQLite registry could not be validated",
        ) from error
    assert connection is not None
    return OpenedRegistry(
        connection=connection,
        release_id=release_id,
        jurisdiction=source_manifest.jurisdiction,
        release_digest=release_digest,
        registry_logical_digest=registry_logical_digest,
    )


def payload_object(value: object) -> dict[str, Any]:
    parsed = json.loads(value) if isinstance(value, str) else value
    if not isinstance(parsed, dict):
        raise ValueError("record payload must be a JSON object")
    return parsed


def record_model(
    record_kind: str,
    record_id: str,
    payload: dict[str, Any],
) -> BaseModel:
    try:
        model_type, id_field = RECORD_MODELS[record_kind]
    except KeyError as error:
        raise ValueError("unknown record kind") from error
    if id_field in payload:
        raise ValueError("record payload repeats its editorial id")
    return model_type.model_validate({**payload, id_field: record_id})


def _read_canonical_json(
    path: Path,
    failure: RegistryIntegrityFailure,
) -> dict[str, Any]:
    try:
        return read_canonical_json(path)
    except CanonicalJsonError as error:
        raise RegistryIntegrityError(
            failure,
            f"{path.name} is not a canonical JSON object",
        ) from error


def _validate_versions(manifest: dict[str, Any]) -> None:
    expected = {
        "schema_version": ARTIFACT_MANIFEST_VERSION,
        "release_json_version": RELEASE_JSON_VERSION,
        "registry_schema_version": REGISTRY_SCHEMA_VERSION,
        "search_profile_version": SEARCH_PROFILE_VERSION,
    }
    if any(manifest.get(key) != value for key, value in expected.items()):
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.UNSUPPORTED_VERSION,
            "artifact versions are not supported",
        )


def _validate_artifact_manifest(manifest: dict[str, Any]) -> None:
    expected_keys = {
        "schema_version",
        "release_json_version",
        "registry_schema_version",
        "search_profile_version",
        "release_id",
        "release_digest",
        "registry_logical_digest",
        "registry_file_sha256",
        "sources",
        "records",
        "verification_counts",
        "issue_coverage_counts",
    }
    if set(manifest) != expected_keys:
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.MANIFEST_INVALID,
            "artifact manifest fields are invalid",
        )
    text_fields = (
        "schema_version",
        "release_json_version",
        "registry_schema_version",
        "search_profile_version",
        "release_id",
    )
    if any(not isinstance(manifest.get(field), str) for field in text_fields):
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.MANIFEST_INVALID,
            "artifact manifest text fields are invalid",
        )
    digest_fields = (
        "release_digest",
        "registry_logical_digest",
        "registry_file_sha256",
    )
    if any(not _is_sha256(manifest.get(field)) for field in digest_fields):
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.MANIFEST_INVALID,
            "artifact manifest digests are invalid",
        )
    if not isinstance(manifest.get("records"), list) or not all(
        isinstance(manifest.get(field), dict)
        for field in ("verification_counts", "issue_coverage_counts")
    ):
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.MANIFEST_INVALID,
            "artifact manifest record summaries are invalid",
        )

    sources = manifest.get("sources")
    if not isinstance(sources, list) or not sources:
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.MANIFEST_INVALID,
            "artifact manifest sources are invalid",
        )
    paths: list[str] = []
    for source in sources:
        if not isinstance(source, dict) or set(source) != {"path", "sha256"}:
            raise RegistryIntegrityError(
                RegistryIntegrityFailure.MANIFEST_INVALID,
                "artifact manifest source entry is invalid",
            )
        path_text = source.get("path")
        if not isinstance(path_text, str) or not _is_safe_source_path(path_text):
            raise RegistryIntegrityError(
                RegistryIntegrityFailure.MANIFEST_INVALID,
                "artifact manifest source path is invalid",
            )
        if not _is_sha256(source.get("sha256")):
            raise RegistryIntegrityError(
                RegistryIntegrityFailure.MANIFEST_INVALID,
                "artifact manifest source digest is invalid",
            )
        paths.append(path_text)
    if paths != sorted(set(paths)):
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.MANIFEST_INVALID,
            "artifact manifest source paths are not canonical",
        )


def _is_safe_source_path(value: str) -> bool:
    path = PurePosixPath(value)
    return (
        bool(value)
        and "\\" not in value
        and not path.is_absolute()
        and path.as_posix() == value
        and ".." not in path.parts
        and path.suffix == ".yaml"
    )


def _is_sha256(value: object) -> bool:
    return (
        isinstance(value, str)
        and value.startswith("sha256:")
        and len(value) == 71
        and all(character in "0123456789abcdef" for character in value[7:])
    )


def _manifest_text(manifest: dict[str, Any], key: str) -> str:
    value = manifest.get(key)
    if not isinstance(value, str):
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.MANIFEST_INVALID,
            f"artifact manifest field is invalid: {key}",
        )
    return value


def _validate_release_manifest(release: dict[str, Any]) -> ReleaseManifest:
    try:
        return ReleaseManifest.model_validate(release["release"])
    except (KeyError, ValidationError) as error:
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.RECORD_INVALID,
            "release metadata is invalid",
        ) from error


def _validate_database(
    connection: sqlite3.Connection,
    *,
    manifest: dict[str, Any],
    release: dict[str, Any],
    release_id: str,
    release_digest: str,
    registry_logical_digest: str,
) -> None:
    try:
        validate_registry_storage(connection)
    except RegistryDatabaseError as error:
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.DATABASE_INVALID,
            str(error),
        ) from error
    metadata = dict(connection.execute("SELECT key, value FROM metadata"))
    expected_metadata = {
        "release_id": release_id,
        "release_json_version": RELEASE_JSON_VERSION,
        "release_digest": release_digest,
        "registry_schema_version": REGISTRY_SCHEMA_VERSION,
        "search_profile_version": SEARCH_PROFILE_VERSION,
        "registry_logical_digest": registry_logical_digest,
    }
    if {
        key: metadata.get(key)
        for key in (
            "release_json_version",
            "registry_schema_version",
            "search_profile_version",
        )
    } != {
        key: expected_metadata[key]
        for key in (
            "release_json_version",
            "registry_schema_version",
            "search_profile_version",
        )
    }:
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.UNSUPPORTED_VERSION,
            "SQLite registry versions are not supported",
        )
    if metadata != expected_metadata:
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.DIGEST_MISMATCH,
            "SQLite metadata does not match the artifact manifest",
        )

    logical = logical_registry_value(connection)
    if digest(canonical_bytes(logical)) != registry_logical_digest:
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.DIGEST_MISMATCH,
            "SQLite logical content does not match its digest",
        )
    _validate_records(release, manifest, logical["records"])


def _validate_records(
    release: dict[str, Any],
    manifest: dict[str, Any],
    logical_records: list[dict[str, Any]],
) -> None:
    release_records = release.get("records")
    if not isinstance(release_records, list):
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.RECORD_INVALID,
            "release records are missing",
        )
    reconstructed_release: list[dict[str, Any]] = []
    verification_counts: Counter[str] = Counter()
    coverage_counts: Counter[str] = Counter()
    for record in logical_records:
        kind = record["record_kind"]
        record_id = record["record_id"]
        try:
            payload = payload_object(record["payload_json"])
            if record["payload_json"] != canonical_bytes(payload).decode("utf-8"):
                raise ValueError("payload JSON is not canonical")
            model = record_model(kind, record_id, payload)
            if not isinstance(model, VerifiedRecord):
                raise ValueError("record is not verification-aware")
            if str(model.verification_status) != record["verification_status"]:
                raise ValueError("verification status mismatch")
            record_coverage = (
                model.coverage.value if isinstance(model, IssueRoom) else None
            )
            if record_coverage != record["coverage_status"]:
                raise ValueError("coverage status mismatch")
            identity = {
                "record_kind": kind,
                "record_id": record_id,
                "payload": payload,
            }
            if record["content_id"] != digest(canonical_bytes(identity)):
                raise ValueError("content id mismatch")
        except (KeyError, TypeError, ValidationError, ValueError) as error:
            raise RegistryIntegrityError(
                RegistryIntegrityFailure.RECORD_INVALID,
                "a stored registry record is invalid",
            ) from error
        reconstructed_release.append(
            {
                "record_kind": kind,
                "record_id": record_id,
                "content_id": record["content_id"],
                "payload": payload,
            }
        )
        verification_counts[record["verification_status"]] += 1
        if record["coverage_status"] is not None:
            coverage_counts[record["coverage_status"]] += 1

    if reconstructed_release != release_records:
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.DIGEST_MISMATCH,
            "release JSON and SQLite records do not match",
        )
    manifest_records = [
        {
            "record_kind": record["record_kind"],
            "record_id": record["record_id"],
            "content_id": record["content_id"],
        }
        for record in reconstructed_release
    ]
    if manifest.get("records") != manifest_records:
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.DIGEST_MISMATCH,
            "artifact manifest and registry record identities do not match",
        )
    expected_verification = {
        status.value: verification_counts[status.value] for status in VerificationStatus
    }
    expected_coverage_counts = {
        status.value: coverage_counts[status.value] for status in CoverageStatus
    }
    if manifest.get("verification_counts") != expected_verification:
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.DIGEST_MISMATCH,
            "artifact verification counts do not match registry records",
        )
    if manifest.get("issue_coverage_counts") != expected_coverage_counts:
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.DIGEST_MISMATCH,
            "artifact coverage counts do not match registry records",
        )
