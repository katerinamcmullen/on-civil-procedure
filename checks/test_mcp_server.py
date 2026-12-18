from __future__ import annotations

import asyncio
import hashlib
import json
import shutil
import sys
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from typing import Any

import pytest
import yaml
from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import CallToolResult
from pydantic import BaseModel

from checks.test_rule_confirmation import _build_synthetic_rules_registry
from ontario_civil_procedure import (
    Registry,
    build_release,
    confirm_rule,
    explore_issue,
    explore_issue_journey,
    get_authority,
    get_calculation_basis,
    search_palace,
)


@pytest.fixture(scope="module")
def synthetic_mcp_registry(
    tmp_path_factory: pytest.TempPathFactory,
) -> Path:
    return _build_synthetic_rules_registry(tmp_path_factory)


async def _call_tool(
    registry_directory: Path,
    name: str,
    arguments: dict[str, Any],
    *,
    readable: bool = False,
) -> CallToolResult:
    transport = stdio_client(
        StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "ontario_civil_procedure.mcp_server",
                str(registry_directory),
                *(["--readable"] if readable else []),
            ],
            cwd=Path(__file__).parents[1],
        )
    )
    async with Client(transport) as client:
        return await client.call_tool(name, arguments)


async def _server_version(registry_directory: Path) -> str:
    transport = stdio_client(
        StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "ontario_civil_procedure.mcp_server",
                str(registry_directory),
            ],
            cwd=Path(__file__).parents[1],
        )
    )
    async with Client(transport) as client:
        assert client.server_info is not None
        return client.server_info.version


def test_mcp_advertises_the_installed_engine_version(
    ontario_registry: Path,
) -> None:
    assert asyncio.run(_server_version(ontario_registry)) == version(
        "ontario-civil-procedure"
    )


def test_mcp_title_lookup_retains_valid_provisions_in_a_mixed_batch(
    synthetic_mcp_registry: Path,
) -> None:
    result = asyncio.run(_call_tool(
        synthetic_mcp_registry,
        "get_authority",
        {
            "authority_id": "Synthetic Rules",
            "provision_ids": [
                "provision.synthetic-rules-11.1.01",
                "provision.synthetic-rules-11.1.99",
            ],
        },
    ))
    assert not result.is_error
    payload = result.structured_content
    assert payload is not None
    assert payload["authority"]["authority_id"] == "authority.synthetic-rules"
    assert [item["text"] for item in payload["provisions"]] == [
        "Synthetic rule text for 11.1.01.",
    ]
    assert payload["missing_provision_ids"] == ["provision.synthetic-rules-11.1.99"]


