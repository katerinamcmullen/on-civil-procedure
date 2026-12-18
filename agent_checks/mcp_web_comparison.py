from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from ontario_civil_procedure import ReleaseArtifacts, build_profile, build_release
from ontario_civil_procedure._elaws import (
    ELAWS_CURRENCY_URL,
    ELAWS_FEES_IDENTITY,
    ELAWS_RULES_IDENTITY,
    ElawsDocument,
    ElawsDocumentIdentity,
    ElawsSourceError,
    read_elaws_document,
)
from ontario_civil_procedure._elaws_rules import (
    ElawsParseError,
    parse_rules_catalog,
)
from ontario_civil_procedure._fee_catalog import (
    FeeCatalog,
    FeeCatalogError,
    parse_fee_catalog,
)
from ontario_civil_procedure._official_html import official_page_digest
from ontario_civil_procedure._official_rules import OfficialRulesCatalog
from ontario_civil_procedure._source_fetch import (
    BinarySourceSnapshot,
    SourceFetchBudget,
    SourceFetchPolicy,
    fetch_https_bytes,
    fetch_https_source,
    fetch_https_text,
)

from .codex import AgentCheckError, AgentRun, McpResult, StdioMcpServer, run_codex
from .reporting import agent_report, compare_runs
from .source_snapshots import RULES_CATALOG_SHA256
from .typed_mcp_results import PUBLIC_MCP_TOOL_NAMES

ROOT = Path(__file__).parents[1]
ONTARIO_RELEASE = ROOT / "data" / "ontario" / "ontario-civil-procedure-v1"
_ELAWS_SOURCE_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.ontario.ca"}),
    accepted_content_types=frozenset({"application/json"}),
    max_redirects=3,
    max_attempts=2,
)
_RAW_SOURCE_CONTENT_TYPES = frozenset(
    {
        "application/json",
        "application/octet-stream",
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "text/html",
        "text/plain",
    }
)
_RAW_SOURCE_MAX_REDIRECTS = 3
_RAW_SOURCE_MAX_ATTEMPTS = 2
_SOURCE_PREFLIGHT_ATTEMPTS = 2


@dataclass(frozen=True, slots=True)
class McpWebComparison:
    benchmark_id: str
    description: str
    scope: str
    temporary_prefix: str
    response_schema: dict[str, Any]
    mcp_prompt: Callable[[], str]
    web_prompt: Callable[[], str]
    expected: Callable[[], Any]
    score: Callable[[dict[str, Any], Any], Any]
    mcp_failures: Callable[
        [dict[str, Any], Any, tuple[McpResult, ...]],
        tuple[str, ...],
    ]
    mcp_evidence: Callable[[Any, tuple[McpResult, ...]], dict[str, Any]] | None = None
    reasoning: str = "medium"
    official_page_snapshots: tuple[OfficialPageSnapshot, ...] = ()
    official_raw_snapshots: tuple[OfficialRawSnapshot, ...] = ()
    oracle_sha256: str | None = None
    evaluator: dict[str, str] | None = None
    rules_content_sha256: str | None = None
    fees_content_sha256: str | None = None
    release_source: Path = ONTARIO_RELEASE
    rules_identity: ElawsDocumentIdentity | None = ELAWS_RULES_IDENTITY
    rules_catalog_sha256: str | None = RULES_CATALOG_SHA256


@dataclass(frozen=True, slots=True)
class OfficialPageSnapshot:
    url: str
    content_sha256: str


@dataclass(frozen=True, slots=True)
class OfficialRawSnapshot:
    url: str
    content_type: str
    raw_sha256: str


def run_comparison(
    comparison: McpWebComparison,
    argv: list[str] | None = None,
) -> int:
    parser = argparse.ArgumentParser(description=comparison.description)
    parser.add_argument("--model", default="gpt-5.6-luna")
    parser.add_argument("--reasoning", default=comparison.reasoning)
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--skip-web", action="store_true")
    args = parser.parse_args(argv)

    report = comparison_reports(
        (comparison,),
        model=args.model,
        reasoning=args.reasoning,
        timeout=args.timeout,
        skip_web=args.skip_web,
    )[0]
    _print_report(report)
    return comparison_exit_code(report)


