from collections import Counter
from pathlib import Path

import pytest

from agent_checks.benchmark_scoring import score_source_results
from agent_checks.federal_question_corpus import load_federal_question_corpus
from agent_checks.federal_research_benchmark import (
    FEDERAL_PROFILE,
    expected_federal_benchmark,
    federal_comparison,
    federal_questions,
    run_federal_comparison,
)
from agent_checks.reporting import is_official_source_url
from agent_checks.source_evaluation import has_source_url
from ontario_civil_procedure import compile_profile


def test_federal_benchmark_binds_full_bank_to_reviewed_official_sources() -> None:
    corpus = load_federal_question_corpus(compile_profile(FEDERAL_PROFILE))
    runtime_questions = federal_questions()
    expected = expected_federal_benchmark()

    assert len(corpus.questions) == len(runtime_questions) == 150
    assert len(expected.common.results) == 150
    assert Counter(question.partition for question in corpus.questions) == {
        "development": 118,
        "holdout": 32,
    }
    for source_question, runtime_question in zip(
        corpus.questions,
        runtime_questions,
        strict=True,
    ):
        comparison = federal_comparison(source_question.scenario_id)
        bound_urls = [
            snapshot.url for snapshot in comparison.official_page_snapshots
        ] + [snapshot.url for snapshot in comparison.official_raw_snapshots]
        assert comparison.release_source == FEDERAL_PROFILE
        assert comparison.rules_identity is None
        assert all(
            has_source_url(bound_urls, url)
            for url in runtime_question.official_source_urls
        )


def test_federal_and_fca_sites_are_recognized_as_official() -> None:
    assert is_official_source_url("https://www.fct-cf.ca/en/online-access/forms")
    assert is_official_source_url(
        "https://www.fca-caf.ca/en/pages/how-to-proceed-in-the-court"
    )
    assert is_official_source_url("https://efiling.fca-caf.ca/en/online-access")


def test_federal_form_oracle_accepts_the_prescribed_form_pinpoint() -> None:
    question = federal_questions(("federal-applications-01",))[0]
    expected = expected_federal_benchmark(("federal-applications-01",))
    result = expected.common.results[question.scenario_id]
    response = {
        "results": [
            {
                "scenario_id": question.scenario_id,
                "answer": "",
                "source_references": [
                    {"source": reference.source, "pinpoint": reference.pinpoint}
                    for reference in result.source_references
                ],
            }
        ],
        "official_urls": list(expected.common.required_official_urls),
    }

    score = score_source_results(response, expected.common)

    assert score.points == score.maximum
    assert any(
        reference.pinpoint == "Form 301"
        for reference in result.source_references
    )


def test_current_immigration_deadline_oracle_includes_rule_and_special_order() -> None:
    expected = expected_federal_benchmark(("federal-immigration-current-01",))
    result = next(iter(expected.common.results.values()))

    sources = {reference.source for reference in result.source_references}
    assert "Federal Courts Citizenship, Immigration and Refugee Protection Rules" in sources
    assert "Special Order — Backlog in Processing Applications for Leave and Judicial Review" in sources


def test_partitioned_federal_benchmark_requires_one_partition(
    tmp_path: Path,
) -> None:
    with pytest.raises(SystemExit):
        run_federal_comparison(["--output", str(tmp_path / "missing.json")])
    with pytest.raises(SystemExit):
        run_federal_comparison(
            [
                "--partition",
                "development",
                "--partition",
                "holdout",
                "--output",
                str(tmp_path / "combined.json"),
            ]
        )


def test_federal_retrieval_arms_receive_the_same_research_task() -> None:
    comparison = federal_comparison("federal-immigration-current-01")
    mcp_prompt = comparison.mcp_prompt()
    web_prompt = comparison.web_prompt()

    mcp_access, separator, mcp_task = mcp_prompt.partition("\n\nQUESTION: ")
    web_access, web_separator, web_task = web_prompt.partition("\n\nQUESTION: ")

    assert separator == web_separator == "\n\nQUESTION: "
    assert "Ontario" not in mcp_access
    assert "MCP tools" in mcp_access
    assert "web search" in web_access
    assert mcp_task == web_task
    assert mcp_task.startswith(
        federal_questions(("federal-immigration-current-01",))[0].question
    )
