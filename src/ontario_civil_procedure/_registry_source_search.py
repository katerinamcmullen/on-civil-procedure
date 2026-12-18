"""Palace-specific direct-source recovery and selection."""

from __future__ import annotations

import sqlite3
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from typing import Literal, NamedTuple

from ._registry_contracts import (
    RegistryQueryError,
    RegistryQueryFailure,
    SearchResult,
)
from ._registry_search import (
    _database_failure,
    _fts_member_sequences,
    _invalid_database,
    _lexical_candidates,
    _LexicalCandidate,
    _project_fts,
    _search_hits,
    _validated_query,
)
from ._registry_source_evidence import (
    _AuthorityFact,
    _court_term_source_alternative,
    _CourtTermAlternative,
    _DirectSourceQuery,
    _IssueMembership,
    _LocatorFact,
    _ProvisionFact,
    _source_authority_evidence,
    _source_candidate_evidence,
    _source_facets,
    _source_locator_evidence,
    _source_query_groups,
    _source_term_context_evidence,
    _source_title_groups,
    _SourceAuthorityEvidence,
)
from .model import VerificationStatus

_SOURCE_CANDIDATE_LIMIT = 40
_SOURCE_AUTHORITY_CANDIDATE_LIMIT = 8
_SOURCE_LOCAL_CANDIDATE_LIMIT = 2
_SOURCE_LOCAL_MIN_EVIDENCE = 3
_SOURCE_LOCATOR_PROPOSITION_LIMIT = 8
_SOURCE_LOCATOR_MAX_ISSUE_MEMBERSHIPS = 8
_SOURCE_LOCATOR_MIN_EVIDENCE = 5
_SOURCE_MAX_RESULTS = 5
_SOURCE_RELEVANCE_PREFIX = 3
_SOURCE_SCORE_FLOOR = 0.65
_SOURCE_FACET_WEIGHT = 0.5
_SOURCE_ADJACENCY_WEIGHT = 0.5


class _RecoveredCandidate(NamedTuple):
    lexical: _LexicalCandidate
    recovery: Literal["global", "authority_local", "court_term", "locator"]
    evidence_count: int = 0
    promotable: bool = False


@dataclass(frozen=True)
class _SourceCandidate:
    lexical: _LexicalCandidate
    authority_id: str
    ordinal: int
    recovery: Literal["global", "authority_local", "court_term", "locator"]
    evidence_count: int
    primary_text_evidence: bool
    matched_facet_indexes: frozenset[int]
    promotable: bool

    @property
    def record_id(self) -> str:
        return self.lexical.record_id

    @property
    def retrieval_score(self) -> float:
        return self.lexical.retrieval_score

    def introduces_authority(self, seen: set[str], relevance_floor: float) -> bool:
        return (
            self.recovery == "global"
            and self.authority_id not in seen
            and self.retrieval_score >= relevance_floor * _SOURCE_SCORE_FLOOR
        )


class _SourceCandidatePool(NamedTuple):
    candidates: tuple[_SourceCandidate, ...]
    grounded: tuple[_GroundedProvision, ...]
    facet_weights: tuple[float, ...]
    truncated: bool


class _GroundedProvision(NamedTuple):
    authority_id: str
    matched_facet_indexes: frozenset[int]


class _TermCandidate(NamedTuple):
    context: tuple[int, int]
    lexical: _LexicalCandidate


class _LocatorCandidate(NamedTuple):
    evidence_count: int
    proposition_score: float
    proposition_id: str
    lexical: _LexicalCandidate


def _search_registry_sources(
    connection: sqlite3.Connection,
    query: str,
    represented_provision_ids: Collection[str],
    limit: int,
) -> SearchResult:
    """Select bounded direct sources after Palace room grounding."""

    represented_ids = _represented_source_ids(connection, represented_provision_ids)
    source_query, pool = _prepare_source_candidate_pool(
        connection,
        query,
        represented_ids,
        limit,
    )
    filtered_candidates = _bounded_candidates(
        pool.candidates, represented_ids=represented_ids
    )
    return SearchResult(
        original_query=query,
        normalized_query=source_query.lexical.normalized,
        hits=_search_hits(_select_source_hits(pool, represented_ids, limit)),
        truncated=(pool.truncated or len(filtered_candidates) > limit),
    )


def _search_registry_source_candidates(
    connection: sqlite3.Connection,
    query: str,
    represented_provision_ids: Collection[str],
    limit: int,
) -> SearchResult:
    """Expose the private source batch to development diagnostics."""

    source_query, pool = _prepare_source_candidate_pool(
        connection,
        query,
        _represented_source_ids(connection, represented_provision_ids),
        limit,
    )
    candidates = tuple(
        candidate.lexical for candidate in _bounded_candidates(pool.candidates)
    )
    return SearchResult(
        original_query=query,
        normalized_query=source_query.lexical.normalized,
        hits=_search_hits(candidates),
        truncated=pool.truncated,
    )


