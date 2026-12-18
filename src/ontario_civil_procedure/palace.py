"""Explore one bounded room in the compiled issue palace."""

from __future__ import annotations

import re
from collections import defaultdict
from math import sqrt

from ._artifacts import normalize_search
from ._packet_grounding import collect_grounded_material
from ._source_references import source_references
from .model import (
    AuthorityMetadata,
    Form,
    IssueRoom,
    PalaceRelation,
    Proposition,
    Provision,
    TargetKind,
)
from .packets import (
    AuthoritySearchHit,
    GroundedJourneyRoom,
    GroundedSource,
    IssueExplorationResult,
    IssueJourneyResult,
    JourneyEdge,
    PalaceSearchHit,
    PalaceSearchMatch,
    PalaceSearchResult,
    SourceSearchHit,
)
from .registry import (
    Registry,
    RegistryEdge,
    RegistryQueryError,
    RegistryQueryFailure,
    RelationDirection,
)

_MAX_EXPLORED_ISSUES = 50
_MAX_JOURNEY_ISSUES = 20
_MAX_SEARCH_LINKED_RECORDS = 100
_MAX_JOURNEY_LINKED_RECORDS = 95
_MAX_EXPLORE_LINKED_RECORDS = 50
_MAX_GRAPH_EDGES = 500
_MAX_SEARCH_RESULTS = 5
_SEARCH_CANDIDATES = 40
_MAX_SEARCH_GROUNDED_PROVISIONS = 20
_MAX_SEARCH_FORMS_PER_ROOM = 8
_ROOM_CORROBORATION_BOOST = 2.0
_JOURNEY_RELATION_DIRECTIONS = {
    PalaceRelation.PREREQUISITE_FOR: RelationDirection.OUTGOING,
    PalaceRelation.ALTERNATIVE_TO: RelationDirection.BOTH,
    PalaceRelation.EXCEPTION_TO: RelationDirection.BOTH,
    PalaceRelation.REMEDY_FOR: RelationDirection.BOTH,
}


