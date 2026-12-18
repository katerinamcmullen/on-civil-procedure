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
ISSUE_ID = "issue.provincial-civil-practice-direction-filing-boundary"
PROVISION_IDS = {
    "provision.scj-civil-pd-scope",
    "provision.scj-civil-pd-2",
    "provision.scj-civil-pd-3",
    "provision.scj-civil-pd-4",
}


def test_provincial_filing_direction_is_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = explore_issue(registry, ISSUE_ID)

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-4.05.3",
        *PROVISION_IDS,
    }
    assert {authority.authority_id for authority in packet.authorities} == {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.governing
    } >= {
        (
            "proposition.provincial-civil-practice-direction-scope-excludes-"
            "divisional-and-small-claims"
        ),
        "proposition.case-center-upload-is-not-filing-and-ordinarily-requires-prior-filing",
        "proposition.registrar-acceptance-fixes-provincial-filing-or-issuance-date",
        "proposition.filed-request-includes-prior-relevant-orders-and-endorsements",
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.exception
    } == {"proposition.toronto-filing-and-case-center-use-regional-practice-direction"}
    assert packet.issue.completeness_items and packet.issue.limits


def test_practice_direction_and_rules_co_ground_existing_filing_rooms(
    ontario_registry: Path,
) -> None:
    expected = {
        "issue.civil-submissions-online-portal": {
            "provision.rules-4.05.2",
            "provision.scj-civil-pd-3",
        },
        "issue.ontario-courts-public-portal": {
            "provision.rules-4.05.2.1",
            "provision.scj-civil-pd-scope",
        },
        "issue.case-center-scope-uploads-and-deadlines": {
            "provision.rules-4.05.3",
            "provision.scj-civil-pd-2",
            "provision.scj-civil-pd-scope",
            "provision.scj-civil-pd-22",
            "provision.scj-civil-pd-25",
            "provision.scj-civil-pd-26",
        },
        "issue.case-center-format-compendium-and-file-distinction": {
            "provision.rules-4.05.3",
            "provision.scj-civil-pd-2",
            "provision.scj-civil-pd-24",
            "provision.scj-civil-pd-scope",
            "provision.scj-civil-pd-7",
            "provision.scj-civil-pd-9",
            "provision.scj-civil-pd-27",
            "provision.scj-civil-pd-28-compendium-and-exhibits",
            "provision.scj-civil-pd-33",
            "provision.scj-civil-pd-34",
            "provision.scj-divisional-pd-scope",
            "provision.scj-divisional-pd-29-document-name-fields",
            "provision.scj-divisional-pd-32-document-name-exclusions",
            "provision.scj-divisional-pd-51-case-center-naming",
        },
    }

    with Registry.open(ontario_registry) as registry:
        packets = {issue_id: explore_issue(registry, issue_id) for issue_id in expected}

    for issue_id, expected_provisions in expected.items():
        assert expected_provisions <= {
            item.provision_id for item in packets[issue_id].provisions
        }
    assert {
        "provision.scj-toronto-pd-civil-9-to-10-document-naming",
    } <= {
        item.provision_id
        for item in packets[
            "issue.case-center-format-compendium-and-file-distinction"
        ].provisions
    }
    assert all(
        {"authority.rules-of-civil-procedure", AUTHORITY_ID}
        <= {authority.authority_id for authority in packet.authorities}
        for packet in packets.values()
    )
    for issue_id in (
        "issue.case-center-scope-uploads-and-deadlines",
        "issue.case-center-format-compendium-and-file-distinction",
    ):
        assert {
            proposition.proposition_id
            for proposition in packets[issue_id].propositions.exception
        } >= {
            "proposition.toronto-filing-and-case-center-use-regional-practice-direction"
        }


def test_practice_direction_journey_crosses_into_rule_4_rooms(
    ontario_registry: Path,
) -> None:
    affected_rooms = {
        "issue.civil-submissions-online-portal",
        "issue.ontario-courts-public-portal",
        "issue.case-center-scope-uploads-and-deadlines",
        "issue.case-center-format-compendium-and-file-distinction",
    }

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, ISSUE_ID, max_depth=3)
        effective_date_journey = explore_issue_journey(
            registry,
            "issue.practice-direction-authority-and-effective-date",
            max_depth=3,
        )
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    assert {
        ISSUE_ID,
        "issue.provincial-electronic-document-naming",
        "issue.civil-claims-online-portal",
        *affected_rooms,
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {
        (edge.relation, edge.target_issue_id)
        for edge in journey.edges
        if edge.source_issue_id == ISSUE_ID and edge.relation is PalaceRelation.AFFECTS
    } == {(PalaceRelation.AFFECTS, issue_id) for issue_id in affected_rooms}
    assert {
        *PROVISION_IDS,
        "provision.rules-4.05.2",
        "provision.rules-4.05.2.1",
        "provision.rules-4.05.3",
    } <= {provision.provision_id for provision in journey.provisions}
    assert {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
    } <= {item.authority_id for item in journey.authorities}

    assert {
        ISSUE_ID,
        *affected_rooms,
    } <= {room.issue.issue_id for room in effective_date_journey.rooms}
    assert (
        "issue.practice-direction-authority-and-effective-date",
        PalaceRelation.PREREQUISITE_FOR,
        ISSUE_ID,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in effective_date_journey.edges
    }
    assert {
        "provision.rules-1.07",
        *PROVISION_IDS,
    } <= {provision.provision_id for provision in effective_date_journey.provisions}

    assert authority.total_provisions > len(PROVISION_IDS)
    assert authority.truncated
    assert {
        provision.provision_id for provision in authority.provisions
    } == PROVISION_IDS
