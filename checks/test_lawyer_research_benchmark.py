from __future__ import annotations

import json
from copy import deepcopy
from itertools import batched
from pathlib import Path
from typing import Any

import pytest

from agent_checks import lawyer_research_benchmark
from agent_checks.benchmark_scoring import (
    BenchmarkScore,
    ExpectedBenchmark,
    ExpectedResult,
    ExpectedSourceReference,
    score_source_results,
)
from agent_checks.codex import McpResult
from agent_checks.lawyer_research_benchmark import (
    CASE_IDS,
    CHALLENGE_V11_CASE_IDS,
    HARD_CASE_IDS,
    SCENARIOS,
    comparison,
    expected_lawyer_research_benchmark,
    lawyer_research_mcp_evidence,
    lawyer_research_mcp_failures,
    per_question_comparison_report,
    rescore_frozen_per_question_report,
    score_lawyer_research,
)
from ontario_civil_procedure import (
    Registry,
    explore_issue,
    get_authority,
)


def test_research_mcp_validation_accepts_any_observed_source_retrieval(
    ontario_registry: Path,
) -> None:
    expected = expected_lawyer_research_benchmark()

    with Registry.open(ontario_registry) as registry:
        provision_ids_by_authority: dict[str, list[str]] = {}
        for provision_id in expected.required_provision_ids:
            authority_id = registry.provision(provision_id).authority_id
            provision_ids_by_authority.setdefault(authority_id, []).append(provision_id)
        authority_results = tuple(
            McpResult(
                get_authority(
                    registry,
                    authority_id,
                    provision_ids=tuple(provision_chunk),
                ).model_dump(mode="json")
            )
            for authority_id, provision_ids in provision_ids_by_authority.items()
            for provision_chunk in batched(provision_ids, 20)
        )
        form_issue_ids = {
            registry.form(form_id).issue_ids[0]
            for form_id in expected.required_form_ids
        }
        form_results = tuple(
            McpResult(explore_issue(registry, issue_id).model_dump(mode="json"))
            for issue_id in sorted(form_issue_ids)
        )
        results = (*authority_results, *form_results)

    assert not lawyer_research_mcp_failures({}, expected, results)
    evidence = lawyer_research_mcp_evidence(expected, results)
    assert evidence["complete"] is True
    assert evidence["required_records_found"] == evidence["required_records_total"]
    assert evidence["missing_record_ids"] == []
    assert evidence["provisions"]["found"] == len(expected.required_provision_ids)
    assert evidence["authorities"]["found"] == len(expected.required_authority_ids)
    assert evidence["forms"]["found"] == len(expected.required_form_ids)


def test_research_score_requires_exact_sources_and_retains_link_diagnostics() -> None:
    expected = expected_lawyer_research_benchmark()
    results: list[dict[str, Any]] = []
    for scenario in SCENARIOS:
        wanted = expected.common.results[scenario.scenario_id]
        results.append(
            {
                "scenario_id": scenario.scenario_id,
                "answer": "Generated prose is not semantically scored.",
                "source_references": [
                    {"source": reference.source, "pinpoint": reference.pinpoint}
                    for reference in wanted.source_references
                ],
            }
        )

    response: dict[str, Any] = {
        "results": results,
        "official_urls": list(expected.common.required_official_urls),
    }
    complete = score_lawyer_research(response, expected)
    assert complete.points == complete.maximum
    assert not complete.failures
    assert complete.required_references_found == complete.required_references_total
    assert complete.accepted_references == complete.selected_references

    equivalent_urls = deepcopy(response)
    equivalent_urls["official_urls"] = [
        f"{url}?benchmark_run=accepted#source" for url in response["official_urls"]
    ]
    equivalent = score_lawyer_research(equivalent_urls, expected)
    assert equivalent.points == equivalent.maximum
    assert not equivalent.failures

    relevant_qualification = deepcopy(response)
    result_by_id = {
        item["scenario_id"]: item for item in relevant_qualification["results"]
    }
    result_by_id["variable-ontario-defence-with-intent"]["source_references"].append(
        {"source": "Rules of Civil Procedure", "pinpoint": "3.02"}
    )
    qualified = score_lawyer_research(relevant_qualification, expected)
    assert qualified.points == qualified.maximum
    assert not qualified.failures

    wrong_pinpoint = deepcopy(response)
    wrong_pinpoint["results"][0]["source_references"][0]["pinpoint"] = "not 1.06"
    rejected_pinpoint = score_lawyer_research(wrong_pinpoint, expected)
    assert rejected_pinpoint.points < rejected_pinpoint.maximum
    assert any("missing exact source" in item for item in rejected_pinpoint.failures)

    homepage_only = deepcopy(response)
    homepage_only["official_urls"] = ["https://www.ontario.ca/"]
    rejected_url = score_lawyer_research(homepage_only, expected)
    assert rejected_url.points == rejected_url.maximum
    assert not rejected_url.failures
    assert rejected_url.official_links_found == 0

    unrelated_source = deepcopy(response)
    unrelated_source["results"][0]["source_references"].append(
        {"source": "Rules of Civil Procedure", "pinpoint": "99.99"}
    )
    rejected_extra = score_lawyer_research(unrelated_source, expected)
    assert rejected_extra.points < rejected_extra.maximum
    assert any(
        "irrelevant source selection" in item for item in rejected_extra.failures
    )
    assert rejected_extra.accepted_references < rejected_extra.selected_references

    repeated_source = deepcopy(response)
    repeated_source["results"][0]["source_references"].append(
        deepcopy(repeated_source["results"][0]["source_references"][0])
    )
    repeated = score_lawyer_research(repeated_source, expected)
    assert repeated.points == repeated.maximum
    assert not repeated.failures


def test_unnumbered_official_page_uses_source_identity_not_palace_label() -> None:
    expected = expected_lawyer_research_benchmark(("operations-daily-list",))
    response = {
        "results": [
            {
                "scenario_id": "operations-daily-list",
                "answer": "Generated prose is not semantically scored.",
                "source_references": [
                    {
                        "source": "Superior Court of Justice Daily Court Lists guidance",
                        "pinpoint": "What information is displayed and which matters are omitted",
                    }
                ],
            }
        ],
        "official_urls": list(expected.common.required_official_urls),
    }

    score = score_lawyer_research(response, expected)

    assert score.points == score.maximum
    assert not score.failures
    assert score.required_references_found == 1
    assert score.accepted_references == score.selected_references == 1


@pytest.mark.parametrize(
    ("expected_url", "actual_url", "currentness"),
    (
        (
            "https://www.ontario.ca/laws/regulation/900194",
            "https://www.ontario.ca/laws/regulation/900194/v115",
            "stale",
        ),
        (
            "https://www.ontariocourts.ca/scj/filing-procedures/provincial/"
            "consolidated-civil-provincial-practice-direction/",
            "https://www.ontariocourts.ca/scj/areas-of-law/civil-court/civil-pd/",
            "current",
        ),
        (
            "https://ontariocourtforms.on.ca/en/rules-of-civil-procedure-forms/",
            "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/"
            "civil/16b-1-EN-fil.docx",
            "unknown",
        ),
        (
            "https://laws-lois.justice.gc.ca/eng/acts/B-3/section-50.4.html",
            "https://laws.justice.gc.ca/eng/acts/B-3/section-50.4.html",
            "current",
        ),
        (
            "https://laws-lois.justice.gc.ca/eng/acts/B-3/section-69.3.html",
            "https://laws.justice.gc.ca/eng/acts/B-3/FullText.html",
            "current",
        ),
        (
            "https://laws-lois.justice.gc.ca/eng/regulations/C.R.C.,_c._368/"
            "section-96.html",
            "https://laws-lois.justice.gc.ca/eng/regulations/"
            "C.R.C.%2C_c._368/section-96.html",
            "current",
        ),
        (
            "https://www.ontario.ca/laws/regulation/050002",
            "https://www.ontario.ca/laws/regulation/r05002",
            "current",
        ),
        (
            "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/"
            "civil/16b/rcp-e-16b-0221.docx",
            "https://ontariocourtforms.on.ca/en/"
            "rules-of-civil-procedure-forms/16b/",
            "current",
        ),
        (
            "https://ised-isde.canada.ca/site/office-superintendent-bankruptcy/"
            "sites/default/files/attachments/2022/F33_EN.pdf",
            "https://ised-isde.canada.ca/site/office-superintendent-bankruptcy/"
            "en/licensed-insolvency-trustees/forms/"
            "form-33-notice-intention-make-proposal",
            "current",
        ),
    ),
)
def test_source_identity_and_currentness_remain_unscored_diagnostics(
    expected_url: str,
    actual_url: str,
    currentness: str,
) -> None:
    score = score_source_results(
        {"results": [], "official_urls": [actual_url]},
        ExpectedBenchmark(results={}, required_official_urls=(expected_url,)),
    )

    assert score.points == score.maximum == 0
    assert not score.failures
    assert score.official_links_found == 1
    assert score.current_links == (currentness == "current")
    assert score.stale_links == (currentness == "stale")
    assert score.unknown_currentness_links == (currentness == "unknown")