def comparison_reports(
    comparisons: tuple[McpWebComparison, ...],
    *,
    model: str,
    reasoning: str,
    timeout: int,
    skip_web: bool = False,
    workers: int = 1,
    counterbalance_arms: bool = False,
) -> tuple[dict[str, Any], ...]:
    if not comparisons:
        return ()
    if workers < 1:
        raise ValueError("comparison workers must be positive")
    release_source = comparisons[0].release_source
    rules_identity = comparisons[0].rules_identity
    if any(
        comparison.release_source != release_source
        or comparison.rules_identity != rules_identity
        for comparison in comparisons[1:]
    ):
        raise ValueError("one comparison batch must use one release and Rules source")

    preflight_reports: dict[int, dict[str, Any]] = {}
    source_cache: dict[str, str] = {}
    raw_source_cache: dict[
        OfficialRawSnapshot,
        BinarySourceSnapshot | ValueError,
    ] = {}

    def cached_fetch(url: str) -> str:
        if url not in source_cache:
            source_cache[url] = _fetch_official_text_with_retry(url)
        return source_cache[url]

    raw_snapshot_count = len(
        {
            snapshot
            for comparison in comparisons
            for snapshot in comparison.official_raw_snapshots
        }
    )
    raw_budget = (
        _official_raw_budget(raw_snapshot_count) if raw_snapshot_count else None
    )

    def cached_fetch_raw(expected: OfficialRawSnapshot) -> BinarySourceSnapshot:
        if expected not in raw_source_cache:
            assert raw_budget is not None
            try:
                raw_source_cache[expected] = _fetch_official_raw_with_retry(
                    expected,
                    budget=raw_budget,
                )
            except ValueError as error:
                raw_source_cache[expected] = error
        result = raw_source_cache[expected]
        if isinstance(result, ValueError):
            raise result
        return result

    live_catalog: OfficialRulesCatalog | None = None
    live_fee_catalog: FeeCatalog | None = None
    shared_preflight_error: tuple[str, str] | None = None
    fee_preflight_error: tuple[str, str] | None = None
    if not skip_web:
        if rules_identity is not None:
            try:
                live_catalog = _read_live_rules_catalog(rules_identity)
            except (ElawsParseError, ElawsSourceError) as error:
                shared_preflight_error = (str(error), "source_structure_drift")
            except RuntimeError as error:
                shared_preflight_error = (str(error), "fetch_error")
            except ValueError as error:
                shared_preflight_error = (str(error), "source_configuration_error")

        if shared_preflight_error is None and any(
            comparison.fees_content_sha256 is not None for comparison in comparisons
        ):
            try:
                live_fee_catalog = _read_live_fee_catalog()
            except (FeeCatalogError, ElawsSourceError) as error:
                fee_preflight_error = (str(error), "source_structure_drift")
            except RuntimeError as error:
                fee_preflight_error = (str(error), "fetch_error")
            except ValueError as error:
                fee_preflight_error = (str(error), "source_configuration_error")

        for index, comparison in enumerate(comparisons):
            if shared_preflight_error is not None:
                message, kind = shared_preflight_error
                preflight_reports[index] = {
                    "completed": False,
                    **_comparison_identity(comparison),
                    "source_preflight_error": message,
                    "source_preflight_kind": kind,
                }
                continue
            if (
                comparison.fees_content_sha256 is not None
                and fee_preflight_error is not None
            ):
                message, kind = fee_preflight_error
                preflight_reports[index] = {
                    "completed": False,
                    **_comparison_identity(comparison),
                    "source_preflight_error": message,
                    "source_preflight_kind": kind,
                }
                continue
            try:
                preflight_failure = _source_preflight_failure(
                    comparison,
                    live_catalog=live_catalog,
                    live_fee_catalog=live_fee_catalog,
                    fetch_text=cached_fetch,
                    fetch_raw=cached_fetch_raw,
                )
            except (ElawsParseError, ElawsSourceError) as error:
                preflight_reports[index] = {
                    "completed": False,
                    **_comparison_identity(comparison),
                    "source_preflight_error": str(error),
                    "source_preflight_kind": "source_structure_drift",
                }
                continue
            except RuntimeError as error:
                preflight_reports[index] = {
                    "completed": False,
                    **_comparison_identity(comparison),
                    "source_preflight_error": str(error),
                    "source_preflight_kind": "fetch_error",
                }
                continue
            except ValueError as error:
                preflight_reports[index] = {
                    "completed": False,
                    **_comparison_identity(comparison),
                    "source_preflight_error": str(error),
                    "source_preflight_kind": "source_configuration_error",
                }
                continue
            if preflight_failure is not None:
                preflight_reports[index] = {
                    "completed": False,
                    **_comparison_identity(comparison),
                    **preflight_failure,
                }

    if len(preflight_reports) == len(comparisons):
        return tuple(preflight_reports[index] for index in range(len(comparisons)))

    with tempfile.TemporaryDirectory(prefix=comparisons[0].temporary_prefix) as name:
        temporary = Path(name)
        artifacts = _build_release_target(release_source, temporary / "release")
        mcp_release = _release_identity(artifacts)
        server = StdioMcpServer(
            name="ontario",
            command=sys.executable,
            args=(
                "-m",
                "ontario_civil_procedure.mcp_server",
                str(artifacts.directory),
            ),
        )
        reports: list[dict[str, Any] | None] = [None] * len(comparisons)
        for index, report in preflight_reports.items():
            reports[index] = report

        def execute(index: int) -> tuple[int, dict[str, Any]]:
            arm_order = (
                ("mcp", "web")
                if not counterbalance_arms or index % 2 == 0
                else ("web", "mcp")
            )
            report = _comparison_report(
                comparisons[index],
                model=model,
                reasoning=reasoning,
                timeout=timeout,
                skip_web=skip_web,
                temporary=temporary / f"comparison-{index + 1}",
                server=server,
                arm_order=arm_order,
            )
            report["mcp_release"] = mcp_release
            return index, report

        pending = tuple(
            index for index, report in enumerate(reports) if report is None
        )
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(execute, index): index for index in pending}
            for future in as_completed(futures):
                index, report = future.result()
                reports[index] = report
    if any(report is None for report in reports):
        raise RuntimeError("comparison batch did not produce every report")
    return tuple(report for report in reports if report is not None)


