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
NAMING_ISSUE_ID = "issue.provincial-electronic-document-naming"
NAMING_PROVISIONS = {
    "provision.scj-civil-pd-scope",
    "provision.scj-civil-pd-7",
    "provision.scj-civil-pd-9",
    "provision.scj-civil-pd-27",
}
FORMAT_PROVISIONS = {
    "provision.scj-civil-pd-33",
    "provision.scj-civil-pd-34",
}
DIVISIONAL_NAMING_PROVISIONS = {
    "provision.scj-divisional-pd-scope",
    "provision.scj-divisional-pd-29-document-name-fields",
    "provision.scj-divisional-pd-32-document-name-exclusions",
    "provision.scj-divisional-pd-51-case-center-naming",
}
TORONTO_NAMING_PROVISIONS = {
    "provision.scj-toronto-pd-civil-scope",
    "provision.scj-toronto-pd-civil-9-to-10-document-naming",
}


def test_electronic_document_naming_is_grounded_across_civil_directions(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = explore_issue(registry, NAMING_ISSUE_ID)

    assert {
        *NAMING_PROVISIONS,
        *DIVISIONAL_NAMING_PROVISIONS,
        *TORONTO_NAMING_PROVISIONS,
    } <= {provision.provision_id for provision in packet.provisions}
    assert {
        AUTHORITY_ID,
        "authority.scj-divisional-court-consolidated-practice-direction",
        "authority.scj-toronto-consolidated-practice-direction",
    } <= {authority.authority_id for authority in packet.authorities}
    assert {
        proposition.proposition_id for proposition in packet.propositions.governing
    } >= {
        "proposition.provincial-electronic-document-name-identifies-document-party-and-date"
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.limiting
    } == {
        (
            "proposition.civil-electronic-document-name-omits-firm-"
            "abbreviations-file-and-form-numbers"
        )
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.exception
    } == {"proposition.toronto-filing-and-case-center-use-regional-practice-direction"}
    assert packet.issue.completeness_items and packet.issue.limits


def test_case_center_format_packet_preserves_rules_and_adds_direction(
    ontario_registry: Path,
) -> None:
    issue_id = "issue.case-center-format-compendium-and-file-distinction"
    with Registry.open(ontario_registry) as registry:
        packet = explore_issue(registry, issue_id)

    assert {
        "provision.rules-4.05.3",
        *NAMING_PROVISIONS,
        *FORMAT_PROVISIONS,
        *DIVISIONAL_NAMING_PROVISIONS,
        "provision.scj-toronto-pd-civil-9-to-10-document-naming",
    } <= {provision.provision_id for provision in packet.provisions}
    assert {
        proposition.proposition_id for proposition in packet.propositions.governing
    } >= {
        (
            "proposition.case-center-upload-formats-names-and-factum-"
            "authority-standards-are-specified"
        )
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.supporting
    } >= {
        (
            "proposition.provincial-case-center-format-adds-bookmark-and-word-"
            "instructions-subject-to-rules"
        )
    }
    assert packet.issue.completeness_items and packet.issue.limits


def test_naming_journey_reaches_case_center_and_portal_rules(
    ontario_registry: Path,
) -> None:
    case_center = "issue.case-center-format-compendium-and-file-distinction"
    affected = {
        "issue.civil-claims-online-portal",
        "issue.civil-submissions-online-portal",
    }
    selected_provisions = NAMING_PROVISIONS | FORMAT_PROVISIONS

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, NAMING_ISSUE_ID, max_depth=1)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=selected_provisions,
        )

    assert {NAMING_ISSUE_ID, case_center, *affected} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert (
        NAMING_ISSUE_ID,
        PalaceRelation.PREREQUISITE_FOR,
        case_center,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-4.05.1",
        "provision.rules-4.05.2",
        "provision.rules-4.05.3",
        *selected_provisions,
    } <= {provision.provision_id for provision in journey.provisions}
    assert {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
        "authority.scj-divisional-court-consolidated-practice-direction",
    } <= {authority.authority_id for authority in journey.authorities}

    assert {provision.provision_id for provision in authority.provisions} == {
        *selected_provisions,
    }
    assert authority.truncated