@pytest.mark.parametrize(
    ("actual_url", "currentness"),
    (
        (
            "https://www.ontario.ca/laws/regulation/900194/v115",
            "stale",
        ),
        (
            "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/"
            "civil/16b-1-EN-fil.docx",
            "unknown",
        ),
    ),
)
def test_current_link_diagnostics_identify_stale_or_unverified_aliases(
    actual_url: str,
    currentness: str,
) -> None:
    expected_url = (
        "https://www.ontario.ca/laws/regulation/900194"
        if "regulation" in actual_url
        else "https://ontariocourtforms.on.ca/en/rules-of-civil-procedure-forms/"
    )
    score = score_source_results(
        {"results": [], "official_urls": [actual_url]},
        ExpectedBenchmark(
            results={},
            required_official_urls=(expected_url,),
            require_current_official_urls=True,
        ),
    )

    assert score.points == score.maximum == 0
    assert score.official_links_found == 0
    assert score.stale_links == (currentness == "stale")
    assert score.unknown_currentness_links == (currentness == "unknown")
    assert not score.failures


def test_exact_reviewed_download_url_satisfies_current_link_policy() -> None:
    url = (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/"
        "civil/16b-1-EN-fil.docx"
    )
    score = score_source_results(
        {"results": [], "official_urls": [url]},
        ExpectedBenchmark(
            results={},
            required_official_urls=(url,),
            require_current_official_urls=True,
        ),
    )

    assert score.points == score.maximum == 0
    assert score.current_links == 1
    assert not score.failures


@pytest.mark.parametrize(
    "actual_url",
    (
        "https://ised-isde.canada.ca/site/office-superintendent-bankruptcy/en/forms",
        "https://ised-isde.canada.ca/site/office-superintendent-bankruptcy/"
        "en/licensed-insolvency-trustees/forms/form-31-proof-of-claim-new",
    ),
)
def test_osb_form_identity_requires_the_specific_form(actual_url: str) -> None:
    expected_url = (
        "https://ised-isde.canada.ca/site/office-superintendent-bankruptcy/"
        "sites/default/files/attachments/2022/F33_EN.pdf"
    )
    score = score_source_results(
        {"results": [], "official_urls": [actual_url]},
        ExpectedBenchmark(results={}, required_official_urls=(expected_url,)),
    )

    assert score.points == 0
    assert score.official_links_found == 0
    assert not score.failures


def test_civil_form_catalogue_does_not_identify_a_specific_form() -> None:
    expected_url = (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/"
        "civil/16b/rcp-e-16b-0221.docx"
    )
    score = score_source_results(
        {
            "results": [],
            "official_urls": [
                "https://ontariocourtforms.on.ca/en/"
                "rules-of-civil-procedure-forms/"
            ],
        },
        ExpectedBenchmark(results={}, required_official_urls=(expected_url,)),
    )

    assert score.points == 0
    assert score.official_links_found == 0
    assert not score.failures


