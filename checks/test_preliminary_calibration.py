from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path

import pytest

from agent_checks.preliminary_answer import (
    _blind_bit,
    _calibration_sample_from_metadata,
)
from agent_checks.preliminary_calibration import (
    _error_label,
    _validate_human_candidate,
    calibration_report,
)
from ontario_civil_procedure._artifacts import canonical_bytes


def _write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


def _judgment(passed: bool) -> dict[str, object]:
    return {
        "judgment_status": "ok",
        "end_to_end_valid": passed,
        "point_statuses": {},
        "critical_errors_present": [],
        "end_to_end_validity": {
            "gates": {
                "jurisdiction": "passed",
                "source_identity": "passed",
                "material_accuracy": "passed" if passed else "failed",
                "task_completion": "passed",
                "non_fabrication": "passed",
            }
        },
    }


def _human(passed: bool, response_sha256: str = "response") -> dict[str, object]:
    return {
        "response_sha256": response_sha256,
        "end_to_end_valid": passed,
        "point_statuses": {},
        "critical_errors_present": {},
        "validity_gates": {
            "jurisdiction": True,
            "source_identity": True,
            "material_accuracy": passed,
            "task_completion": True,
            "non_fabrication": True,
        },
    }


def test_calibration_reports_false_passes_for_adjudication(tmp_path: Path) -> None:
    run = tmp_path / "run"
    run.mkdir()
    pair_id = "case-1.repeat-1"
    secret = b"x" * 32
    sample = _calibration_sample_from_metadata(
        (("case-1", "true", "ontario_civil"),),
        repeats=1,
        secret=secret,
    )
    assert sample == [pair_id]
    order = (
        ("mcp", "web")
        if _blind_bit(pair_id, secret=secret) == 0
        else ("web", "mcp")
    )
    manifest = {
        "benchmark": "test",
        "protocol": {"repeats": 1},
        "blinding": {
            "nonce_sha256": sha256(secret).hexdigest(),
            "calibration_pair_ids": sample,
        },
    }
    responses = {
        "mcp": {"answer": "MCP answer", "sources": []},
        "web": {"answer": "Web answer", "sources": []},
    }
    response_hashes = {
        arm: sha256(canonical_bytes(response)).hexdigest()
        for arm, response in responses.items()
    }
    packet_pair = {
        "pair_id": pair_id,
        "candidate_a": responses[order[0]],
        "candidate_b": responses[order[1]],
    }
    packet = {
        "benchmark": "test",
        "calibration_sample_pair_ids": sample,
        "pairs": [packet_pair],
    }
    packet_sha256 = sha256(canonical_bytes(packet)).hexdigest()
    packet_pair_sha256 = sha256(canonical_bytes(packet_pair)).hexdigest()
    template = {
        "review_packet_sha256": packet_sha256,
        "reviews": [
            {
                "pair_id": pair_id,
                "packet_pair_sha256": packet_pair_sha256,
                "candidate_a": _human(False, response_hashes[order[0]]),
                "candidate_b": _human(False, response_hashes[order[1]]),
            }
        ],
    }
    report = {
        "completed": True,
        "manifest_sha256": sha256(canonical_bytes(manifest)).hexdigest(),
        "human_review_artifacts": {
            "packet_sha256": packet_sha256,
            "template_sha256": sha256(canonical_bytes(template)).hexdigest(),
        },
        "per_run": [
            {
                "run_id": f"{pair_id}.mcp",
                "scenario_id": "case-1",
                "challenge_kind": "true",
                "coverage_stratum": "ontario_civil",
                "response_sha256": response_hashes["mcp"],
                "judgment": _judgment(True),
            },
            {
                "run_id": f"{pair_id}.web",
                "scenario_id": "case-1",
                "challenge_kind": "true",
                "coverage_stratum": "ontario_civil",
                "response_sha256": response_hashes["web"],
                "judgment": _judgment(False),
            },
        ],
    }
    _write(
        run / "manifest.json",
        manifest,
    )
    _write(run / "human-review-packet.json", packet)
    _write(run / "human-review-template.json", template)
    _write(run / "report.json", report)
    key = tmp_path / "blind-key.json"
    _write(
        key,
        {
            "benchmark": "test",
            "secret_hex": secret.hex(),
            "nonce_sha256": sha256(secret).hexdigest(),
            "calibration_pair_ids": sample,
            "assignments": [
                {
                    "pair_id": pair_id,
                    "candidate_a": order[0],
                    "candidate_b": order[1],
                }
            ],
        },
    )
    reviews = tmp_path / "reviews.json"
    _write(
        reviews,
        {
            "review_packet_sha256": packet_sha256,
            "reviews": [
                {
                    "pair_id": pair_id,
                    "packet_pair_sha256": packet_pair_sha256,
                    "candidate_a": _human(False, response_hashes[order[0]]),
                    "candidate_b": _human(False, response_hashes[order[1]]),
                }
            ]
        },
    )

    report = calibration_report(
        run_directory=run,
        blind_key_path=key,
        human_reviews_path=reviews,
    )

    assert report["completed"] is True
    assert report["end_to_end"] == {
        "comparisons": 2,
        "agreement": 1,
        "agreement_rate": 0.5,
        "false_pass": 1,
        "false_fail": 0,
        "not_assessable": 0,
        "disagreement": 0,
    }
    assert report["false_passes_requiring_adjudication"] == [
        {
            "pair_id": pair_id,
            "candidate": "candidate_a" if order[0] == "mcp" else "candidate_b",
            "arm": "mcp",
        }
    ]

    packet["pairs"][0]["candidate_a"]["answer"] = "Altered after review"
    _write(run / "human-review-packet.json", packet)
    with pytest.raises(ValueError, match="seal the human review artifacts"):
        calibration_report(
            run_directory=run,
            blind_key_path=key,
            human_reviews_path=reviews,
        )


def test_human_end_to_end_pass_requires_every_oracle_point() -> None:
    candidate = _human(True)
    candidate["point_statuses"] = {"required": "not_met"}
    template = _human(True)
    template["point_statuses"] = {"required": None}

    with pytest.raises(ValueError, match="end-to-end label is inconsistent"):
        _validate_human_candidate(
            candidate,
            template,
            pair_id="case-1.repeat-1",
            candidate="candidate_a",
        )


def test_critical_error_disagreement_uses_error_labels() -> None:
    assert _error_label(True, False) == "false_positive"
    assert _error_label(False, True) == "false_negative"
