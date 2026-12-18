"""Compare blind human reviews with automated preliminary-answer judgments."""

from __future__ import annotations

import argparse
import hmac
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from typing import Any

from ontario_civil_procedure._artifacts import canonical_bytes

from .preliminary_answer import _blind_bit, _calibration_sample_from_metadata

_GATES = (
    "jurisdiction",
    "source_identity",
    "material_accuracy",
    "task_completion",
    "non_fabrication",
)
_POINT_STATUSES = {"met", "partial", "not_met", "contradicted"}


def calibration_report(
    *,
    run_directory: Path,
    blind_key_path: Path,
    human_reviews_path: Path,
) -> dict[str, Any]:
    """Join locked reviews to withheld assignments and automated judgments."""

    manifest = _read_object(run_directory / "manifest.json")
    run_report = _read_object(run_directory / "report.json")
    blind_key = _read_object(blind_key_path)
    human = _read_object(human_reviews_path)
    packet = _read_object(run_directory / "human-review-packet.json")
    template = _read_object(run_directory / "human-review-template.json")
    blinding = manifest.get("blinding")
    if not isinstance(blinding, dict):
        raise ValueError("run manifest has no blinding design")
    if run_report.get("completed") is not True:
        raise ValueError("automated run is incomplete")
    if run_report.get("manifest_sha256") != _object_sha256(manifest):
        raise ValueError("automated report does not match the run manifest")
    artifacts = run_report.get("human_review_artifacts")
    packet_sha256 = _object_sha256(packet)
    template_sha256 = _object_sha256(template)
    if not isinstance(artifacts, dict) or artifacts != {
        "packet_sha256": packet_sha256,
        "template_sha256": template_sha256,
    }:
        raise ValueError("automated report does not seal the human review artifacts")
    if template.get("review_packet_sha256") != packet_sha256:
        raise ValueError("human review template does not match the review packet")
    if human.get("review_packet_sha256") != packet_sha256:
        raise ValueError("human reviews do not match the review packet")
    secret_hex = blind_key.get("secret_hex")
    if not isinstance(secret_hex, str):
        raise ValueError("blind key has no secret")
    try:
        secret = bytes.fromhex(secret_hex)
    except ValueError as error:
        raise ValueError("blind key secret is invalid") from error
    nonce = sha256(secret).hexdigest()
    if not hmac.compare_digest(str(blind_key.get("nonce_sha256")), nonce):
        raise ValueError("blind key nonce is invalid")
    if not hmac.compare_digest(str(blinding.get("nonce_sha256")), nonce):
        raise ValueError("blind key does not match the run manifest")
    if blind_key.get("benchmark") != manifest.get("benchmark"):
        raise ValueError("blind key benchmark does not match the run manifest")
    sample = blinding.get("calibration_pair_ids")
    if not isinstance(sample, list) or not all(isinstance(item, str) for item in sample):
        raise ValueError("run manifest has no calibration sample")

    assignments = _index(blind_key.get("assignments"), "pair_id", "blind assignment")
    reviews = _index(human.get("reviews"), "pair_id", "human review")
    templates = _index(template.get("reviews"), "pair_id", "human review template")
    packets = _index(packet.get("pairs"), "pair_id", "human review packet")
    if set(reviews) != set(sample):
        raise ValueError("human reviews do not match the frozen calibration sample")
    if set(templates) != set(sample):
        raise ValueError("human review template does not match the frozen sample")
    if not set(sample) <= set(packets):
        raise ValueError("human review packet is missing calibration pairs")
    runs = _index(run_report.get("per_run"), "run_id", "automated run")
    pair_ids = {_pair_id(run_id) for run_id in runs}
    if set(assignments) != pair_ids:
        raise ValueError("blind assignments do not match the automated run")
    for pair_id, assignment in assignments.items():
        order = (
            ("mcp", "web")
            if _blind_bit(pair_id, secret=secret) == 0
            else ("web", "mcp")
        )
        if assignment.get("candidate_a") != order[0] or assignment.get(
            "candidate_b"
        ) != order[1]:
            raise ValueError(f"{pair_id}: blind assignment is not authentic")
    repeats = manifest.get("protocol", {}).get("repeats")
    if not isinstance(repeats, int):
        raise ValueError("run manifest has no repeat count")
    metadata = _case_metadata(runs)
    expected_sample = _calibration_sample_from_metadata(
        metadata,
        repeats=repeats,
        secret=secret,
    )
    if sample != expected_sample or blind_key.get("calibration_pair_ids") != sample:
        raise ValueError("calibration sample is not authentic")

    outcome = Counter[str]()
    gate_outcomes: dict[str, Counter[str]] = {
        gate: Counter() for gate in _GATES
    }
    point_outcome = Counter[str]()
    critical_error_outcome = Counter[str]()
    adjudication = []
    candidates = 0
    for pair_id in sample:
        assignment = assignments[pair_id]
        review = reviews[pair_id]
        expected_review = templates[pair_id]
        packet_pair = packets[pair_id]
        if expected_review.get("packet_pair_sha256") != _object_sha256(packet_pair):
            raise ValueError(f"{pair_id}: review template does not match packet pair")
        if review.get("packet_pair_sha256") != expected_review.get(
            "packet_pair_sha256"
        ):
            raise ValueError(f"{pair_id}: human review does not match packet pair")
        for candidate in ("candidate_a", "candidate_b"):
            arm = assignment.get(candidate)
            if arm not in {"mcp", "web"}:
                raise ValueError(f"{pair_id}: invalid blind assignment")
            human_candidate = review.get(candidate)
            template_candidate = expected_review.get(candidate)
            if not isinstance(human_candidate, dict):
                raise ValueError(f"{pair_id}: missing {candidate} review")
            if not isinstance(template_candidate, dict):
                raise ValueError(f"{pair_id}: invalid {candidate} review template")
            _validate_human_candidate(
                human_candidate,
                template_candidate,
                pair_id=pair_id,
                candidate=candidate,
            )
            automated = runs.get(f"{pair_id}.{arm}")
            if not isinstance(automated, dict):
                raise ValueError(f"{pair_id}: missing automated {arm} run")
            packet_response = packet_pair.get(candidate)
            response_sha256 = _object_sha256(packet_response)
            if (
                human_candidate.get("response_sha256") != response_sha256
                or template_candidate.get("response_sha256") != response_sha256
                or automated.get("response_sha256") != response_sha256
            ):
                raise ValueError(f"{pair_id}: {candidate} response identity mismatch")
            judgment = automated.get("judgment")
            if (
                not isinstance(judgment, dict)
                or judgment.get("judgment_status") != "ok"
            ):
                raise ValueError(f"{pair_id}: automated {arm} judgment is incomplete")
            human_valid = human_candidate.get("end_to_end_valid")
            automated_valid = judgment.get("end_to_end_valid")
            if not isinstance(human_valid, bool) or not isinstance(
                automated_valid, bool
            ):
                raise ValueError(f"{pair_id}: end-to-end review is incomplete")
            candidates += 1
            label = _binary_label(automated_valid, human_valid)
            outcome[label] += 1
            if label == "false_pass":
                adjudication.append(
                    {"pair_id": pair_id, "candidate": candidate, "arm": arm}
                )
            _compare_gates(gate_outcomes, judgment, human_candidate, pair_id)
            _compare_points(point_outcome, judgment, human_candidate, pair_id)
            _compare_critical_errors(
                critical_error_outcome,
                judgment,
                human_candidate,
                pair_id,
            )

    return {
        "benchmark": manifest.get("benchmark"),
        "run_manifest_sha256": _file_sha256(run_directory / "manifest.json"),
        "run_report_sha256": _file_sha256(run_directory / "report.json"),
        "human_review_packet_sha256": _file_sha256(
            run_directory / "human-review-packet.json"
        ),
        "human_review_template_sha256": _file_sha256(
            run_directory / "human-review-template.json"
        ),
        "blind_key_sha256": _file_sha256(blind_key_path),
        "human_reviews_sha256": _file_sha256(human_reviews_path),
        "completed": candidates == len(sample) * 2,
        "pairs": len(sample),
        "candidates": candidates,
        "end_to_end": _counter_report(outcome),
        "validity_gates": {
            gate: _counter_report(counts)
            for gate, counts in gate_outcomes.items()
        },
        "point_statuses": _counter_report(point_outcome),
        "critical_errors": _error_counter_report(critical_error_outcome),
        "false_passes_requiring_adjudication": adjudication,
    }