def _represented_source_ids(
    connection: sqlite3.Connection,
    provision_ids: Collection[str],
) -> frozenset[str]:
    """Recognize descendant wording already supplied by a grounded ancestor."""

    represented = frozenset(provision_ids)
    if not represented:
        return represented
    placeholders = ", ".join("?" for _ in represented)
    matching_metadata = " AND ".join(
        f"json_extract(ancestor.payload_json, '$.{field}') IS "
        f"json_extract(descendant.payload_json, '$.{field}')"
        for field in (
            "verification_status", "as_of_date", "verified_on",
            "effective_on", "effective_until",
        )
    )
    # Unlabelled subdivisions retain their ancestor's status; explicit labels
    # must match before their source record can be omitted.
    matching_status = " AND ".join(
        f"(json_extract(descendant.payload_json, '$.catalog.{field}') IS NULL OR "
        f"json_extract(ancestor.payload_json, '$.catalog.{field}') IS "
        f"json_extract(descendant.payload_json, '$.catalog.{field}'))"
        for field in ("status", "rule_status")
    )
    with _database_failure("represented source coverage lookup failed"):
        rows = connection.execute(
            f"""
            WITH RECURSIVE descendants(root_id, provision_id, authority_id) AS (
                SELECT provision_id, provision_id, authority_id
                FROM authority_provisions
                WHERE provision_id IN ({placeholders})
                UNION ALL
                SELECT parent.root_id, child.provision_id, child.authority_id
                FROM descendants AS parent
                JOIN authority_provisions AS child
                    ON child.parent_provision_id = parent.provision_id
                    AND child.authority_id = parent.authority_id
            )
            SELECT descendants.provision_id
            FROM descendants
            JOIN records AS ancestor
                ON ancestor.record_kind = 'provision'
                AND ancestor.record_id = descendants.root_id
            JOIN records AS descendant
                ON descendant.record_kind = 'provision'
                AND descendant.record_id = descendants.provision_id
            WHERE instr(
                json_extract(ancestor.payload_json, '$.text'),
                json_extract(descendant.payload_json, '$.text')
            ) > 0 AND {matching_metadata} AND {matching_status}
            """,
            tuple(sorted(represented)),
        )
        return represented | frozenset(str(row[0]) for row in rows)


def _prepare_source_candidate_pool(
    connection: sqlite3.Connection,
    query: str,
    represented_ids: frozenset[str],
    limit: int,
) -> tuple[_DirectSourceQuery, _SourceCandidatePool]:
    if not 1 <= limit <= _SOURCE_MAX_RESULTS:
        raise RegistryQueryError(
            RegistryQueryFailure.INVALID_BOUNDS,
            "source search limit must be between 1 and 5",
        )
    validated = _validated_query(query, _SOURCE_CANDIDATE_LIMIT)
    if validated.tokens:
        scored_rows = _lexical_candidates(
            connection,
            validated.normalized,
            validated.tokens,
            ("provision",),
            _SOURCE_CANDIDATE_LIMIT,
        )
    else:
        scored_rows = []
    groups = _source_query_groups(
        validated,
        derive_evidence=(limit > _SOURCE_RELEVANCE_PREFIX and bool(scored_rows)),
    )
    source_query = _DirectSourceQuery.prepare(
        validated,
        groups,
        _fts_member_sequences(groups.occurrences),
    )
    if not scored_rows:
        return source_query, _SourceCandidatePool((), (), (), False)
    return source_query, _source_candidate_pool(
        connection,
        source_query,
        scored_rows,
        represented_ids,
        limit,
    )


