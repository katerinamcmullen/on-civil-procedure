from __future__ import annotations

import argparse
import gc
import json
import platform
import sqlite3
import sys
import time
import tracemalloc
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from hashlib import sha256
from math import ceil
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from typing import Any

from ontario_civil_procedure._registry_contracts import SearchResult
from ontario_civil_procedure.palace import search_palace
from ontario_civil_procedure.registry import Registry
from ontario_civil_procedure.release import build_release

from .operational_cross_source_questions import CROSS_SOURCE_QUESTIONS
from .operational_multi_record_questions import SAME_SOURCE_MULTI_RECORD_QUESTIONS

SEARCH_MAINTAINABILITY_VERSION = "search-maintainability-v1"
DEFAULT_SOURCE = (
    Path(__file__).parents[1] / "data" / "ontario" / "ontario-civil-procedure-v1"
)
_REGISTRY_LIMIT = 8
_PALACE_LIMIT = 5


@dataclass(frozen=True, slots=True)
class ProbeQuestion:
    scenario_id: str
    query: str


def search_maintainability_report(
    registry: Registry,
    questions: tuple[ProbeQuestion, ...] | None = None,
    *,
    repeats: int = 1,
) -> dict[str, object]:
    """Fingerprint public retrieval and measure it without changing its policy."""

    if not 1 <= repeats <= 5:
        raise ValueError("search probe repeats must be between 1 and 5")
    selected = questions or probe_questions()
    if not selected:
        raise ValueError("search probe requires at least one question")

    registry.search(selected[0].query, limit=_REGISTRY_LIMIT)
    search_palace(registry, selected[0].query, limit=_PALACE_LIMIT)

    registry_timings: list[float] = []
    palace_timings: list[float] = []
    expected_case_digests: tuple[dict[str, str], ...] | None = None
    for _ in range(repeats):
        case_digests, round_registry_timings, round_palace_timings = _run_round(
            registry,
            selected,
        )
        if expected_case_digests is None:
            expected_case_digests = case_digests
        elif case_digests != expected_case_digests:
            raise RuntimeError("public search results changed between probe repeats")
        registry_timings.extend(round_registry_timings)
        palace_timings.extend(round_palace_timings)

    assert expected_case_digests is not None
    registry_behavior = tuple(
        {"scenario_id": item["scenario_id"], "sha256": item["registry_sha256"]}
        for item in expected_case_digests
    )
    palace_behavior = tuple(
        {"scenario_id": item["scenario_id"], "sha256": item["palace_sha256"]}
        for item in expected_case_digests
    )
    return {
        "version": SEARCH_MAINTAINABILITY_VERSION,
        "question_count": len(selected),
        "questions_sha256": _digest(
            tuple(asdict(question) for question in selected)
        ),
        "limits": {
            "registry": _REGISTRY_LIMIT,
            "palace": _PALACE_LIMIT,
        },
        "behavior": {
            "sha256": _digest(expected_case_digests),
            "registry_sha256": _digest(registry_behavior),
            "palace_sha256": _digest(palace_behavior),
            "cases": expected_case_digests,
        },
        "performance": {
            "repeats": repeats,
            "registry": _timing_summary(registry_timings),
            "palace": _timing_summary(palace_timings),
            "peak_python_bytes": {
                "registry": _peak_python_bytes(
                    selected,
                    lambda question: registry.search(
                        question.query,
                        limit=_REGISTRY_LIMIT,
                    ),
                ),
                "palace": _peak_python_bytes(
                    selected,
                    lambda question: search_palace(
                        registry,
                        question.query,
                        limit=_PALACE_LIMIT,
                    ),
                ),
            },
        },
        "runtime": {
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            "platform": platform.platform(),
            "machine": platform.machine(),
        },
    }


def probe_questions() -> tuple[ProbeQuestion, ...]:
    return (
        *(
            ProbeQuestion(f"same:{item.scenario_id}", item.question)
            for item in SAME_SOURCE_MULTI_RECORD_QUESTIONS
        ),
        *(
            ProbeQuestion(f"cross:{item.scenario_id}", item.question)
            for item in CROSS_SOURCE_QUESTIONS
        ),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--repeats", type=int, choices=range(1, 6), default=1)
    args = parser.parse_args(argv)

    with TemporaryDirectory(prefix="ontario-search-maintainability-") as temporary:
        artifacts = build_release(args.source, Path(temporary) / "release")
        with Registry.open(artifacts.directory) as registry:
            report = search_maintainability_report(
                registry,
                repeats=args.repeats,
            )
    encoded = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output is None:
        sys.stdout.write(encoded)
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    return 0


def _run_round(
    registry: Registry,
    questions: tuple[ProbeQuestion, ...],
) -> tuple[tuple[dict[str, str], ...], list[float], list[float]]:
    case_digests: list[dict[str, str]] = []
    registry_timings: list[float] = []
    palace_timings: list[float] = []
    for question in questions:
        started = time.perf_counter()
        registry_result = registry.search(question.query, limit=_REGISTRY_LIMIT)
        registry_timings.append(time.perf_counter() - started)

        started = time.perf_counter()
        palace_result = search_palace(
            registry,
            question.query,
            limit=_PALACE_LIMIT,
        )
        palace_timings.append(time.perf_counter() - started)

        registry_sha256 = _digest(_registry_result_value(registry_result))
        palace_sha256 = _digest(palace_result.model_dump(mode="json"))
        case_digests.append(
            {
                "scenario_id": question.scenario_id,
                "registry_sha256": registry_sha256,
                "palace_sha256": palace_sha256,
            }
        )
    return tuple(case_digests), registry_timings, palace_timings


def _registry_result_value(result: SearchResult) -> dict[str, object]:
    return {
        "original_query": result.original_query,
        "normalized_query": result.normalized_query,
        "hits": [
            {
                "record_kind": hit.record_kind,
                "record_id": hit.record_id,
                "display_label": hit.display_label,
                "matched_fields": hit.matched_fields,
                "rank": hit.rank,
                "retrieval_score": hit.retrieval_score,
                "verification_status": hit.verification_status.value,
                "coverage_status": (
                    hit.coverage_status.value
                    if hit.coverage_status is not None
                    else None
                ),
            }
            for hit in result.hits
        ],
        "truncated": result.truncated,
    }


def _peak_python_bytes(
    questions: tuple[ProbeQuestion, ...],
    operation: Callable[[ProbeQuestion], object],
) -> int:
    gc.collect()
    tracemalloc.start()
    try:
        for question in questions:
            operation(question)
        _, peak = tracemalloc.get_traced_memory()
        return peak
    finally:
        tracemalloc.stop()


def _timing_summary(values: Sequence[float]) -> dict[str, int | float]:
    ordered = sorted(values)
    p95_index = max(0, ceil(len(ordered) * 0.95) - 1)
    return {
        "calls": len(ordered),
        "total_seconds": round(sum(ordered), 6),
        "median_milliseconds": round(median(ordered) * 1000, 3),
        "p95_milliseconds": round(ordered[p95_index] * 1000, 3),
        "maximum_milliseconds": round(ordered[-1] * 1000, 3),
    }


def _digest(value: Any) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode()
    return sha256(encoded).hexdigest()


if __name__ == "__main__":
    sys.exit(main())
