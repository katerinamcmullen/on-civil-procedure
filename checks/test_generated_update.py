from __future__ import annotations

import json
import stat
from datetime import date
from pathlib import Path

import pytest

from ontario_civil_procedure.model import VerificationStatus
from ontario_civil_procedure.source_update import (
    GeneratedUpdate,
    run_generated_update,
)


def test_generated_update_checks_and_removes_manifest_owned_stale_files(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source_root = tmp_path / "package"
    authority_root = source_root / "authorities"
    manifest_path = source_root / "manifests" / "sources.json"
    authority_root.mkdir(parents=True)
    manifest_path.parent.mkdir()
    (authority_root / "current.yaml").write_bytes(b"old\n")
    (authority_root / "retired.yaml").write_bytes(b"retired\n")
    (authority_root / "hand-authored.yaml").write_bytes(b"keep\n")
    manifest_path.write_text(
        json.dumps(
            {
                "generated_paths": [
                    "authorities/current.yaml",
                    "authorities/retired.yaml",
                    "manifests/sources.json",
                ]
            }
        )
    )

    def build(
        observed_root: Path,
        verified_on: date,
        status: VerificationStatus,
    ) -> GeneratedUpdate:
        assert observed_root == source_root
        assert verified_on == date(2026, 9, 2)
        assert status is VerificationStatus.VERIFIED
        return GeneratedUpdate(
            files=(
                ("authorities/current.yaml", b"current\n"),
                ("manifests/sources.json", b'{"schema_version":"1"}\n'),
            ),
            ownership_manifest="manifests/sources.json",
            summary="one source; one record",
        )

    common = [
        "--source-root",
        str(source_root),
        "--verified-on",
        "2026-09-02",
    ]
    assert run_generated_update(
        [*common, "--check"],
        default_source_root=source_root,
        build=build,
    ) == 1
    error = capsys.readouterr().err
    assert "generated file differs or is missing" in error
    assert "stale generated file remains: authorities/retired.yaml" in error

    assert run_generated_update(
        [*common, "--write"],
        default_source_root=source_root,
        build=build,
    ) == 0
    assert (authority_root / "current.yaml").read_bytes() == b"current\n"
    assert not (authority_root / "retired.yaml").exists()
    assert (authority_root / "hand-authored.yaml").read_bytes() == b"keep\n"
    manifest = json.loads(manifest_path.read_bytes())
    assert manifest["generated_paths"] == [
        "authorities/current.yaml",
        "manifests/sources.json",
    ]


def test_generated_update_rejects_an_output_outside_the_source_root(
    tmp_path: Path,
) -> None:
    def build(
        _source_root: Path,
        _verified_on: date,
        _status: VerificationStatus,
    ) -> GeneratedUpdate:
        return GeneratedUpdate(
            files=(
                ("../escape.yaml", b"no\n"),
                ("manifests/sources.json", b"{}\n"),
            ),
            ownership_manifest="manifests/sources.json",
            summary="unsafe",
        )

    with pytest.raises(ValueError, match="unsafe generated output path"):
        run_generated_update(
            ["--verified-on", "2026-09-02", "--write"],
            default_source_root=tmp_path,
            build=build,
        )


def test_generated_update_refuses_to_follow_a_manifest_owned_symlink(
    tmp_path: Path,
) -> None:
    source_root = tmp_path / "package"
    authority_root = source_root / "authorities"
    manifest_path = source_root / "manifests" / "sources.json"
    authority_root.mkdir(parents=True)
    manifest_path.parent.mkdir()
    hand_authored = authority_root / "hand-authored.yaml"
    hand_authored.write_bytes(b"preserve\n")
    (authority_root / "retired.yaml").symlink_to(hand_authored)
    manifest_content = json.dumps(
        {
            "generated_paths": [
                "authorities/retired.yaml",
                "manifests/sources.json",
            ]
        }
    )
    manifest_path.write_text(manifest_content)

    def build(
        _source_root: Path,
        _verified_on: date,
        _status: VerificationStatus,
    ) -> GeneratedUpdate:
        return GeneratedUpdate(
            files=(("manifests/sources.json", b"{}\n"),),
            ownership_manifest="manifests/sources.json",
            summary="safe",
        )

    with pytest.raises(RuntimeError, match="contains a symlink"):
        run_generated_update(
            ["--verified-on", "2026-09-02", "--write"],
            default_source_root=source_root,
            build=build,
        )
    assert hand_authored.read_bytes() == b"preserve\n"
    assert (authority_root / "retired.yaml").is_symlink()
    assert manifest_path.read_text() == manifest_content


def test_generated_update_writes_shareable_file_modes(tmp_path: Path) -> None:
    source_root = tmp_path / "package"

    def build(
        _source_root: Path,
        _verified_on: date,
        _status: VerificationStatus,
    ) -> GeneratedUpdate:
        return GeneratedUpdate(
            files=(
                ("authorities/current.yaml", b"current\n"),
                ("manifests/sources.json", b"{}\n"),
            ),
            ownership_manifest="manifests/sources.json",
            summary="shareable",
        )

    assert run_generated_update(
        ["--verified-on", "2026-09-02", "--write"],
        default_source_root=source_root,
        build=build,
    ) == 0
    for path in source_root.rglob("*"):
        if path.is_file():
            assert stat.S_IMODE(path.stat().st_mode) == 0o644
