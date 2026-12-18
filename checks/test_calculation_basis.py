from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from ontario_civil_procedure import (
    RecordNotFound,
    Registry,
    RegistryQueryError,
    build_release,
    get_calculation_basis,
)

FIXTURE = Path(__file__).parents[1] / "examples" / "non_legal_release"


def test_exact_basis_includes_grounded_calendar_and_digest(tmp_path: Path) -> None:
    release = build_release(FIXTURE, tmp_path / "release")
    with Registry.open(release.directory) as registry:
        ref = f"{registry.release_id}@{registry.release_digest}"
        basis = get_calculation_basis(registry, "deadline.score-card-window", ref)
        result = basis.model_dump(mode="json")
        digest = result.pop("basis_digest")
        expected = hashlib.sha256(json.dumps(
            result, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()).hexdigest()
        assert digest == f"sha256:{expected}"
        assert basis.formula.trigger_date_input == "round-end-date"
        assert basis.calendar.starts_on.isoformat() == "2026-01-01"
        assert basis.calendar.ends_on.isoformat() == "2026-12-31"
        assert basis.formula.effective_on is None
        assert basis.authorities[0].verification_status == "verified"
        assert basis.provisions
        assert all("text" not in item and "catalog" not in item for item in result["provisions"])
        assert all("text_sha256" in item and "official_locator" in item for item in result["provisions"])
        assert get_calculation_basis(
            registry, "deadline.score-card-window", ref
        ) == basis
        with pytest.raises(RegistryQueryError):
            get_calculation_basis(registry, "deadline.score-card-window", registry.release_id)
        with pytest.raises(RecordNotFound):
            get_calculation_basis(registry, "deadline.unknown", ref)


def test_basis_is_metadata_retrieval_not_a_facts_interface(tmp_path: Path) -> None:
    release = build_release(FIXTURE, tmp_path / "release")
    with Registry.open(release.directory) as registry, pytest.raises(TypeError):
        get_calculation_basis(  # type: ignore[call-arg]
            registry, "deadline.score-card-window",
            f"{registry.release_id}@{registry.release_digest}",
            facts={"round-end-date": "2026-01-01"},
        )
