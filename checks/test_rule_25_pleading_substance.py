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


def test_rule_25_material_facts_law_and_alternatives_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "May a pleading include evidence or unsupported legal conclusions, "
        "plead inconsistent facts in the alternative, and paraphrase a "
        "material document or conversation?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.pleading-material-facts-law-alternatives-and-notice",
        )

    statements = _governing_text(packet)
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-25.06"
    }
    assert "material facts" in statements and "not the evidence" in statements
    assert "conclusion of law" in statements
    assert "clearly stated as alternatives" in statements
    assert "precise words" in statements and "themselves material" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_25_state_of_mind_relief_and_damages_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "What particulars are needed for fraud, misrepresentation, breach of "
        "trust, malice, or intent, and how must relief, damages, and later "
        "special damages be pleaded?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.pleading-state-of-mind-relief-and-damages-particulars",
        )

    statements = _governing_text(packet)
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-25.06"
    }
    assert "full particulars" in statements
    assert "knowledge may be alleged as a fact" in statements
    assert "nature of the relief" in statements
    assert "each claimant for each claim" in statements
    assert "not less than ten days before trial" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_25_defence_responses_and_affirmative_matters_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "In a defence, what must be admitted or denied, how is a different "
        "version or surprising affirmative defence pleaded, and what does a "
        "denial of an alleged agreement actually deny?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.defence-admissions-denials-versions-and-affirmative-matters",
        )

    statements = _governing_text(packet)
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-25.07",
        "provision.rules-25.09",
    }
    assert "does not dispute" in statements
    assert "deemed admitted" in statements and "no knowledge" in statements
    assert "own version of the facts" in statements
    assert "take the opposite party by surprise" in statements
    assert "not its legality or legal sufficiency" in statements
    assert "damages remains in issue" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_25_reply_necessity_admissions_and_effect_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "The defence gives a different version and raises a surprising new "
        "matter. When is a reply required, what happens if none is delivered, "
        "and what must a delivered reply admit?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = _retrieve_then_ground(
            registry,
            query,
            "issue.reply-necessity-admissions-and-deemed-denial",
        )

    statements = _governing_text(packet)
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-25.07",
        "provision.rules-25.08",
        "provision.rules-25.09",
    }
    assert "different version" in statements and "deliver a reply" in statements
    assert "take the opposite party by surprise" in statements
    assert "may not otherwise deliver a reply" in statements
    assert "deemed to deny" in statements
    assert "does not dispute" in statements
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_25_substance_journey_branches_then_reaches_reply_and_close(
    ontario_registry: Path,
) -> None:
    content = "issue.pleading-material-facts-law-alternatives-and-notice"
    particulars = "issue.pleading-state-of-mind-relief-and-damages-particulars"
    defence = "issue.defence-admissions-denials-versions-and-affirmative-matters"
    reply = "issue.reply-necessity-admissions-and-deemed-denial"
    close = "issue.pleading-delivery-periods-and-close"
    law_motion = "issue.pretrial-pleading-question-of-law-determination"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, content, max_depth=3)

    assert {
        content,
        particulars,
        defence,
        reply,
        close,
        law_motion,
    } <= {room.issue.issue_id for room in journey.rooms}
    assert {
        (content, PalaceRelation.PREREQUISITE_FOR, particulars),
        (content, PalaceRelation.PREREQUISITE_FOR, defence),
        (defence, PalaceRelation.PREREQUISITE_FOR, reply),
        (reply, PalaceRelation.PREREQUISITE_FOR, close),
        (content, PalaceRelation.AFFECTS, law_motion),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {f"provision.rules-25.{number:02d}" for number in range(4, 10)} <= {
        provision.provision_id for provision in journey.provisions
    }


def test_rule_25_substance_provisions_have_confirmable_palace_grounding(
    ontario_registry: Path,
) -> None:
    expected = {f"25.{number:02d}" for number in range(6, 10)}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
