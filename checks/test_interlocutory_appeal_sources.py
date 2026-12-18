from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import Registry, search_palace


def test_associate_judge_appeal_search_exposes_statute_rules_and_leave_gate(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = search_palace(
            registry,
            "appeal associate judge interlocutory order consent costs only "
            "Rule 62.01 time",
            limit=5,
        )

    assert "issue.associate-judge-interlocutory-appeal-route" in {
        hit.issue_id for hit in result.hits[:3]
    }
    provision_ids = {
        provision.provision_id
        for source in result.grounded_sources
        for provision in source.provisions
    } | {hit.provision.provision_id for hit in result.source_hits}
    assert {
        "provision.courts-of-justice-act-17",
        "provision.courts-of-justice-act-133",
        "provision.rules-3.02",
        "provision.rules-62.01",
    } <= provision_ids
