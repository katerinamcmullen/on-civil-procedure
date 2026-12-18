from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    get_authority,
)

AUTHORITY_ID = "authority.scj-divisional-court-consolidated-practice-direction"
ROOM_PROVISION_IDS = {
    "issue.order-effect-and-endorsement": "provision.scj-divisional-pd-149",
    "issue.order-issuance-and-delivery": "provision.scj-divisional-pd-150",
    "issue.order-entry-and-appellate-records": "provision.scj-divisional-pd-151",
}


def test_existing_order_rooms_are_cross_grounded_for_divisional_court(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        rooms = {
            issue_id: explore_issue(registry, issue_id)
            for issue_id in ROOM_PROVISION_IDS
        }
        authority = get_authority(
            registry,
            AUTHORITY_ID,
            provision_ids=set(ROOM_PROVISION_IDS.values()),
        )

    for issue_id, provision_id in ROOM_PROVISION_IDS.items():
        room = rooms[issue_id]
        assert provision_id in {item.provision_id for item in room.provisions}
        assert AUTHORITY_ID in {item.authority_id for item in room.authorities}

    assert {item.provision_id for item in authority.provisions} == set(
        ROOM_PROVISION_IDS.values()
    )
    assert authority.total_provisions > len(ROOM_PROVISION_IDS)
    assert authority.truncated
