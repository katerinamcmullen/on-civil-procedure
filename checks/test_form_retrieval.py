from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from ontario_civil_procedure import (
    Registry,
    explore_issue,
    explore_issue_journey,
    get_authority,
    search_palace,
)
from ontario_civil_procedure.model import Form


def _forms_by_number(forms: tuple[Form, ...]) -> dict[str, Form]:
    return {form.form_number: form for form in forms}


def _search_form_numbers(result) -> set[str]:
    return {form.form_number for hit in result.hits for form in hit.forms}


def test_common_forms_are_grounded_on_their_applicable_stages(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        claim = explore_issue(
            registry,
            "issue.statement-of-claim-and-notice-of-action-route",
        )
        service = explore_issue(
            registry,
            "issue.proof-of-service-by-affidavit-lawyer-or-sheriff",
        )
        motion = explore_issue(
            registry,
            "issue.noticed-motion-confirmation-and-consequences",
        )
        application = explore_issue(
            registry,
            "issue.application-confirmation-and-no-hearing-consequence",
        )
        affidavit = explore_issue(
            registry,
            "issue.affidavit-form-content-and-exhibits",
        )
        motion_notice = explore_issue(
            registry,
            "issue.motion-notice-and-required-content",
        )
        application_appearance = explore_issue(
            registry,
            "issue.application-appearance-and-participation",
        )

    claim_forms = _forms_by_number(claim.forms)
    assert {"4A", "4C", "14A", "14C", "14D"} <= claim_forms.keys()
    statement = claim_forms["14A"]
    assert statement.effective_on == date(2015, 1, 1)
    assert statement.available_formats == ("PDF", "Microsoft Word")
    assert any("precise relief" in item for item in statement.required_items)
    assert statement.official_download_url.host == "ontariocourtforms.on.ca"
    assert {anchor.provision_id for anchor in statement.rule_refs} == {
        "provision.rules-14.03"
    }
    assert "provision.rules-14.03" in {
        provision.provision_id for provision in claim.provisions
    }

    service_forms = _forms_by_number(service.forms)
    assert service_forms.keys() >= {"4A", "4B", "4C", "16B", "16B.1", "16C"}
    assert any(
        "service was effected" in item for item in service_forms["16B.1"].required_items
    )
    assert "provision.rules-16.09" in {
        provision.provision_id for provision in service.provisions
    }

    assert _forms_by_number(motion.forms).keys() >= {"4A", "4B", "4C", "37B"}
    assert _forms_by_number(application.forms).keys() >= {"4B", "4C", "38B"}
    assert _forms_by_number(affidavit.forms).keys() >= {"4A", "4B", "4C", "4D"}
    assert _forms_by_number(motion_notice.forms).keys() >= {
        "4A",
        "4B",
        "4C",
        "37A",
    }
    assert _forms_by_number(application_appearance.forms).keys() >= {
        "4B",
        "4C",
        "38A",
    }


def test_versioned_and_procedure_specific_forms_are_grounded(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        expert = explore_issue(registry, "issue.expert-evidence-duty")
        documents = explore_issue(
            registry,
            "issue.affidavit-of-documents-and-continuing-disclosure",
        )
        settlement = explore_issue(
            registry,
            "issue.partial-settlement-disclosure-record-and-remedies",
        )

    expert_forms = {form.form_id: form for form in expert.forms}
    assert {
        "form.acknowledgment-of-expert-duty-53-2024-09-01",
        "form.acknowledgment-of-expert-duty-53-2026-06-01",
    } <= expert_forms.keys()
    assert expert_forms[
        "form.acknowledgment-of-expert-duty-53-2024-09-01"
    ].effective_on == date(2024, 12, 1)
    assert expert_forms[
        "form.acknowledgment-of-expert-duty-53-2026-06-01"
    ].effective_on == date(2026, 9, 1)
    assert any(
        "every quotation" in item
        for item in expert_forms[
            "form.acknowledgment-of-expert-duty-53-2026-06-01"
        ].required_items
    )

    assert {form.form_number for form in documents.forms} >= {"30A", "30B"}
    assert {form.form_number for form in settlement.forms} >= {"49E"}


@pytest.mark.parametrize(
    ("query", "expected_forms"),
    (
        (
            "Where is the current Ontario civil affidavit form, and what "
            "information does it call for?",
            {"4D"},
        ),
        (
            "Which current forms are used for a notice of application and its "
            "information-for-court-use filing?",
            {"14E", "14F"},
        ),
        (
            "What are the current notice-of-motion and confirmation-of-motion "
            "forms, and what does each require?",
            {"37A", "37B"},
        ),
        (
            "Where are the current statement-of-defence and "
            "notice-of-intent-to-defend forms?",
            {"18A", "18B"},
        ),
    ),
)
def test_ordinary_form_questions_find_the_named_documents_without_form_numbers(
    ontario_registry: Path,
    query: str,
    expected_forms: set[str],
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = search_palace(registry, query, limit=3)

    assert expected_forms <= _search_form_numbers(result)


def test_named_document_is_found_without_calling_it_a_form(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = search_palace(
            registry,
            "When is a confirmation of motion due?",
            limit=3,
        )

    assert "37B" in _search_form_numbers(result)


def test_form_number_search_and_journey_return_the_same_grounded_form(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        search = search_palace(registry, "Form 37B", limit=5)
        journey = explore_issue_journey(
            registry,
            "issue.motion-notice-and-required-content",
            max_depth=1,
        )

    search_hit = next(
        hit
        for hit in search.hits
        if hit.issue_id == "issue.noticed-motion-confirmation-and-consequences"
    )
    assert any(
        match.record_kind == "form"
        and match.record_id == "form.confirmation-of-motion-37b"
        for match in search_hit.matches
    )
    assert "37B" in _forms_by_number(search_hit.forms)
    confirmation = _forms_by_number(search_hit.forms)["37B"]
    assert confirmation.revised_on == date(2024, 5, 15)
    assert confirmation.effective_on == date(2024, 7, 23)
    assert confirmation.required_items

    journey_forms = _forms_by_number(journey.forms)
    assert journey_forms.keys() >= {"4C", "37A"}
    motion_room = next(
        room
        for room in journey.rooms
        if room.issue.issue_id == "issue.motion-notice-and-required-content"
    )
    assert {
        "form.backsheet-4c",
        "form.general-heading-actions-4a",
        "form.general-heading-applications-4b",
        "form.notice-of-motion-37a",
    } <= set(motion_room.form_ids)
    assert {anchor.provision_id for anchor in journey_forms["37A"].rule_refs} == {
        "provision.rules-37.01",
        "provision.rules-37.06",
    }
    assert {
        "provision.rules-37.01",
        "provision.rules-37.06",
    } <= {provision.provision_id for provision in journey.provisions}


@pytest.mark.parametrize(
    ("query", "issue_id", "form_number", "authority_id"),
    (
        (
            "Where is the official Notice of Application to Pass Accounts estate form?",
            "issue.rules-of-civil-procedure-estate-forms",
            "74.44",
            "authority.ontario-rules-civil-estate-form-content",
        ),
        (
            "Where is the Small Claims Court Plaintiff's Claim form?",
            "issue.small-claims-court-forms",
            "7A",
            "authority.ontario-small-claims-form-content",
        ),
        (
            "What Small Claims Court form asks for financial information?",
            "issue.small-claims-court-forms",
            "20I",
            "authority.ontario-small-claims-form-content",
        ),
    ),
)
def test_new_catalogue_forms_are_bounded_and_reach_exact_content(
    ontario_registry: Path,
    query: str,
    issue_id: str,
    form_number: str,
    authority_id: str,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = search_palace(registry, query, limit=3)
        hit = next(item for item in result.hits if item.issue_id == issue_id)
        form = next(item for item in hit.forms if item.form_number == form_number)
        content = get_authority(
            registry,
            authority_id,
            provision_ids=tuple(
                item.provision_id for item in form.content_refs if item.provision_id
            ),
        )

    assert len(hit.forms) <= 8
    assert hit.forms[0].form_number == form_number
    assert content.provisions[0].parent_provision_id is not None
    assert form_number in "\n".join(item.text or "" for item in content.provisions)


def test_search_flags_omitted_forms_for_follow_up_exploration(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        result = search_palace(registry, "Small Claims Court forms", limit=5)
        hit = next(
            item for item in result.hits
            if item.issue_id == "issue.small-claims-court-forms"
        )
        complete = explore_issue(registry, hit.issue_id)

    assert {form.form_id for form in hit.forms} < {
        form.form_id for form in complete.forms
    }
    assert hit.grounding_truncated
    assert not complete.truncated


def test_reviewed_legacy_form_text_is_searchable(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        content = get_authority(
            registry,
            "authority.ontario-rules-civil-estate-form-content",
            query="failed to attend within the first 30 minutes",
        )

    assert any(
        "( ) (Identify party(ies)) failed to attend within the first 30 minutes "
        "of a scheduled mediation session." in (provision.text or "")
        for provision in content.provisions
    )
