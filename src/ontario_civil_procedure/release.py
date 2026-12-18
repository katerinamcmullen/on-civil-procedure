"""Build immutable release artifacts from accepted Git-authored records."""

from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
from collections import Counter
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from ._artifacts import (
    ARTIFACT_MANIFEST_VERSION,
    REGISTRY_SCHEMA_VERSION,
    RELEASE_JSON_VERSION,
    SEARCH_PROFILE_VERSION,
    canonical_bytes,
    digest,
    file_digest,
)
from ._publication import publish_directory
from ._registry_database import (
    AuthorityProvision,
    Fts5Unavailable,
    IssueEdge,
    PropositionAnchor,
    RegistryDatabaseError,
    RegistryProjection,
    ReleaseRecord,
    SearchDocument,
    write_registry,
)
from ._release_records import release_records
from .compiler import ReleaseCompilationError, compile_release
from .model import (
    CompiledRelease,
    CoverageStatus,
    PalaceRelation,
    VerificationStatus,
)
from .registry import Registry, RegistryIntegrityError


class ReleaseBuildFailure(StrEnum):
    """Stable artifact-build failure reasons."""

    DESTINATION_EXISTS = "destination_exists"
    FTS5_UNAVAILABLE = "fts5_unavailable"
    ARTIFACT_INVALID = "artifact_invalid"
    PUBLICATION_FAILED = "publication_failed"


class ReleaseBuildError(RuntimeError):
    """An artifact could not be created or published."""

    def __init__(self, reason: ReleaseBuildFailure, message: str):
        self.reason = reason
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class ReleaseArtifacts:
    """Paths and logical identities for one published release."""

    directory: Path
    release_json: Path
    manifest_json: Path
    registry_sqlite: Path
    release_id: str
    release_digest: str
    registry_logical_digest: str


def build_release(
    source_dir: str | Path,
    output_dir: str | Path,
) -> ReleaseArtifacts:
    """Compile, validate, and atomically publish one immutable release."""

    source = Path(source_dir)
    destination = Path(output_dir)
    if os.path.lexists(destination):
        raise ReleaseBuildError(
            ReleaseBuildFailure.DESTINATION_EXISTS,
            "release destination already exists",
        )
    if not destination.parent.is_dir():
        raise ReleaseBuildError(
            ReleaseBuildFailure.PUBLICATION_FAILED,
            "release destination parent is not an existing directory",
        )
    if not source.exists() or not source.is_dir():
        compile_release(source)
        raise AssertionError("compile_release accepted an invalid source path")

    try:
        with tempfile.TemporaryDirectory(
            prefix=f".{destination.name}.source-",
        ) as snapshot_root:
            snapshot = Path(snapshot_root) / "source"
            shutil.copytree(source, snapshot, symlinks=True)
            sources = _source_manifest(snapshot)
            compiled = compile_release(snapshot)
            records = release_records(compiled)
            release_value = {
                "schema_version": RELEASE_JSON_VERSION,
                "release": compiled.manifest.model_dump(mode="json"),
                "records": [record.release_value() for record in records],
            }
            release_bytes = canonical_bytes(release_value)
            release_digest = digest(release_bytes)
            projection = _registry_projection(compiled, records, release_digest)
            registry_logical_digest = digest(
                canonical_bytes(projection.logical_value())
            )
    except ReleaseCompilationError:
        raise
    except (OSError, TypeError, ValueError) as error:
        raise ReleaseBuildError(
            ReleaseBuildFailure.ARTIFACT_INVALID,
            "release content could not be represented canonically",
        ) from error

    temporary: Path | None = None
    try:
        temporary = Path(
            tempfile.mkdtemp(
                prefix=f".{destination.name}.building-",
                dir=destination.parent,
            )
        )
        release_path = temporary / "release.json"
        registry_path = temporary / "registry.sqlite3"
        manifest_path = temporary / "manifest.json"
        release_path.write_bytes(release_bytes)
        write_registry(registry_path, projection, registry_logical_digest)
        registry_file_digest = file_digest(registry_path)
        manifest_value = _artifact_manifest(
            compiled=compiled,
            records=records,
            sources=sources,
            release_digest=release_digest,
            registry_logical_digest=registry_logical_digest,
            registry_file_digest=registry_file_digest,
        )
        manifest_path.write_bytes(canonical_bytes(manifest_value))
        with Registry.open(temporary) as generated:
            if (
                generated.release_id != compiled.manifest.release_id
                or generated.release_digest != release_digest
                or generated.registry_logical_digest != registry_logical_digest
            ):
                raise ValueError("generated release identities do not match")
        if any(
            Path(f"{registry_path}{suffix}").exists()
            for suffix in ("-journal", "-shm", "-wal")
        ):
            raise ValueError("registry generated a SQLite sidecar")
        publish_directory(temporary, destination)
        temporary = None
    except ReleaseBuildError:
        raise
    except Fts5Unavailable as error:
        raise ReleaseBuildError(
            ReleaseBuildFailure.FTS5_UNAVAILABLE,
            "SQLite FTS5 support is required to build a release",
        ) from error
    except RegistryDatabaseError as error:
        raise ReleaseBuildError(
            ReleaseBuildFailure.ARTIFACT_INVALID,
            "generated SQLite registry failed validation",
        ) from error
    except RegistryIntegrityError as error:
        raise ReleaseBuildError(
            ReleaseBuildFailure.ARTIFACT_INVALID,
            "generated release artifacts failed runtime acceptance",
        ) from error
    except FileExistsError as error:
        raise ReleaseBuildError(
            ReleaseBuildFailure.DESTINATION_EXISTS,
            "release destination already exists",
        ) from error
    except OSError as error:
        raise ReleaseBuildError(
            ReleaseBuildFailure.PUBLICATION_FAILED,
            "release artifacts could not be published",
        ) from error
    except (sqlite3.Error, TypeError, ValueError) as error:
        raise ReleaseBuildError(
            ReleaseBuildFailure.ARTIFACT_INVALID,
            "generated release artifacts failed validation",
        ) from error
    finally:
        if temporary is not None and temporary.exists():
            shutil.rmtree(temporary)

    return ReleaseArtifacts(
        directory=destination,
        release_json=destination / "release.json",
        manifest_json=destination / "manifest.json",
        registry_sqlite=destination / "registry.sqlite3",
        release_id=compiled.manifest.release_id,
        release_digest=release_digest,
        registry_logical_digest=registry_logical_digest,
    )


