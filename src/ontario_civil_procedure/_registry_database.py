"""SQLite persistence and integrity checks for generated registries."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ._artifacts import SEARCH_TOKENIZER, canonical_text
from ._record_types import RECORD_KIND_ORDER

APPLICATION_ID = 0x4F435052
USER_VERSION = 3

_SCHEMA_SQL = f"""
CREATE TABLE metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE records (
    record_kind TEXT NOT NULL,
    record_id TEXT NOT NULL,
    content_id TEXT NOT NULL,
    verification_status TEXT NOT NULL,
    coverage_status TEXT,
    payload_json TEXT NOT NULL,
    PRIMARY KEY (record_kind, record_id)
) WITHOUT ROWID;

CREATE TABLE authority_provisions (
    authority_kind TEXT NOT NULL DEFAULT 'authority'
        CHECK (authority_kind = 'authority'),
    authority_id TEXT NOT NULL,
    provision_kind TEXT NOT NULL DEFAULT 'provision'
        CHECK (provision_kind = 'provision'),
    provision_id TEXT NOT NULL UNIQUE,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
    parent_provision_id TEXT,
    catalog_rule_number TEXT,
    PRIMARY KEY (authority_id, ordinal),
    FOREIGN KEY (authority_kind, authority_id)
        REFERENCES records (record_kind, record_id),
    FOREIGN KEY (provision_kind, provision_id)
        REFERENCES records (record_kind, record_id),
    FOREIGN KEY (parent_provision_id)
        REFERENCES authority_provisions (provision_id)
) WITHOUT ROWID;

CREATE INDEX authority_provisions_by_parent
    ON authority_provisions (parent_provision_id);

CREATE INDEX authority_provisions_by_rule
    ON authority_provisions (authority_id, catalog_rule_number, ordinal);

CREATE TABLE proposition_anchors (
    proposition_kind TEXT NOT NULL DEFAULT 'proposition'
        CHECK (proposition_kind = 'proposition'),
    proposition_id TEXT NOT NULL,
    anchor_ordinal INTEGER NOT NULL CHECK (anchor_ordinal >= 0),
    provision_kind TEXT NOT NULL DEFAULT 'provision'
        CHECK (provision_kind = 'provision'),
    provision_id TEXT NOT NULL,
    PRIMARY KEY (proposition_id, anchor_ordinal),
    FOREIGN KEY (proposition_kind, proposition_id)
        REFERENCES records (record_kind, record_id),
    FOREIGN KEY (provision_kind, provision_id)
        REFERENCES records (record_kind, record_id),
    FOREIGN KEY (provision_id)
        REFERENCES authority_provisions (provision_id)
) WITHOUT ROWID;

CREATE INDEX proposition_anchors_by_provision
    ON proposition_anchors (provision_id);

CREATE TABLE issue_edges (
    source_kind TEXT NOT NULL DEFAULT 'issue'
        CHECK (source_kind = 'issue'),
    source_issue_id TEXT NOT NULL,
    source_ordinal INTEGER NOT NULL CHECK (source_ordinal >= 0),
    relation TEXT NOT NULL,
    target_kind TEXT NOT NULL,
    target_id TEXT NOT NULL,
    PRIMARY KEY (source_issue_id, source_ordinal),
    FOREIGN KEY (source_kind, source_issue_id)
        REFERENCES records (record_kind, record_id),
    FOREIGN KEY (target_kind, target_id)
        REFERENCES records (record_kind, record_id)
) WITHOUT ROWID;

CREATE TABLE search_documents (
    rowid INTEGER PRIMARY KEY,
    record_kind TEXT NOT NULL,
    record_id TEXT NOT NULL,
    display_label TEXT NOT NULL,
    primary_text TEXT NOT NULL,
    aliases_text TEXT NOT NULL,
    cues_text TEXT NOT NULL,
    context_text TEXT NOT NULL,
    UNIQUE (record_kind, record_id),
    FOREIGN KEY (record_kind, record_id)
        REFERENCES records (record_kind, record_id)
);

