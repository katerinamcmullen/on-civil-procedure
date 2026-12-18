"""Thin MCP transport over the direct Ontario retrieval behavior."""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Sequence
from contextlib import suppress
from pathlib import Path
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.server.context import (
    CallNext,
    HandlerResult,
    ServerMiddleware,
    ServerRequestContext,
)
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import Field

from ._version import software_version
from .authorities import get_authority
from .calculation_basis import CalculationBasis, get_calculation_basis
from .model import RecordId
from .packets import (
    AuthorityResult,
    IssueExplorationResult,
    IssueJourneyResult,
    PalaceSearchResult,
    RuleConfirmationResult,
)
from .palace import explore_issue, explore_issue_journey, search_palace
from .reading_view import reading_view
from .registry import Registry
from .rules import confirm_rule

_SEARCH_TOOL = "search_palace"
_MAX_SEARCH_HITS = 5
_EXPLORE_ISSUE_TOOL = "explore_issue"
_EXPLORE_JOURNEY_TOOL = "explore_issue_journey"
_CONFIRM_RULE_TOOL = "confirm_rule"
_GET_AUTHORITY_TOOL = "get_authority"
_GET_CALCULATION_BASIS_TOOL = "get_calculation_basis"
_RELEASE_VERSION = re.compile(r"-v[0-9]+$")
_READ_ONLY_TOOL = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)
_TOOL_ARGUMENTS = {
    _GET_CALCULATION_BASIS_TOOL: frozenset({"formula_ref", "release_ref"}),
    _SEARCH_TOOL: frozenset({"query", "limit"}),
    _EXPLORE_ISSUE_TOOL: frozenset({"issue_id"}),
    _EXPLORE_JOURNEY_TOOL: frozenset({"issue_id", "max_depth"}),
    _CONFIRM_RULE_TOOL: frozenset({"rule_ref_or_query"}),
    _GET_AUTHORITY_TOOL: frozenset({"authority_id", "query", "provision_ids", "limit"}),
}


class _RejectUnknownToolArguments(ServerMiddleware[Any]):
    async def __call__(
        self,
        context: ServerRequestContext[Any, Any],
        call_next: CallNext,
    ) -> HandlerResult:
        params = context.params
        if (
            context.method != "tools/call"
            or not isinstance(params, dict)
            or params.get("name") not in _TOOL_ARGUMENTS
        ):
            return await call_next(context)

        arguments = params.get("arguments")
        if not isinstance(arguments, dict):
            return await call_next(context)
        tool_name = params["name"]
        unknown = sorted(set(arguments) - _TOOL_ARGUMENTS[tool_name])
        if not unknown:
            return await call_next(context)

        return CallToolResult(
            content=[
                TextContent(
                    type="text",
                    text=f"Unknown {tool_name} arguments: " + ", ".join(unknown),
                )
            ],
            is_error=True,
        )


class _RetrievalContent(ServerMiddleware[Any]):
    def __init__(self, *, readable: bool) -> None:
        self._readable = readable

    async def __call__(
        self,
        context: ServerRequestContext[Any, Any],
        call_next: CallNext,
    ) -> HandlerResult:
        result = await call_next(context)
        if context.method != "tools/call" or not isinstance(result, dict):
            return result
        structured = result.get("structuredContent")
        content = result.get("content")
        if structured is None and isinstance(content, list) and len(content) == 1:
            with suppress(KeyError, TypeError, ValueError):
                structured = json.loads(content[0]["text"])
        if (
            isinstance(structured, dict)
            and not result.get("isError")
            and isinstance(content, list)
            and len(content) == 1
            and isinstance(content[0], dict)
            and content[0].get("type") == "text"
        ):
            text = (
                reading_view(structured)
                if self._readable
                else json.dumps(structured, ensure_ascii=False, separators=(",", ":"))
            )
            return {**result, "content": [{**content[0], "text": text}]}
        return result


