from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
import yaml

import ontario_civil_procedure._source_review as source_review
from ontario_civil_procedure._artifacts import (
    canonical_bytes,
    digest,
    read_canonical_json,
)
from ontario_civil_procedure._elaws import ELAWS_CURRENCY_URL, ELAWS_RULES_URL
from ontario_civil_procedure._source_fetch import SourceSnapshot
from ontario_civil_procedure._source_review import (
    approve_source_proposal,
    stage_source_proposal,
    validate_source_review_records,
)
from ontario_civil_procedure.model import VerificationStatus

ROOT = Path(__file__).parents[1]
SOURCE_RELATIVE = Path("data/ontario/ontario-civil-procedure-v1")


def _git(repository: Path, *arguments: str) -> None:
    subprocess.run(
        ("git", "-C", str(repository), *arguments),
        check=True,
        capture_output=True,
    )


def _tracked_repository(destination: Path) -> Path:
    destination.mkdir()
    tracked = subprocess.run(
        ("git", "-C", str(ROOT), "ls-files", "-z"),
        check=True,
        capture_output=True,
    ).stdout.split(b"\0")
    for raw_relative in tracked:
        if not raw_relative:
            continue
        relative = Path(os.fsdecode(raw_relative))
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, target)
    for review_relative, family_id in (
        ("manifests/source-review-operational-v1.json", "operational-catalogues"),
        ("manifests/source-review-rules-v1.json", "rules-catalogue"),
        (
            "manifests/source-review-legislation-v1.json",
            "legislation-catalogue",
        ),
    ):
        review_record = destination / SOURCE_RELATIVE / review_relative
        current_review = read_canonical_json(review_record)
        accepted_files = current_review["accepted_files"]
        reviewed_on = current_review.get("reviewed_on", "2026-01-01")
        assert isinstance(accepted_files, list)
        assert isinstance(reviewed_on, str)
        review_record.write_bytes(
            canonical_bytes(
                {
                    "schema_version": "source-review-legacy-v1",
                    "record_kind": "legacy_baseline",
                    "family_id": family_id,
                    "recorded_at": f"{reviewed_on}T00:00:00Z",
                    "accepted_files": accepted_files,
                    "evidence_gaps": ["synthetic Git-history fixture"],
                }
            )
        )
    subprocess.run(
        ("git", "init", "-q", "-b", "main", str(destination)),
        check=True,
        capture_output=True,
    )
    _git(destination, "config", "user.name", "Source Review Fixture")
    _git(destination, "config", "user.email", "fixture@example.invalid")
    _git(destination, "add", ".")
    _git(destination, "commit", "-q", "-m", "legacy baseline")
    return destination


def _review_snapshot(requested_url: str, content: bytes) -> SourceSnapshot:
    checksum = hashlib.sha256(content).hexdigest()
    redirects = (
        (requested_url.replace("www.ontario.ca", "www.ontario.ca."),)
        if requested_url == ELAWS_RULES_URL
        else ()
    )
    return SourceSnapshot(
        requested_url=requested_url,
        redirect_urls=redirects,
        final_url=redirects[-1] if redirects else requested_url,
        raw_sha256=checksum,
        raw_byte_length=len(content),
        content_type="application/json",
        text_sha256=checksum,
        text=content.decode(),
    )


def _review_snapshots() -> tuple[SourceSnapshot, SourceSnapshot]:
    return (
        _review_snapshot(ELAWS_RULES_URL, b"bounded Rules source fixture"),
        _review_snapshot(ELAWS_CURRENCY_URL, b"bounded Rules currency fixture"),
    )


def _source_inventory(source: Path) -> list[dict[str, object]]:
    return [
        {
            "path": path.relative_to(source).as_posix(),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "bytes": path.stat().st_size,
        }
        for path in sorted(
            (item for item in source.rglob("*") if item.is_file()),
            key=lambda item: item.relative_to(source).as_posix(),
        )
    ]


