"""Exercise citation matching through the benchmark's public scorer."""

import pytest

from agent_checks.benchmark_scoring import (
    ExpectedBenchmark,
    ExpectedResult,
    ExpectedSourceReference,
    score_source_results,
)


@pytest.mark.parametrize("exhaustive", [True, False])
@pytest.mark.parametrize(
    ("urls", "current", "unknown"),
    [
        (["https://ontariocourtforms.on.ca/en/rules-of-civil-procedure-forms/"], 1, 0),
        (
            [
                "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/"
                "civil/16b-1-EN-fil.docx"
            ],
            0,
            1,
        ),
        (["https://example.test/unrelated"], 0, 0),
        ([], 0, 0),
    ],
)
def test_links_do_not_change_citation_points_or_pass_failures(
    exhaustive: bool,
    urls: list[str],
    current: int,
    unknown: int,
) -> None:
    expected = ExpectedBenchmark(
        results={
            "example": ExpectedResult(
                (ExpectedSourceReference("Synthetic procedure", "section 1"),),
                source_references_are_exhaustive=exhaustive,
            ),
        },
        required_official_urls=(
            "https://ontariocourtforms.on.ca/en/rules-of-civil-procedure-forms/",
        ),
        require_current_official_urls=True,
    )
    score = score_source_results(
        {
            "results": [
                {
                    "scenario_id": "example",
                    "source_references": [
                        {
                            "source": "Synthetic procedure",
                            "pinpoint": "section 1",
                        }
                    ],
                }
            ],
            "official_urls": urls,
        },
        expected,
    )
    assert score.points == score.maximum == 1 + int(exhaustive)
    assert not score.failures
    assert score.current_links == current
    assert score.unknown_currentness_links == unknown


@pytest.mark.parametrize(
    ("citation", "roots", "found", "selection_valid"),
    [
        (
            'Rules 1.01 ("defined term, 45.99"), 2.01(1)–(3), and 2.03',
            ("1.01", "2.01", "2.03"),
            3,
            True,
        ),
        (
            'Rules 1.01 ("defined term, 45.99"), 2.01(1)–(3), and 2.03',
            ("45.99",),
            0,
            False,
        ),
        (
            'Rules 1.01 ("2.03"), 2.01',
            ("2.03",),
            0,
            False,
        ),
        (
            'Rules 1.01 ("term"), 2.01, and 2.03',
            ("1.01", "2.01"),
            2,
            False,
        ),
        (
            'Rules 1.01 ("term"), 2.01',
            ("2.01(1)",),
            0,
            False,
        ),
    ],
)
def test_rule_annotations_preserve_coverage_and_do_not_hide_excess_selection(
    citation: str,
    roots: tuple[str, ...],
    found: int,
    selection_valid: bool,
) -> None:
    source = "Rules of Synthetic Procedure"
    expected = ExpectedBenchmark(
        results={
            "example": ExpectedResult(
                source_references=tuple(
                    ExpectedSourceReference(source, f"Rule {root}") for root in roots
                )
            )
        }
    )
    response = {
        "results": [
            {
                "scenario_id": "example",
                "source_references": [{"source": source, "pinpoint": citation}],
            }
        ]
    }
    score = score_source_results(response, expected)
    assert score.required_references_found == found
    assert score.points == found + int(selection_valid)
    assert ("example: irrelevant source selection" not in score.failures) == (
        selection_valid
    )
