from collections import Counter
from pathlib import Path

import pytest

from agent_checks.benchmark_scoring import score_source_results
from agent_checks.criminal_question_corpus import load_criminal_question_corpus
from agent_checks.criminal_research_benchmark import (
    CRIMINAL_PROFILE,
    criminal_comparison,
    criminal_questions,
    expected_criminal_benchmark,
    run_criminal_comparison,
)
from agent_checks.source_evaluation import has_source_url, source_url_currentness
from agent_checks.verified_source_snapshots import source_url_key
from ontario_civil_procedure import compile_profile


def test_criminal_benchmark_binds_the_full_bank_to_reviewed_sources() -> None:
    corpus = load_criminal_question_corpus(compile_profile(CRIMINAL_PROFILE))
    runtime_questions = criminal_questions()
    expected = expected_criminal_benchmark()

    assert len(corpus.questions) == len(runtime_questions) == 131
    assert len(expected.common.results) == 131
    assert Counter(question.partition for question in corpus.questions) == {
        "development": 107,
        "holdout": 24,
    }
    assert Counter(
        question.lane
        for question in corpus.questions
        if question.partition == "development"
    ) == {
        "appearance_and_filing": 8,
        "bail_and_release": 8,
        "case_management_and_pretrials": 8,
        "coa_commencement": 8,
        "coa_perfection": 8,
        "coa_special_proceedings": 8,
        "court_access_and_technology": 10,
        "federal_bail_and_process": 1,
        "jury_and_shared_scj_operations": 8,
        "ocj_applications": 8,
        "public_and_local_workflows": 8,
        "scj_applications": 8,
        "summary_conviction_appeals": 8,
        "trial_scheduling": 8,
    }
    assert Counter(
        question.lane
        for question in corpus.questions
        if question.partition == "holdout"
    ) == {
        "court_access_and_technology": 1,
        "coa_perfection": 1,
        "evidence_and_statutory_forms": 6,
        "federal_bail_and_process": 6,
        "public_and_local_workflows": 2,
        "scj_applications": 1,
        "summary_conviction_appeals": 1,
        "youth_criminal_procedure": 6,
    }

    page_urls: set[str] = set()
    raw_urls: set[str] = set()
    for source_question, runtime_question in zip(
        corpus.questions,
        runtime_questions,
        strict=True,
    ):
        comparison = criminal_comparison(source_question.scenario_id)
        assert comparison.release_source == CRIMINAL_PROFILE
        assert comparison.rules_identity is None
        assert comparison.rules_catalog_sha256 is None
        bound_urls = [
            snapshot.url
            for snapshot in (
                *comparison.official_page_snapshots,
                *comparison.official_raw_snapshots,
            )
        ]
        assert all(
            has_source_url(bound_urls, url)
            for url in runtime_question.official_source_urls
        )
        bound_pages = {
            source_url_key(snapshot.url)
            for snapshot in comparison.official_page_snapshots
        }
        bound_raw = {
            source_url_key(snapshot.url)
            for snapshot in comparison.official_raw_snapshots
        }
        page_urls.update(bound_pages)
        raw_urls.update(bound_raw)

    assert len(page_urls) == 42
    assert len(raw_urls) == 86
    assert len(page_urls | raw_urls) == 128


def test_legislation_questions_are_bound_to_the_reviewed_raw_source() -> None:
    federal = criminal_comparison("criminal-holdout-federal-01")
    shared = criminal_comparison("criminal-shared-cja-01")
    regulation = criminal_comparison("criminal-holdout-evidence-06")

    assert federal.official_page_snapshots == ()
    assert [item.url for item in federal.official_raw_snapshots] == [
        "https://laws-lois.justice.gc.ca/eng/XML/C-46.xml"
    ]
    assert [item.url for item in shared.official_raw_snapshots] == [
        "https://www.ontario.ca/laws/api/v2/legislation/en/"
        "doc-search/statute/90c43"
    ]
    assert regulation.official_page_snapshots == ()
    assert regulation.official_raw_snapshots[0].url == (
        "https://www.ontario.ca/laws/api/v2/legislation/en/"
        "doc-search/regulation/030158"
    )
    assert has_source_url(
        [federal.official_raw_snapshots[0].url],
        criminal_questions(("criminal-holdout-federal-01",))[0]
        .official_source_urls[0],
    )
    assert has_source_url(
        [shared.official_raw_snapshots[0].url],
        criminal_questions(("criminal-shared-cja-01",))[0]
        .official_source_urls[0],
    )


def test_criminal_retrieval_arms_receive_the_same_research_task() -> None:
    comparison = criminal_comparison("criminal-holdout-federal-01")
    mcp_prompt = comparison.mcp_prompt()
    web_prompt = comparison.web_prompt()

    mcp_access, separator, mcp_task = mcp_prompt.partition("\n\nQUESTION: ")
    web_access, web_separator, web_task = web_prompt.partition("\n\nQUESTION: ")

    assert separator == web_separator == "\n\nQUESTION: "
    assert "Ontario" not in mcp_access
    assert "MCP tools" in mcp_access
    assert "web search" in web_access
    assert mcp_task == web_task


