"""Compare model effort with persistent MCP and web through ChatGPT Codex."""

from __future__ import annotations

import argparse
import hmac
import json
import queue
import random
import secrets
import subprocess
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from statistics import median
from threading import Event
from typing import Any

from ontario_civil_procedure import build_profile

from .answer_evidence import AnswerEvidenceIndex
from .answer_holdout import AnswerHoldout, HoldoutCase, load_answer_holdout
from .answer_quality import judge_answer, judge_prompt
from .codex import AgentCheckError, HttpMcpServer, run_codex
from .evaluator_identity import retrieval_source_digest, tracked_repository_identity
from .persistent_mcp import PersistentMcpServer
from .preliminary_answer import (
    RESPONSE_SCHEMA,
    ROOT,
    Arm,
    _generation_report,
    _judge_payload,
    _object_sha256,
    _protocol,
    _write_new_json,
    load_releases,
    prepare_manifest,
    prompt,
)
from .preliminary_source_preflight import verify_live_holdout_sources

VERSION = "ordinary-civil-effort-screen-v3"
MODELS = ("gpt-5.6-luna",)
JUDGE_MODEL = "gpt-5.6-luna"
EFFORTS = ("low", "medium", "high")
SELECTION = ROOT / "agent_checks/ordinary_civil_effort_selection.json"
QUESTIONS = ROOT / "agent_checks/ordinary_civil_questions.yaml"
ORACLES = ROOT / "agent_checks/ordinary_civil_oracles.yaml"
SEED = 2026090504
TIMEOUT = 300
WORKERS = 2
PROMPT_STYLES = {
    "direct": "",
    "qualified": (
        "State material qualifications and identify missing facts that could "
        "change the answer."
    ),
}


def candidate_prompt(case: HoldoutCase, arm: Arm, instruction: str = "") -> str:
    base = prompt(case, arm)
    if not instruction:
        return base
    return base.replace("\nQUESTION: ", f"{instruction}\n\nQUESTION: ", 1)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text())