def _build_release_target(source: Path, output: Path) -> ReleaseArtifacts:
    """Build either a standalone source directory or a composed profile."""

    if source.is_file():
        return build_profile(source, output)
    return build_release(source, output)


def comparison_exit_code(report: dict[str, Any]) -> int:
    if not report.get("completed"):
        return 2
    if "web" not in report:
        return 0 if report["mcp"]["passed"] else 1
    return 0 if report.get("claim_passed") else 1


def _release_identity(artifacts: ReleaseArtifacts) -> dict[str, str]:
    return {
        "release_id": artifacts.release_id,
        "release_digest": artifacts.release_digest,
        "registry_logical_digest": artifacts.registry_logical_digest,
    }


def _comparison_report(
    comparison: McpWebComparison,
    *,
    model: str,
    reasoning: str,
    timeout: int,
    skip_web: bool,
    temporary: Path,
    server: StdioMcpServer,
    arm_order: tuple[str, str] = ("mcp", "web"),
) -> dict[str, Any]:
    mcp_workdir = temporary / "mcp-workdir"
    web_workdir = temporary / "web-workdir"
    mcp_workdir.mkdir(parents=True)
    web_workdir.mkdir()
    expected = comparison.expected()

    web_run: AgentRun | None = None
    if not skip_web and arm_order[0] == "web":
        try:
            web_run = run_codex(
                prompt=comparison.web_prompt(),
                response_schema=comparison.response_schema,
                model=model,
                reasoning=reasoning,
                workdir=web_workdir,
                temporary=temporary / "web-agent",
                timeout_seconds=timeout,
                enable_web=True,
            )
        except AgentCheckError as error:
            return {
                "completed": False,
                **_comparison_identity(comparison),
                "arm_order": list(arm_order),
                "web_error": str(error),
            }

    try:
        mcp_run = run_codex(
            prompt=comparison.mcp_prompt(),
            response_schema=comparison.response_schema,
            model=model,
            reasoning=reasoning,
            workdir=mcp_workdir,
            temporary=temporary / "mcp-agent",
            timeout_seconds=timeout,
            mcp_server=server,
        )
    except AgentCheckError as error:
        return {
            "completed": False,
            **_comparison_identity(comparison),
            "arm_order": list(arm_order),
            "mcp_error": str(error),
        }

    mcp_score = comparison.score(mcp_run.response, expected)
    evidence_results = tuple(
        result
        for result in mcp_run.mcp_results
        if result.tool_name is None or result.tool_name in PUBLIC_MCP_TOOL_NAMES
    )
    mcp_report = agent_report(
        mcp_run,
        model=model,
        reasoning=reasoning,
        score=mcp_score.points,
        score_maximum=mcp_score.maximum,
        failures=(
            *mcp_score.failures,
            *_unexpected_tool_failures(
                (*mcp_run.tool_calls, *mcp_run.failed_tool_calls),
                allowed=PUBLIC_MCP_TOOL_NAMES.__contains__,
                arm="MCP",
            ),
            *comparison.mcp_failures(
                mcp_run.response,
                expected,
                evidence_results,
            ),
        ),
        score_name="common_score",
    )
    mcp_report.update(source_quality_metrics(mcp_score))
    if comparison.mcp_evidence is not None:
        mcp_report["evidence"] = comparison.mcp_evidence(
            expected,
            evidence_results,
        )
    if skip_web:
        return {
            "completed": True,
            **_comparison_identity(comparison),
            "arm_order": ["mcp"],
            "mcp": mcp_report,
        }

    if web_run is None:
        try:
            web_run = run_codex(
                prompt=comparison.web_prompt(),
                response_schema=comparison.response_schema,
                model=model,
                reasoning=reasoning,
                workdir=web_workdir,
                temporary=temporary / "web-agent",
                timeout_seconds=timeout,
                enable_web=True,
            )
        except AgentCheckError as error:
            return {
                "completed": False,
                **_comparison_identity(comparison),
                "arm_order": list(arm_order),
                "mcp": mcp_report,
                "web_error": str(error),
            }

    web_score = comparison.score(web_run.response, expected)
    web_failures = [
        *_unexpected_tool_failures(
            (*web_run.tool_calls, *web_run.failed_tool_calls),
            allowed=lambda call: call == "web_search",
            arm="web",
        ),
    ]
    if "web_search" not in web_run.tool_calls:
        web_failures.append("web arm did not complete a web search")
    web_report = agent_report(
        web_run,
        model=model,
        reasoning=reasoning,
        score=web_score.points,
        score_maximum=web_score.maximum,
        failures=(*web_score.failures, *web_failures),
        score_name="common_score",
    )
    web_report.update(source_quality_metrics(web_score))
    web_report["valid"] = not web_failures
    claim_failures = comparison_claim_failures(mcp_report, web_report)
    report = {
        "completed": True,
        **_comparison_identity(comparison),
        "arm_order": list(arm_order),
        "scope": comparison.scope,
        "mcp": mcp_report,
        "web": web_report,
        "claim_passed": not claim_failures,
        "claim_failures": list(claim_failures),
        "comparison": compare_runs(
            "mcp",
            mcp_run,
            mcp_score.points,
            "web",
            web_run,
            web_score.points,
        ),
    }
    return report