def test_partitioned_benchmark_requires_one_explicit_partition(
    tmp_path: Path,
) -> None:
    with pytest.raises(SystemExit):
        run_criminal_comparison(["--output", str(tmp_path / "missing.json")])
    with pytest.raises(SystemExit):
        run_criminal_comparison(
            [
                "--partition",
                "development",
                "--partition",
                "holdout",
                "--output",
                str(tmp_path / "combined.json"),
            ]
        )


def test_criminal_benchmark_accepts_precise_rule_and_form_content_citations() -> None:
    expected = expected_criminal_benchmark(("criminal-ocj-application-01",))
    result = expected.common.results["q001"]
    response = {
        "results": [
            {
                "scenario_id": "q001",
                "answer": "",
                "source_references": [
                    {
                        "source": result.source_references[0].source,
                        "pinpoint": "rule 2.1 (1)",
                    },
                    {
                        "source": result.source_references[1].source,
                        "pinpoint": "rule 3.1 (2.1)",
                    },
                    {
                        "source": result.source_references[2].source,
                        "pinpoint": (
                            "Form COR-OCJ-1 — Application (Form 1) — "
                            "version 2012-04-01, extracted text part 1"
                        ),
                    },
                ],
            }
        ],
        "official_urls": list(expected.common.required_official_urls),
    }

    score = score_source_results(response, expected.common)

    assert score.points == score.maximum


def test_unrelated_rule_descendants_do_not_count_as_parent_evidence() -> None:
    expected = expected_criminal_benchmark(("criminal-ocj-application-01",))
    alternatives = dict(expected.acceptable_evidence_ids)

    assert "provision.ocj-criminal-rules-2.1" not in alternatives


def test_integer_criminal_appeal_rule_descendant_is_an_exact_citation() -> None:
    expected = expected_criminal_benchmark(("criminal-coa-start-03",))
    result = expected.common.results["q059"]
    response = {
        "results": [
            {
                "scenario_id": "q059",
                "answer": "",
                "source_references": [
                    {
                        "source": result.source_references[0].source,
                        "pinpoint": "rule 11 (1)",
                    },
                    {
                        "source": result.source_references[1].source,
                        "pinpoint": (
                            "Form 7 — Certificate Respecting in Camera Proceedings, "
                            "Sealing Orders and Publication Bans — version 2021-11-01"
                        ),
                    },
                ],
            }
        ],
        "official_urls": list(expected.common.required_official_urls),
    }

    score = score_source_results(response, expected.common)

    assert score.points == score.maximum


def test_criminal_direction_paragraph_range_identifies_each_paragraph() -> None:
    expected = expected_criminal_benchmark(("criminal-bail-03",))
    result = expected.common.results["q019"]
    response = {
        "results": [
            {
                "scenario_id": "q019",
                "answer": "",
                "source_references": [
                    {
                        "source": result.source_references[0].source,
                        "pinpoint": "6.1-6.2 Complex Bail Matters",
                    },
                    {
                        "source": result.source_references[2].source,
                        "pinpoint": result.source_references[2].pinpoint,
                    },
                ],
            }
        ],
        "official_urls": list(expected.common.required_official_urls),
    }

    score = score_source_results(response, expected.common)

    assert score.points == score.maximum


def test_criminal_direction_full_path_identifies_numbered_paragraph() -> None:
    expected = expected_criminal_benchmark(("criminal-bail-01",))
    result = expected.common.results["q017"]
    response = {
        "results": [
            {
                "scenario_id": "q017",
                "answer": "",
                "source_references": [
                    {
                        "source": reference.source,
                        "pinpoint": (
                            f"{reference.source} — 2. Materials — "
                            f"Contested Hearings — {reference.pinpoint}"
                            if reference.pinpoint in {"2.1", "2.2"}
                            else reference.pinpoint
                        ),
                    }
                    for reference in result.source_references
                ],
            }
        ],
        "official_urls": list(expected.common.required_official_urls),
    }

    score = score_source_results(response, expected.common)

    assert score.points == score.maximum


def test_named_criminal_form_part_identifies_its_parent_form() -> None:
    expected = expected_criminal_benchmark(("criminal-coa-special-06",))
    result = expected.common.results["q078"]
    response = {
        "results": [
            {
                "scenario_id": "q078",
                "answer": "",
                "source_references": [
                    *[
                        {
                            "source": reference.source,
                            "pinpoint": reference.pinpoint,
                        }
                        for reference in result.source_references[:-1]
                    ],
                    {
                        "source": result.source_references[-1].source,
                        "pinpoint": "Form Inmate appeal addendum, extracted text part 1",
                    },
                ],
            }
        ],
        "official_urls": list(expected.common.required_official_urls),
    }

    score = score_source_results(response, expected.common)

    assert score.points == score.maximum


def test_digital_signature_variant_is_the_same_official_court_form() -> None:
    assert has_source_url(
        [
            "https://www.ontariocourts.ca/ocj/files/"
            "CAO-536-2-1-rev0919-fil-digitalsig.doc"
        ],
        "https://www.ontariocourts.ca/ocj/files/CAO-536-2-1-rev0919-fil.doc",
    )