def write_new(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_new_json(path, value)


def object_hash(value: Any) -> str:
    return _object_sha256(value)


def schedule(
    scenario_ids: list[str],
    *,
    models: tuple[str, ...] = MODELS,
    efforts: tuple[str, ...] = EFFORTS,
    prompt_styles: tuple[str, ...] = ("direct",),
) -> list[dict[str, Any]]:
    """Alternate arm order within each configuration, then shuffle whole pairs."""
    tasks = []
    for model_index, model in enumerate(models):
        for effort_index, effort in enumerate(efforts):
            for style_index, style in enumerate(prompt_styles):
                for question_index, scenario_id in enumerate(scenario_ids):
                    arms = ["mcp", "web"]
                    if (model_index + effort_index + style_index + question_index) % 2:
                        arms.reverse()
                    tasks.append(
                        {
                            "pair_id": f"{scenario_id}.{model}.{effort}"
                            + (f".{style}" if style != "direct" else ""),
                            "scenario_id": scenario_id,
                            "model": model,
                            "reasoning": effort,
                            "prompt_style": style,
                            "arms": arms,
                        }
                    )
    random.Random(SEED).shuffle(tasks)
    return tasks


def prepare(
    output: Path,
    *,
    models: tuple[str, ...] = MODELS,
    efforts: tuple[str, ...] = EFFORTS,
    prompt_styles: tuple[str, ...] = ("direct",),
    selection: Path = SELECTION,
) -> None:
    """Freeze questions, sources, implementation, and all planned conditions."""
    if (output / "manifest.json").exists():
        raise ValueError("screen manifest already exists")
    if not models or len(set(models)) != len(models):
        raise ValueError("select distinct candidate models")
    if not efforts or len(set(efforts)) != len(efforts):
        raise ValueError("select distinct reasoning efforts")
    if not set(efforts) <= set(EFFORTS):
        raise ValueError("unsupported reasoning effort")
    if (
        not prompt_styles
        or len(set(prompt_styles)) != len(prompt_styles)
        or not set(prompt_styles) <= PROMPT_STYLES.keys()
    ):
        raise ValueError("select distinct supported prompt styles")
    login = subprocess.run(
        ["codex", "login", "status"], capture_output=True, text=True, check=True
    )
    if "ChatGPT" not in login.stdout + login.stderr:
        raise ValueError("this screen requires an existing ChatGPT login")
    releases = load_releases(("ontario_civil",))
    blind_secret = secrets.token_bytes(32)
    holdout, base = prepare_manifest(
        QUESTIONS,
        ORACLES,
        releases=releases,
        protocol=_protocol(
            model=models[0],
            reasoning=efforts[0],
            judge_model=JUDGE_MODEL,
            judge_reasoning="high",
            timeout=TIMEOUT,
            judge_timeout=TIMEOUT,
            workers=WORKERS,
            repeats=1,
        ),
        blind_secret=blind_secret,
        design="ordinary-civil",
        selection_path=selection,
    )
    output.mkdir(parents=True, exist_ok=True)
    artifacts = build_profile(
        ROOT / "data/profiles/ontario-civil-procedure-v1.yaml",
        output / "frozen-release",
    )
    expected = base["release_artifacts"]["ontario_civil"]
    if artifacts.release_digest != expected["release_digest"]:
        raise ValueError("built source release differs from reviewed source release")
    tasks = schedule(
        [case.scenario_id for case in holdout.cases],
        models=models,
        efforts=efforts,
        prompt_styles=prompt_styles,
    )
    cases = {case.scenario_id: case for case in holdout.cases}
    for task in tasks:
        task["prompt_sha256"] = {
            arm: sha256(
                candidate_prompt(
                    cases[task["scenario_id"]],
                    arm,
                    PROMPT_STYLES[task["prompt_style"]],
                ).encode()
            ).hexdigest()
            for arm in task["arms"]
        }
    manifest = {
        "benchmark": VERSION,
        "base_identity": base,
        "codex_version": subprocess.run(
            ["codex", "--version"], capture_output=True, text=True, check=True
        ).stdout.strip(),
        "protocol": {
            "models": models,
            "efforts": efforts,
            "prompt_styles": {style: PROMPT_STYLES[style] for style in prompt_styles},
            "repeats": 1,
            "workers": WORKERS,
            "timeout_seconds": TIMEOUT,
            "generation_attempts": 1,
            "judge_attempts": 2,
            "judge_model": JUDGE_MODEL,
            "judge_reasoning": "high",
            "login_method": "chatgpt",
            "api_keys_removed_from_children": True,
            "persistent_registry_per_worker": True,
            "fresh_model_context_per_answer": True,
            "seed": SEED,
            "generation_runs": len(tasks) * 2,
            "interpretation": "Development screening; no equivalence or population accuracy claim.",
            "selection_rule": "Consider grounded quality, material errors, latency and reported usage together; validate plausible settings on reserved questions with repeats.",
            "timing": "Full Codex process time includes model/client initialization. Persistent MCP startup is separate. Event timestamps measure local receipt; server request timings are separate. No inferred web backend timing.",
            "grading": "Same source evidence union per question across all conditions; candidate model, effort, arm and timing hidden from judge; citations may reveal retrieval channel.",
        },
        "schedule": tasks,
        "artifact_sha256": {
            path.name: sha256(path.read_bytes()).hexdigest()
            for path in artifacts.directory.iterdir()
            if path.is_file()
        },
        "runner_sha256": {
            name: sha256((ROOT / "agent_checks" / name).read_bytes()).hexdigest()
            for name in (
                "effort_screen.py",
                "persistent_mcp.py",
                "codex.py",
                "answer_quality.py",
            )
        },
    }
    write_new(
        output.parent / f".{output.name}.blind-key.json",
        {"secret_hex": blind_secret.hex()},
    )
    write_new(output / "manifest.json", manifest)
    print(f"Frozen {len(tasks) * 2} candidate answers", flush=True)


def load_frozen(output: Path) -> tuple[dict[str, Any], AnswerHoldout, Any]:
    manifest = read_json(output / "manifest.json")
    base = manifest["base_identity"]
    if tracked_repository_identity() != base["git"]:
        raise ValueError("tracked repository changed after freeze")
    if retrieval_source_digest() != base["retrieval_source_sha256"]:
        raise ValueError("retrieval changed after freeze")
    for name, expected in manifest["artifact_sha256"].items():
        if (
            sha256((output / "frozen-release" / name).read_bytes()).hexdigest()
            != expected
        ):
            raise ValueError(f"frozen release changed: {name}")
    releases = load_releases(("ontario_civil",))
    bank = load_answer_holdout(QUESTIONS, ORACLES, releases=releases)
    selected = set(base["selection"]["scenario_ids"])
    return (
        manifest,
        replace(bank, cases=tuple(c for c in bank.cases if c.scenario_id in selected)),
        releases,
    )


def generate(output: Path) -> None:
    manifest, holdout, releases = load_frozen(output)
    if (
        verify_live_holdout_sources(holdout, releases)
        != manifest["base_identity"]["source_preflight"]
    ):
        raise ValueError("official sources changed since freeze")
    cases = {case.scenario_id: case for case in holdout.cases}
    tasks: queue.Queue[dict[str, Any]] = queue.Queue()
    for task in manifest["schedule"]:
        pair_path = output / "pairs" / f"{task['pair_id']}.json"
        if pair_path.exists():
            validated_pair(read_json(pair_path), task, manifest)
        else:
            tasks.put(task)
    if tasks.empty():
        return
    session = secrets.token_hex(8)
    manifest_hash = object_hash(manifest)
    capacity_reached = Event()

    def worker(worker_id: int) -> None:
        with PersistentMcpServer(
            output / "frozen-release", output / "servers" / f"{session}-{worker_id}"
        ) as server:
            while not capacity_reached.is_set():
                try:
                    task = tasks.get_nowait()
                except queue.Empty:
                    break
                pair_id = task["pair_id"]
                pair_execution_id = secrets.token_hex(16)
                rows = []
                for arm in task["arms"]:
                    run_id = f"{pair_id}.{arm}"
                    case = cases[task["scenario_id"]]
                    temporary = output / "raw-runs" / run_id
                    workdir = temporary / "workdir"
                    if temporary.exists():
                        raise ValueError(
                            f"partial prior pair requires review, refusing overwrite: {run_id}"
                        )
                    workdir.mkdir(parents=True)
                    style = task.get("prompt_style", "direct")
                    instruction = manifest["protocol"].get(
                        "prompt_styles", {"direct": ""}
                    )[style]
                    request_prompt = candidate_prompt(case, arm, instruction)
                    prompt_hash = sha256(request_prompt.encode()).hexdigest()
                    if (
                        "prompt_sha256" in task
                        and task["prompt_sha256"][arm] != prompt_hash
                    ):
                        raise ValueError(
                            "candidate prompt differs from frozen condition"
                        )
                    started = time.monotonic()
                    try:
                        run = run_codex(
                            prompt=request_prompt,
                            response_schema=RESPONSE_SCHEMA,
                            model=task["model"],
                            reasoning=task["reasoning"],
                            workdir=workdir,
                            temporary=temporary,
                            timeout_seconds=TIMEOUT,
                            enable_web=arm == "web",
                            mcp_server=HttpMcpServer(
                                "ontario", server.url, (("X-Benchmark-Run", run_id),)
                            )
                            if arm == "mcp"
                            else None,
                            login_method="chatgpt",
                        )
                        row = _generation_report(
                            case, 1, arm, run, task["model"], task["reasoning"]
                        )
                        row.update(usage=run.usage, event_timing=run.event_timing)
                    except AgentCheckError as error:
                        row = {
                            "scenario_id": case.scenario_id,
                            "arm": arm,
                            "model": task["model"],
                            "reasoning": task["reasoning"],
                            "completed": False,
                            "generation_status": "agent_error",
                            "protocol_valid": False,
                            "protocol_status": "invalid",
                            "error": str(error),
                            "response": None,
                            "usage": None,
                        }
                        if any(
                            term in str(error).lower()
                            for term in (
                                "usage limit",
                                "rate limit",
                                "quota",
                                "not logged",
                                "authentication",
                            )
                        ):
                            capacity_reached.set()
                        usage_path = temporary / "usage.json"
                        if usage_path.exists():
                            row["usage"] = read_json(usage_path)
                    row.update(
                        run_id=run_id,
                        pair_id=pair_id,
                        pair_execution_id=pair_execution_id,
                        arm_order=task["arms"],
                        manifest_sha256=manifest_hash,
                        prompt_sha256=prompt_hash,
                        prompt_style=style,
                        end_to_end_seconds=round(time.monotonic() - started, 3),
                        attempts=1,
                        worker_id=worker_id,
                        server_pid=server.pid,
                        server_session=session,
                    )
                    write_new(output / "generations" / f"{run_id}.json", row)
                    rows.append(row)
                    print(
                        f"{run_id}: {row['generation_status']} {row['end_to_end_seconds']}s",
                        flush=True,
                    )
                write_new(
                    output / "pairs" / f"{pair_id}.json",
                    {"manifest_sha256": manifest_hash, "rows": rows},
                )
                tasks.task_done()

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = [pool.submit(worker, index) for index in range(WORKERS)]
        for future in futures:
            future.result()
    load_frozen(output)
    if capacity_reached.is_set():
        raise RuntimeError(
            "Codex capacity/authentication stopped the screen; completed pairs are preserved"
        )
    print("Generation phase finished", flush=True)


def generation_rows(output: Path, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for task in manifest["schedule"]:
        pair = read_json(output / "pairs" / f"{task['pair_id']}.json")
        rows.extend(validated_pair(pair, task, manifest))
    return rows


def validated_pair(
    pair: dict[str, Any], task: dict[str, Any], manifest: dict[str, Any]
) -> list[dict[str, Any]]:
    identity = object_hash(manifest)
    rows = pair.get("rows")
    if (
        pair.get("manifest_sha256") != identity
        or not isinstance(rows, list)
        or len(rows) != 2
    ):
        raise ValueError("pair identity differs from screen manifest")
    for arm, row in zip(task["arms"], rows, strict=True):
        expected = {
            "run_id": f"{task['pair_id']}.{arm}",
            "pair_id": task["pair_id"],
            "scenario_id": task["scenario_id"],
            "model": task["model"],
            "reasoning": task["reasoning"],
            "arm": arm,
            "arm_order": task["arms"],
            "manifest_sha256": identity,
        }
        if "prompt_style" in task:
            expected["prompt_style"] = task["prompt_style"]
        if "prompt_sha256" in task:
            expected["prompt_sha256"] = task["prompt_sha256"][arm]
        if not isinstance(row, dict) or any(
            row.get(key) != value for key, value in expected.items()
        ):
            raise ValueError("candidate identity differs from scheduled condition")
        if row.get("completed") and row.get("response_sha256") != object_hash(
            row.get("response")
        ):
            raise ValueError("candidate response changed after generation")
    if not rows[0].get("pair_execution_id") or rows[0]["pair_execution_id"] != rows[
        1
    ].get("pair_execution_id"):
        raise ValueError("candidate pair execution identity differs")
    return rows


def grade(output: Path) -> None:
    manifest, holdout, releases = load_frozen(output)
    rows = generation_rows(output, manifest)
    secret = bytes.fromhex(
        read_json(output.parent / f".{output.name}.blind-key.json")["secret_hex"]
    )
    if (
        sha256(secret).hexdigest()
        != manifest["base_identity"]["blinding"]["nonce_sha256"]
    ):
        raise ValueError("review masking key differs from freeze")
    cases = {case.scenario_id: case for case in holdout.cases}
    release = releases["ontario_civil"]
    index = AnswerEvidenceIndex(release)
    evidence = {
        case.scenario_id: index.resolve(
            case.required_provision_ids,
            (
                row["response"]
                for row in rows
                if row["scenario_id"] == case.scenario_id
                and isinstance(row.get("response"), dict)
            ),
        )
        for case in holdout.cases
    }
    preflight = verify_live_holdout_sources(
        holdout,
        releases,
        {
            "ontario_civil": {
                value for item in evidence.values() for value in item["provision_ids"]
            },
        },
    )
    evidence_receipt = {"by_question": evidence, "source_preflight": preflight}
    evidence_path = output / "judge-evidence.json"
    if evidence_path.exists():
        if read_json(evidence_path) != evidence_receipt:
            raise ValueError("judge evidence changed")
    else:
        write_new(evidence_path, evidence_receipt)
    random.Random(SEED + 1).shuffle(rows)

    def evaluate(row: dict[str, Any]) -> None:
        run_id = row["run_id"]
        path = output / "judgments" / f"{run_id}.json"
        binding = {
            "run_id": run_id,
            "manifest_sha256": object_hash(manifest),
            "candidate_response_sha256": row.get("response_sha256"),
            "source_evidence_sha256": object_hash(evidence[row["scenario_id"]]),
        }
        if path.exists():
            if any(read_json(path).get(key) != value for key, value in binding.items()):
                raise ValueError(
                    "existing judgment belongs to a different candidate or evidence"
                )
            return
        case = cases[row["scenario_id"]]
        if not row["completed"]:
            write_new(
                path,
                {
                    **binding,
                    "completed": False,
                    "error": "no candidate response",
                },
            )
            return
        candidate = _judge_payload(case, row["response"])
        source_ids = tuple(evidence[case.scenario_id]["provision_ids"])
        review_id = hmac.new(secret, run_id.encode(), sha256).hexdigest()[:16]
        review_prompt = judge_prompt(
            case,
            case,
            candidate,
            release=release,
            validity_requirements=case.validity_requirements,
            source_provision_ids=source_ids,
        )
        packet_path = output / "masked-review" / f"{review_id}.json"
        if not packet_path.exists():
            write_new(
                packet_path,
                {
                    "review_id": review_id,
                    "scenario_id": case.scenario_id,
                    "prompt": review_prompt,
                },
            )
        judgment: dict[str, Any] = {}
        for attempt in range(1, 3):
            temporary = output / "raw-judges" / review_id / f"attempt-{attempt}"
            attempt_path = output / "judgment-attempts" / f"{review_id}-{attempt}.json"
            if attempt_path.exists():
                judgment = read_json(attempt_path)
                if any(judgment.get(key) != value for key, value in binding.items()):
                    raise ValueError(
                        "existing judge attempt belongs to a different candidate or evidence"
                    )
            else:
                if temporary.exists():
                    raise ValueError(
                        "partial judge attempt requires review; refusing another model call"
                    )
                workdir = temporary / "workdir"
                workdir.mkdir(parents=True)
                judgment = {
                    **judge_answer(
                        question=case,
                        rubric=case,
                        candidate_response=candidate,
                        model=JUDGE_MODEL,
                        reasoning="high",
                        timeout=TIMEOUT,
                        workdir=workdir,
                        temporary=temporary,
                        release=release,
                        validity_requirements=case.validity_requirements,
                        source_provision_ids=source_ids,
                        login_method="chatgpt",
                    ),
                    **binding,
                }
                write_new(attempt_path, judgment)
            if judgment.get("evaluation_completed") and judgment.get("valid"):
                break
        write_new(
            path,
            {
                **binding,
                "review_id": review_id,
                "attempts": attempt,
                **judgment,
            },
        )
        print(f"Judged {review_id}: valid={judgment.get('valid')}", flush=True)

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        list(pool.map(evaluate, rows))
    load_frozen(output)


def summarize(output: Path) -> None:
    manifest = read_json(output / "manifest.json")
    rows = generation_rows(output, manifest)
    _, holdout, _ = load_frozen(output)
    maximum_by_question = {
        case.scenario_id: len(case.answer_points) * 2 for case in holdout.cases
    }
    summaries = []
    for model in manifest["protocol"]["models"]:
        for effort in manifest["protocol"]["efforts"]:
            for style in manifest["protocol"].get("prompt_styles", {"direct": ""}):
                selected = [
                    r
                    for r in rows
                    if r["model"] == model
                    and r["reasoning"] == effort
                    and r.get("prompt_style", "direct") == style
                ]
                arms = {}
                for arm in ("mcp", "web"):
                    group = [r for r in selected if r["arm"] == arm]
                    judgments = [
                        read_json(output / "judgments" / f"{r['run_id']}.json")
                        for r in group
                    ]
                    usage = {}
                    for field in (
                        "input_tokens",
                        "cached_input_tokens",
                        "output_tokens",
                        "reasoning_output_tokens",
                    ):
                        values = [(r.get("usage") or {}).get(field) for r in group]
                        known = [v for v in values if isinstance(v, int)]
                        usage[field] = {
                            "available": len(known),
                            "median": median(known) if known else None,
                            "sum": sum(known) if known else None,
                        }
                    arms[arm] = {
                        "scheduled": len(group),
                        "completed": sum(r["completed"] for r in group),
                        "protocol_clean": sum(r["protocol_valid"] for r in group),
                        "valid_judgments": sum(bool(j.get("valid")) for j in judgments),
                        "points": sum(j.get("score", 0) for j in judgments),
                        "maximum": sum(
                            maximum_by_question[r["scenario_id"]] for r in group
                        ),
                        "strict_successes": sum(
                            bool(
                                r["protocol_valid"]
                                and j.get("valid")
                                and j.get("end_to_end_valid")
                            )
                            for r, j in zip(group, judgments, strict=True)
                        ),
                        "median_seconds_all_attempts": median(
                            r["end_to_end_seconds"] for r in group
                        ),
                        "usage": usage,
                    }
                pairs: dict[str, dict[str, Any]] = defaultdict(dict)
                for row in selected:
                    pairs[row["scenario_id"]][row["arm"]] = row
                completed = [
                    pair
                    for pair in pairs.values()
                    if all(pair[arm]["completed"] for arm in ("mcp", "web"))
                ]
                deltas = [
                    pair["mcp"]["end_to_end_seconds"]
                    - pair["web"]["end_to_end_seconds"]
                    for pair in completed
                ]
                summaries.append(
                    {
                        "model": model,
                        "reasoning": effort,
                        "prompt_style": style,
                        "arms": arms,
                        "completed_pairs": len(completed),
                        "mcp_faster_pairs": sum(d < 0 for d in deltas),
                        "median_paired_seconds_mcp_minus_web": median(deltas)
                        if deltas
                        else None,
                    }
                )
    write_new(
        output / "screen-report.json",
        {
            "manifest_sha256": object_hash(manifest),
            "review_status": "automatic grading; independent review pending",
            "configurations": summaries,
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "generate", "grade", "summarize"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--model", action="append", help="candidate model; prepare only"
    )
    parser.add_argument(
        "--effort",
        action="append",
        choices=EFFORTS,
        help="candidate effort; prepare only",
    )
    parser.add_argument(
        "--prompt-style",
        action="append",
        choices=tuple(PROMPT_STYLES),
        help="shared client instruction condition; prepare only",
    )
    parser.add_argument(
        "--selection", type=Path, help="question selection; prepare only"
    )
    args = parser.parse_args()
    if args.stage == "prepare":
        prepare(
            args.output.resolve(),
            models=tuple(args.model) if args.model else MODELS,
            efforts=tuple(args.effort) if args.effort else EFFORTS,
            prompt_styles=tuple(args.prompt_style)
            if args.prompt_style
            else ("direct",),
            selection=args.selection.resolve() if args.selection else SELECTION,
        )
    else:
        if args.model or args.effort or args.prompt_style or args.selection:
            parser.error("candidate conditions and selection are frozen by prepare")
        {"generate": generate, "grade": grade, "summarize": summarize}[args.stage](
            args.output.resolve()
        )


if __name__ == "__main__":
    main()