def test_readable_mcp_retains_records_that_share_an_id_across_kinds(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    (source / "authorities").mkdir(parents=True)
    (source / "release.yaml").write_text(yaml.safe_dump({
        "schema_version": "1",
        "release_id": "release.synthetic-identities",
        "title": "Synthetic record identities",
        "description": "Fictional records; not legal information.",
        "jurisdiction": "Synthetic Ontario",
        "content_kind": "synthetic",
        "created_on": "2026-01-01",
    }))
    review = {
        "as_of_date": "2026-01-01",
        "verified_on": "2026-01-01",
        "verification_status": "verified",
        "official_source": "https://example.test/synthetic",
    }
    passage = "Fictional points for Montréal; not legal information."
    (source / "authorities" / "rules.yaml").write_text(yaml.safe_dump({
        **review,
        "authority_id": "record.synthetic-shared",
        "authority_kind": "rules",
        "title": "Fictional rules",
        "citation": "Synthetic test only",
        "official_url": "https://example.test/synthetic",
        "provisions": [{
            **review,
            "provision_id": "record.synthetic-shared",
            "authority_id": "record.synthetic-shared",
            "pinpoint": "rule 1.01",
            "text": passage,
            "text_sha256": hashlib.sha256(passage.encode()).hexdigest(),
            "official_locator": "https://example.test/synthetic#one",
        }],
    }))
    directory = build_release(source, tmp_path / "release").directory
    result = asyncio.run(_call_tool(
        directory, "get_authority",
        {"authority_id": "record.synthetic-shared"}, readable=True,
    ))
    assert not result.is_error
    assert result.structured_content is None
    assert len(result.content) == 1
    content = result.content[0]
    assert content.type == "text"
    for value in (
        "Fictional rules", "rule 1.01", passage, "2026-01-01",
        "https://example.test/synthetic#one",
    ):
        assert value in content.text


@pytest.mark.parametrize(("tool", "arguments", "reader"), (
    ("search_palace", {"query": "score card"}, search_palace),
    ("explore_issue", {"issue_id": "issue.submit-score"}, explore_issue),
    (
        "explore_issue_journey", {"issue_id": "issue.submit-score"},
        explore_issue_journey,
    ),
    (
        "get_authority",
        {"authority_id": "authority.filing-league-handbook", "query": "gold"},
        get_authority,
    ),
    ("confirm_rule", {"rule_ref_or_query": "11.1.01"}, confirm_rule),
    (
        "get_calculation_basis", {"formula_ref": "deadline.score-card-window"},
        get_calculation_basis,
    ),
))
def test_compact_mcp_preserves_every_typed_result_and_text_fallback(
    tmp_path: Path, synthetic_mcp_registry: Path,
    tool: str, arguments: dict[str, Any], reader: Callable[..., BaseModel],
) -> None:
    directory = build_release(
        Path(__file__).parents[1] / "examples" / "non_legal_release",
        tmp_path / "release",
    ).directory
    if tool == "confirm_rule":
        directory = synthetic_mcp_registry
    with Registry.open(directory) as registry:
        if tool == "get_calculation_basis":
            arguments = {
                **arguments,
                "release_ref": f"{registry.release_id}@{registry.release_digest}",
            }
        expected = reader(registry, **arguments)
    result = asyncio.run(_call_tool(directory, tool, arguments))

    assert not result.is_error
    assert result.structured_content is not None
    assert len(result.content) == 1
    content = result.content[0]
    assert content.type == "text"
    fallback = json.loads(content.text)
    assert fallback == result.structured_content
    assert type(expected).model_validate_json(json.dumps(fallback), strict=True) == expected
    assert len(content.text.encode()) < len(
        json.dumps(fallback, ensure_ascii=False, indent=2).encode()
    )
    if tool == "get_calculation_basis":
        assert fallback == expected.model_dump(mode="json")
    else:
        assert fallback["legal_information_notice"]
    if tool == "get_authority":
        assert "Gold division routing details for Montréal." in content.text
        assert fallback["provisions"][0]["verified_on"] == "2026-01-01"
        assert fallback["truncated"] is True


async def _call_again_after_manifest_is_removed(
    registry_directory: Path,
) -> tuple[CallToolResult, CallToolResult]:
    transport = stdio_client(
        StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "ontario_civil_procedure.mcp_server",
                str(registry_directory),
            ],
            cwd=Path(__file__).parents[1],
        )
    )
    async with Client(transport) as client:
        first = await client.call_tool(
            "explore_issue",
            {"issue_id": "issue.statement-of-defence-after-service"},
        )
        (registry_directory / "manifest.json").rename(
            registry_directory / "manifest.removed"
        )
        second = await client.call_tool(
            "confirm_rule",
            {"rule_ref_or_query": "30.04"},
        )
        return first, second


