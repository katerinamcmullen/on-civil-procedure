from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_checks.payload_integrity import (
    _authority_result_bounds,
    _largest_grounded_provisions_by_authority,
    _provision_counts_by_authority,
    _record_ids,
    _release_records,
    payload_integrity_report,
)
from ontario_civil_procedure import Registry, get_authority
from ontario_civil_procedure._artifacts import canonical_bytes


def test_payload_measurement_rejects_an_explicit_empty_query_set(
    ontario_registry: Path,
) -> None:
    release = json.loads((ontario_registry / "release.json").read_text(encoding="utf-8"))

    with Registry.open(ontario_registry) as registry, pytest.raises(
        ValueError,
        match="payload measurement requires at least one search query",
    ):
        payload_integrity_report(registry, release, queries=())


def test_authority_bound_covers_direct_child_grounding(
    ontario_registry: Path,
) -> None:
    release = json.loads((ontario_registry / "release.json").read_text(encoding="utf-8"))
    records = _release_records(release)
    records_by_id = {str(record["record_id"]): record for record in records}
    authority_ids = _record_ids(records, "authority")
    selections, grounded_sizes = _largest_grounded_provisions_by_authority(records)
    provision_counts = _provision_counts_by_authority(records)

    with Registry.open(ontario_registry) as registry:
        parent_id = "provision.rules-1.03"
        parent_result = get_authority(
            registry,
            "authority.rules-of-civil-procedure",
            provision_ids=(parent_id,),
        )
        bounds = _authority_result_bounds(
            registry,
            authority_ids,
            grounded_sizes,
            provision_counts,
        )
        measured = {
            authority_id: len(
                canonical_bytes(
                    get_authority(
                        registry,
                        authority_id,
                        provision_ids=selections[authority_id],
                    ).model_dump(mode="json")
                )
            )
            for authority_id in authority_ids
        }

    returned_proposition_ids = {
        proposition.proposition_id
        for propositions in (
            parent_result.propositions.governing,
            parent_result.propositions.supporting,
            parent_result.propositions.limiting,
            parent_result.propositions.contrary,
            parent_result.propositions.exception,
            parent_result.propositions.context,
        )
        for proposition in propositions
    }
    assert "proposition.twenty-day-defence-period-computation" in (
        returned_proposition_ids
    )

    direct_child_ids = {
        str(record["record_id"])
        for record in records
        if record.get("record_kind") == "provision"
        and isinstance(record.get("payload"), dict)
        and record["payload"].get("parent_provision_id") == parent_id
    }
    anchored_ids = {parent_id, *direct_child_ids}
    grounded_propositions = tuple(
        record
        for record in records
        if record.get("record_kind") == "proposition"
        and isinstance(record.get("payload"), dict)
        and any(
            isinstance(reference, dict)
            and reference.get("provision_id") in anchored_ids
            for reference in record["payload"].get("authority_refs", ())
        )
    )
    rules_selection = selections["authority.rules-of-civil-procedure"]
    parent_index = rules_selection.index(parent_id)
    expected_parent_weight = len(canonical_bytes(records_by_id[parent_id])) + sum(
        len(canonical_bytes(record)) for record in grounded_propositions
    )
    assert grounded_sizes["authority.rules-of-civil-procedure"][parent_index] == (
        expected_parent_weight
    )
    assert all(measured[item] <= bounds[item] for item in authority_ids)
