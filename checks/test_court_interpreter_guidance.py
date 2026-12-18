from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import AuthorityKind, PalaceRelation

AUTHORITY_ID = "authority.ontario-court-interpreter-guidance"
ISSUE_ID = "issue.civil-court-interpreter-access-and-request"
RULE_53_ISSUE_ID = "issue.evidence-by-witnesses-and-affidavit"
PROVISION_IDS = {
    "provision.court-interpreter-civil-service-availability",
    "provision.court-interpreter-counsel-request-route",
}
PROPOSITION_IDS = {
    "proposition.civil-court-interpreter-service-depends-on-language-waiver-or-order",
    "proposition.counsel-requests-court-interpreter-through-court-office",
    "proposition.court-interpreter-guidance-sets-no-fixed-notice-period",
}


def test_civil_court_interpreter_room_returns_bounded_official_guidance(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, ISSUE_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert {item.provision_id for item in room.provisions} >= PROVISION_IDS
    assert {
        item.proposition_id
        for item in (room.propositions.governing + room.propositions.limiting)
    } >= PROPOSITION_IDS
    assert AUTHORITY_ID in {item.authority_id for item in room.authorities}
    assert room.issue.completeness_items and room.issue.limits

    assert authority.authority.authority_kind is AuthorityKind.COURT_GUIDANCE
    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS
    assert authority.total_provisions == len(PROVISION_IDS)


def test_interpreter_journey_keeps_court_service_and_rule_53_distinct(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    assert {ISSUE_ID, RULE_53_ISSUE_ID} <= set(rooms)
    assert (
        ISSUE_ID,
        PalaceRelation.AFFECTS,
        RULE_53_ISSUE_ID,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert set(rooms[ISSUE_ID].provision_ids) >= PROVISION_IDS
    assert "provision.rules-53.01" in rooms[RULE_53_ISSUE_ID].provision_ids
    assert {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
    } <= {item.authority_id for item in journey.authorities}
