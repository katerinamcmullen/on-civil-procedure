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
CONTROL_ISSUE_ID = "issue.provincial-case-center-upload-controls"
CONTROL_PROVISIONS = {
    "provision.scj-civil-pd-scope",
    "provision.scj-civil-pd-2",
    "provision.scj-civil-pd-22",
    "provision.scj-civil-pd-24",
    "provision.scj-civil-pd-25",
    "provision.scj-civil-pd-26",
    "provision.scj-civil-pd-29-to-31",
}


def test_provincial_case_center_upload_controls_are_retrievable(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = explore_issue(registry, CONTROL_ISSUE_ID)

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-4.05.3",
        *CONTROL_PROVISIONS,
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.governing
    } >= {
        "proposition.case-center-upload-is-not-filing-and-ordinarily-requires-prior-filing",
        "proposition.filed-version-prevails-over-inconsistent-case-center-version",
        (
            "proposition.provincial-case-center-upload-follows-acceptance-"
            "invitation-and-rule-deadlines"
        ),
        "proposition.case-center-master-bundle-page-cap-and-no-deletion-controls",
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.supporting
    } == {
        (
            "proposition.provincial-case-center-requires-court-documents-"
            "regardless-of-hearing-mode"
        )
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.exception
    } == {"proposition.toronto-filing-and-case-center-use-regional-practice-direction"}


def test_case_center_packets_share_priority_and_timing_without_losing_rules(
    ontario_registry: Path,
) -> None:
    scope_id = "issue.case-center-scope-uploads-and-deadlines"
    format_id = "issue.case-center-format-compendium-and-file-distinction"
    with Registry.open(ontario_registry) as registry:
        scope = explore_issue(registry, scope_id)
        document_format = explore_issue(registry, format_id)

    assert {
        "provision.rules-4.05.3",
        "provision.scj-civil-pd-22",
        "provision.scj-civil-pd-25",
        "provision.scj-civil-pd-26",
    } <= {provision.provision_id for provision in scope.provisions}
    assert {
        "provision.rules-4.05.3",
        "provision.scj-civil-pd-24",
    } <= {provision.provision_id for provision in document_format.provisions}
    assert {
        proposition.proposition_id
        for proposition in document_format.propositions.governing
    } >= {
        "proposition.filed-version-prevails-over-inconsistent-case-center-version",
        "proposition.case-center-upload-is-not-filing-and-ordinarily-requires-prior-filing",
    }


def test_case_center_scope_journey_reaches_upload_controls_and_format(
    ontario_registry: Path,
) -> None:
    scope_id = "issue.case-center-scope-uploads-and-deadlines"
    format_id = "issue.case-center-format-compendium-and-file-distinction"
    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, scope_id, max_depth=2)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=CONTROL_PROVISIONS,
        )

    assert {scope_id, CONTROL_ISSUE_ID, format_id} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (scope_id, PalaceRelation.PREREQUISITE_FOR, CONTROL_ISSUE_ID),
        (scope_id, PalaceRelation.PREREQUISITE_FOR, format_id),
        (CONTROL_ISSUE_ID, PalaceRelation.AFFECTS, format_id),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-4.05.3",
        *CONTROL_PROVISIONS,
    } <= {provision.provision_id for provision in journey.provisions}
    assert {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
    } <= {item.authority_id for item in journey.authorities}

    assert {provision.provision_id for provision in authority.provisions} == {
        *CONTROL_PROVISIONS,
    }
    assert authority.truncated
