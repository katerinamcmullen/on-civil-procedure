from __future__ import annotations

from pathlib import Path

import pytest

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

DEFINITION = "issue.partial-settlement-definition-and-application"
DISCLOSURE = "issue.partial-settlement-disclosure-record-and-remedies"
DISABILITY = "issue.partial-settlement-disability-approval-and-amount-disclosure"


@pytest.mark.parametrize(
    ("query", "issue_id", "fragments"),
    (
        (
            "What makes a binding agreement among some plaintiffs and defendants "
            "a partial settlement when another defendant remains and the case continues?",
            DEFINITION,
            ("nonparty defendant", "continuation", "judicial-review application"),
        ),
        (
            "When must a settling plaintiff disclose nonmonetary terms, serve and "
            "file the prescribed record, and what remedies follow nondisclosure?",
            DISCLOSURE,
            (
                "immediately",
                "seven days before",
                "confidentiality",
                "evidence striking",
                "subject to rule 49.14 (8)",
            ),
        ),
        (
            "What notices and anti-prejudice safeguards apply while a partial "
            "settlement awaits disability approval, and who directs amount disclosure?",
            DISABILITY,
            ("within seven days", "prejudicing", "double recovery", "written motion"),
        ),
    ),
)
def test_rule_49_partial_settlement_queries_retrieve_then_ground(
    ontario_registry: Path,
    query: str,
    issue_id: str,
    fragments: tuple[str, ...],
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=issue_id,
                query=query,
                max_adjacent_rooms=10,
            ),
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-49.14"
    }
    groups = packet.propositions
    propositions = groups.governing + groups.limiting + groups.exception
    statements = " ".join(item.statement for item in propositions).casefold()
    assert all(fragment in statements for fragment in fragments)
    assert packet.covered_items and packet.coverage_limits
    if issue_id == DISCLOSURE:
        assert {form.form_number for form in packet.forms} == {"49E"}
    else:
        assert not packet.forms
    assert not packet.deadline_results


def test_rule_49_partial_settlement_journey_reaches_disclosure_and_approval_context(
    ontario_registry: Path,
) -> None:
    approval = "issue.settlement-approval-for-party-under-disability"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, DEFINITION, max_depth=2)

    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (DEFINITION, PalaceRelation.PREREQUISITE_FOR, DISCLOSURE) in edges
    assert (DISABILITY, PalaceRelation.EXCEPTION_TO, DISCLOSURE) in edges
    assert (DISABILITY, PalaceRelation.AFFECTS, approval) in edges
    assert {
        "provision.rules-7.08",
        "provision.rules-37.12.1",
        "provision.rules-49.14",
        "provision.rules-63.03",
        "provision.rules-68.02",
        "provision.rules-68.03",
        "provision.rules-77.08",
    } <= {item.provision_id for item in journey.provisions}


def test_every_live_rule_49_heading_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("49")
        results = {
            item.provision_id: confirm_rule(
                registry,
                item.provision_id.removeprefix("provision.rules-"),
            )
            for item in group.provisions
            if item.catalog is not None and item.catalog.status.value == "in_force"
        }

    assert len(group.provisions) == 15
    assert len(results) == 15
    assert all(result.issue_ids for result in results.values())
    assert all(
        result.propositions.governing
        or result.propositions.limiting
        or result.propositions.exception
        or result.propositions.context
        for result in results.values()
    )