def accepted_source_snapshot(comparison: McpWebComparison) -> dict[str, Any]:
    snapshot: dict[str, Any] = {
        "official_pages": [
            {
                "url": snapshot.url,
                "content_sha256": snapshot.content_sha256,
            }
            for snapshot in comparison.official_page_snapshots
        ],
    }
    if comparison.rules_catalog_sha256 is not None:
        snapshot["rules_catalog_sha256"] = comparison.rules_catalog_sha256
    if comparison.official_raw_snapshots:
        snapshot["official_raw_sources"] = [
            {
                "url": item.url,
                "content_type": item.content_type,
                "raw_sha256": item.raw_sha256,
            }
            for item in comparison.official_raw_snapshots
        ]
    if comparison.rules_content_sha256 is not None:
        snapshot["rules_content_sha256"] = comparison.rules_content_sha256
        snapshot["rules_match_policy"] = "legal-content-equivalent"
    if comparison.fees_content_sha256 is not None:
        snapshot["fees_content_sha256"] = comparison.fees_content_sha256
        snapshot["fees_match_policy"] = "legal-content-equivalent"
    return snapshot


def _comparison_identity(comparison: McpWebComparison) -> dict[str, Any]:
    identity: dict[str, Any] = {
        "benchmark_id": comparison.benchmark_id,
        "source_snapshot": accepted_source_snapshot(comparison),
    }
    if comparison.oracle_sha256 is not None:
        identity["oracle_sha256"] = comparison.oracle_sha256
    if comparison.evaluator is not None:
        identity["evaluator"] = comparison.evaluator
    return identity