def _source_candidate_pool(
    connection: sqlite3.Connection,
    source_query: _DirectSourceQuery,
    scored_rows: Sequence[_LexicalCandidate],
    represented_ids: frozenset[str],
    limit: int,
) -> _SourceCandidatePool:
    validated = source_query.lexical
    global_rows = tuple(scored_rows[:_SOURCE_CANDIDATE_LIMIT])
    global_candidates = tuple(
        _RecoveredCandidate(candidate, "global") for candidate in global_rows
    )
    global_truncated = len(scored_rows) > _SOURCE_CANDIDATE_LIMIT
    if limit <= _SOURCE_RELEVANCE_PREFIX:
        return _materialize_source_pool(
            connection,
            source_query,
            global_candidates,
            represented_ids,
            limit,
            global_truncated,
        )

    global_ids = frozenset(candidate.record_id for candidate in global_rows)
    authority_rows = _lexical_candidates(
        connection,
        validated.normalized,
        validated.tokens,
        ("authority",),
        _SOURCE_CANDIDATE_LIMIT,
    )[:_SOURCE_CANDIDATE_LIMIT]
    authorities = _authority_facts(
        connection,
        tuple(candidate.record_id for candidate in authority_rows),
    )
    local_authorities = authorities[:_SOURCE_AUTHORITY_CANDIDATE_LIMIT]
    authority_ids = tuple(authority.id for authority in local_authorities)
    authority_evidence = _authority_evidence(
        connection, source_query, local_authorities
    )
    local_candidates: tuple[_RecoveredCandidate, ...] = ()
    local_truncated = False
    for authority_id in authority_ids:
        if authority_id not in authority_evidence:
            continue
        scored_local_rows = _lexical_candidates(
            connection,
            validated.normalized,
            validated.tokens,
            ("provision",),
            _SOURCE_LOCAL_CANDIDATE_LIMIT,
            authority_id=authority_id,
        )
        retained_local_rows = tuple(
            candidate
            for candidate in scored_local_rows[:_SOURCE_LOCAL_CANDIDATE_LIMIT]
            if candidate.record_id not in global_ids
            and candidate.record_id not in represented_ids
        )
        candidate_authorities = {
            candidate.record_id: authority_id for candidate in retained_local_rows
        }
        evidence_counts, _ = _candidate_evidence(
            connection,
            source_query,
            candidate_authorities,
            authority_evidence,
        )
        local_rows = tuple(
            candidate
            for candidate in retained_local_rows
            if evidence_counts[candidate.record_id] >= _SOURCE_LOCAL_MIN_EVIDENCE
        )
        if not local_rows:
            continue
        local_truncated = len(scored_local_rows) > _SOURCE_LOCAL_CANDIDATE_LIMIT
        highest_evidence = max(
            evidence_counts[candidate.record_id] for candidate in local_rows
        )
        leaders = tuple(
            candidate.record_id
            for candidate in local_rows
            if evidence_counts[candidate.record_id] == highest_evidence
        )
        promotable_id = leaders[0] if len(leaders) == 1 else None
        local_candidates = tuple(
            _RecoveredCandidate(
                lexical=candidate,
                recovery="authority_local",
                evidence_count=evidence_counts[candidate.record_id],
                promotable=candidate.record_id == promotable_id,
            )
            for candidate in local_rows
        )
        break

    term_alternative = _court_term_source_alternative(source_query.lexical)
    if not local_candidates and term_alternative is not None:
        local_candidates, local_truncated = _source_term_candidate_rows(
            connection,
            source_query,
            term_alternative,
            authority_evidence,
            scored_rows,
            global_ids,
            represented_ids,
        )

    if not local_candidates:
        locator_authorities = tuple(
            authority
            for authority in authorities
            if authority.kind == "practice_direction"
        )
        locator_authority_evidence = _authority_evidence(
            connection,
            source_query,
            locator_authorities,
            regional=True,
        )
        local_candidates, local_truncated = _source_locator_candidate_rows(
            connection,
            source_query,
            locator_authority_evidence,
            global_ids,
            represented_ids,
        )
    return _materialize_source_pool(
        connection,
        source_query,
        (*global_candidates, *local_candidates),
        represented_ids,
        limit,
        global_truncated or local_truncated,
    )


def _source_term_candidate_rows(
    connection: sqlite3.Connection,
    source_query: _DirectSourceQuery,
    alternative: _CourtTermAlternative,
    authority_evidence: dict[str, _SourceAuthorityEvidence],
    ordinary_rows: Sequence[_LexicalCandidate],
    global_ids: frozenset[str],
    represented_ids: frozenset[str],
) -> tuple[tuple[_RecoveredCandidate, ...], bool]:
    validated = source_query.lexical
    ordinary_by_id = {candidate.record_id: candidate for candidate in ordinary_rows}
    authority_leaders: list[_TermCandidate] = []
    for authority_id in authority_evidence:
        alternate_rows = _lexical_candidates(
            connection,
            validated.normalized,
            alternative.search_tokens,
            ("provision",),
            _SOURCE_LOCAL_CANDIDATE_LIMIT,
            authority_id=authority_id,
        )
        alternate_ids = tuple(candidate.record_id for candidate in alternate_rows)
        term_matches = _project_fts(
            connection,
            (alternative.primary_match_group,),
            alternate_ids,
            "provision",
        ).primary_match_ids[0]
        peer_ids = tuple(
            record_id for record_id in alternate_ids if record_id in term_matches
        )[:_SOURCE_LOCAL_CANDIDATE_LIMIT]
        if len(peer_ids) < 2:
            continue
        candidate_authorities = tuple(
            (record_id, authority_id) for record_id in peer_ids
        )
        evidence = _source_term_context_evidence(
            source_query,
            alternative,
            candidate_authorities,
            _project_fts(
                connection,
                source_query.aspects.occurrences,
                peer_ids,
                "provision",
            ),
            _project_fts(
                connection,
                source_query.authority_occurrence_groups,
                (authority_id,),
                "authority",
            ),
        )
        evaluated = sorted(
            (evidence[record_id], record_id)
            for record_id in peer_ids
            if record_id in evidence
        )
        if not evaluated:
            continue
        best_key, leader_id = evaluated[0]
        if len(evaluated) > 1 and evaluated[1][0] == best_key:
            continue
        if (
            leader_id in global_ids
            or leader_id in represented_ids
            or leader_id not in ordinary_by_id
        ):
            continue
        authority_leaders.append(_TermCandidate(best_key, ordinary_by_id[leader_id]))

    ranked = sorted(
        authority_leaders,
        key=lambda candidate: (
            candidate.context,
            -candidate.lexical.retrieval_score,
            candidate.lexical.record_id,
        ),
    )
    if not ranked:
        return (), False
    best_key = ranked[0].context
    leaders = tuple(candidate for candidate in ranked if candidate.context == best_key)
    promotable_id = leaders[0].lexical.record_id if len(leaders) == 1 else None
    return (
        tuple(
            _RecoveredCandidate(
                lexical=candidate.lexical,
                recovery="court_term",
                promotable=candidate.lexical.record_id == promotable_id,
            )
            for candidate in ranked[:_SOURCE_LOCAL_CANDIDATE_LIMIT]
        ),
        len(ranked) > _SOURCE_LOCAL_CANDIDATE_LIMIT,
    )


