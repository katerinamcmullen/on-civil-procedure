from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-toronto-consolidated-practice-direction"
ISSUE_ID = "issue.toronto-motion-adjournment-within-two-days"
PROVISIONS = {
    "provision.scj-toronto-pd-civil-scope",
    "provision.scj-toronto-pd-21",
}


def test_toronto_motion_adjournment_boundary_is_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = explore_issue(registry, ISSUE_ID)

    assert {provision.provision_id for provision in packet.provisions} == PROVISIONS
    assert {authority.authority_id for authority in packet.authorities} == {
        AUTHORITY_ID
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.limiting
    } == {"proposition.toronto-motion-adjournment-within-two-days-is-barred"}
    assert {
        proposition.proposition_id for proposition in packet.propositions.exception
    } == {
        (
            "proposition.extenuating-and-exceptional-circumstances-permit-"
            "toronto-late-motion-adjournment"
        )
    }


def test_toronto_adjournment_journey_reaches_time_motion_and_provincial_context(
    ontario_registry: Path,
) -> None:
    disposition = "issue.motion-disposition-and-expedited-proceeding"
    conversion = "issue.motion-conversion-and-trial-of-issue"
    computation = "issue.computation-and-extension-of-time"
    scheduling = "issue.motion-county-and-hearing-date"
    estimate = "issue.provincial-hearing-time-estimate-consequences"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=2)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISIONS,
        )

    assert {
        ISSUE_ID,
        disposition,
        conversion,
        computation,
        scheduling,
        estimate,
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {
        (ISSUE_ID, PalaceRelation.PREREQUISITE_FOR, disposition),
        (ISSUE_ID, PalaceRelation.AFFECTS, computation),
        (ISSUE_ID, PalaceRelation.AFFECTS, scheduling),
        (ISSUE_ID, PalaceRelation.AFFECTS, estimate),
        (disposition, PalaceRelation.PREREQUISITE_FOR, conversion),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        *PROVISIONS,
        "provision.scj-civil-pd-scope",
        "provision.scj-civil-pd-85",
        "provision.rules-3.01",
        "provision.rules-3.02",
        "provision.rules-37.03",
        "provision.rules-37.05",
        "provision.rules-37.13",
    } <= {provision.provision_id for provision in journey.provisions}
    assert {item.authority_id for item in journey.authorities} == {
        AUTHORITY_ID,
        "authority.scj-consolidated-civil-provincial-practice-direction",
        "authority.rules-of-civil-procedure",
    }

    assert {provision.provision_id for provision in authority.provisions} == PROVISIONS
