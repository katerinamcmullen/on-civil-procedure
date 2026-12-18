from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-divisional-court-consolidated-practice-direction"
ISSUE_ID = "issue.divisional-court-case-center-readiness-and-upload-timing"
PROVISION_IDS = {
    "provision.scj-divisional-pd-scope",
    "provision.scj-divisional-pd-13-case-center-readiness",
    "provision.scj-divisional-pd-46-upload-is-not-filing",
    "provision.scj-divisional-pd-49-hearing-mode-upload",
    "provision.scj-divisional-pd-50-upload-timing",
    "provision.scj-divisional-pd-52c-iii-costs-upload",
}


def test_divisional_case_center_route_returns_current_court_specific_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = explore_issue(registry, ISSUE_ID)

    assert {item.provision_id for item in result.provisions} == PROVISION_IDS
    assert {item.authority_id for item in result.authorities} == {AUTHORITY_ID}
    assert {
        proposition.proposition_id for proposition in result.propositions.governing
    } == {
        "proposition.divisional-direction-applies-province-wide-with-regional-directions",
        "proposition.toronto-divisional-case-center-bundle-is-reviewed-twenty-four-hours-before-hearing",
        "proposition.divisional-case-center-upload-is-not-filing-and-ordinarily-follows-filing",
        "proposition.divisional-case-center-applies-to-virtual-and-in-person-hearings",
        "proposition.divisional-case-center-upload-is-prompt-and-at-least-four-weeks-before-hearing",
        "proposition.divisional-costs-material-is-uploaded-one-week-before-hearing-unless-earlier",
    }
    assert {
        proposition.proposition_id for proposition in result.propositions.exception
    } == {"proposition.divisional-four-week-upload-route-displaces-rule-4-05-3"}


def test_divisional_case_center_journey_resolves_the_rules_and_direction_layers(
    ontario_registry: Path,
) -> None:
    case_center = "issue.case-center-scope-uploads-and-deadlines"
    appellate = "issue.appellate-rule-scope-and-registrar"
    time = "issue.computation-and-extension-of-time"
    costs = "issue.costs-discretion-and-factors"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=1)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    rooms = {room.issue.issue_id: room for room in journey.rooms}
    assert set(rooms) == {ISSUE_ID, case_center, appellate, time, costs}
    assert {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    } == {
        (ISSUE_ID, PalaceRelation.AFFECTS, case_center),
        (ISSUE_ID, PalaceRelation.AFFECTS, appellate),
        (ISSUE_ID, PalaceRelation.AFFECTS, time),
        (ISSUE_ID, PalaceRelation.AFFECTS, costs),
    }
    assert {room_id: set(room.provision_ids) for room_id, room in rooms.items()} == {
        ISSUE_ID: PROVISION_IDS,
        case_center: {
            "provision.rules-4.05.3",
            "provision.scj-civil-pd-scope",
            "provision.scj-civil-pd-2",
            "provision.scj-civil-pd-22",
            "provision.scj-civil-pd-25",
            "provision.scj-civil-pd-26",
        },
        appellate: {
            "provision.rules-22.03",
            "provision.rules-61.01",
            "provision.rules-61.02",
        },
        time: {"provision.rules-3.01", "provision.rules-3.02"},
        costs: {"provision.rules-57.01"},
    }
    assert {
        proposition.proposition_id
        for proposition in rooms[ISSUE_ID].propositions.exception
    } == {"proposition.divisional-four-week-upload-route-displaces-rule-4-05-3"}
    assert (
        "proposition.provincial-civil-practice-direction-scope-excludes-"
        "divisional-and-small-claims"
    ) in {
        proposition.proposition_id
        for proposition in rooms[case_center].propositions.governing
    }
    assert {item.authority_id for item in journey.authorities} == {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
        "authority.scj-consolidated-civil-provincial-practice-direction",
    }

    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS
    assert authority.total_provisions > len(PROVISION_IDS)
    assert authority.truncated
