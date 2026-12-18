from __future__ import annotations

from collections.abc import Iterable, Mapping, Set
from dataclasses import dataclass

from ontario_civil_procedure import (
    AuthorityResult,
    IssueExplorationResult,
    IssueJourneyResult,
    PalaceSearchHit,
    PalaceSearchResult,
    RuleConfirmationResult,
)
from ontario_civil_procedure._rule_structure import is_rule_passage_id
from ontario_civil_procedure.model import Provision
from ontario_civil_procedure.packets import SourceSearchHit

from .codex import McpResult
from .typed_mcp_results import (
    StructuredMcpResult,
    discovered_record_ids,
    merge_record_inventories,
    returned_record_inventory,
    structured_mcp_results,
)


@dataclass(frozen=True, slots=True)
class EvidenceCoverage:
    required_provision_ids: frozenset[str]
    observed_provision_ids: frozenset[str]
    required_authority_ids: frozenset[str]
    observed_authority_ids: frozenset[str]
    required_form_ids: frozenset[str]
    observed_form_ids: frozenset[str]
    satisfying_alternative_ids: tuple[tuple[str, tuple[str, ...]], ...] = ()

    @property
    def alternatively_satisfied_ids(self) -> frozenset[str]:
        return frozenset(
            required_id for required_id, _ in self.satisfying_alternative_ids
        )

    @property
    def missing_provision_ids(self) -> frozenset[str]:
        return (
            self.required_provision_ids
            - self.observed_provision_ids
            - self.alternatively_satisfied_ids
        )

    @property
    def missing_authority_ids(self) -> frozenset[str]:
        return (
            self.required_authority_ids
            - self.observed_authority_ids
            - self.alternatively_satisfied_ids
        )

    @property
    def missing_form_ids(self) -> frozenset[str]:
        return (
            self.required_form_ids
            - self.observed_form_ids
            - self.alternatively_satisfied_ids
        )

    @property
    def complete(self) -> bool:
        return not (
            self.missing_provision_ids
            or self.missing_authority_ids
            or self.missing_form_ids
        )

    def failures(self) -> tuple[str, ...]:
        failures: list[str] = []
        if self.missing_provision_ids:
            failures.append(
                "MCP results did not expose required provisions: "
                + ", ".join(sorted(self.missing_provision_ids))
            )
        if self.missing_authority_ids:
            failures.append(
                "MCP results did not expose required authorities: "
                + ", ".join(sorted(self.missing_authority_ids))
            )
        if self.missing_form_ids:
            failures.append(
                "MCP results did not expose required forms: "
                + ", ".join(sorted(self.missing_form_ids))
            )
        return tuple(failures)

    def report(self) -> dict[str, object]:
        missing_ids = sorted(
            self.missing_provision_ids
            | self.missing_authority_ids
            | self.missing_form_ids
        )
        return {
            "complete": self.complete,
            "required_records_found": (
                len(self.required_provision_ids)
                + len(self.required_authority_ids)
                + len(self.required_form_ids)
                - len(missing_ids)
            ),
            "required_records_total": (
                len(self.required_provision_ids)
                + len(self.required_authority_ids)
                + len(self.required_form_ids)
            ),
            "missing_record_ids": missing_ids,
            "provisions": _evidence_kind_report(
                self.required_provision_ids,
                self.observed_provision_ids,
                self.alternatively_satisfied_ids,
            ),
            "authorities": _evidence_kind_report(
                self.required_authority_ids,
                self.observed_authority_ids,
                self.alternatively_satisfied_ids,
            ),
            "forms": _evidence_kind_report(
                self.required_form_ids,
                self.observed_form_ids,
                self.alternatively_satisfied_ids,
            ),
            "satisfying_alternative_ids": {
                required_id: list(evidence_ids)
                for required_id, evidence_ids in self.satisfying_alternative_ids
            },
        }


