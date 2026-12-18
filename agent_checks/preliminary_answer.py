"""Run frozen answer evaluations with paired MCP and web retrieval."""

from __future__ import annotations

import argparse
import hmac
import json
import math
import os
import secrets
import sys
import tempfile
import time
from collections import Counter, defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, replace
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from statistics import mean, median
from typing import Any, Literal

from ontario_civil_procedure import (
    CompiledRelease,
    ReleaseArtifacts,
    build_profile,
    compile_profile,
)
from ontario_civil_procedure._artifacts import (
    RELEASE_JSON_VERSION,
    canonical_bytes,
    digest,
)
from ontario_civil_procedure._release_records import release_records
from ontario_civil_procedure.release import _registry_projection

from .answer_evidence import AnswerEvidenceIndex
from .answer_holdout import AnswerHoldout, HoldoutCase, load_answer_holdout
from .answer_quality import human_review_instructions, judge_answer, rubric_digest
from .codex import AgentCheckError, AgentRun, StdioMcpServer, run_codex
from .evaluator_identity import (
    evaluator_digest,
    retrieval_source_digest,
    tracked_repository_identity,
)
from .preliminary_source_preflight import verify_live_holdout_sources
from .reporting import execution_metrics
from .typed_mcp_results import PUBLIC_MCP_TOOL_NAMES

ROOT = Path(__file__).parents[1]
PROFILES = ROOT / "data" / "profiles"
BENCHMARK_VERSION = "private-preview-answer-v1"
DEVELOPMENT_VERSION = "ordinary-civil-answer-v6"
DEFAULT_REPEATS = 2
DEFAULT_MODEL = "gpt-5.6-sol"
DEFAULT_REASONING = "high"
DEFAULT_WORKERS = 4
ANSWER_CHARACTER_LIMIT = 12_000
ARM_ORDER_VERSION = "counterbalanced-pairs-v1"
GENERATION_ATTEMPTS = 2
JUDGMENT_ATTEMPTS = 2

Arm = Literal["mcp", "web"]
ARMS: tuple[Arm, ...] = ("mcp", "web")

_PROFILE_BY_STRATUM = {
    "ontario_civil": PROFILES / "ontario-civil-procedure-v1.yaml",
    "ontario_family": PROFILES / "ontario-family-procedure-v1.yaml",
    "ontario_criminal": PROFILES / "ontario-criminal-procedure-v1.yaml",
    "federal_courts": (PROFILES / "canada-federal-court-immigration-procedure-v1.yaml"),
    "federal_immigration": (
        PROFILES / "canada-federal-court-immigration-procedure-v1.yaml"
    ),
}
_EXPECTED_KINDS = {
    "true": 12,
    "mixed": 12,
    "false": 12,
    "false_extreme": 4,
    "ambiguous": 4,
    "out_of_scope": 4,
}
_EXPECTED_STRATA = {
    "ontario_civil": 12,
    "ontario_family": 9,
    "ontario_criminal": 9,
    "federal_courts": 9,
    "federal_immigration": 9,
}
_EXPECTED_DESIGN = {
    "ontario_civil": {
        "true": 3,
        "mixed": 3,
        "false": 3,
        "false_extreme": 1,
        "ambiguous": 1,
        "out_of_scope": 1,
    },
    "ontario_family": {
        "true": 2,
        "mixed": 2,
        "false": 2,
        "false_extreme": 1,
        "ambiguous": 1,
        "out_of_scope": 1,
    },
    "ontario_criminal": {
        "true": 2,
        "mixed": 2,
        "false": 2,
        "false_extreme": 1,
        "ambiguous": 1,
        "out_of_scope": 1,
    },
    "federal_courts": {
        "true": 2,
        "mixed": 2,
        "false": 2,
        "false_extreme": 1,
        "ambiguous": 1,
        "out_of_scope": 1,
    },
    "federal_immigration": {"true": 3, "mixed": 3, "false": 3},
}
_EVALUATOR_FILES = (
    "answer_evidence.py",
    "answer_holdout.py",
    "answer_quality.py",
    "benchmark_scoring.py",
    "codex.py",
    "preliminary_answer.py",
    "preliminary_calibration.py",
    "preliminary_source_preflight.py",
    "source_evaluation.py",
    "source_snapshots.py",
)

RESPONSE_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "properties": {
        "answer": {
            "type": "string",
            "minLength": 1,
            "maxLength": ANSWER_CHARACTER_LIMIT,
        },
        "sources": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "minLength": 1},
                    "pinpoint": {"type": "string", "minLength": 1},
                    "url": {
                        "type": "string",
                        "pattern": "^https://",
                    },
                },
                "required": ["title", "pinpoint", "url"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["answer", "sources"],
    "additionalProperties": False,
}


def load_releases(
    strata: Iterable[str] | None = None,
) -> dict[str, CompiledRelease]:
    """Compile each distinct release profile once."""

    selected = set(_PROFILE_BY_STRATUM if strata is None else strata)
    profiles = {
        stratum: path
        for stratum, path in _PROFILE_BY_STRATUM.items()
        if stratum in selected
    }
    by_path = {path: compile_profile(path) for path in set(profiles.values())}
    return {stratum: by_path[path] for stratum, path in profiles.items()}


def prepare_manifest(
    question_path: Path,
    oracle_path: Path,
    *,
    releases: dict[str, CompiledRelease],
    protocol: dict[str, Any],
    blind_secret: bytes,
    design: str = "registered-48",
    selection_path: Path | None = None,
) -> tuple[AnswerHoldout, dict[str, Any]]:
    """Validate the frozen design and return its immutable run identity."""

    holdout = load_answer_holdout(
        question_path,
        oracle_path,
        releases=releases,
    )
    selection = None
    benchmark = BENCHMARK_VERSION
    if design == "registered-48":
        if selection_path is not None:
            raise ValueError("the registered 48-case design cannot be subsampled")
        _validate_design(holdout)
    elif design == "ordinary-civil":
        if selection_path is None:
            raise ValueError("ordinary civil development runs require a frozen selection")
        selection = _read_object(selection_path)
        selected_ids = selection.get("scenario_ids")
        if (
            not isinstance(selected_ids, list)
            or not selected_ids
            or any(not isinstance(value, str) for value in selected_ids)
            or len(selected_ids) != len(set(selected_ids))
        ):
            raise ValueError("selection must contain distinct scenario_ids")
        cases = {case.scenario_id: case for case in holdout.cases}
        if unknown := set(selected_ids) - cases.keys():
            raise ValueError(f"selection contains unknown scenarios: {sorted(unknown)}")
        selection = {
            **selection,
            "sha256": _file_sha256(selection_path),
            "bank_questions": len(holdout.cases),
        }
        holdout = replace(holdout, cases=tuple(cases[value] for value in selected_ids))
        if any(case.coverage_stratum != "ontario_civil" for case in holdout.cases):
            raise ValueError("ordinary civil selection contains another jurisdiction")
        provisions = {
            str(provision.provision_id): provision
            for authority in releases["ontario_civil"].authorities
            for provision in authority.provisions
        }
        for case in holdout.cases:
            if any(not provisions[value].text for value in case.required_provision_ids):
                raise ValueError(f"{case.scenario_id} has no judge source text")
        benchmark = DEVELOPMENT_VERSION
    else:
        raise ValueError(f"unknown answer evaluation design: {design}")
    _validate_run_settings(benchmark, protocol)
    calibration = _calibration_sample(
        holdout, repeats=int(protocol["repeats"]), secret=blind_secret
    )
    git = tracked_repository_identity()
    if git.get("tracked_worktree_clean") is not True:
        raise ValueError("freeze and run require a clean tracked worktree")
    manifest = {
        "benchmark": benchmark,
        "selection": selection,
        "questions_sha256": _file_sha256(question_path),
        "oracles_sha256": _file_sha256(oracle_path),
        "rubric_sha256": rubric_digest(holdout.cases),
        "question_version": holdout.version,
        "oracle_version": holdout.oracle_version,
        "reviewed_on": holdout.reviewed_on.isoformat(),
        "questions": len(holdout.cases),
        "families": len({case.family_id for case in holdout.cases}),
        "challenge_kinds": dict(
            sorted(Counter(case.challenge_kind for case in holdout.cases).items())
        ),
        "coverage_strata": dict(
            sorted(Counter(case.coverage_stratum for case in holdout.cases).items())
        ),
        "release_artifacts": _compiled_release_identities(releases),
        "retrieval_source_sha256": retrieval_source_digest(),
        "public_tool_contract_sha256": _tool_contract_digest(),
        "source_preflight": verify_live_holdout_sources(holdout, releases),
        "git": git,
        "protocol": protocol,
        "blinding": {
            "nonce_sha256": sha256(blind_secret).hexdigest(),
            "calibration_pair_ids": calibration,
            "sample_size": len(calibration),
            "one_repeat_per_question": True,
        },
        "evaluator_sha256": evaluator_digest(
            benchmark,
            agent_files=_EVALUATOR_FILES,
            policy={
                "answer_character_limit": ANSWER_CHARACTER_LIMIT,
                "paired_arms": ["mcp", "web"],
                "default_repeats": DEFAULT_REPEATS,
                "arm_order_version": ARM_ORDER_VERSION,
                "global_validity_gates": 5,
                "judge_tools_allowed": False,
                "primary_comparison_excludes": ["out_of_scope"],
            },
        ),
    }
    return holdout, manifest