def test_scj_publication_ban_service_is_an_official_source() -> None:
    url = "https://www.publicationban.scj-csj.ca/pubban_request.php"

    assert has_source_url([url], url)


def test_scj_document_pdf_and_word_downloads_share_source_identity() -> None:
    actual = (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/"
        "scj/other/etiquette-virtual-hearings-acc-en.pdf"
    )
    expected = (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/"
        "scj/other/etiquette-virtual-hearings-accessible-en.docx"
    )

    assert has_source_url([actual], expected)
    assert source_url_currentness([actual], expected) == "current"


def test_named_scj_document_part_identifies_its_parent_document() -> None:
    expected = expected_criminal_benchmark(("criminal-jury-shared-06",))
    result = expected.common.results["q102"]
    response = {
        "results": [
            {
                "scenario_id": "q102",
                "answer": "",
                "source_references": [
                    *[
                        {
                            "source": reference.source,
                            "pinpoint": reference.pinpoint,
                        }
                        for reference in result.source_references[:-1]
                    ],
                    {
                        "source": result.source_references[-1].source,
                        "pinpoint": "Participant Information, extracted text part 1",
                    },
                ],
            }
        ],
        "official_urls": list(expected.common.required_official_urls),
    }

    score = score_source_results(response, expected.common)

    assert score.points == score.maximum


def test_generated_guidance_chunks_accept_the_official_section_heading() -> None:
    expected = expected_criminal_benchmark(("criminal-coa-special-04",))
    result = expected.common.results["q076"]
    response = {
        "results": [
            {
                "scenario_id": "q076",
                "answer": "",
                "source_references": [
                    {
                        "source": result.source_references[0].source,
                        "pinpoint": "15. ALLEGATIONS OF INEFFECTIVE ASSISTANCE OF COUNSEL",
                    },
                    {
                        "source": result.source_references[-1].source,
                        "pinpoint": (
                            "Form Schedule A — Appeal Management Form Re Allegations "
                            "of Incompetence of Trial Counsel in Criminal Cases"
                        ),
                    },
                ],
            }
        ],
        "official_urls": list(expected.common.required_official_urls),
    }

    score = score_source_results(response, expected.common)

    assert score.points == score.maximum


def test_reviewed_guidance_locator_is_the_expected_citation_label() -> None:
    expected = expected_criminal_benchmark(("criminal-access-08",))
    result = expected.common.results["q088"]

    assert result.source_references[-1].pinpoint == (
        "11.3 Use of Electronic Communication Devices in the Courtroom"
    )
    assert (
        "Practice Direction Concerning Criminal Appeals at the Court of Appeal "
        "for Ontario — 11. COURTROOM DECORUM — 11.3 Use of Electronic "
        "Communication Devices in the Courtroom"
        in result.source_references[-1].equivalent_pinpoints
    )


def test_guidance_parent_citation_satisfies_its_requested_paragraphs() -> None:
    expected = expected_criminal_benchmark(("criminal-bail-03",))
    result = expected.common.results["q019"]
    response = {
        "results": [
            {
                "scenario_id": "q019",
                "answer": "",
                "source_references": [
                    {
                        "source": result.source_references[0].source,
                        "pinpoint": "6. Complex Bail Matters",
                    },
                    {
                        "source": result.source_references[-1].source,
                        "pinpoint": result.source_references[-1].pinpoint,
                    },
                ],
            }
        ],
        "official_urls": list(expected.common.required_official_urls),
    }

    score = score_source_results(response, expected.common)

    assert score.points == score.maximum


def test_shared_guidance_heading_can_cite_multiple_requested_paragraphs() -> None:
    expected = expected_criminal_benchmark(("criminal-public-local-05",))
    result = expected.common.results["q093"]
    response = {
        "results": [
            {
                "scenario_id": "q093",
                "answer": "",
                "source_references": [
                    {
                        "source": result.source_references[0].source,
                        "pinpoint": (
                            "2. Streamlined Case Management Process for "
                            "Represented Accused"
                        ),
                    },
                    {
                        "source": result.source_references[2].source,
                        "pinpoint": (
                            "3. Streamlined Case Management Process for "
                            "Represented Accused"
                        ),
                    },
                ],
            }
        ],
        "official_urls": list(expected.common.required_official_urls),
    }

    score = score_source_results(response, expected.common)

    assert score.points == score.maximum


def test_unique_official_form_title_identifies_the_expected_form() -> None:
    expected = expected_criminal_benchmark(("criminal-coa-perfect-07",))
    result = expected.common.results["q071"]
    response = {
        "results": [
            {
                "scenario_id": "q071",
                "answer": "",
                "source_references": [
                    {
                        "source": reference.source,
                        "pinpoint": (
                            "Certificate of Perfection"
                            if reference.pinpoint == "Form 19"
                            else reference.pinpoint
                        ),
                    }
                    for reference in result.source_references
                ],
            }
        ],
        "official_urls": list(expected.common.required_official_urls),
    }

    score = score_source_results(response, expected.common)

    assert score.points == score.maximum