CREATE VIRTUAL TABLE search_fts USING fts5(
    primary_text,
    aliases_text,
    cues_text,
    context_text,
    content='search_documents',
    content_rowid='rowid',
    tokenize='{SEARCH_TOKENIZER}'
);
"""

_OWNED_SCHEMA_NAMES = frozenset(
    {
        "metadata",
        "records",
        "authority_provisions",
        "authority_provisions_by_parent",
        "authority_provisions_by_rule",
        "proposition_anchors",
        "proposition_anchors_by_provision",
        "issue_edges",
        "search_documents",
        "search_fts",
    }
)


class Fts5Unavailable(RuntimeError):
    """The active SQLite runtime cannot build the required search index."""


class RegistryDatabaseError(RuntimeError):
    """SQLite storage does not implement the versioned registry projection."""


@dataclass(frozen=True, slots=True)
class ReleaseRecord:
    record_kind: str
    record_id: str
    content_id: str
    payload: dict[str, Any]
    verification_status: str
    coverage_status: str | None
    display_label: str
    primary_text: str
    aliases_text: str
    cues_text: str
    context_text: str
    searchable: bool = True

    def release_value(self) -> dict[str, Any]:
        return {
            "record_kind": self.record_kind,
            "record_id": self.record_id,
            "content_id": self.content_id,
            "payload": self.payload,
        }

    def registry_value(self) -> dict[str, Any]:
        return {
            "record_kind": self.record_kind,
            "record_id": self.record_id,
            "content_id": self.content_id,
            "verification_status": self.verification_status,
            "coverage_status": self.coverage_status,
            "payload_json": canonical_text(self.payload),
        }


@dataclass(frozen=True, slots=True)
class IssueEdge:
    source_issue_id: str
    source_ordinal: int
    relation: str
    target_kind: str
    target_id: str

    def logical_value(self) -> dict[str, str | int]:
        return {
            "source_issue_id": self.source_issue_id,
            "source_ordinal": self.source_ordinal,
            "relation": self.relation,
            "target_kind": self.target_kind,
            "target_id": self.target_id,
        }


@dataclass(frozen=True, slots=True)
class AuthorityProvision:
    authority_id: str
    provision_id: str
    ordinal: int
    parent_provision_id: str | None
    catalog_rule_number: str | None

    def logical_value(self) -> dict[str, str | int | None]:
        return {
            "authority_id": self.authority_id,
            "provision_id": self.provision_id,
            "ordinal": self.ordinal,
            "parent_provision_id": self.parent_provision_id,
            "catalog_rule_number": self.catalog_rule_number,
        }


@dataclass(frozen=True, slots=True)
class PropositionAnchor:
    proposition_id: str
    anchor_ordinal: int
    provision_id: str

    def logical_value(self) -> dict[str, str | int]:
        return {
            "proposition_id": self.proposition_id,
            "anchor_ordinal": self.anchor_ordinal,
            "provision_id": self.provision_id,
        }


@dataclass(frozen=True, slots=True)
class SearchDocument:
    rowid: int
    record_kind: str
    record_id: str
    display_label: str
    primary_text: str
    aliases_text: str
    cues_text: str
    context_text: str

    def logical_value(self) -> dict[str, str | int]:
        return {
            "rowid": self.rowid,
            "record_kind": self.record_kind,
            "record_id": self.record_id,
            "display_label": self.display_label,
            "primary_text": self.primary_text,
            "aliases_text": self.aliases_text,
            "cues_text": self.cues_text,
            "context_text": self.context_text,
        }


@dataclass(frozen=True, slots=True)
class RegistryProjection:
    metadata: tuple[tuple[str, str], ...]
    records: tuple[ReleaseRecord, ...]
    authority_provisions: tuple[AuthorityProvision, ...]
    proposition_anchors: tuple[PropositionAnchor, ...]
    issue_edges: tuple[IssueEdge, ...]
    search_documents: tuple[SearchDocument, ...]

    def logical_value(self) -> dict[str, Any]:
        return {
            "metadata": [{"key": key, "value": value} for key, value in self.metadata],
            "records": [record.registry_value() for record in self.records],
            "authority_provisions": [
                relation.logical_value() for relation in self.authority_provisions
            ],
            "proposition_anchors": [
                anchor.logical_value() for anchor in self.proposition_anchors
            ],
            "issue_edges": [edge.logical_value() for edge in self.issue_edges],
            "search_documents": [
                document.logical_value() for document in self.search_documents
            ],
        }


def write_registry(
    path: Path,
    projection: RegistryProjection,
    registry_logical_digest: str,
) -> None:
    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = DELETE")
        connection.execute("PRAGMA synchronous = FULL")
        _create_schema(connection)
        metadata = (
            *projection.metadata,
            ("registry_logical_digest", registry_logical_digest),
        )
        connection.executemany(
            "INSERT INTO metadata (key, value) VALUES (?, ?)",
            sorted(metadata),
        )
        connection.executemany(
            """
            INSERT INTO records (
                record_kind,
                record_id,
                content_id,
                verification_status,
                coverage_status,
                payload_json
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                (
                    record.record_kind,
                    record.record_id,
                    record.content_id,
                    record.verification_status,
                    record.coverage_status,
                    canonical_text(record.payload),
                )
                for record in projection.records
            ),
        )
        connection.executemany(
            """
            INSERT INTO authority_provisions (
                authority_id,
                provision_id,
                ordinal,
                parent_provision_id,
                catalog_rule_number
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                (
                    relation.authority_id,
                    relation.provision_id,
                    relation.ordinal,
                    relation.parent_provision_id,
                    relation.catalog_rule_number,
                )
                for relation in projection.authority_provisions
            ),
        )
        connection.executemany(
            """
            INSERT INTO proposition_anchors (
                proposition_id,
                anchor_ordinal,
                provision_id
            ) VALUES (?, ?, ?)
            """,
            (
                (
                    anchor.proposition_id,
                    anchor.anchor_ordinal,
                    anchor.provision_id,
                )
                for anchor in projection.proposition_anchors
            ),
        )
        connection.executemany(
            """
            INSERT INTO issue_edges (
                source_issue_id,
                source_ordinal,
                relation,
                target_kind,
                target_id
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                (
                    edge.source_issue_id,
                    edge.source_ordinal,
                    edge.relation,
                    edge.target_kind,
                    edge.target_id,
                )
                for edge in projection.issue_edges
            ),
        )
        connection.executemany(
            """
            INSERT INTO search_documents (
                rowid,
                record_kind,
                record_id,
                display_label,
                primary_text,
                aliases_text,
                cues_text,
                context_text
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                (
                    document.rowid,
                    document.record_kind,
                    document.record_id,
                    document.display_label,
                    document.primary_text,
                    document.aliases_text,
                    document.cues_text,
                    document.context_text,
                )
                for document in projection.search_documents
            ),
        )
        connection.execute("INSERT INTO search_fts(search_fts) VALUES ('rebuild')")
        connection.execute(
            "INSERT INTO search_fts(search_fts, rank) VALUES ('integrity-check', 1)"
        )
        connection.commit()
        validate_basic_integrity(connection)
    finally:
        connection.close()


def validate_registry_storage(connection: sqlite3.Connection) -> None:
    validate_basic_integrity(connection)
    expected = sqlite3.connect(":memory:")
    try:
        try:
            _create_schema(expected)
        except Fts5Unavailable as error:
            raise RegistryDatabaseError("SQLite FTS5 support is unavailable") from error
        if _schema_identity(connection) != _schema_identity(expected):
            raise RegistryDatabaseError("SQLite registry schema does not match v3")
        try:
            connection.backup(expected)
            expected.execute(
                "INSERT INTO search_fts(search_fts, rank) VALUES ('integrity-check', 1)"
            )
        except sqlite3.Error as error:
            raise RegistryDatabaseError(
                "SQLite search index does not match its documents"
            ) from error
    finally:
        expected.close()


def validate_basic_integrity(connection: sqlite3.Connection) -> None:
    if connection.execute("PRAGMA integrity_check").fetchone() != ("ok",):
        raise RegistryDatabaseError("SQLite integrity check failed")
    if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise RegistryDatabaseError("SQLite registry has dangling relationships")


def logical_registry_value(connection: sqlite3.Connection) -> dict[str, Any]:
    metadata = [
        {"key": key, "value": value}
        for key, value in connection.execute(
            """
            SELECT key, value
            FROM metadata
            WHERE key != 'registry_logical_digest'
            ORDER BY key
            """
        )
    ]
    record_rows = list(
        connection.execute(
            """
            SELECT
                record_kind,
                record_id,
                content_id,
                verification_status,
                coverage_status,
                payload_json
            FROM records
            """
        )
    )
    kind_order = {kind: position for position, kind in enumerate(RECORD_KIND_ORDER)}
    record_rows.sort(key=lambda row: (kind_order.get(row[0], 999), row[1]))
    records = [
        {
            "record_kind": row[0],
            "record_id": row[1],
            "content_id": row[2],
            "verification_status": row[3],
            "coverage_status": row[4],
            "payload_json": row[5],
        }
        for row in record_rows
    ]
    authority_provisions = [
        {
            "authority_id": row[0],
            "provision_id": row[1],
            "ordinal": row[2],
            "parent_provision_id": row[3],
            "catalog_rule_number": row[4],
        }
        for row in connection.execute(
            """
            SELECT
                authority_id,
                provision_id,
                ordinal,
                parent_provision_id,
                catalog_rule_number
            FROM authority_provisions
            ORDER BY authority_id, ordinal
            """
        )
    ]
    proposition_anchors = [
        {
            "proposition_id": row[0],
            "anchor_ordinal": row[1],
            "provision_id": row[2],
        }
        for row in connection.execute(
            """
            SELECT proposition_id, anchor_ordinal, provision_id
            FROM proposition_anchors
            ORDER BY proposition_id, anchor_ordinal
            """
        )
    ]
    issue_edges = [
        {
            "source_issue_id": row[0],
            "source_ordinal": row[1],
            "relation": row[2],
            "target_kind": row[3],
            "target_id": row[4],
        }
        for row in connection.execute(
            """
            SELECT
                source_issue_id,
                source_ordinal,
                relation,
                target_kind,
                target_id
            FROM issue_edges
            ORDER BY source_issue_id, source_ordinal
            """
        )
    ]
    search_documents = [
        {
            "rowid": row[0],
            "record_kind": row[1],
            "record_id": row[2],
            "display_label": row[3],
            "primary_text": row[4],
            "aliases_text": row[5],
            "cues_text": row[6],
            "context_text": row[7],
        }
        for row in connection.execute(
            """
            SELECT
                rowid,
                record_kind,
                record_id,
                display_label,
                primary_text,
                aliases_text,
                cues_text,
                context_text
            FROM search_documents
            ORDER BY rowid
            """
        )
    ]
    return {
        "metadata": metadata,
        "records": records,
        "authority_provisions": authority_provisions,
        "proposition_anchors": proposition_anchors,
        "issue_edges": issue_edges,
        "search_documents": search_documents,
    }


def _create_schema(connection: sqlite3.Connection) -> None:
    connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
    connection.execute(f"PRAGMA user_version = {USER_VERSION}")
    try:
        connection.executescript(_SCHEMA_SQL)
    except sqlite3.OperationalError as error:
        if "fts5" in str(error).casefold():
            raise Fts5Unavailable() from error
        raise


def _schema_identity(connection: sqlite3.Connection) -> tuple[object, ...]:
    application_id = connection.execute("PRAGMA application_id").fetchone()[0]
    user_version = connection.execute("PRAGMA user_version").fetchone()[0]
    objects = tuple(
        connection.execute(
            """
            SELECT type, name, tbl_name
            FROM sqlite_schema
            WHERE name NOT LIKE 'sqlite_%'
            ORDER BY type, name
            """
        )
    )
    owned_sql = tuple(
        (name, " ".join(sql.split()))
        for name, sql in connection.execute(
            f"""
            SELECT name, sql
            FROM sqlite_schema
            WHERE name IN ({", ".join("?" for _ in _OWNED_SCHEMA_NAMES)})
            ORDER BY name
            """,
            tuple(sorted(_OWNED_SCHEMA_NAMES)),
        )
    )
    return application_id, user_version, objects, owned_sql
