from __future__ import annotations

import gc
import time
import tracemalloc
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from math import ceil
from statistics import median
from typing import TypeVar

from ontario_civil_procedure import PalaceSearchResult
from ontario_civil_procedure.model import Form, Provision
from ontario_civil_procedure.palace import search_palace
from ontario_civil_procedure.registry import (
    Registry,
    RegistryQueryError,
    RegistryQueryFailure,
    SearchResult,
)


@dataclass(frozen=True, slots=True)
class RetrievalQuestion:
    scenario_id: str
    source_family: str
    query_form: str
    question: str
    required_provision_ids: tuple[str, ...]
    relevant_provision_ids: tuple[str, ...]
    acceptable_evidence_ids: tuple[tuple[str, frozenset[str]], ...] = ()


@dataclass(frozen=True, slots=True)
class _Measurement:
    seconds: float
    peak_python_bytes: int


@dataclass(frozen=True, slots=True)
class _CaseMeasurement:
    palace: _Measurement
    registry: _Measurement


@dataclass(frozen=True, slots=True)
class RetrievalCase:
    question: RetrievalQuestion
    palace: PalaceSearchResult
    candidates: SearchResult
    form_catalog_ids: frozenset[str]
    measurement: _CaseMeasurement | None = None

    @property
    def required_ids(self) -> frozenset[str]:
        return frozenset(self.question.required_provision_ids)

    @property
    def declared_relevant_ids(self) -> frozenset[str]:
        return frozenset(self.question.relevant_provision_ids)

    @property
    def acceptable_evidence_ids(self) -> dict[str, frozenset[str]]:
        return dict(self.question.acceptable_evidence_ids)

    def evidence_options(self, required_id: str) -> frozenset[str]:
        return frozenset(
            (required_id, *self.acceptable_evidence_ids.get(required_id, ()))
        )

    @property
    def relevant_ids(self) -> frozenset[str]:
        alternatives = frozenset(
            evidence_id
            for required_id in self.required_ids
            for evidence_id in self.evidence_options(required_id)
        )
        return self.declared_relevant_ids | alternatives

    @property
    def room_ids(self) -> frozenset[str]:
        return frozenset(
            provision_id
            for hit in self.palace.hits
            for reference in hit.source_references
            for provision_id in reference.provision_ids
        )

    @property
    def source_hit_ids(self) -> frozenset[str]:
        return frozenset(
            hit.provision.provision_id for hit in self.palace.source_hits
        )

    @property
    def observed_ids(self) -> frozenset[str]:
        return self.room_ids | self.form_catalog_ids | self.source_hit_ids

    @property
    def candidate_ranks(self) -> dict[str, int]:
        return {hit.record_id: hit.rank for hit in self.candidates.hits}

    def satisfying_evidence(
        self,
        evidence_ids: frozenset[str],
    ) -> dict[str, frozenset[str]]:
        return {
            required_id: self.evidence_options(required_id) & evidence_ids
            for required_id in self.required_ids
        }

    @property
    def found_required_ids(self) -> frozenset[str]:
        satisfying = self.satisfying_evidence(self.observed_ids)
        return frozenset(
            required_id
            for required_id, evidence_ids in satisfying.items()
            if evidence_ids
        )

    @property
    def required_candidate_evidence(self) -> dict[str, frozenset[str]]:
        return self.satisfying_evidence(frozenset(self.candidate_ranks))

    @property
    def required_candidate_ranks(self) -> dict[str, int | None]:
        candidate_ranks = self.candidate_ranks
        return {
            required_id: min(
                (
                    candidate_ranks[evidence_id]
                    for evidence_id in evidence_ids
                ),
                default=None,
            )
            for required_id, evidence_ids in self.required_candidate_evidence.items()
        }

    def missing_required_ids(
        self,
        evidence_ids: frozenset[str],
    ) -> frozenset[str]:
        satisfying = self.satisfying_evidence(evidence_ids)
        return frozenset(
            required_id
            for required_id, matches in satisfying.items()
            if not matches
        )

    def report(self, *, diagnose: bool) -> dict[str, object]:
        required = self.required_ids
        relevant = self.relevant_ids
        room = self.room_ids
        observed = self.observed_ids
        source_hit_ids = {
            hit.provision.provision_id for hit in self.palace.source_hits
        }
        satisfying_evidence = self.satisfying_evidence(observed)
        candidate_evidence = self.required_candidate_evidence
        found_required = self.found_required_ids
        missing_required = required - found_required
        missing_candidates = frozenset(
            required_id
            for required_id, evidence_ids in candidate_evidence.items()
            if not evidence_ids
        )
        report: dict[str, object] = {
            "outcome": "retrieved",
            "scenario_id": self.question.scenario_id,
            "source_family": self.question.source_family,
            "query_form": self.question.query_form,
            "required_set_size": len(required),
            "question": self.question.question,
            "required_provision_ids": sorted(required),
            "relevant_provision_ids": sorted(self.declared_relevant_ids),
            "acceptable_evidence_ids": {
                required_id: sorted(evidence_ids)
                for required_id, evidence_ids in sorted(
                    self.acceptable_evidence_ids.items()
                )
                if required_id in required
            },
            "observed_provision_ids": sorted(observed),
            "room_provision_ids": sorted(room),
            "form_catalog_provision_ids": sorted(self.form_catalog_ids),
            "source_hit_ids": [
                hit.provision.provision_id for hit in self.palace.source_hits
            ],
            "source_hits": [
                {
                    "provision_id": hit.provision.provision_id,
                    "rank": hit.rank,
                    "retrieval_score": hit.retrieval_score,
                }
                for hit in self.palace.source_hits
            ],
            "source_candidates": [
                {
                    "provision_id": hit.record_id,
                    "rank": hit.rank,
                    "retrieval_score": hit.retrieval_score,
                    "matched_fields": hit.matched_fields,
                    "excluded_by_room_grounding": hit.record_id in room,
                    "represented_by_form": hit.record_id in self.form_catalog_ids,
                    "selected_as_source_hit": hit.record_id in source_hit_ids,
                }
                for hit in self.candidates.hits
            ],
            "required_candidate_ranks": dict(
                sorted(self.required_candidate_ranks.items())
            ),
            "required_candidate_evidence_ids": {
                required_id: sorted(evidence_ids)
                for required_id, evidence_ids in sorted(candidate_evidence.items())
                if evidence_ids
            },
            "missing_required_candidate_ids": sorted(missing_candidates),
            "satisfying_evidence_ids": {
                required_id: sorted(evidence_ids)
                for required_id, evidence_ids in sorted(satisfying_evidence.items())
                if evidence_ids
            },
            "found_required_ids": sorted(found_required),
            "missing_required_ids": sorted(missing_required),
            "irrelevant_observed_ids": sorted(observed - relevant),
            "direct_required_ids": sorted(
                self.missing_required_ids(room | self.form_catalog_ids)
            ),
            "complete": not missing_required,
            "public_result_truncated": self.palace.truncated,
            "source_hits_truncated": self.palace.source_hits_truncated,
        }
        if diagnose:
            report["required_diagnostics"] = {
                record_id: (
                    "retrieved"
                    if satisfying_evidence[record_id]
                    else "palace_selection_miss"
                    if candidate_evidence[record_id]
                    else "registry_candidate_miss"
                )
                for record_id in sorted(required)
            }
        if self.measurement is not None:
            report["latency_seconds"] = {
                "palace": round(self.measurement.palace.seconds, 6),
                "registry": round(self.measurement.registry.seconds, 6),
            }
            report["peak_python_bytes"] = {
                "palace": self.measurement.palace.peak_python_bytes,
                "registry": self.measurement.registry.peak_python_bytes,
            }
        return report