def create_mcp_server(
    registry: Registry,
    *,
    readable: bool = False,
) -> MCPServer:
    """Expose one immutable generated registry through MCP."""

    server_name = _RELEASE_VERSION.sub(
        "",
        registry.release_id.removeprefix("release.").replace(".", "-"),
    )
    server_title = server_name.replace("-", " ").title()
    jurisdiction = registry.jurisdiction.split(",", maxsplit=1)[0]
    jurisdiction_prefix = jurisdiction.lower().replace(" ", "-") + "-"
    procedure = server_name.removeprefix(jurisdiction_prefix).replace("-", " ")
    server = MCPServer(
        name=server_name,
        title=server_title,
        description=f"Reviewed {jurisdiction} {procedure} search and navigation.",
        instructions=(
            "Read-only retrieval and navigation. The calling model decides "
            "relevance and answers the user; preserve coverage limits, record "
            "status, dates, and legal-information notices. search_palace accepts "
            "ordinary wording, form numbers, or source titles without known IDs. "
            + (
                "Retrieval results contain a single readable text in content[0].text, "
                "with verbatim source text and reviewed statements. Review labels "
                "refer to the provenance table in that result. Use the canonical IDs "
                "required by each reader. Calculation basis uses structuredContent. "
                "Errors remain in content."
                if readable
                else "Results repeat the same JSON in structuredContent and legacy content. "
                "In code execution, emit structuredContent once, falling back to "
                "content for errors."
            )
        ),
        version=software_version(),
        middleware=(
            _RejectUnknownToolArguments(),
            _RetrievalContent(readable=readable),
        ),
    )

    @server.tool(
        name=_SEARCH_TOOL,
        description=(
            "Search source-grounded Palace rooms and official-source records using "
            "ordinary wording. Returns up to five ranked rooms, up to five direct "
            "source records, up to five authority metadata matches by title or "
            "citation with copyable authority IDs, a bounded authority-grouped "
            "packet of exact provisions "
            "attached to the ranked rooms, the records that matched, all direct "
            "reviewed propositions grouped by role, outgoing non-hierarchical "
            "room-to-room route hints, "
            "attached forms with official downloads, exact content references, "
            "and reviewed required-item checklists where available, canonical source "
            "references and review dates, plus truncation signals. Larger requested "
            "limits are capped at five. It does not answer the query."
        ),
        annotations=_READ_ONLY_TOOL,
        structured_output=not readable,
    )
    async def search(
        query: Annotated[str, Field(min_length=1, max_length=1000)],
        limit: Annotated[int, Field(ge=1)] = 3,
    ) -> PalaceSearchResult:
        applied_limit = min(limit, _MAX_SEARCH_HITS)
        result = search_palace(registry, query, limit=applied_limit)
        return result.model_copy(
            update={
                "requested_limit": limit,
                "applied_limit": applied_limit,
                "limit_capped": limit != applied_limit,
            }
        )

    @server.tool(
        name=_EXPLORE_ISSUE_TOOL,
        description=(
            f"Explore one exact {jurisdiction} {procedure} issue room. Returns "
            "its adjacent rooms, attached forms, and direct verified authority "
            "records without deciding their application, and identifies any "
            "bounded continuation or incomplete grounding."
        ),
        annotations=_READ_ONLY_TOOL,
        structured_output=not readable,
    )
    async def explore(issue_id: RecordId) -> IssueExplorationResult:
        return explore_issue(registry, issue_id)

    @server.tool(
        name=_EXPLORE_JOURNEY_TOOL,
        description=(
            f"Traverse relation-aware procedural routes from one exact {jurisdiction} "
            f"{procedure} issue room, including reciprocal alternatives and "
            "the exceptions and remedies attached to a governed issue. Returns "
            "up to 20 rooms, route edges, "
            "each room's direct verified propositions, provision ids, and form "
            "ids, plus deduplicated forms and exact authority provisions. A "
            "bounded result names "
            "continuation rooms and any rooms whose edges or grounding were "
            "truncated."
        ),
        annotations=_READ_ONLY_TOOL,
        structured_output=not readable,
    )
    async def explore_journey(
        issue_id: RecordId,
        max_depth: Annotated[int, Field(ge=1, le=4)] = 3,
    ) -> IssueJourneyResult:
        return explore_issue_journey(
            registry,
            issue_id,
            max_depth=max_depth,
        )

    @server.tool(
        name=_CONFIRM_RULE_TOOL,
        description=(
            f"Confirm an exact {server_title} rules record by Rule "
            "number, an authority's declared rule_query_prefixes value followed "
            "by a Rule number, or a catalog query. Returns exact text, official locator, "
            "status, currency metadata, up to 20 direct subdivisions with a "
            "truncation signal, up to six nearby headings from the same official "
            "Rule group with a separate truncation signal. If an authority-qualified "
            "numeric prefix has no exact record or catalog group, it returns up to 20 "
            "source-derived top-level Rule choices with a truncation signal, without "
            "selecting a descendant or returning its text. It also returns "
            "related headings when a numbered rule is missing, explicitly labelled "
            "with unresolved_reference. It returns any reviewed "
            "related statements; "
            "it does not resolve practice-direction paragraphs or decide "
            "application to facts. Use source-linked search results or "
            "get_authority for other authorities."
        ),
        annotations=_READ_ONLY_TOOL,
        structured_output=not readable,
    )
    async def confirm(
        rule_ref_or_query: Annotated[str, Field(min_length=1, max_length=1000)],
    ) -> RuleConfirmationResult:
        return confirm_rule(registry, rule_ref_or_query)

    @server.tool(
        name=_GET_AUTHORITY_TOOL,
        description=(
            "Retrieve one authority by authority_id or an unambiguous title or "
            "citation with at most 20 "
            "provisions, search its provision text using ordinary wording, or "
            "select up to 20 exact provision_ids. Query and provision_ids are "
            "alternative modes. A query equal to a source pinpoint resolves "
            "that address first; Rules authorities also accept bare Rule numbers. "
            "Exact queries retain bounded parent context without unrelated "
            "neighbouring provisions. Other query results put matching provisions first, "
            "identify their provision ids, and may include bounded ancestor or "
            "nearby top-level context. Returns "
            "currency metadata, reviewed related statements, the total count, "
            "and a truncation signal. Exact batches retain valid provisions and "
            "identify missing or wrong-authority ids in missing_provision_ids."
        ),
        annotations=_READ_ONLY_TOOL,
        structured_output=not readable,
    )
    async def authority(
        authority_id: Annotated[str, Field(min_length=1, max_length=1000)],
        query: Annotated[str | None, Field(min_length=1, max_length=1000)] = None,
        provision_ids: Annotated[tuple[RecordId, ...], Field(max_length=20)] = (),
        limit: Annotated[int, Field(ge=1, le=20)] = 20,
    ) -> AuthorityResult:
        return get_authority(
            registry,
            authority_id,
            query=query,
            provision_ids=provision_ids,
            limit=limit,
        )

    @server.tool(
        name=_GET_CALCULATION_BASIS_TOOL,
        description=(
            "Retrieve exact formula, conditions, calendar coverage and recorded "
            "source review/effective dates. Requires formula_ref and release_ref "
            f"{registry.release_id}@{registry.release_digest}. Returns a versioned "
            "profile and digest. Does not accept facts or calculate a deadline."
        ),
        annotations=_READ_ONLY_TOOL,
        structured_output=True,
    )
    async def calculation_basis(
        formula_ref: RecordId,
        release_ref: Annotated[str, Field(min_length=1, max_length=240)],
    ) -> CalculationBasis:
        return get_calculation_basis(registry, formula_ref, release_ref)

    return server


def main(argv: Sequence[str] | None = None) -> None:
    """Run the MCP server over stdio for a generated release directory."""

    parser = argparse.ArgumentParser()
    parser.add_argument("registry_directory", type=Path)
    parser.add_argument(
        "--readable",
        action="store_true",
        help="Render retrieval as readable text; calculation basis stays structured.",
    )
    arguments = parser.parse_args(argv)
    with Registry.open(arguments.registry_directory) as registry:
        create_mcp_server(registry, readable=arguments.readable).run()


if __name__ == "__main__":
    main()
