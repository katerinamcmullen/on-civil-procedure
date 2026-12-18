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
EMAIL_ISSUE_ID = "issue.provincial-email-and-in-person-filing"
EMAIL_PROVISIONS = {
    "provision.scj-civil-pd-scope",
    "provision.scj-civil-pd-11",
    "provision.scj-civil-pd-13",
}


def test_provincial_email_and_counter_filing_is_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=EMAIL_ISSUE_ID,
                query="email filing and hardcopy original",
                max_adjacent_rooms=10,
            ),
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-4.05",
        *EMAIL_PROVISIONS,
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.governing
    } >= {"proposition.provincial-email-or-counter-filing-requires-listed-circumstance"}
    assert {
        proposition.proposition_id for proposition in packet.propositions.limiting
    } == {"proposition.emailed-original-retention-remains-subject-to-rule-4-05"}
    assert {
        proposition.proposition_id for proposition in packet.propositions.exception
    } == {"proposition.toronto-filing-and-case-center-use-regional-practice-direction"}
    assert not packet.forms and not packet.deadline_results


def test_email_filing_co_grounds_channel_and_original_retention_rules(
    ontario_registry: Path,
) -> None:
    expected = {
        "issue.document-issuance-filing-channels-and-place": {
            "provision.rules-4.05",
            "provision.scj-civil-pd-scope",
            "provision.scj-civil-pd-11",
        },
        "issue.electronic-original-retention-and-toronto-conversion": {
            "provision.rules-4.05",
            "provision.scj-civil-pd-scope",
            "provision.scj-civil-pd-13",
        },
    }

    with Registry.open(ontario_registry) as registry:
        packets = {
            issue_id: analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="email filing original retention",
                    max_adjacent_rooms=10,
                ),
            )
            for issue_id in expected
        }

    assert {
        issue_id: {provision.provision_id for provision in packet.provisions}
        for issue_id, packet in packets.items()
    } == expected
    retention = packets["issue.electronic-original-retention-and-toronto-conversion"]
    assert {
        proposition.proposition_id for proposition in retention.propositions.governing
    } >= {
        (
            "proposition.electronic-filer-retains-paper-original-through-post-"
            "appeal-period-and-produces-within-five-days"
        )
    }
    assert {
        proposition.proposition_id for proposition in retention.propositions.limiting
    } == {"proposition.emailed-original-retention-remains-subject-to-rule-4-05"}
    assert all(
        not packet.forms and not packet.deadline_results for packet in packets.values()
    )


def test_email_filing_journey_reaches_portals_and_original_retention(
    ontario_registry: Path,
) -> None:
    retention = "issue.electronic-original-retention-and-toronto-conversion"
    portals = {
        "issue.civil-claims-online-portal",
        "issue.civil-submissions-online-portal",
        "issue.ontario-courts-public-portal",
    }

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, EMAIL_ISSUE_ID, max_depth=2)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids={
                "provision.scj-civil-pd-11",
                "provision.scj-civil-pd-13",
            },
        )

    assert {EMAIL_ISSUE_ID, retention, *portals} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert (
        EMAIL_ISSUE_ID,
        PalaceRelation.PREREQUISITE_FOR,
        retention,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-4.05",
        "provision.rules-4.05.1",
        "provision.rules-4.05.2",
        "provision.rules-4.05.2.1",
        *EMAIL_PROVISIONS,
    } <= {provision.provision_id for provision in journey.provisions}

    assert {provision.provision_id for provision in authority.provisions} == {
        "provision.scj-civil-pd-11",
        "provision.scj-civil-pd-13",
    }
    assert authority.truncated