def _source_locator_candidate_rows(
    connection: sqlite3.Connection,
    source_query: _DirectSourceQuery,
    authority_evidence: dict[str, _SourceAuthorityEvidence],
    global_ids: frozenset[str],
    represented_ids: frozenset[str],
) -> tuple[tuple[_RecoveredCandidate, ...], bool]:
    validated = source_query.lexical
    if not authority_evidence:
        return (), False
    scored_propositions = _lexical_candidates(
        connection,
        validated.normalized,
        validated.tokens,
        ("proposition",),
        _SOURCE_CANDIDATE_LIMIT,
    )
    primary_verified = tuple(
        candidate
        for candidate in scored_propositions
        if candidate.verification_status is VerificationStatus.VERIFIED
        and "primary" in candidate.matched_fields
    )
    proposition_pool_truncated = (
        len(primary_verified) > _SOURCE_LOCATOR_PROPOSITION_LIMIT
    )
    proposition_rows = primary_verified[:_SOURCE_LOCATOR_PROPOSITION_LIMIT]
    if not proposition_rows or proposition_rows[0].retrieval_score <= 0:
        return (), False

    leading_score = proposition_rows[0].retrieval_score
    proposition_rows = tuple(
        candidate
        for candidate in proposition_rows
        if candidate.retrieval_score >= leading_score * _SOURCE_SCORE_FLOOR
    )
    proposition_ids = tuple(candidate.record_id for candidate in proposition_rows)
    locators = tuple(
        locator
        for locator in _single_anchor_textless_locators(connection, proposition_ids)
        if locator.authority_id in authority_evidence
        and locator.provision_id not in global_ids
        and locator.provision_id not in represented_ids
    )
    if not locators:
        return (), proposition_pool_truncated
    locator_evidence = _locator_evidence(
        connection,
        source_query,
        locators,
        authority_evidence,
    )
    locators = tuple(
        locator for locator in locators if locator.proposition_id in locator_evidence
    )
    if not locators:
        return (), proposition_pool_truncated
    locator_by_proposition = {locator.proposition_id: locator for locator in locators}
    provision_ids = tuple(dict.fromkeys(locator.provision_id for locator in locators))
    provision_rows = {
        candidate.record_id: candidate
        for candidate in _lexical_candidates(
            connection,
            validated.normalized,
            validated.tokens,
            ("provision",),
            len(provision_ids),
            record_ids=provision_ids,
        )
    }
    candidates = tuple(
        _LocatorCandidate(
            evidence_count=locator_evidence[proposition.record_id],
            proposition_score=proposition.retrieval_score,
            proposition_id=proposition.record_id,
            lexical=provision_rows[locator.provision_id],
        )
        for proposition in proposition_rows
        if (locator := locator_by_proposition.get(proposition.record_id)) is not None
        and locator.provision_id in provision_rows
        and locator_evidence[proposition.record_id] >= _SOURCE_LOCATOR_MIN_EVIDENCE
    )
    if not candidates:
        return (), proposition_pool_truncated
    best_by_provision: dict[str, _LocatorCandidate] = {}
    for candidate in sorted(
        candidates,
        key=lambda candidate: (
            -candidate.evidence_count,
            -candidate.proposition_score,
            candidate.proposition_id,
            candidate.lexical.record_id,
        ),
    ):
        best_by_provision.setdefault(candidate.lexical.record_id, candidate)
    ranked = tuple(best_by_provision.values())
    highest_evidence = ranked[0].evidence_count
    leaders = tuple(
        candidate
        for candidate in ranked
        if candidate.evidence_count == highest_evidence
    )
    promotable_id = leaders[0].lexical.record_id if len(leaders) == 1 else None
    return (
        tuple(
            _RecoveredCandidate(
                lexical=candidate.lexical,
                recovery="locator",
                evidence_count=candidate.evidence_count,
                promotable=candidate.lexical.record_id == promotable_id,
            )
            for candidate in ranked[:_SOURCE_LOCAL_CANDIDATE_LIMIT]
        ),
        proposition_pool_truncated or len(ranked) > _SOURCE_LOCAL_CANDIDATE_LIMIT,
    )