def comparison_claim_failures(
    mcp_report: dict[str, Any],
    web_report: dict[str, Any],
) -> tuple[str, ...]:
    failures: list[str] = []
    if not mcp_report.get("passed"):
        failures.append("MCP arm failed its accepted oracle")
    if not web_report.get("valid", True):
        failures.append("web arm was not a valid comparison run")
    if int(mcp_report.get("common_score", -1)) <= int(
        web_report.get("common_score", -1)
    ):
        failures.append("MCP common score did not exceed web")
    return tuple(failures)


def source_quality_metrics(score: Any) -> dict[str, Any]:
    required_found = int(getattr(score, "required_references_found", 0))
    required_total = int(getattr(score, "required_references_total", 0))
    relevant = int(getattr(score, "accepted_references", 0))
    essential = int(getattr(score, "essential_references", 0))
    selected = int(getattr(score, "selected_references", 0))
    source_identities_found = int(getattr(score, "required_source_identities_found", 0))
    source_identities_total = int(getattr(score, "required_source_identities_total", 0))
    official_links_found = int(getattr(score, "official_links_found", 0))
    official_links_total = int(getattr(score, "official_links_total", 0))
    if required_total == 0 and selected == 0 and official_links_total == 0:
        return {}
    metrics = {
        "final_source_identity_recall": {
            "found": source_identities_found,
            "required": source_identities_total,
            "rate": (
                round(source_identities_found / source_identities_total, 4)
                if source_identities_total
                else None
            ),
        },
        "exact_pinpoint_recall": {
            "found": required_found,
            "required": required_total,
            "rate": (
                round(required_found / required_total, 4) if required_total else None
            ),
        },
        "official_link_validity": {
            "found": official_links_found,
            "required": official_links_total,
            "rate": (
                round(official_links_found / official_links_total, 4)
                if official_links_total
                else None
            ),
        },
        "source_currentness": {
            "current": int(getattr(score, "current_links", 0)),
            "stale": int(getattr(score, "stale_links", 0)),
            "unknown": int(getattr(score, "unknown_currentness_links", 0)),
            "required": official_links_total,
        },
        "schema_conformant": bool(getattr(score, "schema_conformant", False)),
    }
    if bool(getattr(score, "citation_selection_scored", True)):
        metrics.update(
            {
                "citation_relevance_precision": {
                    "relevant": relevant,
                    "selected": selected,
                    "rate": round(relevant / selected, 4) if selected else None,
                },
                "citation_minimality": {
                    "essential": essential,
                    "selected": selected,
                    "rate": round(essential / selected, 4) if selected else None,
                },
            }
        )
    return metrics