@dataclass(frozen=True, slots=True)
class RetrievalRefusal:
    question: RetrievalQuestion
    reason: RegistryQueryFailure
    message: str

    def report(self, *, diagnose: bool) -> dict[str, object]:
        del diagnose
        return {
            "outcome": "refused",
            "scenario_id": self.question.scenario_id,
            "source_family": self.question.source_family,
            "query_form": self.question.query_form,
            "question": self.question.question,
            "refusal": {
                "reason": self.reason.value,
                "message": self.message,
            },
        }


RetrievalObservation = RetrievalCase | RetrievalRefusal


@dataclass(frozen=True, slots=True)
class RetrievalCoverage:
    cases: tuple[RetrievalObservation, ...]
    search_limit: int

    def report(self, *, diagnose: bool = False) -> dict[str, object]:
        retrieved = tuple(
            item for item in self.cases if isinstance(item, RetrievalCase)
        )
        report: dict[str, object] = {
            "question_count": len(self.cases),
            "search_limit": self.search_limit,
            **_summary(self.cases, diagnose=diagnose),
            "by_source_family": _grouped_summary(
                self.cases,
                lambda item: item.question.source_family,
                diagnose=diagnose,
            ),
            "by_query_form": _grouped_summary(
                self.cases,
                lambda item: item.question.query_form,
                diagnose=diagnose,
            ),
            "by_required_set_size": _grouped_summary(
                self.cases,
                lambda item: str(
                    len(frozenset(item.question.required_provision_ids))
                ),
                diagnose=diagnose,
            ),
            "cases": tuple(item.report(diagnose=diagnose) for item in self.cases),
        }
        if retrieved and all(item.measurement is not None for item in retrieved):
            report["performance"] = {
                "scope": "descriptive_single_pass_with_tracemalloc",
                "call_order": ("palace", "registry"),
                "palace": _performance(retrieved, "palace"),
                "registry": _performance(retrieved, "registry"),
            }
        return report


