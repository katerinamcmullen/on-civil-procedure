from urllib.parse import urldefrag

from agent_checks.family_question_corpus import load_family_question_corpus
from agent_checks.family_research_benchmark import (
    FAMILY_SOURCE,
    expected_family_benchmark,
    family_comparison,
    family_questions,
)
from agent_checks.operational_research_benchmark import score_operational_research
from ontario_civil_procedure import compile_release
from ontario_civil_procedure._elaws import ELAWS_FAMILY_RULES_IDENTITY


def test_family_benchmark_binds_every_question_to_its_reviewed_release() -> None:
    corpus = load_family_question_corpus(compile_release(FAMILY_SOURCE))
    runtime_questions = family_questions()
    expected = expected_family_benchmark()

    assert len(corpus.questions) == len(runtime_questions) == len(expected.common.results)
    assert len(corpus.questions) == 96

    page_urls: set[str] = set()
    raw_urls: set[str] = set()
    rules_url = f"https://www.ontario.ca/laws/{ELAWS_FAMILY_RULES_IDENTITY.alias}"
    for source_question, runtime_question in zip(
        corpus.questions,
        runtime_questions,
        strict=True,
    ):
        comparison = family_comparison(source_question.scenario_id)
        assert comparison.release_source == FAMILY_SOURCE
        assert comparison.rules_identity == ELAWS_FAMILY_RULES_IDENTITY
        question_sources = {
            urldefrag(url).url.rstrip("/")
            for url in runtime_question.official_source_urls
        }
        bound_sources = {
            urldefrag(snapshot.url).url.rstrip("/")
            for snapshot in comparison.official_page_snapshots
        } | {
            urldefrag(snapshot.url).url.rstrip("/")
            for snapshot in comparison.official_raw_snapshots
        }
        assert bound_sources <= question_sources
        assert question_sources - bound_sources <= {rules_url.rstrip("/")}
        page_urls.update(snapshot.url for snapshot in comparison.official_page_snapshots)
        raw_urls.update(snapshot.url for snapshot in comparison.official_raw_snapshots)

    assert len(page_urls) == 39
    assert len(raw_urls) == 58


def test_family_rule_pinpoints_do_not_require_a_redundant_rule_prefix() -> None:
    question = family_questions(("family-evidence-05",))[0]
    expected = expected_family_benchmark(("family-evidence-05",))
    wanted = expected.common.results[question.scenario_id]
    response = {
        "results": [
            {
                "scenario_id": question.scenario_id,
                "answer": "Generated answer prose is not scored.",
                "source_references": [
                    {
                        "source": reference.source,
                        "pinpoint": reference.pinpoint.removeprefix("rule "),
                    }
                    for reference in wanted.source_references
                ],
            }
        ],
        "official_urls": list(expected.common.required_official_urls),
    }

    score = score_operational_research(response, expected)

    assert score.points == score.maximum
    assert not score.failures