def _unexpected_tool_failures(
    tool_calls: tuple[str, ...],
    *,
    allowed: Callable[[str], bool],
    arm: str,
) -> tuple[str, ...]:
    unexpected = tuple(dict.fromkeys(call for call in tool_calls if not allowed(call)))
    if not unexpected:
        return ()
    return (f"{arm} arm used disallowed tools: {', '.join(unexpected)}",)


def _source_preflight_failure(
    comparison: McpWebComparison,
    *,
    live_catalog: OfficialRulesCatalog | None,
    live_fee_catalog: FeeCatalog | None = None,
    fetch_text: Callable[[str], str] | None = None,
    fetch_raw: Callable[[OfficialRawSnapshot], BinarySourceSnapshot] | None = None,
) -> dict[str, str] | None:
    fetch = _fetch_official_text_with_retry if fetch_text is None else fetch_text
    raw_fetch = _fetch_official_raw_with_retry_once if fetch_raw is None else fetch_raw
    expected_catalog = comparison.rules_catalog_sha256
    if expected_catalog is not None and live_catalog is None:
        raise ValueError("live official Rules catalog was not loaded")
    if (
        expected_catalog is not None
        and live_catalog is not None
        and live_catalog.digest != expected_catalog
    ):
        expected_content = comparison.rules_content_sha256
        if expected_content is None or live_catalog.content_digest != expected_content:
            return {
                "source_preflight_error": (
                    "the live official Rules source no longer matches the accepted "
                    "benchmark snapshot; refresh and review the oracle"
                ),
                "source_preflight_kind": "snapshot_drift",
                "live_catalog_sha256": live_catalog.digest,
                "expected_catalog_sha256": expected_catalog,
            }
    expected_fees_content = comparison.fees_content_sha256
    if expected_fees_content is not None:
        if live_fee_catalog is None:
            raise ValueError("live official fee catalog was not loaded")
        if live_fee_catalog.content_digest != expected_fees_content:
            return {
                "source_preflight_error": (
                    "the live official fee regulation no longer matches the "
                    "accepted benchmark snapshot; refresh and review the oracle"
                ),
                "source_preflight_kind": "snapshot_drift",
                "source_url": "https://www.ontario.ca/laws/regulation/920293",
                "live_content_sha256": live_fee_catalog.content_digest,
                "expected_content_sha256": expected_fees_content,
            }
    for page_snapshot in comparison.official_page_snapshots:
        page = fetch(page_snapshot.url)
        observed = official_page_digest(page)
        if observed != page_snapshot.content_sha256:
            return {
                "source_preflight_error": (
                    "an official page no longer matches the accepted benchmark "
                    "snapshot; refresh and review the oracle"
                ),
                "source_preflight_kind": "snapshot_drift",
                "source_url": page_snapshot.url,
                "live_content_sha256": observed,
                "expected_content_sha256": page_snapshot.content_sha256,
            }
    for raw_snapshot in comparison.official_raw_snapshots:
        observed_raw = raw_fetch(raw_snapshot)
        if (
            observed_raw.content_type != raw_snapshot.content_type
            or observed_raw.raw_sha256 != raw_snapshot.raw_sha256
        ):
            return {
                "source_preflight_error": (
                    "an official raw source no longer matches the accepted "
                    "benchmark snapshot; refresh and review the oracle"
                ),
                "source_preflight_kind": "snapshot_drift",
                "source_url": raw_snapshot.url,
                "live_content_type": observed_raw.content_type,
                "expected_content_type": raw_snapshot.content_type,
                "live_raw_sha256": observed_raw.raw_sha256,
                "expected_raw_sha256": raw_snapshot.raw_sha256,
            }
    return None


