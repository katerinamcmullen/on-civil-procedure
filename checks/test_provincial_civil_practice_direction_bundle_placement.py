from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue_journey,
    get_authority,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    analyze_ontario_civil_procedure,
)
from ontario_civil_procedure.model import PalaceRelation

AUTHORITY_ID = "authority.scj-consolidated-civil-provincial-practice-direction"
PRIOR_ID = "issue.provincial-filing-prior-order-completeness"
BUNDLE_ID = "issue.provincial-case-center-bundle-placement"
BUNDLE_PROVISIONS = {
    "provision.scj-civil-pd-scope",
    "provision.scj-civil-pd-22",
    "provision.scj-civil-pd-28-bundle-placement",
    "provision.scj-civil-pd-28-compendium-and-exhibits",
}


def test_prior_order_filing_completeness_is_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=PRIOR_ID,
                query="prior order filing completeness",
                max_adjacent_rooms=10,
            ),
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.scj-civil-pd-scope",
        "provision.scj-civil-pd-4",
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.governing
    } == {
        "proposition.filed-request-includes-prior-relevant-orders-and-endorsements",
        (
            "proposition.provincial-civil-practice-direction-scope-excludes-"
            "divisional-and-small-claims"
        ),
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.exception
    } == {"proposition.toronto-filing-and-case-center-use-regional-practice-direction"}
    assert not packet.forms and not packet.deadline_results


def test_non_form_bundle_branches_share_one_grounded_room(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=BUNDLE_ID,
                query="provincial Case Center bundle placement",
                max_adjacent_rooms=10,
            ),
        )

    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-4.05.3",
        *BUNDLE_PROVISIONS,
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.governing
    } == {
        (
            "proposition.case-center-bundle-placement-separates-pleadings-"
            "orders-and-hearing-documents"
        ),
        (
            "proposition.case-center-compendium-limits-content-to-relied-on-"
            "excerpts-with-required-hyperlinks"
        ),
        "proposition.compendium-excerpts-carry-case-and-record-locators",
        "proposition.previous-relevant-orders-travel-in-case-center-orders-bundle",
        "proposition.proposed-exhibits-upload-separately-for-electronic-stamps",
        (
            "proposition.provincial-civil-practice-direction-scope-excludes-"
            "divisional-and-small-claims"
        ),
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.exception
    } == {"proposition.toronto-filing-and-case-center-use-regional-practice-direction"}
    assert not packet.forms and not packet.deadline_results


def test_prior_order_journey_crosses_into_bundle_and_format_context(
    ontario_registry: Path,
) -> None:
    order = "issue.order-effect-and-endorsement"
    document_format = "issue.case-center-format-compendium-and-file-distinction"

    with Registry.open(ontario_registry) as registry:
        journey = explore_issue_journey(registry, PRIOR_ID, max_depth=1)
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids={"provision.scj-civil-pd-4", *BUNDLE_PROVISIONS},
        )

    assert {PRIOR_ID, BUNDLE_ID, order, document_format} <= {
        room.issue.issue_id for room in journey.rooms
    }
    assert {
        (PRIOR_ID, PalaceRelation.PREREQUISITE_FOR, BUNDLE_ID),
        (PRIOR_ID, PalaceRelation.AFFECTS, order),
        (BUNDLE_ID, PalaceRelation.AFFECTS, order),
        (BUNDLE_ID, PalaceRelation.AFFECTS, document_format),
    } <= {
        (edge.source_issue_id, edge.relation, edge.target_issue_id)
        for edge in journey.edges
    }
    assert {
        "provision.rules-4.05.3",
        "provision.rules-59.01",
        "provision.rules-59.02",
        "provision.scj-civil-pd-4",
        *BUNDLE_PROVISIONS,
    } <= {provision.provision_id for provision in journey.provisions}
    assert {
        AUTHORITY_ID,
        "authority.rules-of-civil-procedure",
    } <= {item.authority_id for item in journey.authorities}

    assert {provision.provision_id for provision in authority.provisions} == {
        "provision.scj-civil-pd-4",
        *BUNDLE_PROVISIONS,
    }
    assert authority.truncated
