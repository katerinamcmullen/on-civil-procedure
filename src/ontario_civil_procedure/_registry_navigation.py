"""Deterministic bounded traversal over a registry's issue graph."""

from __future__ import annotations

import sqlite3
from collections import deque
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass

from ._registry_contracts import (
    IssueAttachment,
    IssueNeighborhood,
    LinkedRecord,
    RegistryEdge,
    RegistryQueryError,
    RegistryQueryFailure,
    RelationDirection,
)
from ._registry_integrity import RegistryIntegrityError, RegistryIntegrityFailure
from .model import IssueRoom, PalaceRelation, TargetKind

_ISSUE_RELATIONS = frozenset(
    {
        PalaceRelation.PART_OF,
        PalaceRelation.PREREQUISITE_FOR,
        PalaceRelation.ALTERNATIVE_TO,
        PalaceRelation.EXCEPTION_TO,
        PalaceRelation.AFFECTS,
        PalaceRelation.REMEDY_FOR,
    }
)

IssueLookup = Callable[[str], IssueRoom]
LinkedRecordLookup = Callable[[TargetKind, str], LinkedRecord]


@dataclass(frozen=True, slots=True)
class _TraversalQuery:
    relation_directions: tuple[tuple[PalaceRelation, RelationDirection], ...]
    max_depth: int
    max_issues: int
    max_linked_records: int
    max_edges: int


@dataclass(frozen=True, slots=True)
class _IssueTraversal:
    issue_ids: tuple[str, ...]
    edges: tuple[RegistryEdge, ...]
    frontier_issue_ids: tuple[str, ...]
    edge_truncated_issue_ids: tuple[str, ...]
    issues_truncated: bool
    edges_truncated: bool
    remaining_edge_budget: int


@dataclass(frozen=True, slots=True)
class _AttachmentCollection:
    attachments: tuple[IssueAttachment, ...]
    edge_truncated_issue_ids: tuple[str, ...]
    linked_records_truncated: bool
    edges_truncated: bool


def read_issue_neighborhood(
    connection: sqlite3.Connection,
    issue_id: str,
    *,
    relations: Collection[PalaceRelation] | None,
    direction: RelationDirection,
    max_depth: int,
    max_issues: int,
    max_linked_records: int,
    max_edges: int,
    issue_lookup: IssueLookup,
    linked_record_lookup: LinkedRecordLookup,
) -> IssueNeighborhood:
    """Validate and execute one graph traversal with explicit truncation state."""

    query = _validated_query(
        relations,
        direction,
        max_depth,
        max_issues,
        max_linked_records,
        max_edges,
    )
    return _read_issue_neighborhood(
        connection,
        issue_id,
        query,
        issue_lookup,
        linked_record_lookup,
    )


def read_relation_aware_issue_neighborhood(
    connection: sqlite3.Connection,
    issue_id: str,
    *,
    relation_directions: Mapping[PalaceRelation, RelationDirection],
    max_depth: int,
    max_issues: int,
    max_linked_records: int,
    max_edges: int,
    issue_lookup: IssueLookup,
    linked_record_lookup: LinkedRecordLookup,
) -> IssueNeighborhood:
    """Traverse different issue relations in their semantic directions."""

    query = _validated_relation_query(
        relation_directions,
        max_depth,
        max_issues,
        max_linked_records,
        max_edges,
    )
    return _read_issue_neighborhood(
        connection,
        issue_id,
        query,
        issue_lookup,
        linked_record_lookup,
    )