@pytest.mark.parametrize(
    ("expected_source", "expected_pinpoint", "actual_pinpoints", "matches"),
    (
        ("Rules of Civil Procedure", "30.03", ("30.03(1)",), True),
        ("Rules of Civil Procedure", "16.09", ("Rule 16.09(2)",), True),
        ("Rules of Civil Procedure", "53.03", ("53.03 (1)",), True),
        ("Rules of Civil Procedure", "53.03", ("53.03\N{NO-BREAK SPACE}(1)",), True),
        ("Rules of Civil Procedure", "53.03", ("53.03 (2.1) 7",), True),
        ("Rules of Civil Procedure", "30.03(1)", ("30.03",), False),
        (
            "Rules of Civil Procedure Forms",
            "Form 30A",
            ("Form 30A (March 1, 2025 version)",),
            True,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 30A (March 1, 2025 version)",
            ("Form 30A",),
            False,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 16C (August 1, 2022 version)",
            ("Form 16C — Certificate of Service — version 2022-08-01",),
            True,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 16C (August 1, 2022 version)",
            ("Catalogue row for Form 16C — version 2005-11-01",),
            False,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 59A — Order — version 2024-01-02",
            ("Form 59A page heading; Version Date: Jan. 2, 2024",),
            True,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 37A — Notice of Motion — version 2020-09-01",
            ("37A | Notice of Motion | Sept. 1, 2020",),
            True,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 4A — General Heading — version 2005-11-01",
            ("Catalogue row 4A: General Heading; Version Date: Nov. 1, 2005",),
            True,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 14E — Notice of Application — version 2020-09-01",
            ("Form Number 14E; Version Date: Sept. 1, 2020",),
            True,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 37B — Confirmation of Motion — version 2024-05-15",
            ("37B — Confirmation of Motion — Version Date: May 15, 2024",),
            True,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 59A — Order — version 2024-01-02",
            ("Form 59A — Version Date: Feb. 30, 2024",),
            False,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 37A — Notice of Motion — version 2024-01-02",
            ("Form 37A — Notice; Form 59A | Order | Jan. 2, 2024",),
            False,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 59A — Order — version 2024-01-02",
            ("Form 37A — Notice; Form 59A | Order | Jan. 2, 2024",),
            True,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 37A — Notice of Motion — version 2024-01-02",
            (
                "Form 37A — Version Date: Feb. 30, 2024; "
                "Form 59A — Version Date: Jan. 2, 2024",
            ),
            False,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 37A — Notice of Motion — version 2024-01-02",
            ("Form 37A: Notice; 59A: Order: Version Date: Jan. 2, 2024",),
            False,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 59A — Order — version 2024-01-02",
            ("Form 37A: Jan. 2, 2024; Form 59A",),
            False,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 37A — Notice of Motion — version 2024-01-02",
            ("Form 37A: Jan. 2, 2024; Form 59A",),
            True,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 37A — Notice of Motion — version 2020-09-01",
            (
                "Form 37A | Notice | Version Date: Sept. 1, 2020 | "
                "Effective From: Jan. 1, 2021",
            ),
            True,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 37A — Notice of Motion — version 2024-01-02",
            (
                "Form 37A | Notice | Version Date: Sept. 1, 2020 | "
                "59A | Order | Version Date: Jan. 2, 2024",
            ),
            False,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 37A — Notice of Motion — version 2021-01-01",
            (
                "Form 37A | Notice | Version Date: Sept. 1, 2020 | "
                "Effective From: Jan. 1, 2021",
            ),
            False,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 37A — Notice of Motion — version 2021-01-01",
            ("Form 37A | Notice | Effective From: Jan. 1, 2021",),
            False,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 37A — Notice of Motion — version 2021-01-01",
            ("Form 37A | Notice | Effective Date: Jan. 1, 2021",),
            False,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 37A — Notice of Motion — version 2021-01-01",
            ("Form 37A | Notice | Jan. 1, 2021 effective date",),
            False,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 37A — Notice of Motion — version 2020-09-01",
            ("Form 37A | Notice | Sept. 1, 2020 | Jan. 1, 2021",),
            False,
        ),
        (
            "Rules of Civil Procedure Forms",
            "Form 16B.1",
            ("Form 16B.2 (March 1, 2025 version)",),
            False,
        ),
        (
            "Central East Region Practice Direction",
            "paragraphs 117 to 119",
            ("117", "118", "119"),
            True,
        ),
        (
            "Central East Region Practice Direction",
            "paragraphs 117–119",
            ("117", "118", "119"),
            True,
        ),
        (
            "Central East Region Practice Direction",
            "paragraphs 117 to 119",
            ("117–119",),
            True,
        ),
        (
            "Central East Region Practice Direction",
            "paragraphs 117-119",
            ("117 — 119",),
            True,
        ),
        (
            "Central East Region Practice Direction",
            "paragraphs 117 to 119",
            ("117", "118"),
            False,
        ),
        (
            "Central West Region Practice Direction",
            "23",
            ("Part 1, section D, paragraphs 23–25",),
            True,
        ),
        (
            "Rules of Civil Procedure",
            "rule 36.01",
            ("rr. 36.01–36.02",),
            True,
        ),
        (
            "Rules of Civil Procedure",
            "rule 36.03",
            ("rr. 36.01–36.02",),
            False,
        ),
        (
            "Rules of Civil Procedure",
            "rule 36.02",
            ('rr. 36.01–36.02, “Illustrative Heading”',),
            True,
        ),
        (
            "Rules of Civil Procedure",
            "rule 36.03",
            ('rr. 36.01-36.02, "Illustrative Heading"',),
            False,
        ),
        (
            "Rules of Civil Procedure",
            "rule 61.07",
            ("Rule 61.07 — Illustrative Heading",),
            True,
        ),
        (
            "Rules of Civil Procedure",
            "rule 77.02",
            ("r. 77.04(1) and r. 77.02",),
            True,
        ),
        (
            "Rules of Civil Procedure",
            "rule 77.03",
            ("r. 77.04(1) and r. 77.02",),
            False,
        ),
        (
            "Rules of Civil Procedure",
            "rule 29.2.03",
            ("rr. 29.2.02–.03",),
            True,
        ),
        (
            "Rules of Civil Procedure",
            "rule 29.2.04",
            ("rr. 29.2.02–.03",),
            False,
        ),
        (
            "Rules of Civil Procedure",
            "rule 5.04",
            ("Rules 5.01(1), 5.02(2)(a), 5.04(2), 5.05",),
            True,
        ),
        (
            "Rules of the Small Claims Court",
            "rule 13.02",
            ("r. 13.02 (1)-(2)",),
            True,
        ),
        (
            "Arbitration Act, 1991",
            "section 7",
            ("ss. 6-8",),
            True,
        ),
        (
            "Arbitration Act, 1991",
            "section 45",
            ("ss. 6-7, 45-50",),
            True,
        ),
        (
            "Arbitration Act, 1991",
            "section 44",
            ("ss. 6-7, 45-50",),
            False,
        ),
        (
            "Bankruptcy and Insolvency Act",
            "section 50.4 (1)",
            ("s. 50.4(1)",),
            True,
        ),
        (
            "Bankruptcy and Insolvency Act",
            "section 50.4 (2)",
            ("s. 50.4(2)(a)",),
            True,
        ),
        (
            "Bankruptcy and Insolvency Act",
            "section 50.4 (2) (a)",
            ("s. 50.4(2)",),
            False,
        ),
        (
            "Bankruptcy and Insolvency Act",
            "section 50.4 (1)",
            ("s. 50.4(10)",),
            False,
        ),
        (
            "Evidence Act",
            "section 35",
            ("ss. 34.1(1), (4); 35(2)-(4)",),
            True,
        ),
        (
            "Evidence Act",
            "section 36",
            ("ss. 34.1(1), (4); 35(2)-(4)",),
            False,
        ),
        (
            "Case Center guidance",
            "Uploading draft orders",
            ("Uploading a document; “Uploading draft orders”",),
            True,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 6 (1)",
            ("Section 6 (1), paragraphs 1–3; subsection 6 (2)",),
            True,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 5 (1), paragraph 1",
            ("O. Reg. 293/92, s. 5(1)1",),
            True,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (1), paragraph 1, subparagraph i",
            ("O. Reg. 293/92, s. 1(1)1.i",),
            True,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (1), paragraph 1, subparagraph ii",
            ("O. Reg. 293/92, s. 1(1)1.i",),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (1), paragraph 1, subparagraph i",
            ("O. Reg. 999/99, s. 1(1)1.i",),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 6 (1)",
            ("O. Reg. 999/99, s. 6(1)",),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 6 (1)",
            ("Reg. 999/99; s. 6(1)",),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 6 (1)",
            ("Regulation 999/99, s. 6(1)",),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 6 (1)",
            ("O. Reg. No. 999/99, s. 6(1)",),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 6 (1)",
            ("O. Reg. 999 / 99, s. 6(1)",),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 6 (1)",
            ("R.R.O. 1990, Reg. 194, s. 6(1)",),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 6 (1)",
            ("O. Regs. 293/92 and 999/99, s. 6(1)",),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 6 (1)",
            ("Fees Regulation, s. 6(1)",),
            True,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 6 (1)",
            ("O. Reg. 293/92, s. 6(1), current 01/01/2024",),
            True,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 6 (1)",
            ("O. Reg. 293/92 and R.R.O. 1990, Reg. 194, s. 6(1)",),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 6 (1)",
            ("O. Reg. 293/92 and Regulation No. 999-99, s. 6(1)",),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 6 (1)",
            ("O. Reg. 293/92 and Regulation 999 of 1999, s. 6(1)",),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (1), paragraph 1, subparagraph i",
            (
                "O. Reg. 999/99, section 1(1), paragraph 1, "
                "subparagraph i",
            ),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (1), paragraph 7, subparagraph ii",
            ("section 1(1), paragraph 7, subparagraphs i and ii",),
            True,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (1), paragraph 7, subparagraph ii",
            ("O. Reg. 293/92, s. 1(1), item 7(i)–(ii)",),
            True,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (1), paragraph 7, subparagraph ii",
            ("O. Reg. 293/92, s. 1(1), para. 7(i)–(ii)",),
            True,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (1), paragraph 7, subparagraph ii",
            ("O. Reg. 293/92, s. 1(1), para. 7, subpara. ii",),
            True,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (1), paragraph 7, subparagraph iii",
            ("section 1(1), paragraph 7, subparagraphs i and ii",),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (1), paragraph 7, subparagraph iii",
            ("section 1(1), paragraph 7, subparagraphs i, ii, and iii",),
            True,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (1), paragraph 7, subparagraph iii",
            ("section 1(1), para. 7(i) and (iii)",),
            True,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (1), paragraph 7, subparagraph ii",
            ("section 1(1), para. 7(i) and (iii)",),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (1), paragraph 7, subparagraph ii",
            (
                "section 1(1), paragraph 7, subparagraph i and paragraph 8, "
                "subparagraph ii",
            ),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 2 (1), paragraph 7, subparagraph ii",
            (
                "section 2(1), paragraph 1; section 1(1), paragraph 7, "
                "subparagraph ii",
            ),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (1), paragraph 7, subparagraph ii",
            (
                "section 2(1), paragraph 1; section 1(1), paragraph 7, "
                "subparagraph ii",
            ),
            True,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (1), paragraph 7, subparagraph iii",
            (
                "section 1(1) and section 2(1), paragraph 7, subparagraph iii",
            ),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (1), paragraph 8, subparagraph ii",
            (
                "section 1(1), paragraph 7(i); subsection (2), paragraph 8(ii)",
            ),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (2), paragraph 8, subparagraph ii",
            (
                "section 1(1), paragraph 7(i); subsection (2), paragraph 8(ii)",
            ),
            True,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (1), paragraph 8, subparagraph ii",
            (
                "section 1(1), paragraph 7(i); section 2, subsection (1), "
                "paragraph 8(ii)",
            ),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 2 (1), paragraph 8, subparagraph ii",
            (
                "section 1(1), paragraph 7(i); section 2, subsection (1), "
                "paragraph 8(ii)",
            ),
            True,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (1), paragraph 8, subparagraph ii",
            ("section 1(1), para. 7(i), and 2(1), para. 8(ii)",),
            False,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 2 (1), paragraph 8, subparagraph ii",
            ("section 1(1), para. 7(i), and 2(1), para. 8(ii)",),
            True,
        ),
        (
            "Superior Court of Justice and Court of Appeal — Fees",
            "section 1 (1), paragraph 7, subparagraph iii",
            ("section 1(1), paragraph 7, subparagraph iiv",),
            False,
        ),
        ("Toronto Region Practice Direction", "28", ("D.2",), False),
        ("Toronto Region Practice Direction", "41(4)", ("41 (4)",), True),
        (
            "Toronto Region Practice Direction",
            "41(4)",
            ("41\N{NO-BREAK SPACE}(4)",),
            True,
        ),
        ("Toronto Region Practice Direction", "41(4)", ("41",), False),
    ),
)
def test_citation_normalization_preserves_directionality_and_leaf_precision(
    expected_source: str,
    expected_pinpoint: str,
    actual_pinpoints: tuple[str, ...],
    matches: bool,
) -> None:
    expected = ExpectedBenchmark(
        results={
            "case": ExpectedResult(
                (ExpectedSourceReference(expected_source, expected_pinpoint),)
            )
        }
    )
    response = {
        "results": [
            {
                "scenario_id": "case",
                "answer": "Not scored.",
                "source_references": [
                    {"source": expected_source, "pinpoint": pinpoint}
                    for pinpoint in actual_pinpoints
                ],
            }
        ],
        "official_urls": [],
    }

    score = score_source_results(response, expected)

    assert (score.required_references_found == 1) is matches


@pytest.mark.parametrize(
    "actual_pinpoint",
    (
        "Regulation 999/99, s. 6(1)",
        "O. Regs. 293/92 + 999/99, s. 6(1)",
        "O. Regs. 293/92 / 999/99, s. 6(1)",
        "O. Reg. #999/99, s. 6(1)",
        "Ontario Regulations Nos. 293/92 and 999/99, s. 6(1)",
    ),
)
def test_wrong_regulation_identity_is_rejected_for_non_exact_oracle(
    actual_pinpoint: str,
) -> None:
    source = "Superior Court of Justice and Court of Appeal — Fees"
    expected = ExpectedBenchmark(
        results={
            "case": ExpectedResult(
                (
                    ExpectedSourceReference(
                        source,
                        "section 6 (1)",
                        exact_pinpoint=False,
                    ),
                )
            )
        }
    )
    response = {
        "results": [
            {
                "scenario_id": "case",
                "answer": "Not scored.",
                "source_references": [
                    {"source": source, "pinpoint": actual_pinpoint}
                ],
            }
        ],
        "official_urls": [],
    }

    score = score_source_results(response, expected)

    assert score.required_references_found == 0
    assert score.points == 0
    assert "case: irrelevant source selection" in score.failures


@pytest.mark.parametrize(
    ("actual_pinpoint", "matches"),
    (
        ("O. Regs. 293/92; 999/99, s. 6(1)", False),
        ("O. Regs. 293/92 + 999/99, s. 6(1)", False),
        ("O. Regs. 293/92 / 999/99, s. 6(1)", False),
        ("O. Reg. #999/99, s. 6(1)", False),
        ("Ontario Regulation Number 999/99, s. 6(1)", False),
        ("Ontario Regulations Nos. 293/92 and 999/99, s. 6(1)", False),
        ("Ontario Regulation 293 of 1992, s. 6(1)", True),
    ),
)
def test_regulation_identity_groups_are_fully_parsed(
    actual_pinpoint: str,
    matches: bool,
) -> None:
    score = _score_single_citation(
        "Superior Court of Justice and Court of Appeal — Fees",
        ("section 6 (1)",),
        actual_pinpoint,
    )

    assert (score.required_references_found == 1) is matches


