"""Bounded lexical retrieval over one accepted registry."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Collection, Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass

from ._artifacts import SEARCH_TOKENIZER, normalize_search
from ._record_types import RECORD_MODELS
from ._registry_contracts import (
    RegistryQueryError,
    RegistryQueryFailure,
    SearchHit,
    SearchResult,
)
from ._registry_integrity import RegistryIntegrityError, RegistryIntegrityFailure
from ._rule_structure import (
    RULE_NUMBER_PATTERN,
    canonical_rule_number,
    rule_reference_parts,
)
from .model import CoverageStatus, VerificationStatus

_RULE_REFERENCE_RE = re.compile(r"\brules?\s+(\d+(?:\.\d+)*)\b")
_EXACT_RULE_NUMBER_RE = re.compile(
    rf"^(?:(?:rule|r\.)\s*)?({RULE_NUMBER_PATTERN})$", re.I,
)
_EXACT_RULE_REFERENCE_BOOST = 20.0
_CHILD_RULE_REFERENCE_BOOST = 15.0
_EXACT_PHRASE_BOOST = 10.0
_PRIMARY_MATCH_BOOST = 6.0
_MATCHED_FIELD_BOOST = 1.5
_MATCHED_TOKEN_BOOST = 2.0
_SEARCH_RERANK_CANDIDATES = 200
_MAX_SEARCHABLE_QUERY_TOKENS = 64
_AUTHORITY_CONTEXT_SEEDS = 5
_AUTHORITY_DIVERSE_MATCHES = 5
_AUTHORITY_CONTEXT_DISTANCE = 2
_AUTHORITY_MAX_CONTEXT = 4
_EVIDENCE_IGNORED_LEXEMES = frozenset({"s"})
_QUERY_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "do",
        "does",
        "how",
        "i",
        "is",
        "it",
        "of",
        "or",
        "please",
        "the",
        "this",
        "to",
        "what",
        "when",
        "where",
        "which",
        "who",
    }
)
_QUERY_EXPANSIONS = {
    "commence": ("originating", "process"),
    "commenced": ("originating", "process"),
    "commencement": ("originating", "process"),
    "commencing": ("originating", "process"),
    "confirm": ("confirmation",),
    "confirmed": ("confirmation",),
    "deliver": ("delivery",),
    "delivered": ("delivery",),
    "discontinue": ("discontinuance",),
    "discontinued": ("discontinuance",),
    "file": ("filing",),
    "filed": ("filing",),
    "issued": ("issuance",),
    "issuing": ("issuance",),
    "move": ("motion",),
    "moving": ("motion",),
    "put": ("upload",),
    "puts": ("upload",),
    "renew": ("renewal",),
    "renewed": ("renewal",),
    "serve": ("service",),
    "served": ("service",),
}


@dataclass(frozen=True)
class _ValidatedSearchQuery:
    normalized: str
    tokens: tuple[str, ...]
    retained_tokens: tuple[str, ...]
    token_occurrences: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _AuthorityPassageSelection:
    matched_provision_ids: tuple[str, ...]
    context_provision_ids: tuple[str, ...]
    truncated: bool

    @property
    def provision_ids(self) -> tuple[str, ...]:
        return self.matched_provision_ids + self.context_provision_ids


@dataclass(frozen=True, slots=True)
class _AuthorityProvisionStructure:
    parents: dict[str, str | None]
    roots: dict[str, str]
    root_order: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _LexicalCandidate:
    record_kind: str
    record_id: str
    display_label: str
    verification_status: VerificationStatus
    coverage_status: CoverageStatus | None
    retrieval_score: float
    matched_fields: tuple[str, ...]

    @property
    def order(self) -> tuple[float, str, str]:
        return (-self.retrieval_score, self.record_kind, self.record_id)


@dataclass(frozen=True, slots=True)
class _FtsEvidenceProjection:
    all_match_ids: tuple[frozenset[str], ...]
    primary_match_ids: tuple[frozenset[str], ...]


def _invalid_database(message: str) -> RegistryIntegrityError:
    return RegistryIntegrityError(RegistryIntegrityFailure.DATABASE_INVALID, message)


@contextmanager
def _database_failure(message: str) -> Iterator[None]:
    try:
        yield
    except sqlite3.Error as error:
        raise _invalid_database(message) from error


def search_registry(
    connection: sqlite3.Connection,
    query: str,
    record_kinds: Collection[str] | None,
    limit: int,
) -> SearchResult:
    """Validate, execute, and rerank one bounded lexical search."""

    validated = _validated_query(query, limit)
    kinds = _search_kinds(record_kinds)
    if not validated.tokens or not kinds:
        return SearchResult(
            original_query=query,
            normalized_query=validated.normalized,
            hits=(),
            truncated=False,
        )
    authority_only = kinds == ("authority",)
    tokens = validated.retained_tokens if authority_only else validated.tokens
    candidates = _lexical_candidates(
        connection,
        validated.normalized,
        tokens,
        kinds,
        limit,
        require_all_primary_tokens=authority_only,
    )
    return SearchResult(
        original_query=query,
        normalized_query=validated.normalized,
        hits=_search_hits(candidates[:limit]),
        truncated=len(candidates) > limit,
    )


def search_authority_provisions(
    connection: sqlite3.Connection,
    authority_id: str,
    query: str,
    limit: int,
) -> _AuthorityPassageSelection:
    """Search exact provision text within one already-identified authority."""

    validated = _validated_query(query, limit)
    if not validated.tokens:
        raise RegistryQueryError(
            RegistryQueryFailure.INVALID_QUERY,
            "authority search requires at least one searchable term",
        )
    exact = _exact_authority_pinpoints(connection, authority_id, query)
    if exact:
        exact_matched = exact[:limit]
        structure = _authority_provision_structure(connection, authority_id)
        ancestors = _authority_context_candidates(
            structure, exact_matched, include_neighbours=False,
        )
        exact_context = ancestors[:limit - len(exact_matched)]
        return _AuthorityPassageSelection(
            matched_provision_ids=exact_matched,
            context_provision_ids=exact_context,
            truncated=(
                len(exact) > len(exact_matched)
                or len(ancestors) > len(exact_context)
            ),
        )
    candidates = _lexical_candidates(
        connection,
        validated.normalized,
        validated.tokens,
        ("provision",),
        limit,
        authority_id=authority_id,
    )
    structure = _authority_provision_structure(connection, authority_id)
    leaders = list(_diverse_authority_matches(candidates, structure.roots))

    context_limit = (
        min(_AUTHORITY_MAX_CONTEXT, max(1, limit // 2))
        if limit > 1
        else 0
    )
    matched = leaders[: limit - context_limit]
    context_candidates = _authority_context_candidates(
        structure,
        tuple(matched[:_AUTHORITY_CONTEXT_SEEDS]),
    )
    structurally_selected = context_candidates[:context_limit]
    leader_ids = frozenset(leaders)
    matched_ids = set(matched)
    for provision_id in structurally_selected:
        if provision_id in leader_ids and provision_id not in matched_ids:
            matched.append(provision_id)
            matched_ids.add(provision_id)
    context = [
        provision_id
        for provision_id in structurally_selected
        if provision_id not in leader_ids and provision_id not in matched_ids
    ]
    selected = {*matched, *context}
    for provision_id in leaders:
        if len(selected) == limit:
            break
        if provision_id not in selected:
            matched.append(provision_id)
            selected.add(provision_id)

    available = {
        *(candidate.record_id for candidate in candidates),
        *context_candidates,
    }
    return _AuthorityPassageSelection(
        matched_provision_ids=tuple(matched),
        context_provision_ids=tuple(context),
        truncated=bool(available - selected),
    )


def _rule_address(value: str) -> tuple[str, tuple[str, ...]] | None:
    parts = rule_reference_parts(value)
    if parts is not None:
        return parts[0], tuple(label.casefold() for label in parts[1])
    match = _EXACT_RULE_NUMBER_RE.fullmatch(" ".join(value.split()))
    return (canonical_rule_number(match.group(1)), ()) if match is not None else None


def _exact_authority_pinpoints(
    connection: sqlite3.Connection,
    authority_id: str,
    query: str,
) -> tuple[str, ...]:
    """Resolve declared pinpoints, without treating citation words as a topic.

    Rule-number shorthand is accepted only inside a Rules authority. Literal
    pinpoints work for any source. Duplicate pinpoints remain separate matches.
    """

    normalized = " ".join(query.casefold().split())
    with _database_failure("exact authority pinpoint lookup failed"):
        authority = connection.execute(
            """
            SELECT json_extract(payload_json, '$.authority_kind')
            FROM records WHERE record_kind = 'authority' AND record_id = ?
            """,
            (authority_id,),
        ).fetchone()
        address = _rule_address(query) if authority and authority[0] == "rules" else None
        return tuple(
            str(provision_id)
            for provision_id, pinpoint in connection.execute(
                """
                SELECT positions.provision_id,
                       json_extract(records.payload_json, '$.pinpoint')
                FROM authority_provisions AS positions
                JOIN records ON records.record_kind = 'provision'
                    AND records.record_id = positions.provision_id
                WHERE positions.authority_id = ?
                ORDER BY positions.ordinal
                """,
                (authority_id,),
            )
            if " ".join(str(pinpoint).casefold().split()) == normalized
            or (address is not None and _rule_address(str(pinpoint)) == address)
        )


def _diverse_authority_matches(
    candidates: Sequence[_LexicalCandidate],
    roots: dict[str, str],
) -> tuple[str, ...]:
    """Put a few distinct roots first without discarding sibling matches."""

    diverse: list[str] = []
    seen_roots: set[str] = set()
    for candidate in candidates:
        root_id = roots.get(candidate.record_id)
        if root_id is None or root_id in seen_roots:
            continue
        seen_roots.add(root_id)
        diverse.append(candidate.record_id)
        if len(diverse) == _AUTHORITY_DIVERSE_MATCHES:
            break
    selected = set(diverse)
    return (
        *diverse,
        *(
            candidate.record_id
            for candidate in candidates
            if candidate.record_id in roots and candidate.record_id not in selected
        ),
    )


def _authority_provision_structure(
    connection: sqlite3.Connection,
    authority_id: str,
) -> _AuthorityProvisionStructure:
    with _database_failure("authority provision structure lookup failed"):
        rows = tuple(
            connection.execute(
                """
                SELECT provision_id, parent_provision_id
                FROM authority_provisions
                WHERE authority_id = ?
                ORDER BY ordinal
                """,
                (authority_id,),
            )
        )
    parents = {
        str(provision_id): (str(parent_id) if parent_id is not None else None)
        for provision_id, parent_id in rows
    }
    roots: dict[str, str] = {}
    for provision_id in parents:
        root_id = provision_id
        parent_id = parents[root_id]
        while parent_id is not None:
            root_id = parent_id
            parent_id = parents[root_id]
        roots[provision_id] = root_id
    return _AuthorityProvisionStructure(
        parents=parents,
        roots=roots,
        root_order=tuple(dict.fromkeys(roots.values())),
    )


def _authority_context_candidates(
    structure: _AuthorityProvisionStructure,
    seeds: tuple[str, ...],
    *,
    include_neighbours: bool = True,
) -> tuple[str, ...]:
    ancestor_chains: list[tuple[str, ...]] = []
    for seed in seeds:
        ancestor_chain: list[str] = []
        ancestor = structure.parents[seed]
        while ancestor is not None:
            ancestor_chain.append(ancestor)
            ancestor = structure.parents[ancestor]
        ancestor_chains.append(tuple(ancestor_chain))

    selected: list[str] = []
    seen = set(seeds)
    for depth in range(max((len(chain) for chain in ancestor_chains), default=0)):
        for chain in ancestor_chains:
            if depth < len(chain) and chain[depth] not in seen:
                seen.add(chain[depth])
                selected.append(chain[depth])

    if not include_neighbours:
        return tuple(selected)

    positions = {
        provision_id: index
        for index, provision_id in enumerate(structure.root_order)
    }
    seed_roots = tuple(
        dict.fromkeys(structure.roots[seed] for seed in seeds)
    )
    neighbour_support: dict[str, tuple[int, int]] = {}
    for distance in range(1, _AUTHORITY_CONTEXT_DISTANCE + 1):
        for root_id in seed_roots:
            position = positions[root_id]
            for neighbour_position in (position - distance, position + distance):
                if not 0 <= neighbour_position < len(structure.root_order):
                    continue
                neighbour = structure.root_order[neighbour_position]
                if neighbour in seed_roots:
                    continue
                support, nearest = neighbour_support.get(
                    neighbour,
                    (0, _AUTHORITY_CONTEXT_DISTANCE + 1),
                )
                neighbour_support[neighbour] = (
                    support + 1,
                    min(nearest, distance),
                )
    for neighbour in sorted(
        neighbour_support,
        key=lambda item: (
            -neighbour_support[item][0],
            neighbour_support[item][1],
            positions[item],
        ),
    ):
        if neighbour not in seen:
            seen.add(neighbour)
            selected.append(neighbour)

    return tuple(selected)


def _validated_query(
    query: str,
    limit: int,
) -> _ValidatedSearchQuery:
    if not 1 <= limit <= 40:
        raise RegistryQueryError(
            RegistryQueryFailure.INVALID_BOUNDS,
            "search limit must be between 1 and 40",
        )
    if len(query) > 1000:
        raise RegistryQueryError(
            RegistryQueryFailure.QUERY_TOO_LONG,
            "search query cannot exceed 1,000 characters",
        )
    try:
        query.encode("utf-8")
    except UnicodeEncodeError as error:
        raise RegistryQueryError(
            RegistryQueryFailure.INVALID_QUERY,
            "search query must contain valid Unicode scalar values",
        ) from error
    if "\x00" in query:
        raise RegistryQueryError(
            RegistryQueryFailure.INVALID_QUERY,
            "search query cannot contain NUL",
        )
    normalized = normalize_search(query)
    token_occurrences = tuple(normalized.split())
    all_tokens = tuple(dict.fromkeys(token_occurrences))
    if any(len(token) > 64 for token in all_tokens):
        raise RegistryQueryError(
            RegistryQueryFailure.TOKEN_TOO_LONG,
            "search tokens cannot exceed 64 characters",
        )
    retained = tuple(token for token in all_tokens if token not in _QUERY_STOPWORDS)
    if len(retained or all_tokens) > _MAX_SEARCHABLE_QUERY_TOKENS:
        raise RegistryQueryError(
            RegistryQueryFailure.TOO_MANY_TOKENS,
            "search query cannot exceed 64 unique searchable tokens",
        )
    expanded = [*retained]
    for token in retained:
        expanded.extend(_QUERY_EXPANSIONS.get(token, ()))
    if "how long" in normalized:
        expanded.extend(("deadline", "period", "window"))
    if "what belongs" in normalized:
        expanded.append("contents")
    if "what happens" in normalized:
        expanded.append("consequences")
    retained_set = set(retained)
    if (
        "motion" in retained_set
        and {"material", "materials"} & retained_set
        and {"serve", "served", "service", "file", "filed", "filing"} & retained_set
    ):
        expanded.extend(("record", "factum", "deadline"))
    if (
        "toronto" in retained
        and {
            "file",
            "filing",
            "issuance",
            "issued",
            "issuing",
        }
        & retained_set
    ):
        expanded.extend(("ocpp", "ontario", "courts", "public", "portal"))
    tokens = tuple(dict.fromkeys(expanded))
    return _ValidatedSearchQuery(
        normalized=normalized,
        tokens=tokens or all_tokens,
        retained_tokens=retained or all_tokens,
        token_occurrences=token_occurrences,
    )


def _search_kinds(record_kinds: Collection[str] | None) -> tuple[str, ...]:
    if record_kinds is None:
        return tuple(RECORD_MODELS)
    requested = {record_kinds} if isinstance(record_kinds, str) else set(record_kinds)
    if requested - set(RECORD_MODELS):
        raise RegistryQueryError(
            RegistryQueryFailure.INVALID_RECORD_KIND,
            "search record kind is not accepted",
        )
    return tuple(kind for kind in RECORD_MODELS if kind in requested)


def _lexical_candidates(
    connection: sqlite3.Connection,
    normalized: str,
    tokens: tuple[str, ...],
    kinds: tuple[str, ...],
    limit: int,
    *,
    authority_id: str | None = None,
    record_ids: tuple[str, ...] = (),
    require_all_primary_tokens: bool = False,
) -> list[_LexicalCandidate]:
    match_expression = (
        " AND ".join(
            _fts_expression((token,), field="primary_text") for token in tokens
        )
        if require_all_primary_tokens
        else _fts_expression(tokens)
    )
    placeholders = ", ".join("?" for _ in kinds)
    token_matches = " UNION ALL ".join(
        "SELECT rowid FROM search_fts WHERE search_fts MATCH ? "
        "AND rowid BETWEEN (SELECT first FROM eligible_bounds) "
        "AND (SELECT last FROM eligible_bounds)"
        for _ in tokens
    )
    record_filter = ""
    if record_ids:
        record_placeholders = ", ".join("?" for _ in record_ids)
        record_filter = f"AND documents.record_id IN ({record_placeholders})"
    source_join = ""
    if authority_id is not None:
        source_join = """
        JOIN authority_provisions AS source_positions
            ON source_positions.provision_id = documents.record_id
            AND source_positions.authority_id = ?
        """
    source_parameters = (authority_id,) if authority_id is not None else ()
    # Range bounds prune FTS scans; the exact filters still exclude any gaps.
    statement = f"""
        WITH eligible_bounds(first, last) AS (
            SELECT MIN(documents.rowid), MAX(documents.rowid)
            FROM search_documents AS documents
            {source_join}
            WHERE documents.record_kind IN ({placeholders})
                {record_filter}
        ),
        token_matches(rowid) AS (
            {token_matches}
        ),
        token_coverage(rowid, matched_token_count) AS (
            SELECT rowid, COUNT(*)
            FROM token_matches
            GROUP BY rowid
        )
        SELECT
            documents.record_kind,
            documents.record_id,
            documents.display_label,
            records.verification_status,
            records.coverage_status,
            bm25(search_fts, 10.0, 8.0, 6.0, 1.0) AS weighted_rank,
            highlight(search_fts, 0, '<match>', '</match>')
                != documents.primary_text,
            highlight(search_fts, 1, '<match>', '</match>')
                != documents.aliases_text,
            highlight(search_fts, 2, '<match>', '</match>')
                != documents.cues_text,
            highlight(search_fts, 3, '<match>', '</match>')
                != documents.context_text,
            documents.primary_text || ' ' || documents.aliases_text || ' ' ||
                documents.cues_text || ' ' || documents.context_text AS indexed_text,
            token_coverage.matched_token_count
        FROM search_fts
        JOIN search_documents AS documents
            ON documents.rowid = search_fts.rowid
        JOIN records
            ON records.record_kind = documents.record_kind
            AND records.record_id = documents.record_id
        {source_join}
        JOIN token_coverage
            ON token_coverage.rowid = search_fts.rowid
        WHERE search_fts MATCH ?
            AND search_fts.rowid BETWEEN (SELECT first FROM eligible_bounds)
                AND (SELECT last FROM eligible_bounds)
            AND documents.record_kind IN ({placeholders})
            {record_filter}
        ORDER BY
            token_coverage.matched_token_count DESC,
            weighted_rank,
            documents.record_kind,
            documents.record_id
        LIMIT ?
    """
    candidate_limit = max(limit + 1, _SEARCH_RERANK_CANDIDATES)
    with _database_failure("SQLite lexical search failed"):
        rows = connection.execute(
            statement,
            (
                *source_parameters,
                *kinds,
                *record_ids,
                *(_fts_expression((token,)) for token in tokens),
                *source_parameters,
                match_expression,
                *kinds,
                *record_ids,
                candidate_limit,
            ),
        )
        fields = ("primary", "aliases", "cues", "context")
        query_references = _rule_references(normalized)
        candidates: list[_LexicalCandidate] = []
        for (
            record_kind,
            record_id,
            display_label,
            verification_status,
            coverage_status,
            weighted_rank,
            *evidence,
        ) in rows:
            matched_fields = tuple(
                field
                for field, field_matched in zip(fields, evidence[:4], strict=True)
                if field_matched
            )
            indexed_text = str(evidence[4])
            candidates.append(
                _LexicalCandidate(
                    record_kind=str(record_kind),
                    record_id=str(record_id),
                    display_label=str(display_label),
                    verification_status=VerificationStatus(verification_status),
                    coverage_status=(
                        CoverageStatus(coverage_status)
                        if coverage_status is not None
                        else None
                    ),
                    retrieval_score=_retrieval_score(
                        indexed_text=indexed_text,
                        normalized_query=normalized,
                        weighted_rank=float(weighted_rank),
                        matched_fields=matched_fields,
                        matched_token_count=int(evidence[5]),
                        query_references=query_references,
                    ),
                    matched_fields=matched_fields,
                )
            )
        return sorted(candidates, key=lambda candidate: candidate.order)


def _project_fts(
    connection: sqlite3.Connection,
    aspect_groups: tuple[tuple[str, ...], ...],
    record_ids: tuple[str, ...],
    record_kind: str,
) -> _FtsEvidenceProjection:
    if not aspect_groups or not record_ids:
        empty_matches: tuple[frozenset[str], ...] = (frozenset(),) * len(aspect_groups)
        return _FtsEvidenceProjection(
            all_match_ids=empty_matches,
            primary_match_ids=empty_matches,
        )
    requested_rows = ", ".join("(?)" for _ in record_ids)
    # Keep requested documents outermost instead of rescanning a record kind.
    aspect_queries = " UNION ALL ".join(
        f"SELECT {index} AS aspect_index, documents.record_id, "
        "highlight(search_fts, 0, '<match>', '</match>') != primary_text "
        "FROM requested_documents AS documents CROSS JOIN search_fts "
        "WHERE search_fts.rowid = documents.rowid AND search_fts MATCH ?"
        for index in range(len(aspect_groups))
    )
    with _database_failure("source-aspect lookup failed"):
        rows = connection.execute(
            f"""
            WITH requested(record_id) AS (VALUES {requested_rows}),
            requested_documents AS (
                SELECT documents.rowid, documents.record_id
                FROM requested
                JOIN search_documents AS documents
                    ON requested.record_id = documents.record_id
                WHERE documents.record_kind = ?
            )
            {aspect_queries}
            ORDER BY aspect_index, record_id
            """,
            (
                *record_ids,
                record_kind,
                *(_fts_expression(group) for group in aspect_groups),
            ),
        )
        all_matches = [set[str]() for _ in aspect_groups]
        primary_matches = [set[str]() for _ in aspect_groups]
        for aspect_index, record_id, primary_matched in rows:
            index = int(aspect_index)
            all_matches[index].add(str(record_id))
            if primary_matched:
                primary_matches[index].add(str(record_id))
        return _FtsEvidenceProjection(
            all_match_ids=tuple(frozenset(items) for items in all_matches),
            primary_match_ids=tuple(frozenset(items) for items in primary_matches),
        )


def _fts_member_sequences(
    aspect_groups: tuple[tuple[str, ...], ...],
) -> tuple[frozenset[tuple[str, ...]], ...]:
    if not aspect_groups:
        return ()
    members = tuple(
        (group_index, member)
        for group_index, group in enumerate(aspect_groups)
        for member in group
    )
    with (
        _database_failure("source tokenizer probe failed"),
        closing(sqlite3.connect(":memory:")) as tokenizer,
    ):
        tokenizer.execute(
            "CREATE VIRTUAL TABLE token_probe USING fts5("
            f"value, tokenize='{SEARCH_TOKENIZER}')"
        )
        tokenizer.executemany(
            "INSERT INTO token_probe(rowid, value) VALUES (?, ?)",
            ((index, member) for index, (_, member) in enumerate(members, start=1)),
        )
        tokenizer.execute(
            "CREATE VIRTUAL TABLE token_vocabulary "
            "USING fts5vocab(token_probe, 'instance')"
        )
        member_lexemes: list[list[str]] = [list() for _ in members]
        for document_id, lexeme, _ in tokenizer.execute(
            "SELECT doc, term, offset FROM token_vocabulary ORDER BY doc, offset"
        ):
            normalized = str(lexeme)
            if normalized not in _EVIDENCE_IGNORED_LEXEMES:
                member_lexemes[int(document_id) - 1].append(normalized)
    sequences: list[set[tuple[str, ...]]] = [set() for _ in aspect_groups]
    for (group_index, _), lexemes in zip(members, member_lexemes, strict=True):
        if lexemes:
            sequences[group_index].add(tuple(lexemes))
    return tuple(frozenset(items) for items in sequences)


def _search_hits(
    candidates: Sequence[_LexicalCandidate],
) -> tuple[SearchHit, ...]:
    return tuple(
        SearchHit(
            record_kind=candidate.record_kind,
            record_id=candidate.record_id,
            display_label=candidate.display_label,
            verification_status=candidate.verification_status,
            coverage_status=candidate.coverage_status,
            retrieval_score=candidate.retrieval_score,
            matched_fields=candidate.matched_fields,
            rank=rank,
        )
        for rank, candidate in enumerate(candidates, start=1)
    )


def _fts_expression(
    tokens: tuple[str, ...],
    *,
    field: str | None = None,
) -> str:
    escaped = (token.replace('"', '""') for token in tokens)
    expression = " OR ".join('"' + token + '"' for token in escaped)
    return f"{field} : ({expression})" if field is not None else expression


def _rule_references(value: str) -> frozenset[str]:
    return frozenset(_RULE_REFERENCE_RE.findall(value.casefold()))


def _retrieval_score(
    *,
    indexed_text: str,
    normalized_query: str,
    weighted_rank: float,
    matched_fields: tuple[str, ...],
    matched_token_count: int,
    query_references: frozenset[str],
) -> float:
    document = normalize_search(indexed_text)
    citation_boost = 0.0
    if query_references:
        document_references = _rule_references(document)
        citation_boost = sum(
            _reference_boost(query_reference, document_references)
            for query_reference in query_references
        )
    matched_field_count = len(matched_fields)
    exact_phrase = (
        len(normalized_query.split()) > 1
        and re.search(
            rf"(?<!\w){re.escape(normalized_query)}(?!\w)",
            document,
        )
        is not None
    )
    return (
        -weighted_rank
        + citation_boost
        + (_EXACT_PHRASE_BOOST if exact_phrase else 0.0)
        + (_PRIMARY_MATCH_BOOST if "primary" in matched_fields else 0.0)
        + _MATCHED_FIELD_BOOST * max(0, matched_field_count - 1)
        + _MATCHED_TOKEN_BOOST * max(0, matched_token_count - 1)
    )


def _reference_boost(
    query_reference: str,
    document_references: frozenset[str],
) -> float:
    if query_reference in document_references:
        return _EXACT_RULE_REFERENCE_BOOST
    if any(
        reference.startswith(f"{query_reference}.") for reference in document_references
    ):
        return _CHILD_RULE_REFERENCE_BOOST
    return 0.0
