from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import Registry, explore_issue, search_palace


def test_arbitration_search_separates_stay_relief_from_award_review(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        stay_search = search_palace(
            registry,
            "The other contracting party sued despite our domestic arbitration "
            "clause, but disputed inventory needs protection in the meantime.",
            limit=5,
        )
        award_search = search_palace(
            registry,
            "Can a Canadian arbitral award be challenged or turned into an "
            "enforceable court judgment?",
            limit=5,
        )
        stay = explore_issue(
            registry,
            "issue.arbitration-stay-and-interim-court-relief",
        )
        award = explore_issue(
            registry,
            "issue.arbitration-award-review-and-enforcement",
        )

    assert stay_search.hits[0].issue_id == (
        "issue.arbitration-stay-and-interim-court-relief"
    )
    assert award_search.hits[0].issue_id == (
        "issue.arbitration-award-review-and-enforcement"
    )
    stay_ids = {provision.provision_id for provision in stay.provisions}
    award_ids = {provision.provision_id for provision in award.provisions}
    assert stay_ids == {
        "provision.arbitration-act-1991-2",
        "provision.arbitration-act-1991-6",
        "provision.arbitration-act-1991-7",
        "provision.arbitration-act-1991-8",
    }
    assert award_ids == {
        "provision.arbitration-act-1991-2",
        "provision.arbitration-act-1991-45",
        "provision.arbitration-act-1991-46",
        "provision.arbitration-act-1991-47",
        "provision.arbitration-act-1991-48",
        "provision.arbitration-act-1991-49",
        "provision.arbitration-act-1991-50",
    }


def test_international_arbitration_query_exposes_the_application_boundary(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = search_palace(
            registry,
            "Does Ontario's Arbitration Act apply to an international commercial "
            "arbitration?",
            limit=5,
        )

    assert "provision.arbitration-act-1991-2" in {
        provision.provision_id
        for source in result.grounded_sources
        for provision in source.provisions
    }
