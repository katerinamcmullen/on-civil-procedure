"""Shared registry result and failure contracts."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .model import (
    AuthorityMetadata,
    CoverageStatus,
    DeadlineFormula,
    Form,
    IssueRoom,
    PalaceRelation,
    Proposition,
    Provision,
    TargetKind,
    VerificationStatus,
)


class RecordNotFound(LookupError):
    """An exact editorial id is absent from the requested record kind."""

    def __init__(self, record_kind: str, record_id: str):
        self.record_kind = record_kind
        self.record_id = record_id
        super().__init__(f"record not found: {record_kind}:{record_id}")


class RegistryClosedError(RuntimeError):
    """A read was attempted after the registry was closed."""

    def __init__(self) -> None:
        super().__init__("registry is closed")


class RegistryQueryFailure(StrEnum):
    """Stable reasons a bounded navigation query is refused."""

    INVALID_BOUNDS = "invalid_bounds"
    INVALID_RELATION = "invalid_relation"
    QUERY_TOO_LONG = "query_too_long"
    TOO_MANY_TOKENS = "too_many_tokens"
    TOKEN_TOO_LONG = "token_too_long"
    INVALID_RECORD_KIND = "invalid_record_kind"
    INVALID_QUERY = "invalid_query"


class RegistryQueryError(ValueError):
    """A graph or search request exceeds the accepted runtime bounds."""

    def __init__(self, reason: RegistryQueryFailure, message: str):
        self.reason = reason
        super().__init__(message)


class RelationDirection(StrEnum):
    OUTGOING = "outgoing"
    INCOMING = "incoming"
    BOTH = "both"


@dataclass(frozen=True, slots=True)
class RegistryEdge:
    source_issue_id: str
    source_ordinal: int
    relation: PalaceRelation
    target_kind: TargetKind
    target_id: str


LinkedRecord = AuthorityMetadata | Provision | Proposition | Form | DeadlineFormula


@dataclass(frozen=True, slots=True)
class IssueAttachment:
    edge: RegistryEdge
    record: LinkedRecord


@dataclass(frozen=True, slots=True)
class IssueNeighborhood:
    root_issue_id: str
    issues: tuple[IssueRoom, ...]
    issue_edges: tuple[RegistryEdge, ...]
    attachments: tuple[IssueAttachment, ...]
    frontier_issue_ids: tuple[str, ...]
    edge_truncated_issue_ids: tuple[str, ...]
    issues_truncated: bool
    linked_records_truncated: bool
    edges_truncated: bool


@dataclass(frozen=True, slots=True)
class SearchHit:
    record_kind: str
    record_id: str
    display_label: str
    matched_fields: tuple[str, ...]
    rank: int
    retrieval_score: float
    verification_status: VerificationStatus
    coverage_status: CoverageStatus | None


@dataclass(frozen=True, slots=True)
class SearchResult:
    original_query: str
    normalized_query: str
    hits: tuple[SearchHit, ...]
    truncated: bool


@dataclass(frozen=True, slots=True)
class AuthorityExcerpt:
    authority: AuthorityMetadata
    provisions: tuple[Provision, ...]
    total_provisions: int