def _single_anchor_textless_locators(
    connection: sqlite3.Connection,
    proposition_ids: tuple[str, ...],
) -> tuple[_LocatorFact, ...]:
    placeholders = ", ".join("?" for _ in proposition_ids)
    with _database_failure("exact-locator lookup failed"):
        rows = connection.execute(
            f"""
            SELECT
                propositions.record_id,
                anchors.provision_id,
                positions.authority_id
            FROM records AS propositions
            JOIN proposition_anchors AS anchors
                ON anchors.proposition_id = propositions.record_id
            JOIN records AS provisions
                ON provisions.record_kind = 'provision'
                AND provisions.record_id = anchors.provision_id
            JOIN authority_provisions AS positions
                ON positions.provision_id = anchors.provision_id
            WHERE propositions.record_kind = 'proposition'
                AND propositions.record_id IN ({placeholders})
                AND json_array_length(
                    propositions.payload_json,
                    '$.authority_refs'
                ) = 1
                AND json_extract(
                    propositions.payload_json,
                    '$.authority_refs[0].authority_id'
                ) = positions.authority_id
                AND json_extract(
                    propositions.payload_json,
                    '$.authority_refs[0].provision_id'
                ) = anchors.provision_id
                AND provisions.verification_status = 'verified'
                AND json_extract(provisions.payload_json, '$.text') IS NULL
            ORDER BY propositions.record_id, anchors.anchor_ordinal
            """,
            proposition_ids,
        )
        locators = {
            str(proposition_id): _LocatorFact(
                proposition_id=str(proposition_id),
                provision_id=str(provision_id),
                authority_id=str(authority_id),
            )
            for proposition_id, provision_id, authority_id in rows
        }
        return tuple(locators.values())


def _authority_facts(
    connection: sqlite3.Connection,
    authority_ids: tuple[str, ...],
) -> tuple[_AuthorityFact, ...]:
    placeholders = ", ".join("?" for _ in authority_ids)
    with _database_failure("source-authority lookup failed"):
        facts: dict[str, _AuthorityFact] = {}
        for authority_id, title, authority_kind in connection.execute(
            f"""
            SELECT
                records.record_id,
                documents.display_label,
                json_extract(records.payload_json, '$.authority_kind')
            FROM records
            JOIN search_documents AS documents
                ON documents.record_kind = records.record_kind
                AND documents.record_id = records.record_id
            WHERE records.record_kind = 'authority'
                AND records.record_id IN ({placeholders})
            """,
            authority_ids,
        ):
            record_id = str(authority_id)
            facts[record_id] = _AuthorityFact(
                id=record_id,
                title=str(title),
                kind=str(authority_kind),
            )
    if len(facts) != len(authority_ids):
        raise _invalid_database("source search found an unknown authority")
    return tuple(facts[authority_id] for authority_id in authority_ids)


def _issue_memberships(
    connection: sqlite3.Connection,
    proposition_ids: tuple[str, ...],
) -> tuple[_IssueMembership, ...]:
    placeholders = ", ".join("?" for _ in proposition_ids)
    with _database_failure("exact-locator issue lookup failed"):
        rows = connection.execute(
            f"""
            WITH memberships AS (
                SELECT
                    edges.target_id AS proposition_id,
                    edges.source_issue_id AS issue_id,
                    COUNT(*) OVER (
                        PARTITION BY edges.target_id
                    ) AS membership_count
                FROM issue_edges AS edges
                WHERE edges.target_kind = 'proposition'
                    AND edges.relation = 'supported_by'
                    AND edges.target_id IN ({placeholders})
            )
            SELECT
                memberships.proposition_id,
                memberships.issue_id,
                documents.display_label
            FROM memberships
            JOIN records
                ON records.record_kind = 'issue'
                AND records.record_id = memberships.issue_id
            JOIN search_documents AS documents
                ON documents.record_kind = 'issue'
                AND documents.record_id = memberships.issue_id
            WHERE records.verification_status = 'verified'
                AND memberships.membership_count <= ?
            ORDER BY memberships.proposition_id, memberships.issue_id
            """,
            (*proposition_ids, _SOURCE_LOCATOR_MAX_ISSUE_MEMBERSHIPS),
        )
        return tuple(
            _IssueMembership(
                proposition_id=str(proposition_id),
                issue_id=str(issue_id),
                issue_title=str(issue_title),
            )
            for proposition_id, issue_id, issue_title in rows
        )