def collect_retrieval_coverage(
    registry: Registry,
    questions: tuple[RetrievalQuestion, ...],
    *,
    catalog_provisions: tuple[Provision, ...] = (),
    limit: int = 5,
    measure: bool = False,
) -> RetrievalCoverage:
    """Collect one public Palace and Registry observation per question."""

    if not questions:
        raise ValueError("retrieval coverage requires at least one question")
    if measure and tracemalloc.is_tracing():
        raise RuntimeError("retrieval coverage requires sole allocation tracing")
    if measure:
        gc.collect()
        tracemalloc.start()
    try:
        cases = tuple(
            _collect_case(
                registry,
                question,
                catalog_provisions=catalog_provisions,
                limit=limit,
                measure=measure,
            )
            for question in questions
        )
    finally:
        if measure:
            tracemalloc.stop()
    return RetrievalCoverage(cases=cases, search_limit=limit)


def _collect_case(
    registry: Registry,
    question: RetrievalQuestion,
    *,
    catalog_provisions: tuple[Provision, ...],
    limit: int,
    measure: bool,
) -> RetrievalObservation:
    try:
        palace, palace_measurement = _run(
            lambda: search_palace(registry, question.question, limit=limit),
            measure=measure,
        )
        candidates, registry_measurement = _run(
            lambda: registry.search(
                question.question,
                record_kinds={"provision"},
                limit=40,
            ),
            measure=measure,
        )
    except RegistryQueryError as error:
        return RetrievalRefusal(
            question=question,
            reason=error.reason,
            message=str(error),
        )
    return RetrievalCase(
        question=question,
        palace=palace,
        candidates=candidates,
        form_catalog_ids=frozenset(
            provision_id
            for hit in palace.hits
            for form in hit.forms
            for provision_id in _catalog_provision_ids(form, catalog_provisions)
        ),
        measurement=(
            _CaseMeasurement(
                palace=palace_measurement,
                registry=registry_measurement,
            )
            if measure
            else None
        ),
    )


def _catalog_provision_ids(
    form: Form,
    catalog_provisions: tuple[Provision, ...],
) -> tuple[str, ...]:
    download = str(form.official_download_url)
    return tuple(
        provision.provision_id
        for provision in catalog_provisions
        if provision.text is not None and download in provision.text
    )


ResultT = TypeVar("ResultT")


