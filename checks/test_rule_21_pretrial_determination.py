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

RULE_21_ROOMS = {
    "issue.pretrial-pleading-question-of-law-determination": {"21.01"},
    "issue.no-reasonable-cause-pleading-strike-motion": {"21.01"},
    "issue.defendant-rule-21-stay-or-dismissal-grounds": {"21.01"},
    "issue.rule-21-promptness-and-costs": {"21.02"},
    "issue.rule-21-factums-and-service-times": {"21.03"},
}


def test_rule_21_packets_preserve_every_motion_evidence_and_factum_branch(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_21_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="determination of an issue before trial under Rule 21",
                    max_adjacent_rooms=8,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_21_ROOMS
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
            packet.propositions.governing
            + packet.propositions.limiting
            + packet.propositions.exception
            + packet.propositions.context
        )
    ]
    statements = " ".join(item.statement for item in propositions).casefold()
    assert "question of law raised by a pleading" in statements
    assert "substantially shorten the trial" in statements
    assert "substantial saving of costs" in statements
    assert "judge grants leave or the parties consent" in statements
    assert "no reasonable cause of action or defence" in statements
    assert "no evidence admissible" in statements
    assert "lacks subject-matter jurisdiction" in statements
    assert "lacks legal capacity" in statements
    assert "another proceeding is pending" in statements
    assert "frivolous, vexatious" in statements
    assert "must be made promptly" in statements
    assert "when awarding costs" in statements
    assert "factum meeting rule 4.06.1" in statements
    assert "at least seven days" in statements
    assert "at least four days" in statements


def test_rule_21_journey_traverses_alternate_motions_requirements_and_context(
    ontario_registry: Path,
) -> None:
    law = "issue.pretrial-pleading-question-of-law-determination"
    strike = "issue.no-reasonable-cause-pleading-strike-motion"
    defence = "issue.defendant-rule-21-stay-or-dismissal-grounds"
    promptness = "issue.rule-21-promptness-and-costs"
    factums = "issue.rule-21-factums-and-service-times"
    jurisdiction = "issue.jurisdiction-and-forum"
    parties = "issue.parties-and-joinder"
    abuse = "issue.facially-frivolous-vexatious-or-abusive-proceedings"
    costs = "issue.costs-discretion-and-factors"
    factum_content = "issue.factum-argument-citations-and-electronic-format"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, law, max_depth=2)

    assert {
        law,
        strike,
        defence,
        promptness,
        factums,
        jurisdiction,
        parties,
        abuse,
        costs,
        factum_content,
    } <= {room.issue.issue_id for room in journey.rooms}
    edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert (strike, PalaceRelation.ALTERNATIVE_TO, law) in edges
    assert (defence, PalaceRelation.ALTERNATIVE_TO, law) in edges
    assert (law, PalaceRelation.PREREQUISITE_FOR, promptness) in edges
    assert (promptness, PalaceRelation.PREREQUISITE_FOR, factums) in edges
    assert (defence, PalaceRelation.AFFECTS, jurisdiction) in edges
    assert (defence, PalaceRelation.AFFECTS, parties) in edges
    assert (defence, PalaceRelation.AFFECTS, abuse) in edges
    assert (promptness, PalaceRelation.AFFECTS, costs) in edges
    assert (factums, PalaceRelation.AFFECTS, factum_content) in edges


def test_every_live_rule_21_provision_has_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        group = registry.rule_group("21")
        confirmations = {
            provision.provision_id.removeprefix("provision.rules-"): confirm_rule(
                registry,
                provision.provision_id.removeprefix("provision.rules-"),
            )
            for provision in group.provisions
        }

    live = {
        provision.provision_id.removeprefix("provision.rules-")
        for provision in group.provisions
        if provision.catalog is not None
        and provision.catalog.status.value == "in_force"
    }
    revoked = {
        provision.provision_id.removeprefix("provision.rules-")
        for provision in group.provisions
        if provision.catalog is not None and provision.catalog.status.value == "revoked"
    }
    grounded = {
        number
        for number, result in confirmations.items()
        if result.issue_ids
        and (
            result.propositions.governing
            or result.propositions.limiting
            or result.propositions.exception
            or result.propositions.context
        )
    }

    assert len(live) == 3
    assert not revoked
    assert grounded == live