@pytest.mark.skipif(os.name != "nt", reason="Windows junction check")
def test_source_review_validator_refuses_junction_root(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    subprocess.run(
        ("git", "init", "-b", "main", str(repository)),
        check=True,
        capture_output=True,
    )
    outside = tmp_path / "outside"
    outside.mkdir()
    junction = repository / "source"
    subprocess.run(
        ("cmd", "/c", "mklink", "/J", str(junction), str(outside)),
        check=True,
        capture_output=True,
    )
    assert junction.is_junction()

    with pytest.raises(ValueError, match="symlink or reparse point"):
        validate_source_review_records(repository, junction)


@pytest.mark.skipif(os.name != "nt", reason="Windows junction check")
def test_source_review_validator_refuses_descendant_junction(tmp_path: Path) -> None:
    repository = _tracked_repository(tmp_path / "repository")
    source = repository / SOURCE_RELATIVE
    outside = tmp_path / "outside-rule-groups"
    (source / "rule_groups").rename(outside)
    junction = source / "rule_groups"
    subprocess.run(
        ("cmd", "/c", "mklink", "/J", str(junction), str(outside)),
        check=True,
        capture_output=True,
    )
    assert junction.is_junction()

    with pytest.raises(ValueError, match="unsafe"):
        validate_source_review_records(repository, source)


@pytest.mark.skipif(os.name == "nt", reason="POSIX hard-link check")
def test_source_review_validator_refuses_hard_linked_source(tmp_path: Path) -> None:
    repository = _tracked_repository(tmp_path / "repository")
    source = repository / SOURCE_RELATIVE
    target = source / "rule_groups/090-rule-78.yaml"
    outside = tmp_path / "outside-rule.yaml"
    outside.write_bytes(target.read_bytes())
    target.unlink()
    os.link(outside, target)
    assert target.stat().st_nlink == 2

    with pytest.raises(ValueError, match="inventoried file is unsafe"):
        validate_source_review_records(repository, source)


def test_source_review_validator_requires_one_atomic_approval_commit(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # This test isolates the Git approval history; Rules source binding is
    # exercised end to end by the updater tests with parseable snapshots.
    monkeypatch.setattr(
        source_review,
        "validate_rules_candidate_source",
        lambda *_args, **_kwargs: None,
    )
    repository = _tracked_repository(tmp_path / "repository")
    source = repository / SOURCE_RELATIVE
    ordering_directory = source / "inventory-order"
    ordering_directory.mkdir()
    (ordering_directory / "file.txt").write_bytes(b"nested ordering fixture\n")
    (source / "inventory-order.txt").write_bytes(b"sibling ordering fixture\n")
    _git(repository, "add", str(source.relative_to(repository)))
    _git(repository, "commit", "-q", "-m", "add source inventory ordering fixture")
    baseline_commit = subprocess.run(
        ("git", "-C", str(repository), "rev-parse", "HEAD"),
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    candidates = {
        path.relative_to(source).as_posix(): path.read_bytes()
        for path in sorted((source / "rule_groups").glob("*.yaml"))
    }
    changed = "rule_groups/049-rule-40.yaml"
    companion = "authorities/rules-of-civil-procedure.yaml"
    companion_content = (source / companion).read_bytes()
    companion_value = yaml.safe_load(companion_content)
    source_reviewed_on = companion_value["verified_on"]
    assert isinstance(source_reviewed_on, date)
    candidates[changed] = candidates[changed].replace(
        b"title: How Obtained",
        b"title: How Obtained TEST",
        1,
    )
    review_record = source / "manifests/source-review-rules-v1.json"
    transactions = tmp_path / "transactions"
    transactions.mkdir(mode=0o700)
    staged = stage_source_proposal(
        repository_root=repository,
        source_root=source,
        destination=transactions / "proposal",
        family_id="rules-catalogue",
        candidate_files=candidates,
        source_snapshots=_review_snapshots(),
        generated_at=datetime.combine(
            source_reviewed_on,
            datetime.min.time(),
            tzinfo=timezone.utc,
        ),
        reviewed_on=source_reviewed_on,
        verification_status=VerificationStatus.VERIFIED,
    )
    approved = approve_source_proposal(
        staged.directory,
        transactions / "approved",
        repository_root=repository,
        expected_proposal_digest=staged.proposal_digest,
        reviewer_id="reviewer@example.invalid",
        reviewer_kind="human",
        reviewed_on=source_reviewed_on,
    )

    def publish_approval(message: str) -> None:
        (source / changed).write_bytes(candidates[changed])
        review_record.write_bytes(approved.approval_json.read_bytes())
        _git(repository, "add", "--", str((source / changed).relative_to(repository)))
        _git(repository, "add", "--", str(review_record.relative_to(repository)))
        _git(repository, "commit", "-q", "-m", message)

    _git(repository, "switch", "-q", "-c", "atomic")
    publish_approval("publish approved Rules family")
    records = validate_source_review_records(repository, source)
    assert records[1].record_kind == "approval"

    artifacts_module = repository / "src/ontario_civil_procedure/_artifacts.py"
    artifacts_module.write_bytes(
        artifacts_module.read_bytes().replace(
            b'SEARCH_PROFILE_VERSION = "search-profile-v10"',
            b'SEARCH_PROFILE_VERSION = "search-profile-v11"',
            1,
        )
    )
    _git(repository, "add", "src/ontario_civil_procedure/_artifacts.py")
    _git(repository, "commit", "-q", "-m", "evolve release engine")
    evolved = subprocess.run(
        (
            sys.executable,
            "-c",
            (
                "import sys; from pathlib import Path; "
                "from ontario_civil_procedure._source_review import "
                "validate_source_review_records; "
                "validate_source_review_records(Path(sys.argv[1]), Path(sys.argv[2]))"
            ),
            str(repository),
            str(source),
        ),
        env={**os.environ, "PYTHONPATH": str(repository / "src")},
        capture_output=True,
        text=True,
    )
    assert evolved.returncode == 0, evolved.stderr

    _git(repository, "switch", "-q", "main")
    (source / changed).write_bytes(candidates[changed])
    _git(repository, "add", "--", str((source / changed).relative_to(repository)))
    _git(repository, "commit", "-q", "-m", "publish Rules bytes alone")
    review_record.write_bytes(approved.approval_json.read_bytes())
    _git(repository, "add", "--", str(review_record.relative_to(repository)))
    _git(repository, "commit", "-q", "-m", "publish approval separately")

    with pytest.raises(ValueError, match="relevant paths changed before publication"):
        validate_source_review_records(repository, source)

    _git(repository, "switch", "-q", "-c", "forged", baseline_commit)
    forged = read_canonical_json(approved.approval_json)
    proposal = forged["proposal"]
    semantic_diff = forged["semantic_diff"]
    assert isinstance(proposal, dict)
    baseline = proposal["baseline"]
    generator = proposal["generator"]
    predecessor = proposal["predecessor"]
    assert isinstance(baseline, dict)
    assert isinstance(generator, dict)
    assert isinstance(predecessor, dict)
    baseline["commit"] = "1" * 40
    generator["commit"] = "1" * 40
    predecessor["review_digest"] = "sha256:" + "0" * 64
    forged["proposal_digest"] = digest(
        canonical_bytes({"proposal": proposal, "semantic_diff": semantic_diff})
    )
    (source / changed).write_bytes(candidates[changed])
    review_record.write_bytes(canonical_bytes(forged))
    _git(repository, "add", "--", str((source / changed).relative_to(repository)))
    _git(repository, "add", "--", str(review_record.relative_to(repository)))
    _git(repository, "commit", "-q", "-m", "forge approval evidence")

    with pytest.raises(ValueError, match="baseline commit is unavailable"):
        validate_source_review_records(repository, source)

    _git(repository, "switch", "-q", "-c", "forged-lock", baseline_commit)
    forged_lock = read_canonical_json(approved.approval_json)
    lock_proposal = forged_lock["proposal"]
    lock_diff = forged_lock["semantic_diff"]
    assert isinstance(lock_proposal, dict)
    lock_generator = lock_proposal["generator"]
    assert isinstance(lock_generator, dict)
    lock_generator["lock_sha256"] = "0" * 64
    forged_lock["proposal_digest"] = digest(
        canonical_bytes({"proposal": lock_proposal, "semantic_diff": lock_diff})
    )
    (source / changed).write_bytes(candidates[changed])
    review_record.write_bytes(canonical_bytes(forged_lock))
    _git(repository, "add", "--", str((source / changed).relative_to(repository)))
    _git(repository, "add", "--", str(review_record.relative_to(repository)))
    _git(repository, "commit", "-q", "-m", "forge lock evidence")

    with pytest.raises(ValueError, match="lock differs from its Git baseline"):
        validate_source_review_records(repository, source)

    _git(repository, "switch", "-q", "-c", "forged-source", baseline_commit)
    forged_source = read_canonical_json(approved.approval_json)
    source_proposal = forged_source["proposal"]
    source_diff = forged_source["semantic_diff"]
    assert isinstance(source_proposal, dict)
    source_baseline = source_proposal["baseline"]
    assert isinstance(source_baseline, dict)
    source_baseline["source_digest"] = "sha256:" + "0" * 64
    forged_source["proposal_digest"] = digest(
        canonical_bytes(
            {"proposal": source_proposal, "semantic_diff": source_diff}
        )
    )
    (source / changed).write_bytes(candidates[changed])
    review_record.write_bytes(canonical_bytes(forged_source))
    _git(repository, "add", "--", str((source / changed).relative_to(repository)))
    _git(repository, "add", "--", str(review_record.relative_to(repository)))
    _git(repository, "commit", "-q", "-m", "forge source digest")

    with pytest.raises(ValueError, match="baseline evidence differs from Git"):
        validate_source_review_records(repository, source)

    _git(repository, "switch", "-q", "-c", "forged-provenance", baseline_commit)
    forged_provenance = read_canonical_json(approved.approval_json)
    provenance_proposal = forged_provenance["proposal"]
    provenance_diff = forged_provenance["semantic_diff"]
    assert isinstance(provenance_proposal, dict)
    snapshots = provenance_proposal["source_snapshots"]
    assert isinstance(snapshots, list)
    forged_snapshot = dict(snapshots[0])
    forged_snapshot["requested_url"] = "https://example.invalid/not-the-rules"
    forged_snapshot["final_url"] = "https://example.invalid/not-the-rules"
    provenance_proposal["source_snapshots"] = [forged_snapshot, snapshots[1]]
    forged_provenance["proposal_digest"] = digest(
        canonical_bytes(
            {"proposal": provenance_proposal, "semantic_diff": provenance_diff}
        )
    )
    (source / changed).write_bytes(candidates[changed])
    review_record.write_bytes(canonical_bytes(forged_provenance))
    _git(repository, "add", "--", str((source / changed).relative_to(repository)))
    _git(repository, "add", "--", str(review_record.relative_to(repository)))
    _git(repository, "commit", "-q", "-m", "forge Rules provenance")

    with pytest.raises(ValueError, match="Rules source provenance"):
        validate_source_review_records(repository, source)

    _git(repository, "switch", "-q", "-c", "forged-policy", baseline_commit)
    forged_policy = read_canonical_json(approved.approval_json)
    policy_proposal = forged_policy["proposal"]
    policy_diff = forged_policy["semantic_diff"]
    assert isinstance(policy_proposal, dict)
    policy_snapshots = policy_proposal["source_snapshots"]
    assert isinstance(policy_snapshots, list)
    impossible_snapshot = dict(policy_snapshots[0])
    impossible_snapshot["redirect_urls"] = [
        "https://www.ontario.ca/redirect-1",
        "https://www.ontario.ca/redirect-2",
        "https://www.ontario.ca/redirect-3",
        "https://www.ontario.ca/redirect-4",
    ]
    impossible_snapshot["raw_byte_length"] = 8_000_001
    impossible_snapshot["content_type"] = "application/octet-stream"
    impossible_snapshot["text_sha256"] = "0" * 64
    policy_proposal["source_snapshots"] = [
        impossible_snapshot,
        policy_snapshots[1],
    ]
    forged_policy["proposal_digest"] = digest(
        canonical_bytes({"proposal": policy_proposal, "semantic_diff": policy_diff})
    )
    (source / changed).write_bytes(candidates[changed])
    review_record.write_bytes(canonical_bytes(forged_policy))
    _git(repository, "add", "--", str((source / changed).relative_to(repository)))
    _git(repository, "add", "--", str(review_record.relative_to(repository)))
    _git(repository, "commit", "-q", "-m", "forge Rules fetch policy")

    with pytest.raises(ValueError, match="exceeds its fetch policy"):
        validate_source_review_records(repository, source)

    def publish_forged_rules_source(
        *,
        branch: str,
        message: str,
        relative: str,
        content: bytes,
    ) -> None:
        _git(repository, "switch", "-q", "-c", branch, baseline_commit)
        forged_approval = read_canonical_json(approved.approval_json)
        forged_proposal = forged_approval["proposal"]
        forged_diff = forged_approval["semantic_diff"]
        assert isinstance(forged_proposal, dict)
        files = forged_proposal["files"]
        candidate = forged_proposal["candidate"]
        accepted_files = forged_approval["accepted_files"]
        assert isinstance(files, list)
        assert isinstance(candidate, dict)
        assert isinstance(accepted_files, list)
        entry = next(item for item in files if item["path"] == relative)
        accepted = next(item for item in accepted_files if item["path"] == relative)
        assert isinstance(entry, dict)
        assert isinstance(accepted, dict)
        entry["after_sha256"] = hashlib.sha256(content).hexdigest()
        entry["after_bytes"] = len(content)
        accepted["sha256"] = entry["after_sha256"]
        accepted["bytes"] = entry["after_bytes"]
        (source / changed).write_bytes(candidates[changed])
        (source / relative).write_bytes(content)
        candidate["source_digest"] = digest(
            canonical_bytes(_source_inventory(source))
        )
        forged_approval["proposal_digest"] = digest(
            canonical_bytes(
                {"proposal": forged_proposal, "semantic_diff": forged_diff}
            )
        )
        review_record.write_bytes(canonical_bytes(forged_approval))
        _git(repository, "add", "--", str((source / changed).relative_to(repository)))
        _git(repository, "add", "--", str((source / relative).relative_to(repository)))
        _git(repository, "add", "--", str(review_record.relative_to(repository)))
        _git(repository, "commit", "-q", "-m", message)

    publish_forged_rules_source(
        branch="unverified-source",
        message="forge unverified Rules source",
        relative=changed,
        content=candidates[changed].replace(
            b"verification_status: verified",
            b"verification_status: needs_review",
            1,
        ),
    )
    with pytest.raises(ValueError, match="fully verified"):
        validate_source_review_records(repository, source)

    publish_forged_rules_source(
        branch="forged-rules-source",
        message="forge Rules official source",
        relative=changed,
        content=candidates[changed].replace(
            b"official_source: https://www.ontario.ca/laws/regulation/900194",
            b"official_source: https://example.invalid/not-the-rules",
            1,
        ),
    )
    with pytest.raises(ValueError, match="Rules source provenance"):
        validate_source_review_records(repository, source)

    publish_forged_rules_source(
        branch="forged-rules-companion",
        message="forge Rules companion source",
        relative=companion,
        content=companion_content.replace(
            b"  official_source: https://www.ontario.ca/laws/regulation/900194#BK4",
            b"  official_source: https://example.invalid/not-the-rules",
            1,
        ),
    )
    with pytest.raises(ValueError, match="Rules companion provenance"):
        validate_source_review_records(repository, source)

    _git(repository, "switch", "-q", "-c", "unrelated", baseline_commit)
    (repository / "unrelated-note.txt").write_bytes(b"preserved unrelated commit\n")
    _git(repository, "add", "unrelated-note.txt")
    _git(repository, "commit", "-q", "-m", "unrelated intervening commit")
    publish_approval("publish approval after unrelated commit")
    records = validate_source_review_records(repository, source)
    assert records[1].record_kind == "approval"

    _git(repository, "switch", "-q", "-c", "runtime-change", baseline_commit)
    generator_path = repository / "scripts/update_rules_catalog.py"
    generator_path.write_bytes(generator_path.read_bytes() + b"\n# changed after review\n")
    _git(repository, "add", "scripts/update_rules_catalog.py")
    _git(repository, "commit", "-q", "-m", "change generator after review")
    publish_approval("publish approval after generator change")

    with pytest.raises(ValueError, match="relevant paths changed before publication"):
        validate_source_review_records(repository, source)
