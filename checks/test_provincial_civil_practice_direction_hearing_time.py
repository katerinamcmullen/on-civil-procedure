from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-consolidated-civil-provincial-practice-direction"
ISSUE_ID = "issue.provincial-hearing-time-estimate-consequences"
PROVISIONS = {
    "provision.scj-civil-pd-scope",
    "provision.scj-civil-pd-85",
}
CONSEQUENCE = (
    "proposition.inaccurate-hearing-time-estimate-can-cause-adjournment-"
    "no-expedition-and-costs"
)


def test_inaccurate_hearing_time_estimate_retrieves_then_grounds(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = explore_issue(registry, ISSUE_ID)

    assert {provision.provision_id for provision in packet.provisions} == PROVISIONS
    assert {
        proposition.proposition_id for proposition in packet.propositions.governing
    } == {
        (
            "proposition.provincial-civil-practice-direction-scope-excludes-"
            "divisional-and-small-claims"
        )
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.limiting
    } == {CONSEQUENCE}


def test_hearing_time_journey_reaches_scheduling_adjournment_and_costs(
    ontario_registry: Path,
) -> None:
    contexts = {
        "issue.motion-county-and-hearing-date",
        "issue.application-place-date-and-counterapplication",
        "issue.trial-attendance-and-adjournment",
        "issue.costs-discretion-and-factors",
    }

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=1)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISIONS,
        )

    assert {ISSUE_ID, *contexts} == {room.issue.issue_id for room in journey.rooms}
    assert {(ISSUE_ID, PalaceRelation.AFFECTS, context) for context in contexts} <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-37.03",
        "provision.rules-37.05",
        "provision.rules-38.03",
        "provision.rules-52.01",
        "provision.rules-52.02",
        "provision.rules-57.01",
        *PROVISIONS,
    } == {provision.provision_id for provision in journey.provisions}
    assert {item.authority_id for item in journey.authorities} == {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
    }

    assert {provision.provision_id for provision in authority.provisions} == PROVISIONS
    assert authority.truncated
