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

RULE_4_EVIDENCE_ROOMS = {
    "issue.affidavit-form-content-and-exhibits": {
        "provision.rules-4.02",
        "provision.rules-4.06",
    },
    "issue.affidavit-jurats-representatives-and-alterations": {
        "provision.rules-4.02",
        "provision.rules-4.06",
    },
    "issue.factum-argument-citations-and-electronic-format": {"provision.rules-4.06.1"},
    "issue.book-of-authorities-requirement-and-content": {
        "provision.rules-4.06.1",
        "provision.scj-civil-pd-scope",
        "provision.scj-civil-pd-94",
        "provision.scj-civil-pd-95",
        "provision.scj-civil-pd-96",
        "provision.scj-civil-pd-97",
        "provision.scj-civil-pd-98",
    },
}


def test_rule_4_affidavit_packets_include_the_current_affidavit_form(
    ontario_registry: Path,
) -> None:
    packets = {}
    with Registry.open(ontario_registry) as registry:
        for issue_id in RULE_4_EVIDENCE_ROOMS:
            packets[issue_id] = analyze_ontario_civil_procedure(
                registry,
                AnalysisRequest(
                    issue_id=issue_id,
                    query="affidavit or factum preparation",
                    max_adjacent_rooms=5,
                ),
            )

    assert {
        issue_id: {provision.provision_id for provision in packet.provisions}
        for issue_id, packet in packets.items()
    } == RULE_4_EVIDENCE_ROOMS
    assert {
        issue_id: {authority.authority_id for authority in packet.authorities}
        for issue_id, packet in packets.items()
    } == {
        issue_id: (
            {
                "authority.rules-of-civil-procedure",
                "authority.scj-consolidated-civil-provincial-practice-direction",
            }
            if issue_id == "issue.book-of-authorities-requirement-and-content"
            else {"authority.rules-of-civil-procedure"}
        )
        for issue_id in RULE_4_EVIDENCE_ROOMS
    }
    assert all(
        packet.covered_items and packet.coverage_limits for packet in packets.values()
    )
    assert {
        form.form_number
        for form in packets["issue.affidavit-form-content-and-exhibits"].forms
    } == {"4A", "4B", "4C", "4D"}
    assert {
        form.form_number
        for form in packets[
            "issue.affidavit-jurats-representatives-and-alterations"
        ].forms
    } == {"4A", "4B", "4C", "4D"}
    assert all(not packet.deadline_results for packet in packets.values())

    statements = " ".join(
        proposition.statement
        for packet in packets.values()
        for proposition in packet.propositions.governing
    ).casefold()
    assert "first person" in statements
    assert "personal knowledge" in statements
    assert "produced-and-shown exhibit" in statements
    assert "unless doing so is impractical" in statements
    assert "separate jurats" in statements
    assert "corporation may use an officer" in statements
    assert "named interpreter" in statements
    assert "only with leave" in statements
    assert "paragraph, provision, or page" in statements
    assert "every cited authority is authentic" in statements
    assert "every quotation accurately reproduces" in statements
    assert "absent contrary evidence" in statements
    assert "appropriate bookmarks" in statements
    assert "except in a court of appeal proceeding" in statements
    assert "includes a copy of every cited authority" in statements
    assert "apply in addition" in statements


def test_rule_4_affidavit_and_factum_journeys_reach_dependent_rooms(
    ontario_registry: Path,
) -> None:
    content = "issue.court-document-content-and-bilingual-text"
    affidavit = "issue.affidavit-form-content-and-exhibits"
    jurats = "issue.affidavit-jurats-representatives-and-alterations"
    factum = "issue.factum-argument-citations-and-electronic-format"
    authorities = "issue.book-of-authorities-requirement-and-content"

    with Registry.open(ontario_registry) as registry:
        content_journey = explore_issue_journey(registry, content, max_depth=1)
        affidavit_journey = explore_issue_journey(registry, affidavit, max_depth=1)
        factum_journey = explore_issue_journey(registry, factum, max_depth=1)

    assert {content, affidavit, factum} <= {
        room.issue.issue_id for room in content_journey.rooms
    }
    assert (
        affidavit,
        PalaceRelation.PREREQUISITE_FOR,
        jurats,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in affidavit_journey.edges
    }
    assert (
        factum,
        PalaceRelation.PREREQUISITE_FOR,
        authorities,
    ) in {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in factum_journey.edges
    }


def test_rule_4_affidavit_and_factum_provisions_have_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        confirmations = {
            number: confirm_rule(registry, number) for number in {"4.06", "4.06.1"}
        }

    assert all(result.issue_ids for result in confirmations.values())
    assert all(result.propositions.governing for result in confirmations.values())