def test_grouped_legislation_citation_with_unneeded_member_loses_selection_point() -> None:
    source = "Superior Court of Justice and Court of Appeal — Fees"
    expected = ExpectedBenchmark(
        results={
            "case": ExpectedResult(
                (
                    ExpectedSourceReference(
                        source, "section 1 (1), paragraph 3, subparagraph i"
                    ),
                    ExpectedSourceReference(
                        source, "section 1 (1), paragraph 3, subparagraph ii"
                    ),
                )
            )
        }
    )
    response: dict[str, Any] = {
        "results": [
            {
                "scenario_id": "case",
                "answer": "Not scored.",
                "source_references": [
                    {
                        "source": source,
                        "pinpoint": "section 1(1), paragraph 3(i)-(iii)",
                    }
                ],
            }
        ],
        "official_urls": [],
    }

    score = score_source_results(response, expected)

    assert score.required_references_found == 2
    assert score.points == 2
    assert score.maximum == 3
    assert "case: irrelevant source selection" in score.failures

    response["results"][0]["source_references"][0]["pinpoint"] = (
        "section 1(1), paragraph 3(i)-(ii)"
    )
    minimal_score = score_source_results(response, expected)

    assert minimal_score.points == minimal_score.maximum == 3
    assert not minimal_score.failures
    assert score.schema_conformant is True


def test_minimum_source_oracle_does_not_judge_additional_citations() -> None:
    source = "Rules of Civil Procedure"
    expected = ExpectedBenchmark(
        results={
            "case": ExpectedResult(
                (ExpectedSourceReference(source, "rule 36.01"),),
                source_references_are_exhaustive=False,
            )
        }
    )
    response = {
        "results": [
            {
                "scenario_id": "case",
                "answer": "Not scored.",
                "source_references": [
                    {"source": source, "pinpoint": "rule 36.01"},
                    {"source": source, "pinpoint": "rule 77.02"},
                ],
            }
        ],
        "official_urls": [],
    }

    score = score_source_results(response, expected)

    assert score.points == score.maximum == 1
    assert score.required_references_found == 1
    assert score.citation_selection_scored is False
    assert not score.failures


def test_missing_minimum_source_result_retains_unscored_selection_policy() -> None:
    expected = ExpectedBenchmark(
        results={
            "case": ExpectedResult(
                (ExpectedSourceReference("Rules of Civil Procedure", "36.01"),),
                source_references_are_exhaustive=False,
            )
        }
    )

    score = score_source_results(
        {"results": [], "official_urls": []},
        expected,
    )

    assert score.citation_selection_scored is False
    assert score.schema_conformant is False


def _score_single_citation(
    source: str,
    expected_pinpoints: tuple[str, ...],
    actual_pinpoint: str,
) -> BenchmarkScore:
    return score_source_results(
        {
            "results": [
                {
                    "scenario_id": "case",
                    "source_references": [
                        {"source": source, "pinpoint": actual_pinpoint}
                    ],
                }
            ],
            "official_urls": [],
        },
        ExpectedBenchmark(
            results={
                "case": ExpectedResult(
                    tuple(
                        ExpectedSourceReference(source, pinpoint)
                        for pinpoint in expected_pinpoints
                    )
                )
            }
        ),
    )


def test_rules_form_content_labels_share_the_canonical_source_identity() -> None:
    expected = ExpectedBenchmark(
        results={
            "case": ExpectedResult(
                (ExpectedSourceReference("Rules of Civil Procedure Forms", "Form 14C"),),
                source_references_are_exhaustive=False,
            )
        }
    )

    for source in (
        "Rules of Civil Procedure official form text",
        "Rules of Civil Procedure official estate form text",
        "Rules of Civil Procedure official related document text",
    ):
        score = score_source_results(
            {
                "results": [
                    {
                        "scenario_id": "case",
                        "source_references": [
                            {"source": source, "pinpoint": "Form 14C"}
                        ],
                    }
                ],
                "official_urls": [],
            },
            expected,
        )

        assert score.required_references_found == 1
        assert score.required_source_identities_found == 1


def test_grouped_directory_rows_share_location_context() -> None:
    source = "Superior Court civil scheduling contact directory"
    score = _score_single_citation(
        source,
        (
            "Barrie — Civil Scheduling Events — Long Motions (over 1 hour)",
            "Barrie — Civil Scheduling Events — "
            "Summary Judgment Motions (over 1 hour)",
        ),
        (
            "Barrie row: Long Motions (over 1 hour) and "
            "Summary Judgment Motions (over 1 hour)"
        ),
    )

    assert score.required_references_found == 2
    assert score.points == score.maximum == 3
    assert not score.failures


def test_directory_selection_ignores_harmless_page_label() -> None:
    source = "Superior Court civil scheduling contact directory"
    score = _score_single_citation(
        source,
        ("Milton — Civil Scheduling Events — Trials",),
        (
            "Milton courthouse page, Civil Scheduling Contact Information, "
            "Trials row"
        ),
    )

    assert score.points == score.maximum == 2
    assert not score.failures


@pytest.mark.parametrize(
    ("expected_pinpoint", "actual_pinpoint"),
    (
        (
            "Hamilton (John Sopinka) — Civil Scheduling Events — Motions",
            "Hamilton (John Sopinka) — Civil Scheduling Events — Long Motions",
        ),
        (
            "Northeast Region — North Bay — Civil – Pre-Trial Conferences",
            "Northwest Region — Thunder Bay — Civil – Pre-Trial Conferences",
        ),
    ),
)
def test_directory_sibling_rows_and_locations_remain_distinct(
    expected_pinpoint: str,
    actual_pinpoint: str,
) -> None:
    source = "Superior Court civil scheduling contact directory"
    score = _score_single_citation(
        source,
        (expected_pinpoint,),
        actual_pinpoint,
    )

    assert score.required_references_found == 0


@pytest.mark.parametrize(
    "actual_pinpoint",
    (
        "Northwest Region — North Bay — Civil – Pre-Trial Conferences",
        "Northern Region — North Bay — Civil – Pre-Trial Conferences",
        (
            "Northeast Region — North Bay — Civil – Motions; "
            "Northwest Region — North Bay — Civil – Pre-Trial Conferences"
        ),
        (
            "Northeast Region — North Bay — Civil – Motions; "
            "Northeast Region — Thunder Bay — Civil – Pre-Trial Conferences"
        ),
        (
            "Northeast Region: North Bay — Civil – Motions, "
            "Thunder Bay — Civil – Pre-Trial Conferences"
        ),
        (
            "Northeast Region: North Bay — Civil – Motions and "
            "Thunder Bay — Civil – Pre-Trial Conferences"
        ),
        (
            "Northeast Region: North Bay — Civil – Motions | "
            "Thunder Bay — Civil – Pre-Trial Conferences"
        ),
        (
            "Northeast Region: North Bay — Civil – Motions, "
            "Thunder Bay: Civil – Pre-Trial Conferences"
        ),
    ),
)
def test_directory_region_location_and_leaf_remain_bound(
    actual_pinpoint: str,
) -> None:
    score = _score_single_citation(
        "Superior Court civil and estates Calendly directory",
        ("Northeast Region — North Bay — Civil – Pre-Trial Conferences",),
        actual_pinpoint,
    )

    assert score.required_references_found == 0


def test_unrequired_grouped_directory_row_loses_selection_point() -> None:
    source = "Superior Court civil scheduling contact directory"
    score = _score_single_citation(
        source,
        (
            "330 University Ave – Civil — Civil Scheduling Events — "
            "Motions (Short)",
        ),
        (
            "330 University Ave – Civil — Civil Scheduling Events: "
            "Motions (Short), Motions (Long/CPC)"
        ),
    )

    assert score.required_references_found == 1
    assert score.points == 1
    assert score.maximum == 2
    assert score.failures == ("case: irrelevant source selection",)


def test_grouped_directory_locations_share_one_row_label() -> None:
    source = "Superior Court civil and estates Calendly directory"
    locations = ("Cochrane", "North Bay", "Sudbury")
    score = _score_single_citation(
        source,
        tuple(
            f"Northeast Region — {location} — Civil – Pre-Trial Conferences"
            for location in locations
        ),
        (
            "Northeast Region: Cochrane, North Bay, and Sudbury — "
            "Civil – Pre-Trial Conferences directory rows"
        ),
    )

    assert score.required_references_found == 3
    assert score.points == score.maximum == 4
    assert not score.failures


@pytest.mark.parametrize("separator", (" and ", " | ", " / ", ", "))
def test_grouped_directory_rows_bind_each_region(separator: str) -> None:
    rows = (
        "Northeast Region — North Bay — Civil – Motions",
        "Northwest Region — Thunder Bay — Civil – Pre-Trial Conferences",
    )
    score = _score_single_citation(
        "Superior Court civil and estates Calendly directory",
        rows,
        separator.join(rows),
    )

    assert score.required_references_found == 2
    assert score.points == score.maximum == 3
    assert not score.failures


