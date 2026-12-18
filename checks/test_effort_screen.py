from __future__ import annotations

import json
from datetime import date
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from agent_checks import effort_screen as screen
from agent_checks.answer_holdout import AnswerHoldout, HoldoutCase
from agent_checks.codex import AgentRun, HttpMcpServer


def case(scenario_id: str) -> HoldoutCase:
    return HoldoutCase(
        scenario_id=scenario_id,
        family_id=scenario_id,
        coverage_stratum="ontario_civil",
        compiled_release_id="release.synthetic",
        challenge_kind="true",
        audience="public",
        intended_jurisdiction="Synthetic",
        question=f"Synthetic question {scenario_id}?",
        answer_points=(),
        critical_errors=(),
    )


@pytest.mark.parametrize("style", ("direct", "qualified"))
def test_generation_reuses_server_but_isolates_answers_and_preserves_usage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    style: str,
) -> None:
    cases = (case("synthetic-a"), case("synthetic-b"))
    holdout = AnswerHoldout("synthetic", "synthetic", date(2026, 9, 5), cases)
    tasks = [
        {
            "pair_id": item.scenario_id,
            "scenario_id": item.scenario_id,
            "model": "synthetic-model",
            "reasoning": "low",
            "prompt_style": style,
            "prompt_sha256": {
                arm: sha256(
                    screen.candidate_prompt(
                        item, arm, screen.PROMPT_STYLES[style]
                    ).encode()
                ).hexdigest()
                for arm in ("mcp", "web")
            },
            "arms": ["mcp", "web"],
        }
        for item in cases
    ]
    manifest = {
        "schedule": tasks,
        "base_identity": {"source_preflight": {}},
        "protocol": {
            "models": ["synthetic-model"],
            "efforts": ["low"],
            "prompt_styles": {style: screen.PROMPT_STYLES[style]},
        },
    }
    screen.write_new(tmp_path / "manifest.json", manifest)
    monkeypatch.setattr(screen, "load_frozen", lambda _: (manifest, holdout, {}))
    monkeypatch.setattr(screen, "verify_live_holdout_sources", lambda *_: {})
    monkeypatch.setattr(screen, "WORKERS", 1)
    lifecycle = []

    class Server:
        url = "http://127.0.0.1:12345/mcp"
        pid = 123

        def __init__(self, *_: object):
            pass

        def __enter__(self) -> Server:
            lifecycle.append("start")
            return self

        def __exit__(self, *_: object) -> None:
            lifecycle.append("stop")

    calls = []

    def run(**kwargs: Any) -> AgentRun:
        calls.append(kwargs)
        mcp = kwargs["mcp_server"]
        assert mcp is None or isinstance(mcp, HttpMcpServer)
        return AgentRun(
            response={"answer": "Synthetic answer.", "sources": []},
            elapsed_seconds=1,
            tool_calls=("ontario.confirm_rule",) if mcp else ("web_search",),
            usage={
                "input_tokens": 100,
                "cached_input_tokens": 50,
                "output_tokens": 10,
                "reasoning_output_tokens": None,
            },
            event_timing=({"event_index": 0, "elapsed_seconds": 0.2},),
        )

    monkeypatch.setattr(screen, "PersistentMcpServer", Server)
    monkeypatch.setattr(screen, "run_codex", run)
    screen.generate(tmp_path)

    assert lifecycle == ["start", "stop"]
    assert len({call["workdir"] for call in calls}) == 4
    assert all(call["login_method"] == "chatgpt" for call in calls)
    assert all(call["timeout_seconds"] == screen.TIMEOUT for call in calls)
    for item, mcp_call, web_call in zip(cases, calls[::2], calls[1::2], strict=True):
        for arm, call in (("mcp", mcp_call), ("web", web_call)):
            expected = screen.prompt(item, arm)
            if style == "qualified":
                expected = expected.replace(
                    "\nQUESTION: ",
                    screen.PROMPT_STYLES[style] + "\n\nQUESTION: ",
                    1,
                )
            assert call["prompt"] == expected
            assert call["prompt"].endswith(f"QUESTION: {item.question}\n")
    rows = screen.generation_rows(tmp_path, manifest)
    assert len(rows) == 4
    assert {row["server_pid"] for row in rows} == {123}
    assert all(row["protocol_valid"] for row in rows)
    assert all(row["usage"]["input_tokens"] == 100 for row in rows)
    assert all(row["usage"]["reasoning_output_tokens"] is None for row in rows)
    assert all(row["event_timing"][0]["elapsed_seconds"] == 0.2 for row in rows)
    screen.generate(tmp_path)
    assert len(calls) == 4  # Completed pairs do not consume another model run.
    for row in rows:
        screen.write_new(
            tmp_path / "judgments" / f"{row['run_id']}.json",
            {"valid": True, "end_to_end_valid": True, "score": 0},
        )
    screen.summarize(tmp_path)
    report = screen.read_json(tmp_path / "screen-report.json")
    [configuration] = report["configurations"]
    assert (configuration["model"], configuration["reasoning"]) == (
        "synthetic-model",
        "low",
    )
    assert configuration["completed_pairs"] == 2
    assert configuration["prompt_style"] == style
    assert configuration["arms"]["mcp"]["completed"] == 2
    assert configuration["arms"]["web"]["usage"]["input_tokens"]["sum"] == 200
    path = tmp_path / "pairs" / "synthetic-a.json"
    original = screen.read_json(path)
    changed = screen.read_json(path)
    changed["rows"][0]["prompt_sha256"] = "different instruction"
    path.write_text(json.dumps(changed))
    with pytest.raises(ValueError, match="identity differs"):
        screen.generate(tmp_path)
    assert len(calls) == 4
    path.write_text(json.dumps(original))
    changed = screen.read_json(path)
    changed["rows"][0]["response"]["answer"] = "Changed after generation."
    path.write_text(json.dumps(changed))
    with pytest.raises(ValueError, match="response changed"):
        screen.generate(tmp_path)
    assert len(calls) == 4