def search_palace(
    registry: Registry,
    query: str,
    *,
    limit: int = 3,
) -> PalaceSearchResult:
    """Find source-grounded Palace rooms from ordinary wording."""

    if not 1 <= limit <= _MAX_SEARCH_RESULTS:
        raise RegistryQueryError(
            RegistryQueryFailure.INVALID_BOUNDS,
            "Palace search limit must be between 1 and 5",
        )

    result = registry.search(
        query,
        record_kinds={"issue", "proposition", "form"},
        limit=_SEARCH_CANDIDATES,
    )
    if not result.normalized_query:
        raise RegistryQueryError(
            RegistryQueryFailure.INVALID_QUERY,
            "Palace search requires at least one searchable term",
        )
    form_query = re.search(r"\bforms?\b", result.normalized_query) is not None
    search_hits = result.hits
    search_truncated = result.truncated
    form_issue_counts: dict[str, int] = {}
    form_title_coverage: dict[str, float] = {}
    exact_form_numbers: set[str] = set()
    named_forms: set[str] = set()
    form_result = registry.search(
        query,
        record_kinds={"form"},
        limit=_SEARCH_CANDIDATES,
    )
    query_tokens = set(re.findall(r"\w+", result.normalized_query))
    forms_by_id = {
        hit.record_id: registry.form(hit.record_id) for hit in form_result.hits
    }
    for form_id, form in forms_by_id.items():
        title_tokens = set(re.findall(r"\w+", normalize_search(form.title)))
        title_tokens.difference_update(
            re.findall(r"\w+", normalize_search(form.form_number))
        )
        form_title_coverage[form_id] = (
            len(query_tokens.intersection(title_tokens)) / len(title_tokens)
            if title_tokens
            else 0.0
        )
        if len(title_tokens) >= 2 and title_tokens <= query_tokens:
            named_forms.add(form_id)
        if _query_names_form_number(
            result.normalized_query,
            form.form_number,
        ):
            exact_form_numbers.add(form_id)
    preferred_form_ids = set(forms_by_id) if form_query else named_forms
    if preferred_form_ids:
        preferred_form_hits = tuple(
            hit for hit in form_result.hits if hit.record_id in preferred_form_ids
        )
        form_issue_counts = {
            form_id: len(forms_by_id[form_id].issue_ids)
            for form_id in preferred_form_ids
        }
        form_keys = {(hit.record_kind, hit.record_id) for hit in preferred_form_hits}
        search_hits = (
            *(
                hit
                for hit in result.hits
                if (hit.record_kind, hit.record_id) not in form_keys
            ),
            *preferred_form_hits,
        )
        search_truncated = search_truncated or form_result.truncated
    matches_by_issue: dict[
        str,
        list[tuple[int, float, PalaceSearchMatch]],
    ] = defaultdict(list)
    for hit in search_hits:
        issue_ids: tuple[str, ...]
        if hit.record_kind == "issue":
            issue = registry.issue(hit.record_id)
            issue_ids = (issue.issue_id,)
            match = PalaceSearchMatch(
                record_kind="issue",
                record_id=issue.issue_id,
                matched_fields=hit.matched_fields,
            )
        elif hit.record_kind == "proposition":
            proposition = registry.proposition(hit.record_id)
            issue_ids = proposition.issue_ids
            match = PalaceSearchMatch(
                record_kind="proposition",
                record_id=proposition.proposition_id,
                proposition_role=proposition.role,
                matched_fields=hit.matched_fields,
            )
        else:
            form = registry.form(hit.record_id)
            issue_ids = form.issue_ids
            match = PalaceSearchMatch(
                record_kind="form",
                record_id=form.form_id,
                matched_fields=hit.matched_fields,
            )
        for issue_id in issue_ids:
            matches_by_issue[issue_id].append((hit.rank, hit.retrieval_score, match))

    candidates = [
        (
            _room_score(matches),
            min(item[0] for item in matches),
            issue_id,
            matches,
        )
        for issue_id, matches in matches_by_issue.items()
    ]
    candidates.sort(
        key=lambda item: _room_sort_key(
            item,
            preferred_form_ids=preferred_form_ids,
            form_issue_counts=form_issue_counts,
            form_title_coverage=form_title_coverage,
            exact_form_numbers=exact_form_numbers,
        )
    )
    hits: list[PalaceSearchHit] = []
    provisions_by_room: list[tuple[Provision, ...]] = []
    for rank, (score, _, issue_id, matches) in enumerate(
        candidates[:limit],
        start=1,
    ):
        issue = registry.issue(issue_id)
        ranked_matches = tuple(
            sorted(
                matches,
                key=lambda item: (
                    item[0],
                    item[2].record_kind,
                    item[2].record_id,
                ),
            )
        )
        neighborhood = registry.issue_neighborhood(
            issue_id,
            max_depth=0,
            max_issues=1,
            max_linked_records=_MAX_SEARCH_LINKED_RECORDS,
            max_edges=_MAX_GRAPH_EDGES,
        )
        attachments = tuple(
            attachment
            for attachment in neighborhood.attachments
            if isinstance(
                attachment.record,
                (AuthorityMetadata, Form, Proposition, Provision),
            )
        )
        attached_forms = tuple(
            attachment.record
            for attachment in attachments
            if isinstance(attachment.record, Form)
        )
        matched_records = tuple(
            registry.form(match.record_id)
            if match.record_kind == "form"
            else registry.proposition(match.record_id)
            for _, _, match in ranked_matches
            if match.record_kind != "issue"
        )
        forms_truncated = len(attached_forms) > _MAX_SEARCH_FORMS_PER_ROOM
        if forms_truncated:
            selected_form_ids = set(
                tuple(
                    dict.fromkeys(
                        match.record_id
                        for _, _, match in ranked_matches
                        if match.record_kind == "form"
                    )
                )[:_MAX_SEARCH_FORMS_PER_ROOM]
            )
            attachments = tuple(
                attachment
                for attachment in attachments
                if not isinstance(attachment.record, Form)
                or attachment.record.form_id in selected_form_ids
            )
            matched_records = tuple(
                record
                for record in matched_records
                if not isinstance(record, Form) or record.form_id in selected_form_ids
            )
        material = collect_grounded_material(
            registry,
            attachments,
            (),
            additional_records=matched_records,
        )
        provisions_by_room.append(material.provisions)
        hits.append(
            PalaceSearchHit(
                issue_id=issue.issue_id,
                name=issue.name,
                scope=issue.scope,
                limits=issue.limits,
                issue_routes=tuple(
                    edge
                    for edge in issue.edges
                    if edge.target_kind is TargetKind.ISSUE
                    and edge.relation is not PalaceRelation.PART_OF
                ),
                matches=tuple(item[2] for item in ranked_matches),
                propositions=material.proposition_groups,
                forms=material.forms,
                source_references=source_references(
                    registry,
                    material.provisions,
                ),
                rank=rank,
                retrieval_score=score,
                verification_status=issue.verification_status,
                coverage_status=issue.coverage,
                as_of_date=issue.as_of_date,
                verified_on=issue.verified_on,
                official_source=issue.official_source,
                grounding_truncated=(
                    neighborhood.linked_records_truncated
                    or neighborhood.edges_truncated
                    or forms_truncated
                ),
            )
        )
    grounded_sources, grounded_sources_truncated = _grounded_sources(
        registry,
        tuple(provisions_by_room),
    )
    grounded_provision_ids = {
        provision.provision_id
        for source in grounded_sources
        for provision in source.provisions
    }
    source_result = registry._search_provision_sources(
        query,
        represented_provision_ids=grounded_provision_ids,
        limit=limit,
    )
    source_hits: list[SourceSearchHit] = []
    for rank, hit in enumerate(source_result.hits, start=1):
        provision = registry.provision(hit.record_id)
        source_hits.append(
            SourceSearchHit(
                provision=provision,
                authority=registry.authority(provision.authority_id),
                source_reference=source_references(registry, (provision,))[0],
                matched_fields=hit.matched_fields,
                rank=rank,
                retrieval_score=hit.retrieval_score,
            )
        )
    source_hits_truncated = source_result.truncated
    authority_result = registry.search(
        query,
        record_kinds={"authority"},
        limit=limit,
    )
    return PalaceSearchResult(
        original_query=result.original_query,
        normalized_query=result.normalized_query,
        requested_limit=limit,
        applied_limit=limit,
        limit_capped=False,
        hits=tuple(hits),
        grounded_sources=grounded_sources,
        grounded_sources_truncated=grounded_sources_truncated,
        source_hits=tuple(source_hits),
        source_hits_truncated=source_hits_truncated,
        authority_hits=tuple(
            AuthoritySearchHit(
                authority=registry.authority(hit.record_id),
                matched_fields=hit.matched_fields,
                rank=hit.rank,
                retrieval_score=hit.retrieval_score,
            )
            for hit in authority_result.hits
        ),
        authority_hits_truncated=authority_result.truncated,
        truncated=(
            search_truncated or len(candidates) > limit or source_hits_truncated
            or authority_result.truncated
        ),
    )


