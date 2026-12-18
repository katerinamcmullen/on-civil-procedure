from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-consolidated-civil-provincial-practice-direction"
ISSUE_ID = "issue.provincial-authority-book-source-and-content"
BOOK_ID = "issue.book-of-authorities-requirement-and-content"
PRACTICE_DIRECTION_PROVISIONS = {
    "provision.scj-civil-pd-scope",
    "provision.scj-civil-pd-94",
    "provision.scj-civil-pd-95",
    "provision.scj-civil-pd-96",
    "provision.scj-civil-pd-97",
    "provision.scj-civil-pd-98",
}
PROVINCIAL_PROPOSITIONS = {
    "proposition.all-public-authority-hyperlinks-remove-book-need",
    ("proposition.provincial-authority-book-is-online-pdf-with-internal-table-links"),
    "proposition.public-authorities-appear-only-as-table-links",
    "proposition.nonpublic-authority-texts-use-cited-portions-in-civil-book",
    "proposition.court-order-may-permit-full-text-in-civil-authority-book",
    (
        "proposition.electronic-database-decision-needs-obtained-date-and-"
        "amendment-check"
    ),
    (
        "proposition.provincial-civil-practice-direction-scope-excludes-"
        "divisional-and-small-claims"
    ),
}


def test_provincial_authority_book_branches_are_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=ISSUE_ID,
                query="provincial authority book source and content",
                max_adjacent_rooms=10,
            ),
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-4.06.1",
        *PRACTICE_DIRECTION_PROVISIONS,
    }
    propositions = (
        packet.propositions.governing
        + packet.propositions.supporting
        + packet.propositions.limiting
        + packet.propositions.exception
    )
    assert {item.proposition_id for item in propositions} == PROVINCIAL_PROPOSITIONS
    assert not packet.forms and not packet.deadline_results


def test_rule_authority_book_packet_includes_provincial_source_selection(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=BOOK_ID,
                query="book authorities public and nonpublic sources",
                max_adjacent_rooms=10,
            ),
        )
        confirmation = confirm_rule(registry, "4.06.1")

    packet_ids = {
        item.proposition_id
        for group in (
            packet.propositions.governing,
            packet.propositions.supporting,
            packet.propositions.limiting,
            packet.propositions.exception,
        )
        for item in group
    }
    assert packet_ids >= PROVINCIAL_PROPOSITIONS
    assert {"proposition.all-public-authority-hyperlinks-remove-book-need"} <= {
        item.proposition_id for item in confirmation.propositions.governing
    }
    assert ISSUE_ID in confirmation.issue_ids
    assert not packet.forms and not packet.deadline_results


def test_factum_journey_reaches_provincial_source_selection(
    ontario_registry: Path,
) -> None:
    factum = "issue.factum-argument-citations-and-electronic-format"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, factum, max_depth=2)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PRACTICE_DIRECTION_PROVISIONS,
        )

    assert {factum, BOOK_ID, ISSUE_ID} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (factum, PalaceRelation.PREREQUISITE_FOR, BOOK_ID),
        (BOOK_ID, PalaceRelation.PREREQUISITE_FOR, ISSUE_ID),
        (ISSUE_ID, PalaceRelation.AFFECTS, factum),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-4.06.1",
        *PRACTICE_DIRECTION_PROVISIONS,
    } <= {provision.provision_id for provision in journey.provisions}
    assert {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
    } <= {item.authority_id for item in journey.authorities}

    assert {provision.provision_id for provision in authority.provisions} == {
        *PRACTICE_DIRECTION_PROVISIONS,
    }
    assert authority.truncated
