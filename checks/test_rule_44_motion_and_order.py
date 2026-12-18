from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    confirm_rule,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)


def test_rule_44_motion_and_order_retrieve_then_ground(
    ontario_registry: Path,
) -> None:
    query = (
        "What affidavit evidence supports interim recovery of personal property, "
        "when can the plaintiff proceed without notice, and what description "
        "and value must the order contain?"
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id="issue.interim-personal-property-motion-evidence-and-order",
                query=query,
                max_adjacent_rooms=10,
            ),
        )

    assert {item.provision_id for item in packet.provisions} == {
        "provision.rules-44.01",
        "provision.rules-44.02",
    }
    assert {item.proposition_id for item in packet.propositions.governing} == {
        "proposition.interim-personal-property-motion-affidavit-has-five-"
        "required-subjects",
        "proposition.interim-personal-property-motion-ordinarily-requires-"
        "defendant-notice",
        "proposition.interim-personal-property-order-must-identify-and-value-property",
    }
    text = " ".join(item.statement for item in packet.propositions.governing).casefold()
    assert "ownership or lawful possessory entitlement" in text
    assert "improperly prevent recovery" in text
    assert "readily identifiable" in text
    assert packet.covered_items and packet.coverage_limits
    assert not packet.forms and not packet.deadline_results


def test_rule_44_01_and_44_02_have_exact_confirmable_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        results = tuple(confirm_rule(registry, number) for number in ("44.01", "44.02"))

    assert all(result.issue_ids for result in results)
    assert all(result.propositions.governing for result in results)
