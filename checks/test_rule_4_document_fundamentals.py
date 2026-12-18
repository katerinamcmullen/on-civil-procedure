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

RULE_4_DOCUMENT_ROOMS = {
    "issue.court-document-format-and-electronic-signatures": {
        "4.01",
        "4.01.1",
    },
    "issue.court-document-content-and-bilingual-text": {
        "4.02",
        "4.02.1",
    },
    "issue.certified-court-copies-and-rules-notices": {"4.03", "4.04"},
}


def test_rule_4_document_packets_ground_rules_and_document_forms(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_4_DOCUMENT_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 4 court documents",
                    max_adjacent_rooms=5,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_4_DOCUMENT_ROOMS
    assert all(
        {authority.authority_id for authority in packet.authorities}
        == {"authority.rules-of-civil-procedure"}
        for packet in packets.values()
    )
    assert all(
        packet.covered_items and packet.coverage_limits for packet in packets.values()
    )
    assert {
        form.form_number
        for form in packets[
            "issue.court-document-content-and-bilingual-text"
        ].forms
    } == {"4A", "4B", "4C"}
    assert all(not packet.deadline_results for packet in packets.values())

    statements = " ".join(
        proposition.statement
        for packet in packets.values()
        for proposition in packet.propositions.governing
    ).casefold()
    assert "40-millimetre left margin" in statements
    assert "at least 12-point or 10-pitch" in statements
    assert "electronic signature means" in statements
    assert "followed by “and others”" in statements
    assert "prescribed backsheet" in statements
    assert "english version" in statements
    assert "registrar's signature and certification date" in statements
    assert "printing a registrar-provided electronic certified copy" in statements
    assert "if electronic means are authorized" in statements


def test_rule_4_document_journey_connects_format_to_required_content(
    ontario_registry: Path,
) -> None:
    formatting = "issue.court-document-format-and-electronic-signatures"
    content = "issue.court-document-content-and-bilingual-text"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, formatting, max_depth=1)

    assert {formatting, content} <= {room.issue.issue_id for room in journey.rooms}
    assert (
        formatting,
        PalaceRelation.PREREQUISITE_FOR,
        content,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }


def test_first_six_live_rule_4_provisions_have_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    expected = {"4.01", "4.01.1", "4.02", "4.02.1", "4.03", "4.04"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