def _read_issue_neighborhood(
    connection: sqlite3.Connection,
    issue_id: str,
    query: _TraversalQuery,
    issue_lookup: IssueLookup,
    linked_record_lookup: LinkedRecordLookup,
) -> IssueNeighborhood:
    root = issue_lookup(issue_id)
    traversal = _traverse_issues(connection, root, query, issue_lookup)
    attachment_collection = _collect_attachments(
        connection,
        traversal.issue_ids,
        query.max_linked_records,
        traversal.remaining_edge_budget,
        linked_record_lookup,
    )
    edge_truncated_issue_ids = tuple(
        dict.fromkeys(
            (
                *traversal.edge_truncated_issue_ids,
                *attachment_collection.edge_truncated_issue_ids,
            )
        )
    )
    return IssueNeighborhood(
        root_issue_id=root.issue_id,
        issues=tuple(issue_lookup(item) for item in traversal.issue_ids),
        issue_edges=traversal.edges,
        attachments=attachment_collection.attachments,
        frontier_issue_ids=traversal.frontier_issue_ids,
        edge_truncated_issue_ids=edge_truncated_issue_ids,
        issues_truncated=traversal.issues_truncated,
        linked_records_truncated=attachment_collection.linked_records_truncated,
        edges_truncated=(
            traversal.edges_truncated or attachment_collection.edges_truncated
        ),
    )


def _validated_query(
    relations: Collection[PalaceRelation] | None,
    direction: RelationDirection,
    max_depth: int,
    max_issues: int,
    max_linked_records: int,
    max_edges: int,
) -> _TraversalQuery:
    try:
        selected_direction = RelationDirection(direction)
    except ValueError as error:
        raise RegistryQueryError(
            RegistryQueryFailure.INVALID_RELATION,
            "issue traversal direction is not accepted",
        ) from error
    try:
        selected_relations = (
            _ISSUE_RELATIONS
            if relations is None
            else frozenset(PalaceRelation(item) for item in relations)
        )
    except ValueError as error:
        raise RegistryQueryError(
            RegistryQueryFailure.INVALID_RELATION,
            "issue traversal relation is not accepted",
        ) from error
    if not selected_relations.issubset(_ISSUE_RELATIONS):
        raise RegistryQueryError(
            RegistryQueryFailure.INVALID_RELATION,
            "only issue-to-issue relations may control traversal",
        )
    _validate_bounds(max_depth, max_issues, max_linked_records, max_edges)
    return _TraversalQuery(
        relation_directions=tuple(
            (relation, selected_direction)
            for relation in sorted(selected_relations, key=lambda item: item.value)
        ),
        max_depth=max_depth,
        max_issues=max_issues,
        max_linked_records=max_linked_records,
        max_edges=max_edges,
    )


def _validated_relation_query(
    relation_directions: Mapping[PalaceRelation, RelationDirection],
    max_depth: int,
    max_issues: int,
    max_linked_records: int,
    max_edges: int,
) -> _TraversalQuery:
    try:
        selected = {
            PalaceRelation(relation): RelationDirection(direction)
            for relation, direction in relation_directions.items()
        }
    except ValueError as error:
        raise RegistryQueryError(
            RegistryQueryFailure.INVALID_RELATION,
            "issue traversal relation or direction is not accepted",
        ) from error
    if not selected.keys() <= _ISSUE_RELATIONS:
        raise RegistryQueryError(
            RegistryQueryFailure.INVALID_RELATION,
            "only issue-to-issue relations may control traversal",
        )
    _validate_bounds(max_depth, max_issues, max_linked_records, max_edges)
    return _TraversalQuery(
        relation_directions=tuple(
            sorted(selected.items(), key=lambda item: item[0].value)
        ),
        max_depth=max_depth,
        max_issues=max_issues,
        max_linked_records=max_linked_records,
        max_edges=max_edges,
    )


def _validate_bounds(
    max_depth: int,
    max_issues: int,
    max_linked_records: int,
    max_edges: int,
) -> None:
    bounds = (
        (0 <= max_depth <= 4, "max_depth must be between 0 and 4"),
        (1 <= max_issues <= 50, "max_issues must be between 1 and 50"),
        (
            0 <= max_linked_records <= 100,
            "max_linked_records must be between 0 and 100",
        ),
        (1 <= max_edges <= 500, "max_edges must be between 1 and 500"),
    )
    for accepted, message in bounds:
        if not accepted:
            raise RegistryQueryError(RegistryQueryFailure.INVALID_BOUNDS, message)


