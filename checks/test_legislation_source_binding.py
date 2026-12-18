from __future__ import annotations

from pathlib import Path

import pytest

from ontario_civil_procedure import Registry, get_authority

LEGISLATION_ROOTS = (
    (
        "authority.arbitration-act-1991",
        "provision.arbitration-act-1991-1",
    ),
    (
        "authority.class-proceedings-act-1992",
        "provision.class-proceedings-act-1992-1",
    ),
    (
        "authority.courts-of-justice-act",
        "provision.courts-of-justice-act-1",
    ),
    ("authority.evidence-act", "provision.evidence-act-1"),
    ("authority.execution-act", "provision.execution-act-1"),
    (
        "authority.limitations-act-2002",
        "provision.limitations-act-2002-1",
    ),
    (
        "authority.oreg-258-98-small-claims-court-rules",
        "provision.oreg-258-98-1.01",
    ),
    (
        "authority.oreg-626-00-small-claims-court-jurisdiction",
        "provision.oreg-626-00-1",
    ),
    (
        "authority.oreg-657-05-exemptions",
        "provision.oreg-657-05-1",
    ),
    (
        "authority.personal-property-security-act",
        "provision.personal-property-security-act-1",
    ),
)


def test_reviewed_legislation_is_retrievable_through_the_public_interface(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        results = tuple(
            get_authority(
                registry,
                authority_id,
                provision_ids=(root_id,),
            )
            for authority_id, root_id in LEGISLATION_ROOTS
        )

    for (authority_id, root_id), result in zip(
        LEGISLATION_ROOTS,
        results,
        strict=True,
    ):
        assert result.authority.authority_id == authority_id
        assert result.authority.verification_status.value == "verified"
        assert result.authority.currency_date is not None
        assert [item.provision_id for item in result.provisions] == [root_id]
        assert result.provisions[0].text


@pytest.mark.parametrize(
    ("authority_slug", "section", "required_text"),
    (
        (
            "absentees-act",
            "1",
            "whose whereabouts is unknown",
        ),
        (
            "age-of-majority-and-accountability-act",
            "3",
            "In the absence of a definition or of an indication of a contrary intention",
        ),
        (
            "commissioners-for-taking-affidavits-act",
            "9",
            "if the regulations made under this Act so provide",
        ),
        (
            "oreg-386-12-commissioners-by-virtue-of-office",
            "1",
            "but only in connection with work done as part of the clerkship or program",
        ),
        (
            "oreg-431-20-administering-oath-or-declaration-remotely",
            "1",
            "see, hear and communicate with one another in real time throughout the entire transaction",
        ),
    ),
)
def test_supporting_legislation_retrieves_conditions_with_the_source(
    ontario_registry: Path,
    authority_slug: str,
    section: str,
    required_text: str,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = get_authority(
            registry,
            f"authority.{authority_slug}",
            provision_ids=(f"provision.{authority_slug}-{section}",),
        )

    assert result.provisions[0].text is not None
    assert required_text in result.provisions[0].text
    assert str(result.provisions[0].official_source).startswith(
        str(result.authority.official_url)
    )
    assert result.authority.currency_date is not None
    assert result.authority.last_amendment