def _grounded_sources(
    registry: Registry,
    provisions_by_room: tuple[tuple[Provision, ...], ...],
) -> tuple[tuple[GroundedSource, ...], bool]:
    """Expose a bounded, room-diverse packet of exact attached provisions."""

    selected_ids: list[str] = []
    seen: set[str] = set()
    depth = 0
    while len(selected_ids) < _MAX_SEARCH_GROUNDED_PROVISIONS:
        added = False
        for provisions in provisions_by_room:
            if depth >= len(provisions):
                continue
            added = True
            provision_id = provisions[depth].provision_id
            if provision_id not in seen:
                seen.add(provision_id)
                selected_ids.append(provision_id)
                if len(selected_ids) == _MAX_SEARCH_GROUNDED_PROVISIONS:
                    break
        if not added:
            break
        depth += 1

    all_ids = {
        provision.provision_id
        for provisions in provisions_by_room
        for provision in provisions
    }
    selected = registry._provisions_in_source_order(selected_ids)
    grouped: dict[str, list[Provision]] = {}
    for provision in selected:
        grouped.setdefault(provision.authority_id, []).append(provision)
    return (
        tuple(
            GroundedSource(
                authority=registry.authority(authority_id),
                provisions=tuple(provisions),
            )
            for authority_id, provisions in grouped.items()
        ),
        len(seen) < len(all_ids),
    )


def _room_sort_key(
    candidate: tuple[
        float,
        int,
        str,
        list[tuple[int, float, PalaceSearchMatch]],
    ],
    *,
    preferred_form_ids: set[str],
    form_issue_counts: dict[str, int],
    form_title_coverage: dict[str, float],
    exact_form_numbers: set[str],
) -> tuple[int, int, float, float, int, float, int, str]:
    score, first_rank, issue_id, matches = candidate
    form_matches = [
        (rank, retrieval_score, match)
        for rank, retrieval_score, match in matches
        if match.record_kind == "form" and match.record_id in preferred_form_ids
    ]
    if preferred_form_ids:
        adjusted_form_score = max(
            (
                retrieval_score / sqrt(form_issue_counts.get(match.record_id, 1))
                for _, retrieval_score, match in form_matches
            ),
            default=0.0,
        )
        return (
            0 if form_matches else 1,
            0
            if any(
                match.record_id in exact_form_numbers for _, _, match in form_matches
            )
            else 1,
            -max(
                (
                    form_title_coverage.get(match.record_id, 0.0)
                    for _, _, match in form_matches
                ),
                default=0.0,
            ),
            -adjusted_form_score,
            min(
                (rank for rank, _, _ in form_matches),
                default=_SEARCH_CANDIDATES + 1,
            ),
            -score,
            first_rank,
            issue_id,
        )
    return (0, 0, 0.0, 0.0, 0, -score, first_rank, issue_id)