def test_mcp_search_finds_reviewed_material_without_an_issue_id(
    ontario_registry: Path,
) -> None:
    search = asyncio.run(
        _call_tool(
            ontario_registry,
            "search_palace",
            {
                "query": (
                    "I submitted a Toronto document through OCPP. Is it already "
                    "filed or issued?"
                ),
            },
        )
    )
    assert not search.is_error
    assert search.structured_content is not None
    hits = search.structured_content["hits"]
    target = "issue.toronto-ocpp-and-case-center-routing"
    assert target in {hit["issue_id"] for hit in hits}
    room = next(hit for hit in hits if target == hit["issue_id"])
    assert room["propositions"]["governing"]
    assert room["source_references"]
    assert search.structured_content["grounded_sources"]
    assert search.structured_content["grounded_sources_truncated"] is False
    locator_id = "provision.ontario-civil-online-filing-toronto-route-and-status"
    assert any(
        "online-toronto-region-after-you-submit" in item["provision"]["provision_id"]
        for item in search.structured_content["source_hits"]
    )
    assert room["verification_status"] == "verified"
    assert room["as_of_date"]
    assert room["grounding_truncated"] is False

    direct = asyncio.run(
        _call_tool(
            ontario_registry,
            "search_palace",
            {"query": "Toronto online filing submission status correction route"},
        )
    )
    assert not direct.is_error
    assert direct.structured_content is not None
    direct_ids = {
        item["provision"]["provision_id"]
        for item in direct.structured_content["source_hits"]
    }
    assert locator_id not in direct_ids
    assert any("after-you-submit" in provision_id for provision_id in direct_ids)

    opened = asyncio.run(
        _call_tool(ontario_registry, "explore_issue", {"issue_id": target})
    )
    assert not opened.is_error
    assert opened.structured_content is not None
    assert opened.structured_content["issue"]["issue_id"] == target
    assert opened.structured_content["propositions"]["governing"]
    assert opened.structured_content["provisions"]


def test_mcp_returns_current_forms_on_their_procedural_stage(
    ontario_registry: Path,
) -> None:
    result = asyncio.run(
        _call_tool(
            ontario_registry,
            "search_palace",
            {"query": "Form 37B", "limit": 5},
        )
    )

    assert not result.is_error
    assert result.structured_content is not None
    hit = next(
        item
        for item in result.structured_content["hits"]
        if item["issue_id"]
        == "issue.noticed-motion-confirmation-and-consequences"
    )
    form = next(item for item in hit["forms"] if item["form_number"] == "37B")
    assert form["effective_on"] == "2024-07-23"
    assert form["official_download_url"].startswith(
        "https://ontariocourtforms.on.ca/"
    )
    assert form["required_items"]
    assert any(
        reference["pinpoint"] == "37.10.1"
        for reference in hit["source_references"]
    )


def test_mcp_caps_a_larger_search_request_without_failing(
    ontario_registry: Path,
) -> None:
    result = asyncio.run(
        _call_tool(
            ontario_registry,
            "search_palace",
            {"query": "civil motion", "limit": 10},
        )
    )

    assert not result.is_error
    assert result.structured_content is not None
    assert len(result.structured_content["hits"]) == 5
    assert result.structured_content["requested_limit"] == 10
    assert result.structured_content["applied_limit"] == 5
    assert result.structured_content["limit_capped"] is True
    assert result.structured_content["truncated"] is True


def test_mcp_process_reuses_its_validated_registry(
    ontario_registry: Path,
    tmp_path: Path,
) -> None:
    isolated_registry = tmp_path / "release"
    shutil.copytree(ontario_registry, isolated_registry)
    first, second = asyncio.run(
        _call_again_after_manifest_is_removed(isolated_registry)
    )

    assert not first.is_error
    assert not second.is_error
    assert second.structured_content is not None
    assert second.structured_content["provision"]["provision_id"] == (
        "provision.rules-30.04"
    )


def test_mcp_search_rejects_unknown_arguments(ontario_registry: Path) -> None:
    result = asyncio.run(
        _call_tool(
            ontario_registry,
            "search_palace",
            {
                "query": "When is a statement of defence due?",
                "max_result": 1,
            },
        )
    )

    assert result.is_error
    assert any(
        "max_result" in block.text for block in result.content if hasattr(block, "text")
    )


