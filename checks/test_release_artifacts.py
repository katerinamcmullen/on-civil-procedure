from __future__ import annotations

import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

import pytest
import yaml

from ontario_civil_procedure import (
    Registry,
    ReleaseBuildError,
    ReleaseBuildFailure,
    ReleaseCompilationError,
    build_release,
)
from ontario_civil_procedure import release as release_module

FIXTURE = Path(__file__).parents[1] / "examples" / "non_legal_release"


def _copy_fixture(tmp_path: Path) -> Path:
    target = tmp_path / "source"
    shutil.copytree(FIXTURE, target)
    return target


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _rewrite(path: Path, change) -> None:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(value)
    path.write_text(yaml.safe_dump(value, sort_keys=False), encoding="utf-8")


def test_build_release_publishes_deterministic_artifacts(tmp_path: Path) -> None:
    first = build_release(FIXTURE, tmp_path / "first")
    second = build_release(FIXTURE, tmp_path / "second")

    assert first.release_json.read_bytes() == second.release_json.read_bytes()
    assert first.manifest_json.read_bytes() == second.manifest_json.read_bytes()
    assert first.registry_sqlite.read_bytes() == second.registry_sqlite.read_bytes()

    assert str(tmp_path) not in first.manifest_json.read_text(encoding="utf-8")


def test_source_formatting_changes_only_source_provenance(tmp_path: Path) -> None:
    source = _copy_fixture(tmp_path)
    changed_path = source / "palace" / "review-score.yaml"
    changed_path.write_text(
        "# formatting-only change\n" + changed_path.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    original = build_release(FIXTURE, tmp_path / "original-build")
    formatted = build_release(source, tmp_path / "formatted-build")

    assert original.release_json.read_bytes() == formatted.release_json.read_bytes()
    original_manifest = _json(original.manifest_json)
    formatted_manifest = _json(formatted.manifest_json)
    assert (
        original_manifest["registry_logical_digest"]
        == (formatted_manifest["registry_logical_digest"])
    )
    original_sources = {
        item["path"]: item["sha256"] for item in original_manifest["sources"]
    }
    formatted_sources = {
        item["path"]: item["sha256"] for item in formatted_manifest["sources"]
    }
    assert {
        path
        for path in original_sources
        if original_sources[path] != formatted_sources[path]
    } == {"palace/review-score.yaml"}


def test_record_edits_change_only_that_content_id_and_release(tmp_path: Path) -> None:
    source = _copy_fixture(tmp_path)
    _rewrite(
        source / "palace" / "review-score.yaml",
        lambda value: value.update(name="Review a disputed score"),
    )

    original = build_release(FIXTURE, tmp_path / "original-build")
    changed = build_release(source, tmp_path / "changed-build")
    original_release = _json(original.release_json)
    changed_release = _json(changed.release_json)
    original_ids = {
        (item["record_kind"], item["record_id"]): item["content_id"]
        for item in original_release["records"]
    }
    changed_ids = {
        (item["record_kind"], item["record_id"]): item["content_id"]
        for item in changed_release["records"]
    }

    assert {key for key in original_ids if original_ids[key] != changed_ids[key]} == {
        ("issue", "issue.review-score")
    }
    assert original.release_digest != changed.release_digest
    assert original.registry_logical_digest != changed.registry_logical_digest


def test_failed_builds_publish_nothing_and_preserve_destinations(
    tmp_path: Path,
) -> None:
    source = _copy_fixture(tmp_path)
    outside = tmp_path / "outside.yaml"
    outside.write_text(
        (source / "palace" / "review-score.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (source / "palace" / "linked.yaml").symlink_to(outside)
    refused = tmp_path / "refused"

    with pytest.raises(ReleaseCompilationError) as caught:
        build_release(source, refused)

    assert any(issue.code == "unsafe_source_file" for issue in caught.value.issues)
    assert not refused.exists()

    destination = tmp_path / "existing"
    destination.mkdir()
    marker = destination / "keep.txt"
    marker.write_text("keep", encoding="utf-8")

    with pytest.raises(ReleaseBuildError) as caught_build:
        build_release(FIXTURE, destination)

    assert caught_build.value.reason is ReleaseBuildFailure.DESTINATION_EXISTS
    assert marker.read_text(encoding="utf-8") == "keep"


def test_build_uses_one_source_snapshot_when_the_worktree_changes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source = _copy_fixture(tmp_path)
    room_path = source / "palace" / "review-score.yaml"
    snapshot_digest = "sha256:" + sha256(room_path.read_bytes()).hexdigest()
    original_compile = release_module.compile_release

    def compile_then_change(source_dir: str | Path):
        compiled = original_compile(source_dir)
        _rewrite(
            room_path,
            lambda value: value.update(name="Changed after compilation"),
        )
        return compiled

    monkeypatch.setattr(release_module, "compile_release", compile_then_change)
    destination = tmp_path / "release"

    artifacts = build_release(source, destination)
    release = _json(artifacts.release_json)
    manifest = _json(artifacts.manifest_json)
    room = next(
        record
        for record in release["records"]
        if record["record_id"] == "issue.review-score"
    )
    sources = {item["path"]: item["sha256"] for item in manifest["sources"]}

    assert room["payload"]["name"] == "Administrative score review"
    assert sources["palace/review-score.yaml"] == snapshot_digest
    assert "Changed after compilation" in room_path.read_text(encoding="utf-8")


def test_build_accepts_an_absent_destination_below_the_source(
    tmp_path: Path,
) -> None:
    source = _copy_fixture(tmp_path)
    output_parent = source / "build"
    output_parent.mkdir()

    artifacts = build_release(source, output_parent / "release")

    with Registry.open(artifacts.directory) as registry:
        assert registry.release_id == "release.fictional-filing-league-v1"


def test_concurrent_builds_publish_once_without_replacement(tmp_path: Path) -> None:
    destination = tmp_path / "release"

    def attempt_build() -> ReleaseBuildFailure | None:
        try:
            build_release(FIXTURE, destination)
        except ReleaseBuildError as error:
            return error.reason
        return None

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = tuple(executor.map(lambda _: attempt_build(), range(2)))

    assert outcomes.count(None) == 1
    assert outcomes.count(ReleaseBuildFailure.DESTINATION_EXISTS) == 1
    assert not tuple(tmp_path.glob(".release.building-*"))
    with Registry.open(destination) as registry:
        assert registry.release_id == "release.fictional-filing-league-v1"