def _run(
    operation: Callable[[], ResultT],
    *,
    measure: bool,
) -> tuple[ResultT, _Measurement]:
    if not measure:
        return operation(), _Measurement(0.0, 0)
    tracemalloc.reset_peak()
    before, _ = tracemalloc.get_traced_memory()
    started = time.perf_counter()
    result = operation()
    elapsed = time.perf_counter() - started
    _, peak = tracemalloc.get_traced_memory()
    return result, _Measurement(elapsed, max(0, peak - before))


def _summary(
    observations: Sequence[RetrievalObservation],
    *,
    diagnose: bool,
) -> dict[str, object]:
    cases = tuple(
        item for item in observations if isinstance(item, RetrievalCase)
    )
    refusals = tuple(
        item for item in observations if isinstance(item, RetrievalRefusal)
    )
    complete = sum(item.required_ids == item.found_required_ids for item in cases)
    required = sum(len(item.required_ids) for item in cases)
    found = sum(len(item.found_required_ids) for item in cases)
    returned = sum(len(item.observed_ids) for item in cases)
    relevant = sum(len(item.relevant_ids & item.observed_ids) for item in cases)
    source_hits = sum(len(item.source_hit_ids) for item in cases)
    relevant_source_hits = sum(
        len(item.relevant_ids & item.source_hit_ids) for item in cases
    )
    report: dict[str, object] = {
        "attempted_questions": len(observations),
        "retrieved_questions": len(cases),
        "refused_questions": len(refusals),
        "retrieval_metric_denominator_questions": len(cases),
        "refusal_reason_counts": dict(
            sorted(Counter(item.reason.value for item in refusals).items())
        ),
        "complete_questions": complete,
        "complete_question_rate": _rate(complete, len(cases)),
        "required_records_found": found,
        "required_records": required,
        "required_record_recall": _rate(found, required),
        "relevant_records_returned": relevant,
        "records_returned": returned,
        "returned_record_relevance": _rate(relevant, returned),
        "relevant_source_hits": relevant_source_hits,
        "source_hits_returned": source_hits,
        "source_hit_relevance": _rate(relevant_source_hits, source_hits),
        "direct_source_required_questions": sum(
            bool(item.missing_required_ids(item.room_ids | item.form_catalog_ids))
            for item in cases
        ),
    }
    if diagnose:
        report["irrelevant_records_returned"] = returned - relevant
        report["required_record_diagnostics"] = dict(
            sorted(
                Counter(
                    "retrieved"
                    if record_id in item.found_required_ids
                    else "palace_selection_miss"
                    if item.required_candidate_evidence[record_id]
                    else "registry_candidate_miss"
                    for item in cases
                    for record_id in item.required_ids
                ).items()
            )
        )
    return report


def _grouped_summary(
    cases: Sequence[RetrievalObservation],
    label: Callable[[RetrievalObservation], str],
    *,
    diagnose: bool,
) -> dict[str, object]:
    groups: dict[str, list[RetrievalObservation]] = defaultdict(list)
    for item in cases:
        groups[label(item)].append(item)
    return {
        group: _summary(items, diagnose=diagnose)
        for group, items in sorted(groups.items(), key=lambda item: item[0])
    }


def _performance(
    cases: Sequence[RetrievalCase],
    kind: str,
) -> dict[str, int | float]:
    measurements = tuple(
        getattr(item.measurement, kind)
        for item in cases
        if item.measurement is not None
    )
    seconds = sorted(item.seconds for item in measurements)
    allocations = sorted(item.peak_python_bytes for item in measurements)
    p95_index = max(0, ceil(len(seconds) * 0.95) - 1)
    return {
        "calls": len(seconds),
        "total_seconds": round(sum(seconds), 6),
        "median_milliseconds": round(median(seconds) * 1000, 3),
        "p95_milliseconds": round(seconds[p95_index] * 1000, 3),
        "maximum_milliseconds": round(seconds[-1] * 1000, 3),
        "median_peak_python_bytes": int(median(allocations)),
        "maximum_peak_python_bytes": allocations[-1],
    }


def _rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None