@dataclass(frozen=True, slots=True)
class _EvidencePolicy:
    required_ids: frozenset[str]
    acceptable_ids: Mapping[str, frozenset[str]]

    def satisfied_ids(self, observed_ids: Set[str]) -> set[str]:
        return {
            required_id
            for required_id in self.required_ids
            if required_id in observed_ids
            or self.acceptable_ids.get(required_id, frozenset()) & observed_ids
        }

    def satisfying_alternatives(
        self,
        observed_ids: Set[str],
    ) -> tuple[tuple[str, tuple[str, ...]], ...]:
        return tuple(
            (required_id, tuple(sorted(matches)))
            for required_id in sorted(self.required_ids - observed_ids)
            if (
                matches := self.acceptable_ids.get(required_id, frozenset())
                & observed_ids
            )
        )

    def requirements_for(self, evidence_id: str) -> frozenset[str]:
        return frozenset(
            required_id
            for required_id in self.required_ids
            if evidence_id == required_id
            or evidence_id in self.acceptable_ids.get(required_id, frozenset())
        )


def evidence_call_failures(
    results: tuple[McpResult, ...],
    *,
    required_provision_ids: frozenset[str],
    required_authority_ids: frozenset[str],
    required_form_ids: frozenset[str] = frozenset(),
    acceptable_evidence_ids: Mapping[str, frozenset[str]] | None = None,
) -> tuple[str, ...]:
    """Check retrieved source evidence without prescribing how it was found."""

    return evidence_call_coverage(
        results,
        required_provision_ids=required_provision_ids,
        required_authority_ids=required_authority_ids,
        required_form_ids=required_form_ids,
        acceptable_evidence_ids=acceptable_evidence_ids,
    ).failures()


def evidence_call_coverage(
    results: tuple[McpResult, ...],
    *,
    required_provision_ids: frozenset[str],
    required_authority_ids: frozenset[str],
    required_form_ids: frozenset[str] = frozenset(),
    acceptable_evidence_ids: Mapping[str, frozenset[str]] | None = None,
) -> EvidenceCoverage:
    """Return required and observed evidence without prescribing retrieval shape."""

    return _evidence_coverage(
        structured_mcp_results(results),
        required_provision_ids=required_provision_ids,
        required_authority_ids=required_authority_ids,
        required_form_ids=required_form_ids,
        acceptable_evidence_ids=acceptable_evidence_ids,
    )


def _evidence_coverage(
    results: tuple[StructuredMcpResult, ...],
    *,
    required_provision_ids: frozenset[str],
    required_authority_ids: frozenset[str],
    required_form_ids: frozenset[str] = frozenset(),
    acceptable_evidence_ids: Mapping[str, frozenset[str]] | None = None,
) -> EvidenceCoverage:
    """Collect evidence from already validated public result models."""

    provision_ids: set[str] = set()
    authority_ids: set[str] = set()
    form_ids: set[str] = set()

    for result in results:
        if isinstance(result, PalaceSearchResult):
            for hit in result.hits:
                form_ids.update(item.form_id for item in hit.forms)
            for source in result.grounded_sources:
                provision_ids.update(_provisions_record_ids(source.provisions))
                authority_ids.add(source.authority.authority_id)
            for source_hit in result.source_hits:
                provision_ids.update(_provision_record_ids(source_hit.provision))
                authority_ids.add(source_hit.authority.authority_id)
            authority_ids.update(
                hit.authority.authority_id for hit in result.authority_hits
            )
        elif isinstance(
            result,
            (IssueExplorationResult, IssueJourneyResult),
        ):
            provision_ids.update(_provisions_record_ids(result.provisions))
            authority_ids.update(item.authority_id for item in result.authorities)
            form_ids.update(item.form_id for item in result.forms)
        elif isinstance(result, RuleConfirmationResult):
            authority_ids.add(result.authority.authority_id)
            provision_ids.update(_provisions_record_ids(result.subdivisions))
            if result.provision is not None:
                provision_ids.update(_provision_record_ids(result.provision))
            elif result.rule_group is not None:
                provision_ids.update(
                    _provisions_record_ids(result.rule_group.provisions)
                )
        elif isinstance(result, AuthorityResult):
            authority_ids.add(result.authority.authority_id)
            provision_ids.update(_provisions_record_ids(result.provisions))

    required_ids = (
        required_provision_ids | required_authority_ids | required_form_ids
    )
    observed_ids = frozenset(provision_ids | authority_ids | form_ids)
    policy = _EvidencePolicy(required_ids, acceptable_evidence_ids or {})
    return EvidenceCoverage(
        required_provision_ids=required_provision_ids,
        observed_provision_ids=frozenset(provision_ids),
        required_authority_ids=required_authority_ids,
        observed_authority_ids=frozenset(authority_ids),
        required_form_ids=required_form_ids,
        observed_form_ids=frozenset(form_ids),
        satisfying_alternative_ids=policy.satisfying_alternatives(observed_ids),
    )