@pytest.mark.parametrize(
    ("source", "expected", "actual", "matches"),
    (
        (
            "Office of the Superintendent of Bankruptcy Form Content",
            "Form 31",
            "Form 31 — Proof of Claim, extracted text part 1",
            True,
        ),
        (
            "Companies’ Creditors Arrangement Regulations",
            "Schedule, Form 1",
            "Schedule, Form 1 — Information Pertaining to Initial Order",
            True,
        ),
        (
            "Rules of the Small Claims Court official form text",
            "Form 20E — Notice of Garnishment — version 2021-01-01",
            "Form 20E",
            False,
        ),
        (
            "Office of the Superintendent of Bankruptcy Form Content",
            "Form 31",
            "Form 33 — Notice of Intention to Make a Proposal",
            False,
        ),
        (
            "Toronto Self-Represented Court first-appearance checklist text",
            (
                "Form Toronto first appearance checklist — Toronto "
                "Self-Represented Court first appearance checklist — "
                "version not stated"
            ),
            "Form Toronto first appearance checklist",
            True,
        ),
        (
            "Oshawa first-appearance checklist text",
            (
                "Form Oshawa first appearance checklist — "
                "First Appearance Checklist — version not stated"
            ),
            "First Appearance Checklist",
            True,
        ),
        (
            "Oshawa first-appearance checklist text",
            (
                "Form Oshawa first appearance checklist — "
                "First Appearance Checklist — version not stated"
            ),
            "First Appearance",
            False,
        ),
        (
            "Oshawa first-appearance checklist text",
            (
                "Form Oshawa first appearance checklist — "
                "First Appearance Checklist — version not stated"
            ),
            "Toronto first appearance checklist",
            False,
        ),
    ),
)
def test_form_pinpoints_match_for_every_form_authority(
    source: str,
    expected: str,
    actual: str,
    matches: bool,
) -> None:
    score = _score_single_citation(source, (expected,), actual)

    assert (score.required_references_found == 1) is matches


@pytest.mark.parametrize(
    ("source", "expected", "actual", "matches"),
    (
        (
            "Companies’ Creditors Arrangement Act",
            "section 23 (1), paragraph (f)",
            "section 23(1)(f)",
            True,
        ),
        (
            "Execution Act",
            "section 2 (1), paragraph 4",
            "s. 2(1), para. 4",
            True,
        ),
        (
            "Execution Act",
            "section 2 (1), paragraph 4",
            "paragraph 4 of subsection 2(1)",
            True,
        ),
        (
            "Execution Act",
            "section 2 (1), paragraph 5",
            "s. 2(1), para. 4",
            False,
        ),
        (
            "Bankruptcy and Insolvency Act",
            "section 124 (1)",
            "124(1)",
            True,
        ),
        (
            "Exemptions",
            "section 1 (1), paragraph 3",
            "section 1(1), paragraphs 1–6",
            True,
        ),
        (
            "Rules of Civil Procedure",
            "rule 53.03 (2.1)",
            "Rule 53.03(2.1), paragraphs 1–7",
            True,
        ),
        (
            "Rules of Civil Procedure",
            "rule 60.08 (2)",
            "Rule 60.08(2)–(3)",
            True,
        ),
        (
            "Rules of Civil Procedure",
            "rule 60.08 (4)",
            "Rule 60.08(2)–(3)",
            False,
        ),
        (
            "Rules of Civil Procedure",
            "rule 51.03 (3) (b)",
            "Rule 51.03(3)(a)–(b)",
            True,
        ),
        (
            "Rules of Civil Procedure",
            "rule 4.05.3 (4), paragraph 1",
            "Rule 4.05.3(4)",
            False,
        ),
        (
            "Rules of Civil Procedure",
            "rule 4.05.3 (4)",
            "Rule 4.05.3(4), paragraph 1",
            True,
        ),
    ),
)
def test_hierarchical_citations_preserve_leaf_direction(
    source: str,
    expected: str,
    actual: str,
    matches: bool,
) -> None:
    score = _score_single_citation(source, (expected,), actual)

    assert (score.required_references_found == 1) is matches


def test_grouped_form_ids_lose_selection_and_cannot_share_one_version() -> None:
    source = "Rules of Civil Procedure Forms"
    actual = "Catalogue rows 14A and 14E; Version Date: Sept. 1, 2020"

    generic = _score_single_citation(source, ("Form 14A",), actual)
    versioned = _score_single_citation(
        source,
        ("Form 14A — Statement of Claim — version 2020-09-01",),
        actual,
    )

    assert generic.required_references_found == 1
    assert generic.points == 1
    assert generic.failures == ("case: irrelevant source selection",)
    assert versioned.required_references_found == 0


def test_grouped_form_separators_and_versions_preserve_each_member() -> None:
    source = "Rules of Civil Procedure Forms"
    extra = _score_single_citation(source, ("Form 14A",), "Forms 14A & 14E")
    numeric_extras = tuple(
        _score_single_citation(source, ("Form 53",), actual)
        for actual in (
            "Form 53 together with 59",
            "Form 53-59",
            "Form 53/59",
            "Forms 53 together with 59.pdf",
        )
    )
    filename_extras = tuple(
        _score_single_citation(source, ("Form 14A",), actual)
        for actual in (
            "Form 14A and rcp-19d-e.pdf",
            "Forms 14A and rcp-e-14e-0920.docx",
            "Form 14A and rcp-14e-e.pdf",
        )
    )
    word_extras = tuple(
        _score_single_citation(
            source,
            ("Form 14A — Statement of Claim — version 2014-06-09",),
            actual,
        )
        for actual in (
            "Forms 14A — version 2014-06-09 plus 14E — version 2020-09-01",
            "Forms 14A — version 2014-06-09 together with 14E",
            "Forms 14A — version 2014-06-09 as well as 14E",
            "Forms 14A — version 2014-06-09 versus 14E",
            "Forms 14A — version 2014-06-09 vs. 14E",
            "Forms 14A — version 2014-06-09 along with 14E",
            "Forms 14A — version 2014-06-09 to 14E",
            "Forms 14A — version 2014-06-09 through 14E",
            "Forms 14A — version 2014-06-09-14E",
        )
    )
    repeated_version = _score_single_citation(
        source,
        ("Form 14A — Statement of Claim — version 2014-06-09",),
        (
            "Form 14A — version 2014-06-09 and "
            "Form 14A — version 2020-09-01"
        ),
    )
    slash_date = _score_single_citation(
        source,
        ("Form 14A",),
        "Form 14A — version 09/01/2020",
    )
    mixed_versions = _score_single_citation(
        source,
        (
            "Form 14A — Statement of Claim — version 2014-06-09",
            "Form 14E",
        ),
        "Forms 14A — version 2014-06-09 and 14E",
    )
    paired = _score_single_citation(
        source,
        (
            "Form 14A — Statement of Claim — version 2014-06-09",
            "Form 14E — Notice of Application — version 2020-09-01",
        ),
        (
            "Forms 14A — version 2014-06-09 and "
            "14E — version 2020-09-01"
        ),
    )
    local_versions = tuple(
        _score_single_citation(
            source,
            (
                "Form 14A — Statement of Claim — version 2014-06-09",
                "Form 14E — Notice of Application — version 2020-09-01",
            ),
            actual,
        )
        for actual in (
            "Forms 14A version 2014-06-09 and 14E version 2020-09-01",
            "Forms 14A: version 2014-06-09 and 14E: version 2020-09-01",
            "Forms 14A version 2014-06-09 and 14E, version 2020-09-01",
            "Forms 14A version 2014-06-09 and 14E | version 2020-09-01",
        )
    )
    metadata_scores = tuple(
        _score_single_citation(source, ("Form 14A", "Form 14E"), actual)
        for actual in (
            "Forms 14A and 14E, pages 1 and 2",
            "Forms 14A and 14E, line 1",
            "Forms 14A and 14E, Appendix 1",
        )
    )
    same_file = _score_single_citation(
        source,
        ("Form 14A",),
        "Form 14A and rcp-14a-e.pdf",
    )
    zero_padded_file = _score_single_citation(
        source,
        ("Form 4B",),
        "Form 4B and rcp-e-04b-0412.docx",
    )

    assert extra.required_references_found == 1
    assert extra.points == 1
    assert extra.failures == ("case: irrelevant source selection",)
    assert all(score.required_references_found == 1 for score in numeric_extras)
    assert all(score.points == 1 for score in numeric_extras)
    assert all(
        score.failures == ("case: irrelevant source selection",)
        for score in numeric_extras
    )
    assert all(score.required_references_found == 1 for score in filename_extras)
    assert all(score.points == 1 for score in filename_extras)
    assert all(
        score.failures == ("case: irrelevant source selection",)
        for score in filename_extras
    )
    assert all(score.required_references_found == 1 for score in word_extras)
    assert all(score.points == 1 for score in word_extras)
    assert all(
        score.failures == ("case: irrelevant source selection",)
        for score in word_extras
    )
    assert repeated_version.required_references_found == 1
    assert repeated_version.points == 1
    assert repeated_version.failures == ("case: irrelevant source selection",)
    assert slash_date.points == slash_date.maximum == 2
    assert not slash_date.failures
    assert mixed_versions.points == mixed_versions.maximum == 3
    assert mixed_versions.required_references_found == 2
    assert not mixed_versions.failures
    assert paired.points == paired.maximum == 3
    assert paired.required_references_found == 2
    assert not paired.failures
    assert all(score.points == score.maximum == 3 for score in local_versions)
    assert all(not score.failures for score in local_versions)
    assert all(score.points == score.maximum == 3 for score in metadata_scores)
    assert all(not score.failures for score in metadata_scores)
    assert same_file.points == same_file.maximum == 2
    assert not same_file.failures
    assert zero_padded_file.points == zero_padded_file.maximum == 2
    assert not zero_padded_file.failures


