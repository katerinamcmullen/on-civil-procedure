from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from math import ceil
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from typing import Any

from ontario_civil_procedure import (
    AuthorityResult,
    PalaceSearchResult,
    Registry,
    build_release,
    confirm_rule,
    explore_issue,
    explore_issue_journey,
    get_authority,
    search_palace,
)
from ontario_civil_procedure._artifacts import canonical_bytes
from ontario_civil_procedure.model import AuthorityMetadata
from ontario_civil_procedure.packets import GroundedSource
from ontario_civil_procedure.registry import RegistryQueryError

from .lawyer_question_corpus import QUESTIONS
from .lawyer_research_holdout import HOLDOUT_SCENARIOS, HOLDOUT_VERSION
from .operational_cross_source_questions import (
    CROSS_SOURCE_CORPUS_VERSION,
    CROSS_SOURCE_QUESTIONS,
)
from .operational_multi_record_questions import (
    MULTI_RECORD_CORPUS_VERSION,
    SAME_SOURCE_MULTI_RECORD_QUESTIONS,
)
from .operational_question_corpus import (
    OPERATIONAL_QUESTION_VERSION,
    OPERATIONAL_V1_QUESTIONS,
)
from .operational_question_corpus_v2 import (
    OPERATIONAL_V2_CORPUS_VERSION,
    OPERATIONAL_V2_QUESTIONS,
)
from .typed_mcp_results import StructuredMcpResult, returned_record_inventory

PAYLOAD_INTEGRITY_VERSION = "payload-integrity-v3"
DEFAULT_SOURCE = (
    Path(__file__).parents[1] / "data" / "ontario" / "ontario-civil-procedure-v1"
)
DEFAULT_CANDIDATE_BUDGET_BYTES = 512 * 1024
_SEARCH_LIMIT = 5
_JOURNEY_DEPTH = 4
_AUTHORITY_LIMIT = 20
_MAX_MCP_QUERY_CHARS = 1000
_CAPPED_SEARCH_REQUEST = 2_147_483_647
_RULES_AUTHORITY_ID = "authority.rules-of-civil-procedure"
_CORPUS_FILES = (
    "lawyer_question_corpus.py",
    "lawyer_research_holdout.py",
    "operational_question_corpus.py",
    "operational_question_corpus_v2.py",
    "operational_multi_record_questions.py",
    "operational_cross_source_questions.py",
)


@dataclass(frozen=True, slots=True)
class PayloadQuery:
    corpus: str
    query_id: str
    question: str


@dataclass(frozen=True, slots=True)
class _PacketMeasurement:
    case_id: str
    canonical_bytes: int
    typed_total: int
    typed_by_kind: dict[str, int]
    truncated: bool
    source_hits_truncated: bool
    limit_capped: bool


def payload_queries() -> tuple[PayloadQuery, ...]:
    """Return the committed, question-independent payload probe corpus."""

    return (
        *(
            PayloadQuery(
                "lawyer-question-bank",
                f"{item.case_id}:surface-{surface}",
                item.prompts[surface],
            )
            for item in QUESTIONS
            for surface in range(3)
        ),
        *(
            PayloadQuery("lawyer-holdout", item.scenario_id, item.question)
            for item in HOLDOUT_SCENARIOS
        ),
        *(
            PayloadQuery("operational-v1", item.scenario_id, item.question)
            for item in OPERATIONAL_V1_QUESTIONS
        ),
        *(
            PayloadQuery("operational-v2", item.scenario_id, item.question)
            for item in OPERATIONAL_V2_QUESTIONS
        ),
        *(
            PayloadQuery("same-source-multi-record", item.scenario_id, item.question)
            for item in SAME_SOURCE_MULTI_RECORD_QUESTIONS
        ),
        *(
            PayloadQuery("cross-source", item.scenario_id, item.question)
            for item in CROSS_SOURCE_QUESTIONS
        ),
    )