def evidence_retrieval_report(
    results: tuple[McpResult, ...],
    *,
    required_provision_ids: frozenset[str],
    required_authority_ids: frozenset[str],
    required_form_ids: frozenset[str] = frozenset(),
    acceptable_evidence_ids: Mapping[str, frozenset[str]] | None = None,
) -> dict[str, object]:
    structured = structured_mcp_results(results)
    coverage = _evidence_coverage(
        structured,
        required_provision_ids=required_provision_ids,
        required_authority_ids=required_authority_ids,
        required_form_ids=required_form_ids,
        acceptable_evidence_ids=acceptable_evidence_ids,
    )
    report = coverage.report()
    report["retrieval_path"] = _retrieval_path_report(
        results,
        structured,
        required_ids=(
            required_provision_ids | required_authority_ids | required_form_ids
        ),
        acceptable_evidence_ids=acceptable_evidence_ids,
    )
    return report


def _retrieval_path_report(
    results: tuple[McpResult, ...],
    structured: tuple[StructuredMcpResult, ...],
    *,
    required_ids: frozenset[str],
    acceptable_evidence_ids: Mapping[str, frozenset[str]] | None = None,
) -> dict[str, object]:
    first_search: PalaceSearchResult | None = None
    best_ranks: dict[str, int] = {}
    evidence_observed: set[str] = set()
    discovery_observed: set[str] = set()
    inventories = []
    policy = _EvidencePolicy(
        required_ids,
        acceptable_evidence_ids or {},
    )
    calls_to_discovery: int | None = 0 if not required_ids else None
    calls_to_complete: int | None = 0 if not required_ids else None

    for ordinal, (raw, result) in enumerate(
        zip(results, structured, strict=True), start=1
    ):
        if isinstance(result, PalaceSearchResult):
            search = result
            if first_search is None:
                first_search = search
            for hit in search.hits:
                for record_id in _search_hit_record_ids(hit):
                    for required_id in policy.requirements_for(record_id):
                        current = best_ranks.get(required_id)
                        best_ranks[required_id] = (
                            hit.rank if current is None else min(current, hit.rank)
                        )
            for source_hit in search.source_hits:
                for record_id in _source_hit_record_ids(source_hit):
                    for required_id in policy.requirements_for(record_id):
                        current = best_ranks.get(required_id)
                        best_ranks[required_id] = (
                            source_hit.rank
                            if current is None
                            else min(current, source_hit.rank)
                        )
            for authority_hit in search.authority_hits:
                for required_id in policy.requirements_for(
                    authority_hit.authority.authority_id
                ):
                    current = best_ranks.get(required_id)
                    best_ranks[required_id] = (
                        authority_hit.rank
                        if current is None
                        else min(current, authority_hit.rank)
                    )
        call_coverage = _evidence_coverage(
            (result,),
            required_provision_ids=frozenset(),
            required_authority_ids=frozenset(),
        )
        evidence_observed.update(call_coverage.observed_provision_ids)
        evidence_observed.update(call_coverage.observed_authority_ids)
        evidence_observed.update(call_coverage.observed_form_ids)
        discovery_observed.update(discovered_record_ids(result))
        discovery_observed.update(evidence_observed)
        inventories.append(returned_record_inventory(result))
        if (
            calls_to_discovery is None
            and policy.satisfied_ids(discovery_observed) == required_ids
        ):
            calls_to_discovery = raw.call_index or ordinal
        if (
            calls_to_complete is None
            and policy.satisfied_ids(evidence_observed) == required_ids
        ):
            calls_to_complete = raw.call_index or ordinal

    first_search_ids = (
        {
            record_id
            for hit in first_search.hits
            for record_id in _search_hit_record_ids(hit)
        }
        | {
            record_id
            for hit in first_search.source_hits
            for record_id in _source_hit_record_ids(hit)
        }
        | {hit.authority.authority_id for hit in first_search.authority_hits}
        if first_search is not None
        else set()
    )
    first_five_ids = (
        {
            record_id
            for hit in first_search.hits
            if hit.rank <= 5
            for record_id in _search_hit_record_ids(hit)
        }
        | {
            record_id
            for hit in first_search.source_hits
            if hit.rank <= 5
            for record_id in _source_hit_record_ids(hit)
        }
        | {
            hit.authority.authority_id
            for hit in first_search.authority_hits
            if hit.rank <= 5
        }
        if first_search is not None
        else set()
    )
    return {
        "first_search_required_recall": _recall_report(
            policy.satisfied_ids(first_search_ids),
            required_ids,
        ),
        "best_required_record_rank": {
            record_id: best_ranks.get(record_id) for record_id in sorted(required_ids)
        },
        "required_records_in_first_five": _recall_report(
            policy.satisfied_ids(first_five_ids),
            required_ids,
        ),
        "tool_calls_to_discovery_complete": calls_to_discovery,
        "tool_calls_to_evidence_complete": calls_to_complete,
        "typed_records_returned": merge_record_inventories(tuple(inventories)).report(),
    }


