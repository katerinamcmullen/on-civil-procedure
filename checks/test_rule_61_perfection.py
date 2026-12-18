from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue_journey,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

PERFECTION_ROOMS = {
    "issue.appeal-records-and-appellant-factum": {
        "provision.rules-61.04",
        "provision.rules-61.10",
        "provision.rules-61.10.1",
        "provision.rules-61.11",
        "provision.scj-civil-pd-120",
        "provision.scj-divisional-pd-151",
    },
    "issue.appeal-perfection-and-listing": {"provision.rules-61.09"},
    "issue.respondent-factum-compendium-and-cross-appeal-response": {
        "provision.rules-61.12"
    },
}


def test_rule_61_perfection_packets_ground_rules_61_09_to_61_12(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in PERFECTION_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="Rule 61 appellate record and perfection",
                    max_adjacent_rooms=10,
                ),
            )

    assert {
        issue_id: {provision.provision_id for provision in packet.provisions}
        for issue_id, packet in packets.items()
    } == PERFECTION_ROOMS
    assert {
        issue_id: {authority.authority_id for authority in packet.authorities}
        for issue_id, packet in packets.items()
    } == {
        "issue.appeal-records-and-appellant-factum": {
            "authority.rules-of-civil-procedure",
            "authority.scj-consolidated-civil-provincial-practice-direction",
            "authority.scj-divisional-court-consolidated-practice-direction",
        },
        "issue.appeal-perfection-and-listing": {"authority.rules-of-civil-procedure"},
        "issue.respondent-factum-compendium-and-cross-appeal-response": {
            "authority.rules-of-civil-procedure"
        },
    }
    assert all(
        packet.covered_items and packet.coverage_limits for packet in packets.values()
    )
    assert all(
        not packet.forms and not packet.deadline_results for packet in packets.values()
    )

    statements = " ".join(
        proposition.statement
        for packet in packets.values()
        for proposition in (
            packet.propositions.governing
            + packet.propositions.limiting
            + packet.propositions.exception
        )
    ).casefold()
    assert "within 30 days after filing the notice of appeal" in statements
    assert "within 60 days after receiving notice" in statements
    assert "appealed order as issued and entered" in statements
    assert "9,200 words and 40 pages" in statements
    assert "within 60 days after service" in statements
    assert "10 days after service" in statements
    assert "does not move rule 61.04" in statements


def test_rule_61_evidence_to_response_journey_is_grounded_end_to_end(
    ontario_registry: Path,
) -> None:
    evidence = "issue.appeal-evidence-and-transcripts"
    records = "issue.appeal-records-and-appellant-factum"
    perfection = "issue.appeal-perfection-and-listing"
    response = "issue.respondent-factum-compendium-and-cross-appeal-response"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, evidence, max_depth=3)

    assert {room.issue.issue_id for room in journey.rooms} == {
        evidence,
        records,
        perfection,
        response,
        "issue.appeal-commencement-and-jurisdiction-notice",
        "issue.appeal-delay-dismissal",
    }
    assert {
        (evidence, PalaceRelation.PREREQUISITE_FOR, records),
        (records, PalaceRelation.PREREQUISITE_FOR, perfection),
        (perfection, PalaceRelation.PREREQUISITE_FOR, response),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        provision.provision_id.removeprefix("provision.rules-")
        for provision in journey.provisions
    } >= {
        "61.05",
        "61.09",
        "61.10",
        "61.10.1",
        "61.11",
        "61.12",
        "61.13",
        "61.13.0.1",
        "61.13.1",
    }
    assert {
        "authority.rules-of-civil-procedure",
        "authority.scj-consolidated-civil-provincial-practice-direction",
    } <= {authority.authority_id for authority in journey.authorities}
    assert {
        "provision.scj-civil-pd-120",
        "provision.scj-divisional-pd-151",
    } <= {provision.provision_id for provision in journey.provisions}