def test_grading_shares_evidence_across_settings_without_identifying_candidates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    item = case("synthetic-a")
    holdout = AnswerHoldout("synthetic", "synthetic", date(2026, 9, 5), (item,))
    rows = [
        {
            "run_id": f"synthetic-a.{model}.{arm}",
            "scenario_id": item.scenario_id,
            "model": model,
            "reasoning": "high",
            "arm": arm,
            "completed": True,
            "response": {
                "answer": f"Synthetic answer {n}",
                "sources": [
                    {
                        "title": "Synthetic",
                        "pinpoint": f"Rule {n}",
                        "url": "https://example.test",
                    },
                ],
            },
        }
        for n, (model, arm) in enumerate(
            (("small", "mcp"), ("small", "web"), ("large", "mcp"), ("large", "web")),
            1,
        )
    ]
    secret = b"synthetic-test-secret"
    screen.write_new(
        tmp_path.parent / f".{tmp_path.name}.blind-key.json",
        {"secret_hex": secret.hex()},
    )
    manifest = {
        "base_identity": {"blinding": {"nonce_sha256": sha256(secret).hexdigest()}}
    }
    for row in rows:
        row["response_sha256"] = screen.object_hash(row["response"])
    monkeypatch.setattr(
        screen,
        "load_frozen",
        lambda _: (manifest, holdout, {"ontario_civil": object()}),
    )
    monkeypatch.setattr(screen, "generation_rows", lambda *_: rows)
    monkeypatch.setattr(screen, "verify_live_holdout_sources", lambda *_: {})

    def resolve(_required: object, responses: Any) -> dict[str, Any]:
        return {
            "provision_ids": sorted(
                response["sources"][0]["pinpoint"] for response in responses
            )
        }

    monkeypatch.setattr(
        screen, "AnswerEvidenceIndex", lambda _: SimpleNamespace(resolve=resolve)
    )
    monkeypatch.setattr(
        screen,
        "judge_prompt",
        lambda *_args, **kw: json.dumps(kw["source_provision_ids"]),
    )
    observed = []

    def judge(**kwargs: Any) -> dict[str, Any]:
        observed.append(kwargs)
        return {"evaluation_completed": True, "valid": True}

    monkeypatch.setattr(screen, "judge_answer", judge)
    screen.grade(tmp_path)

    assert len(observed) == 4
    assert all(
        value["source_provision_ids"] == ("Rule 1", "Rule 2", "Rule 3", "Rule 4")
        for value in observed
    )
    assert all(value["login_method"] == "chatgpt" for value in observed)
    for value in observed:
        candidate = value["candidate_response"]
        assert set(candidate) == {"results", "official_urls"}
        assert set(candidate["results"][0]) == {
            "scenario_id",
            "answer",
            "source_references",
        }
    # A crash after the attempt receipt is written does not make a second call.
    next((tmp_path / "judgments").iterdir()).unlink()
    screen.grade(tmp_path)
    assert len(observed) == 4
    rows[0]["response"]["answer"] = "Changed after grading."
    rows[0]["response_sha256"] = screen.object_hash(rows[0]["response"])
    with pytest.raises(ValueError, match="different candidate"):
        screen.grade(tmp_path)
    assert len(observed) == 4


@pytest.mark.parametrize(
    ("models", "efforts", "styles"),
    [
        (screen.MODELS, screen.EFFORTS, ("direct",)),
        (("gpt-5.6-sol",), ("high",), ("direct", "qualified")),
    ],
)
def test_schedule_balances_order_and_does_not_omit_model_effort_combinations(
    models: tuple[str, ...], efforts: tuple[str, ...], styles: tuple[str, ...]
) -> None:
    tasks = screen.schedule(
        [f"synthetic-{n}" for n in range(12)],
        models=models,
        efforts=efforts,
        prompt_styles=styles,
    )
    assert len(tasks) == 12 * len(models) * len(efforts) * len(styles)
    assert len({task["pair_id"] for task in tasks}) == len(tasks)
    for model in models:
        for effort in efforts:
            for style in styles:
                selected = [
                    t
                    for t in tasks
                    if t["model"] == model
                    and t["reasoning"] == effort
                    and t["prompt_style"] == style
                ]
                assert {t["scenario_id"] for t in selected} == {
                    f"synthetic-{n}" for n in range(12)
                }
                assert sum(t["arms"][0] == "mcp" for t in selected) == 6
