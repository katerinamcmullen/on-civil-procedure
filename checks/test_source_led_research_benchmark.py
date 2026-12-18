from __future__ import annotations

from itertools import batched
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from agent_checks import mcp_web_comparison
from agent_checks.benchmark_scoring import ExpectedBenchmark, score_source_results
from agent_checks.codex import McpResult
from agent_checks.operational_research_benchmark import (
    operational_mcp_evidence,
    operational_mcp_failures,
    score_operational_research,
)
from agent_checks.source_led_research_benchmark import (
    expected_source_led_benchmark,
    source_led_comparison,
    source_led_questions,
)
from agent_checks.source_snapshots import (
    PROVINCIAL_PRACTICE_DIRECTION_CONTENT_SHA256,
    RULES_CATALOG_SHA256,
)
from ontario_civil_procedure import Registry, get_authority


def test_source_led_oracle_is_verified_public_registry_evidence(
    ontario_registry: Path,
) -> None:
    expected = expected_source_led_benchmark()

    with Registry.open(ontario_registry) as registry:
        by_authority: dict[str, list[str]] = {}
        for provision_id in expected.required_provision_ids:
            provision = registry.provision(provision_id)
            assert provision.verification_status.value == "verified"
            assert provision.text
            by_authority.setdefault(provision.authority_id, []).append(provision_id)
        results = tuple(
            McpResult(
                get_authority(
                    registry,
                    authority_id,
                    provision_ids=tuple(provision_ids),
                ).model_dump(mode="json")
            )
            for authority_id, authority_provisions in by_authority.items()
            for provision_ids in batched(authority_provisions, 20)
        )

    assert not operational_mcp_failures({}, expected, results)
    evidence = operational_mcp_evidence(expected, results)
    assert evidence["complete"] is True
    assert evidence["required_records_found"] == evidence["required_records_total"]


def test_source_led_score_accepts_compact_grouped_citations() -> None:
    expected = expected_source_led_benchmark(("sl2b-b3-17",))
    response: dict[str, Any] = {
        "results": [
            {
                "scenario_id": source_led_questions(("sl2b-b3-17",))[0].scenario_id,
                "answer": "Answer prose is retained for human review.",
                "source_references": [
                    {
                        "source": "Rules of Civil Procedure",
                        "pinpoint": "rr. 43.01-43.04, 60.07, 60.13",
                    },
                    {"source": "Execution Act", "pinpoint": "ss. 2-3, 8"},
                    {"source": "Exemptions", "pinpoint": "ss. 1-4"},
                    {
                        "source": "Personal Property Security Act",
                        "pinpoint": "ss. 11, 19-20, 30",
                    },
                ],
            }
        ],
        "official_urls": list(expected.common.required_official_urls),
    }

    score = score_operational_research(response, expected)

    assert score.points == score.maximum
    assert not score.failures
    assert score.required_references_found == 17
    assert score.selected_references == 4


def test_source_led_parent_label_accepts_its_numbered_paragraph_citation() -> None:
    expected = expected_source_led_benchmark().common.results["q047"]
    score = score_source_results(
        {
            "results": [
                {
                    "scenario_id": "q047",
                    "source_references": [
                        {
                            "source": "Consolidated Civil Provincial Practice "
                            "Direction",
                            "pinpoint": "Part E, paragraph 55",
                        }
                    ],
                }
            ],
            "official_urls": [],
        },
        ExpectedBenchmark(results={"q047": expected}),
    )

    assert score.required_references_found == 1


def test_source_led_prompt_balances_complete_and_minimal_citations() -> None:
    comparison = source_led_comparison("sl2b-b1-02")

    for prompt in (comparison.mcp_prompt(), comparison.web_prompt()):
        assert "each distinct requirement in the question" in prompt
        assert "and no others" in prompt
        assert "one object for each source and pinpoint" in prompt
        assert "narrowest common parent" in prompt
        assert "A URL without a matching source reference is incomplete" in prompt
        assert "instead of an authority index or forms catalogue" in prompt


def test_source_led_comparison_refuses_changed_reviewed_raw_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    comparison = source_led_comparison("sl2b-b1-02")
    changed = comparison.official_raw_snapshots[0]
    monkeypatch.setattr(
        mcp_web_comparison,
        "_read_live_rules_catalog",
        lambda *_: SimpleNamespace(digest=RULES_CATALOG_SHA256),
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "official_page_digest",
        lambda _page: PROVINCIAL_PRACTICE_DIRECTION_CONTENT_SHA256,
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "fetch_https_text",
        lambda _url, **_kwargs: "reviewed official page",
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "_fetch_official_raw",
        lambda expected, **_kwargs: SimpleNamespace(
            content_type=expected.content_type,
            raw_sha256=("0" * 64 if expected == changed else expected.raw_sha256),
        ),
    )

    report = mcp_web_comparison.comparison_reports(
        (comparison,),
        model="test-model",
        reasoning="low",
        timeout=1,
    )[0]

    assert report["completed"] is False
    assert report["source_preflight_kind"] == "snapshot_drift"
    assert report["source_url"] == changed.url
    assert len(report["source_snapshot"]["official_raw_sources"]) == 12
