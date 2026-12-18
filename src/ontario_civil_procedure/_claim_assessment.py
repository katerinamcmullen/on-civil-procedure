"""Resolve explicit claims against reviewed premise records."""

from __future__ import annotations

from ._json_scalar import json_scalars_equal
from .model import ClaimDetermination, PremiseCheck, VerificationStatus
from .packets import (
    AnalysisRequest,
    BasisKind,
    BasisRef,
    ClaimAssessment,
    ResolvedCondition,
)
from .registry import Registry


def assess_claims(
    registry: Registry,
    request: AnalysisRequest,
) -> tuple[tuple[ClaimAssessment, ...], tuple[PremiseCheck, ...], bool]:
    assessments: list[ClaimAssessment] = []
    premises: dict[str, PremiseCheck] = {}
    search_truncated = False
    for claim in request.claims_to_check:
        search = registry.search(
            claim,
            record_kinds={"premise"},
            limit=request.max_results,
        )
        search_truncated = search_truncated or search.truncated
        candidates = tuple(
            premise
            for hit in search.hits
            for premise in (registry.premise(hit.record_id),)
            if request.issue_id is None or request.issue_id in premise.issue_ids
        )
        premises.update((premise.premise_id, premise) for premise in candidates)
        exact = next(
            (
                premise
                for premise in candidates
                if _phrase_key(claim)
                in {_phrase_key(phrase) for phrase in premise.accepted_phrasings}
            ),
            None,
        )
        assessments.append(_assessment(claim, exact, candidates, request))
    return (
        tuple(assessments),
        tuple(premises[key] for key in sorted(premises)),
        search_truncated,
    )


def _assessment(
    claim: str,
    exact: PremiseCheck | None,
    candidates: tuple[PremiseCheck, ...],
    request: AnalysisRequest,
) -> ClaimAssessment:
    candidate_ids = tuple(item.premise_id for item in candidates)
    if exact is None or exact.verification_status is not VerificationStatus.VERIFIED:
        return ClaimAssessment(
            claim=claim,
            determination=ClaimDetermination.NOT_DETERMINED,
            candidate_premise_ids=candidate_ids,
        )

    resolved = tuple(
        ResolvedCondition(
            fact_key=condition.fact_key,
            resolved_value=request.facts[condition.fact_key],
        )
        for condition in exact.conditions
        if condition.fact_key in request.facts
    )
    unresolved = tuple(
        condition.fact_key
        for condition in exact.conditions
        if condition.fact_key not in request.facts
    )
    mismatch = any(
        condition.fact_key in request.facts
        and not json_scalars_equal(
            request.facts[condition.fact_key],
            condition.expected_value,
        )
        for condition in exact.conditions
    )
    if unresolved or mismatch:
        return ClaimAssessment(
            claim=claim,
            determination=ClaimDetermination.NOT_DETERMINED,
            candidate_premise_ids=(exact.premise_id,),
            resolved_conditions=resolved,
            unresolved_conditions=unresolved,
        )

    return ClaimAssessment(
        claim=claim,
        determination=exact.determination,
        basis=(BasisRef(kind=BasisKind.PREMISE, record_id=exact.premise_id),),
        resolved_conditions=resolved,
        controlling_branch=(
            "All reviewed premise conditions are satisfied."
            if exact.determination is ClaimDetermination.CONDITIONALLY_CORRECT
            else None
        ),
    )


def _phrase_key(value: str) -> str:
    return " ".join(value.casefold().split())
