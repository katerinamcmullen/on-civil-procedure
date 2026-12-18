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

RULE_4_FILING_ROOMS = {
    "issue.document-issuance-filing-channels-and-place": {"4.05"},
    "issue.electronic-original-retention-and-toronto-conversion": {"4.05"},
    "issue.civil-claims-online-portal": {"4.05.1"},
    "issue.civil-submissions-online-portal": {"4.05.2"},
    "issue.ontario-courts-public-portal": {"4.05.2.1"},
    "issue.case-center-scope-uploads-and-deadlines": {"4.05.3"},
    "issue.case-center-format-compendium-and-file-distinction": {"4.05.3"},
}

PRACTICE_DIRECTION_PROVISIONS = {
    "issue.document-issuance-filing-channels-and-place": {
        "provision.scj-civil-pd-scope",
        "provision.scj-civil-pd-11",
    },
    "issue.electronic-original-retention-and-toronto-conversion": {
        "provision.scj-civil-pd-scope",
        "provision.scj-civil-pd-13",
    },
    "issue.civil-submissions-online-portal": {"provision.scj-civil-pd-3"},
    "issue.ontario-courts-public-portal": {"provision.scj-civil-pd-scope"},
    "issue.case-center-scope-uploads-and-deadlines": {
        "provision.scj-civil-pd-2",
        "provision.scj-civil-pd-scope",
        "provision.scj-civil-pd-22",
        "provision.scj-civil-pd-25",
        "provision.scj-civil-pd-26",
    },
    "issue.case-center-format-compendium-and-file-distinction": {
        "provision.scj-civil-pd-2",
        "provision.scj-civil-pd-24",
        "provision.scj-civil-pd-scope",
        "provision.scj-civil-pd-7",
        "provision.scj-civil-pd-9",
        "provision.scj-civil-pd-27",
        "provision.scj-civil-pd-28-compendium-and-exhibits",
        "provision.scj-civil-pd-33",
        "provision.scj-civil-pd-34",
    },
}


def test_rule_4_filing_packets_ground_rules_and_practice_direction_without_forms(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_4_FILING_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="electronic court document filing and upload",
                    max_adjacent_rooms=5,
                ),
            )

    assert {
        issue_id: {
            provision.provision_id.removeprefix("provision.rules-")
            for provision in packet.provisions
            if provision.authority_id == "authority.rules-of-civil-procedure"
        }
        for issue_id, packet in packets.items()
    } == RULE_4_FILING_ROOMS
    assert {
        issue_id: {
            provision.provision_id
            for provision in packet.provisions
            if provision.authority_id
            == "authority.scj-consolidated-civil-provincial-practice-direction"
        }
        for issue_id, packet in packets.items()
    } == {
        issue_id: PRACTICE_DIRECTION_PROVISIONS.get(issue_id, set())
        for issue_id in RULE_4_FILING_ROOMS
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
        for proposition in packet.propositions.governing
    ).casefold()
    assert "personal attendance" in statements
    assert "office of commencement" in statements
    assert "no receipt record" in statements
    assert "except for documents using teranet software" in statements
    assert "thirtieth day after the appeal period expires" in statements
    assert "no later than five days" in statements
    assert "does not apply to toronto proceedings" in statements
    assert "accept court documents electronically" in statements
    assert "rule 13.1 county field" in statements
    assert "not filed or issued" in statements
    assert "supported sheriff filing" in statements
    assert "2 p.m. three days before" in statements
    assert "five days before the event" in statements
    assert "ordinarily requires no compendium" in statements
    assert "pdf and word" in statements
    assert "freely accessible specified legal or government source" in statements
    assert "neither filing nor service" in statements
    assert "ordinarily permits only already-filed documents" in statements
    assert "date indicated on the document" in statements
    assert "other than divisional court and small claims court" in statements
    assert "three business days or fewer away" in statements


def test_rule_4_filing_journeys_expose_routes_and_upload_requirements(
    ontario_registry: Path,
) -> None:
    filing = "issue.document-issuance-filing-channels-and-place"
    retention = "issue.electronic-original-retention-and-toronto-conversion"
    claims = "issue.civil-claims-online-portal"
    submissions = "issue.civil-submissions-online-portal"
    public = "issue.ontario-courts-public-portal"
    case_scope = "issue.case-center-scope-uploads-and-deadlines"
    case_format = "issue.case-center-format-compendium-and-file-distinction"

    with Registry.open(ontario_registry) as registry:
        filing_journey = explore_issue_journey(registry, filing, max_depth=1)
        case_journey = explore_issue_journey(registry, case_scope, max_depth=1)

    filing_rooms = {room.issue.issue_id for room in filing_journey.rooms}
    assert {filing, retention, claims, submissions, public, case_scope} <= filing_rooms
    filing_edges = {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in filing_journey.edges
    }
    assert (filing, PalaceRelation.AFFECTS, claims) in filing_edges
    assert (filing, PalaceRelation.AFFECTS, submissions) in filing_edges
    assert (filing, PalaceRelation.AFFECTS, public) in filing_edges
    assert (filing, PalaceRelation.PREREQUISITE_FOR, retention) in filing_edges
    assert (filing, PalaceRelation.PREREQUISITE_FOR, case_scope) in filing_edges

    assert {case_scope, case_format} <= {
        room.issue.issue_id for room in case_journey.rooms
    }
    assert (
        case_scope,
        PalaceRelation.PREREQUISITE_FOR,
        case_format,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in case_journey.edges
    }


def test_rule_4_filing_provisions_have_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    expected = {"4.05", "4.05.1", "4.05.2", "4.05.2.1", "4.05.3"}
    with Registry.open(ontario_registry) as registry:
        confirmations = {number: confirm_rule(registry, number) for number in expected}

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
