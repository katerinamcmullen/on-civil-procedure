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


def test_rule_25_particulars_demand_and_order_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "The opposite party ignored my demand for particulars of a pleading "
        "allegation for seven days. May the court order delivery within a "
        "specified time?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.pleading-particulars-demand-and-order",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-25.10"
    }
    statements = _governing_text(packet)
    assert "demands particulars" in statements
    assert "within seven days" in statements
    assert "order delivery within a specified time" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_25_striking_pleading_or_document_retrieves_then_grounds(
    ontario_registry: Path,
) -> None:
    query = (
        "May the court strike all or part of a pleading or other document, "
        "with or without leave to amend, because it may delay a fair trial, is "
        "scandalous or vexatious, or abuses the court's process?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.striking-pleading-or-document-for-prejudice-scandal-or-abuse",
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-25.11"
    }
    statements = _governing_text(packet)
    assert "strike out or expunge all or part" in statements
    assert "with or without leave to amend" in statements
    assert "prejudice or delay the fair trial" in statements
    assert "scandalous, frivolous, or vexatious" in statements
    assert "abuse of the court's process" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_25_pleading_remedies_reconnect_to_the_substantive_path(
    ontario_registry: Path,
) -> None:
    particulars = "issue.pleading-particulars-demand-and-order"
    striking = "issue.striking-pleading-or-document-for-prejudice-scandal-or-abuse"
    content = "issue.pleading-material-facts-law-alternatives-and-notice"
    special = "issue.pleading-state-of-mind-relief-and-damages-particulars"
    defence = "issue.defence-admissions-denials-versions-and-affirmative-matters"
    reply = "issue.reply-necessity-admissions-and-deemed-denial"
    law_motion = "issue.pretrial-pleading-question-of-law-determination"

    with Registry.open(ontario_registry) as registry:
        journeys = {
            root: explore_issue_journey(registry, root, max_depth=3)
            for root in (particulars, striking)
        }
        remedies = explore_issue_journey(registry, content, max_depth=1)

    assert {particulars, striking} <= {room.issue.issue_id for room in remedies.rooms}
    assert {
        (particulars, PalaceRelation.REMEDY_FOR, content),
        (striking, PalaceRelation.REMEDY_FOR, content),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in remedies.edges
    }

    for root, journey in journeys.items():
        assert {
            root,
            content,
            special,
            defence,
            reply,
            law_motion,
        } <= {room.issue.issue_id for room in journey.rooms}
        assert {
            (root, PalaceRelation.REMEDY_FOR, content),
            (content, PalaceRelation.PREREQUISITE_FOR, special),
            (content, PalaceRelation.PREREQUISITE_FOR, defence),
            (defence, PalaceRelation.PREREQUISITE_FOR, reply),
            (content, PalaceRelation.AFFECTS, law_motion),
        } <= {
            (edge.source_issue_id, edge.relation, edge.target_issue_id)
            for edge in journey.edges
        }
        assert {
            "provision.rules-25.06",
            "provision.rules-25.07",
            "provision.rules-25.08",
            "provision.rules-25.09",
        } <= {provision.provision_id for provision in journey.provisions}


def test_every_live_rule_25_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("25")
        confirmations = {
            provision.provision_id: confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
        }

    assert len(confirmations) == 11
    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