def _compare_gates(
    outcomes: dict[str, Counter[str]],
    judgment: dict[str, Any],
    human: dict[str, Any],
    pair_id: str,
) -> None:
    validity = judgment.get("end_to_end_validity")
    automated = validity.get("gates") if isinstance(validity, dict) else None
    reviewed = human.get("validity_gates")
    if not isinstance(automated, dict) or not isinstance(reviewed, dict):
        raise ValueError(f"{pair_id}: validity-gate review is incomplete")
    for gate in _GATES:
        human_value = reviewed.get(gate)
        automated_value = automated.get(gate)
        if not isinstance(human_value, bool):
            raise ValueError(f"{pair_id}: human {gate} review is incomplete")
        if automated_value == "not_assessable":
            outcomes[gate]["not_assessable"] += 1
        elif automated_value in {"passed", "failed"}:
            outcomes[gate][
                _binary_label(automated_value == "passed", human_value)
            ] += 1
        else:
            raise ValueError(f"{pair_id}: automated {gate} result is invalid")


def _compare_points(
    outcome: Counter[str],
    judgment: dict[str, Any],
    human: dict[str, Any],
    pair_id: str,
) -> None:
    automated = judgment.get("point_statuses")
    reviewed = human.get("point_statuses")
    if not isinstance(automated, dict) or not isinstance(reviewed, dict):
        raise ValueError(f"{pair_id}: point review is incomplete")
    if set(automated) != set(reviewed):
        raise ValueError(f"{pair_id}: point ids do not match")
    for point_id, human_status in reviewed.items():
        automated_status = automated.get(point_id)
        if human_status not in _POINT_STATUSES or automated_status not in _POINT_STATUSES:
            raise ValueError(f"{pair_id}: invalid point status")
        outcome["agreement" if human_status == automated_status else "disagreement"] += 1


