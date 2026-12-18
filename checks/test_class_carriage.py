from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    get_authority,
    search_palace,
)

AUTHORITY_ID = "authority.scj-consolidated-civil-provincial-practice-direction"
ISSUE_ID = "issue.class-proceeding-carriage-motion-and-model-order"


def test_carriage_direction_exposes_the_model_order_catalogue_link(
    ontario_registry: Path,
) -> None:
    selected = {
        "provision.scj-civil-pd-77",
        "provision.scj-civil-pd-78",
        "provision.scj-civil-pd-78-carriage-model-order",
    }

    with Registry.open(ontario_registry) as registry:
        result = get_authority(registry, AUTHORITY_ID, provision_ids=selected)

    provisions = {item.provision_id: item for item in result.provisions}
    paragraph_78 = provisions["provision.scj-civil-pd-78"].text
    assert set(provisions) == selected
    assert paragraph_78 is not None
    assert "blacklined to the model order" in paragraph_78
    assert str(
        provisions[
            "provision.scj-civil-pd-78-carriage-model-order"
        ].official_locator
    ).endswith("/carriage-EN.docx")


def test_overlapping_class_actions_find_the_carriage_route(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = search_palace(
            registry,
            "Two proposed class actions cover the same customers and loss. How "
            "does the court choose which one moves forward, and is there a draft "
            "order template?",
            limit=5,
        )
        room = explore_issue(registry, ISSUE_ID)

    assert ISSUE_ID in {hit.issue_id for hit in result.hits[:3]}
    assert {provision.provision_id for provision in room.provisions} == {
        "provision.class-proceedings-act-1992-13.1",
        "provision.scj-civil-pd-77",
        "provision.scj-civil-pd-78",
        "provision.scj-civil-pd-78-carriage-model-order",
    }
    assert "issue.class-proceeding-defined-terms-and-title" not in {
        issue.issue_id for issue in room.adjacent_issues
    }