def _traverse_issues(
    connection: sqlite3.Connection,
    root: IssueRoom,
    query: _TraversalQuery,
    issue_lookup: IssueLookup,
) -> _IssueTraversal:
    issue_order = [root.issue_id]
    visited = {root.issue_id}
    pending = deque([(root.issue_id, 0)])
    traversed_edges: dict[tuple[str, int], RegistryEdge] = {}
    frontier_order: list[str] = []
    frontier_ids: set[str] = set()
    edge_truncated_order: list[str] = []
    edge_truncated_ids: set[str] = set()
    issues_truncated = False
    edge_budget = query.max_edges
    edges_truncated = False
    while pending and edge_budget:
        current_id, depth = pending.popleft()
        edges, query_truncated = _issue_edges(
            connection,
            current_id,
            query.relation_directions,
            edge_budget,
        )
        edge_budget -= len(edges)
        edges_truncated |= query_truncated
        if query_truncated:
            _remember(current_id, edge_truncated_order, edge_truncated_ids)
        for edge in edges:
            neighbor_id = _neighbor_id(edge, current_id)
            if neighbor_id in visited:
                traversed_edges[(edge.source_issue_id, edge.source_ordinal)] = edge
                continue
            if depth >= query.max_depth or len(visited) >= query.max_issues:
                issues_truncated = True
                _remember(neighbor_id, frontier_order, frontier_ids)
                continue
            issue_lookup(neighbor_id)
            visited.add(neighbor_id)
            issue_order.append(neighbor_id)
            pending.append((neighbor_id, depth + 1))
            traversed_edges[(edge.source_issue_id, edge.source_ordinal)] = edge
    if pending:
        edges_truncated = True
        for pending_issue_id, _ in pending:
            _remember(
                pending_issue_id,
                edge_truncated_order,
                edge_truncated_ids,
            )
    return _IssueTraversal(
        issue_ids=tuple(issue_order),
        edges=tuple(
            sorted(
                traversed_edges.values(),
                key=lambda edge: (
                    edge.relation.value,
                    edge.source_issue_id,
                    edge.target_id,
                    edge.source_ordinal,
                ),
            )
        ),
        frontier_issue_ids=tuple(frontier_order),
        edge_truncated_issue_ids=tuple(edge_truncated_order),
        issues_truncated=issues_truncated,
        edges_truncated=edges_truncated,
        remaining_edge_budget=edge_budget,
    )


def _collect_attachments(
    connection: sqlite3.Connection,
    issue_ids: tuple[str, ...],
    max_linked_records: int,
    edge_budget: int,
    linked_record_lookup: LinkedRecordLookup,
) -> _AttachmentCollection:
    if not max_linked_records:
        return _AttachmentCollection((), (), False, False)
    linked_records: dict[tuple[str, str], LinkedRecord] = {}
    attachments: list[IssueAttachment] = []
    edge_truncated_order: list[str] = []
    edge_truncated_ids: set[str] = set()
    linked_records_truncated = False
    edges_truncated = False
    for source_index, source_issue_id in enumerate(issue_ids):
        if not edge_budget:
            edges_truncated = True
            for omitted_source_id in issue_ids[source_index:]:
                _remember(
                    omitted_source_id,
                    edge_truncated_order,
                    edge_truncated_ids,
                )
            break
        edges, query_truncated = _attached_edges(
            connection,
            source_issue_id,
            edge_budget,
        )
        edge_budget -= len(edges)
        edges_truncated |= query_truncated
        if query_truncated:
            _remember(
                source_issue_id,
                edge_truncated_order,
                edge_truncated_ids,
            )
        for edge in edges:
            record_key = (edge.target_kind.value, edge.target_id)
            record = linked_records.get(record_key)
            if record is None:
                if len(linked_records) >= max_linked_records:
                    linked_records_truncated = True
                    continue
                record = linked_record_lookup(edge.target_kind, edge.target_id)
                linked_records[record_key] = record
            attachments.append(IssueAttachment(edge=edge, record=record))
    return _AttachmentCollection(
        attachments=tuple(attachments),
        edge_truncated_issue_ids=tuple(edge_truncated_order),
        linked_records_truncated=linked_records_truncated,
        edges_truncated=edges_truncated,
    )