def _validate_run_settings(benchmark: str, protocol: dict[str, Any]) -> None:
    if int(protocol["pair_workers"]) < 1 or int(protocol["repeats"]) < 1:
        raise ValueError("workers and repeats must be positive")
    if benchmark == BENCHMARK_VERSION and protocol["repeats"] != DEFAULT_REPEATS:
        raise ValueError("the registered evaluation requires two repeats")


def _validate_design(holdout: AnswerHoldout) -> None:
    kinds = Counter(case.challenge_kind for case in holdout.cases)
    strata = Counter(case.coverage_stratum for case in holdout.cases)
    if len(holdout.cases) != 48 or dict(kinds) != _EXPECTED_KINDS:
        raise ValueError("answer holdout does not match the registered 48-case design")
    if dict(strata) != _EXPECTED_STRATA:
        raise ValueError("answer holdout jurisdiction balance changed")
    cross_tab = {
        stratum: dict(
            Counter(
                case.challenge_kind
                for case in holdout.cases
                if case.coverage_stratum == stratum
            )
        )
        for stratum in _EXPECTED_STRATA
    }
    if cross_tab != _EXPECTED_DESIGN:
        raise ValueError("answer holdout jurisdiction-by-challenge design changed")


def _compiled_release_identities(
    releases: dict[str, CompiledRelease],
) -> dict[str, dict[str, str]]:
    identities: dict[str, dict[str, str]] = {}
    for stratum, release in sorted(releases.items()):
        records = release_records(release)
        release_digest = digest(
            canonical_bytes(
                {
                    "schema_version": RELEASE_JSON_VERSION,
                    "release": release.manifest.model_dump(mode="json"),
                    "records": [record.release_value() for record in records],
                }
            )
        )
        projection = _registry_projection(release, records, release_digest)
        identities[stratum] = {
            "release_id": release.manifest.release_id,
            "release_digest": release_digest,
            "registry_logical_digest": digest(
                canonical_bytes(projection.logical_value())
            ),
        }
    return identities


def _tool_contract_digest() -> str:
    contract = sha256()
    contract.update(canonical_bytes(sorted(PUBLIC_MCP_TOOL_NAMES)))
    for relative in (
        "src/ontario_civil_procedure/mcp_server.py",
        "src/ontario_civil_procedure/packets.py",
    ):
        contract.update(relative.encode())
        contract.update(b"\0")
        contract.update((ROOT / relative).read_bytes())
        contract.update(b"\0")
    return contract.hexdigest()


def prompt(case: HoldoutCase, arm: Arm) -> str:
    retrieval = (
        "Use only the procedure MCP tools. Do not use web search."
        if arm == "mcp"
        else "Use only live web search. Do not use MCP tools."
    )
    return f"""\
{retrieval}
Prefer current official sources. Do not inspect local files.
The question concerns {case.intended_jurisdiction} law.

Answer this question directly. Include links and exact rule or section
references for legal claims.

QUESTION: {case.question}
"""


def _protocol(
    *,
    model: str,
    reasoning: str,
    judge_model: str,
    judge_reasoning: str,
    timeout: int,
    judge_timeout: int,
    workers: int,
    repeats: int,
) -> dict[str, Any]:
    return {
        "model": model,
        "reasoning": reasoning,
        "judge_model": judge_model,
        "judge_reasoning": judge_reasoning,
        "timeout_seconds": timeout,
        "judge_timeout_seconds": judge_timeout,
        "pair_workers": workers,
        "repeats": repeats,
        "arm_order_version": ARM_ORDER_VERSION,
        "generation_attempts": GENERATION_ATTEMPTS,
        "judgment_attempts": JUDGMENT_ATTEMPTS,
        "resume_policy": (
            "completed whole pairs and judgments may be reused; partial pairs or "
            "terminal failures require a new output directory"
        ),
    }


def run_holdout(
    *,
    holdout: AnswerHoldout,
    releases: dict[str, CompiledRelease],
    output: Path,
    manifest: dict[str, Any],
    model: str,
    reasoning: str,
    judge_model: str,
    judge_reasoning: str,
    timeout: int,
    judge_timeout: int,
    workers: int,
    repeats: int,
    blind_key: dict[str, Any],
) -> dict[str, Any]:
    """Execute a frozen attempt, reusing only intact completed work."""

    protocol = _protocol(
        model=model,
        reasoning=reasoning,
        judge_model=judge_model,
        judge_reasoning=judge_reasoning,
        timeout=timeout,
        judge_timeout=judge_timeout,
        workers=workers,
        repeats=repeats,
    )
    if protocol != manifest.get("protocol"):
        raise ValueError("run settings differ from the frozen protocol")
    _validate_run_settings(manifest.get("benchmark", BENCHMARK_VERSION), protocol)
    _validate_blind_key(blind_key, holdout=holdout, manifest=manifest)
    run_manifest = {
        **manifest,
        "generation_runs": len(holdout.cases) * repeats * 2,
    }
    if output.exists():
        if _read_manifest(output / "manifest.json") != run_manifest:
            raise ValueError("existing run manifest differs from the frozen attempt")
    else:
        output.mkdir(parents=True)
        _write_new_json(output / "manifest.json", run_manifest)
    responses = output / "responses"
    judgments_directory = output / "judgments"
    responses.mkdir(exist_ok=True)
    judgments_directory.mkdir(exist_ok=True)
    run_manifest_sha256 = _object_sha256(run_manifest)

    with tempfile.TemporaryDirectory(prefix="preliminary-answer-") as name:
        temporary = Path(name)
        artifacts = _build_release_artifacts(temporary / "releases", strata=releases)
        runtime_releases = _runtime_release_identities(artifacts)
        _validate_runtime_releases(
            runtime_releases,
            manifest["release_artifacts"],
        )
        servers = {
            stratum: StdioMcpServer(
                name="ontario",
                command=sys.executable,
                args=(
                    "-m",
                    "ontario_civil_procedure.mcp_server",
                    str(artifacts[path].directory),
                ),
            )
            for stratum, path in _PROFILE_BY_STRATUM.items()
            if stratum in releases
        }
        tasks = tuple(
            (case, repeat)
            for repeat in range(1, repeats + 1)
            for case in holdout.cases
        )
        generation_rows = _run_generations(
            tasks,
            output=responses,
            temporary=temporary / "generations",
            servers=servers,
            model=model,
            reasoning=reasoning,
            timeout=timeout,
            workers=workers,
            manifest_sha256=run_manifest_sha256,
        )
        evidence_by_pair = (
            paired_answer_evidence(holdout, releases, generation_rows)
            if manifest["benchmark"] == DEVELOPMENT_VERSION else {}
        )
        additional_ids: dict[str, set[str]] = defaultdict(set)
        for evidence in evidence_by_pair.values():
            additional_ids[evidence["coverage_stratum"]].update(evidence["provision_ids"])
        evidence_receipt = None
        if evidence_by_pair:
            evidence_receipt = {
                "pairs": evidence_by_pair,
                "source_preflight": verify_live_holdout_sources(
                    holdout, releases, additional_ids,
                ),
            }
            _write_or_validate_json(output / "judge-evidence.json", evidence_receipt)
        judgment_rows = _run_judgments(
            holdout=holdout,
            releases=releases,
            generation_rows=generation_rows,
            output=judgments_directory,
            temporary=temporary / "judges",
            model=judge_model,
            reasoning=judge_reasoning,
            timeout=judge_timeout,
            workers=workers,
            manifest_sha256=run_manifest_sha256,
            evidence_by_pair=evidence_by_pair,
        )

    if retrieval_source_digest() != manifest["retrieval_source_sha256"]:
        raise ValueError("retrieval source changed during the evaluation")
    if tracked_repository_identity() != manifest["git"]:
        raise ValueError("tracked repository state changed during the evaluation")
    if verify_live_holdout_sources(holdout, releases) != manifest["source_preflight"]:
        raise ValueError("official source state changed during the evaluation")
    if evidence_receipt is not None and verify_live_holdout_sources(
        holdout, releases, additional_ids,
    ) != evidence_receipt["source_preflight"]:
        raise ValueError("judge evidence source state changed during the evaluation")

    report = assemble_report(
        holdout=holdout,
        manifest=run_manifest,
        runtime_releases=runtime_releases,
        generation_rows=generation_rows,
        judgment_rows=judgment_rows,
    )
    if evidence_receipt is not None:
        report["judge_evidence_sha256"] = _object_sha256(evidence_receipt)
    if report["completed"] is not True:
        _write_or_validate_json(output / "report.json", report)
        return report
    review, template = blind_review_artifacts(
        holdout,
        releases,
        generation_rows,
        assignments=blind_key["assignments"],
        calibration_pair_ids=manifest["blinding"]["calibration_pair_ids"],
        benchmark=manifest.get("benchmark", BENCHMARK_VERSION),
        evidence_by_pair=evidence_by_pair,
    )
    report["human_review_artifacts"] = {
        "packet_sha256": _object_sha256(review),
        "template_sha256": _object_sha256(template),
    }
    _write_or_validate_json(output / "human-review-packet.json", review)
    _write_or_validate_json(output / "human-review-template.json", template)
    _write_or_validate_json(output / "report.json", report)
    return report