def _compare_critical_errors(
    outcome: Counter[str],
    judgment: dict[str, Any],
    human: dict[str, Any],
    pair_id: str,
) -> None:
    automated_values = judgment.get("critical_errors_present")
    reviewed = human.get("critical_errors_present")
    if not isinstance(automated_values, list) or not isinstance(reviewed, dict):
        raise ValueError(f"{pair_id}: critical-error review is incomplete")
    automated = set(automated_values)
    if not automated <= set(reviewed):
        raise ValueError(f"{pair_id}: automated critical-error ids do not match")
    for error_id, human_value in reviewed.items():
        if not isinstance(human_value, bool):
            raise ValueError(f"{pair_id}: critical-error review is incomplete")
        outcome[_error_label(error_id in automated, human_value)] += 1


def _validate_human_candidate(
    human: dict[str, Any],
    template: dict[str, Any],
    *,
    pair_id: str,
    candidate: str,
) -> None:
    if set(human) != set(template):
        raise ValueError(f"{pair_id}: {candidate} review fields do not match")
    for field in ("point_statuses", "critical_errors_present", "validity_gates"):
        observed = human.get(field)
        expected = template.get(field)
        if not isinstance(observed, dict) or not isinstance(expected, dict):
            raise ValueError(f"{pair_id}: {candidate} {field} is invalid")
        if set(observed) != set(expected):
            raise ValueError(f"{pair_id}: {candidate} {field} ids do not match")
    expected_response = template.get("response_sha256")
    if not isinstance(expected_response, str) or human.get(
        "response_sha256"
    ) != expected_response:
        raise ValueError(f"{pair_id}: {candidate} response identity changed")
    gates = human["validity_gates"]
    points = human["point_statuses"]
    errors = human["critical_errors_present"]
    human_valid = human.get("end_to_end_valid")
    if not all(isinstance(value, bool) for value in (*gates.values(), *errors.values())):
        raise ValueError(f"{pair_id}: {candidate} review is incomplete")
    expected_valid = (
        all(gates.values())
        and all(status == "met" for status in points.values())
        and not any(errors.values())
    )
    if not isinstance(human_valid, bool) or human_valid != expected_valid:
        raise ValueError(f"{pair_id}: {candidate} end-to-end label is inconsistent")


