"""Read an immutable generated registry through typed exact lookups."""

from __future__ import annotations

import sqlite3
from collections.abc import Collection, Mapping
from pathlib import Path
from types import TracebackType
from typing import Any, cast

from pydantic import BaseModel, ValidationError

from ._registry_contracts import AuthorityExcerpt as AuthorityExcerpt
from ._registry_contracts import IssueAttachment as IssueAttachment
from ._registry_contracts import IssueNeighborhood as IssueNeighborhood
from ._registry_contracts import LinkedRecord
from ._registry_contracts import RecordNotFound as RecordNotFound
from ._registry_contracts import RegistryClosedError as RegistryClosedError
from ._registry_contracts import RegistryEdge as RegistryEdge
from ._registry_contracts import RegistryQueryError as RegistryQueryError
from ._registry_contracts import RegistryQueryFailure as RegistryQueryFailure
from ._registry_contracts import RelationDirection as RelationDirection
from ._registry_contracts import SearchHit as SearchHit
from ._registry_contracts import SearchResult as SearchResult
from ._registry_integrity import (
    RegistryIntegrityError as RegistryIntegrityError,
)
from ._registry_integrity import (
    RegistryIntegrityFailure as RegistryIntegrityFailure,
)
from ._registry_integrity import (
    open_registry,
    payload_object,
    record_model,
)
from ._registry_navigation import (
    read_issue_neighborhood,
    read_relation_aware_issue_neighborhood,
)
from ._registry_search import (
    _AuthorityPassageSelection,
    search_authority_provisions,
    search_registry,
)
from ._registry_source_search import _search_registry_sources
from ._rule_structure import canonical_rule_number, is_rule_passage_id
from .model import (
    AuthorityKind,
    AuthorityMetadata,
    CalculationCalendar,
    CatalogRuleGroup,
    DeadlineFormula,
    Form,
    IssueRoom,
    PalaceRelation,
    PremiseCheck,
    Proposition,
    Provision,
    TargetKind,
)