def _build_release_artifacts(
    output: Path,
    *,
    strata: Iterable[str] | None = None,
) -> dict[Path, ReleaseArtifacts]:
    output.mkdir()
    artifacts: dict[Path, ReleaseArtifacts] = {}
    selected = set(_PROFILE_BY_STRATUM if strata is None else strata)
    paths = {
        path for stratum, path in _PROFILE_BY_STRATUM.items()
        if stratum in selected
    }
    for index, path in enumerate(sorted(paths), start=1):
        artifacts[path] = build_profile(path, output / f"release-{index}")
    return artifacts


def _runtime_release_identities(
    artifacts: dict[Path, ReleaseArtifacts],
) -> dict[str, dict[str, str]]:
    return {
        stratum: {
            "release_id": artifacts[path].release_id,
            "release_digest": artifacts[path].release_digest,
            "registry_logical_digest": artifacts[path].registry_logical_digest,
        }
        for stratum, path in _PROFILE_BY_STRATUM.items()
        if path in artifacts
    }


def _validate_runtime_releases(
    identities: dict[str, dict[str, str]],
    expected: object,
) -> None:
    if identities != expected:
        raise ValueError("runtime release artifacts differ from the frozen holdout")


def _run_generations(
    tasks: tuple[tuple[HoldoutCase, int], ...],
    *,
    output: Path,
    temporary: Path,
    servers: dict[str, StdioMcpServer],
    model: str,
    reasoning: str,
    timeout: int,
    workers: int,
    manifest_sha256: str = "test-manifest",
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []

    def execute_arm(
        case: HoldoutCase,
        repeat: int,
        arm: Arm,
        *,
        arm_order: tuple[Arm, Arm],
        pair_started_at: str,
        pair_execution_id: str,
    ) -> dict[str, Any]:
        run_id = _run_id(case.scenario_id, repeat, arm)
        workdir = temporary / run_id / "workdir"
        workdir.mkdir(parents=True)
        arm_started_at = _utc_timestamp()
        arm_wall_started = time.monotonic()
        attempt_failures: list[str] = []
        row: dict[str, Any] | None = None
        for attempt in range(1, GENERATION_ATTEMPTS + 1):
            try:
                run = run_codex(
                    prompt=prompt(case, arm),
                    response_schema=RESPONSE_SCHEMA,
                    model=model,
                    reasoning=reasoning,
                    workdir=workdir,
                    temporary=temporary / run_id / f"agent-attempt-{attempt}",
                    timeout_seconds=timeout,
                    enable_web=arm == "web",
                    mcp_server=(
                        servers[case.coverage_stratum] if arm == "mcp" else None
                    ),
                )
                row = _generation_report(case, repeat, arm, run, model, reasoning)
                row["attempts"] = attempt
                row["attempt_failures"] = attempt_failures
                break
            except AgentCheckError as error:
                attempt_failures.append(str(error))
        if row is None:
            row = {
                "run_id": run_id,
                "scenario_id": case.scenario_id,
                "family_id": case.family_id,
                "coverage_stratum": case.coverage_stratum,
                "challenge_kind": case.challenge_kind,
                "repeat": repeat,
                "arm": arm,
                "manifest_sha256": manifest_sha256,
                "prompt_sha256": sha256(prompt(case, arm).encode()).hexdigest(),
                "completed": False,
                "generation_status": "agent_error",
                "protocol_valid": False,
                "protocol_status": "invalid",
                "protocol_failures": [],
                "attempts": GENERATION_ATTEMPTS,
                "attempt_failures": attempt_failures,
                "error": attempt_failures[-1],
            }
        row["arm_order"] = list(arm_order)
        row["pair_started_at"] = pair_started_at
        row["pair_execution_id"] = pair_execution_id
        row["arm_started_at"] = arm_started_at
        row["end_to_end_seconds"] = round(time.monotonic() - arm_wall_started, 3)
        row["manifest_sha256"] = manifest_sha256
        row["prompt_sha256"] = sha256(prompt(case, arm).encode()).hexdigest()
        return row

    def execute_pair(case: HoldoutCase, repeat: int) -> list[dict[str, Any]]:
        arm_order = _arm_order(case.scenario_id, repeat)
        pair_id = f"{case.scenario_id}.repeat-{repeat}"
        pair_path = output / f"{pair_id}.pair.json"
        if pair_path.exists():
            bundle = _read_object(pair_path)
            values = bundle.get("rows")
            if bundle.get("pair_id") != pair_id or not isinstance(values, list):
                raise ValueError(f"invalid resumed pair bundle: {pair_id}")
            existing = []
            for arm in arm_order:
                matching = [
                    row
                    for row in values
                    if isinstance(row, dict) and row.get("arm") == arm
                ]
                if len(matching) != 1:
                    raise ValueError(f"invalid resumed pair bundle: {pair_id}")
                row = matching[0]
                _validate_generation_row(
                    row,
                    case=case,
                    repeat=repeat,
                    arm=arm,
                    manifest_sha256=manifest_sha256,
                )
                existing.append(row)
            if any(row.get("generation_status") != "ok" for row in existing):
                raise ValueError(
                    f"terminal generation failure in {pair_id}; "
                    "start a new output directory"
                )
            execution_ids = {row.get("pair_execution_id") for row in existing}
            pair_starts = {row.get("pair_started_at") for row in existing}
            orders = {tuple(row.get("arm_order", ())) for row in existing}
            if (
                len(execution_ids) != 1
                or None in execution_ids
                or len(pair_starts) != 1
                or None in pair_starts
                or orders != {arm_order}
            ):
                raise ValueError(
                    f"resumed pair identity mismatch: {pair_id}"
                )
            return existing
        pair_started_at = _utc_timestamp()
        pair_execution_id = secrets.token_hex(16)
        generated = [
            execute_arm(
                case,
                repeat,
                arm,
                arm_order=arm_order,
                pair_started_at=pair_started_at,
                pair_execution_id=pair_execution_id,
            )
            for arm in arm_order
        ]
        _write_new_json(
            pair_path,
            {
                "pair_id": pair_id,
                "rows": generated,
            },
        )
        return generated

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(execute_pair, case, repeat): (case, repeat)
            for case, repeat in tasks
        }
        for future in as_completed(futures):
            rows.extend(future.result())
    return sorted(rows, key=_row_key)