def _recall_report(
    found_ids: set[str], required_ids: frozenset[str]
) -> dict[str, object]:
    return {
        "found": len(found_ids),
        "required": len(required_ids),
        "rate": round(len(found_ids) / len(required_ids), 4) if required_ids else None,
    }


def _search_hit_record_ids(hit: PalaceSearchHit) -> set[str]:
    record_ids = {item.record_id for item in hit.matches}
    record_ids.update(item.form_id for item in hit.forms)
    for reference in hit.source_references:
        record_ids.add(reference.authority_id)
        record_ids.update(reference.provision_ids)
    return record_ids


def _source_hit_record_ids(hit: SourceSearchHit) -> set[str]:
    return {
        hit.authority.authority_id,
        *_provision_record_ids(hit.provision),
    }


def _provision_record_ids(provision: Provision) -> set[str]:
    record_ids = {provision.provision_id}
    child_id = provision.provision_id
    parent_id = provision.parent_provision_id
    while parent_id is not None:
        record_ids.add(parent_id)
        if not is_rule_passage_id(child_id, parent_id):
            break
        candidate_parent_id, separator, _ = parent_id.rpartition(".")
        if not separator or not is_rule_passage_id(parent_id, candidate_parent_id):
            break
        child_id = parent_id
        parent_id = candidate_parent_id
    return record_ids


def _provisions_record_ids(provisions: Iterable[Provision]) -> set[str]:
    return {
        record_id
        for provision in provisions
        for record_id in _provision_record_ids(provision)
    }


def _evidence_kind_report(
    required_ids: frozenset[str],
    observed_ids: frozenset[str],
    alternatively_satisfied_ids: frozenset[str] = frozenset(),
) -> dict[str, object]:
    found_ids = required_ids & (observed_ids | alternatively_satisfied_ids)
    return {
        "required": len(required_ids),
        "found": len(found_ids),
        "required_ids": sorted(required_ids),
        "observed_ids": sorted(observed_ids),
        "missing_ids": sorted(
            required_ids - observed_ids - alternatively_satisfied_ids
        ),
    }