def _authority_evidence(
    connection: sqlite3.Connection,
    source_query: _DirectSourceQuery,
    authorities: tuple[_AuthorityFact, ...],
    *,
    regional: bool = False,
) -> dict[str, _SourceAuthorityEvidence]:
    if not source_query.aspects.merged or not authorities:
        return {}
    authority_ids = tuple(authority.id for authority in authorities)
    occurrence_projection = _project_fts(
        connection,
        source_query.authority_occurrence_groups,
        authority_ids,
        "authority",
    )
    titles = {authority.id: authority.title for authority in authorities}
    title_sequences = _fts_member_sequences(
        _source_title_groups(
            titles,
            additional_title_words=(frozenset({"region"}) if regional else frozenset()),
        )
    )
    return _source_authority_evidence(
        source_query,
        authorities,
        occurrence_projection,
        title_sequences,
        regional=regional,
    )


def _candidate_evidence(
    connection: sqlite3.Connection,
    source_query: _DirectSourceQuery,
    candidate_authorities: dict[str, str],
    authority_evidence: dict[str, _SourceAuthorityEvidence],
) -> tuple[dict[str, int], frozenset[str]]:
    projection = _project_fts(
        connection,
        source_query.aspects.merged,
        tuple(candidate_authorities),
        "provision",
    )
    return _source_candidate_evidence(
        source_query,
        candidate_authorities,
        authority_evidence,
        projection,
    )


def _locator_evidence(
    connection: sqlite3.Connection,
    source_query: _DirectSourceQuery,
    locators: tuple[_LocatorFact, ...],
    authority_evidence: dict[str, _SourceAuthorityEvidence],
) -> dict[str, int]:
    proposition_ids = tuple(locator.proposition_id for locator in locators)
    memberships = _issue_memberships(connection, proposition_ids)
    if not memberships:
        return {}
    proposition_projection = _project_fts(
        connection,
        source_query.aspects.merged,
        proposition_ids,
        "proposition",
    )
    issue_titles = {
        membership.issue_id: membership.issue_title for membership in memberships
    }
    title_sequences = _fts_member_sequences(_source_title_groups(issue_titles))
    return _source_locator_evidence(
        source_query,
        locators,
        authority_evidence,
        memberships,
        proposition_projection,
        title_sequences,
    )


def _materialize_source_pool(
    connection: sqlite3.Connection,
    source_query: _DirectSourceQuery,
    recovered: tuple[_RecoveredCandidate, ...],
    represented_ids: frozenset[str],
    limit: int,
    truncated: bool,
) -> _SourceCandidatePool:
    recovered_ids = tuple(candidate.lexical.record_id for candidate in recovered)
    positioned_ids = tuple(dict.fromkeys((*recovered_ids, *sorted(represented_ids))))
    facts = _provision_facts(connection, positioned_ids)
    candidates = tuple(
        _SourceCandidate(
            lexical=candidate.lexical,
            authority_id=(fact := facts[candidate.lexical.record_id]).authority_id,
            ordinal=fact.ordinal,
            recovery=candidate.recovery,
            evidence_count=candidate.evidence_count,
            primary_text_evidence=False,
            matched_facet_indexes=frozenset(),
            promotable=candidate.promotable,
        )
        for candidate in recovered
    )
    selection_candidates = _bounded_candidates(
        candidates, represented_ids=represented_ids
    )
    relevance_floor = _relevance_floor(selection_candidates, limit)
    candidate_authorities: dict[str, str] = {}
    if source_query.aspects.merged and relevance_floor > 0:
        represented_authorities = {
            candidate.authority_id
            for candidate in selection_candidates[:_SOURCE_RELEVANCE_PREFIX]
        } | {facts[record_id].authority_id for record_id in represented_ids}
        candidate_authorities = {
            candidate.record_id: candidate.authority_id
            for candidate in selection_candidates[_SOURCE_RELEVANCE_PREFIX:]
            if candidate.introduces_authority(represented_authorities, relevance_floor)
        }
    evidence_counts: dict[str, int] = {}
    primary_evidence_ids: frozenset[str] = frozenset()
    if candidate_authorities:
        authority_ids = tuple(dict.fromkeys(candidate_authorities.values()))
        authority_evidence = _authority_evidence(
            connection,
            source_query,
            _authority_facts(connection, authority_ids),
        )
        evidence_counts, primary_evidence_ids = _candidate_evidence(
            connection,
            source_query,
            candidate_authorities,
            authority_evidence,
        )

    candidate_facets = {candidate.record_id: set[int]() for candidate in candidates}
    grounded_facets = {record_id: set[int]() for record_id in represented_ids}
    facet_weights: tuple[float, ...] = ()
    prefix_authorities = tuple(
        candidate.authority_id
        for candidate in selection_candidates[:_SOURCE_RELEVANCE_PREFIX]
    )
    if prefix_authorities:
        authority_id = max(prefix_authorities, key=prefix_authorities.count)
        candidate_ids = tuple(
            candidate.record_id
            for candidate in selection_candidates
            if candidate.authority_id == authority_id
        )
        grounded_ids = tuple(
            record_id
            for record_id in represented_ids
            if facts[record_id].authority_id == authority_id
        )
        projected_ids = tuple(
            candidate.record_id
            for candidate in candidates
            if candidate.authority_id == authority_id
        )
        facets = _source_facets(
            source_query,
            candidate_ids,
            _project_fts(
                connection,
                source_query.facet_groups,
                tuple(dict.fromkeys((*projected_ids, *grounded_ids))),
                "provision",
            ),
            _project_fts(
                connection,
                source_query.authority_facet_groups,
                (authority_id,),
                "authority",
            ),
        )
        facet_weights = tuple(facet.weight for facet in facets)
        for index, facet in enumerate(facets):
            for record_id in facet.matches:
                if record_id in candidate_facets:
                    candidate_facets[record_id].add(index)
                if record_id in grounded_facets:
                    grounded_facets[record_id].add(index)
    return _SourceCandidatePool(
        candidates=tuple(
            replace(
                candidate,
                evidence_count=evidence_counts.get(
                    candidate.record_id, candidate.evidence_count
                ),
                primary_text_evidence=(candidate.record_id in primary_evidence_ids),
                matched_facet_indexes=frozenset(candidate_facets[candidate.record_id]),
            )
            for candidate in candidates
        ),
        grounded=tuple(
            _GroundedProvision(
                authority_id=facts[record_id].authority_id,
                matched_facet_indexes=frozenset(grounded_facets[record_id]),
            )
            for record_id in sorted(represented_ids)
        ),
        facet_weights=facet_weights,
        truncated=truncated,
    )


