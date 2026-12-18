from pathlib import Path

import pytest

from ontario_civil_procedure import (
    Registry,
    RegistryQueryError,
    get_authority,
)


def test_get_authority_bounds_large_sources_and_accepts_exact_selection(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        bounded = get_authority(registry, "authority.rules-of-civil-procedure")
        selected = get_authority(
            registry,
            "authority.rules-of-civil-procedure",
            provision_ids=("provision.rules-48.04",),
        )
        with pytest.raises(RegistryQueryError):
            get_authority(
                registry,
                "authority.rules-of-civil-procedure",
                limit=21,
            )

    assert len(bounded.provisions) == 20
    assert bounded.total_provisions > len(bounded.provisions)
    assert bounded.truncated is True
    assert [item.provision_id for item in selected.provisions] == [
        "provision.rules-48.04"
    ]
    assert selected.total_provisions == bounded.total_provisions
    assert selected.truncated is True
    assert {
        proposition.proposition_id for proposition in selected.propositions.exception
    } >= {
        "proposition.other-listed-obligations-survive-setting-down",
        "proposition.specified-post-set-down-motions-do-not-require-leave",
    }


def test_practice_direction_excerpt_separates_source_locator_from_editorial_meaning(
    ontario_registry: Path,
) -> None:
    provision_id = "provision.scj-central-east-pd-11-to-14"
    with Registry.open(ontario_registry) as registry:
        result = get_authority(
            registry,
            "authority.scj-central-east-consolidated-practice-direction",
            provision_ids=(provision_id,),
        )

    assert [item.provision_id for item in result.provisions] == [provision_id]
    provision = result.provisions[0]
    assert provision.text is None
    assert provision.text_sha256 is None
    assert provision.official_locator is not None
    assert {
        proposition.proposition_id
        for proposition in (
            result.propositions.governing + result.propositions.limiting
        )
    } >= {
        "proposition.central-east-civil-filing-is-electronic-unless-infeasible",
        "proposition.central-east-noncompliant-document-is-not-filed-or-uploaded",
        "proposition.central-east-over-twenty-five-pages-needs-focused-compendium",
    }
