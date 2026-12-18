from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from agent_checks.family_question_corpus import load_family_question_corpus
from ontario_civil_procedure import (
    Registry,
    build_profile,
    compile_release,
    confirm_rule,
    search_palace,
)
from ontario_civil_procedure.mcp_server import create_mcp_server
from ontario_civil_procedure.model import AuthorityAnchor

SOURCE = (
    Path(__file__).parents[1]
    / "data"
    / "ontario"
    / "ontario-family-procedure-v1"
)
PROFILE = (
    Path(__file__).parents[1]
    / "data"
    / "profiles"
    / "ontario-family-procedure-v1.yaml"
)


@pytest.fixture(scope="module")
def family_registry(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[Registry]:
    output = tmp_path_factory.mktemp("family-release") / "registry"
    artifacts = build_profile(PROFILE, output)
    with Registry.open(artifacts.directory) as registry:
        yield registry


def test_family_release_contains_complete_rules_and_form_catalogues() -> None:
    release = compile_release(SOURCE)
    authorities = {item.authority_id: item for item in release.authorities}
    rules = authorities["authority.family-law-rules"]
    form_content = authorities["authority.ontario-family-law-form-content"]

    assert release.manifest.release_id == "release.ontario-family-procedure-v1"
    assert rules.citation == "O. Reg. 114/99"
    assert rules.currency_date is not None
    assert len(rules.provisions) == 2600
    assert len(form_content.provisions) == 484
    assert len(release.forms) == 140
    assert all(form.content_refs for form in release.forms)
    assert all(
        form.official_download_url.host == "ontariocourtforms.on.ca"
        for form in release.forms
    )
    assert all(
        form.issue_ids[0].startswith("issue.family-rule-")
        for form in release.forms
    )
    divorce_order = next(
        form for form in release.forms if form.form_number == "A-25A"
    )
    assert divorce_order.rule_refs == (
        AuthorityAnchor(
            authority_id="authority.family-law-rules",
            pinpoint="Rule 25",
        ),
    )


def test_family_rules_resolve_whole_numbers_and_deep_subdivisions(
    family_registry: Registry,
) -> None:
    group = confirm_rule(family_registry, "Rule 10")
    answer = confirm_rule(family_registry, "rule 10 (1)")
    nested = confirm_rule(family_registry, "rule 4 (1) (c) (iv) (B) (1)")
    definition = confirm_rule(
        family_registry,
        'rule 2 (1), definition “payment order” (h) (ii)',
    )

    assert group.rule_group is not None
    assert group.rule_group.title == "ANSWERING A CASE"
    assert answer.provision is not None
    assert answer.provision.provision_id == "provision.family-rules-10.subrule-1"
    assert "within 30 days" in (answer.provision.text or "")
    assert nested.provision is not None
    assert nested.provision.pinpoint == "rule 4 (1) (c) (iv) (B) (1)"
    assert definition.provision is not None
    assert "blood test" in (definition.provision.text or "")


def test_family_search_keeps_rule_and_form_results_in_their_rule_rooms(
    family_registry: Registry,
) -> None:
    urgent = search_palace(
        family_registry,
        "How do I bring an urgent motion without notice in family court?",
        limit=5,
    )
    form = search_palace(
        family_registry,
        "Form 13.1 financial statement",
        limit=5,
    )

    assert urgent.hits[0].issue_id == "issue.family-rule-14"
    assert "Bringing a motion without notice" in (
        urgent.source_hits[0].provision.pinpoint
    )
    assert form.hits[0].issue_id == "issue.family-rule-13"
    assert form.hits[0].forms[0].form_number == "13.1"
    assert form.source_hits[0].provision.pinpoint.startswith("Form 13.1")


def test_family_registry_is_advertised_as_family_procedure(
    family_registry: Registry,
) -> None:
    server = create_mcp_server(family_registry)

    assert family_registry.jurisdiction == "Ontario, Canada"
    assert server.name == "ontario-family-procedure"
    assert server.title == "Ontario Family Procedure"
    assert server.description == "Reviewed Ontario family procedure search and navigation."


def test_family_questions_open_their_reviewed_records(
    family_registry: Registry,
) -> None:
    corpus = load_family_question_corpus(compile_release(SOURCE))

    for question in corpus.questions:
        ids_by_authority: dict[str, list[str]] = {}
        for provision_id in question.required_provision_ids:
            authority_id = family_registry.provision(provision_id).authority_id
            ids_by_authority.setdefault(authority_id, []).append(provision_id)
        opened = {
            item.provision_id
            for authority_id, provision_ids in ids_by_authority.items()
            for item in family_registry.authority_excerpt(
                authority_id,
                provision_ids=provision_ids,
            ).provisions
        }
        assert opened == set(question.required_provision_ids)
