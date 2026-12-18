from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    GroundedPacket,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation


def _retrieve_then_ground(
    registry: Registry,
    query: str,
    issue_id: str,
) -> GroundedPacket:
    return analyze_ontario_civil_procedure(
        registry,
        AnalysisRequest(
            issue_id=issue_id,
            query=query,
            max_adjacent_rooms=10,
        ),
    )


def _all_propositions(packet: GroundedPacket):
    groups = packet.propositions
    return (
        groups.governing
        + groups.supporting
        + groups.limiting
        + groups.contrary
        + groups.exception
        + groups.context
    )


def test_rule_30_party_production_and_court_controls_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "When must listed documents be brought to discovery and trial, and "
        "what powers govern production, privilege inspection, copying, divided "
        "disclosure, safe keeping, and an admitted document?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.document-production-and-court-control",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-30.04",
        "provision.rules-30.11",
        "provision.rules-34.10-4",
    }
    proposition_ids = {
        proposition.proposition_id for proposition in _all_propositions(packet)
    }
    assert proposition_ids == {
        "proposition.documents-must-be-produced-at-examination-and-trial",
        "proposition.court-may-order-party-document-production",
        "proposition.court-may-inspect-document-to-test-privilege",
        "proposition.inspecting-party-may-copy-reproducible-document",
        "proposition.court-may-permit-divided-document-disclosure",
        "proposition.court-may-deposit-document-for-safe-keeping",
        "proposition.admitted-document-must-be-produced-forthwith-or-within-two-days",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "without notice, summons, or order" in text
    assert "own expense" in text
    assert "seriously prejudice" in text
    assert "deposited with the registrar" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_30_disclosure_remedies_and_trial_use_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "What remedies apply to an omitted document, improper privilege claim, "
        "failure to disclose or produce, and attempted trial use of a document "
        "still claimed as privileged?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.documentary-disclosure-remedies-and-trial-use",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-30.06",
        "provision.rules-30.08-1",
        "provision.rules-30.08-2",
        "provision.rules-30.09",
    }
    proposition_ids = {
        proposition.proposition_id for proposition in _all_propositions(packet)
    }
    assert proposition_ids == {
        "proposition.court-may-address-omission-or-improper-privilege",
        "proposition.document-disclosure-failure-has-trial-consequences",
        "proposition.broader-documentary-noncompliance-permits-court-orders",
        "proposition.privileged-document-use-requires-timely-abandonment-or-leave",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "further and better affidavit" in text
    assert "cannot be used at trial" in text
    assert "may not use it at trial" in text
    assert "at least 90 days before the commencement of trial" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_30_nonparty_production_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "Can a party obtain a relevant non-privileged document from a non-party "
        "before trial, who receives notice, can the court inspect it or direct a "
        "certified copy, and who pays the non-party's reasonable production cost?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.nonparty-document-production-with-leave",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-30.10"
    }
    proposition_ids = {
        proposition.proposition_id for proposition in _all_propositions(packet)
    }
    assert proposition_ids == {
        "proposition.nonparty-document-production-requires-leave-and-two-findings",
        "proposition.nonparty-document-production-motion-requires-notice",
        "proposition.court-may-inspect-nonparty-document-or-direct-certified-copy",
        "proposition.moving-party-bears-nonparty-production-cost-unless-ordered-otherwise",
    }
    text = " ".join(
        proposition.statement for proposition in _all_propositions(packet)
    ).casefold()
    assert "relevant to a material issue" in text
    assert "unfair" in text and "proceed to trial" in text
    assert "every other party" in text
    assert "personally or by an alternative to personal service" in text
    assert "certified copy" in text
    assert "reasonable cost" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_30_journey_traverses_both_party_and_nonparty_routes(
    ontario_registry: Path,
) -> None:
    scope = "issue.documentary-discovery-scope"
    affidavit = "issue.affidavit-of-documents-and-continuing-disclosure"
    inspection = "issue.document-inspection-after-disclosure"
    production = "issue.document-production-and-court-control"
    remedies = "issue.documentary-disclosure-remedies-and-trial-use"
    nonparty = "issue.nonparty-document-production-with-leave"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, scope, max_depth=3)

    assert {
        scope,
        affidavit,
        inspection,
        production,
        remedies,
        nonparty,
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {
        (scope, PalaceRelation.PREREQUISITE_FOR, affidavit),
        (affidavit, PalaceRelation.PREREQUISITE_FOR, inspection),
        (affidavit, PalaceRelation.PREREQUISITE_FOR, remedies),
        (inspection, PalaceRelation.PREREQUISITE_FOR, production),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-30.01",
        "provision.rules-30.02",
        "provision.rules-30.03-1-to-3",
        "provision.rules-30.03-4",
        "provision.rules-30.03-5",
        "provision.rules-30.04",
        "provision.rules-30.05",
        "provision.rules-30.06",
        "provision.rules-30.07",
        "provision.rules-30.08-1",
        "provision.rules-30.08-2",
        "provision.rules-30.09",
        "provision.rules-30.10",
        "provision.rules-30.11",
    } <= {provision.provision_id for provision in journey.provisions}


def test_every_live_rule_30_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("30")
        confirmations = {
            provision.provision_id: confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
            if provision.catalog is not None
            and provision.catalog.status.value == "in_force"
        }

    assert len(confirmations) == 11
    assert all(result.issue_ids for result in confirmations.values())
    assert all(
        result.propositions.governing
        or result.propositions.limiting
        or result.propositions.exception
        for result in confirmations.values()
    )
