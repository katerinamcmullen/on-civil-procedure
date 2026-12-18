from __future__ import annotations

from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    get_authority,
    search_palace,
)

AUTHORITY_ID = "authority.ontario-civil-form-76a"
FORM_ID = "form.notice-whether-action-under-rule-76-76a"


def test_form_76a_body_and_choices_are_directly_retrievable(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = get_authority(registry, AUTHORITY_ID)

    provisions = {item.provision_id: item for item in result.provisions}
    body = provisions["provision.ontario-civil-form-76a.body"]
    assert body.text is not None
    assert "The plaintiff states that this action" in body.text
    assert "continuing under Rule 76" in body.text
    assert "continuing as an ordinary procedure" in body.text
    assert {
        item.parent_provision_id
        for item in result.provisions
        if item.provision_id != body.provision_id
    } == {body.provision_id}


def test_form_76a_search_reaches_exact_text_and_the_relevant_issues(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = search_palace(
            registry,
            "Form 76A continuing as an ordinary procedure",
            limit=5,
        )
        issue_result = search_palace(
            registry,
            "simplified procedure exit ordinary continuation notice",
            limit=5,
        )
        option = registry.provision(
            "provision.ontario-civil-form-76a.option-ordinary-procedure"
        )

    returned = {
        item.provision.provision_id: item.provision for item in result.source_hits
    } | {
        provision.provision_id: provision
        for source in result.grounded_sources
        for provision in source.provisions
    }
    assert "provision.ontario-civil-form-76a.body" in returned
    # The option wording may arrive inside the returned body instead of separately.
    assert option.text is not None
    assert any(option.text in (item.text or "") for item in returned.values())
    forms_by_issue = {
        item.issue_id: {form.form_id for form in item.forms}
        for item in issue_result.hits
    }
    assert FORM_ID in forms_by_issue[
        "issue.simplified-procedure-exit-to-ordinary-procedure"
    ]


def test_form_76a_grounds_its_reviewed_content_with_the_form_record(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = explore_issue(
            registry,
            "issue.simplified-procedure-exit-to-ordinary-procedure",
        )

    assert FORM_ID in {form.form_id for form in result.forms}
    assert "provision.ontario-civil-form-76a.body" in {
        provision.provision_id for provision in result.provisions
    }
