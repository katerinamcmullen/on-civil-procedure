from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-consolidated-civil-provincial-practice-direction"
EMAIL_ISSUE_ID = "issue.provincial-court-staff-email-protocol"
EMAIL_PROVISIONS = {
    "provision.scj-civil-pd-scope",
    "provision.scj-civil-pd-17",
    "provision.scj-civil-pd-18",
    "provision.scj-civil-pd-19",
}


def test_provincial_court_staff_email_protocol_is_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=EMAIL_ISSUE_ID,
                query="court staff email protocol",
                max_adjacent_rooms=10,
            ),
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-1.09",
        *EMAIL_PROVISIONS,
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.governing
    } >= {
        (
            "proposition.court-staff-email-subject-identifies-court-matter-"
            "file-location-document-and-hearing"
        ),
        (
            "proposition.court-staff-email-body-identifies-file-case-hearing-"
            "attachments-request-and-sender"
        ),
        "proposition.court-correspondence-copies-all-other-parties",
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.limiting
    } == {
        (
            "proposition.pending-case-bars-out-of-court-judicial-communication-"
            "without-advance-consent-or-direction"
        )
    }
    assert not packet.forms and not packet.deadline_results


def test_judicial_communication_room_keeps_rule_and_adds_office_route(
    ontario_registry: Path,
) -> None:
    issue_id = "issue.out-of-court-judicial-communications"
    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=issue_id,
                query="communication about pending proceeding",
                max_adjacent_rooms=10,
            ),
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-1.09",
        "provision.scj-civil-pd-scope",
        "provision.scj-civil-pd-17",
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.limiting
    } == {
        (
            "proposition.pending-case-bars-out-of-court-judicial-communication-"
            "without-advance-consent-or-direction"
        )
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.supporting
    } == {
        (
            "proposition.provincial-direction-routes-court-communications-"
            "through-regional-offices"
        )
    }
    assert not packet.forms and not packet.deadline_results


def test_judicial_communication_journey_reaches_grounded_staff_email_route(
    ontario_registry: Path,
) -> None:
    judicial = "issue.out-of-court-judicial-communications"
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, judicial, max_depth=1)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids={
                "provision.scj-civil-pd-17",
                "provision.scj-civil-pd-18",
                "provision.scj-civil-pd-19",
            },
        )

    assert {room.issue.issue_id for room in journey.rooms} == {
        judicial,
        EMAIL_ISSUE_ID,
    }
    assert (
        judicial,
        PalaceRelation.AFFECTS,
        EMAIL_ISSUE_ID,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-1.09",
        *EMAIL_PROVISIONS,
    } == {provision.provision_id for provision in journey.provisions}
    assert {authority.authority_id for authority in journey.authorities} == {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
    }

    assert {provision.provision_id for provision in authority.provisions} == {
        "provision.scj-civil-pd-17",
        "provision.scj-civil-pd-18",
        "provision.scj-civil-pd-19",
    }
    assert authority.truncated
