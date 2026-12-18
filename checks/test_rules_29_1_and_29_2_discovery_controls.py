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


def _governing_text(packet: GroundedPacket) -> str:
    return " ".join(
        proposition.statement for proposition in packet.propositions.governing
    ).casefold()


def test_rule_29_1_discovery_plan_application_and_timing_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "Which discovery rules trigger an agreed plan, when is it due before "
        "sixty days after pleadings close or obtaining evidence, and when does "
        "a court plan displace it?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.discovery-plan-requirements",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.1.01",
        "provision.rules-29.1.03",
    }
    statements = _governing_text(packet)
    exceptions = " ".join(
        proposition.statement for proposition in packet.propositions.exception
    ).casefold()
    assert "rule 30, 31, 32, 33, or 35" in statements
    assert "rule 34 is not" in statements
    assert "before the earlier" in statements
    assert "60 days after the close of pleadings" in statements
    assert "attempting to obtain the evidence" in statements
    assert "court" in exceptions and "does not apply" in exceptions
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_29_1_discovery_plan_contents_and_updates_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "What must the written discovery plan say about document scope, affidavit "
        "dates, production, oral examinees, proportional completion, electronic "
        "discovery principles, and later updates?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.discovery-plan-written-contents-and-updates",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.1.03",
        "provision.rules-29.1.04",
    }
    statements = _governing_text(packet)
    assert "intended scope of documentary discovery" in statements
    assert "dates for service of each party's affidavit" in statements
    assert "timing, costs, and manner of document production" in statements
    assert "intended oral examinees" in statements
    assert "expeditious, cost-effective, and proportionate" in statements
    assert "electronic discovery" in statements
    assert "updated to reflect any changes" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_29_1_plan_failure_and_court_response_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "What can the court do on a Rules 30 to 35 discovery motion if parties "
        "failed to agree to or update a plan, and can it impose an examination "
        "schedule and just discovery limits?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.discovery-plan-noncompliance-and-court-response",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.1.05"
    }
    text = " ".join(
        proposition.statement
        for group in (
            packet.propositions.limiting,
            packet.propositions.exception,
        )
        for proposition in group
    ).casefold()
    assert "rules 30 to 35" in text
    assert "refuse to grant relief or award costs" in text
    assert "court-established plan" in text
    assert "set a schedule" in text
    assert "limits on the right of discovery" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_discovery_rules_share_one_document_definition_room(
    ontario_registry: Path,
) -> None:
    query = (
        "What does document mean for the discovery-plan and discovery-"
        "proportionality rules, and where does that definition come from?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.discovery-document-definition",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.1.02",
        "provision.rules-29.2.01",
        "provision.rules-31.01",
    }
    statements = _governing_text(packet)
    assert "rules 29.1 and 29.2" in statements
    assert "same meaning as in clause 30.01 (1) (a)" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_29_1_journey_traverses_plan_lifecycle_and_definition_context(
    ontario_registry: Path,
) -> None:
    trigger = "issue.discovery-plan-requirements"
    contents = "issue.discovery-plan-written-contents-and-updates"
    response = "issue.discovery-plan-noncompliance-and-court-response"
    definition = "issue.discovery-document-definition"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, trigger, max_depth=2)

    assert {trigger, contents, response, definition} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (trigger, PalaceRelation.PREREQUISITE_FOR, contents),
        (contents, PalaceRelation.PREREQUISITE_FOR, response),
        (trigger, PalaceRelation.AFFECTS, definition),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-29.1.01",
        "provision.rules-29.1.02",
        "provision.rules-29.1.03",
        "provision.rules-29.1.04",
        "provision.rules-29.1.05",
        "provision.rules-29.2.01",
    } <= {provision.provision_id for provision in journey.provisions}


def test_rule_29_2_application_and_factor_rooms_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    cases = (
        (
            "Which of Rules 30, 31, 34, and 35 trigger the court's discovery "
            "proportionality review for answering a question or producing a document?",
            "issue.proportionality-in-discovery",
            {"provision.rules-29.2.02"},
        ),
        (
            "Which unreasonable time, unjustified expense, undue prejudice, "
            "orderly-progress interference, other-source availability, and "
            "excessive document-volume factors must the court consider?",
            "issue.discovery-proportionality-burden-and-volume-factors",
            {"provision.rules-29.2.03"},
        ),
    )

    with Registry.open(ontario_registry) as registry:
        packets = [
            (
                expected,
                _retrieve_then_ground(registry, query, issue_id),
            )
            for query, issue_id, expected in cases
        ]

    for expected, packet in packets:
        assert {provision.provision_id for provision in packet.provisions} == expected
        assert packet.covered_items and packet.coverage_limits
        assert not packet.forms and not packet.deadline_results

    application = _governing_text(packets[0][1])
    assert "rule 30, 31, 34, or 35" in application
    assert "rules 32 and 33 are not" in application
    factors = _governing_text(packets[1][1])
    assert "time would be unreasonable" in factors
    assert "expense would be unjustified" in factors
    assert "undue prejudice" in factors
    assert "orderly progress" in factors
    assert "another source" in factors
    limiting = " ".join(
        proposition.statement for proposition in packets[1][1].propositions.limiting
    ).casefold()
    assert "excessive volume of documents" in limiting


def test_rule_29_2_journey_traverses_application_factors_and_definition(
    ontario_registry: Path,
) -> None:
    application = "issue.proportionality-in-discovery"
    factors = "issue.discovery-proportionality-burden-and-volume-factors"
    definition = "issue.discovery-document-definition"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, application, max_depth=1)

    assert {application, factors, definition} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (application, PalaceRelation.PREREQUISITE_FOR, factors),
        (application, PalaceRelation.AFFECTS, definition),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-29.1.02",
        "provision.rules-29.2.01",
        "provision.rules-29.2.02",
        "provision.rules-29.2.03",
    } <= {provision.provision_id for provision in journey.provisions}


def test_every_live_rule_29_1_and_29_2_provision_is_confirmable(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        groups = (registry.rule_group("29.1"), registry.rule_group("29.2"))
        confirmations = {
            provision.provision_id: confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for group in groups
            for provision in group.provisions
        }

    assert len(confirmations) == 8
    assert all(result.issue_ids for result in confirmations.values())
    assert all(
        result.propositions.governing
        or result.propositions.exception
        or result.propositions.limiting
        for result in confirmations.values()
    )
