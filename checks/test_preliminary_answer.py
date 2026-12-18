from __future__ import annotations

import json
from dataclasses import replace
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from agent_checks.answer_holdout import AnswerHoldout, HoldoutCase
from agent_checks.codex import AgentCheckError, AgentRun, StdioMcpServer
from agent_checks.preliminary_answer import (
    _arm_order,
    _calibration_sample,
    _protocol,
    _require_key_outside_output,
    _review_sources,
    _run_generations,
    _run_judgments,
    _summarize,
    _validate_design,
    assemble_report,
    prepare_manifest,
    prompt,
    run_holdout,
)
from ontario_civil_procedure import compile_profile
from ontario_civil_procedure.model import CompiledRelease


def _case(
    scenario_id: str,
    stratum: str = "ontario_civil",
    kind: str = "true",
) -> HoldoutCase:
    return HoldoutCase(
        scenario_id=scenario_id,
        family_id=f"family-{scenario_id}",
        coverage_stratum=stratum,  # type: ignore[arg-type]
        compiled_release_id="release.test",
        challenge_kind=kind,  # type: ignore[arg-type]
        audience="public",
        intended_jurisdiction="Ontario",
        question="Can I take this procedural step?",
        answer_points=(),
        critical_errors=(),
    )


def _valid_holdout() -> AnswerHoldout:
    cases = []
    ordinal = 0
    design = {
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
    for stratum, kinds in design.items():
        for kind, count in kinds.items():
            for _ in range(count):
                ordinal += 1
                cases.append(_case(f"case-{ordinal}", stratum, kind))
    return AnswerHoldout("questions-v1", "oracle-v1", date(2026, 9, 3), tuple(cases))


def test_registered_holdout_design_is_exact() -> None:
    holdout = _valid_holdout()

    _validate_design(holdout)

    with pytest.raises(ValueError, match="48-case design"):
        _validate_design(
            AnswerHoldout(
                holdout.version,
                holdout.oracle_version,
                holdout.reviewed_on,
                holdout.cases[:-1],
            )
        )


def test_prompts_differ_only_in_retrieval_instruction() -> None:
    case = _case("prompt")
    mcp = prompt(case, "mcp")
    web = prompt(case, "web")

    assert mcp.replace(
        "Use only the procedure MCP tools. Do not use web search.",
        "RETRIEVAL",
    ) == web.replace(
        "Use only live web search. Do not use MCP tools.",
        "RETRIEVAL",
    )
    assert "false" not in mcp.casefold()
    assert "presupposition" not in mcp.casefold()
    assert "The question concerns Ontario law." in mcp
    assert case.scenario_id not in mcp


def test_review_packet_includes_cited_provision_descendants() -> None:
    authority = SimpleNamespace(
        authority_id="authority.test",
        title="Test Rules",
        official_url="https://example.test/rules",
        provisions=(
            SimpleNamespace(
                provision_id="provision.test.parent",
                parent_provision_id=None,
                authority_id="authority.test",
                pinpoint="rule 1 (1)",
                text="The following apply:",
            ),
            SimpleNamespace(
                provision_id="provision.test.child",
                parent_provision_id="provision.test.parent",
                authority_id="authority.test",
                pinpoint="rule 1 (1) (a)",
                text="(a) the operative detail.",
            ),
            SimpleNamespace(
                provision_id="provision.test.grandchild",
                parent_provision_id="provision.test.child",
                authority_id="authority.test",
                pinpoint="rule 1 (1) (a) (i)",
                text="(i) the nested detail.",
            ),
        ),
    )

    sources = _review_sources(
        cast(
            HoldoutCase,
            SimpleNamespace(required_provision_ids=("provision.test.parent",)),
        ),
        cast(CompiledRelease, SimpleNamespace(authorities=(authority,))),
    )

    assert [source["provision_id"] for source in sources] == [
        "provision.test.parent",
        "provision.test.child",
        "provision.test.grandchild",
    ]


def test_summary_reports_paired_validity_and_tail_latency() -> None:
    rows = []
    for arm, elapsed, passed in (("mcp", 1.0, True), ("web", 2.0, False)):
        rows.append(
            {
                "scenario_id": "case-1",
                "repeat": 1,
                "arm": arm,
                "completed": True,
                "generation_status": "ok",
                "protocol_valid": True,
                "protocol_status": "clean",
                "pair_execution_id": "pair-1",
                "end_to_end_seconds": elapsed,
                "eligible_for_quality": True,
                "strict_success": passed,
                "execution_audit": {
                    "event_log_bytes": 100,
                    "tool_payload_bytes": 20,
                    "response_bytes": 40,
                },
                "judgment": {
                    "completed": True,
                    "judgment_status": "ok",
                    "evaluator_valid": True,
                    "valid": True,
                    "end_to_end_valid": passed,
                    "score": 2 if passed else 0,
                    "score_maximum": 2,
                    "end_to_end_validity": {
                        "failed_gates": [] if passed else ["material_accuracy"],
                        "not_assessable_gates": (
                            [] if passed else ["non_fabrication"]
                        ),
                    },
                },
            }
        )

    summary = _summarize(rows)

    diagnostics = summary["repeat_diagnostics"]
    assert diagnostics["paired_answer_validity"]["evaluated_pairs"] == 1
    assert diagnostics["paired_answer_validity"]["mcp_only"] == 1
    assert diagnostics["paired_atomic_score"] == {
        "evaluated_pairs": 1,
        "outcomes": {"mcp_higher": 1, "web_higher": 0, "ties": 0},
        "arms": {
            "mcp": {"points": 2, "maximum": 2, "rate": 1.0},
            "web": {"points": 0, "maximum": 2, "rate": 0.0},
        },
    }
    assert diagnostics["paired_latency"]["mcp_faster"] == 1
    assert diagnostics["paired_latency"]["mcp_minus_web_seconds"]["median"] == -1.0
    assert diagnostics["paired_latency"]["arms"]["mcp"]["median"] == 1.0
    assert diagnostics["paired_latency"]["arms"]["web"]["median"] == 2.0
    assert diagnostics["arms"]["web"]["failed_validity_gates"] == {
        "material_accuracy": 1
    }
    assert diagnostics["arms"]["web"]["not_assessable_validity_gates"] == {
        "non_fabrication": 1
    }


def test_second_repeat_reverses_the_first_arm_order() -> None:
    first = _arm_order("case-1", 1)

    assert _arm_order("case-1", 2) == (first[1], first[0])


def test_generation_runner_executes_each_pair_in_counterbalanced_order(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    observed: list[str] = []

    def run_codex(**kwargs: object) -> AgentRun:
        arm = "web" if kwargs.get("enable_web") is True else "mcp"
        observed.append(arm)
        tool = "web_search" if arm == "web" else "ontario.search_palace"
        return AgentRun(response={}, elapsed_seconds=1.0, tool_calls=(tool,))

    monkeypatch.setattr("agent_checks.preliminary_answer.run_codex", run_codex)
    output = tmp_path / "responses"
    temporary = tmp_path / "temporary"
    output.mkdir()
    temporary.mkdir()
    case = _case("case-1")

    first_rows = _run_generations(
        ((case, 1), (case, 2)),
        output=output,
        temporary=temporary,
        servers={
            "ontario_civil": StdioMcpServer("ontario", "python", ("-m", "server"))
        },
        model="test-model",
        reasoning="low",
        timeout=1,
        workers=1,
    )

    first = list(_arm_order(case.scenario_id, 1))
    assert observed == first + list(reversed(first))
    observed.clear()
    resumed_rows = _run_generations(
        ((case, 1), (case, 2)),
        output=output,
        temporary=temporary,
        servers={
            "ontario_civil": StdioMcpServer("ontario", "python", ("-m", "server"))
        },
        model="test-model",
        reasoning="low",
        timeout=1,
        workers=1,
    )
    assert observed == []
    assert resumed_rows == first_rows


def test_generation_runner_does_not_publish_an_interrupted_pair(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    calls = 0

    def run_codex(**kwargs: object) -> AgentRun:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("interrupted")
        arm = "web" if kwargs.get("enable_web") is True else "mcp"
        tool = "web_search" if arm == "web" else "ontario.search_palace"
        return AgentRun(response={}, elapsed_seconds=1.0, tool_calls=(tool,))

    monkeypatch.setattr("agent_checks.preliminary_answer.run_codex", run_codex)
    output = tmp_path / "responses"
    temporary = tmp_path / "temporary"
    output.mkdir()
    temporary.mkdir()
    case = _case("case-1")
    arguments = {
        "output": output,
        "temporary": temporary,
        "servers": {
            "ontario_civil": StdioMcpServer("ontario", "python", ("-m", "server"))
        },
        "model": "test-model",
        "reasoning": "low",
        "timeout": 1,
        "workers": 1,
    }
    with pytest.raises(RuntimeError, match="interrupted"):
        _run_generations(((case, 1),), **arguments)  # type: ignore[arg-type]
    assert list(output.iterdir()) == []


def test_generation_latency_includes_a_failed_attempt(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    calls = 0
    clock = iter((0.0, 3.0, 3.0, 5.0))

    def run_codex(**kwargs: object) -> AgentRun:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise AgentCheckError("transient")
        arm = "web" if kwargs.get("enable_web") is True else "mcp"
        tool = "web_search" if arm == "web" else "ontario.search_palace"
        return AgentRun(response={}, elapsed_seconds=1.0, tool_calls=(tool,))

    monkeypatch.setattr("agent_checks.preliminary_answer.run_codex", run_codex)
    monkeypatch.setattr(
        "agent_checks.preliminary_answer.time.monotonic",
        lambda: next(clock),
    )
    output = tmp_path / "responses"
    temporary = tmp_path / "temporary"
    output.mkdir()
    temporary.mkdir()

    rows = _run_generations(
        ((_case("case-1"), 1),),
        output=output,
        temporary=temporary,
        servers={
            "ontario_civil": StdioMcpServer("ontario", "python", ("-m", "server"))
        },
        model="test-model",
        reasoning="low",
        timeout=1,
        workers=1,
    )

    first_arm = _arm_order("case-1", 1)[0]
    first = next(row for row in rows if row["arm"] == first_arm)
    assert first["attempts"] == 2
    assert first["successful_attempt_seconds"] == 1.0
    assert first["end_to_end_seconds"] == 3.0


def test_resumed_judgment_is_bound_to_candidate_response(tmp_path: Path) -> None:
    output = tmp_path / "judgments"
    temporary = tmp_path / "temporary"
    output.mkdir()
    temporary.mkdir()
    run_id = "case-1.repeat-1.web"
    (output / f"{run_id}.json").write_text(
        json.dumps(
            {
                "run_id": run_id,
                "manifest_sha256": "manifest",
                "candidate_response_sha256": "stale",
                "judgment_status": "not_applicable",
            }
        ),
        encoding="utf-8",
    )
    holdout = AnswerHoldout(
        "questions-v1",
        "oracle-v1",
        date(2026, 9, 3),
        (_case("case-1", kind="out_of_scope"),),
    )

    with pytest.raises(ValueError, match="invalid resumed judgment"):
        _run_judgments(
            holdout=holdout,
            releases={},
            generation_rows=[
                {
                    "run_id": run_id,
                    "scenario_id": "case-1",
                    "arm": "web",
                    "completed": True,
                    "response_sha256": "current",
                    "response": {},
                }
            ],
            output=output,
            temporary=temporary,
            model="test-model",
            reasoning="low",
            timeout=1,
            workers=1,
            manifest_sha256="manifest",
        )


def test_judgment_runner_retries_invalid_evaluator_output(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    calls = 0

    def judge_answer(**_kwargs: object) -> dict[str, object]:
        nonlocal calls
        calls += 1
        if calls == 1:
            return {
                "evaluation_completed": True,
                "valid": False,
                "failures": ["invalid evaluator schema"],
            }
        return {
            "evaluation_completed": True,
            "valid": True,
            "failures": [],
            "end_to_end_valid": True,
        }

    monkeypatch.setattr("agent_checks.preliminary_answer.judge_answer", judge_answer)
    output = tmp_path / "judgments"
    temporary = tmp_path / "temporary"
    output.mkdir()
    temporary.mkdir()
    case = _case("case-1")
    holdout = AnswerHoldout(
        "questions-v1",
        "oracle-v1",
        date(2026, 9, 3),
        (case,),
    )

    rows = _run_judgments(
        holdout=holdout,
        releases={"ontario_civil": None},  # type: ignore[dict-item]
        generation_rows=[
            {
                "run_id": "case-1.repeat-1.mcp",
                "scenario_id": "case-1",
                "arm": "mcp",
                "completed": True,
                "response_sha256": "response",
                "response": {"answer": "Answer", "sources": []},
            }
        ],
        output=output,
        temporary=temporary,
        model="test-model",
        reasoning="low",
        timeout=1,
        workers=1,
        manifest_sha256="manifest",
    )

    assert calls == 2
    assert rows[0]["attempts"] == 2
    assert rows[0]["attempt_failures"] == ["invalid evaluator schema"]
    assert rows[0]["judgment_status"] == "ok"


def test_calibration_sample_uses_24_distinct_questions() -> None:
    sample = _calibration_sample(_valid_holdout(), repeats=2, secret=b"x" * 32)

    assert len(sample) == 24
    assert len({pair_id.rsplit(".repeat-", 1)[0] for pair_id in sample}) == 24


def test_blind_key_must_stay_outside_review_output(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="outside"):
        _require_key_outside_output(
            tmp_path / "run" / "blind-key.json",
            tmp_path / "run",
        )


def test_protocol_invalid_run_is_a_strict_failure_but_not_a_latency_sample() -> None:
    rows = []
    for arm in ("mcp", "web"):
        clean = arm == "web"
        rows.append(
            {
                "scenario_id": "case-1",
                "repeat": 1,
                "arm": arm,
                "generation_status": "ok",
                "protocol_status": "clean" if clean else "invalid",
                "end_to_end_seconds": 1.0,
                "eligible_for_quality": clean,
                "strict_success": clean,
                "judgment": {
                    "completed": True,
                    "judgment_status": "ok",
                    "evaluator_valid": True,
                    "valid": True,
                    "end_to_end_valid": True,
                    "score": 2,
                    "score_maximum": 2,
                },
            }
        )

    summary = _summarize(rows)

    diagnostics = summary["repeat_diagnostics"]
    assert diagnostics["arms"]["mcp"]["strict_success_rate"] == 0.0
    assert diagnostics["arms"]["mcp"]["conditional_quality"]["evaluated"] == 0
    assert diagnostics["paired_latency"]["samples"] == 0


def test_judge_error_makes_report_incomplete_instead_of_failing_the_answer() -> None:
    holdout = AnswerHoldout(
        "questions-v1",
        "oracle-v1",
        date(2026, 9, 3),
        (_case("case-1"),),
    )
    generations = []
    judgments = []
    for repeat in (1, 2):
        for arm in ("mcp", "web"):
            run_id = f"case-1.repeat-{repeat}.{arm}"
            generations.append(
                {
                    "run_id": run_id,
                    "scenario_id": "case-1",
                    "family_id": "family-case-1",
                    "coverage_stratum": "ontario_civil",
                    "challenge_kind": "true",
                    "repeat": repeat,
                    "arm": arm,
                    "generation_status": "ok",
                    "protocol_status": "clean",
                }
            )
            judgments.append(
                {
                    "run_id": run_id,
                    "completed": not (repeat == 1 and arm == "mcp"),
                    "judgment_status": (
                        "judge_error" if repeat == 1 and arm == "mcp" else "ok"
                    ),
                    "evaluator_valid": not (repeat == 1 and arm == "mcp"),
                    "end_to_end_valid": True,
                }
            )

    report = assemble_report(
        holdout=holdout,
        manifest={"protocol": {"repeats": 2}},
        runtime_releases={},
        generation_rows=generations,
        judgment_rows=judgments,
    )

    assert report["completed"] is False
    assert (
        report["primary_comparison"]["primary_question_result"]["repeat_outcomes"][
            "mcp"
        ]
        ["incomplete"]
        == 1
    )

    missing = assemble_report(
        holdout=holdout,
        manifest={"protocol": {"repeats": 2}},
        runtime_releases={},
        generation_rows=generations[:-1],
        judgment_rows=judgments,
    )
    assert missing["completed"] is False
    assert missing["run_integrity"]["failures"]


@pytest.mark.parametrize("repeats", (1, 2))
def test_incomplete_run_is_reported_without_human_review_artifacts(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    repeats: int,
) -> None:
    case = _case("case-1")
    holdout = AnswerHoldout(
        "questions-v1",
        "oracle-v1",
        date(2026, 9, 3),
        (case,),
    )
    protocol = _protocol(
        model="test-model",
        reasoning="low",
        judge_model="test-judge",
        judge_reasoning="low",
        timeout=1,
        judge_timeout=1,
        workers=1,
        repeats=repeats,
    )
    git = {"tracked_worktree_clean": True, "commit": "test"}
    source_preflight = {"verified": True}
    manifest = {
        "benchmark": (
            "ordinary-civil-answer-v1" if repeats == 1 else "private-preview-answer-v1"
        ),
        "protocol": protocol,
        "release_artifacts": {},
        "retrieval_source_sha256": "retrieval",
        "git": git,
        "source_preflight": source_preflight,
        "blinding": {},
    }
    profile = Path("profile.yaml")
    monkeypatch.setattr(
        "agent_checks.preliminary_answer._PROFILE_BY_STRATUM",
        {"ontario_civil": profile},
    )
    monkeypatch.setattr(
        "agent_checks.preliminary_answer._validate_blind_key",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        "agent_checks.preliminary_answer._build_release_artifacts",
        lambda _output, **_kwargs: {profile: SimpleNamespace(directory=tmp_path)},
    )
    monkeypatch.setattr(
        "agent_checks.preliminary_answer._runtime_release_identities",
        lambda _artifacts: {},
    )
    monkeypatch.setattr(
        "agent_checks.preliminary_answer.retrieval_source_digest",
        lambda: "retrieval",
    )
    monkeypatch.setattr(
        "agent_checks.preliminary_answer.tracked_repository_identity",
        lambda: git,
    )
    monkeypatch.setattr(
        "agent_checks.preliminary_answer.verify_live_holdout_sources",
        lambda _holdout, _releases: source_preflight,
    )

    generations = [
        {
            "run_id": f"case-1.repeat-{repeat}.{arm}",
            "scenario_id": "case-1",
            "family_id": "family-case-1",
            "coverage_stratum": "ontario_civil",
            "challenge_kind": "true",
            "repeat": repeat,
            "arm": arm,
            "generation_status": "agent_error",
            "protocol_status": "invalid",
        }
        for repeat in range(1, repeats + 1)
        for arm in ("mcp", "web")
    ]
    judgments = [
        {
            "run_id": row["run_id"],
            "completed": False,
            "judgment_status": "not_applicable",
        }
        for row in generations
    ]
    monkeypatch.setattr(
        "agent_checks.preliminary_answer._run_generations",
        lambda *_args, **_kwargs: generations,
    )
    monkeypatch.setattr(
        "agent_checks.preliminary_answer._run_judgments",
        lambda **_kwargs: judgments,
    )
    monkeypatch.setattr(
        "agent_checks.preliminary_answer.blind_review_artifacts",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("incomplete run must not build review artifacts")
        ),
    )
    output = tmp_path / "run"

    report = run_holdout(
        holdout=holdout,
        releases={"ontario_civil": None},  # type: ignore[dict-item]
        output=output,
        manifest=manifest,
        model="test-model",
        reasoning="low",
        judge_model="test-judge",
        judge_reasoning="low",
        timeout=1,
        judge_timeout=1,
        workers=1,
        repeats=repeats,
        blind_key={},
    )

    assert report["completed"] is False
    assert (output / "report.json").is_file()
    assert not (output / "human-review-packet.json").exists()


def test_small_calibration_bank_never_selects_two_repeats_of_one_question() -> None:
    holdout = _valid_holdout()
    sample = _calibration_sample(
        replace(holdout, cases=holdout.cases[:2]), repeats=2, secret=b"x" * 32
    )

    assert len(sample) == 2
    assert len({pair.rsplit(".repeat-", 1)[0] for pair in sample}) == 2


def test_ordinary_pilot_freezes_selection_without_weakening_registered_design(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    root = Path(__file__).parents[1]
    release = compile_profile(root / "data/profiles/ontario-civil-procedure-v1.yaml")
    monkeypatch.setattr(
        "agent_checks.preliminary_answer.tracked_repository_identity",
        lambda: {"tracked_worktree_clean": True, "commit": "test"},
    )
    monkeypatch.setattr(
        "agent_checks.preliminary_answer.verify_live_holdout_sources",
        lambda holdout, _releases: {
            "scenarios": [case.scenario_id for case in holdout.cases]
        },
    )
    selection = tmp_path / "selection.json"
    selection.write_text(json.dumps({"scenario_ids": ["ordinary-204", "ordinary-01"]}))
    arguments = {
        "releases": {"ontario_civil": release},
        "protocol": _protocol(
            model="test", reasoning="high", judge_model="test", judge_reasoning="high",
            timeout=1, judge_timeout=1, workers=1, repeats=1,
        ),
        "blind_secret": b"x" * 32,
    }
    questions = root / "agent_checks/ordinary_civil_questions.yaml"
    oracles = root / "agent_checks/ordinary_civil_oracles.yaml"
    holdout, manifest = prepare_manifest(
        questions, oracles, design="ordinary-civil", selection_path=selection,
        **arguments,  # type: ignore[arg-type]
    )

    assert [case.scenario_id for case in holdout.cases] == ["ordinary-204", "ordinary-01"]
    assert manifest["source_preflight"]["scenarios"] == ["ordinary-204", "ordinary-01"]
    assert manifest["benchmark"] == "ordinary-civil-answer-v6"
    assert manifest["blinding"]["sample_size"] == 2
    for case in holdout.cases:
        for arm in ("mcp", "web"):
            candidate_prompt = prompt(case, arm)  # type: ignore[arg-type]
            assert case.question in candidate_prompt
            assert all(value not in candidate_prompt for value in case.required_provision_ids)
    selection.write_text(json.dumps({"scenario_ids": ["ordinary-missing"]}))
    with pytest.raises(ValueError, match="unknown scenarios"):
        prepare_manifest(
            questions, oracles, design="ordinary-civil", selection_path=selection,
            **arguments,  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="48-case design"):
        prepare_manifest(questions, oracles, **arguments)  # type: ignore[arg-type]


@pytest.mark.parametrize("repeats", (1, 3))
def test_summary_handles_single_and_multiple_successful_repeats(repeats: int) -> None:
    rows = [
        {
            "scenario_id": "case-1", "repeat": repeat, "arm": arm,
            "generation_status": "ok", "protocol_status": "clean",
            "strict_success": arm == "mcp" or repeat < repeats,
            "eligible_for_quality": True,
            "judgment": {"completed": True, "judgment_status": "ok"},
        }
        for repeat in range(1, repeats + 1)
        for arm in ("mcp", "web")
    ]

    result = _summarize(rows, repeats=repeats)["primary_question_result"]

    assert result["paired_question_success"]["mcp_only"] == 1
    assert result["repeat_outcomes"]["mcp"]["all_valid"] == 1
    web_outcome = "none_valid" if repeats == 1 else "some_valid"
    assert result["repeat_outcomes"]["web"][web_outcome] == 1