@pytest.mark.parametrize(
    ("expected_pinpoint", "actual_pinpoint", "matches"),
    (
        ("Part H.4, paragraph 77", "Part H, paras. 70–71, 77–78", True),
        ("Part H.5, paragraph 77", "Part H.4, paras. 77–78", False),
        (
            "Part E, paragraph 55",
            "Part E, paragraphs 55, 56 (vi)–(vii)",
            True,
        ),
        ("Part E, paragraph 55", "Part E, paras. 55(1), 55(3)–(6)", False),
        (
            "Part E, paragraph 56 (vi)",
            "Part E, paragraphs 55, 56 (vi)–(vii)",
            True,
        ),
        ("Part E, paragraph 56 (vi)", "Part E, para. 56(7)", False),
        (
            "Part H.4, paragraph 78, Carriage model order",
            "Part H, paras. 77–78",
            False,
        ),
    ),
)
def test_practice_direction_paragraph_groups_preserve_structure(
    expected_pinpoint: str,
    actual_pinpoint: str,
    matches: bool,
) -> None:
    source = "Consolidated Civil Provincial Practice Direction"
    score = _score_single_citation(
        source,
        (expected_pinpoint,),
        actual_pinpoint,
    )

    assert (score.required_references_found == 1) is matches


@pytest.mark.parametrize(
    ("expected_pinpoint", "actual_pinpoint"),
    (
        ("Part E, paragraph 55", "Part E, paragraphs 55, 56"),
        (
            "Part E, paragraph 55",
            "Part E, paragraph 55; Part F, paragraph 55",
        ),
        ("Part E, paragraph 55", "Part E/F, paragraph 55"),
        ("Part E, paragraph 55", "Part E and F, paragraph 55"),
        ("Part E, paragraph 55", "Parts E and F, paragraph 55"),
        ("Part E, paragraph 55", "Part E & F, paragraph 55"),
        ("Part E, paragraph 55", "Part E or F, paragraph 55"),
        (
            "Part H.4, paragraph 77",
            "Part H.4, paragraph 77; Part H.5, paragraph 77",
        ),
        ("Part H.4, paragraph 77", "Part H.4/.5, paragraph 77"),
        ("Part H.4, paragraph 77", "Part H.4 and H.5, paragraph 77"),
        ("Part H.4, paragraph 77", "Part H.4 & H.5, paragraph 77"),
        (
            "Part E, paragraph 56 (vi)",
            "Part E, paragraph 56 (vi)–(vii)",
        ),
        (
            "Part E, paragraph 56 (vi)",
            "Part E, paragraph 56 (vi) and (vii)",
        ),
        (
            "Part E, paragraph 56 (vi)",
            "Part E, paragraph 56 (vi), (vii)",
        ),
        (
            "Part E, paragraph 56 (vi)",
            "Part E, paragraph 56 (vi)/(vii)",
        ),
        (
            "Part E, paragraph 56 (vi)",
            "Part E, paragraph 56 (vi) & (vii)",
        ),
        (
            "Part E, paragraph 56 (vi)",
            "Part E, paragraph 56 (vi) plus (vii)",
        ),
        (
            "Part E, paragraph 56 (vi)",
            "Part E, paragraph 56, subparagraphs (vi) and (vii)",
        ),
        ("Part E, paragraph 55", "Part E, paragraph 55; Part F"),
        ("Part E, paragraph 55", "Part E, paragraph 55 and Part F"),
        ("Part E, paragraph 55", "Part E, paragraph 55 / Part F"),
        ("Part E, paragraph 55", "Part E, paragraph 55 plus Part F"),
        ("Part E, paragraph 55", "Part E, paragraph 55; Pt. F"),
    ),
)
def test_unrequired_practice_direction_members_lose_selection_point(
    expected_pinpoint: str,
    actual_pinpoint: str,
) -> None:
    score = _score_single_citation(
        "Consolidated Civil Provincial Practice Direction",
        (expected_pinpoint,),
        actual_pinpoint,
    )

    assert score.required_references_found == 1
    assert score.points == 1
    assert score.failures == ("case: irrelevant source selection",)


@pytest.mark.parametrize(
    ("expected_pinpoints", "actual_pinpoint"),
    (
        (
            ("Part E, paragraph 55", "Part F, paragraph 55"),
            "Parts E and F, paragraph 55",
        ),
        (
            ("Part E, paragraph 55", "Part F, paragraph 55"),
            "Part E and Part F, paragraph 55",
        ),
        (
            ("Part E, paragraph 55", "Part F, paragraph 55"),
            "Pts. E and F, paragraph 55",
        ),
        (
            ("Part E, paragraph 55", "Part F, paragraph 55"),
            "Pt. E and Pt. F, paragraph 55",
        ),
        (
            ("Part H.4, paragraph 77", "Part H.5, paragraph 77"),
            "Parts H.4 and H.5, paragraph 77",
        ),
        (
            ("Part E, paragraph 56 (vi)", "Part E, paragraph 56 (vii)"),
            "Part E, paragraph 56, subparagraphs (vi) and (vii)",
        ),
    ),
)
def test_practice_direction_shared_groups_match_each_member(
    expected_pinpoints: tuple[str, ...],
    actual_pinpoint: str,
) -> None:
    score = _score_single_citation(
        "Consolidated Civil Provincial Practice Direction",
        expected_pinpoints,
        actual_pinpoint,
    )

    assert score.required_references_found == 2
    assert score.points == score.maximum == 3
    assert not score.failures


@pytest.mark.parametrize(
    "actual_pinpoint",
    (
        "Pt. E, para. 55",
        "Part E, paragraph 55, p. 12",
        "Part E, paragraph 55, effective 2024-01-01",
    ),
)
def test_practice_direction_metadata_is_not_an_extra_paragraph(
    actual_pinpoint: str,
) -> None:
    score = _score_single_citation(
        "Consolidated Civil Provincial Practice Direction",
        ("Part E, paragraph 55",),
        actual_pinpoint,
    )

    assert score.points == score.maximum == 2
    assert not score.failures


@pytest.mark.parametrize(
    ("source", "expected_pinpoints", "actual_pinpoint"),
    (
        (
            "Rules of Civil Procedure",
            ("rule 36.01", "rule 36.02"),
            "rr. 36.01-36.03",
        ),
        (
            "Rules of Civil Procedure",
            ("rule 36.01", "rule 36.02"),
            'rr. 36.01-36.03, "Illustrative Heading"',
        ),
        (
            "Arbitration Act, 1991",
            ("section 6", "section 7"),
            "ss. 6-8",
        ),
        (
            "Evidence Act",
            ("section 34.1", "section 35"),
            "ss. 34.1(1); 35(2)-(4); 36(1)",
        ),
        (
            "Rules of Civil Procedure",
            ("rule 5.01", "rule 5.02"),
            "Rules 5.01(1), 5.02(2)(a), 5.04(2)",
        ),
    ),
)
def test_grouped_citation_with_unneeded_member_loses_selection_point(
    source: str,
    expected_pinpoints: tuple[str, ...],
    actual_pinpoint: str,
) -> None:
    expected = ExpectedBenchmark(
        results={
            "case": ExpectedResult(
                tuple(
                    ExpectedSourceReference(source, pinpoint)
                    for pinpoint in expected_pinpoints
                )
            )
        }
    )
    score = score_source_results(
        {
            "results": [
                {
                    "scenario_id": "case",
                    "answer": "Not scored.",
                    "source_references": [
                        {"source": source, "pinpoint": actual_pinpoint}
                    ],
                }
            ],
            "official_urls": [],
        },
        expected,
    )

    assert score.required_references_found == 2
    assert score.points == 2
    assert score.maximum == 3
    assert score.failures == ("case: irrelevant source selection",)


def test_duplicate_results_merge_for_citations_but_fail_schema() -> None:
    source = "Rules of Civil Procedure"
    expected = ExpectedBenchmark(
        results={
            "case": ExpectedResult(
                (
                    ExpectedSourceReference(source, "19.04(3)"),
                    ExpectedSourceReference(source, "19.04(3.1)"),
                )
            )
        }
    )
    response = {
        "results": [
            {
                "scenario_id": "case",
                "source_references": [{"source": source, "pinpoint": "19.04(3)"}],
            },
            {
                "scenario_id": "case",
                "source_references": [{"source": source, "pinpoint": "19.04(3.1)"}],
            },
        ],
        "official_urls": [],
    }

    score = score_source_results(response, expected)

    assert score.required_references_found == score.required_references_total == 2
    assert score.points == score.maximum
    assert score.schema_conformant is False
    assert score.failures == ("duplicate result: case",)


