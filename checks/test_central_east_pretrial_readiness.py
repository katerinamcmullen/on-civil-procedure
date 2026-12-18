from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-central-east-consolidated-practice-direction"
CONSENT_ISSUE_ID = "issue.central-east-consent-pretrial-scheduling"
OPPOSED_ISSUE_ID = "issue.central-east-opposed-pretrial-scheduling"
ISSUE_ID = "issue.central-east-pretrial-attendance-report-and-expert-readiness"
PROVISION_IDS = {
    "provision.scj-central-east-pd-122-to-125",
    "provision.scj-central-east-pd-126",
}
PROPOSITION_IDS = {
    "proposition.central-east-pretrial-expects-file-carrying-trial-counsel",
    "proposition.central-east-parties-consult-and-plaintiff-delivers-partial-pretrial-report",
    "proposition.central-east-pretrial-agreements-do-not-bind-judge-on-process-or-report",
    "proposition.central-east-late-expert-reports-likely-draw-sanctions-and-possible-exclusion",
    "proposition.pretrial-lawyers-appear-and-parties-ordinarily-participate",
    "proposition.settlement-approval-person-must-be-telephone-accessible-throughout-pretrial",
    "proposition.pretrial-lawyer-must-be-informed-and-authorized-for-agenda",
}


def test_central_east_pretrial_readiness_is_exactly_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        room = explore_issue(registry, ISSUE_ID)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=PROVISION_IDS,
        )

    propositions = (
        room.propositions.governing
        + room.propositions.limiting
        + room.propositions.exception
    )
    assert {item.provision_id for item in room.provisions} >= PROVISION_IDS
    assert {item.proposition_id for item in propositions} >= PROPOSITION_IDS
    report = next(
        item
        for item in room.propositions.governing
        if item.proposition_id.endswith("partial-pretrial-report")
    )
    assert "At least seven days" in report.statement
    assert "serve, file, and upload" in report.statement
    sanctions = next(
        item
        for item in room.propositions.limiting
        if item.proposition_id.endswith("sanctions-and-possible-exclusion")
    )
    assert "costs sanction" in sanctions.statement
    assert "prohibiting testimony" in sanctions.statement
    assert "provision.rules-50.05" in {
        item.provision_id for item in room.provisions
    }
    assert {item.provision_id for item in authority.provisions} == PROVISION_IDS


def test_pretrial_readiness_reuses_rule_50_rule_53_and_case_center_rooms(
    ontario_registry: Path,
) -> None:
    contexts = {
        "issue.pretrial-attendance-authority-and-agenda",
        "issue.pretrial-readiness-certificate-and-brief",
        "issue.pretrial-report-certification-and-lawyer-undertaking",
        "issue.expert-reports-and-testimony",
        "issue.case-center-scope-uploads-and-deadlines",
        "issue.computation-and-extension-of-time",
    }

    with Registry.open(ontario_registry) as registry:
        readiness = explore_issue_journey(registry, ISSUE_ID, max_depth=0)
        consent = explore_issue_journey(registry, CONSENT_ISSUE_ID, max_depth=1)
        opposed = explore_issue_journey(registry, OPPOSED_ISSUE_ID, max_depth=1)

    rooms = {room.issue.issue_id: room for room in readiness.rooms}
    assert {ISSUE_ID, *contexts} <= set(rooms)
    assert {(ISSUE_ID, PalaceRelation.AFFECTS, context) for context in contexts} <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in readiness.edges
    }

    attendance = rooms["issue.pretrial-attendance-authority-and-agenda"]
    assert "provision.rules-50.05" in attendance.provision_ids
    assert "proposition.pretrial-lawyers-appear-and-parties-ordinarily-participate" in {
        item.proposition_id for item in attendance.propositions.governing
    }
    certificate = rooms["issue.pretrial-readiness-certificate-and-brief"]
    assert "provision.rules-50.03.1" in certificate.provision_ids
    assert (
        "proposition.action-parties-deliver-expert-readiness-certificate-thirty-days-before-pretrial"
        in {item.proposition_id for item in certificate.propositions.governing}
    )
    experts = rooms["issue.expert-reports-and-testimony"]
    assert "provision.rules-53.03" in experts.provision_ids

    for parent_id, journey in (
        (CONSENT_ISSUE_ID, consent),
        (OPPOSED_ISSUE_ID, opposed),
    ):
        assert (parent_id, PalaceRelation.PREREQUISITE_FOR, ISSUE_ID) in {
            (edge.source_issue_id, edge.relation, edge.target_issue_id)
            for edge in journey.edges
        }
