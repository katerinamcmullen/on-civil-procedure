from __future__ import annotations

import json
from dataclasses import dataclass
from typing import cast

from pydantic import BaseModel, TypeAdapter, ValidationError

from ontario_civil_procedure import (
    AuthorityResult,
    IssueExplorationResult,
    IssueJourneyResult,
    PalaceSearchResult,
    RuleConfirmationResult,
)
from ontario_civil_procedure.packets import PropositionGroups

from .codex import McpResult

StructuredMcpResult = (
    PalaceSearchResult
    | IssueExplorationResult
    | IssueJourneyResult
    | RuleConfirmationResult
    | AuthorityResult
)
_RESULT_ADAPTER: TypeAdapter[StructuredMcpResult] = TypeAdapter(StructuredMcpResult)
_EXPECTED_RESULT_TYPES: dict[str, type[BaseModel]] = {
    "ontario.confirm_rule": RuleConfirmationResult,
    "ontario.explore_issue": IssueExplorationResult,
    "ontario.explore_issue_journey": IssueJourneyResult,
    "ontario.get_authority": AuthorityResult,
    "ontario.search_palace": PalaceSearchResult,
}
PUBLIC_MCP_TOOL_NAMES = frozenset(_EXPECTED_RESULT_TYPES)


class McpEvidenceError(ValueError):
    """A successful MCP call did not return a supported typed result."""


@dataclass(frozen=True, slots=True)
class TypedRecordInventory:
    issues: frozenset[str] = frozenset()
    propositions: frozenset[str] = frozenset()
    premises: frozenset[str] = frozenset()
    provisions: frozenset[str] = frozenset()
    authorities: frozenset[str] = frozenset()
    forms: frozenset[str] = frozenset()

    @property
    def record_ids(self) -> frozenset[str]:
        return frozenset().union(
            self.issues,
            self.propositions,
            self.premises,
            self.provisions,
            self.authorities,
            self.forms,
        )

    def report(self) -> dict[str, object]:
        by_kind = {
            "authority": len(self.authorities),
            "form": len(self.forms),
            "issue": len(self.issues),
            "premise": len(self.premises),
            "proposition": len(self.propositions),
            "provision": len(self.provisions),
        }
        return {
            "total": sum(by_kind.values()),
            "by_kind": by_kind,
        }


def structured_mcp_results(
    results: tuple[McpResult, ...],
) -> tuple[StructuredMcpResult, ...]:
    structured: list[StructuredMcpResult] = []
    for ordinal, result in enumerate(results, start=1):
        call_index = result.call_index or ordinal
        try:
            encoded = json.dumps(
                result.structured_content,
                allow_nan=False,
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
            )
            if result.tool_name is None:
                parsed = _RESULT_ADAPTER.validate_json(encoded, strict=True)
            else:
                expected_type = _EXPECTED_RESULT_TYPES.get(result.tool_name)
                if expected_type is None:
                    raise McpEvidenceError(
                        _malformed_result_message(result, call_index)
                    )
                parsed = cast(
                    StructuredMcpResult,
                    expected_type.model_validate_json(encoded, strict=True),
                )
        except (TypeError, ValueError, ValidationError) as error:
            if isinstance(error, McpEvidenceError):
                raise
            raise McpEvidenceError(
                _malformed_result_message(result, call_index)
            ) from error
        structured.append(parsed)
    return tuple(structured)


def _malformed_result_message(result: McpResult, call_index: int) -> str:
    tool = f" ({result.tool_name})" if result.tool_name is not None else ""
    return f"malformed MCP structured result at call {call_index}{tool}"


