from hashlib import sha256
from pathlib import Path

import pytest
import yaml

from checks.test_registry import _release_with_rule_catalog
from ontario_civil_procedure import (
    RecordNotFound,
    Registry,
    RegistryQueryError,
    build_release,
    confirm_rule,
    get_authority,
    search_palace,
)


@pytest.mark.parametrize("kind", ("statute", "regulation"))
def test_confirmation_keeps_non_rules_passages_out_of_catalogue_results(
    tmp_path: Path,
    kind: str,
) -> None:
    source = _release_with_rule_catalog(tmp_path)
    handbook_path = source / "authorities" / "filing-league-handbook.yaml"
    handbook = yaml.safe_load(handbook_path.read_text())
    handbook["rule_query_prefixes"] = ["Fictional Handbook"]
    handbook_path.write_text(yaml.safe_dump(handbook, sort_keys=False))

    authority_id = f"authority.fictional-{kind}"
    root_id = f"provision.fictional-{kind}-9"
    title = f"Fictional {kind.title()}"
    url = f"https://example.invalid/{kind}"
    common = {
        "authority_id": authority_id,
        "official_source": url,
        "as_of_date": "2026-01-01",
        "verified_on": "2026-01-02",
        "verification_status": "verified",
    }
    child_text = "(a) Counterfeit violet permissions belong only to this source."
    root_text = "9 Fictional permissions.\n" + child_text
    authority = {
        **common,
        "authority_kind": kind,
        "title": title,
        "citation": title + ", 2026",
        "official_url": url,
        "provisions": [
            {
                **common,
                "provision_id": root_id,
                "pinpoint": "section 9",
                "text": root_text,
                "text_sha256": sha256(root_text.encode()).hexdigest(),
                "official_locator": url + "#section-9",
            },
            {
                **common,
                "provision_id": root_id + ".clause-a",
                "parent_provision_id": root_id,
                "pinpoint": "section 9 (a)",
                "text": child_text,
                "text_sha256": sha256(child_text.encode()).hexdigest(),
                "official_locator": url + "#section-9",
            },
        ],
    }
    (source / "authorities" / f"fictional-{kind}.yaml").write_text(
        yaml.safe_dump(authority, sort_keys=False)
    )
    release = build_release(source, tmp_path / "release")
    with Registry.open(release.directory) as registry:
        with pytest.raises(RecordNotFound):
            confirm_rule(registry, "counterfeit permissions")
        for query in (
            title + " section 9",
            title + " s. 9",
            "Fictional Missing Statute subsection 1.01",
        ):
            with pytest.raises(RegistryQueryError, match="get_authority"):
                confirm_rule(registry, query)

        natural = confirm_rule(registry, "late roster correction")
        assert natural.authority.authority_id == "authority.filing-league-handbook"
        exact = confirm_rule(registry, "1.01")
        qualified = confirm_rule(registry, "Fictional Handbook Rule 1.02")
        child = confirm_rule(registry, "Fictional Handbook Rule 1.01 (2) (a)")
        assert exact.provision is not None
        assert exact.provision.pinpoint == "rule 1.01"
        assert exact.provision.text is not None
        assert exact.provision.text.endswith("(3) A later fictional correction remains current.")
        assert qualified.provision is not None
        assert qualified.provision.pinpoint == "rule 1.02"
        assert child.provision is not None
        assert child.provision.pinpoint == "rule 1.01 (2) (a)"

        discovery = search_palace(registry, title)
        assert discovery.authority_hits[0].authority.authority_id == authority_id
        retrieved = get_authority(registry, authority_id, provision_ids=(root_id,))
        assert retrieved.provisions[0].text == root_text