def test_mcp_confirms_one_compact_exact_rule_group(ontario_registry: Path) -> None:
    result = asyncio.run(
        _call_tool(
            ontario_registry,
            "confirm_rule",
            {"rule_ref_or_query": "Rule 78"},
        )
    )

    assert not result.is_error
    assert result.structured_content is not None
    confirmation = result.structured_content
    assert confirmation["provision"] is None
    assert confirmation["rule_group"]["number"] == "78"
    assert confirmation["rule_group"]["status"] == "revoked"
    assert [
        item["provision_id"] for item in confirmation["rule_group"]["provisions"]
    ] == ["provision.rules-78"]
    assert confirmation["authority"]["currency_date"] == "2026-09-01"
    assert "provisions" not in confirmation["authority"]
    assert confirmation["confirms_application"] is False
    assert confirmation["legal_information_notice"]


def test_mcp_serializes_rule_prefix_navigation_for_exact_follow_up(
    synthetic_mcp_registry: Path,
) -> None:
    result = asyncio.run(
        _call_tool(
            synthetic_mcp_registry,
            "confirm_rule",
            {"rule_ref_or_query": "Synthetic Rules Rule 19"},
        )
    )

    assert not result.is_error
    assert result.structured_content is not None
    confirmation = result.structured_content
    navigation = confirmation["rule_navigation"]
    assert navigation["prefix"] == "19"
    assert navigation["truncated"] is False
    assert [item["pinpoint"] for item in navigation["choices"]] == [
        "rule 19.01",
        "rule 19.04",
    ]
    assert all("text" not in item for item in navigation["choices"])

    selected = navigation["choices"][0]
    retrieved = asyncio.run(
        _call_tool(
            synthetic_mcp_registry,
            "get_authority",
            {
                "authority_id": confirmation["authority"]["authority_id"],
                "provision_ids": [selected["provision_id"]],
            },
        )
    )
    assert not retrieved.is_error
    assert retrieved.structured_content is not None
    provision = retrieved.structured_content["provisions"][0]
    assert provision["provision_id"] == selected["provision_id"]
    assert provision["pinpoint"] == selected["pinpoint"]
    with Registry.open(synthetic_mcp_registry) as registry:
        assert provision["text"] == registry.provision(selected["provision_id"]).text


def test_mcp_retrieves_one_exact_authority(ontario_registry: Path) -> None:
    selected = asyncio.run(
        _call_tool(
            ontario_registry,
            "get_authority",
            {
                "authority_id": "authority.rules-of-civil-procedure",
                "provision_ids": ["provision.rules-48.04"],
            },
        )
    )

    assert not selected.is_error
    assert selected.structured_content is not None
    assert [
        item["provision_id"] for item in selected.structured_content["provisions"]
    ] == ["provision.rules-48.04"]
    assert selected.structured_content["truncated"] is True

    searched = asyncio.run(
        _call_tool(
            ontario_registry,
            "get_authority",
            {
                "authority_id": "authority.rules-of-civil-procedure",
                "query": "electronic signatures",
                "limit": 5,
            },
        )
    )
    assert not searched.is_error
    assert searched.structured_content is not None
    assert "provision.rules-4.01.1" in {
        item["provision_id"] for item in searched.structured_content["provisions"]
    }


def test_mcp_explores_a_room_with_its_direct_rule_entry_points(
    ontario_registry: Path,
) -> None:
    result = asyncio.run(
        _call_tool(
            ontario_registry,
            "explore_issue",
            {"issue_id": "issue.common-misconceptions-and-out-of-scope-routing"},
        )
    )

    assert not result.is_error
    assert result.structured_content is not None
    exploration = result.structured_content
    assert exploration["issue"]["issue_id"] == (
        "issue.common-misconceptions-and-out-of-scope-routing"
    )
    assert [item["number"] for item in exploration["rule_groups"]] == [
        "69",
        "70",
        "71",
        "78",
    ]
    assert all(item["status"] == "revoked" for item in exploration["rule_groups"])
    assert "provisions" not in exploration["authorities"][0]
    assert exploration["legal_information_notice"]