def _query_names_form_number(query: str, form_number: str) -> bool:
    number = normalize_search(form_number)
    if not number or number in {"-", "unnumbered"}:
        return False
    escaped = re.escape(number)
    return any(
        re.search(pattern, query) is not None
        for pattern in (
            rf"(?<!\w)forms?(?:\s+no\.?)?\s+{escaped}(?![\w.-])",
            rf"(?<![\w.-]){escaped}\s+forms?(?!\w)",
        )
    )


def _room_score(
    matches: list[tuple[int, float, PalaceSearchMatch]],
) -> float:
    kinds = {item[2].record_kind for item in matches}
    corroboration = _ROOM_CORROBORATION_BOOST if len(kinds) > 1 else 0.0
    return max(item[1] for item in matches) + corroboration


def explore_issue(registry: Registry, issue_id: str) -> IssueExplorationResult:
    """Return one room, its neighbors, and records attached to that room."""

    graph = registry.issue_neighborhood(
        issue_id,
        max_depth=0,
        max_issues=1,
        max_linked_records=0,
        max_edges=_MAX_GRAPH_EDGES,
    )
    material_neighborhood = registry.issue_neighborhood(
        issue_id,
        max_depth=0,
        max_issues=1,
        max_linked_records=_MAX_EXPLORE_LINKED_RECORDS,
        max_edges=_MAX_GRAPH_EDGES,
    )
    material = collect_grounded_material(
        registry,
        tuple(
            attachment
            for attachment in material_neighborhood.attachments
            if isinstance(
                attachment.record,
                (AuthorityMetadata, Form, Proposition, Provision),
            )
        ),
        (),
    )
    issue = graph.issues[0]
    rule_groups = tuple(
        registry.rule_group(number, authority_id=issue.rule_authority_id)
        for number in issue.rule_groups
    )
    authorities = {item.authority_id: item for item in material.authorities}
    for group in rule_groups:
        if group.authority_id not in authorities:
            authorities[group.authority_id] = registry.authority(group.authority_id)
    adjacent_issue_ids = graph.frontier_issue_ids[:_MAX_EXPLORED_ISSUES]
    continuation_issue_ids = graph.frontier_issue_ids[_MAX_EXPLORED_ISSUES:]
    grounding_truncated_issue_ids = (
        (issue_id,)
        if material_neighborhood.linked_records_truncated
        or material_neighborhood.edges_truncated
        else ()
    )
    return IssueExplorationResult(
        issue=issue,
        adjacent_issues=tuple(registry.issue(item) for item in adjacent_issue_ids),
        rule_groups=tuple(group.metadata() for group in rule_groups),
        propositions=material.proposition_groups,
        provisions=material.provisions,
        authorities=tuple(authorities[item] for item in sorted(authorities)),
        forms=material.forms,
        continuation_issue_ids=continuation_issue_ids,
        edge_truncated_issue_ids=graph.edge_truncated_issue_ids,
        grounding_truncated_issue_ids=grounding_truncated_issue_ids,
        truncated=(
            bool(continuation_issue_ids)
            or bool(graph.edge_truncated_issue_ids)
            or bool(grounding_truncated_issue_ids)
        ),
    )


