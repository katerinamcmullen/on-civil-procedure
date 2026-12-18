import hashlib
from pathlib import Path

import pytest
import yaml

from ontario_civil_procedure import (
    RecordNotFound,
    Registry,
    RegistryQueryError,
    build_release,
    confirm_rule,
    get_authority,
)


def _synthetic_provision(
    authority_id: str,
    number: str,
    *,
    parent_provision_id: str | None = None,
    heading: str | None = None,
) -> dict[str, object]:
    provision_id = f"provision.synthetic-rules-{number}"
    text = f"Synthetic rule text for {number}."
    value: dict[str, object] = {
        "provision_id": provision_id,
        "authority_id": authority_id,
        "pinpoint": f"rule {number}",
        "text": text,
        "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "official_locator": f"https://example.test/rules#{number}",
        "as_of_date": "2026-01-01",
        "verified_on": "2026-01-01",
        "verification_status": "verified",
        "official_source": "https://example.test/rules",
    }
    if parent_provision_id is not None:
        value["provision_id"] = f"{provision_id}-subrule-1"
        value["parent_provision_id"] = parent_provision_id
        value["pinpoint"] = f"subrule {number} (1)"
    if heading is not None:
        value["heading"] = heading
    return value


def _build_synthetic_rules_registry(
    tmp_path_factory: pytest.TempPathFactory,
) -> Path:
    authority_id = "authority.synthetic-rules"
    source = tmp_path_factory.mktemp("synthetic-rules") / "source"
    (source / "authorities").mkdir(parents=True)
    (source / "release.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "1",
                "release_id": "release.synthetic-rules",
                "title": "Synthetic Rules",
                "description": "Synthetic numbered Rules for navigation checks.",
                "jurisdiction": "Synthetic Ontario",
                "content_kind": "synthetic",
                "created_on": "2026-01-01",
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    numbers = [
        "11.1.01",
        "11.1.02",
        "11.10.01",
        "19.01",
        "19.04",
        "190.01",
        "900.01",
    ]
    numbers.extend(f"21.{index:02d}" for index in range(1, 26))
    provisions = [
        _synthetic_provision(
            authority_id,
            number,
            heading=f"Synthetic heading {number}",
        )
        for number in numbers
    ]
    provisions.append(
        _synthetic_provision(
            authority_id,
            "11.1.01",
            parent_provision_id="provision.synthetic-rules-11.1.01",
        )
    )
    authority_value = {
        "authority_id": authority_id,
        "provision_id_prefix": "provision.synthetic-rules",
        "rule_query_prefixes": ["Synthetic Rules"],
        "authority_kind": "rules",
        "title": "Synthetic Rules",
        "citation": "Synthetic Rules, Test Edition",
        "official_url": "https://example.test/rules",
        "as_of_date": "2026-01-01",
        "verified_on": "2026-01-01",
        "verification_status": "verified",
        "official_source": "https://example.test/rules",
        "provisions": provisions,
    }
    (source / "authorities" / "synthetic-rules.yaml").write_text(
        yaml.safe_dump(authority_value, sort_keys=False),
        encoding="utf-8",
    )
    ambiguous = _synthetic_provision(
        "authority.synthetic-alt-rules",
        "900.01",
        heading="Alternate synthetic heading 900.01",
    )
    ambiguous["provision_id"] = "provision.synthetic-alt-rules-900.01"
    authority_value["authority_id"] = "authority.synthetic-alt-rules"
    authority_value["provision_id_prefix"] = "provision.synthetic-alt-rules"
    authority_value.pop("rule_query_prefixes")
    authority_value["title"] = "Alternate Synthetic Rules"
    authority_value["citation"] = "Alternate Synthetic Rules, Test Edition"
    authority_value["provisions"] = [ambiguous]
    (source / "authorities" / "synthetic-alt-rules.yaml").write_text(
        yaml.safe_dump(authority_value, sort_keys=False),
        encoding="utf-8",
    )
    return build_release(source, source.parent / "release").directory


@pytest.fixture(scope="module")
def synthetic_rules_registry(
    tmp_path_factory: pytest.TempPathFactory,
) -> Path:
    return _build_synthetic_rules_registry(tmp_path_factory)


@pytest.mark.parametrize("query", ["11.1.01", "Rule 11.1.01", "r. 11.1.01"])
def test_authority_query_resolves_exact_rule_before_lexical_search(
    synthetic_rules_registry: Path, query: str,
) -> None:
    with Registry.open(synthetic_rules_registry) as registry:
        result = get_authority(registry, "Synthetic Rules", query=query)
        expected = registry.provision("provision.synthetic-rules-11.1.01")

    assert result.provisions == (expected,)
    assert result.matched_provision_ids == (expected.provision_id,)
    assert result.truncated is False


def test_exact_subdivision_query_retains_parent_context_and_reports_its_limit(
    synthetic_rules_registry: Path,
) -> None:
    with Registry.open(synthetic_rules_registry) as registry:
        parent = registry.provision("provision.synthetic-rules-11.1.01")
        child = registry.provision("provision.synthetic-rules-11.1.01-subrule-1")
        result = get_authority(registry, "Synthetic Rules", query="11.1.01 (1)")
        limited = get_authority(
            registry, "Synthetic Rules", query="11.1.01 (1)", limit=1,
        )

    assert result.provisions == (child, parent)
    assert result.matched_provision_ids == (child.provision_id,)
    assert result.truncated is False
    assert limited.provisions == (child,)
    assert limited.truncated is True


def test_missing_rule_offers_scoped_choices_without_confirming_a_neighbour(
    synthetic_rules_registry: Path,
) -> None:
    with Registry.open(synthetic_rules_registry) as registry:
        result = confirm_rule(registry, "Synthetic Rules Rule 11.1.99")
    assert result.provision is None
    assert result.unresolved_reference == "Synthetic Rules Rule 11.1.99"
    assert result.rule_navigation is not None
    assert [item.pinpoint for item in result.rule_navigation.choices] == [
        "rule 11.1.01", "rule 11.1.02",
    ]


def test_authority_title_and_partial_selection_keep_valid_source_text(
    synthetic_rules_registry: Path,
) -> None:
    valid = "provision.synthetic-rules-11.1.01"
    missing = "provision.synthetic-rules-11.1.99"
    other_authority = "provision.synthetic-alt-rules-900.01"
    with Registry.open(synthetic_rules_registry) as registry:
        result = get_authority(
            registry, "Synthetic Rules",
            provision_ids=(valid, missing, other_authority),
        )
        absent = get_authority(registry, "Synthetic Rules", provision_ids=(missing,))
        with pytest.raises(RegistryQueryError, match="Ambiguous authority"):
            get_authority(registry, "Rules")
    assert [item.provision_id for item in result.provisions] == [valid]
    assert result.provisions[0].text == "Synthetic rule text for 11.1.01."
    assert result.missing_provision_ids == (missing, other_authority)
    assert absent.provisions == ()
    assert absent.missing_provision_ids == (missing,)


def test_rule_confirmation_resolves_exact_query_and_revoked_records(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        exact = confirm_rule(registry, "r. 30.04")
        queried = confirm_rule(registry, "authentication certificate appointment")
        group = confirm_rule(registry, "Rule 30")
        revoked = confirm_rule(registry, "Rule 69")
        by_title = get_authority(
            registry, "Rules of Civil Procedure",
            provision_ids=("provision.rules-30.04",),
        )

        assert exact.provision is not None
        assert exact.provision.provision_id == "provision.rules-30.04"
        assert by_title.provisions == (exact.provision,)
        assert exact.provision.text is not None
        assert exact.authority.currency_date is not None
        assert exact.authority.currency_date.isoformat() == "2026-09-01"
        assert exact.authority.last_amendment == "O. Reg. 275/26"
        assert {
            proposition.proposition_id for proposition in exact.propositions.governing
        } >= {
            "proposition.request-to-inspect-reaches-listed-and-referred-documents",
            "proposition.served-party-must-offer-inspection-date-forthwith",
        }
        assert "issue.document-inspection-after-disclosure" in exact.issue_ids
        assert exact.confirms_application is False

        assert queried.provision is not None
        assert queried.provision.provision_id == "provision.rules-74.14.1"
        assert {
            proposition.proposition_id for proposition in queried.propositions.governing
        } == {
            "proposition.estate-certificate-authentication-varies-between-"
            "canadian-and-foreign-use"
        }
        assert queried.issue_ids == ("issue.estate-certificate-authentication",)

        assert group.provision is None
        assert group.rule_group is not None
        assert group.rule_group.number == "30"
        assert group.rule_group.title == "DISCOVERY OF DOCUMENTS"
        assert group.rule_group.status.value == "in_force"
        assert [item.provision_id for item in group.rule_group.provisions][:2] == [
            "provision.rules-30.01",
            "provision.rules-30.02",
        ]

        assert revoked.provision is None
        assert revoked.rule_group is not None
        assert revoked.rule_group.status.value == "revoked"
        with pytest.raises(RecordNotFound):
            confirm_rule(registry, "Rule 999")


def test_whole_rule_confirmation_keeps_reviewed_subrule_grounding(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        document_affidavit = confirm_rule(registry, "30.03")
        deemed_undertaking = confirm_rule(registry, "30.1.01")
        setting_down = confirm_rule(registry, "48.04")

    assert {
        proposition.proposition_id
        for proposition in document_affidavit.propositions.governing
    } >= {
        "proposition.affidavit-of-documents-discloses-relevant-documents",
        "proposition.represented-party-affidavit-needs-lawyer-certificate",
    }
    assert {
        proposition.proposition_id
        for proposition in document_affidavit.propositions.limiting
    } >= {"proposition.affidavit-of-documents-is-served-not-ordinarily-filed"}
    assert {
        proposition.proposition_id
        for proposition in deemed_undertaking.propositions.governing
    } >= {"proposition.deemed-undertaking-restricts-discovery-use"}
    assert {
        proposition.proposition_id
        for proposition in deemed_undertaking.propositions.limiting
    } >= {"proposition.deemed-undertaking-has-bounded-application"}
    assert {
        proposition.proposition_id
        for proposition in deemed_undertaking.propositions.exception
    } >= {
        "proposition.deemed-undertaking-enumerated-exceptions",
        "proposition.court-may-lift-deemed-undertaking",
    }
    assert {
        proposition.proposition_id for proposition in setting_down.propositions.limiting
    } >= {"proposition.party-setting-down-needs-leave-for-further-motion-or-discovery"}
    assert {
        proposition.proposition_id
        for proposition in setting_down.propositions.exception
    } >= {
        "proposition.other-listed-obligations-survive-setting-down",
        "proposition.specified-post-set-down-motions-do-not-require-leave",
    }


def test_rule_confirmation_exposes_bounded_direct_subdivisions(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        confirmation = confirm_rule(registry, "60.07")

    subdivision_ids = {item.provision_id for item in confirmation.subdivisions}
    assert {
        "provision.rules-60.07.subrule-1",
        "provision.rules-60.07.subrule-6",
        "provision.rules-60.07.subrule-8",
    } <= subdivision_ids
    assert all(
        item.parent_provision_id == "provision.rules-60.07"
        for item in confirmation.subdivisions
    )
    assert len(confirmation.subdivisions) == 20
    assert confirmation.subdivisions_truncated is True


def test_rule_confirmation_discovers_nearby_headings_and_retrieves_exact_text(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        confirmation = confirm_rule(registry, "30.04 (1)")
        headings = confirmation.nearby_rules
        assert {item.pinpoint for item in headings} >= {
            "rule 30.03",
            "rule 30.05",
        }
        selected = next(item for item in headings if item.pinpoint == "rule 30.05")
        retrieved = get_authority(
            registry,
            confirmation.authority.authority_id,
            provision_ids=(selected.provision_id,),
        )
        assert retrieved.provisions[0].pinpoint == selected.pinpoint
        assert retrieved.provisions[0].catalog is not None
        assert retrieved.provisions[0].catalog.title == selected.title
        assert retrieved.provisions[0].official_locator == selected.official_locator
        assert retrieved.provisions[0].text
        assert len(headings) == 6
        assert confirmation.nearby_rules_truncated
        assert all(item.provision_id != "provision.rules-30.04" for item in headings)

        short_group = confirm_rule(registry, "22.02")
        assert [item.pinpoint for item in short_group.nearby_rules] == [
            "rule 22.01",
            "rule 22.03",
            "rule 22.04",
            "rule 22.05",
        ]
        assert not short_group.nearby_rules_truncated
        whole_group = confirm_rule(registry, "22")
        assert not whole_group.nearby_rules
        assert not whole_group.nearby_rules_truncated


def test_authority_qualified_rule_prefix_navigation_is_bounded_and_exact(
    synthetic_rules_registry: Path,
) -> None:
    with Registry.open(synthetic_rules_registry) as registry:
        fractional = confirm_rule(registry, "Synthetic Rules Rule 11.1")
        collision = confirm_rule(registry, "Synthetic Rules Rule 19")
        capped = confirm_rule(registry, "Synthetic Rules Rule 21")
        exact_leaf = confirm_rule(registry, "Synthetic Rules Rule 19.01")

        assert fractional.rule_navigation is not None
        assert [item.pinpoint for item in fractional.rule_navigation.choices] == [
            "rule 11.1.01",
            "rule 11.1.02",
        ]
        assert all("11.10" not in item.pinpoint for item in fractional.rule_navigation.choices)
        assert all(item.heading for item in fractional.rule_navigation.choices)
        assert all(item.official_locator for item in fractional.rule_navigation.choices)

        assert collision.rule_navigation is not None
        assert [item.pinpoint for item in collision.rule_navigation.choices] == [
            "rule 19.01",
            "rule 19.04",
        ]
        assert all("190." not in item.pinpoint for item in collision.rule_navigation.choices)

        assert capped.rule_navigation is not None
        assert len(capped.rule_navigation.choices) == 20
        assert capped.rule_navigation.truncated

        assert exact_leaf.rule_navigation is None
        assert exact_leaf.provision is not None
        assert exact_leaf.provision.pinpoint == "rule 19.01"

        with pytest.raises(RecordNotFound):
            confirm_rule(registry, "Synthetic Rules Rule 999")
        with pytest.raises(RecordNotFound):
            confirm_rule(registry, "Synthetic Rules Rule 11.1 (1)")
        with pytest.raises(RecordNotFound):
            confirm_rule(registry, "Rule 11.1")
        with pytest.raises(RegistryQueryError):
            confirm_rule(registry, "Synthetic Rules section 19")
        with pytest.raises(RegistryQueryError):
            confirm_rule(registry, "Rule 900.01")