def test_qualified_rule_lookup_binds_title_citation_and_declared_prefix(
    tmp_path: Path,
) -> None:
    source = _release_with_rule_catalog(tmp_path)
    first_path = source / "authorities" / "filing-league-handbook.yaml"
    first = yaml.safe_load(first_path.read_text())
    first["rule_query_prefixes"] = ["Red Handbook"]
    first_path.write_text(yaml.safe_dump(first, sort_keys=False))
    second_id = "authority.archery-league-handbook"
    second = {
        **first,
        "authority_id": second_id,
        "provision_id_prefix": "provision.archery-league",
        "title": "Fictional Archery League Handbook",
        "citation": "F.L. 17/26",
        "rule_query_prefixes": [],
        "provisions": [],
    }
    (source / "authorities" / "archery-league-handbook.yaml").write_text(
        yaml.safe_dump(second, sort_keys=False)
    )
    group = yaml.safe_load((source / "rule_groups" / "rule-1.yaml").read_text())
    group["rule_group_id"] = "rule-group.archery-league-1"
    group["authority_id"] = second_id
    group["provisions"] = group["provisions"][:1]
    (source / "rule_groups" / "archery-rule-1.yaml").write_text(
        yaml.safe_dump(group, sort_keys=False)
    )
    release = build_release(source, tmp_path / "release")
    with Registry.open(release.directory) as registry:
        for prefix in (
            "Fictional Archery League Handbook",
            "Archery League",
            "F.L. 17/26",
        ):
            for label in ("", "Rule ", "r. "):
                result = confirm_rule(registry, f"{prefix} {label}1.01")
                assert result.authority.authority_id == second_id
                assert result.provision is not None
                assert result.provision.pinpoint == "rule 1.01"
                assert result.provision.text == group["provisions"][0]["text"]
            # The other handbook's rule 1.02 is never confirmed for this prefix.
            missing = confirm_rule(registry, f"{prefix} 1.02")
            assert missing.provision is None
            assert missing.unresolved_reference == f"{prefix} 1.02"
            assert missing.authority.authority_id == second_id
            assert missing.rule_navigation is not None
            assert [
                choice.provision_id for choice in missing.rule_navigation.choices
            ] == ["provision.archery-league-1.01"]
            nested = confirm_rule(registry, f"{prefix} 1.01 (2) (a)")
            assert nested.authority.authority_id == second_id
            assert nested.provision is not None
            assert nested.provision.pinpoint == "rule 1.01 (2) (a)"
            named = confirm_rule(registry, f"{prefix} 1.01 (2), paragraph 1")
            assert named.provision is not None
            assert named.provision.pinpoint == "rule 1.01 (2), paragraph 1"

        for query in ("League Handbook 1.01", "League Handbook Rule 1.01"):
            with pytest.raises(RegistryQueryError, match="ambiguous"):
                confirm_rule(registry, query)
        for query in ("Red Handbook Rule 1.01", "Red Handbook 1.01"):
            declared = confirm_rule(registry, query)
            assert declared.authority.authority_id == first["authority_id"]
        ordinary = confirm_rule(registry, "violet ribbon correction")
        assert ordinary.authority.authority_id == first["authority_id"]
        assert ordinary.provision is not None
        assert ordinary.provision.pinpoint == "rule 1.02"


@pytest.mark.parametrize(
    ("pinpoint", "query", "found"),
    (
        ("rule 1.01 (2)", "rule 1.01 (2)", False),
        ("rule 1.01 (9)", "rule 1.01 (9)", True),
        (
            "rule 1.01 (2), paragraph 1",
            "rule 1.01 (2), paragraph 1",
            False,
        ),
        ("rule 1.01 (3), paragraph 1", "rule 1.01, paragraph 1", False),
        ("rule 1.01 (3), paragraph 7", "rule 1.01, paragraph 7", True),
    ),
)
def test_exact_rule_lookup_keeps_authored_addresses_across_parent_trees(
    tmp_path: Path,
    pinpoint: str,
    query: str,
    found: bool,
) -> None:
    source = _release_with_rule_catalog(tmp_path)
    authority_path = source / "authorities" / "filing-league-handbook.yaml"
    authority = yaml.safe_load(authority_path.read_text())
    parent = authority["provisions"][0]
    passage_id = parent["provision_id"] + ".subrule-9"
    text = "A fictional authored passage with its own Rule address."
    authority["provisions"].append(
        {
            **parent,
            "provision_id": passage_id,
            "parent_provision_id": parent["provision_id"],
            "pinpoint": pinpoint,
            "text": text,
            "text_sha256": sha256(text.encode()).hexdigest(),
        }
    )
    authority_path.write_text(yaml.safe_dump(authority, sort_keys=False))
    release = build_release(source, tmp_path / "release")

    with Registry.open(release.directory) as registry:
        if found:
            result = confirm_rule(registry, query)
            assert result.provision == registry.provision(passage_id)
            assert result.provision is not None
            assert result.provision.text == text
            assert result.authority.authority_id == authority["authority_id"]
        else:
            with pytest.raises(RecordNotFound) as caught:
                confirm_rule(registry, query)
            assert caught.value.record_kind == "provision"
