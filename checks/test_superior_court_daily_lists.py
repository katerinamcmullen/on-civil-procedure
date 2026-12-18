from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import AuthorityKind, PalaceRelation

AUTHORITY_ID = "authority.scj-daily-court-lists-guidance"
ISSUE_ID = "issue.superior-court-daily-lists-and-omissions"
PROVISION_IDS = {
    "provision.scj-daily-lists-scope-and-fields",
    "provision.scj-daily-lists-omissions-and-contact",
    "provision.scj-daily-lists-toronto-civil-ocpp",
    "provision.scj-daily-lists-attendance-warning",
    "provision.scj-daily-lists-status",
}


def test_superior_court_daily_list_route_explains_coverage_and_omissions(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = explore_issue(registry, ISSUE_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert {item.provision_id for item in result.provisions} == PROVISION_IDS
    assert {item.authority_id for item in result.authorities} == {AUTHORITY_ID}
    assert authority.authority.authority_kind is AuthorityKind.COURT_GUIDANCE
    assert {
        proposition.proposition_id for proposition in result.propositions.governing
    } == {
        "proposition.scj-daily-lists-report-upcoming-hearing-details",
        "proposition.scj-daily-list-omissions-require-a-staff-check",
        "proposition.toronto-civil-and-divisional-hearing-information-uses-ocpp",
        "proposition.notified-attendance-survives-daily-list-omission",
    }
    assert {
        proposition.proposition_id for proposition in result.propositions.limiting
    } == {"proposition.daily-court-lists-are-nonofficial-and-changeable"}
    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS
    assert authority.total_provisions == len(PROVISION_IDS)


def test_superior_court_daily_list_journey_reaches_legal_hearing_context(
    ontario_registry: Path,
) -> None:
    attendance = "issue.method-of-attendance-and-objections"
    absent_party = "issue.hearing-calendar-and-absent-opposite-party"
    hearing_modes = "issue.provincial-civil-hearing-mode-framework"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    assert set(rooms) == {ISSUE_ID, attendance, absent_party, hearing_modes}
    assert {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    } == {
        (ISSUE_ID, PalaceRelation.AFFECTS, attendance),
        (ISSUE_ID, PalaceRelation.AFFECTS, absent_party),
        (ISSUE_ID, PalaceRelation.AFFECTS, hearing_modes),
    }
    assert set(rooms[ISSUE_ID].provision_ids) == PROVISION_IDS
    assert set(rooms[attendance].provision_ids) == {"provision.rules-1.08"}
    assert set(rooms[absent_party].provision_ids) == {"provision.rules-3.03"}
    assert set(rooms[hearing_modes].provision_ids) == {
        "provision.scj-civil-pd-scope",
        "provision.scj-civil-pd-50",
        "provision.scj-civil-pd-51-to-54",
        "provision.scj-civil-pd-55",
        "provision.scj-civil-pd-56-framework",
    }
    assert {item.authority_id for item in journey.authorities} == {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
        "authority.scj-consolidated-civil-provincial-practice-direction",
    }
