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

RULE_7_SELECTION_ROOMS = {
    "issue.litigation-guardian-representation-duties-and-title": {"7.01"},
    "issue.litigation-guardian-selection-framework": {"7.01.1"},
    "issue.claimant-litigation-guardian-without-order": {"7.02"},
    "issue.claimant-guardian-affidavit-noncompliance": {"7.02"},
    "issue.opposite-party-litigation-guardian-without-order": {"7.03"},
    "issue.opposite-party-guardian-affidavit-noncompliance": {"7.03"},
}


def test_rule_7_guardian_selection_packets_preserve_party_side_branches(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_7_SELECTION_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="litigation guardian for party under disability",
                    max_adjacent_rooms=5,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_7_SELECTION_ROOMS
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets.values()
    )
    assert all(
        packet.covered_items and packet.coverage_limits for packet in packets.values()
    )
    assert all(
        not packet.forms and not packet.deadline_results for packet in packets.values()
    )

    propositions = [
        proposition
        for packet in packets.values()
        for proposition in (
            packet.propositions.governing + packet.propositions.exception
        )
    ]
    statements = " ".join(item.statement for item in propositions).casefold()
    assert "commenced, continued, or defended" in statements
    assert "diligently attend to" in statements
    assert "must be represented by a lawyer" in statements
    assert "claimant-side litigation guardian" in statements
    assert "before april 3, 1995" in statements
    assert "only from commencement" in statements
    assert "potential personal liability for awarded costs" in statements
    assert "within 15 days after receipt" in statements
    assert "no opposite party has filed a document" in statements
    assert "does not bar a subsequent commencement" in statements
    assert "six stated categories" in statements
    assert "minor's estate or trust interest" in statements
    assert "promise to retain counsel after appointment" in statements
    assert "party other than the party under disability" in statements
    assert {
        item.proposition_id for item in propositions if item.role.value == "exception"
    } == {
        "proposition.public-litigation-offices-need-not-file-rule-7-02-affidavit",
        (
            "proposition.public-offices-and-claimant-guardian-defending-"
            "counterclaim-need-no-rule-7-03-affidavit"
        ),
    }


def test_rule_7_guardian_selection_journey_reaches_both_sides_and_cure_paths(
    ontario_registry: Path,
) -> None:
    representation = "issue.litigation-guardian-representation-duties-and-title"
    selection = "issue.litigation-guardian-selection-framework"
    claimant = "issue.claimant-litigation-guardian-without-order"
    claimant_cure = "issue.claimant-guardian-affidavit-noncompliance"
    opposite = "issue.opposite-party-litigation-guardian-without-order"
    opposite_cure = "issue.opposite-party-guardian-affidavit-noncompliance"

    with Registry.open(ontario_registry) as registry:
        root_journey = explore_issue_journey(
            registry,
            representation,
            max_depth=2,
        )
        claimant_journey = explore_issue_journey(
            registry,
            claimant,
            max_depth=1,
        )
        opposite_journey = explore_issue_journey(
            registry,
            opposite,
            max_depth=1,
        )

    assert {representation, selection, claimant, opposite} <= {
        room.issue.issue_id for room in root_journey.rooms
    }
    assert {claimant, claimant_cure} <= {
        room.issue.issue_id for room in claimant_journey.rooms
    }
    assert {opposite, opposite_cure} <= {
        room.issue.issue_id for room in opposite_journey.rooms
    }
    assert (
        claimant,
        PalaceRelation.PREREQUISITE_FOR,
        claimant_cure,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in claimant_journey.edges
    }


def test_first_four_live_rule_7_provisions_have_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    expected = {"7.01", "7.01.1", "7.02", "7.03"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