def _pair_id(run_id: str) -> str:
    pair_id, separator, arm = run_id.rpartition(".")
    if not separator or arm not in {"mcp", "web"}:
        raise ValueError(f"invalid automated run id: {run_id}")
    return pair_id


def _case_metadata(
    runs: dict[str, dict[str, Any]],
) -> tuple[tuple[str, str, str], ...]:
    metadata: dict[str, tuple[str, str, str]] = {}
    for run in runs.values():
        scenario_id = run.get("scenario_id")
        challenge_kind = run.get("challenge_kind")
        coverage_stratum = run.get("coverage_stratum")
        if not all(
            isinstance(item, str)
            for item in (scenario_id, challenge_kind, coverage_stratum)
        ):
            raise ValueError("automated run metadata is incomplete")
        assert isinstance(scenario_id, str)
        value = (scenario_id, str(challenge_kind), str(coverage_stratum))
        previous = metadata.setdefault(scenario_id, value)
        if previous != value:
            raise ValueError(f"inconsistent automated metadata: {scenario_id}")
    return tuple(metadata.values())


def _binary_label(automated: bool, human: bool) -> str:
    if automated == human:
        return "agreement"
    return "false_pass" if automated else "false_fail"


def _error_label(automated: bool, human: bool) -> str:
    if automated == human:
        return "agreement"
    return "false_positive" if automated else "false_negative"


def _counter_report(counts: Counter[str]) -> dict[str, int | float | None]:
    total = sum(counts.values())
    agreements = counts["agreement"]
    return {
        "comparisons": total,
        "agreement": agreements,
        "agreement_rate": round(agreements / total, 4) if total else None,
        "false_pass": counts["false_pass"],
        "false_fail": counts["false_fail"],
        "not_assessable": counts["not_assessable"],
        "disagreement": counts["disagreement"],
    }


def _error_counter_report(counts: Counter[str]) -> dict[str, int | float | None]:
    total = sum(counts.values())
    agreements = counts["agreement"]
    return {
        "comparisons": total,
        "agreement": agreements,
        "agreement_rate": round(agreements / total, 4) if total else None,
        "false_positive": counts["false_positive"],
        "false_negative": counts["false_negative"],
    }


def _index(value: object, key: str, label: str) -> dict[str, dict[str, Any]]:
    if not isinstance(value, list):
        raise ValueError(f"{label} list is missing")
    indexed: dict[str, dict[str, Any]] = {}
    for item in value:
        if not isinstance(item, dict) or not isinstance(item.get(key), str):
            raise ValueError(f"invalid {label}")
        item_id = str(item[key])
        if item_id in indexed:
            raise ValueError(f"duplicate {label}: {item_id}")
        indexed[item_id] = item
    return indexed


def _read_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON artifact is not an object: {path}")
    return value


def _file_sha256(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _object_sha256(value: object) -> str:
    return sha256(canonical_bytes(value)).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--blind-key", type=Path, required=True)
    parser.add_argument("--reviews", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.error("--output must name a new file")
    try:
        report = calibration_report(
            run_directory=args.run,
            blind_key_path=args.blind_key,
            human_reviews_path=args.reviews,
        )
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except (OSError, ValueError, json.JSONDecodeError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