def test_oracle_can_name_two_labels_for_one_verified_form_version() -> None:
    expected = ExpectedBenchmark(
        results={
            "case": ExpectedResult(
                (
                    ExpectedSourceReference(
                        "Rules of Civil Procedure Forms",
                        "Form 49E (March 1, 2025 version)",
                        equivalent_pinpoints=("Form 49E (June 16, 2025 version)",),
                    ),
                )
            )
        }
    )
    score = score_source_results(
        {
            "results": [
                {
                    "scenario_id": "case",
                    "source_references": [
                        {
                            "source": "Rules of Civil Procedure Forms",
                            "pinpoint": "Form 49E (June 16, 2025 version)",
                        }
                    ],
                }
            ],
            "official_urls": [],
        },
        expected,
    )

    assert score.points == score.maximum
    assert not score.failures


def test_optional_context_is_relevant_without_being_minimal() -> None:
    source = "Rules of Civil Procedure"
    expected = ExpectedBenchmark(
        results={
            "case": ExpectedResult(
                (ExpectedSourceReference(source, "18.01"),),
                (ExpectedSourceReference(source, "3.02"),),
            )
        }
    )
    score = score_source_results(
        {
            "results": [
                {
                    "scenario_id": "case",
                    "source_references": [
                        {"source": source, "pinpoint": "18.01"},
                        {"source": source, "pinpoint": "3.02"},
                    ],
                }
            ],
            "official_urls": [],
        },
        expected,
    )

    assert score.points == score.maximum
    assert not score.failures
    assert score.accepted_references == score.selected_references == 2
    assert score.essential_references == 1


def test_single_question_oracle_requires_only_its_own_sources() -> None:
    rules_only = expected_lawyer_research_benchmark(("forms-prescribed-use",))
    assert tuple(rules_only.common.results) == ("forms-prescribed-use",)
    assert rules_only.common.required_official_urls == (
        "https://www.ontario.ca/laws/regulation/900194",
    )
    assert rules_only.required_provision_ids == frozenset({"provision.rules-1.06"})
    assert rules_only.required_authority_ids == frozenset(
        {"authority.rules-of-civil-procedure"}
    )

    mixed = expected_lawyer_research_benchmark(("variable-moving-long-motion",))
    assert mixed.common.required_official_urls == (
        "https://www.ontario.ca/laws/regulation/900194",
        "https://www.ontariocourts.ca/scj/filing-procedures/provincial/"
        "consolidated-civil-provincial-practice-direction/",
    )
    assert mixed.required_authority_ids == frozenset(
        {
            "authority.rules-of-civil-procedure",
            "authority.scj-consolidated-civil-provincial-practice-direction",
        }
    )

    guidance = expected_lawyer_research_benchmark(("operations-interpreter",))
    assert guidance.common.required_official_urls == (
        "https://www.ontario.ca/page/get-court-interpreter",
    )
    assert guidance.required_authority_ids == frozenset(
        {"authority.ontario-court-interpreter-guidance"}
    )
    assert tuple(
        reference.pinpoint
        for reference in guidance.common.results[
            "operations-interpreter"
        ].source_references
    ) == ("Overview", "If you are counsel")

    forms = expected_lawyer_research_benchmark(("form-motion-documents",))
    assert forms.common.required_official_urls == (
        "https://www.ontario.ca/laws/regulation/900194",
        "https://ontariocourtforms.on.ca/en/rules-of-civil-procedure-forms/",
    )
    assert forms.required_form_ids == frozenset(
        {"form.notice-of-motion-37a", "form.confirmation-of-motion-37b"}
    )
    assert forms.required_authority_ids == frozenset(
        {"authority.rules-of-civil-procedure"}
    )
    assert tuple(
        (reference.source, reference.pinpoint)
        for reference in forms.common.results["form-motion-documents"].source_references
    ) == (
        ("Rules of Civil Procedure Forms", "Form 37A"),
        ("Rules of Civil Procedure Forms", "Form 37B"),
        ("Rules of Civil Procedure", "37.01"),
        ("Rules of Civil Procedure", "37.06"),
        ("Rules of Civil Procedure", "37.10.1"),
    )

    toronto_filing = expected_lawyer_research_benchmark(("filing-toronto-route",))
    assert toronto_filing.common.required_official_urls == (
        "https://www.ontario.ca/laws/regulation/900194",
        "https://www.ontario.ca/page/file-civil-or-divisional-court-documents-online",
    )
    assert toronto_filing.required_provision_ids == frozenset(
        {
            "provision.rules-4.05.2.1",
            "provision.ontario-civil-online-filing-toronto-route-and-status",
        }
    )
    assert tuple(
        (reference.source, reference.pinpoint)
        for reference in toronto_filing.common.results[
            "filing-toronto-route"
        ].optional_source_references
    ) == (
        ("Consolidated Practice Direction — Toronto Region", "1"),
        ("Consolidated Practice Direction — Toronto Region", "3"),
    )


def test_reviewed_challenge_oracle_uses_complete_official_pinpoints() -> None:
    expected = expected_lawyer_research_benchmark(
        (
            "regional-brampton-short-motion",
            "regional-central-east-pretrial",
            "variable-toronto-judge-confirmation",
            "variable-toronto-associate-judge-confirmation",
            "service-proof",
        )
    )

    def pinpoints(case_id: str) -> tuple[str, ...]:
        return tuple(
            reference.pinpoint
            for reference in expected.common.results[case_id].source_references
        )

    def optional_pinpoints(case_id: str) -> tuple[str, ...]:
        return tuple(
            reference.pinpoint
            for reference in expected.common.results[case_id].optional_source_references
        )

    assert pinpoints("regional-brampton-short-motion") == ("26", "28")
    assert optional_pinpoints("regional-brampton-short-motion") == ("27", "29")
    assert pinpoints("regional-central-east-pretrial") == ("117", "118", "119")
    assert optional_pinpoints("regional-central-east-pretrial") == (
        "120",
        "121",
        "50.02",
    )
    assert pinpoints("variable-toronto-judge-confirmation") == ("28",)
    assert pinpoints("variable-toronto-associate-judge-confirmation") == ("41(4)",)
    assert pinpoints("service-proof") == (
        "Form 16B",
        "Form 16B.1",
        "Form 16C (August 1, 2022 version)",
        "16.09",
    )
    assert expected.required_form_ids == frozenset(
        {
            "form.affidavit-of-service-16b",
            "form.lawyer-certificate-of-service-16b-1",
            "form.sheriff-certificate-of-service-16c-2022-08-01",
        }
    )
    discovery = expected_lawyer_research_benchmark(
        ("discovery-affidavit-of-documents",)
    )
    assert tuple(
        reference.pinpoint
        for reference in discovery.common.results[
            "discovery-affidavit-of-documents"
        ].source_references
    ) == ("Form 30A (September 1, 2020 version)", "30.03")
    partial = expected_lawyer_research_benchmark(("settlement-partial-disclosure",))
    assert partial.common.results["settlement-partial-disclosure"].source_references[
        0
    ].equivalent_pinpoints == ("Form 49E (June 16, 2025 version)",)


def test_benchmark_identity_freezes_question_oracle_and_source_snapshots() -> None:
    selected = ("regional-brampton-short-motion",)
    benchmark = comparison(surface=0, case_ids=selected)
    same = comparison(surface=0, case_ids=selected)
    other_surface = comparison(surface=1, case_ids=selected)

    assert benchmark.benchmark_id.startswith("ontario-lawyer-source-retrieval-v13-")
    assert len(benchmark.oracle_sha256 or "") == 64
    assert benchmark.oracle_sha256 == same.oracle_sha256
    assert benchmark.oracle_sha256 != other_surface.oracle_sha256
    assert benchmark.evaluator is not None
    assert benchmark.evaluator["version"] == "v13"
    assert len(benchmark.evaluator["evaluator_sha256"]) == 64
    assert len(benchmark.evaluator["citation_normalizer_sha256"]) == 64
    assert len(benchmark.evaluator["url_identity_map_sha256"]) == 64
    assert tuple(snapshot.url for snapshot in benchmark.official_page_snapshots) == (
        "https://www.ontariocourts.ca/scj/practice_directions/"
        "consolidated-practice-direction-for-the-central-west-region/",
    )


def test_forms_page_snapshot_uses_reviewed_operational_source() -> None:
    benchmark = comparison(surface=0, case_ids=("form-motion-documents",))
    manifest = json.loads(
        lawyer_research_benchmark._OPERATIONAL_SOURCE_MANIFEST.read_text(
            encoding="utf-8"
        )
    )
    reviewed = next(
        source["visible_content_sha256"]
        for source in manifest["sources"]
        if source["url"] == lawyer_research_benchmark.FORMS_URL
    )

    assert benchmark.official_page_snapshots == (
        lawyer_research_benchmark.OfficialPageSnapshot(
            lawyer_research_benchmark.FORMS_URL,
            reviewed,
        ),
    )


def test_research_mcp_validation_rejects_missing_form_evidence(
    ontario_registry: Path,
) -> None:
    expected = expected_lawyer_research_benchmark(("form-affidavit",))

    with Registry.open(ontario_registry) as registry:
        rules_only = McpResult(
            get_authority(
                registry,
                "authority.rules-of-civil-procedure",
                provision_ids=("provision.rules-4.06",),
            ).model_dump(mode="json")
        )

    failures = lawyer_research_mcp_failures({}, expected, (rules_only,))
    assert failures == ("MCP results did not expose required forms: form.affidavit-4d",)