def returned_record_inventory(result: StructuredMcpResult) -> TypedRecordInventory:
    issues: set[str] = set()
    propositions: set[str] = set()
    premises: set[str] = set()
    provisions: set[str] = set()
    authorities: set[str] = set()
    forms: set[str] = set()

    if isinstance(result, PalaceSearchResult):
        issues.update(hit.issue_id for hit in result.hits)
        for hit in result.hits:
            propositions.update(_proposition_ids(hit.propositions))
            forms.update(item.form_id for item in hit.forms)
        for source in result.grounded_sources:
            provisions.update(item.provision_id for item in source.provisions)
            authorities.add(source.authority.authority_id)
        for source_hit in result.source_hits:
            provisions.add(source_hit.provision.provision_id)
            authorities.add(source_hit.authority.authority_id)
        authorities.update(hit.authority.authority_id for hit in result.authority_hits)
    elif isinstance(result, IssueExplorationResult):
        issues.add(result.issue.issue_id)
        issues.update(item.issue_id for item in result.adjacent_issues)
        propositions.update(_proposition_ids(result.propositions))
        provisions.update(item.provision_id for item in result.provisions)
        authorities.update(item.authority_id for item in result.authorities)
        forms.update(item.form_id for item in result.forms)
    elif isinstance(result, IssueJourneyResult):
        for room in result.rooms:
            issues.add(room.issue.issue_id)
            propositions.update(_proposition_ids(room.propositions))
        provisions.update(item.provision_id for item in result.provisions)
        authorities.update(item.authority_id for item in result.authorities)
        forms.update(item.form_id for item in result.forms)
    elif isinstance(result, RuleConfirmationResult):
        provisions.update(item.provision_id for item in result.subdivisions)
        if result.provision is not None:
            provisions.add(result.provision.provision_id)
        elif result.rule_group is not None:
            provisions.update(
                item.provision_id for item in result.rule_group.provisions
            )
        authorities.add(result.authority.authority_id)
        propositions.update(_proposition_ids(result.propositions))
    elif isinstance(result, AuthorityResult):
        authorities.add(result.authority.authority_id)
        provisions.update(item.provision_id for item in result.provisions)
        propositions.update(_proposition_ids(result.propositions))

    return TypedRecordInventory(
        issues=frozenset(issues),
        propositions=frozenset(propositions),
        premises=frozenset(premises),
        provisions=frozenset(provisions),
        authorities=frozenset(authorities),
        forms=frozenset(forms),
    )


def merge_record_inventories(
    inventories: tuple[TypedRecordInventory, ...],
) -> TypedRecordInventory:
    return TypedRecordInventory(
        issues=frozenset().union(*(item.issues for item in inventories)),
        propositions=frozenset().union(*(item.propositions for item in inventories)),
        premises=frozenset().union(*(item.premises for item in inventories)),
        provisions=frozenset().union(*(item.provisions for item in inventories)),
        authorities=frozenset().union(*(item.authorities for item in inventories)),
        forms=frozenset().union(*(item.forms for item in inventories)),
    )


def discovered_record_ids(result: StructuredMcpResult) -> frozenset[str]:
    discovered = set(returned_record_inventory(result).record_ids)
    if isinstance(result, PalaceSearchResult):
        for hit in result.hits:
            discovered.update(item.record_id for item in hit.matches)
            for reference in hit.source_references:
                discovered.add(reference.authority_id)
                discovered.update(reference.provision_ids)
        for source_hit in result.source_hits:
            discovered.add(source_hit.source_reference.authority_id)
            discovered.update(source_hit.source_reference.provision_ids)
    elif isinstance(result, IssueExplorationResult):
        discovered.update(result.continuation_issue_ids)
        discovered.update(result.edge_truncated_issue_ids)
        discovered.update(result.grounding_truncated_issue_ids)
    elif isinstance(result, IssueJourneyResult):
        for room in result.rooms:
            discovered.update(room.provision_ids)
            discovered.update(room.form_ids)
        discovered.update(result.continuation_issue_ids)
        discovered.update(result.edge_truncated_issue_ids)
        discovered.update(result.grounding_truncated_issue_ids)
    elif isinstance(result, RuleConfirmationResult):
        discovered.update(result.issue_ids)
        discovered.update(item.provision_id for item in result.nearby_rules)
        if result.rule_navigation is not None:
            discovered.update(
                item.provision_id for item in result.rule_navigation.choices
            )
    return frozenset(discovered)


def _proposition_ids(groups: PropositionGroups) -> frozenset[str]:
    return frozenset(
        proposition.proposition_id
        for propositions in (
            groups.governing,
            groups.supporting,
            groups.limiting,
            groups.contrary,
            groups.exception,
            groups.context,
        )
        for proposition in propositions
    )