def explore_issue_journey(
    registry: Registry,
    issue_id: str,
    *,
    max_depth: int = 3,
) -> IssueJourneyResult:
    """Ground continuing semantic routes with terminal contextual rooms."""

    route_graph = registry._issue_route(
        issue_id,
        relation_directions=_JOURNEY_RELATION_DIRECTIONS,
        max_depth=max_depth,
        max_issues=_MAX_JOURNEY_ISSUES,
        max_edges=_MAX_GRAPH_EDGES,
    )
    issue_rooms = list(route_graph.issues)
    issue_edges = {
        (edge.source_issue_id, edge.source_ordinal): edge
        for edge in route_graph.issue_edges
    }
    context_frontier, context_edge_truncated = _add_context_rooms(
        registry,
        issue_rooms,
        issue_edges,
    )
    rooms, provisions, authorities, forms, grounding_truncated_ids = (
        _ground_journey_rooms(registry, issue_rooms)
    )
    returned_issue_ids = {room.issue_id for room in issue_rooms}
    continuation_issue_ids = tuple(
        issue_id
        for issue_id in dict.fromkeys(
            (*route_graph.frontier_issue_ids, *context_frontier)
        )
        if issue_id not in returned_issue_ids
    )
    edge_truncated_issue_ids = tuple(
        dict.fromkeys((*route_graph.edge_truncated_issue_ids, *context_edge_truncated))
    )

    return IssueJourneyResult(
        root_issue_id=route_graph.root_issue_id,
        rooms=rooms,
        edges=tuple(
            JourneyEdge(
                source_issue_id=edge.source_issue_id,
                relation=edge.relation,
                target_issue_id=edge.target_id,
            )
            for edge in sorted(
                issue_edges.values(),
                key=lambda item: (
                    item.relation.value,
                    item.source_issue_id,
                    item.target_id,
                    item.source_ordinal,
                ),
            )
        ),
        provisions=provisions,
        authorities=authorities,
        forms=forms,
        continuation_issue_ids=continuation_issue_ids,
        edge_truncated_issue_ids=edge_truncated_issue_ids,
        grounding_truncated_issue_ids=grounding_truncated_ids,
        truncated=(
            bool(continuation_issue_ids)
            or bool(edge_truncated_issue_ids)
            or bool(grounding_truncated_ids)
        ),
    )


def _add_context_rooms(
    registry: Registry,
    issue_rooms: list[IssueRoom],
    issue_edges: dict[tuple[str, int], RegistryEdge],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    issue_ids = {room.issue_id for room in issue_rooms}
    frontier: dict[str, None] = {}
    edge_truncated: dict[str, None] = {}
    for room in tuple(issue_rooms):
        context = registry.issue_neighborhood(
            room.issue_id,
            relations=(PalaceRelation.AFFECTS,),
            direction=RelationDirection.OUTGOING,
            max_depth=1,
            max_issues=_MAX_EXPLORED_ISSUES,
            max_linked_records=0,
            max_edges=_MAX_GRAPH_EDGES,
        )
        if room.issue_id in context.edge_truncated_issue_ids:
            edge_truncated[room.issue_id] = None
        for edge in context.issue_edges:
            if edge.source_issue_id != room.issue_id:
                continue
            if edge.target_id not in issue_ids:
                if len(issue_rooms) >= _MAX_JOURNEY_ISSUES:
                    frontier[edge.target_id] = None
                    continue
                issue_rooms.append(registry.issue(edge.target_id))
                issue_ids.add(edge.target_id)
            issue_edges[(edge.source_issue_id, edge.source_ordinal)] = edge
    return tuple(frontier), tuple(edge_truncated)


def _ground_journey_rooms(
    registry: Registry,
    issue_rooms: list[IssueRoom],
) -> tuple[
    tuple[GroundedJourneyRoom, ...],
    tuple[Provision, ...],
    tuple[AuthorityMetadata, ...],
    tuple[Form, ...],
    tuple[str, ...],
]:
    authorities: dict[str, AuthorityMetadata] = {}
    provisions: dict[str, Provision] = {}
    forms: dict[str, Form] = {}
    rooms: list[GroundedJourneyRoom] = []
    truncated_issue_ids: list[str] = []
    for room in issue_rooms:
        neighborhood = registry.issue_neighborhood(
            room.issue_id,
            max_depth=0,
            max_issues=1,
            max_linked_records=_MAX_JOURNEY_LINKED_RECORDS,
            max_edges=_MAX_GRAPH_EDGES,
        )
        if neighborhood.linked_records_truncated or neighborhood.edges_truncated:
            truncated_issue_ids.append(room.issue_id)
        material = collect_grounded_material(
            registry,
            tuple(
                attachment
                for attachment in neighborhood.attachments
                if isinstance(
                    attachment.record,
                    (AuthorityMetadata, Form, Proposition, Provision),
                )
            ),
            (),
        )
        authorities.update(
            (authority.authority_id, authority) for authority in material.authorities
        )
        provisions.update(
            (provision.provision_id, provision) for provision in material.provisions
        )
        forms.update((form.form_id, form) for form in material.forms)
        rooms.append(
            GroundedJourneyRoom(
                issue=room,
                propositions=material.proposition_groups,
                provision_ids=tuple(
                    provision.provision_id for provision in material.provisions
                ),
                form_ids=tuple(form.form_id for form in material.forms),
            )
        )
    return (
        tuple(rooms),
        registry._provisions_in_source_order(provisions),
        tuple(authorities[item] for item in sorted(authorities)),
        tuple(forms[item] for item in sorted(forms)),
        tuple(truncated_issue_ids),
    )