def _retry_transient_source_fetch[T](fetch: Callable[[], T]) -> T:
    last_error: RuntimeError | None = None
    for _attempt in range(_SOURCE_PREFLIGHT_ATTEMPTS):
        try:
            return fetch()
        except RuntimeError as error:
            last_error = error
    assert last_error is not None
    raise last_error


def _official_raw_budget(snapshot_count: int) -> SourceFetchBudget:
    request_limit = (
        snapshot_count
        * _SOURCE_PREFLIGHT_ATTEMPTS
        * _RAW_SOURCE_MAX_ATTEMPTS
        * (_RAW_SOURCE_MAX_REDIRECTS + 1)
    )
    return SourceFetchBudget(
        max_requests=request_limit,
        max_bytes=120_000_000,
        timeout_seconds=240.0 * _SOURCE_PREFLIGHT_ATTEMPTS,
    )


def _fetch_official_raw_with_retry_once(
    expected: OfficialRawSnapshot,
) -> BinarySourceSnapshot:
    return _fetch_official_raw_with_retry(
        expected,
        budget=_official_raw_budget(1),
    )


def _fetch_official_raw_with_retry(
    expected: OfficialRawSnapshot,
    *,
    budget: SourceFetchBudget,
) -> BinarySourceSnapshot:
    return _retry_transient_source_fetch(
        lambda: _fetch_official_raw(expected, budget=budget)
    )


def _fetch_official_raw(
    expected: OfficialRawSnapshot,
    *,
    budget: SourceFetchBudget,
) -> BinarySourceSnapshot:
    host = urlsplit(expected.url).hostname
    if host is None:
        raise ValueError("official raw source URL requires a host")
    policy = SourceFetchPolicy(
        allowed_hosts=frozenset((host,)),
        accepted_content_types=_RAW_SOURCE_CONTENT_TYPES | {expected.content_type},
        max_redirects=_RAW_SOURCE_MAX_REDIRECTS,
        max_attempts=_RAW_SOURCE_MAX_ATTEMPTS,
    )
    return fetch_https_bytes(expected.url, policy=policy, budget=budget)


def _read_live_rules_catalog(
    identity: ElawsDocumentIdentity = ELAWS_RULES_IDENTITY,
) -> OfficialRulesCatalog:
    document = _read_live_elaws_document(identity)
    return parse_rules_catalog(
        document.content,
        consolidation_from=document.consolidation_from,
        last_amendment=document.last_amendment,
        currency_date=document.currency_date,
        rules_url=f"https://www.ontario.ca/laws/{identity.alias}",
    )


def _read_live_fee_catalog() -> FeeCatalog:
    document = _read_live_elaws_document(ELAWS_FEES_IDENTITY)
    return parse_fee_catalog(
        document.content,
        consolidation_from=document.consolidation_from,
        last_amendment=document.last_amendment,
        currency_date=document.currency_date,
    )


def _read_live_elaws_document(expected: ElawsDocumentIdentity) -> ElawsDocument:
    request_limit = (
        2 * _ELAWS_SOURCE_POLICY.max_attempts * (_ELAWS_SOURCE_POLICY.max_redirects + 1)
    )
    budget = SourceFetchBudget(
        max_requests=request_limit,
        max_bytes=_ELAWS_SOURCE_POLICY.max_response_bytes * request_limit,
        timeout_seconds=120.0,
    )
    document = read_elaws_document(
        fetch_https_source(
            expected.source_url,
            policy=_ELAWS_SOURCE_POLICY,
            budget=budget,
        ),
        fetch_https_source(
            ELAWS_CURRENCY_URL,
            policy=_ELAWS_SOURCE_POLICY,
            budget=budget,
        ),
        expected=expected,
    )
    return document


def _fetch_official_text(url: str) -> str:
    return fetch_https_text(url, timeout_seconds=120)


def _fetch_official_text_with_retry(url: str) -> str:
    return _retry_transient_source_fetch(lambda: _fetch_official_text(url))


def _print_report(report: dict[str, Any]) -> None:
    print(json.dumps(report, indent=2))
