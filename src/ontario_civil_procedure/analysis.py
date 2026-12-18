"""Assemble grounded packets from one read-only release."""

from __future__ import annotations

from contextlib import suppress
from datetime import date

from ._artifacts import normalize_search
from ._claim_assessment import assess_claims
from ._packet_grounding import collect_grounded_material
from .deadlines import check_deadline
from .model import (
    DeadlineFormula,
    VerifiedRecord,
)
from .packets import (
    AnalysisRequest,
    DeadlineCheckResult,
    GroundedPacket,
    IssueMatch,
)
from .registry import Registry


def analyze_ontario_civil_procedure(
    registry: Registry,
    request: AnalysisRequest,
) -> GroundedPacket:
    """Ground one exact caller-selected issue room."""

    room = registry.issue(request.issue_id)
    graph = registry.issue_neighborhood(
        room.issue_id,
        max_depth=0,
        max_issues=1,
        max_linked_records=0,
    )
    material_neighborhood = registry.issue_neighborhood(
        room.issue_id,
        max_depth=0,
        max_issues=1,
        max_linked_records=100,
    )

    assessments, premises, claim_search_truncated = assess_claims(registry, request)
    material = collect_grounded_material(
        registry,
        material_neighborhood.attachments,
        premises,
    )
    deadline_results = tuple(
        _evaluate_deadline(registry, formula, request) for formula in material.deadlines
    )

    dated_records: tuple[VerifiedRecord, ...] = (
        room,
        *premises,
        *material.dated_records,
    )
    deadline_as_of = {
        stamp.as_of_date for result in deadline_results for stamp in result.verification
    }
    deadline_verified_on = {
        stamp.verified_on
        for result in deadline_results
        for stamp in result.verification
    }
    adjacent_ids = graph.frontier_issue_ids[: request.max_adjacent_rooms]
    continuation_issue_ids = graph.frontier_issue_ids[request.max_adjacent_rooms :]
    grounding_truncated_issue_ids = (
        (room.issue_id,)
        if material_neighborhood.linked_records_truncated
        or material_neighborhood.edges_truncated
        else ()
    )

    return GroundedPacket(
        original_query=request.query,
        normalized_task=normalize_search(request.query),
        audience=request.audience,
        claim_assessments=assessments,
        issue_matches=(
            IssueMatch(
                issue=room,
                reasons=("Exact issue room selected by the caller.",),
            ),
        ),
        premises=premises,
        propositions=material.proposition_groups,
        provisions=material.provisions,
        authorities=material.authorities,
        forms=material.forms,
        deadline_results=deadline_results,
        covered_items=room.completeness_items,
        coverage_limits=room.limits,
        adjacent_issue_ids=adjacent_ids,
        continuation_issue_ids=continuation_issue_ids,
        edge_truncated_issue_ids=graph.edge_truncated_issue_ids,
        grounding_truncated_issue_ids=grounding_truncated_issue_ids,
        claim_search_truncated=claim_search_truncated,
        as_of_dates=tuple(
            sorted({record.as_of_date for record in dated_records} | deadline_as_of)
        ),
        verified_on_dates=tuple(
            sorted(
                {record.verified_on for record in dated_records} | deadline_verified_on
            )
        ),
        truncated=(
            bool(continuation_issue_ids)
            or bool(graph.edge_truncated_issue_ids)
            or bool(grounding_truncated_issue_ids)
            or claim_search_truncated
        ),
    )


def _evaluate_deadline(
    registry: Registry,
    formula: DeadlineFormula,
    request: AnalysisRequest,
) -> DeadlineCheckResult:
    raw_date = request.facts.get(formula.trigger_date_input)
    trigger_date = None
    if isinstance(raw_date, str):
        with suppress(ValueError):
            trigger_date = date.fromisoformat(raw_date)
    return check_deadline(
        registry,
        formula.deadline_id,
        trigger_date=trigger_date,
        inputs=request.facts,
    )
