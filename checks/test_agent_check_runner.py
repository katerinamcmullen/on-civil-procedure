from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_checks import mcp_web_comparison
from agent_checks.benchmark_scoring import BenchmarkScore
from agent_checks.codex import AgentRun, McpResult
from agent_checks.lawyer_research_benchmark import COMPARISON
from agent_checks.mcp_web_comparison import McpWebComparison, OfficialRawSnapshot
from agent_checks.retrieval_evidence import evidence_call_failures
from agent_checks.source_snapshots import (
    FEES_CONTENT_SHA256,
    RULES_CATALOG_SHA256,
    RULES_CONTENT_SHA256,
)
from ontario_civil_procedure._elaws import ELAWS_CURRENCY_URL, ELAWS_RULES_URL


def _release_identity() -> dict[str, str]:
    return {
        "release_id": "release.test",
        "release_digest": "a" * 64,
        "registry_logical_digest": "b" * 64,
    }


def _release_artifacts(directory: Path) -> SimpleNamespace:
    return SimpleNamespace(directory=directory, **_release_identity())


@pytest.mark.parametrize(
    "tool_name",
    (
        "command_execution",
        "codex.list_mcp_resources",
        "ontario.analyze_ontario_civil_procedure",
    ),
)
def test_benchmark_runner_rejects_nonpublic_mcp_tools(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    tool_name: str,
) -> None:
    comparison = McpWebComparison(
        benchmark_id="isolation-check",
        description="Exercise the comparison boundary.",
        scope="MCP-only isolation check.",
        temporary_prefix="isolation-check-",
        response_schema={},
        mcp_prompt=lambda: "Use the MCP.",
        web_prompt=lambda: "Use the web.",
        expected=lambda: None,
        score=lambda *_: BenchmarkScore(1, 1, ()),
        mcp_failures=lambda _response, _expected, results: evidence_call_failures(
            results,
            required_provision_ids=frozenset(),
            required_authority_ids=frozenset(),
        ),
        reasoning="low",
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "build_release",
        lambda *_: _release_artifacts(tmp_path),
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "run_codex",
        lambda **_: AgentRun(
            response={},
            elapsed_seconds=1.0,
            tool_calls=("ontario.explore_issue", tool_name),
            mcp_results=(McpResult({}, call_index=1, tool_name=tool_name),),
        ),
    )

    assert mcp_web_comparison.run_comparison(comparison, ["--skip-web"]) == 1

    report = json.loads(capsys.readouterr().out)
    assert report["mcp_release"] == _release_identity()
    assert report["mcp"]["passed"] is False
    assert report["mcp"]["failures"] == [f"MCP arm used disallowed tools: {tool_name}"]