class Registry:
    """One integrity-checked, immutable SQLite release."""

    _connection: sqlite3.Connection | None
    release_id: str
    jurisdiction: str
    release_digest: str
    registry_logical_digest: str

    def __init__(self) -> None:
        raise TypeError("Registry instances must be created with Registry.open()")

    @classmethod
    def open(cls, directory: str | Path) -> Registry:
        """Open a matching artifact set read-only or refuse it in full."""

        opened = open_registry(directory)
        registry = object.__new__(cls)
        registry._connection = opened.connection
        registry.release_id = opened.release_id
        registry.jurisdiction = opened.jurisdiction
        registry.release_digest = opened.release_digest
        registry.registry_logical_digest = opened.registry_logical_digest
        return registry

    def __enter__(self) -> Registry:
        self._require_connection()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Close the read-only SQLite handle; repeated closes are harmless."""

        if self._connection is not None:
            self._connection.close()
            self._connection = None

    def authority(self, record_id: str) -> AuthorityMetadata:
        """Return one authority's metadata without hydrating its provisions."""

        return AuthorityMetadata.model_validate(
            {"authority_id": record_id, **self._payload("authority", record_id)}
        )

    def _authority_reference_ids(self, reference: str) -> tuple[str, ...]:
        """Match complete titles/citations before applying ranked text search."""

        normalized = " ".join(reference.casefold().split())
        connection = self._require_connection()
        try:
            return tuple(
                str(record_id)
                for record_id, title, citation in connection.execute(
                    """
                    SELECT record_id,
                        json_extract(payload_json, '$.title'),
                        json_extract(payload_json, '$.citation')
                    FROM records
                    WHERE record_kind = 'authority'
                    ORDER BY record_id
                    """
                )
                if any(
                    " ".join(str(value).casefold().split()) == normalized
                    for value in (title, citation)
                )
            )
        except sqlite3.Error as error:
            raise RegistryIntegrityError(
                RegistryIntegrityFailure.RECORD_INVALID,
                "Authority titles and citations could not be read",
            ) from error

    def _rule_authority_id(self, query_prefix: str) -> str | None:
        """Resolve a declared prefix or unambiguous Rules title/citation."""

        normalized = " ".join(query_prefix.casefold().split())
        connection = self._require_connection()
        try:
            matches = tuple(
                str(record_id)
                for record_id, prefix in connection.execute(
                    """
                    SELECT records.record_id, prefixes.value
                    FROM records, json_each(
                        records.payload_json,
                        '$.rule_query_prefixes'
                    ) AS prefixes
                    WHERE records.record_kind = 'authority'
                    ORDER BY records.record_id, prefixes.key
                    """
                )
                if " ".join(str(prefix).casefold().split()) == normalized
            )
        except sqlite3.Error as error:
            raise RegistryIntegrityError(
                RegistryIntegrityFailure.RECORD_INVALID,
                "Rule authority prefixes could not be read",
            ) from error
        if len(matches) > 1:
            raise RegistryQueryError(
                RegistryQueryFailure.INVALID_QUERY,
                f"Rule authority prefix {query_prefix!r} is ambiguous",
            )
        if matches:
            return matches[0]
        metadata = self.search(query_prefix, record_kinds={"authority"}, limit=40)
        matches = tuple(
            hit.record_id
            for hit in metadata.hits
            if self.authority(hit.record_id).authority_kind is AuthorityKind.RULES
        )
        if len(matches) > 1 or metadata.truncated:
            raise RegistryQueryError(
                RegistryQueryFailure.INVALID_QUERY,
                f"Rule authority prefix {query_prefix!r} is ambiguous "
                "or its metadata matches are truncated",
            )
        return matches[0] if matches else None

    def authority_excerpt(
        self,
        record_id: str,
        *,
        provision_ids: Collection[str] = (),
        limit: int | None = 20,
    ) -> AuthorityExcerpt:
        """Return bounded or exact provisions with one authority's metadata."""

        authority = self.authority(record_id)
        selected_ids = tuple(dict.fromkeys(provision_ids))
        if len(selected_ids) > 20:
            raise RegistryQueryError(
                RegistryQueryFailure.INVALID_BOUNDS,
                "authority provision selection cannot exceed 20 ids",
            )
        if limit is not None and not 1 <= limit <= 20:
            raise RegistryQueryError(
                RegistryQueryFailure.INVALID_BOUNDS,
                "authority provision limit must be between 1 and 20",
            )
        connection = self._require_connection()
        try:
            total_provisions = connection.execute(
                """
                SELECT COUNT(*)
                FROM authority_provisions
                WHERE authority_id = ?
                """,
                (record_id,),
            ).fetchone()[0]
            parameters: tuple[object, ...]
            if selected_ids:
                placeholders = ", ".join("?" for _ in selected_ids)
                query = f"""
                    SELECT records.record_id, records.payload_json
                    FROM authority_provisions AS relations
                    JOIN records
                        ON records.record_kind = 'provision'
                        AND records.record_id = relations.provision_id
                    WHERE relations.authority_id = ?
                        AND relations.provision_id IN ({placeholders})
                    ORDER BY relations.ordinal
                """
                parameters = (record_id, *selected_ids)
            else:
                limit_clause = "" if limit is None else "LIMIT ?"
                query = f"""
                    SELECT records.record_id, records.payload_json
                    FROM authority_provisions AS relations
                    JOIN records
                        ON records.record_kind = 'provision'
                        AND records.record_id = relations.provision_id
                    WHERE relations.authority_id = ?
                    ORDER BY relations.ordinal
                    {limit_clause}
                """
                parameters = (record_id,) if limit is None else (record_id, limit)
            rows = tuple(connection.execute(query, parameters))
            if selected_ids:
                returned_ids = {row[0] for row in rows}
                missing_ids = tuple(
                    item for item in selected_ids if item not in returned_ids
                )
                if missing_ids:
                    raise RecordNotFound("authority_provision", missing_ids[0])
            provisions = tuple(
                cast(
                    Provision,
                    record_model(
                        "provision",
                        provision_id,
                        payload_object(payload_json),
                    ),
                )
                for provision_id, payload_json in rows
            )
            return AuthorityExcerpt(
                authority=authority,
                provisions=provisions,
                total_provisions=total_provisions,
            )
        except RecordNotFound:
            raise
        except (sqlite3.Error, ValidationError, ValueError) as error:
            raise RegistryIntegrityError(
                RegistryIntegrityFailure.RECORD_INVALID,
                "authority record could not be reconstructed",
            ) from error

    def propositions_for_provisions(
        self,
        provision_ids: Collection[str],
    ) -> tuple[Proposition, ...]:
        """Return statements citing selected provisions or curated slices."""

        selected_ids = tuple(dict.fromkeys(provision_ids))
        if not selected_ids:
            return ()
        if len(selected_ids) > 100:
            raise RegistryQueryError(
                RegistryQueryFailure.INVALID_BOUNDS,
                "related proposition lookup cannot exceed 100 provision ids",
            )
        connection = self._require_connection()
        placeholders = ", ".join("?" for _ in selected_ids)
        requested_values = ", ".join("(?)" for _ in selected_ids)
        try:
            found_ids = {
                row[0]
                for row in connection.execute(
                    f"""
                    SELECT record_id
                    FROM records
                    WHERE record_kind = 'provision'
                        AND record_id IN ({placeholders})
                    """,
                    selected_ids,
                )
            }
            missing_ids = tuple(item for item in selected_ids if item not in found_ids)
            if missing_ids:
                raise RecordNotFound("provision", missing_ids[0])
            rows = connection.execute(
                f"""
                WITH requested(provision_id) AS (VALUES {requested_values})
                SELECT DISTINCT records.record_id, records.payload_json
                FROM requested
                JOIN authority_provisions AS related
                    ON related.provision_id = requested.provision_id
                    OR related.parent_provision_id = requested.provision_id
                JOIN proposition_anchors AS anchors
                    ON anchors.provision_id = related.provision_id
                JOIN records
                    ON records.record_kind = 'proposition'
                    AND records.record_id = anchors.proposition_id
                ORDER BY records.record_id
                """,
                selected_ids,
            )
            return tuple(
                cast(
                    Proposition,
                    record_model(
                        "proposition",
                        proposition_id,
                        payload_object(payload_json),
                    ),
                )
                for proposition_id, payload_json in rows
            )
        except RecordNotFound:
            raise
        except (sqlite3.Error, ValidationError, ValueError) as error:
            raise RegistryIntegrityError(
                RegistryIntegrityFailure.RECORD_INVALID,
                "related propositions could not be read",
            ) from error

    def provision(self, record_id: str) -> Provision:
        return cast(Provision, self._exact("provision", record_id))

    def _rule_passage_pinpoints(
        self,
        authority_id: str,
    ) -> tuple[tuple[str, str], ...]:
        """Read addresses without reconstructing unrelated source text.

        Authored pinpoints need not follow their parent's Rule number.
        """

        connection = self._require_connection()
        try:
            return tuple(
                (provision_id, pinpoint)
                for provision_id, parent_id, pinpoint in connection.execute(
                    """
                    SELECT
                        relations.provision_id,
                        relations.parent_provision_id,
                        json_extract(records.payload_json, '$.pinpoint')
                    FROM authority_provisions AS relations
                    JOIN records
                        ON records.record_kind = 'provision'
                        AND records.record_id = relations.provision_id
                    WHERE relations.authority_id = ?
                        AND relations.parent_provision_id IS NOT NULL
                    ORDER BY relations.ordinal
                    """,
                    (authority_id,),
                )
                if is_rule_passage_id(provision_id, parent_id)
            )
        except sqlite3.Error as error:
            raise RegistryIntegrityError(
                RegistryIntegrityFailure.RECORD_INVALID,
                "authority record could not be reconstructed",
            ) from error

    def _provision_children(
        self,
        record_id: str,
        *,
        limit: int,
    ) -> tuple[tuple[Provision, ...], bool]:
        connection = self._require_connection()
        try:
            child_ids = tuple(
                str(row[0])
                for row in connection.execute(
                    """
                    SELECT provision_id
                    FROM authority_provisions
                    WHERE parent_provision_id = ?
                    ORDER BY authority_id, ordinal
                    LIMIT ?
                    """,
                    (record_id, limit + 1),
                )
            )
        except sqlite3.Error as error:
            raise RegistryIntegrityError(
                RegistryIntegrityFailure.DATABASE_INVALID,
                "provision children could not be read",
            ) from error
        return self._provisions_in_source_order(child_ids[:limit]), len(child_ids) > limit

    def _provisions_in_source_order(
        self,
        record_ids: Collection[str],
    ) -> tuple[Provision, ...]:

        selected_ids = tuple(dict.fromkeys(record_ids))
        if not selected_ids:
            return ()
        connection = self._require_connection()
        try:
            rows: list[tuple[str, int, str, str]] = []
            for offset in range(0, len(selected_ids), 500):
                chunk = selected_ids[offset : offset + 500]
                placeholders = ", ".join("?" for _ in chunk)
                rows.extend(
                    connection.execute(
                        f"""
                    SELECT
                        relations.authority_id,
                        relations.ordinal,
                        records.record_id,
                        records.payload_json
                    FROM authority_provisions AS relations
                    JOIN records
                        ON records.record_kind = 'provision'
                        AND records.record_id = relations.provision_id
                    WHERE relations.provision_id IN ({placeholders})
                    """,
                        chunk,
                    )
                )
            rows.sort(key=lambda row: (row[0], row[1]))
            returned_ids = {row[2] for row in rows}
            missing_ids = tuple(
                record_id for record_id in selected_ids if record_id not in returned_ids
            )
            if missing_ids:
                raise RecordNotFound("provision", missing_ids[0])
            return tuple(
                cast(
                    Provision,
                    record_model(
                        "provision",
                        provision_id,
                        payload_object(payload_json),
                    ),
                )
                for _, _, provision_id, payload_json in rows
            )
        except RecordNotFound:
            raise
        except (sqlite3.Error, ValidationError, ValueError) as error:
            raise RegistryIntegrityError(
                RegistryIntegrityFailure.RECORD_INVALID,
                "provisions could not be reconstructed",
            ) from error

    def proposition(self, record_id: str) -> Proposition:
        return cast(Proposition, self._exact("proposition", record_id))

    def rule_group(
        self,
        number: str,
        *,
        authority_id: str | None = None,
    ) -> CatalogRuleGroup:
        """Return one numbered Rules catalog group in official source order."""

        number = canonical_rule_number(number)
        connection = self._require_connection()
        try:
            if authority_id is None:
                candidates = tuple(
                    row[0]
                    for row in connection.execute(
                        """
                        SELECT DISTINCT authority_id
                        FROM authority_provisions
                        WHERE catalog_rule_number = ?
                        ORDER BY authority_id
                        """,
                        (number,),
                    )
                )
                if not candidates:
                    raise RecordNotFound("rule_group", number)
                if len(candidates) > 1:
                    raise RegistryQueryError(
                        RegistryQueryFailure.INVALID_QUERY,
                        f"Rule group {number} is ambiguous; supply authority_id",
                    )
                authority_id = candidates[0]
            rows = connection.execute(
                """
                SELECT records.record_id, records.payload_json
                FROM authority_provisions AS relations
                    INDEXED BY authority_provisions_by_rule
                JOIN records
                    ON records.record_kind = 'provision'
                    AND records.record_id = relations.provision_id
                WHERE relations.authority_id = ?
                    AND relations.catalog_rule_number = ?
                ORDER BY relations.ordinal
                """,
                (authority_id, number),
            )
            provisions = tuple(
                cast(
                    Provision,
                    record_model(
                        "provision",
                        provision_id,
                        payload_object(payload_json),
                    ),
                )
                for provision_id, payload_json in rows
            )
        except (RecordNotFound, RegistryQueryError):
            raise
        except (sqlite3.Error, ValidationError, ValueError) as error:
            raise RegistryIntegrityError(
                RegistryIntegrityFailure.RECORD_INVALID,
                "Rule group could not be reconstructed",
            ) from error
        if not provisions:
            raise RecordNotFound("rule_group", number)
        catalog = provisions[0].catalog
        if catalog is None:
            raise RegistryIntegrityError(
                RegistryIntegrityFailure.RECORD_INVALID,
                "Rule group contains a non-catalog provision",
            )
        return CatalogRuleGroup(
            authority_id=authority_id,
            number=catalog.rule_number,
            title=catalog.rule_title,
            status=catalog.rule_status,
            official_locator=catalog.rule_official_locator,
            provisions=provisions,
        )

    def _rule_provision(
        self,
        number: str,
        *,
        authority_id: str | None = None,
    ) -> Provision:
        """Return one exact top-level Rule from any structured Rules source."""

        number = canonical_rule_number(number)
        connection = self._require_connection()
        try:
            provision_ids = tuple(
                str(row[0])
                for row in connection.execute(
                    """
                    SELECT provisions.record_id
                    FROM authority_provisions AS relations
                    JOIN records AS provisions
                        ON provisions.record_kind = 'provision'
                        AND provisions.record_id = relations.provision_id
                    JOIN records AS authorities
                        ON authorities.record_kind = 'authority'
                        AND authorities.record_id = relations.authority_id
                    WHERE relations.parent_provision_id IS NULL
                        AND lower(
                            json_extract(provisions.payload_json, '$.pinpoint')
                        ) = ?
                        AND json_extract(
                            authorities.payload_json,
                            '$.authority_kind'
                        ) = ?
                        AND (? IS NULL OR relations.authority_id = ?)
                    ORDER BY relations.authority_id, relations.ordinal
                    """,
                    (
                        f"rule {number}".casefold(),
                        AuthorityKind.RULES.value,
                        authority_id,
                        authority_id,
                    ),
                )
            )
        except sqlite3.Error as error:
            raise RegistryIntegrityError(
                RegistryIntegrityFailure.RECORD_INVALID,
                "Rule provision could not be found",
            ) from error
        if not provision_ids:
            raise RecordNotFound("provision", number)
        if len(provision_ids) > 1:
            raise RegistryQueryError(
                RegistryQueryFailure.INVALID_QUERY,
                f"Rule {number} is ambiguous; use a source prefix",
            )
        return self.provision(provision_ids[0])

    def _rule_prefix_provisions(
        self,
        authority_id: str,
        prefix: str,
        *,
        limit: int,
    ) -> tuple[tuple[Provision, ...], bool]:
        """Return bounded top-level Rules records below one numeric prefix."""

        if not 1 <= limit <= 20:
            raise RegistryQueryError(
                RegistryQueryFailure.INVALID_BOUNDS,
                "rule prefix provision limit must be between 1 and 20",
            )
        connection = self._require_connection()
        try:
            rows = tuple(
                connection.execute(
                    """
                    SELECT records.record_id, records.payload_json
                    FROM authority_provisions AS relations
                    JOIN records
                        ON records.record_kind = 'provision'
                        AND records.record_id = relations.provision_id
                    JOIN records AS authorities
                        ON authorities.record_kind = 'authority'
                        AND authorities.record_id = relations.authority_id
                    WHERE relations.authority_id = ?
                        AND relations.parent_provision_id IS NULL
                        AND json_extract(
                            authorities.payload_json, '$.authority_kind'
                        ) = ?
                        AND lower(json_extract(records.payload_json, '$.pinpoint'))
                            LIKE ?
                    ORDER BY relations.ordinal
                    LIMIT ?
                    """,
                    (
                        authority_id,
                        AuthorityKind.RULES.value,
                        f"rule {prefix.casefold()}.%",
                        limit + 1,
                    ),
                )
            )
            provisions = tuple(
                cast(
                    Provision,
                    record_model(
                        "provision",
                        provision_id,
                        payload_object(payload_json),
                    ),
                )
                for provision_id, payload_json in rows[:limit]
            )
            return provisions, len(rows) > limit
        except (sqlite3.Error, ValidationError, ValueError) as error:
            raise RegistryIntegrityError(
                RegistryIntegrityFailure.RECORD_INVALID,
                "Rule prefix provisions could not be reconstructed",
            ) from error

    def propositions_for_provision(
        self,
        provision_id: str,
    ) -> tuple[Proposition, ...]:
        """Return statements citing one provision or its curated slices."""

        return self.propositions_for_provisions((provision_id,))

    def premise(self, record_id: str) -> PremiseCheck:
        return cast(PremiseCheck, self._exact("premise", record_id))

    def issue(self, record_id: str) -> IssueRoom:
        return cast(IssueRoom, self._exact("issue", record_id))

    def form(self, record_id: str) -> Form:
        return cast(Form, self._exact("form", record_id))

    def deadline(self, record_id: str) -> DeadlineFormula:
        return cast(DeadlineFormula, self._exact("deadline", record_id))

    def calendar(self, record_id: str) -> CalculationCalendar:
        return cast(CalculationCalendar, self._exact("calendar", record_id))

    def issue_neighborhood(
        self,
        issue_id: str,
        *,
        relations: Collection[PalaceRelation] | None = None,
        direction: RelationDirection = RelationDirection.BOTH,
        max_depth: int = 1,
        max_issues: int = 50,
        max_linked_records: int = 100,
        max_edges: int = 500,
    ) -> IssueNeighborhood:
        """Traverse one bounded issue neighborhood in deterministic BFS order."""

        return read_issue_neighborhood(
            self._require_connection(),
            issue_id,
            relations=relations,
            direction=direction,
            max_depth=max_depth,
            max_issues=max_issues,
            max_linked_records=max_linked_records,
            max_edges=max_edges,
            issue_lookup=self.issue,
            linked_record_lookup=self._linked_record,
        )

    def _issue_route(
        self,
        issue_id: str,
        *,
        relation_directions: Mapping[PalaceRelation, RelationDirection],
        max_depth: int,
        max_issues: int,
        max_edges: int,
    ) -> IssueNeighborhood:
        return read_relation_aware_issue_neighborhood(
            self._require_connection(),
            issue_id,
            relation_directions=relation_directions,
            max_depth=max_depth,
            max_issues=max_issues,
            max_linked_records=0,
            max_edges=max_edges,
            issue_lookup=self.issue,
            linked_record_lookup=self._linked_record,
        )

    def search(
        self,
        query: str,
        *,
        record_kinds: Collection[str] | None = None,
        limit: int = 8,
    ) -> SearchResult:
        """Search records; authority-only queries require all terms in metadata."""

        return search_registry(
            self._require_connection(),
            query,
            record_kinds,
            limit,
        )

    def _search_provision_sources(
        self,
        query: str,
        *,
        represented_provision_ids: Collection[str],
        limit: int,
    ) -> SearchResult:
        return _search_registry_sources(
            self._require_connection(),
            query,
            represented_provision_ids,
            limit,
        )

    def _search_authority_provisions(
        self,
        authority_id: str,
        query: str,
        *,
        limit: int,
    ) -> _AuthorityPassageSelection:
        return search_authority_provisions(
            self._require_connection(),
            authority_id,
            query,
            limit,
        )

    def _linked_record(
        self,
        target_kind: TargetKind,
        record_id: str,
    ) -> LinkedRecord:
        if target_kind is TargetKind.AUTHORITY:
            return self.authority(record_id)
        if target_kind is TargetKind.PROVISION:
            return self.provision(record_id)
        if target_kind is TargetKind.PROPOSITION:
            return self.proposition(record_id)
        if target_kind is TargetKind.FORM:
            return self.form(record_id)
        if target_kind is TargetKind.DEADLINE:
            return self.deadline(record_id)
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.RECORD_INVALID,
            "issue attachment names an unsupported record kind",
        )

    def _exact(self, record_kind: str, record_id: str) -> BaseModel:
        return record_model(
            record_kind, record_id, self._payload(record_kind, record_id)
        )

    def _payload(self, record_kind: str, record_id: str) -> dict[str, Any]:
        connection = self._require_connection()
        try:
            row = connection.execute(
                """
                SELECT payload_json
                FROM records
                WHERE record_kind = ? AND record_id = ?
                """,
                (record_kind, record_id),
            ).fetchone()
        except sqlite3.Error as error:
            raise RegistryIntegrityError(
                RegistryIntegrityFailure.DATABASE_INVALID,
                "SQLite registry read failed",
            ) from error
        if row is None:
            raise RecordNotFound(record_kind, record_id)
        try:
            return payload_object(row[0])
        except (TypeError, ValueError) as error:
            raise RegistryIntegrityError(
                RegistryIntegrityFailure.RECORD_INVALID,
                "stored record payload is invalid",
            ) from error

    def _require_connection(self) -> sqlite3.Connection:
        if self._connection is None:
            raise RegistryClosedError()
        return self._connection