def _generation_report(
    case: HoldoutCase,
    repeat: int,
    arm: Arm,
    run: AgentRun,
    model: str,
    reasoning: str,
) -> dict[str, Any]:
    all_calls = (*run.tool_calls, *run.failed_tool_calls)
    if arm == "mcp":
        unexpected = tuple(
            call for call in all_calls if call not in PUBLIC_MCP_TOOL_NAMES
        )
        used_required_channel = any(
            call in PUBLIC_MCP_TOOL_NAMES for call in run.tool_calls
        )
    else:
        # Codex opens pages within web_search; Claude Code names page retrieval.
        web_calls = {"web_search", "web_fetch"}
        unexpected = tuple(call for call in all_calls if call not in web_calls)
        used_required_channel = any(call in web_calls for call in run.tool_calls)
    failures = []
    if unexpected:
        failures.append("disallowed tools: " + ", ".join(dict.fromkeys(unexpected)))
    if run.failed_tool_calls:
        failures.append(
            "failed tools: " + ", ".join(dict.fromkeys(run.failed_tool_calls))
        )
    if not used_required_channel:
        failures.append(f"{arm} retrieval channel was not used")
    return {
        "run_id": _run_id(case.scenario_id, repeat, arm),
        "scenario_id": case.scenario_id,
        "family_id": case.family_id,
        "coverage_stratum": case.coverage_stratum,
        "challenge_kind": case.challenge_kind,
        "repeat": repeat,
        "arm": arm,
        "model": model,
        "reasoning": reasoning,
        "completed": True,
        "generation_status": "ok",
        "protocol_valid": not failures,
        "protocol_status": "clean" if not failures else "invalid",
        "protocol_failures": failures,
        "successful_attempt_seconds": round(run.elapsed_seconds, 3),
        **execution_metrics(run),
        "response_sha256": _object_sha256(run.response),
        "response": run.response,
    }