def payload_integrity_report(
    registry: Registry,
    release_value: dict[str, Any],
    *,
    queries: tuple[PayloadQuery, ...] | None = None,
    candidate_budget_bytes: int = DEFAULT_CANDIDATE_BUDGET_BYTES,
) -> dict[str, object]:
    """Measure canonical public-result bytes and typed returned records."""

    if candidate_budget_bytes < 1:
        raise ValueError("candidate payload budget must be positive")
    selected_queries = payload_queries() if queries is None else queries
    if not selected_queries:
        raise ValueError("payload measurement requires at least one search query")

    records = _release_records(release_value)
    issue_ids = _record_ids(records, "issue")
    issue_name_queries = _issue_name_queries(records)
    search_queries = (*selected_queries, *issue_name_queries)
    authority_ids = _record_ids(records, "authority")
    rule_numbers = _rule_numbers(records)
    largest_provisions = _largest_provisions_by_authority(records)
    largest_grounded_provisions, grounded_sizes = (
        _largest_grounded_provisions_by_authority(records)
    )
    provision_counts = _provision_counts_by_authority(records)
    largest_search_grounding = _largest_search_grounded_sources(registry, records)

    search_measurements: list[_PacketMeasurement] = []
    search_results: list[tuple[str, PalaceSearchResult]] = []
    refusal_reasons: Counter[str] = Counter()
    refusal_cases: defaultdict[str, list[str]] = defaultdict(list)
    for query in search_queries:
        case_id = f"{query.corpus}:{query.query_id}"
        try:
            result = search_palace(registry, query.question, limit=_SEARCH_LIMIT)
        except RegistryQueryError as error:
            refusal_reasons[error.reason.value] += 1
            refusal_cases[error.reason.value].append(case_id)
        else:
            if query.corpus == "registry-issue-name-max-echo-mcp-capped":
                result = result.model_copy(
                    update={
                        "requested_limit": _CAPPED_SEARCH_REQUEST,
                        "limit_capped": True,
                    }
                )
            search_measurements.append(_measure_packet(case_id, result))
            search_results.append((case_id, result))

    search_bound_packets = tuple(
        _measure_packet(
            case_id,
            result.model_copy(
                update={
                    "grounded_sources": largest_search_grounding,
                    "grounded_sources_truncated": True,
                }
            ),
        )
        for case_id, result in search_results
    )

    family_packets = {
        "search_palace": tuple(search_measurements),
        "search_palace_largest_grounded_evidence": search_bound_packets,
        "explore_issue": tuple(
            _measure_packet(issue_id, explore_issue(registry, issue_id))
            for issue_id in issue_ids
        ),
        "explore_issue_journey_depth_4": tuple(
            _measure_packet(
                issue_id,
                explore_issue_journey(
                    registry,
                    issue_id,
                    max_depth=_JOURNEY_DEPTH,
                ),
            )
            for issue_id in issue_ids
        ),
        "confirm_rule_group": tuple(
            _measure_packet(number, confirm_rule(registry, number))
            for number in rule_numbers
        ),
        "get_authority_default": tuple(
            _measure_packet(
                authority_id,
                get_authority(
                    registry,
                    authority_id,
                    limit=_AUTHORITY_LIMIT,
                ),
            )
            for authority_id in authority_ids
        ),
        "get_authority_largest_twenty_provisions": tuple(
            _measure_packet(
                authority_id,
                get_authority(
                    registry,
                    authority_id,
                    provision_ids=largest_provisions.get(authority_id, ()),
                ),
            )
            for authority_id in authority_ids
        ),
        "get_authority_largest_grounded_twenty_provisions": tuple(
            _measure_packet(
                authority_id,
                get_authority(
                    registry,
                    authority_id,
                    provision_ids=largest_grounded_provisions.get(authority_id, ()),
                ),
            )
            for authority_id in authority_ids
        ),
    }
    measurements = {
        family: _family_report(
            packets,
            attempted=(len(search_queries) if family == "search_palace" else None),
            refusal_reasons=(refusal_reasons if family == "search_palace" else None),
            refusal_cases=(refusal_cases if family == "search_palace" else None),
        )
        for family, packets in family_packets.items()
    }
    maximum_family, maximum_packet = max(
        (
            (family, packet)
            for family, packets in family_packets.items()
            for packet in packets
        ),
        key=lambda item: (item[1].canonical_bytes, item[0], item[1].case_id),
    )
    maximum_bytes = maximum_packet.canonical_bytes
    maximum_case_id = maximum_packet.case_id
    authority_bounds = _authority_result_bounds(
        registry,
        authority_ids,
        grounded_sizes,
        provision_counts,
    )
    maximum_bound_authority, maximum_bound_bytes = max(
        authority_bounds.items(),
        key=lambda item: (item[1], item[0]),
    )
    maximum_search_bound = max(
        packet.canonical_bytes for packet in search_bound_packets
    )
    maximum_available_bound = max(maximum_bound_bytes, maximum_search_bound)
    decision_reference = max(maximum_bytes, maximum_available_bound)

    return {
        "version": PAYLOAD_INTEGRITY_VERSION,
        "release": {
            "release_id": registry.release_id,
            "release_digest": registry.release_digest,
            "registry_logical_digest": registry.registry_logical_digest,
            "record_counts": dict(sorted(Counter(_record_kinds(records)).items())),
        },
        "inputs": {
            "query_corpora": _query_corpora_report(
                (*selected_queries, *issue_name_queries)
            ),
            "query_corpus_sha256": _digest(
                tuple(
                    {
                        "corpus": item.corpus,
                        "query_id": item.query_id,
                        "question": item.question,
                    }
                    for item in (*selected_queries, *issue_name_queries)
                )
            ),
            "corpus_file_sha256": _corpus_file_digests(),
            "parameters": {
                "search_limit": _SEARCH_LIMIT,
                "maximum_mcp_query_characters": _MAX_MCP_QUERY_CHARS,
                "capped_search_requested_limit": _CAPPED_SEARCH_REQUEST,
                "journey_max_depth": _JOURNEY_DEPTH,
                "authority_default_limit": _AUTHORITY_LIMIT,
                "authority_adversarial_selections": (
                    "up to twenty largest release provision records by canonical "
                    "bytes per authority",
                    "up to twenty largest sums of canonical release provision "
                    "bytes and proposition bytes anchored to each provision or "
                    "its direct children per authority",
                ),
                "search_adversarial_selection": (
                    "each observed search shell with twenty individually grouped "
                    "largest exact provision-and-authority records"
                ),
            },
        },
        "families": measurements,
        "conservative_bounds": {
            "get_authority_any_twenty_provisions": {
                "scope": "get_authority_only",
                "method": (
                    "empty typed authority result plus the twenty largest sums of "
                    "canonical release provision bytes and canonical release "
                    "proposition bytes anchored to each provision or its direct "
                    "children; repeated propositions remain double-counted"
                ),
                "authorities": len(authority_bounds),
                "maximum_bytes": maximum_bound_bytes,
                "maximum_authority_id": maximum_bound_authority,
            },
            "search_palace_any_twenty_grounded_provisions": {
                "scope": "search_palace_grounded_sources",
                "method": (
                    "every observed search shell with its grounded evidence "
                    "replaced by the twenty largest serialized one-provision "
                    "source groups; repeated authority metadata remains "
                    "double-counted"
                ),
                "maximum_bytes": maximum_search_bound,
            },
        },
        "candidate_budget": {
            "bytes": candidate_budget_bytes,
            "status": "owner_approved",
            "assessment_scope": (
                "observed public-result probes plus the conservative "
                "get_authority and search-grounding bounds"
            ),
            "all_measured_packets_fit": maximum_bytes <= candidate_budget_bytes,
            "all_available_conservative_bounds_fit": (
                maximum_available_bound <= candidate_budget_bytes
            ),
            "largest_observed_packet_bytes": maximum_bytes,
            "largest_observed_family": maximum_family,
            "largest_observed_case_id": maximum_case_id,
            "largest_available_conservative_bound_bytes": maximum_available_bound,
            "decision_reference_maximum_bytes": decision_reference,
            "decision_reference_utilization": round(
                decision_reference / candidate_budget_bytes,
                6,
            ),
            "decision_reference_remaining_bytes": (
                candidate_budget_bytes - decision_reference
            ),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--candidate-budget-bytes",
        type=int,
        default=DEFAULT_CANDIDATE_BUDGET_BYTES,
    )
    args = parser.parse_args(argv)

    with TemporaryDirectory(prefix="ontario-payload-integrity-") as temporary:
        artifacts = build_release(args.source, Path(temporary) / "release")
        release_value = json.loads(artifacts.release_json.read_text(encoding="utf-8"))
        if not isinstance(release_value, dict):
            raise ValueError("release JSON must be an object")
        with Registry.open(artifacts.directory) as registry:
            report = payload_integrity_report(
                registry,
                release_value,
                candidate_budget_bytes=args.candidate_budget_bytes,
            )
    encoded = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output is None:
        sys.stdout.write(encoded)
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    return 0 if _budget_fits(report) else 1


def _budget_fits(report: dict[str, object]) -> bool:
    budget = report.get("candidate_budget")
    if not isinstance(budget, dict):
        raise ValueError("payload report has no candidate budget")
    return (
        budget.get("all_measured_packets_fit") is True
        and budget.get("all_available_conservative_bounds_fit") is True
    )


def _measure_packet(
    case_id: str,
    result: StructuredMcpResult,
) -> _PacketMeasurement:
    inventory = returned_record_inventory(result)
    by_kind = {
        "authority": len(inventory.authorities),
        "form": len(inventory.forms),
        "issue": len(inventory.issues),
        "premise": len(inventory.premises),
        "proposition": len(inventory.propositions),
        "provision": len(inventory.provisions),
    }
    return _PacketMeasurement(
        case_id=case_id,
        canonical_bytes=len(canonical_bytes(result.model_dump(mode="json"))),
        typed_total=sum(by_kind.values()),
        typed_by_kind=by_kind,
        truncated=bool(getattr(result, "truncated", False)),
        source_hits_truncated=bool(getattr(result, "source_hits_truncated", False)),
        limit_capped=bool(getattr(result, "limit_capped", False)),
    )


def _family_report(
    measurements: tuple[_PacketMeasurement, ...],
    *,
    attempted: int | None = None,
    refusal_reasons: Counter[str] | None = None,
    refusal_cases: dict[str, list[str]] | None = None,
) -> dict[str, object]:
    refusals = refusal_reasons or Counter()
    canonical = _distribution(
        tuple((item.case_id, item.canonical_bytes) for item in measurements)
    )
    typed = _distribution(
        tuple((item.case_id, item.typed_total) for item in measurements)
    )
    maximum_case_id = canonical["maximum_case_id"]
    maximum = next(
        (item for item in measurements if item.case_id == maximum_case_id),
        None,
    )
    kinds = sorted({kind for item in measurements for kind in item.typed_by_kind})
    return {
        "attempted": attempted if attempted is not None else len(measurements),
        "measured": len(measurements),
        "refused": sum(refusals.values()),
        "refusal_reasons": dict(sorted(refusals.items())),
        "refusal_cases": {
            reason: sorted(case_ids)
            for reason, case_ids in sorted((refusal_cases or {}).items())
        },
        "canonical_bytes": canonical,
        "typed_records_returned": {
            "total": typed,
            "maximum_by_kind": {
                kind: max(
                    (item.typed_by_kind.get(kind, 0) for item in measurements),
                    default=0,
                )
                for kind in kinds
            },
            "at_maximum_byte_packet": (
                {
                    "total": maximum.typed_total,
                    "by_kind": maximum.typed_by_kind,
                }
                if maximum is not None
                else None
            ),
        },
        "signals": {
            "truncated": sum(item.truncated for item in measurements),
            "source_hits_truncated": sum(
                item.source_hits_truncated for item in measurements
            ),
            "limit_capped": sum(item.limit_capped for item in measurements),
        },
    }


def _distribution(
    values: tuple[tuple[str, int], ...],
) -> dict[str, int | float | str | None]:
    if not values:
        return {
            "samples": 0,
            "minimum": None,
            "median": None,
            "p95": None,
            "maximum": None,
            "maximum_case_id": None,
        }
    ordered = sorted(value for _, value in values)
    maximum = ordered[-1]
    maximum_case_id = min(case_id for case_id, value in values if value == maximum)
    return {
        "samples": len(values),
        "minimum": ordered[0],
        "median": _plain_number(median(ordered)),
        "p95": ordered[max(0, ceil(len(ordered) * 0.95) - 1)],
        "maximum": maximum,
        "maximum_case_id": maximum_case_id,
    }


def _plain_number(value: int | float) -> int | float:
    return int(value) if float(value).is_integer() else float(value)


def _release_records(release_value: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    raw_records = release_value.get("records")
    if not isinstance(raw_records, list) or not raw_records:
        raise ValueError("release JSON has no records")
    if not all(isinstance(record, dict) for record in raw_records):
        raise ValueError("release JSON records must be objects")
    return tuple(raw_records)


def _record_kinds(records: tuple[dict[str, Any], ...]) -> tuple[str, ...]:
    return tuple(str(record["record_kind"]) for record in records)


def _record_ids(
    records: tuple[dict[str, Any], ...],
    record_kind: str,
) -> tuple[str, ...]:
    return tuple(
        sorted(
            str(record["record_id"])
            for record in records
            if record.get("record_kind") == record_kind
        )
    )


def _rule_numbers(records: tuple[dict[str, Any], ...]) -> tuple[str, ...]:
    numbers: set[str] = set()
    for record in records:
        payload = record.get("payload")
        if record.get("record_kind") != "provision" or not isinstance(payload, dict):
            continue
        catalog = payload.get("catalog")
        if (
            payload.get("authority_id") == _RULES_AUTHORITY_ID
            and isinstance(catalog, dict)
            and isinstance(number := catalog.get("rule_number"), str)
        ):
            numbers.add(number)
    return tuple(sorted(numbers, key=_numeric_reference_key))


def _issue_name_queries(
    records: tuple[dict[str, Any], ...],
) -> tuple[PayloadQuery, ...]:
    queries: list[PayloadQuery] = []
    for record in records:
        payload = record.get("payload")
        if record.get("record_kind") != "issue" or not isinstance(payload, dict):
            continue
        record_id = record.get("record_id")
        name = payload.get("name")
        if isinstance(record_id, str) and isinstance(name, str):
            queries.append(
                PayloadQuery(
                    "registry-issue-name-max-echo-mcp-capped",
                    record_id,
                    _maximum_echo_query(name),
                )
            )
    return tuple(sorted(queries, key=lambda item: item.query_id))


def _maximum_echo_query(query: str) -> str:
    prefix, separator, suffix = query.partition(" ")
    if not separator:
        spaces = " " * (_MAX_MCP_QUERY_CHARS - (2 * len(query)))
        return f"{query}{spaces}{query}"
    spaces = " " * (_MAX_MCP_QUERY_CHARS - len(prefix) - len(suffix))
    return f"{prefix}{spaces}{suffix}"


def _numeric_reference_key(value: str) -> tuple[int, ...]:
    return tuple(int(part) for part in value.split("."))


def _largest_provisions_by_authority(
    records: tuple[dict[str, Any], ...],
) -> dict[str, tuple[str, ...]]:
    candidates: defaultdict[str, list[tuple[int, str]]] = defaultdict(list)
    for record in records:
        payload = record.get("payload")
        if record.get("record_kind") != "provision" or not isinstance(payload, dict):
            continue
        authority_id = payload.get("authority_id")
        record_id = record.get("record_id")
        if isinstance(authority_id, str) and isinstance(record_id, str):
            candidates[authority_id].append((len(canonical_bytes(record)), record_id))
    return {
        authority_id: tuple(
            record_id
            for _, record_id in sorted(
                candidates[authority_id],
                key=lambda item: (-item[0], item[1]),
            )[:_AUTHORITY_LIMIT]
        )
        for authority_id in sorted(candidates)
    }


def _largest_search_grounded_sources(
    registry: Registry,
    records: tuple[dict[str, Any], ...],
) -> tuple[GroundedSource, ...]:
    authorities: dict[str, AuthorityMetadata] = {}
    candidates: list[tuple[int, str, GroundedSource]] = []
    for record_id in _record_ids(records, "provision"):
        provision = registry.provision(record_id)
        authority = authorities.get(provision.authority_id)
        if authority is None:
            authority = registry.authority(provision.authority_id)
            authorities[provision.authority_id] = authority
        source = GroundedSource(authority=authority, provisions=(provision,))
        candidates.append(
            (
                len(canonical_bytes(source.model_dump(mode="json"))),
                record_id,
                source,
            )
        )
    return tuple(
        source
        for _, _, source in sorted(
            candidates,
            key=lambda item: (-item[0], item[1]),
        )[:_AUTHORITY_LIMIT]
    )


def _largest_grounded_provisions_by_authority(
    records: tuple[dict[str, Any], ...],
) -> tuple[dict[str, tuple[str, ...]], dict[str, tuple[int, ...]]]:
    children_by_parent: defaultdict[str, set[str]] = defaultdict(set)
    for record in records:
        payload = record.get("payload")
        if record.get("record_kind") != "provision" or not isinstance(payload, dict):
            continue
        record_id = record.get("record_id")
        parent_id = payload.get("parent_provision_id")
        if isinstance(record_id, str) and isinstance(parent_id, str):
            children_by_parent[parent_id].add(record_id)

    proposition_bytes: defaultdict[str, int] = defaultdict(int)
    for record in records:
        payload = record.get("payload")
        if record.get("record_kind") != "proposition" or not isinstance(payload, dict):
            continue
        references = payload.get("authority_refs")
        if not isinstance(references, list):
            continue
        size = len(canonical_bytes(record))
        for reference in references:
            if isinstance(reference, dict) and isinstance(
                provision_id := reference.get("provision_id"), str
            ):
                proposition_bytes[provision_id] += size

    candidates: defaultdict[str, list[tuple[int, str]]] = defaultdict(list)
    for record in records:
        payload = record.get("payload")
        if record.get("record_kind") != "provision" or not isinstance(payload, dict):
            continue
        authority_id = payload.get("authority_id")
        record_id = record.get("record_id")
        if isinstance(authority_id, str) and isinstance(record_id, str):
            grounding_bytes = proposition_bytes[record_id] + sum(
                proposition_bytes[child_id]
                for child_id in children_by_parent[record_id]
            )
            candidates[authority_id].append(
                (
                    len(canonical_bytes(record)) + grounding_bytes,
                    record_id,
                )
            )
    largest = {
        authority_id: tuple(
            sorted(candidates[authority_id], key=lambda item: (-item[0], item[1]))[
                :_AUTHORITY_LIMIT
            ]
        )
        for authority_id in sorted(candidates)
    }
    return (
        {
            authority_id: tuple(record_id for _, record_id in values)
            for authority_id, values in largest.items()
        },
        {
            authority_id: tuple(size for size, _ in values)
            for authority_id, values in largest.items()
        },
    )


def _provision_counts_by_authority(
    records: tuple[dict[str, Any], ...],
) -> Counter[str]:
    counts: Counter[str] = Counter()
    for record in records:
        payload = record.get("payload")
        if (
            record.get("record_kind") == "provision"
            and isinstance(payload, dict)
            and isinstance(authority_id := payload.get("authority_id"), str)
        ):
            counts[authority_id] += 1
    return counts


def _authority_result_bounds(
    registry: Registry,
    authority_ids: tuple[str, ...],
    grounded_sizes: dict[str, tuple[int, ...]],
    provision_counts: Counter[str],
) -> dict[str, int]:
    return {
        authority_id: len(
            canonical_bytes(
                AuthorityResult(
                    authority=registry.authority(authority_id),
                    total_provisions=provision_counts[authority_id],
                    truncated=False,
                ).model_dump(mode="json")
            )
        )
        + sum(grounded_sizes.get(authority_id, ()))
        for authority_id in authority_ids
    }


def _query_corpora_report(
    queries: tuple[PayloadQuery, ...],
) -> dict[str, dict[str, object]]:
    grouped: defaultdict[str, list[PayloadQuery]] = defaultdict(list)
    for query in queries:
        grouped[query.corpus].append(query)
    versions = {
        "lawyer-holdout": HOLDOUT_VERSION,
        "operational-v1": OPERATIONAL_QUESTION_VERSION,
        "operational-v2": OPERATIONAL_V2_CORPUS_VERSION,
        "same-source-multi-record": MULTI_RECORD_CORPUS_VERSION,
        "cross-source": CROSS_SOURCE_CORPUS_VERSION,
    }
    return {
        corpus: {
            "count": len(items),
            "sha256": _digest(
                tuple(
                    {"query_id": item.query_id, "question": item.question}
                    for item in items
                )
            ),
            **({"version": versions[corpus]} if corpus in versions else {}),
        }
        for corpus, items in sorted(grouped.items())
    }


def _corpus_file_digests() -> dict[str, str]:
    directory = Path(__file__).parent
    return {
        filename: sha256((directory / filename).read_bytes()).hexdigest()
        for filename in _CORPUS_FILES
    }


def _digest(value: object) -> str:
    return sha256(canonical_bytes(value)).hexdigest()


if __name__ == "__main__":
    sys.exit(main())