def _bounded_candidates(
    candidates: tuple[_SourceCandidate, ...],
    *,
    represented_ids: frozenset[str] | None = None,
) -> tuple[_SourceCandidate, ...]:
    selecting = represented_ids is not None
    excluded_ids = represented_ids or frozenset()
    global_rows = tuple(
        candidate
        for candidate in candidates
        if candidate.recovery == "global" and candidate.record_id not in excluded_ids
    )
    local_rows = tuple(
        candidate
        for candidate in candidates
        if candidate.recovery != "global" and (not selecting or candidate.promotable)
    )
    global_count = max(0, _SOURCE_CANDIDATE_LIMIT - len(local_rows))
    retained_global = global_rows[:global_count]
    if not local_rows:
        return retained_global
    if selecting:
        prefix = retained_global[:_SOURCE_RELEVANCE_PREFIX]
        tail = (*retained_global[_SOURCE_RELEVANCE_PREFIX:], *local_rows)
        return (
            *prefix,
            *sorted(tail, key=lambda candidate: candidate.lexical.order),
        )
    combined = (*retained_global, *local_rows)
    return tuple(sorted(combined, key=lambda candidate: candidate.lexical.order))


def _select_source_hits(
    pool: _SourceCandidatePool,
    represented_ids: frozenset[str],
    limit: int,
) -> tuple[_LexicalCandidate, ...]:
    candidates = _bounded_candidates(pool.candidates, represented_ids=represented_ids)
    selected = _select_source_candidates(pool, candidates, limit)
    return tuple(candidate.lexical for candidate in selected)


def _relevance_floor(candidates: Sequence[_SourceCandidate], limit: int) -> float:
    if limit <= _SOURCE_RELEVANCE_PREFIX or len(candidates) <= limit:
        return 0.0
    return max(0.0, candidates[_SOURCE_MAX_RESULTS - 1].retrieval_score)


def _select_source_candidates(
    pool: _SourceCandidatePool,
    candidates: tuple[_SourceCandidate, ...],
    limit: int,
) -> tuple[_SourceCandidate, ...]:
    if (relevance_floor := _relevance_floor(candidates, limit)) <= 0:
        return candidates[:limit]

    same_authority = _select_same_authority_candidates(
        pool, candidates, relevance_floor, limit
    )
    forced_candidates = (
        candidate
        for candidate in candidates[_SOURCE_RELEVANCE_PREFIX:]
        if candidate.promotable and candidate.recovery in {"court_term", "locator"}
    )
    local_promoted = next(forced_candidates, None)
    if local_promoted is not None:
        return _candidates_with_promotion(
            candidates, same_authority, local_promoted, limit
        )
    return _promote_missing_authority_candidate(
        pool,
        candidates,
        same_authority,
        relevance_floor,
        limit,
    )