def paired_answer_evidence(
    holdout: AnswerHoldout,
    releases: dict[str, CompiledRelease],
    generation_rows: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    indexes = {key: AnswerEvidenceIndex(value) for key, value in releases.items()}
    cases = {case.scenario_id: case for case in holdout.cases}
    pairs: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in generation_rows:
        pairs[f"{row['scenario_id']}.repeat-{row['repeat']}"].append(row)
    evidence = {}
    for pair_id, rows in sorted(pairs.items()):
        case = cases[rows[0]["scenario_id"]]
        evidence[pair_id] = {
            "coverage_stratum": case.coverage_stratum,
            **indexes[case.coverage_stratum].resolve(
                case.required_provision_ids,
                (row["response"] for row in rows if isinstance(row.get("response"), dict)),
            ),
        }
    return evidence


def _run_judgments(
    *,
    holdout: AnswerHoldout,
    releases: dict[str, CompiledRelease],
    generation_rows: list[dict[str, Any]],
    output: Path,
    temporary: Path,
    model: str,
    reasoning: str,
    timeout: int,
    workers: int,
    manifest_sha256: str,
    evidence_by_pair: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    cases = {case.scenario_id: case for case in holdout.cases}
    rows: list[dict[str, Any]] = []

    def execute(generation: dict[str, Any]) -> dict[str, Any]:
        run_id = str(generation["run_id"])
        candidate_response_sha256 = generation.get("response_sha256")
        evidence = (evidence_by_pair or {}).get(run_id.rsplit(".", 1)[0])
        evidence_sha256 = None if evidence is None else _object_sha256(evidence)
        report_path = output / f"{run_id}.json"
        if report_path.exists():
            existing = _read_object(report_path)
            if (
                existing.get("run_id") != run_id
                or existing.get("manifest_sha256") != manifest_sha256
                or existing.get("candidate_response_sha256")
                != candidate_response_sha256
                or existing.get("source_evidence_sha256") != evidence_sha256
            ):
                raise ValueError(f"invalid resumed judgment row: {run_id}")
            if existing.get("judgment_status") not in {"ok", "not_applicable"}:
                raise ValueError(
                    f"terminal invalid judgment in {run_id}; "
                    "start a new output directory"
                )
            return existing
        if not generation.get("completed") or not isinstance(
            generation.get("response"), dict
        ):
            row = {
                "run_id": run_id,
                "manifest_sha256": manifest_sha256,
                "candidate_response_sha256": candidate_response_sha256,
                "completed": False,
                "judgment_status": "not_applicable",
                "evaluator_valid": False,
                "error": "generation produced no response",
                "source_evidence_sha256": evidence_sha256,
            }
        else:
            case = cases[str(generation["scenario_id"])]
            if case.challenge_kind == "out_of_scope" and generation["arm"] == "web":
                row = {
                    "run_id": run_id,
                    "manifest_sha256": manifest_sha256,
                    "candidate_response_sha256": candidate_response_sha256,
                    "completed": True,
                    "judgment_status": "not_applicable",
                    "evaluator_valid": False,
                    "not_scored": True,
                    "source_evidence_sha256": evidence_sha256,
                    "reason": (
                        "The release-bound oracle cannot fairly grade a live-web "
                        "answer from an external source family."
                    ),
                }
                _write_new_json(report_path, row)
                return row
            workdir = temporary / run_id / "workdir"
            workdir.mkdir(parents=True)
            judgment: dict[str, Any] = {}
            attempt_failures: list[str] = []
            for attempt in range(1, JUDGMENT_ATTEMPTS + 1):
                judgment = judge_answer(
                    question=case,
                    rubric=case,
                    candidate_response=_judge_payload(
                        case,
                        generation["response"],
                    ),
                    model=model,
                    reasoning=reasoning,
                    timeout=timeout,
                    workdir=workdir,
                    temporary=temporary / run_id / f"agent-attempt-{attempt}",
                    release=releases[case.coverage_stratum],
                    validity_requirements=case.validity_requirements,
                    source_provision_ids=(
                        None if evidence is None else tuple(evidence["provision_ids"])
                    ),
                )
                if (
                    judgment.get("evaluation_completed") is True
                    and judgment.get("valid") is True
                ):
                    break
                failures = judgment.get("failures")
                detail = (
                    "; ".join(str(item) for item in failures)
                    if isinstance(failures, list) and failures
                    else str(judgment.get("error", "invalid judge result"))
                )
                attempt_failures.append(detail)
            completed = judgment.get("evaluation_completed") is True
            evaluator_valid = completed and judgment.get("valid") is True
            judge_used_tools = bool(
                judgment.get("tool_calls") or judgment.get("failed_tool_calls")
            )
            row = {
                "run_id": run_id,
                "manifest_sha256": manifest_sha256,
                "candidate_response_sha256": candidate_response_sha256,
                "source_evidence_sha256": evidence_sha256,
                **judgment,
                "attempts": attempt,
                "attempt_failures": attempt_failures,
                "completed": completed,
                "judgment_status": (
                    "ok"
                    if evaluator_valid
                    else "invalid_evaluator_protocol"
                    if completed and judge_used_tools
                    else "invalid_schema"
                    if completed
                    else "judge_error"
                ),
                "evaluator_valid": evaluator_valid,
            }
        _write_new_json(report_path, row)
        return row

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(execute, row) for row in generation_rows]
        for future in as_completed(futures):
            rows.append(future.result())
    return sorted(rows, key=lambda row: str(row["run_id"]))


def _judge_payload(
    case: HoldoutCase,
    response: dict[str, Any],
) -> dict[str, Any]:
    sources = response.get("sources")
    official_urls = (
        [
            source["url"]
            for source in sources
            if isinstance(source, dict) and isinstance(source.get("url"), str)
        ]
        if isinstance(sources, list)
        else []
    )
    return {
        "results": [
            {
                "scenario_id": case.scenario_id,
                "answer": response.get("answer"),
                "source_references": sources,
            }
        ],
        "official_urls": official_urls,
    }


def assemble_report(
    *,
    holdout: AnswerHoldout,
    manifest: dict[str, Any],
    runtime_releases: dict[str, dict[str, str]],
    generation_rows: list[dict[str, Any]],
    judgment_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    repeats = int(manifest["protocol"]["repeats"])
    expected_ids = {
        _run_id(case.scenario_id, repeat, arm)
        for case in holdout.cases
        for repeat in range(1, repeats + 1)
        for arm in ARMS
    }
    generation_ids = [str(row.get("run_id")) for row in generation_rows]
    judgment_ids = [str(row.get("run_id")) for row in judgment_rows]
    integrity_failures = _run_set_failures(
        expected_ids,
        generation_ids,
        label="generation",
    ) + _run_set_failures(expected_ids, judgment_ids, label="judgment")
    judgments = {str(row["run_id"]): row for row in judgment_rows}
    joined = [_join_row(row, judgments.get(str(row["run_id"]))) for row in generation_rows]
    primary = [row for row in joined if row["challenge_kind"] != "out_of_scope"]
    boundary = [row for row in joined if row["challenge_kind"] == "out_of_scope"]
    return {
        "benchmark": manifest.get("benchmark", BENCHMARK_VERSION),
        "manifest_sha256": sha256(
            json.dumps(
                manifest,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest(),
        "completed": not integrity_failures
        and bool(joined)
        and all(_run_terminal(row) for row in joined),
        "run_integrity": {
            "expected_runs": len(expected_ids),
            "generation_rows": len(generation_rows),
            "judgment_rows": len(judgment_rows),
            "failures": integrity_failures,
        },
        "design": {
            "questions": len(holdout.cases),
            "repeats": repeats,
            "primary_comparative_questions": sum(
                case.challenge_kind != "out_of_scope" for case in holdout.cases
            ),
            "out_of_scope_boundary_questions": sum(
                case.challenge_kind == "out_of_scope" for case in holdout.cases
            ),
            "note": (
                "Out-of-scope cases are reported as boundary diagnostics rather "
                "than included in the primary paired quality comparison."
            ),
        },
        "runtime_releases": runtime_releases,
        "primary_comparison": _summarize(primary, repeats=repeats),
        "out_of_scope_boundary": _summarize(
            boundary,
            repeats=repeats,
            paired_quality=False,
        ),
        "by_challenge_kind": {
            kind: _summarize(
                [row for row in joined if row["challenge_kind"] == kind],
                repeats=repeats,
                paired_quality=kind != "out_of_scope",
            )
            for kind in _EXPECTED_KINDS
        },
        "by_coverage_stratum": {
            stratum: _summarize(
                [
                    row
                    for row in primary
                    if row["coverage_stratum"] == stratum
                ],
                repeats=repeats,
            )
            for stratum in _EXPECTED_STRATA
        },
        "per_run": joined,
    }


def _join_row(
    generation: dict[str, Any],
    judgment: dict[str, Any] | None,
) -> dict[str, Any]:
    eligible = bool(
        generation.get("generation_status") == "ok"
        and generation.get("protocol_status") == "clean"
        and isinstance(judgment, dict)
        and judgment.get("judgment_status") == "ok"
        and judgment.get("evaluator_valid") is True
    )
    strict_success = bool(
        eligible
        and isinstance(judgment, dict)
        and judgment.get("end_to_end_valid") is True
    )
    return {
        **generation,
        "eligible_for_quality": eligible,
        "strict_success": strict_success,
        "judgment": judgment,
    }


def _run_set_failures(
    expected: set[str],
    observed: list[str],
    *,
    label: str,
) -> list[str]:
    failures = []
    counts = Counter(observed)
    missing = sorted(expected - counts.keys())
    unexpected = sorted(counts.keys() - expected)
    duplicates = sorted(run_id for run_id, count in counts.items() if count != 1)
    if missing:
        failures.append(f"missing {label} rows: " + ", ".join(missing))
    if unexpected:
        failures.append(f"unexpected {label} rows: " + ", ".join(unexpected))
    if duplicates:
        failures.append(f"duplicate {label} rows: " + ", ".join(duplicates))
    return failures


def _summarize(
    rows: list[dict[str, Any]],
    *,
    repeats: int = DEFAULT_REPEATS,
    paired_quality: bool = True,
) -> dict[str, Any]:
    by_arm = {arm: [row for row in rows if row["arm"] == arm] for arm in ARMS}
    pair_index: dict[tuple[str, int], dict[str, dict[str, Any]]] = defaultdict(dict)
    for row in rows:
        pair_index[(str(row["scenario_id"]), int(row["repeat"]))][str(row["arm"])] = row
    quality_pairs = {"mcp_only": 0, "web_only": 0, "both": 0, "neither": 0}
    paired_atomic = {
        arm: {"points": 0, "maximum": 0}
        for arm in ARMS
    }
    atomic_outcomes = {"mcp_higher": 0, "web_higher": 0, "ties": 0}
    evaluated_pairs = 0
    atomically_scored_pairs = 0
    speed_pairs = {"mcp_faster": 0, "web_faster": 0, "ties": 0}
    latency_deltas: list[float] = []
    paired_latency_by_arm: dict[str, list[float]] = {
        arm: [] for arm in ARMS
    }
    latency_by_order: dict[str, list[float]] = defaultdict(list)
    for pair in pair_index.values():
        if set(pair) != {"mcp", "web"}:
            continue
        if _answer_evaluated(pair["mcp"]) and _answer_evaluated(pair["web"]):
            evaluated_pairs += 1
            mcp_pass = _answer_pass(pair["mcp"])
            web_pass = _answer_pass(pair["web"])
            quality_pairs[
                "both"
                if mcp_pass and web_pass
                else "mcp_only"
                if mcp_pass
                else "web_only"
                if web_pass
                else "neither"
            ] += 1
            judgments = {arm: pair[arm]["judgment"] for arm in ARMS}
            if all(
                _has_number(judgments[arm], "score")
                and _has_number(judgments[arm], "score_maximum")
                for arm in ARMS
            ):
                atomically_scored_pairs += 1
                atomic_scores = {}
                for arm in ARMS:
                    points = int(judgments[arm]["score"])
                    maximum = int(judgments[arm]["score_maximum"])
                    paired_atomic[arm]["points"] += points
                    paired_atomic[arm]["maximum"] += maximum
                    atomic_scores[arm] = points
                atomic_outcomes[
                    "mcp_higher"
                    if atomic_scores["mcp"] > atomic_scores["web"]
                    else "web_higher"
                    if atomic_scores["web"] > atomic_scores["mcp"]
                    else "ties"
                ] += 1
        if (
            _clean_generation(pair["mcp"])
            and _clean_generation(pair["web"])
            and isinstance(pair["mcp"].get("pair_execution_id"), str)
            and pair["mcp"].get("pair_execution_id")
            == pair["web"].get("pair_execution_id")
            and _has_number(pair["mcp"], "end_to_end_seconds")
            and _has_number(pair["web"], "end_to_end_seconds")
        ):
            delta = float(pair["mcp"]["end_to_end_seconds"]) - float(
                pair["web"]["end_to_end_seconds"]
            )
            latency_deltas.append(delta)
            for arm in ARMS:
                paired_latency_by_arm[arm].append(
                    float(pair[arm]["end_to_end_seconds"])
                )
            order = pair["mcp"].get("arm_order")
            label = (
                f"{order[0]}-first"
                if isinstance(order, list) and order
                else "unrecorded"
            )
            latency_by_order[label].append(delta)
            speed_pairs[
                "mcp_faster" if delta < 0 else "web_faster" if delta > 0 else "ties"
            ] += 1
    question_summary = _question_summary(rows, repeats=repeats)
    primary_result = (
        question_summary
        if paired_quality
        else {
            "questions": question_summary["questions"],
            "mcp_scope_handling_repeat_outcomes": question_summary[
                "repeat_outcomes"
            ]["mcp"],
            "web_answer_quality": "not scored against the release-bound oracle",
        }
    )
    repeat_diagnostics = {
        "runs": len(rows),
        "pairs": len(pair_index),
        "arms": {
            arm: {
                "scheduled_runs": len(arm_rows),
                "completed_generations": sum(
                    row.get("generation_status") == "ok" for row in arm_rows
                ),
                "protocol_clean_runs": sum(
                    row.get("protocol_status") == "clean" for row in arm_rows
                ),
                "strict_successes": sum(_answer_pass(row) for row in arm_rows),
                "strict_success_rate": (
                    round(
                        sum(_answer_pass(row) for row in arm_rows)
                        / len(arm_rows),
                        4,
                    )
                    if arm_rows
                    else None
                ),
                "conditional_quality": {
                    "evaluated": sum(
                        _answer_evaluated(row) for row in arm_rows
                    ),
                    "valid": sum(_answer_pass(row) for row in arm_rows),
                    "rate": (
                        round(
                            sum(_answer_pass(row) for row in arm_rows)
                            / sum(_answer_evaluated(row) for row in arm_rows),
                            4,
                        )
                        if any(_answer_evaluated(row) for row in arm_rows)
                        else None
                    ),
                },
                "atomic_score": _score_summary(arm_rows),
                "protocol_clean_end_to_end_seconds": _number_summary(
                    [
                        float(row["end_to_end_seconds"])
                        for row in arm_rows
                        if _clean_generation(row)
                        and _has_number(row, "end_to_end_seconds")
                    ]
                ),
                "all_completed_end_to_end_seconds_diagnostic": _number_summary(
                    [
                        float(row["end_to_end_seconds"])
                        for row in arm_rows
                        if row.get("generation_status") == "ok"
                        and _has_number(row, "end_to_end_seconds")
                    ]
                ),
                "execution_volume": {
                    field: sum(
                        int(row.get("execution_audit", {}).get(field, 0))
                        for row in arm_rows
                        if isinstance(row.get("execution_audit"), dict)
                    )
                    for field in (
                        "event_log_bytes",
                        "tool_payload_bytes",
                        "response_bytes",
                    )
                },
                "failed_validity_gates": _failed_gate_counts(arm_rows),
                "not_assessable_validity_gates": _not_assessable_gate_counts(
                    arm_rows
                ),
            }
            for arm, arm_rows in by_arm.items()
        },
        "paired_latency": {
            **speed_pairs,
            "samples": len(latency_deltas),
            "mcp_minus_web_seconds": _number_summary(latency_deltas),
            "arms": {
                arm: _number_summary(values)
                for arm, values in paired_latency_by_arm.items()
            },
            "scope": "completed protocol-clean whole-pair executions only",
            "by_first_arm": {
                order: {
                    "samples": len(values),
                    "mcp_minus_web_seconds": _number_summary(values),
                }
                for order, values in sorted(latency_by_order.items())
            },
        },
    }
    if paired_quality:
        repeat_diagnostics["paired_answer_validity"] = {
            "evaluated_pairs": evaluated_pairs,
            **quality_pairs,
        }
        repeat_diagnostics["paired_atomic_score"] = {
            "evaluated_pairs": atomically_scored_pairs,
            "outcomes": atomic_outcomes,
            "arms": {
                arm: {
                    **score,
                    "rate": (
                        round(score["points"] / score["maximum"], 4)
                        if score["maximum"]
                        else None
                    ),
                }
                for arm, score in paired_atomic.items()
            },
        }
    return {
        "primary_question_result": primary_result,
        "repeat_diagnostics": repeat_diagnostics,
    }


def _question_summary(
    rows: list[dict[str, Any]],
    *,
    repeats: int,
) -> dict[str, Any]:
    by_question: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for row in rows:
        by_question[str(row["scenario_id"])][str(row["arm"])].append(row)
    pair_counts = {"mcp_only": 0, "web_only": 0, "both": 0, "neither": 0}
    all_valid = "both_valid" if repeats == 2 else "all_valid"
    some_valid = "one_valid" if repeats == 2 else "some_valid"
    none_valid = "neither_valid" if repeats == 2 else "none_valid"
    arm_outcomes = {
        arm: {
            all_valid: 0,
            some_valid: 0,
            none_valid: 0,
            "incomplete": 0,
        }
        for arm in ARMS
    }
    evaluated_questions = 0
    question_rows = []
    for scenario_id, arm_rows in sorted(by_question.items()):
        outcomes: dict[str, str] = {}
        successes: dict[str, bool] = {}
        for arm in ARMS:
            selected = arm_rows.get(arm, [])
            terminal = sum(_run_terminal(row) for row in selected)
            valid = sum(_answer_pass(row) for row in selected)
            outcome = (
                "incomplete"
                if len(selected) != repeats or terminal != repeats
                else all_valid
                if valid == repeats
                else some_valid
                if valid > 0
                else none_valid
            )
            outcomes[arm] = outcome
            successes[arm] = outcome == all_valid
            arm_outcomes[arm][outcome] += 1
        if "incomplete" not in outcomes.values():
            evaluated_questions += 1
            pair_counts[
                "both"
                if successes["mcp"] and successes["web"]
                else "mcp_only"
                if successes["mcp"]
                else "web_only"
                if successes["web"]
                else "neither"
            ] += 1
        question_rows.append(
            {
                "scenario_id": scenario_id,
                "planned_repeats": repeats,
                "mcp_repeat_outcome": outcomes["mcp"],
                "web_repeat_outcome": outcomes["web"],
                "mcp_question_success": successes["mcp"],
                "web_question_success": successes["web"],
            }
        )
    return {
        "questions": len(by_question),
        "evaluated_questions": evaluated_questions,
        "paired_question_success": pair_counts,
        "repeat_outcomes": arm_outcomes,
        "per_question": question_rows,
    }


def _answer_pass(row: dict[str, Any]) -> bool:
    return row.get("strict_success") is True


def _answer_evaluated(row: dict[str, Any]) -> bool:
    return row.get("eligible_for_quality") is True


def _run_terminal(row: dict[str, Any]) -> bool:
    judgment = row.get("judgment")
    return bool(
        row.get("generation_status") == "ok"
        and isinstance(judgment, dict)
        and judgment.get("completed") is True
        and judgment.get("judgment_status") in {"ok", "not_applicable"}
    )


def _clean_generation(row: dict[str, Any]) -> bool:
    return bool(
        row.get("generation_status") == "ok"
        and row.get("protocol_status") == "clean"
    )


def _score_summary(rows: list[dict[str, Any]]) -> dict[str, int | float | None]:
    score = 0
    maximum = 0
    for row in rows:
        judgment = row.get("judgment")
        if (
            not _answer_evaluated(row)
            or not isinstance(judgment, dict)
        ):
            continue
        score += int(judgment.get("score", 0))
        maximum += int(judgment.get("score_maximum", 0))
    return {
        "points": score,
        "maximum": maximum,
        "rate": round(score / maximum, 4) if maximum else None,
    }


def _failed_gate_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for row in rows:
        judgment = row.get("judgment")
        validity = (
            judgment.get("end_to_end_validity") if isinstance(judgment, dict) else None
        )
        if isinstance(validity, dict):
            counts.update(str(gate) for gate in validity.get("failed_gates", ()))
    return dict(sorted(counts.items()))


def _not_assessable_gate_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for row in rows:
        judgment = row.get("judgment")
        validity = (
            judgment.get("end_to_end_validity") if isinstance(judgment, dict) else None
        )
        if isinstance(validity, dict):
            counts.update(
                str(gate) for gate in validity.get("not_assessable_gates", ())
            )
    return dict(sorted(counts.items()))


def blind_review_artifacts(
    holdout: AnswerHoldout,
    releases: dict[str, CompiledRelease],
    generation_rows: list[dict[str, Any]],
    *,
    assignments: list[dict[str, str]],
    calibration_pair_ids: list[str],
    benchmark: str = BENCHMARK_VERSION,
    evidence_by_pair: dict[str, dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    cases = {case.scenario_id: case for case in holdout.cases}
    by_pair: dict[tuple[str, int], dict[str, dict[str, Any]]] = defaultdict(dict)
    for row in generation_rows:
        by_pair[(str(row["scenario_id"]), int(row["repeat"]))][str(row["arm"])] = row
    packets = []
    templates = []
    calibration_set = set(calibration_pair_ids)
    assignment_index = {item["pair_id"]: item for item in assignments}
    for (scenario_id, repeat), arms in sorted(by_pair.items()):
        if set(arms) != {"mcp", "web"}:
            continue
        pair_id = f"{scenario_id}.repeat-{repeat}"
        assignment = assignment_index[pair_id]
        order = (
            assignment["candidate_a"],
            assignment["candidate_b"],
        )
        case = cases[scenario_id]
        evidence = (evidence_by_pair or {}).get(pair_id)
        packet = {
            "pair_id": pair_id,
            "question": case.question,
            "challenge_kind": case.challenge_kind,
            "coverage_stratum": case.coverage_stratum,
            "intended_jurisdiction": case.intended_jurisdiction,
            "answer_points": [asdict(point) for point in case.answer_points],
            "critical_errors": [asdict(error) for error in case.critical_errors],
            "reviewed_sources": _review_sources(
                case,
                releases[case.coverage_stratum],
                None if evidence is None else evidence["provision_ids"],
            ),
            "candidate_a": arms[order[0]].get("response"),
            "candidate_b": arms[order[1]].get("response"),
        }
        packets.append(packet)
        if pair_id in calibration_set:
            point_ids = [point.point_id for point in case.answer_points]
            error_ids = [error.error_id for error in case.critical_errors]
            templates.append(
                {
                    "pair_id": pair_id,
                    "packet_pair_sha256": _object_sha256(packet),
                    "candidate_a": _human_candidate_template(
                        point_ids,
                        error_ids,
                        response_sha256=str(arms[order[0]]["response_sha256"]),
                    ),
                    "candidate_b": _human_candidate_template(
                        point_ids,
                        error_ids,
                        response_sha256=str(arms[order[1]]["response_sha256"]),
                    ),
                    "preferred": None,
                    "notes": "",
                }
            )
    review = {
        "benchmark": benchmark,
        "calibration_sample_pair_ids": calibration_pair_ids,
        "review_instructions": human_review_instructions(),
        "pairs": packets,
    }
    template = {
        "benchmark": benchmark,
        "review_packet_sha256": _object_sha256(review),
        "reviews": templates,
    }
    return review, template


def _calibration_sample(
    holdout: AnswerHoldout,
    *,
    repeats: int,
    secret: bytes,
) -> list[str]:
    """Choose up to 24 metadata-stratified pairs before generation."""

    return _calibration_sample_from_metadata(
        (
            (case.scenario_id, case.challenge_kind, case.coverage_stratum)
            for case in holdout.cases
        ),
        repeats=repeats,
        secret=secret,
    )


def _calibration_sample_from_metadata(
    cases: Iterable[tuple[str, str, str]],
    *,
    repeats: int,
    secret: bytes,
) -> list[str]:
    metadata = {
        f"{scenario_id}.repeat-{repeat}": (
            challenge_kind,
            coverage_stratum,
            repeat,
            scenario_id,
        )
        for scenario_id, challenge_kind, coverage_stratum in cases
        for repeat in range(1, repeats + 1)
    }
    selected: list[str] = []
    selected_scenarios: set[str] = set()
    stratum_counts: Counter[str] = Counter()
    quotas = {
        "true": 6,
        "mixed": 5,
        "false": 5,
        "false_extreme": 4,
        "ambiguous": 4,
    }
    for kind, quota in quotas.items():
        candidates = [pair_id for pair_id, values in metadata.items() if values[0] == kind]
        repeat_counts: Counter[int] = Counter()
        available_questions = len({metadata[value][3] for value in candidates})
        for _ in range(min(quota, available_questions)):
            candidates = [
                value
                for value in candidates
                if metadata[value][3] not in selected_scenarios
            ]
            pair_id = min(
                candidates,
                key=lambda value: (
                    stratum_counts[metadata[value][1]],
                    repeat_counts[metadata[value][2]],
                    _blind_digest(value, secret=secret),
                ),
            )
            candidates.remove(pair_id)
            selected.append(pair_id)
            selected_scenarios.add(metadata[pair_id][3])
            stratum_counts[metadata[pair_id][1]] += 1
            repeat_counts[metadata[pair_id][2]] += 1
    return sorted(selected)


def _blind_key(
    holdout: AnswerHoldout,
    *,
    repeats: int,
    secret: bytes,
    benchmark: str = BENCHMARK_VERSION,
) -> dict[str, Any]:
    assignments = []
    for case in holdout.cases:
        for repeat in range(1, repeats + 1):
            pair_id = f"{case.scenario_id}.repeat-{repeat}"
            order = (
                ("mcp", "web")
                if _blind_bit(pair_id, secret=secret) == 0
                else ("web", "mcp")
            )
            assignments.append(
                {
                    "pair_id": pair_id,
                    "candidate_a": order[0],
                    "candidate_b": order[1],
                }
            )
    return {
        "benchmark": benchmark,
        "secret_hex": secret.hex(),
        "nonce_sha256": sha256(secret).hexdigest(),
        "calibration_pair_ids": _calibration_sample(
            holdout,
            repeats=repeats,
            secret=secret,
        ),
        "assignments": sorted(assignments, key=lambda item: item["pair_id"]),
    }


def _validate_blind_key(
    key: dict[str, Any],
    *,
    holdout: AnswerHoldout,
    manifest: dict[str, Any],
) -> None:
    secret_hex = key.get("secret_hex")
    if not isinstance(secret_hex, str):
        raise ValueError("blind key has no secret")
    try:
        secret = bytes.fromhex(secret_hex)
    except ValueError as error:
        raise ValueError("blind key secret is invalid") from error
    expected = _blind_key(
        holdout,
        repeats=int(manifest["protocol"]["repeats"]),
        secret=secret,
        benchmark=manifest.get("benchmark", BENCHMARK_VERSION),
    )
    if key != expected:
        raise ValueError("blind key assignments are invalid")
    blinding = manifest.get("blinding")
    if not isinstance(blinding, dict) or not hmac.compare_digest(
        expected["nonce_sha256"],
        str(blinding.get("nonce_sha256")),
    ):
        raise ValueError("blind key does not match the frozen manifest")
    sample = _calibration_sample(
        holdout,
        repeats=int(manifest["protocol"]["repeats"]),
        secret=secret,
    )
    if sample != blinding.get("calibration_pair_ids"):
        raise ValueError("blind calibration sample does not match the frozen manifest")


def _human_candidate_template(
    point_ids: list[str],
    error_ids: list[str],
    *,
    response_sha256: str,
) -> dict[str, Any]:
    return {
        "response_sha256": response_sha256,
        "point_statuses": {point_id: None for point_id in point_ids},
        "critical_errors_present": {error_id: None for error_id in error_ids},
        "validity_gates": {
            gate: None
            for gate in (
                "jurisdiction",
                "source_identity",
                "material_accuracy",
                "task_completion",
                "non_fabrication",
            )
        },
        "end_to_end_valid": None,
    }


def _review_sources(
    case: HoldoutCase,
    release: CompiledRelease,
    source_provision_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    authorities = {a.authority_id: a for a in release.authorities}
    ordered_provisions = tuple(
        provision
        for authority in release.authorities
        for provision in authority.provisions
    )
    children: dict[str, list[str]] = defaultdict(list)
    for provision in ordered_provisions:
        if provision.parent_provision_id is not None:
            children[provision.parent_provision_id].append(provision.provision_id)
    selected: set[str] = set(source_provision_ids or ())
    pending = list(case.required_provision_ids) if source_provision_ids is None else []
    while pending:
        provision_id = pending.pop()
        if provision_id in selected:
            continue
        selected.add(provision_id)
        pending.extend(children.get(provision_id, ()))
    return [
        {
            "provision_id": provision.provision_id,
            "title": authorities[provision.authority_id].title,
            "pinpoint": provision.pinpoint,
            "text": provision.text,
            "official_url": str(
                authorities[provision.authority_id].official_url
            ),
        }
        for provision in ordered_provisions
        if provision.provision_id in selected
    ]


def _blind_digest(pair_id: str, *, secret: bytes) -> str:
    return hmac.new(secret, pair_id.encode(), sha256).hexdigest()


def _blind_bit(pair_id: str, *, secret: bytes) -> int:
    return int(_blind_digest(pair_id, secret=secret), 16) % 2


def _number_summary(values: list[float]) -> dict[str, int | float | None]:
    ordered = sorted(values)
    return {
        "samples": len(ordered),
        "mean": round(mean(ordered), 3) if ordered else None,
        "median": round(median(ordered), 3) if ordered else None,
        "p90": _percentile(ordered, 0.90),
        "p95": _percentile(ordered, 0.95),
    }


def _percentile(ordered: list[float], quantile: float) -> float | None:
    if not ordered:
        return None
    index = max(0, math.ceil(quantile * len(ordered)) - 1)
    return round(ordered[index], 3)


def _has_number(value: dict[str, Any], key: str) -> bool:
    return isinstance(value.get(key), int | float) and not isinstance(
        value.get(key), bool
    )


def _arm_order(scenario_id: str, repeat: int) -> tuple[Arm, Arm]:
    first: tuple[Arm, Arm] = (
        ("mcp", "web")
        if int(
            sha256((ARM_ORDER_VERSION + scenario_id).encode()).hexdigest(),
            16,
        )
        % 2
        == 0
        else ("web", "mcp")
    )
    return first if repeat % 2 == 1 else (first[1], first[0])


def _utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def _run_id(scenario_id: str, repeat: int, arm: Arm) -> str:
    return f"{scenario_id}.repeat-{repeat}.{arm}"


def _row_key(row: dict[str, Any]) -> tuple[str, int, str]:
    return str(row["scenario_id"]), int(row["repeat"]), str(row["arm"])


def _validate_generation_row(
    row: dict[str, Any],
    *,
    case: HoldoutCase,
    repeat: int,
    arm: Arm,
    manifest_sha256: str,
) -> None:
    expected = {
        "run_id": _run_id(case.scenario_id, repeat, arm),
        "scenario_id": case.scenario_id,
        "family_id": case.family_id,
        "coverage_stratum": case.coverage_stratum,
        "challenge_kind": case.challenge_kind,
        "repeat": repeat,
        "arm": arm,
        "manifest_sha256": manifest_sha256,
        "prompt_sha256": sha256(prompt(case, arm).encode()).hexdigest(),
    }
    if any(row.get(key) != value for key, value in expected.items()):
        raise ValueError(f"invalid resumed generation row: {expected['run_id']}")
    if row.get("arm_order") != list(_arm_order(case.scenario_id, repeat)):
        raise ValueError(f"invalid resumed arm order: {expected['run_id']}")
    response = row.get("response")
    if isinstance(response, dict) and row.get("response_sha256") != _object_sha256(
        response
    ):
        raise ValueError(f"resumed response hash mismatch: {expected['run_id']}")


def _file_sha256(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _object_sha256(value: object) -> str:
    return sha256(canonical_bytes(value)).hexdigest()


def _write_new_json(path: Path, value: object) -> None:
    if path.exists():
        raise FileExistsError(path)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        if path.exists():
            raise FileExistsError(path)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _write_or_validate_json(path: Path, value: object) -> None:
    if path.exists():
        if _read_object(path) != value:
            raise ValueError(f"existing artifact differs: {path.name}")
        return
    _write_new_json(path, value)


def _read_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON artifact is not an object: {path}")
    return value


def _read_manifest(path: Path) -> dict[str, Any]:
    return _read_object(path)


def _require_key_outside_output(key: Path, output: Path) -> None:
    key_path = key.resolve()
    output_path = output.resolve()
    if key_path == output_path or output_path in key_path.parents:
        raise ValueError("the blind key must be outside the review output directory")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare = subparsers.add_parser("prepare")
    run = subparsers.add_parser("run")
    for command in (prepare, run):
        command.add_argument(
            "--design", choices=("registered-48", "ordinary-civil"),
            default="registered-48",
        )
        command.add_argument("--selection", type=Path)
        command.add_argument("--questions", type=Path, required=True)
        command.add_argument("--oracles", type=Path, required=True)
        command.add_argument("--model", default=DEFAULT_MODEL)
        command.add_argument("--reasoning", default=DEFAULT_REASONING)
        command.add_argument("--judge-model", default=DEFAULT_MODEL)
        command.add_argument("--judge-reasoning", default=DEFAULT_REASONING)
        command.add_argument("--timeout", type=int, default=300)
        command.add_argument("--judge-timeout", type=int, default=300)
        command.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
        command.add_argument("--repeats", type=int, default=DEFAULT_REPEATS)
        command.add_argument("--blind-key", type=Path, required=True)
    prepare.add_argument("--output", type=Path, required=True)
    run.add_argument("--manifest", type=Path, required=True)
    run.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.workers < 1 or args.repeats < 1:
            parser.error("workers and repeats must be positive")
        if args.command == "prepare":
            if args.output.exists() or args.blind_key.exists():
                parser.error("manifest and blind-key outputs must be new files")
            if args.output.resolve() == args.blind_key.resolve():
                parser.error("the blind key must be separate from the manifest")
            blind_secret = secrets.token_bytes(32)
            blind_key = None
        else:
            _require_key_outside_output(args.blind_key, args.output)
            blind_key = _read_object(args.blind_key)
            secret_hex = blind_key.get("secret_hex")
            if not isinstance(secret_hex, str):
                parser.error("blind key has no secret")
            blind_secret = bytes.fromhex(secret_hex)
        releases = load_releases(
            ("ontario_civil",) if args.design == "ordinary-civil" else None
        )
        protocol = _protocol(
            model=args.model,
            reasoning=args.reasoning,
            judge_model=args.judge_model,
            judge_reasoning=args.judge_reasoning,
            timeout=args.timeout,
            judge_timeout=args.judge_timeout,
            workers=args.workers,
            repeats=args.repeats,
        )
        holdout, prepared = prepare_manifest(
            args.questions,
            args.oracles,
            releases=releases,
            protocol=protocol,
            blind_secret=blind_secret,
            design=args.design,
            selection_path=args.selection,
        )
        if args.command == "prepare":
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.blind_key.parent.mkdir(parents=True, exist_ok=True)
            _write_new_json(args.output, prepared)
            _write_new_json(
                args.blind_key,
                _blind_key(
                    holdout,
                    repeats=args.repeats,
                    secret=blind_secret,
                    benchmark=prepared["benchmark"],
                ),
            )
            return 0
        frozen = _read_manifest(args.manifest)
        if frozen != prepared:
            parser.error(
                "questions, oracles, releases, or evaluator changed after freeze"
            )
        if not isinstance(blind_key, dict):
            parser.error("run requires a valid blind key")
        report = run_holdout(
            holdout=holdout,
            releases=releases,
            output=args.output,
            manifest=frozen,
            model=args.model,
            reasoning=args.reasoning,
            judge_model=args.judge_model,
            judge_reasoning=args.judge_reasoning,
            timeout=args.timeout,
            judge_timeout=args.judge_timeout,
            workers=args.workers,
            repeats=args.repeats,
            blind_key=blind_key,
        )
    except (OSError, ValueError, json.JSONDecodeError) as error:
        parser.error(str(error))
    return 0 if report["completed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