def _issue_edges(
    connection: sqlite3.Connection,
    issue_id: str,
    relation_directions: tuple[tuple[PalaceRelation, RelationDirection], ...],
    limit: int,
) -> tuple[tuple[RegistryEdge, ...], bool]:
    if not relation_directions:
        return (), False
    clauses: list[str] = []
    parameters: list[str] = []
    for direction in RelationDirection:
        relation_values = tuple(
            relation.value
            for relation, selected_direction in relation_directions
            if selected_direction is direction
        )
        if not relation_values:
            continue
        placeholders = ", ".join("?" for _ in relation_values)
        endpoints: tuple[str, ...]
        if direction is RelationDirection.OUTGOING:
            endpoint_clause = "source_issue_id = ?"
            endpoints = (issue_id,)
        elif direction is RelationDirection.INCOMING:
            endpoint_clause = "target_id = ?"
            endpoints = (issue_id,)
        else:
            endpoint_clause = "(source_issue_id = ? OR target_id = ?)"
            endpoints = (issue_id, issue_id)
        clauses.append(f"(relation IN ({placeholders}) AND {endpoint_clause})")
        parameters.extend((*relation_values, *endpoints))
    try:
        rows = list(
            connection.execute(
                f"""
                SELECT source_issue_id, source_ordinal, relation, target_kind,
                    target_id
                FROM issue_edges
                WHERE target_kind = 'issue'
                    AND ({" OR ".join(clauses)})
                ORDER BY relation, source_issue_id, target_id, source_ordinal
                LIMIT ?
                """,
                (*parameters, limit + 1),
            )
        )
        return _edges(rows[:limit]), len(rows) > limit
    except (sqlite3.Error, ValueError) as error:
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.DATABASE_INVALID,
            "SQLite issue traversal failed",
        ) from error


def _attached_edges(
    connection: sqlite3.Connection,
    issue_id: str,
    limit: int,
) -> tuple[tuple[RegistryEdge, ...], bool]:
    try:
        rows = list(
            connection.execute(
                """
                SELECT source_issue_id, source_ordinal, relation, target_kind,
                    target_id
                FROM issue_edges
                WHERE source_issue_id = ? AND target_kind != 'issue'
                ORDER BY source_ordinal
                LIMIT ?
                """,
                (issue_id, limit + 1),
            )
        )
        return _edges(rows[:limit]), len(rows) > limit
    except (sqlite3.Error, ValueError) as error:
        raise RegistryIntegrityError(
            RegistryIntegrityFailure.DATABASE_INVALID,
            "SQLite issue attachments could not be read",
        ) from error


def _edges(rows: Iterable[Sequence[object]]) -> tuple[RegistryEdge, ...]:
    return tuple(
        RegistryEdge(
            source_issue_id=str(row[0]),
            source_ordinal=int(str(row[1])),
            relation=PalaceRelation(str(row[2])),
            target_kind=TargetKind(str(row[3])),
            target_id=str(row[4]),
        )
        for row in rows
    )


def _neighbor_id(edge: RegistryEdge, current_id: str) -> str:
    return (
        edge.target_id if edge.source_issue_id == current_id else edge.source_issue_id
    )


def _remember(value: str, order: list[str], seen: set[str]) -> None:
    if value not in seen:
        order.append(value)
        seen.add(value)
