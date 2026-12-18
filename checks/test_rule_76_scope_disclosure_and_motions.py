from __future__ import annotations

from pathlib import Path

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

RULE_76_FIRST_SLICE_ROOMS = {
    "issue.simplified-procedure-scope-and-other-rules": {"76.01"},
    "issue.simplified-procedure-eligibility-and-election": {"14.03.1", "76.02"},
    "issue.simplified-procedure-exit-to-ordinary-procedure": {
        "14.03.1",
        "76.01",
        "76.02",
    },
    "issue.simplified-procedure-entry-reentry-and-abandonment": {"76.02"},
    "issue.simplified-procedure-jury-restriction-and-exception": {"76.02.1"},
    "issue.simplified-procedure-document-and-witness-disclosure": {"76.03"},
    "issue.simplified-procedure-discovery-limits": {"76.04"},
    "issue.simplified-procedure-motions": {"76.05"},
    "issue.simplified-procedure-settlement-and-disclosure-meeting": {"76.08"},
}


def test_rule_76_first_slice_packets_ground_behavior_with_attached_form(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_76_FIRST_SLICE_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 76 simplified procedure",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
            if provision.authority_id == "authority.rules-of-civil-procedure"
        }
        for issue_id, packet in packets.items()
    } == RULE_76_FIRST_SLICE_ROOMS
    assert all(
        packet.covered_items and packet.coverage_limits for packet in packets.values()
    )
    form_id = "form.notice-whether-action-under-rule-76-76a"
    assert {
        issue_id: {form.form_id for form in packet.forms}
        for issue_id, packet in packets.items()
        if packet.forms
    } == {
        "issue.simplified-procedure-exit-to-ordinary-procedure": {form_id},
        "issue.simplified-procedure-entry-reentry-and-abandonment": {form_id},
    }
    assert all(
        "provision.ontario-civil-form-76a.body"
        in {provision.provision_id for provision in packets[issue_id].provisions}
        for issue_id in (
            "issue.simplified-procedure-exit-to-ordinary-procedure",
            "issue.simplified-procedure-entry-reentry-and-abandonment",
        )
    )
    assert all(not packet.deadline_results for packet in packets.values())

    statements = " ".join(
        proposition.statement
        for packet in packets.values()
        for proposition in (
            packet.propositions.governing
            + packet.propositions.limiting
            + packet.propositions.exception
            + packet.propositions.context
        )
    ).casefold()
    assert "class actions" in statements
    assert "$200,000 or less" in statements
    assert "each plaintiff’s claim" in statements
    assert "stays there unless" in statements
    assert "cannot be brought in another proceeding" in statements
    assert "false imprisonment" in statements
    assert "within 10 days after pleadings close" in statements
    assert "three hours in total" in statements
    assert "eight listed" in statements
    assert "within 60 days after the first defence" in statements


def test_rule_76_journey_traverses_route_choice_disclosure_and_settlement(
    ontario_registry: Path,
) -> None:
    eligibility = "issue.simplified-procedure-eligibility-and-election"
    exit_route = "issue.simplified-procedure-exit-to-ordinary-procedure"
    reentry = "issue.simplified-procedure-entry-reentry-and-abandonment"
    jury = "issue.simplified-procedure-jury-restriction-and-exception"
    disclosure = "issue.simplified-procedure-document-and-witness-disclosure"
    discovery = "issue.simplified-procedure-discovery-limits"
    settlement = "issue.simplified-procedure-settlement-and-disclosure-meeting"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, eligibility, max_depth=3)

    assert {
        eligibility,
        exit_route,
        reentry,
        jury,
        disclosure,
        discovery,
        settlement,
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {
        (eligibility, PalaceRelation.PREREQUISITE_FOR, exit_route),
        (exit_route, PalaceRelation.AFFECTS, reentry),
        (eligibility, PalaceRelation.AFFECTS, jury),
        (eligibility, PalaceRelation.PREREQUISITE_FOR, disclosure),
        (disclosure, PalaceRelation.PREREQUISITE_FOR, discovery),
        (discovery, PalaceRelation.PREREQUISITE_FOR, settlement),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {authority.authority_id for authority in journey.authorities} == {
        "authority.ontario-civil-form-76a",
        "authority.rules-of-civil-procedure",
    }


def test_rule_76_first_slice_has_exact_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    expected = {
        "76.01",
        "76.02",
        "76.02.1",
        "76.03",
        "76.04",
        "76.05",
        "76.08",
    }
    with Registry.open(ontario_registry) as registry:
        confirmations = {
            number: confirm_rule(registry, number)
            for number in expected | {"76.06", "76.07"}
        }

    assert all(confirmations[number].issue_ids for number in expected)
    assert confirmations["76.06"].issue_ids == ()
    assert confirmations["76.07"].issue_ids == ()
