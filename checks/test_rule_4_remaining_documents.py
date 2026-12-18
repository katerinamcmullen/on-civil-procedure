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

RULE_4_REMAINING_ROOMS = {
    "issue.paper-document-binding-and-cover-colours": {"4.07"},
    "issue.registrar-requisition-and-document-transmission": {"4.08", "4.10"},
    "issue.transcript-layout-and-question-answer-format": {"4.09"},
    "issue.transcript-cover-contents-and-electronic-provision": {"4.09"},
    "issue.constitutional-notice-form-and-court-email": {"4.11", "4.12"},
}


def test_remaining_rule_4_packets_are_grounded_without_forms(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_4_REMAINING_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="court document transcript requisition or email",
                    max_adjacent_rooms=5,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
        }
        for issue_id, packet in packets.items()
    } == RULE_4_REMAINING_ROOMS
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

    statements = " ".join(
        proposition.statement
        for packet in packets.values()
        for proposition in packet.propositions.governing
    ).casefold()
    assert "light blue backsheets" in statements
    assert "externally referenced further-evidence motion" in statements
    assert "176 g/m² cover stock" in statements
    assert "prescribed requisition" in statements
    assert "back to the registrar at the commencement office" in statements
    assert "25-millimetre left margin" in statements
    assert "32 lines" in statements
    assert "in-court continuation lines begin at the margin" in statements
    assert "jury charge" in statements and "re-charge" in statements
    assert "provided electronically" in statements
    assert "without supplying that provision's trigger" in statements
    assert "latest address in the applicable court file" in statements
    assert "despite anything to the contrary" in statements


def test_remaining_rule_4_journeys_connect_document_steps(
    ontario_registry: Path,
) -> None:
    content = "issue.court-document-content-and-bilingual-text"
    binding = "issue.paper-document-binding-and-cover-colours"
    transcript = "issue.transcript-layout-and-question-answer-format"
    transcript_contents = "issue.transcript-cover-contents-and-electronic-provision"
    copies = "issue.certified-court-copies-and-rules-notices"
    requisition = "issue.registrar-requisition-and-document-transmission"

    with Registry.open(ontario_registry) as registry:
        content_journey = explore_issue_journey(registry, content, max_depth=1)
        transcript_journey = explore_issue_journey(
            registry,
            transcript,
            max_depth=1,
        )
        copies_journey = explore_issue_journey(registry, copies, max_depth=1)

    assert {content, binding, transcript} <= {
        room.issue.issue_id for room in content_journey.rooms
    }
    assert (
        transcript,
        PalaceRelation.PREREQUISITE_FOR,
        transcript_contents,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in transcript_journey.edges
    }
    assert (
        copies,
        PalaceRelation.PREREQUISITE_FOR,
        requisition,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in copies_journey.edges
    }


def test_remaining_live_rule_4_provisions_have_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    expected = {"4.07", "4.08", "4.09", "4.10", "4.11", "4.12"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