def test_mcp_explores_one_grounded_multi_room_journey(
    ontario_registry: Path,
) -> None:
    root = "issue.examination-in-aid-debtor-scope-and-frequency"
    result = asyncio.run(
        _call_tool(
            ontario_registry,
            "explore_issue_journey",
            {"issue_id": root, "max_depth": 2},
        )
    )

    assert not result.is_error
    assert result.structured_content is not None
    journey = result.structured_content
    assert journey["root_issue_id"] == root
    rooms = {room["issue"]["issue_id"]: room for room in journey["rooms"]}
    assert {
        root,
        "issue.examination-in-aid-concealment-and-nondebtor-orders",
        "issue.service",
    } <= rooms.keys()
    assert {
        (
            edge["source_issue_id"],
            edge["relation"],
            edge["target_issue_id"],
        )
        for edge in journey["edges"]
    } >= {
        (
            root,
            "affects",
            "issue.examination-in-aid-concealment-and-nondebtor-orders",
        ),
    }
    debtor_propositions = {
        item["proposition_id"] for item in rooms[root]["propositions"]["governing"]
    }
    frequency_proposition = (
        "proposition.same-proceeding-debtor-examination-is-limited-to-"
        "once-in-twelve-months"
    )
    assert {
        "proposition.creditor-may-examine-debtor-on-seven-enforcement-subjects",
        frequency_proposition,
    } <= debtor_propositions
    assert rooms[root]["provision_ids"] == ["provision.rules-60.18"]
    assert {item["provision_id"] for item in journey["provisions"]} == {
        "provision.rules-60.18"
    }
    assert [item["authority_id"] for item in journey["authorities"]] == [
        "authority.rules-of-civil-procedure"
    ]
    assert journey["legal_information_notice"]


def test_mcp_explores_complete_regional_to_provincial_journey(
    ontario_registry: Path,
) -> None:
    root = "issue.central-south-short-and-long-motion-classification"
    result = asyncio.run(
        _call_tool(
            ontario_registry,
            "explore_issue_journey",
            {"issue_id": root, "max_depth": 4},
        )
    )

    assert not result.is_error
    assert result.structured_content is not None
    journey = result.structured_content
    assert {
        root,
        "issue.provincial-motion-factum-requirement-and-page-cap",
        "issue.factum-argument-citations-and-electronic-format",
        "issue.book-of-authorities-requirement-and-content",
        "issue.provincial-authority-book-source-and-content",
    } <= {room["issue"]["issue_id"] for room in journey["rooms"]}
    assert {
        "authority.scj-central-south-consolidated-practice-direction",
        "authority.scj-consolidated-civil-provincial-practice-direction",
        "authority.rules-of-civil-procedure",
    } <= {authority["authority_id"] for authority in journey["authorities"]}


@pytest.mark.parametrize("readable", [False, True])
def test_mcp_calculation_basis_requires_exact_release_and_rejects_facts(
    ontario_registry: Path,
    readable: bool,
) -> None:
    from ontario_civil_procedure import Registry

    with Registry.open(ontario_registry) as registry:
        ref = f"{registry.release_id}@{registry.release_digest}"
    arguments = {
        "formula_ref": "deadline.statement-of-defence-ontario-service",
        "release_ref": ref,
    }
    result = asyncio.run(_call_tool(
        ontario_registry, "get_calculation_basis", arguments, readable=readable,
    ))
    assert not result.is_error
    assert result.structured_content is not None
    assert result.structured_content["schema_version"] == "calculation-basis/1"
    assert result.structured_content["formula"]["offset"] == 20
    rejected = asyncio.run(_call_tool(
        ontario_registry, "get_calculation_basis", {**arguments, "facts": {}},
        readable=readable,
    ))
    assert rejected.is_error