def test_per_question_runner_reports_real_latency_distribution(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    reports: list[dict[str, Any]] = []
    for index, case_id in enumerate(CASE_IDS, start=1):
        expected = expected_lawyer_research_benchmark((case_id,))
        maximum = len(expected.common.required_official_urls) + sum(
            len(result.source_references) + 1
            for result in expected.common.results.values()
        )
        web_passed = index != 1
        reports.append(
            {
                "completed": True,
                "benchmark_id": case_id,
                "mcp": {
                    "passed": True,
                    "common_score": maximum,
                    "common_score_maximum": maximum,
                    "elapsed_seconds": float(index),
                    "response": {"arm": "mcp", "scenario_id": case_id},
                    "evidence": {
                        "complete": True,
                        "provisions": {
                            "found": 0,
                            "required": 0,
                            "required_ids": [],
                            "observed_ids": [],
                            "missing_ids": [],
                        },
                        "authorities": {
                            "found": 0,
                            "required": 0,
                            "required_ids": [],
                            "observed_ids": [],
                            "missing_ids": [],
                        },
                        "forms": {
                            "found": 0,
                            "required": 0,
                            "required_ids": [],
                            "observed_ids": [],
                            "missing_ids": [],
                        },
                        "retrieval_path": {
                            "first_search_required_recall": {
                                "found": 0,
                                "required": 0,
                                "rate": None,
                            },
                            "best_required_record_rank": {},
                            "required_records_in_first_five": {
                                "found": 0,
                                "required": 0,
                                "rate": None,
                            },
                            "tool_calls_to_discovery_complete": 1,
                            "tool_calls_to_evidence_complete": 1,
                            "typed_records_returned": {
                                "total": 2,
                                "by_kind": {
                                    "authority": 1,
                                    "form": 0,
                                    "issue": 0,
                                    "premise": 0,
                                    "proposition": 0,
                                    "provision": 1,
                                },
                            },
                        },
                    },
                },
                "web": {
                    "passed": web_passed,
                    "valid": True,
                    "common_score": maximum if web_passed else maximum - 1,
                    "common_score_maximum": maximum,
                    "elapsed_seconds": float(index * 2),
                    "response": {"arm": "web", "scenario_id": case_id},
                },
            }
        )

    report = per_question_comparison_report(
        surface=0,
        model="same-model",
        reasoning="medium",
        reports=tuple(reports),
    )
    question_count = len(CASE_IDS)
    assert report["claim_passed"] is True
    assert len(report["oracle_sha256"]) == 64
    assert len(report["source_snapshot"]["rules_catalog_sha256"]) == 64
    assert report["source_snapshot"]["official_pages"]
    assert "live official-web search" in report["scope"]
    assert report["per_question"][0]["mcp"]["response"] == {
        "arm": "mcp",
        "scenario_id": CASE_IDS[0],
    }
    assert report["per_question"][0]["web"]["response"] == {
        "arm": "web",
        "scenario_id": CASE_IDS[0],
    }
    assert (
        report["retrieval_quality"]["mcp"]["strict_exact_citation_output_passes"]
        == question_count
    )
    assert report["retrieval_quality"]["web"][
        "strict_exact_citation_output_passes"
    ] == (question_count - 1)
    assert report["mcp_evidence"]["questions_complete"] == question_count
    assert report["mcp_evidence"]["required_records_found"] == 0
    assert report["mcp_evidence"]["required_records_total"] == 0
    assert report["mcp_evidence"]["missing_record_ids"] == []
    assert report["mcp_retrieval_path"]["questions_measured"] == question_count
    assert report["mcp_retrieval_path"]["tool_calls_to_evidence_complete"] == {
        "samples": question_count,
        "total": question_count,
        "median": 1,
        "p90": 1.0,
    }
    assert report["mcp_retrieval_path"]["tool_calls_to_discovery_complete"] == {
        "samples": question_count,
        "total": question_count,
        "median": 1,
        "p90": 1.0,
    }
    assert report["mcp_retrieval_path"]["typed_records_returned_total"]["total"] == (
        question_count * 2
    )
    assert report["mcp_retrieval_path"]["typed_records_returned_by_kind"] == {
        "authority": question_count,
        "form": 0,
        "issue": 0,
        "premise": 0,
        "proposition": 0,
        "provision": question_count,
    }
    assert report["mcp_retrieval_path"]["failed_tool_calls"] == 0
    assert report["evaluator"]["version"] == "v13"
    assert len(report["execution_run_id"]) == 32
    assert len(report["response_sha256"]) == 64
    assert report["generated_under_evaluator"] == "v13"
    assert report["scored_under_evaluator"] == "v13"
    assert report["rescore_of"] is None
    assert report["generated_at"] == report["scored_at"]
    assert report["latency_seconds"] == {
        "mcp": {"samples": 73, "total": 2701.0, "median": 37.0, "p90": 65.8},
        "web": {"samples": 73, "total": 5402.0, "median": 74.0, "p90": 131.6},
        "paired": {
            "mcp_faster": 73,
            "web_faster": 0,
            "ties": 0,
            "median_mcp_minus_web": -37.0,
        },
    }

    monkeypatch.setattr(
        lawyer_research_benchmark,
        "comparison_reports",
        lambda comparisons, **_kwargs: tuple(reports[: len(comparisons)]),
    )
    assert lawyer_research_benchmark.main(["--per-question"]) == 0
    emitted = json.loads(capsys.readouterr().out)
    assert emitted["model"] == "gpt-5.6-luna"
    assert emitted["per_question"][0]["scenario_id"] == CASE_IDS[0]

    assert (
        lawyer_research_benchmark.main(
            [
                "--per-question",
                "--case-id",
                CASE_IDS[0],
                "--case-id",
                CASE_IDS[1],
            ]
        )
        == 0
    )
    sampled = json.loads(capsys.readouterr().out)
    assert sampled["questions"] == 2

    assert lawyer_research_benchmark.main(["--per-question", "--suite", "hard"]) == 0
    hard = json.loads(capsys.readouterr().out)
    assert hard["questions"] == len(HARD_CASE_IDS)
    assert hard["benchmark_id"].endswith("-hard")

    assert (
        lawyer_research_benchmark.main(
            ["--per-question", "--suite", "challenge-v11"]
        )
        == 0
    )
    challenge = json.loads(capsys.readouterr().out)
    assert challenge["questions"] == len(CHALLENGE_V11_CASE_IDS) == 27
    assert challenge["benchmark_id"].endswith("-challenge-v11")


def test_frozen_per_question_report_can_be_rescored_without_new_agent_runs() -> None:
    case_id = "forms-prescribed-use"
    expected = expected_lawyer_research_benchmark((case_id,))
    required = expected.common.results[case_id].source_references[0]
    rules_url = expected.common.required_official_urls[0]
    frozen = {
        "benchmark_id": (
            "ontario-lawyer-source-retrieval-v10-per-question-surface-0-sample"
        ),
        "model": "same-model",
        "reasoning": "medium",
        "oracle_sha256": "old-oracle",
        "source_snapshot": {"rules_catalog_sha256": "frozen"},
        "per_question": [
            {
                "scenario_id": case_id,
                "completed": True,
                "mcp": {
                    "elapsed_seconds": 1.0,
                    "failures": [],
                    "response": {
                        "results": [
                            {
                                "scenario_id": case_id,
                                "answer": "Not scored.",
                                "source_references": [
                                    {
                                        "source": required.source,
                                        "pinpoint": required.pinpoint,
                                    }
                                ],
                            }
                        ],
                        "official_urls": [rules_url],
                    },
                },
                "web": {
                    "elapsed_seconds": 2.0,
                    "failures": [],
                    "response": {"results": [], "official_urls": [rules_url]},
                },
            }
        ],
    }

    report = rescore_frozen_per_question_report(frozen)

    assert report["benchmark_id"].endswith("-offline-rescore")
    assert report["execution_run_id"].startswith("legacy-")
    assert len(report["response_sha256"]) == 64
    assert report["generated_under_evaluator"] == "v10"
    assert report["scored_under_evaluator"] == "v13"
    assert report["generated_at"] is None
    assert isinstance(report["scored_at"], str)
    assert report["rescore_of"]["tool_trace_available"] is False
    assert report["mcp_evidence"]["questions_complete"] == 1
    assert report["retrieval_quality"]["mcp"]["exact_pinpoint_recall"] == {
        "found": 1,
        "required": 1,
        "rate": 1.0,
    }
    assert report["retrieval_quality"]["web"]["exact_pinpoint_recall"] == {
        "found": 0,
        "required": 1,
        "rate": 0.0,
    }
    assert report["claim_passed"] is True


def test_per_question_report_preserves_a_runner_error() -> None:
    case_id = "forms-prescribed-use"
    report = per_question_comparison_report(
        surface=0,
        model="same-model",
        reasoning="medium",
        case_ids=(case_id,),
        reports=(
            {
                "completed": False,
                "benchmark_id": case_id,
                "mcp_error": "response schema was rejected",
            },
        ),
    )

    assert report["completed"] is False
    assert report["claim_passed"] is False
    assert report["per_question"][0]["mcp_error"] == ("response schema was rejected")