def test_benchmark_runner_builds_a_composed_profile(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    profile = tmp_path / "profile.yaml"
    profile.touch()
    built: list[tuple[Path, Path]] = []
    monkeypatch.setattr(
        mcp_web_comparison,
        "build_profile",
        lambda source, output: (
            built.append((source, output)) or _release_artifacts(tmp_path / "release")
        ),
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "run_codex",
        lambda **_: AgentRun(response={}, elapsed_seconds=1.0),
    )
    comparison = replace(COMPARISON, release_source=profile)

    reports = mcp_web_comparison.comparison_reports(
        (comparison,),
        model="test-model",
        reasoning="low",
        timeout=1,
        skip_web=True,
    )

    assert reports[0]["completed"] is True
    assert built and built[0][0] == profile


def test_comparison_batch_parallelism_preserves_question_order(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    comparisons = tuple(
        replace(
            COMPARISON,
            benchmark_id=f"case-{index}",
            rules_identity=None,
            rules_catalog_sha256=None,
            rules_content_sha256=None,
            official_page_snapshots=(),
        )
        for index in range(4)
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "build_release",
        lambda *_: _release_artifacts(tmp_path / "release"),
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "run_codex",
        lambda **_: AgentRun(response={}, elapsed_seconds=1.0),
    )

    reports = mcp_web_comparison.comparison_reports(
        comparisons,
        model="test-model",
        reasoning="low",
        timeout=1,
        skip_web=True,
        workers=3,
    )

    assert [report["benchmark_id"] for report in reports] == [
        "case-0",
        "case-1",
        "case-2",
        "case-3",
    ]


def test_comparison_batch_counterbalances_arm_order(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    comparisons = tuple(
        replace(
            COMPARISON,
            benchmark_id=f"case-{index}",
            rules_identity=None,
            rules_catalog_sha256=None,
            rules_content_sha256=None,
            fees_content_sha256=None,
            official_page_snapshots=(),
            official_raw_snapshots=(),
        )
        for index in range(2)
    )
    calls: list[str] = []
    monkeypatch.setattr(
        mcp_web_comparison,
        "build_release",
        lambda *_: _release_artifacts(tmp_path / "release"),
    )

    def run_codex(**kwargs: object) -> AgentRun:
        calls.append("web" if kwargs.get("enable_web") is True else "mcp")
        return AgentRun(response={}, elapsed_seconds=1.0)

    monkeypatch.setattr(mcp_web_comparison, "run_codex", run_codex)

    reports = mcp_web_comparison.comparison_reports(
        comparisons,
        model="test-model",
        reasoning="low",
        timeout=1,
        workers=1,
        counterbalance_arms=True,
    )

    assert calls == ["mcp", "web", "web", "mcp"]
    assert [report["arm_order"] for report in reports] == [
        ["mcp", "web"],
        ["web", "mcp"],
    ]


def test_benchmark_runner_requires_a_completed_web_search(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    comparison = McpWebComparison(
        benchmark_id="failed-search-check",
        description="Exercise failed tool reporting.",
        scope="Failed-search check.",
        temporary_prefix="failed-search-check-",
        response_schema={},
        mcp_prompt=lambda: "Use the MCP.",
        web_prompt=lambda: "Use the web.",
        expected=lambda: None,
        score=lambda *_: BenchmarkScore(1, 1, ()),
        mcp_failures=lambda *_: (),
        reasoning="low",
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "build_release",
        lambda *_: _release_artifacts(tmp_path),
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "_read_live_rules_catalog",
        lambda *_: SimpleNamespace(digest=RULES_CATALOG_SHA256),
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "fetch_https_text",
        lambda _url, **_kwargs: "current",
    )
    runs = iter(
        (
            AgentRun(
                response={},
                elapsed_seconds=1.0,
                tool_calls=("ontario.explore_issue",),
            ),
            AgentRun(
                response={},
                elapsed_seconds=2.0,
                failed_tool_calls=("web_search",),
            ),
        )
    )
    monkeypatch.setattr(mcp_web_comparison, "run_codex", lambda **_: next(runs))

    assert mcp_web_comparison.run_comparison(comparison, []) == 1

    report = json.loads(capsys.readouterr().out)
    assert report["web"]["valid"] is False
    assert report["web"]["failures"] == ["web arm did not complete a web search"]
    assert report["web"]["failed_tool_calls"] == ["web_search"]


def test_benchmark_quality_gate_reports_but_does_not_require_a_speed_win(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    comparison = McpWebComparison(
        benchmark_id="quality-check",
        description="Exercise the comparison claim.",
        scope="Retrieval-quality check.",
        temporary_prefix="quality-check-",
        response_schema={},
        mcp_prompt=lambda: "Use the MCP.",
        web_prompt=lambda: "Use the web.",
        expected=lambda: None,
        score=lambda response, _: (
            BenchmarkScore(1, 1, ())
            if response["arm"] == "mcp"
            else BenchmarkScore(0, 1, ("missing source",))
        ),
        mcp_failures=lambda *_: (),
        reasoning="low",
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "build_release",
        lambda *_: _release_artifacts(tmp_path),
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "_read_live_rules_catalog",
        lambda *_: SimpleNamespace(digest=RULES_CATALOG_SHA256),
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "fetch_https_text",
        lambda _url, **_kwargs: "current",
    )
    runs = iter(
        (
            AgentRun(
                response={"arm": "mcp"},
                elapsed_seconds=2.0,
                tool_calls=("ontario.search_palace",),
                failed_tool_calls=("ontario.confirm_rule",),
            ),
            AgentRun(
                response={"arm": "web"},
                elapsed_seconds=1.0,
                tool_calls=("web_search",),
            ),
        )
    )
    monkeypatch.setattr(mcp_web_comparison, "run_codex", lambda **_: next(runs))

    assert mcp_web_comparison.run_comparison(comparison, []) == 0

    report = json.loads(capsys.readouterr().out)
    assert report["mcp_release"] == _release_identity()
    assert report["claim_passed"] is True
    assert report["source_snapshot"] == {
        "rules_catalog_sha256": RULES_CATALOG_SHA256,
        "official_pages": [],
    }
    assert report["comparison"]["higher_common_score"] == "mcp"
    assert report["comparison"]["faster_arm"] == "web"
    assert report["mcp"]["failed_tool_calls"] == ["ontario.confirm_rule"]


def test_comparison_can_accept_currency_only_elaws_rollforwards(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    comparison = McpWebComparison(
        benchmark_id="content-equivalence-check",
        description="Exercise content-equivalent source preflight.",
        scope="Content-equivalent source preflight.",
        temporary_prefix="content-equivalence-check-",
        response_schema={},
        mcp_prompt=lambda: "Use the MCP.",
        web_prompt=lambda: "Use the web.",
        expected=lambda: None,
        score=lambda response, _: (
            BenchmarkScore(1, 1, ())
            if response["arm"] == "mcp"
            else BenchmarkScore(0, 1, ("missing source",))
        ),
        mcp_failures=lambda *_: (),
        reasoning="low",
        rules_content_sha256=RULES_CONTENT_SHA256,
        fees_content_sha256="accepted-fee-content",
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "build_release",
        lambda *_: _release_artifacts(tmp_path),
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "_read_live_rules_catalog",
        lambda *_: SimpleNamespace(
            digest="new-currency-date",
            content_digest=RULES_CONTENT_SHA256,
        ),
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "_read_live_fee_catalog",
        lambda *_: SimpleNamespace(
            digest="new-fee-currency-date",
            content_digest="accepted-fee-content",
        ),
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "fetch_https_text",
        lambda _url, **_kwargs: "current",
    )
    runs = iter(
        (
            AgentRun(
                response={"arm": "mcp"},
                elapsed_seconds=1.0,
                tool_calls=("ontario.search_palace",),
            ),
            AgentRun(
                response={"arm": "web"},
                elapsed_seconds=2.0,
                tool_calls=("web_search",),
            ),
        )
    )
    monkeypatch.setattr(mcp_web_comparison, "run_codex", lambda **_: next(runs))

    assert mcp_web_comparison.run_comparison(comparison, []) == 0

    report = json.loads(capsys.readouterr().out)
    assert report["completed"] is True
    assert report["source_snapshot"] == {
        "rules_catalog_sha256": RULES_CATALOG_SHA256,
        "official_pages": [],
        "rules_content_sha256": RULES_CONTENT_SHA256,
        "rules_match_policy": "legal-content-equivalent",
        "fees_content_sha256": "accepted-fee-content",
        "fees_match_policy": "legal-content-equivalent",
    }


def test_live_comparison_refuses_a_changed_practice_direction(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        mcp_web_comparison,
        "_read_live_rules_catalog",
        lambda *_: SimpleNamespace(digest=RULES_CATALOG_SHA256),
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "_read_live_fee_catalog",
        lambda *_: SimpleNamespace(content_digest=FEES_CONTENT_SHA256),
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "fetch_https_text",
        lambda _url, **_kwargs: "changed official content with the same update label",
    )

    assert mcp_web_comparison.run_comparison(COMPARISON, []) == 2

    report = json.loads(capsys.readouterr().out)
    assert report["completed"] is False
    assert "official page" in report["source_preflight_error"]
    assert report["source_preflight_kind"] == "snapshot_drift"
    assert report["live_content_sha256"] != report["expected_content_sha256"]


def test_live_comparison_refuses_changed_fee_legal_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        mcp_web_comparison,
        "_read_live_rules_catalog",
        lambda *_: SimpleNamespace(digest=RULES_CATALOG_SHA256),
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "_read_live_fee_catalog",
        lambda *_: SimpleNamespace(content_digest="changed-fee-content"),
    )

    report = mcp_web_comparison.comparison_reports(
        (COMPARISON,),
        model="test-model",
        reasoning="low",
        timeout=1,
    )[0]

    assert report["completed"] is False
    assert report["source_preflight_kind"] == "snapshot_drift"
    assert "fee regulation" in report["source_preflight_error"]


def test_comparison_batch_refuses_and_caches_changed_raw_sources(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected = OfficialRawSnapshot(
        url="https://official.example/model.docx",
        content_type=(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ),
        raw_sha256="a" * 64,
    )
    comparison = replace(
        COMPARISON,
        rules_identity=None,
        rules_catalog_sha256=None,
        rules_content_sha256=None,
        official_page_snapshots=(),
        official_raw_snapshots=(expected,),
        fees_content_sha256=None,
    )
    fetches = 0

    def changed_raw(*_args: object, **_kwargs: object) -> object:
        nonlocal fetches
        fetches += 1
        return SimpleNamespace(
            content_type=expected.content_type,
            raw_sha256="b" * 64,
        )

    monkeypatch.setattr(
        mcp_web_comparison,
        "_read_live_rules_catalog",
        lambda *_: pytest.fail("a static-source suite fetched e-Laws Rules"),
    )
    monkeypatch.setattr(mcp_web_comparison, "_fetch_official_raw", changed_raw)

    reports = mcp_web_comparison.comparison_reports(
        (comparison, comparison),
        model="test-model",
        reasoning="low",
        timeout=1,
    )

    assert fetches == 1
    assert all(report["completed"] is False for report in reports)
    assert all(
        report["source_preflight_kind"] == "snapshot_drift" for report in reports
    )
    assert reports[0]["source_snapshot"]["official_raw_sources"] == [
        {
            "url": expected.url,
            "content_type": expected.content_type,
            "raw_sha256": expected.raw_sha256,
        }
    ]
    assert "rules_catalog_sha256" not in reports[0]["source_snapshot"]


def test_comparison_batch_recovers_from_transient_snapshot_fetches(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    expected = OfficialRawSnapshot(
        url="https://official.example/model.pdf",
        content_type="application/pdf",
        raw_sha256="a" * 64,
    )
    comparison = replace(
        COMPARISON,
        rules_identity=None,
        rules_catalog_sha256=None,
        rules_content_sha256=None,
        official_page_snapshots=COMPARISON.official_page_snapshots[:1],
        official_raw_snapshots=(expected,),
        fees_content_sha256=None,
    )
    raw_fetches = 0
    page_fetches = 0

    def fetch_raw(*_args: object, **_kwargs: object) -> object:
        nonlocal raw_fetches
        raw_fetches += 1
        if raw_fetches == 1:
            raise RuntimeError("temporary raw-source timeout")
        return SimpleNamespace(
            content_type=expected.content_type,
            raw_sha256=expected.raw_sha256,
        )

    def fetch_page(*_args: object, **_kwargs: object) -> str:
        nonlocal page_fetches
        page_fetches += 1
        if page_fetches == 1:
            raise RuntimeError("temporary page timeout")
        return "current"

    monkeypatch.setattr(
        mcp_web_comparison,
        "official_page_digest",
        lambda _page: comparison.official_page_snapshots[0].content_sha256,
    )
    monkeypatch.setattr(mcp_web_comparison, "_fetch_official_raw", fetch_raw)
    monkeypatch.setattr(mcp_web_comparison, "_fetch_official_text", fetch_page)
    monkeypatch.setattr(
        mcp_web_comparison,
        "build_release",
        lambda *_: _release_artifacts(tmp_path / "release"),
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "run_codex",
        lambda **_: AgentRun(response={}, elapsed_seconds=1.0),
    )

    reports = mcp_web_comparison.comparison_reports(
        (comparison,),
        model="test-model",
        reasoning="low",
        timeout=1,
    )

    assert raw_fetches == 2
    assert page_fetches == 2
    assert reports[0]["completed"] is True


def test_live_comparison_reports_an_official_source_fetch_failure(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def fail_fetch(*_args: object) -> object:
        raise RuntimeError("official source timed out")

    monkeypatch.setattr(
        mcp_web_comparison,
        "_read_live_rules_catalog",
        fail_fetch,
    )

    assert mcp_web_comparison.run_comparison(COMPARISON, []) == 2

    report = json.loads(capsys.readouterr().out)
    assert report["completed"] is False
    assert report["benchmark_id"] == COMPARISON.benchmark_id
    assert report["source_snapshot"] == {
        "rules_catalog_sha256": RULES_CATALOG_SHA256,
        "official_pages": [
            {
                "url": snapshot.url,
                "content_sha256": snapshot.content_sha256,
            }
            for snapshot in COMPARISON.official_page_snapshots
        ],
        "fees_content_sha256": FEES_CONTENT_SHA256,
        "fees_match_policy": "legal-content-equivalent",
    }
    assert report["oracle_sha256"] == COMPARISON.oracle_sha256
    assert report["evaluator"] == COMPARISON.evaluator
    assert report["source_preflight_error"] == "official source timed out"
    assert report["source_preflight_kind"] == "fetch_error"


def test_live_comparison_reports_official_source_structure_drift(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def changed_structure(*_args: object) -> object:
        raise mcp_web_comparison.ElawsParseError("official Rules structure changed")

    monkeypatch.setattr(
        mcp_web_comparison,
        "fetch_https_text",
        lambda _url, **_kwargs: "fetched official source",
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "_read_live_rules_catalog",
        changed_structure,
    )

    assert mcp_web_comparison.run_comparison(COMPARISON, []) == 2

    report = json.loads(capsys.readouterr().out)
    assert report["completed"] is False
    assert report["source_preflight_error"] == "official Rules structure changed"
    assert report["source_preflight_kind"] == "source_structure_drift"


def test_comparison_batch_fetches_rules_machine_sources_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requested_urls: list[str] = []

    def fetch_source(url: str, **_kwargs: object) -> object:
        requested_urls.append(url)
        return object()

    monkeypatch.setattr(mcp_web_comparison, "fetch_https_source", fetch_source)
    monkeypatch.setattr(
        mcp_web_comparison,
        "read_elaws_document",
        lambda *_args, **_kwargs: SimpleNamespace(
            content="",
            consolidation_from="",
            last_amendment="",
            currency_date="",
        ),
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "parse_rules_catalog",
        lambda *_args, **_kwargs: SimpleNamespace(digest=RULES_CATALOG_SHA256),
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "_read_live_fee_catalog",
        lambda *_: SimpleNamespace(content_digest=FEES_CONTENT_SHA256),
    )
    monkeypatch.setattr(
        mcp_web_comparison,
        "fetch_https_text",
        lambda _url, **_kwargs: "changed official content",
    )

    reports = mcp_web_comparison.comparison_reports(
        (COMPARISON, COMPARISON),
        model="test-model",
        reasoning="low",
        timeout=1,
    )

    assert requested_urls == [
        ELAWS_RULES_URL,
        ELAWS_CURRENCY_URL,
    ]
    assert [report["source_preflight_kind"] for report in reports] == [
        "snapshot_drift",
        "snapshot_drift",
    ]