def _select_same_authority_candidates(
    pool: _SourceCandidatePool,
    candidates: tuple[_SourceCandidate, ...],
    relevance_floor: float,
    limit: int,
) -> tuple[_SourceCandidate, ...]:
    selected = list(candidates[:_SOURCE_RELEVANCE_PREFIX])
    original_positions = {
        candidate.record_id: index for index, candidate in enumerate(candidates)
    }
    weights = dict(enumerate(pool.facet_weights))
    if weights:
        authorities = tuple(candidate.authority_id for candidate in selected)
        dominant_authority = max(authorities, key=authorities.count)
        selected_ids = {candidate.record_id for candidate in selected}
        covered_facets = {
            index
            for candidate in selected
            if candidate.authority_id == dominant_authority
            for index in candidate.matched_facet_indexes
        }
        covered_facets.update(
            index
            for fact in pool.grounded
            if fact.authority_id == dominant_authority
            for index in fact.matched_facet_indexes
        )
        eligible = tuple(
            candidate
            for candidate in candidates[_SOURCE_RELEVANCE_PREFIX:]
            if candidate.authority_id == dominant_authority
            and candidate.retrieval_score >= relevance_floor * _SOURCE_SCORE_FLOOR
        )
        for _ in range(limit - _SOURCE_RELEVANCE_PREFIX):
            ranked: list[tuple[float, int, str, _SourceCandidate]] = []
            for candidate in eligible:
                record_id = candidate.record_id
                if record_id in selected_ids:
                    continue
                facet_weight = max(
                    (
                        weights[index]
                        for index in candidate.matched_facet_indexes - covered_facets
                    ),
                    default=0.0,
                )
                if facet_weight <= 0:
                    continue
                adjacent = any(
                    selected_candidate.authority_id == dominant_authority
                    and abs(candidate.ordinal - selected_candidate.ordinal) == 1
                    for selected_candidate in selected
                )
                selector_score = (
                    candidate.retrieval_score / relevance_floor
                    + _SOURCE_FACET_WEIGHT * facet_weight
                    + (_SOURCE_ADJACENCY_WEIGHT if adjacent else 0.0)
                )
                ranked.append(
                    (
                        -selector_score,
                        original_positions[record_id],
                        record_id,
                        candidate,
                    )
                )
            if not ranked:
                break
            chosen = min(ranked, key=lambda item: item[:3])[3]
            selected.append(chosen)
            selected_ids.add(chosen.record_id)
            covered_facets.update(chosen.matched_facet_indexes)

    selected = list(
        {
            candidate.record_id: candidate for candidate in (*selected, *candidates)
        }.values()
    )[:limit]
    return tuple(sorted(selected, key=candidates.index))


def _promote_missing_authority_candidate(
    pool: _SourceCandidatePool,
    candidates: tuple[_SourceCandidate, ...],
    selected_candidates: tuple[_SourceCandidate, ...],
    relevance_floor: float,
    limit: int,
) -> tuple[_SourceCandidate, ...]:
    selected_authorities = {candidate.authority_id for candidate in selected_candidates}
    grounded_authorities = {fact.authority_id for fact in pool.grounded}
    promoted: _SourceCandidate | None = None
    for candidate in candidates[_SOURCE_RELEVANCE_PREFIX:]:
        if candidate.recovery != "global" and not candidate.promotable:
            continue
        if candidate.recovery == "global" and not candidate.introduces_authority(
            selected_authorities | grounded_authorities, relevance_floor
        ):
            continue
        if candidate.evidence_count >= 2 or candidate.primary_text_evidence:
            promoted = candidate
            break
    if promoted is None:
        return selected_candidates

    return _candidates_with_promotion(
        candidates,
        selected_candidates,
        promoted,
        limit,
    )


def _candidates_with_promotion(
    candidates: tuple[_SourceCandidate, ...],
    selected_candidates: tuple[_SourceCandidate, ...],
    promoted: _SourceCandidate,
    limit: int,
) -> tuple[_SourceCandidate, ...]:
    fixed_prefix = candidates[:_SOURCE_RELEVANCE_PREFIX]
    covered_facets = {
        index for candidate in fixed_prefix for index in candidate.matched_facet_indexes
    }
    selected_tail = tuple(
        sorted(
            (
                candidate
                for candidate in selected_candidates
                if candidate not in fixed_prefix and candidate != promoted
            ),
            key=lambda candidate: (
                -len(candidate.matched_facet_indexes - covered_facets),
                candidates.index(candidate),
            ),
        )
    )
    prioritized = (
        *fixed_prefix,
        promoted,
        *selected_tail,
        *selected_candidates,
        *candidates,
    )
    selected = tuple(
        {candidate.record_id: candidate for candidate in prioritized}.values()
    )[:limit]
    return tuple(sorted(selected, key=candidates.index))


def _provision_facts(
    connection: sqlite3.Connection,
    record_ids: tuple[str, ...],
) -> dict[str, _ProvisionFact]:
    placeholders = ", ".join("?" for _ in record_ids)
    with _database_failure("source-order lookup failed"):
        positions = {
            str(record_id): _ProvisionFact(
                authority_id=str(authority_id),
                ordinal=int(ordinal),
            )
            for record_id, authority_id, ordinal in connection.execute(
                f"""
                SELECT provision_id, authority_id, ordinal
                FROM authority_provisions
                WHERE provision_id IN ({placeholders})
                """,
                record_ids,
            )
        }
    if len(positions) != len(record_ids):
        raise _invalid_database("source search found an unpositioned provision")
    return positions