def _registry_projection(
    compiled: CompiledRelease,
    records: tuple[ReleaseRecord, ...],
    release_digest: str,
) -> RegistryProjection:
    metadata = tuple(
        sorted(
            (
                ("release_id", compiled.manifest.release_id),
                ("release_json_version", RELEASE_JSON_VERSION),
                ("release_digest", release_digest),
                ("registry_schema_version", REGISTRY_SCHEMA_VERSION),
                ("search_profile_version", SEARCH_PROFILE_VERSION),
            )
        )
    )
    edges = _issue_edges(compiled)
    authority_provisions = tuple(
        AuthorityProvision(
            authority_id=authority.authority_id,
            provision_id=provision.provision_id,
            ordinal=ordinal,
            parent_provision_id=provision.parent_provision_id,
            catalog_rule_number=(
                provision.catalog.rule_number if provision.catalog is not None else None
            ),
        )
        for authority in compiled.authorities
        for ordinal, provision in enumerate(authority.provisions)
    )
    proposition_anchors = tuple(
        PropositionAnchor(
            proposition_id=proposition.proposition_id,
            anchor_ordinal=ordinal,
            provision_id=anchor.provision_id,
        )
        for proposition in compiled.propositions
        for ordinal, anchor in enumerate(proposition.authority_refs)
        if anchor.provision_id is not None
    )
    search_documents = tuple(
        SearchDocument(
            rowid=rowid,
            record_kind=record.record_kind,
            record_id=record.record_id,
            display_label=record.display_label,
            primary_text=record.primary_text,
            aliases_text=record.aliases_text,
            cues_text=record.cues_text,
            context_text=record.context_text,
        )
        for rowid, record in enumerate(
            (record for record in records if record.searchable),
            start=1,
        )
    )
    return RegistryProjection(
        metadata=metadata,
        records=records,
        authority_provisions=authority_provisions,
        proposition_anchors=proposition_anchors,
        issue_edges=edges,
        search_documents=search_documents,
    )


def _issue_edges(compiled: CompiledRelease) -> tuple[IssueEdge, ...]:
    """Project authored graph edges plus canonical record memberships."""

    by_issue = {
        issue.issue_id: [
            IssueEdge(
                source_issue_id=issue.issue_id,
                source_ordinal=ordinal,
                relation=edge.relation.value,
                target_kind=edge.target_kind.value,
                target_id=edge.target_id,
            )
            for ordinal, edge in enumerate(issue.edges)
        ]
        for issue in compiled.issues
    }
    for proposition in compiled.propositions:
        for issue_id in proposition.issue_ids:
            edges = by_issue[issue_id]
            edges.append(
                IssueEdge(
                    source_issue_id=issue_id,
                    source_ordinal=len(edges),
                    relation=PalaceRelation.SUPPORTED_BY.value,
                    target_kind="proposition",
                    target_id=proposition.proposition_id,
                )
            )
    for form in compiled.forms:
        for issue_id in form.issue_ids:
            edges = by_issue[issue_id]
            edges.append(
                IssueEdge(
                    source_issue_id=issue_id,
                    source_ordinal=len(edges),
                    relation=PalaceRelation.USES_FORM.value,
                    target_kind="form",
                    target_id=form.form_id,
                )
            )
    return tuple(edge for issue in compiled.issues for edge in by_issue[issue.issue_id])


def _artifact_manifest(
    *,
    compiled: CompiledRelease,
    records: tuple[ReleaseRecord, ...],
    sources: tuple[dict[str, str], ...],
    release_digest: str,
    registry_logical_digest: str,
    registry_file_digest: str,
) -> dict[str, Any]:
    verification_counts = Counter(record.verification_status for record in records)
    coverage_counts = Counter(
        record.coverage_status
        for record in records
        if record.coverage_status is not None
    )
    return {
        "schema_version": ARTIFACT_MANIFEST_VERSION,
        "release_json_version": RELEASE_JSON_VERSION,
        "registry_schema_version": REGISTRY_SCHEMA_VERSION,
        "search_profile_version": SEARCH_PROFILE_VERSION,
        "release_id": compiled.manifest.release_id,
        "release_digest": release_digest,
        "registry_logical_digest": registry_logical_digest,
        "registry_file_sha256": registry_file_digest,
        "sources": list(sources),
        "records": [
            {
                "record_kind": record.record_kind,
                "record_id": record.record_id,
                "content_id": record.content_id,
            }
            for record in records
        ],
        "verification_counts": {
            status.value: verification_counts[status.value]
            for status in VerificationStatus
        },
        "issue_coverage_counts": {
            status.value: coverage_counts[status.value] for status in CoverageStatus
        },
    }


def _source_manifest(source: Path) -> tuple[dict[str, str], ...]:
    return tuple(
        {
            "path": path.relative_to(source).as_posix(),
            "sha256": file_digest(path),
        }
        for path in sorted(source.rglob("*.yaml"))
    )
