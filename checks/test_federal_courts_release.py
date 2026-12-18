from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from ontario_civil_procedure import (
    Registry,
    build_profile,
    compile_profile,
    explore_issue,
    search_palace,
)
from ontario_civil_procedure.model import AuthorityKind

PROFILE = (
    Path(__file__).parents[1]
    / "data"
    / "profiles"
    / "canada-federal-courts-procedure-v1.yaml"
)


@pytest.fixture(scope="module")
def federal_courts_registry(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[Registry]:
    output = tmp_path_factory.mktemp("federal-courts-release") / "registry"
    artifacts = build_profile(PROFILE, output)
    with Registry.open(artifacts.directory) as registry:
        yield registry


def test_federal_courts_profile_compiles_current_governing_sources() -> None:
    release = compile_profile(PROFILE)
    authorities = {item.authority_id: item for item in release.authorities}

    assert release.manifest.release_id == ("release.canada-federal-courts-procedure-v1")
    assert {
        authority_id: len(authorities[authority_id].provisions)
        for authority_id in (
            "authority.federal-courts-act",
            "authority.federal-courts-rules",
            "authority.interpretation-act",
            "authority.crown-liability-and-proceedings-act",
            "authority.official-languages-act",
            "authority.canada-evidence-act",
            "authority.federal-court-general-practice-guidelines",
            "authority.federal-court-e-filing",
            "authority.federal-court-deadline-guideline",
            "authority.federal-court-document-retention-schedule",
            "authority.federal-court-registry",
            "authority.federal-court-registry-services",
            "authority.federal-court-action-chart",
            "authority.federal-court-simplified-action-chart",
            "authority.federal-court-judicial-review-chart",
            "authority.federal-court-motion-chart",
            "authority.federal-court-action-checklist",
            "authority.federal-court-judicial-review-checklist",
            "authority.federal-court-bill-of-costs-guide",
            "authority.federal-court-tariff-b-unit-value",
            "authority.federal-court-e-motion",
            "authority.federal-court-e-order",
            "authority.federal-court-ai-notice",
            "authority.federal-court-complex-proceedings-guidelines",
            "authority.federal-court-indigenous-law-guidelines",
            "authority.federal-court-ita-montreal-motions-notice",
            "authority.federal-court-model-order-content",
            "authority.federal-court-pmnoc-timetable-checklist",
            "authority.patented-medicines-notice-of-compliance-regulations",
            "authority.fca-administrative-form-content",
            "authority.fca-consolidated-practice-direction",
            "authority.fca-appeal-jr-comparison",
            "authority.fca-procedural-charts",
            "authority.fca-document-examples",
            "authority.fca-hearing-guide",
            "authority.fca-costs-guide",
            "authority.fca-interpreter-guidance",
            "authority.fca-frequently-asked-questions",
            "authority.fca-registry-guidance",
            "authority.fca-e-filing-guide",
            "authority.fca-e-filing-introduction",
            "authority.fca-e-filing-terms",
            "authority.fca-e-filing-faq",
        )
    } == {
        "authority.federal-courts-act": 395,
        "authority.federal-courts-rules": 2752,
        "authority.interpretation-act": 281,
        "authority.crown-liability-and-proceedings-act": 143,
        "authority.official-languages-act": 551,
        "authority.canada-evidence-act": 592,
        "authority.federal-court-general-practice-guidelines": 215,
        "authority.federal-court-e-filing": 12,
        "authority.federal-court-deadline-guideline": 6,
        "authority.federal-court-document-retention-schedule": 13,
        "authority.federal-court-registry": 1,
        "authority.federal-court-registry-services": 3,
        "authority.federal-court-action-chart": 1,
        "authority.federal-court-simplified-action-chart": 2,
        "authority.federal-court-judicial-review-chart": 1,
        "authority.federal-court-motion-chart": 2,
        "authority.federal-court-action-checklist": 2,
        "authority.federal-court-judicial-review-checklist": 1,
        "authority.federal-court-bill-of-costs-guide": 10,
        "authority.federal-court-tariff-b-unit-value": 1,
        "authority.federal-court-e-motion": 1,
        "authority.federal-court-e-order": 1,
        "authority.federal-court-ai-notice": 5,
        "authority.federal-court-complex-proceedings-guidelines": 155,
        "authority.federal-court-indigenous-law-guidelines": 629,
        "authority.federal-court-ita-montreal-motions-notice": 1,
        "authority.federal-court-model-order-content": 26,
        "authority.federal-court-pmnoc-timetable-checklist": 90,
        "authority.patented-medicines-notice-of-compliance-regulations": 224,
        "authority.fca-administrative-form-content": 2,
        "authority.fca-consolidated-practice-direction": 156,
        "authority.fca-appeal-jr-comparison": 1,
        "authority.fca-procedural-charts": 52,
        "authority.fca-document-examples": 19,
        "authority.fca-hearing-guide": 3,
        "authority.fca-costs-guide": 1,
        "authority.fca-interpreter-guidance": 1,
        "authority.fca-frequently-asked-questions": 5,
        "authority.fca-registry-guidance": 1,
        "authority.fca-e-filing-guide": 24,
        "authority.fca-e-filing-introduction": 1,
        "authority.fca-e-filing-terms": 3,
        "authority.fca-e-filing-faq": 18,
    }
    assert authorities["authority.federal-courts-rules"].authority_kind is (
        AuthorityKind.RULES
    )
    legislation = tuple(
        authorities[authority_id]
        for authority_id in (
            "authority.federal-courts-act",
            "authority.federal-courts-rules",
            "authority.interpretation-act",
            "authority.crown-liability-and-proceedings-act",
            "authority.official-languages-act",
            "authority.canada-evidence-act",
            "authority.patented-medicines-notice-of-compliance-regulations",
        )
    )
    assert all(
        authority.currency_date is not None
        and authority.currency_date.isoformat() == "2026-06-21"
        for authority in legislation
    )
    guidelines = authorities["authority.federal-court-general-practice-guidelines"]
    assert guidelines.authority_kind is AuthorityKind.PRACTICE_DIRECTION
    assert guidelines.effective_on is not None
    assert guidelines.effective_on.isoformat() == "2025-06-23"
    assert all(
        authority.authority_kind is not AuthorityKind.JUDICIAL_DECISION
        for authority in authorities.values()
    )
    assert len(release.forms) == 92


def test_main_federal_room_is_bounded_and_specific_material_remains_searchable(
    federal_courts_registry: Registry,
) -> None:
    exploration = explore_issue(
        federal_courts_registry,
        "issue.canada-federal-courts-procedure",
    )

    assert exploration.truncated
    assert exploration.grounding_truncated_issue_ids == (
        "issue.canada-federal-courts-procedure",
    )
    assert len(exploration.authorities) + len(exploration.forms) <= 50
    assert len(exploration.model_dump_json().encode("utf-8")) < 160_000

    for question, expected_form in (
        (
            "Which Federal Court form contains answers to a written examination?",
            "form.federal-courts-form-99b",
        ),
        (
            "How do I request an audio recording of a Federal Court of Appeal hearing?",
            "form.fca-audio-recording-request",
        ),
        (
            "Is there a Federal Court model protective order?",
            "form.federal-court-model-protective-order",
        ),
    ):
        result = search_palace(federal_courts_registry, question, limit=5)
        assert expected_form in {
            form.form_id for hit in result.hits for form in hit.forms
        }


def test_federal_tariffs_are_recursive_and_precisely_searchable(
    federal_courts_registry: Registry,
) -> None:
    tariff = federal_courts_registry.provision(
        "provision.federal-courts-rules.tariff-b"
    )
    section = federal_courts_registry.provision(
        "provision.federal-courts-rules.tariff-b.section-1.subsection-2"
    )
    table = federal_courts_registry.provision(
        "provision.federal-courts-rules.tariff-b.section-4.subsection-3.table-1"
    )
    item = federal_courts_registry.provision(
        "provision.federal-courts-rules.tariff-b.section-4.subsection-3."
        "table-1.item-15"
    )

    assert tariff.pinpoint == "Tariff B"
    assert str(tariff.official_locator).endswith("page-117.html#h-1017902")
    assert section.parent_provision_id == (
        "provision.federal-courts-rules.tariff-b.section-1"
    )
    assert section.pinpoint == "Tariff B, section 1 (2)"
    assert table.parent_provision_id == (
        "provision.federal-courts-rules.tariff-b.section-4.subsection-3"
    )
    assert item.parent_provision_id == (
        "provision.federal-courts-rules.tariff-b.section-4.subsection-3.table-1"
    )
    assert item.pinpoint == "Tariff B, section 4 (3), Table 1, item 15"
    assert (item.text or "").endswith("Column 3: 9–15")

    result = federal_courts_registry.search(
        "Production of each additional grouping of up to 1,000 documents "
        "identified in Schedule 1 to Form 223",
        record_kinds={"provision"},
    )
    assert result.hits[0].record_id == item.provision_id


def test_general_guidelines_are_recursive_and_operational_pages_are_current() -> None:
    release = compile_profile(PROFILE)
    authorities = {item.authority_id: item for item in release.authorities}
    guidelines = authorities["authority.federal-court-general-practice-guidelines"]
    by_pinpoint = {item.pinpoint: item for item in guidelines.provisions}

    assert tuple(
        item.pinpoint for item in guidelines.provisions if item.pinpoint.isdecimal()
    ) == tuple(str(number) for number in range(1, 95))
    assert by_pinpoint["19 — (e)"].parent_provision_id == (
        by_pinpoint["19"].provision_id
    )
    assert "Bookmarks shall be included" in (by_pinpoint["19 — (e)"].text or "")

    e_filing = authorities["authority.federal-court-e-filing"]
    e_filing_text = "\n".join(item.text or "" for item in e_filing.provisions)
    assert "Study Permit Pilot Project" not in e_filing_text
    assert "Delays in processing documents" not in e_filing_text
    assert "Date modified:" not in e_filing_text


def test_specialized_and_appeal_sources_preserve_operational_structure() -> None:
    release = compile_profile(PROFILE)
    authorities = {item.authority_id: item for item in release.authorities}

    retention = authorities["authority.federal-court-document-retention-schedule"]
    retention_text = "\n".join(item.text or "" for item in retention.provisions)
    assert "7-year retention schedule" in retention_text
    assert "15-year retention schedule" in retention_text
    assert "(i) dismissed at the leave stage" in retention_text
    assert "RETENTION SCHEDULE ANNEX – PHASE II" not in retention_text
    retention_by_pinpoint = {item.pinpoint: item for item in retention.provisions}
    retention_parent = retention_by_pinpoint[
        "Document Retention Schedule — Retention Schedule — "
        "Files Not Adjudicated on the Merits"
    ]
    assert {
        retention_by_pinpoint[
            f"{retention_parent.pinpoint} — ({label})"
        ].parent_provision_id
        for label in ("i", "ii", "iii", "iv")
    } == {retention_parent.provision_id}
    last_alternative = retention_by_pinpoint[f"{retention_parent.pinpoint} — (iv)"]
    destruction_text = "Destruction of Documents: subject to Advance Notice"
    assert destruction_text in (retention_parent.text or "")
    assert destruction_text not in (last_alternative.text or "")

    indigenous = authorities["authority.federal-court-indigenous-law-guidelines"]
    indigenous_by_pinpoint = {
        item.pinpoint: item for item in indigenous.provisions
    }
    preamble = indigenous_by_pinpoint[
        "Practice Guidelines for Aboriginal Law Proceedings (4th Edition) — Preamble"
    ]
    litigation_outcome = indigenous_by_pinpoint[
        "Practice Guidelines for Aboriginal Law Proceedings (4th Edition) — "
        "Preamble — item 3"
    ]
    assert "A core purpose of these practice guidelines" in (preamble.text or "")
    assert "A core purpose of these practice guidelines" not in (
        litigation_outcome.text or ""
    )
    logistics = next(
        item
        for item in indigenous.provisions
        if (item.text or "").startswith("5. Logistics of the hearing")
    )
    assert str(logistics.official_locator).endswith("#page=56")
    affidavit_part_two = indigenous_by_pinpoint[
        "Practice Guidelines for Aboriginal Law Proceedings (4th Edition) — "
        "Practice Guidelines — Applications for Judicial Review — Affidavit "
        "Evidence — part 2"
    ]
    assert str(affidavit_part_two.official_locator).endswith("#page=27")
    language = min(
        (
            item
            for item in indigenous.provisions
            if (item.text or "").startswith(
                "- What language is preferred / understood by your client?"
            )
        ),
        key=lambda item: len(item.text or ""),
    )
    interpreter = next(
        item
        for item in indigenous.provisions
        if item.text == "o Is there a need for an interpreter?"
    )
    assert interpreter.parent_provision_id == language.provision_id

    regulations = authorities[
        "authority.patented-medicines-notice-of-compliance-regulations"
    ]
    provisions = {item.provision_id: item for item in regulations.provisions}
    paragraph = provisions[
        "provision.patented-medicines-notice-of-compliance-regulations."
        "section-6-03.subsection-1.paragraph-a"
    ]
    assert paragraph.parent_provision_id == (
        "provision.patented-medicines-notice-of-compliance-regulations."
        "section-6-03.subsection-1"
    )

    model_orders = authorities["authority.federal-court-model-order-content"]
    caveat = model_orders.provisions[0]
    assert caveat.pinpoint == "Model Orders — limitations"
    assert "not intended to create a presumption" in (caveat.text or "")
    assert "Income Tax Act (RSC" not in "\n".join(
        item.text or "" for item in model_orders.provisions
    )

    appeal_direction = authorities["authority.fca-consolidated-practice-direction"]
    assert appeal_direction.effective_on is not None
    assert appeal_direction.effective_on.isoformat() == "2026-07-09"
    by_pinpoint = {item.pinpoint: item for item in appeal_direction.provisions}
    assert "The Court’s expectation" in (by_pinpoint["9"].text or "")
    assert "The Court’s expectation" not in (by_pinpoint["9 — (d)"].text or "")

    comparison = authorities["authority.fca-appeal-jr-comparison"]
    comparison_text = comparison.provisions[0].text or ""
    assert "s. 27(1) of the Federal Courts Act" in comparison_text
    assert "s.28(1) of the Federal Courts Act" in comparison_text
    charts = authorities["authority.fca-procedural-charts"]
    chart_pinpoints = {item.pinpoint for item in charts.provisions}
    assert "Procedural Charts — Motions - other than for leave to appeal" in (
        chart_pinpoints
    )
    assert (
        "Procedural Charts — Motions - for leave to appeal to the Federal Court "
        "of Appeal"
    ) in chart_pinpoints
    assert {
        process: len(
            tuple(
                item
                for item in charts.provisions
                if item.pinpoint.startswith(
                    f"Procedural Charts — {process} — item "
                )
            )
        )
        for process in (
            "Appeals",
            "Applications for judicial review",
            "Motions - other than for leave to appeal",
            "Motions - for leave to appeal to the Federal Court of Appeal",
        )
    } == {
        "Appeals": 16,
        "Applications for judicial review": 14,
        "Motions - other than for leave to appeal": 9,
        "Motions - for leave to appeal to the Federal Court of Appeal": 6,
    }
    charts_by_pinpoint = {item.pinpoint: item for item in charts.provisions}
    for process, count in (
        ("Appeals", 16),
        ("Applications for judicial review", 14),
        ("Motions - other than for leave to appeal", 9),
        ("Motions - for leave to appeal to the Federal Court of Appeal", 6),
    ):
        parent_ids = {
            item.provision_id
            for item in charts.provisions
            if item.pinpoint == f"Procedural Charts — {process}"
            or item.pinpoint.startswith(f"Procedural Charts — {process} — part ")
        }
        assert parent_ids
        assert {
            charts_by_pinpoint[
                f"Procedural Charts — {process} — item {ordinal}"
            ].parent_provision_id
            for ordinal in range(1, count + 1)
        } == parent_ids
    assert max(len(item.text or "") for item in charts.provisions) <= 5_000
    examples = authorities["authority.fca-document-examples"]
    assert len({item.official_source for item in examples.provisions}) == 5
    registry = authorities["authority.fca-registry-guidance"]
    assert "Calculate filing deadlines" in (registry.provisions[0].text or "")
    terms = authorities["authority.fca-e-filing-terms"]
    assert str(terms.official_url).endswith("/Terms-Of-Use")
    assert "not considered successfully filed until accepted" in "\n".join(
        item.text or "" for item in terms.provisions
    )
    e_filing_faq = authorities["authority.fca-e-filing-faq"]
    e_filing_faq_text = "\n".join(
        item.text or "" for item in e_filing_faq.provisions
    )
    assert "uses the Eastern Time Zone" in e_filing_faq_text
    assert "You may need to file paper copies" in e_filing_faq_text
    payment = next(
        item.text or ""
        for item in e_filing_faq.provisions
        if "How do I pay a court filing fee?" in item.pinpoint
    )
    in_person = "submit your documents in-person"
    other_options = "contact a Registry Office to discuss other options"
    mandatory_contact = "You must contact the Registry Office"
    assert payment.index(in_person) < payment.index(other_options)
    assert payment.index(other_options) < payment.index(mandatory_contact)
    assert payment.count("https://www.cas-satj.gc.ca/en/operations/numbers.shtml") == 1

    forms = {item.form_number: item for item in release.forms}
    protective = forms["Unnumbered — Protective"]
    assert {anchor.provision_id for anchor in protective.rule_refs} == {
        "provision.federal-courts-rules.rule-53"
    }
    audio = forms["Unnumbered audio recording request"]
    assert audio.content_refs[0].provision_id == (
        "provision.fca-administrative-form-content.audio-recording-request.part-001"
    )


def test_practical_workflow_sources_are_current_and_bounded() -> None:
    release = compile_profile(PROFILE)
    authorities = {item.authority_id: item for item in release.authorities}

    action = authorities["authority.federal-court-action-chart"]
    action_text = "\n".join(item.text or "" for item in action.provisions)
    assert "Within 30 days (in Canada or in U.S.)" in action_text
    rules = authorities["authority.federal-courts-rules"]
    rule_204 = next(item for item in rules.provisions if item.pinpoint == "rule 204")
    assert "30 days" in (rule_204.text or "")
    assert "Canada or the United States" in (rule_204.text or "")

    bill = authorities["authority.federal-court-bill-of-costs-guide"]
    bill_text = "\n".join(item.text or "" for item in bill.provisions)
    assert "A x B + C" in bill_text
    assert "$180.00" not in bill_text
    unit_value = authorities["authority.federal-court-tariff-b-unit-value"]
    assert unit_value.effective_on is not None
    assert unit_value.effective_on.isoformat() == "2026-04-01"
    assert "is 200" in (unit_value.provisions[0].text or "")

    assert "Only confirmation of motion documents" in (
        authorities["authority.federal-court-e-motion"].provisions[0].text or ""
    )
    assert "Only draft order documents" in (
        authorities["authority.federal-court-e-order"].provisions[0].text or ""
    )


def test_current_prescribed_forms_are_exactly_anchored() -> None:
    release = compile_profile(PROFILE)
    forms = {item.form_number: item for item in release.forms}

    assert len(forms) == 92
    assert not {"71", "140", "381"} & forms.keys()
    assert {anchor.provision_id for anchor in forms["425A"].rule_refs} == {
        "provision.federal-courts-rules.rule-425",
        "provision.federal-courts-rules.rule-437",
    }
    for number in ("52.2", "382.2"):
        form = forms[number]
        assert str(form.official_download_url) == (
            "https://laws-lois.justice.gc.ca/PDF/SOR-98-106.pdf"
        )
        assert form.available_formats == ("PDF",)
        assert form.content_refs[0].provision_id is not None
        assert form.content_refs[0].provision_id.endswith(
            f".form-{number.replace('.', '-')}"
        )
    statutory = forms["Section 48"]
    assert statutory.content_refs[0].provision_id == (
        "provision.federal-courts-act.schedule"
    )
    assert statutory.rule_refs[0].provision_id == (
        "provision.federal-courts-act.section-48"
    )


def test_named_form_query_returns_its_verified_record(
    federal_courts_registry: Registry,
) -> None:
    result = search_palace(
        federal_courts_registry,
        "Where can I get Federal Courts Form 80A?",
        limit=3,
    )

    forms = tuple(form for hit in result.hits for form in hit.forms)
    affidavit = next(form for form in forms if form.form_number == "80A")
    assert affidavit.title == "Affidavit"
    assert str(affidavit.official_download_url).endswith("/form_80A_E.rtf")
    assert affidavit.content_refs[0].provision_id == (
        "provision.federal-courts-rules.schedule-9.form-80a"
    )


def test_federal_rules_preserve_every_scheduled_form_and_nested_holiday() -> None:
    release = compile_profile(PROFILE)
    authorities = {item.authority_id: item for item in release.authorities}
    rules = authorities["authority.federal-courts-rules"]
    provisions = {item.provision_id: item for item in rules.provisions}
    scheduled_forms = tuple(
        item for item in rules.provisions if ", Form " in item.pinpoint
    )

    assert len(scheduled_forms) == 88
    assert len({item.provision_id for item in scheduled_forms}) == 88
    assert (
        provisions["provision.federal-courts-rules.schedule-9.form-80a"].pinpoint
        == "Schedule, Form 80A"
    )
    assert (
        provisions["provision.federal-courts-rules.schedule-57.form-337-1"].pinpoint
        == "Schedule, Form 337.1"
    )
    holiday = "provision.federal-courts-rules.rule-2.definition-holiday"
    assert provisions[f"{holiday}.paragraph-a"].parent_provision_id == holiday
    assert "a Saturday" in (provisions[f"{holiday}.paragraph-a"].text or "")
    act = authorities["authority.federal-courts-act"]
    statutory_schedule = next(
        item for item in act.provisions if item.pinpoint == "Schedule"
    )
    assert "STATEMENT OF CLAIM" in (statutory_schedule.text or "")


@pytest.mark.parametrize(
    ("question", "authority_id", "pinpoint"),
    (
        (
            "What is Federal Courts Form 80A for?",
            "authority.federal-courts-rules",
            "Schedule, Form 80A",
        ),
        (
            "How is time computed when the final day is a holiday in Federal Court?",
            "authority.federal-courts-rules",
            "rule 2, definition of “holiday”",
        ),
        (
            "What relief can the Federal Court grant on judicial review?",
            "authority.federal-courts-act",
            "section 18.1",
        ),
    ),
)
def test_core_questions_recover_the_governing_source(
    federal_courts_registry: Registry,
    question: str,
    authority_id: str,
    pinpoint: str,
) -> None:
    result = search_palace(federal_courts_registry, question, limit=5)
    provided_sources = (
        *(hit.provision for hit in result.source_hits),
        *(
            provision
            for source in result.grounded_sources
            for provision in source.provisions
        ),
    )

    assert any(
        provision.authority_id == authority_id and provision.pinpoint == pinpoint
        for provision in provided_sources
    )


@pytest.mark.parametrize(
    ("question", "expected_sources"),
    (
        (
            "How should I file an ordinary electronic document that does not "
            "contain confidential information in Federal Court?",
            {
                (
                    "authority.federal-court-general-practice-guidelines",
                    "Amended Consolidated General Practice Guidelines — E-filing",
                )
            },
        ),
        (
            "What bookmarks must an electronic Federal Court filing contain?",
            {
                (
                    "authority.federal-court-general-practice-guidelines",
                    "Amended Consolidated General Practice Guidelines — E-filing",
                )
            },
        ),
        (
            "When calculating a Federal Court deadline of less than seven days, "
            "are weekends and holidays counted?",
            {
                (
                    "authority.federal-court-deadline-guideline",
                    "Guideline — How to calculate the due date for service and "
                    "filing of your documents — Holidays / Weekends",
                ),
                ("authority.federal-courts-rules", "rule 6 (2)"),
            },
        ),
        (
            "Can Federal Court Registry staff tell me which procedure I should use?",
            {
                (
                    "authority.federal-court-registry-services",
                    "Registry Services — The Registry — Registry staff cannot",
                )
            },
        ),
        (
            "Can I file a Federal Court of Appeal document through the Federal "
            "Court e-filing system?",
            {
                (
                    "authority.federal-court-e-filing",
                    "E-Filing — Overview of the Federal Court Electronic Filing "
                    "System (E-Filing System)",
                )
            },
        ),
    ),
)
def test_operational_questions_recover_reviewed_sources(
    federal_courts_registry: Registry,
    question: str,
    expected_sources: set[tuple[str, str]],
) -> None:
    result = search_palace(federal_courts_registry, question, limit=5)
    actual_sources = {
        (hit.provision.authority_id, hit.provision.pinpoint)
        for hit in result.source_hits
    }

    assert expected_sources <= actual_sources
