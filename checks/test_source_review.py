from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import zlib
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

import ontario_civil_procedure._source_review as source_review
from ontario_civil_procedure import (
    Registry,
    RegistryIntegrityError,
    ReleaseArtifacts,
    ReleaseCompilationError,
    build_release,
)
from ontario_civil_procedure._artifacts import (
    canonical_bytes,
    digest,
    file_digest,
    read_canonical_json,
)
from ontario_civil_procedure._source_fetch import SourceSnapshot
from ontario_civil_procedure._source_review import (
    ApprovedSourceProposal,
    PreparedSourceChange,
    StagedSourceProposal,
    approve_source_proposal,
    prepare_source_change,
    recover_source_review_work,
    stage_source_proposal,
)
from ontario_civil_procedure.model import VerificationStatus

FIXTURE = Path(__file__).parents[1] / "examples" / "non_legal_release"
PROJECT_ROOT = Path(__file__).parents[1]
PROPOSITION = "propositions/score-card-required.yaml"
AUTHORITY = "authorities/filing-league-handbook.yaml"
FAMILY_ID = "fictional-release"
REVIEW_RECORD = "manifests/source-review-fictional-v1.json"
BODY_CANARY = "fictional-source-body-must-not-enter-review-records"


@dataclass(frozen=True, slots=True)
class ReviewFixture:
    repository: Path
    source: Path
    family_id: str


def _git(repository: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ("git", "-C", str(repository), *arguments),
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def _git_child_wrapper(root: Path) -> tuple[Path, Path]:
    wrapper_directory = root / "git-wrapper"
    wrapper_directory.mkdir()
    child_pid = root / "git-child.pid"
    base_executable = str(getattr(sys, "_base_executable", sys.executable))
    if os.name == "nt":
        wrapper = wrapper_directory / "git.exe"
        source = wrapper_directory / "git_driver.cs"
        build = wrapper_directory / "build.ps1"
        source.write_text(
            "using System.Diagnostics;\n"
            "using System.IO;\n"
            "public static class Program {\n"
            "  public static int Main() {\n"
            "    var child = Process.Start(new ProcessStartInfo {\n"
            f"      FileName = {json.dumps(base_executable)},\n"
            "      UseShellExecute = false,\n"
            f"      Arguments = {json.dumps('-I -S -c \"import time; time.sleep(30)\"')}\n"
            "    });\n"
            "    if (child == null) return 2;\n"
            f"    File.WriteAllText({json.dumps(str(child_pid))}, "
            "child.Id.ToString());\n"
            "    child.WaitForExit();\n"
            "    return child.ExitCode;\n"
            "  }\n"
            "}\n",
            encoding="utf-8",
        )
        build.write_text(
            "Add-Type -Path $args[0] -OutputAssembly $args[1] "
            "-OutputType ConsoleApplication\n",
            encoding="utf-8",
        )
        subprocess.run(
            (
                "powershell.exe",
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-File",
                str(build),
                str(source),
                str(wrapper),
            ),
            check=True,
        )
        return wrapper_directory, child_pid

    wrapper = wrapper_directory / "git"
    driver = wrapper_directory / "git_driver.py"
    real_git = shutil.which("git")
    assert real_git is not None
    child_script = (
        "import os, pathlib, time; "
        f"marker = pathlib.Path({str(child_pid)!r}); "
        "pending = marker.with_suffix('.pending'); "
        "pending.write_text(str(os.getpid()), encoding='ascii'); "
        "pending.replace(marker); time.sleep(30)"
    )
    driver.write_text(
        "import os, subprocess, sys\n"
        f"subprocess.Popen([{base_executable!r}, '-I', '-S', '-c', "
        f"{child_script!r}])\n"
        f"os.execv({real_git!r}, [{real_git!r}, *sys.argv[1:]])\n",
        encoding="utf-8",
    )
    wrapper.write_text(
        "#!/bin/sh\n"
        f'exec "{base_executable}" -I -S "{driver}" "$@"\n',
        encoding="utf-8",
    )
    wrapper.chmod(0o755)
    return wrapper_directory, child_pid


def _process_is_running(pid: int) -> bool:
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return True
    import ctypes
    import ctypes.wintypes as wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handle = kernel.OpenProcess(0x00100000, False, pid)
    if not handle:
        return False
    try:
        return kernel.WaitForSingleObject(handle, 0) == 0x00000102
    finally:
        kernel.CloseHandle(handle)


def _assert_process_exited(pid_path: Path) -> None:
    assert pid_path.is_file()
    pid = int(pid_path.read_text(encoding="utf-8"))
    deadline = time.monotonic() + 1
    while _process_is_running(pid):
        if time.monotonic() >= deadline:
            pytest.fail("source-review Git descendant survived its process tree")
        time.sleep(0.01)


def _copy_runtime(repository: Path) -> None:
    paths = _git(
        PROJECT_ROOT,
        "ls-files",
        "src/ontario_civil_procedure",
        "pyproject.toml",
        "uv.lock",
    ).splitlines()
    for relative in paths:
        source = PROJECT_ROOT / relative
        target = repository / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    shutil.copy2(PROJECT_ROOT / ".gitattributes", repository / ".gitattributes")


def _source_files(source: Path) -> tuple[str, ...]:
    return tuple(
        sorted(
            path.relative_to(source).as_posix()
            for path in source.rglob("*")
            if path.is_file()
            and path.name != "release.yaml"
            and path.relative_to(source).as_posix() != REVIEW_RECORD
        )
    )


def _legacy_record(source: Path) -> bytes:
    accepted = []
    for relative in _source_files(source):
        content = (source / relative).read_bytes()
        accepted.append(
            {
                "path": relative,
                "sha256": hashlib.sha256(content).hexdigest(),
                "bytes": len(content),
            }
        )
    return canonical_bytes(
        {
            "schema_version": "source-review-legacy-v1",
            "record_kind": "legacy_baseline",
            "family_id": FAMILY_ID,
            "recorded_at": "2026-01-02T15:30:00Z",
            "accepted_files": accepted,
            "evidence_gaps": ["historical raw source bytes are unavailable"],
        }
    )


def _review_fixture(tmp_path: Path, *, legacy: bool = False) -> ReviewFixture:
    repository = tmp_path / "repository"
    source = repository / "data" / "release"
    source.parent.mkdir(parents=True)
    shutil.copytree(FIXTURE, source)
    generator = repository / "scripts" / "generate.py"
    generator.parent.mkdir()
    generator.write_text("# fictional deterministic generator\n", encoding="utf-8")
    _copy_runtime(repository)
    if legacy:
        review_record = source / REVIEW_RECORD
        review_record.parent.mkdir()
        review_record.write_bytes(_legacy_record(source))
    _git(repository.parent, "init", str(repository))
    _git(repository, "config", "user.email", "fixture@example.invalid")
    _git(repository, "config", "user.name", "Fixture Reviewer")
    _git(repository, "add", ".")
    _git(repository, "commit", "-m", "fixture baseline")
    return ReviewFixture(
        repository=repository,
        source=source,
        family_id=FAMILY_ID,
    )


def _snapshot() -> SourceSnapshot:
    raw = BODY_CANARY.encode()
    sha256 = hashlib.sha256(raw).hexdigest()
    return SourceSnapshot(
        requested_url="https://example.invalid/source",
        redirect_urls=("https://example.invalid/current",),
        final_url="https://example.invalid/current",
        raw_sha256=sha256,
        raw_byte_length=len(raw),
        content_type="text/plain",
        text_sha256=sha256,
        text=BODY_CANARY,
    )


def _candidate(
    fixture: ReviewFixture,
    *,
    statement: str | None = None,
    verified_on: str | None = None,
    as_of_date: str | None = None,
) -> bytes:
    value = (fixture.source / PROPOSITION).read_text(encoding="utf-8")
    if statement is not None:
        value = value.replace(
            "A participant submits a round result with the official score card.",
            statement,
        )
    if verified_on is not None:
        value = value.replace("verified_on: 2026-01-01", f"verified_on: {verified_on}")
    if as_of_date is not None:
        value = value.replace("as_of_date: 2026-01-01", f"as_of_date: {as_of_date}")
    return value.encode()


def _tree_inventory(root: Path) -> list[dict[str, object]]:
    return [
        {
            "path": path.relative_to(root).as_posix(),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "bytes": path.stat().st_size,
        }
        for path in sorted(item for item in root.rglob("*") if item.is_file())
    ]


def _proposal_digest(directory: Path) -> str:
    return digest(
        canonical_bytes(
            {
                "proposal": read_canonical_json(directory / "proposal.json"),
                "semantic_diff": read_canonical_json(directory / "diff.json"),
            }
        )
    )


def _stage(
    fixture: ReviewFixture,
    destination: Path,
    candidate: bytes,
    *,
    reviewed_on: date = date(2026, 1, 1),
    allow_legacy_genesis: bool = True,
    family_verified_on: str | None = None,
) -> StagedSourceProposal:
    candidates = {
        relative: (fixture.source / relative).read_bytes()
        for relative in _source_files(fixture.source)
    }
    if family_verified_on is not None:
        candidates = {
            relative: content.replace(
                b"verified_on: 2026-01-01",
                f"verified_on: {family_verified_on}".encode(),
            )
            for relative, content in candidates.items()
        }
    candidates[PROPOSITION] = candidate
    return stage_source_proposal(
        repository_root=fixture.repository,
        source_root=fixture.source,
        destination=destination,
        family_id=fixture.family_id,
        candidate_files=candidates,
        source_snapshots=(_snapshot(),),
        generated_at=datetime(2026, 1, 2, 15, 30, tzinfo=timezone.utc),
        reviewed_on=reviewed_on,
        verification_status=VerificationStatus.VERIFIED,
        allow_legacy_genesis=allow_legacy_genesis,
    )


def _approve(
    fixture: ReviewFixture,
    destination: Path,
    candidate: bytes,
    *,
    proposal_destination: Path,
    allow_legacy_genesis: bool = True,
) -> ApprovedSourceProposal:
    staged = _stage(
        fixture,
        proposal_destination,
        candidate,
        allow_legacy_genesis=allow_legacy_genesis,
    )
    return approve_source_proposal(
        staged.directory,
        destination,
        repository_root=fixture.repository,
        expected_proposal_digest=staged.proposal_digest,
        reviewer_id="reviewer@example.invalid",
        reviewer_kind="human",
        reviewed_on=date(2026, 1, 1),
    )


def _blocked_stage_worker(
    fixture: ReviewFixture,
    destination: Path,
    ready: Path,
    *,
    interruption_point: str,
) -> subprocess.Popen[bytes]:
    if interruption_point == "guard":
        hook = """
original_publish_path = review.publish_path
def interrupting_publish_path(source_path, output_path):
    if Path(output_path).name.endswith('.source-review.guard'):
        blocked()
    return original_publish_path(source_path, output_path)
review.publish_path = interrupting_publish_path
"""
    elif interruption_point == "journal":
        hook = """
original_write_journal = review._write_guard_journal
def interrupting_write_journal(destination, marker):
    original_write_journal(destination, marker)
    blocked()
review._write_guard_journal = interrupting_write_journal
"""
    elif interruption_point == "marker":
        hook = "review._write_work_marker = blocked"
    elif interruption_point == "publication":
        hook = """
original_publish = review.publish_directory
def interrupting_publish(source_dir, output_dir):
    if Path(output_dir).name.endswith('.source-review.lock'):
        blocked()
    return original_publish(source_dir, output_dir)
review.publish_directory = interrupting_publish
"""
    elif interruption_point == "build":
        hook = "review.build_release = blocked"
    else:
        raise ValueError("unknown source-review interruption point")
    script = f"""
import hashlib
import time
from datetime import date, datetime, timezone
from pathlib import Path
import ontario_civil_procedure._source_review as review
from ontario_civil_procedure._source_fetch import SourceSnapshot
from ontario_civil_procedure.model import VerificationStatus

source = Path({str(fixture.source)!r})
candidates = {{
    path.relative_to(source).as_posix(): path.read_bytes()
    for path in source.rglob('*')
    if path.is_file() and path.name != 'release.yaml'
}}
raw = {BODY_CANARY!r}.encode()
sha = hashlib.sha256(raw).hexdigest()
snapshot = SourceSnapshot(
    requested_url='https://example.invalid/source',
    redirect_urls=(),
    final_url='https://example.invalid/source',
    raw_sha256=sha,
    raw_byte_length=len(raw),
    content_type='text/plain',
    text_sha256=sha,
    text={BODY_CANARY!r},
)

def blocked(*args, **kwargs):
    Path({str(ready)!r}).write_text('ready', encoding='utf-8')
    time.sleep(300)

{hook}
review.stage_source_proposal(
    repository_root=Path({str(fixture.repository)!r}),
    source_root=source,
    destination=Path({str(destination)!r}),
    family_id={FAMILY_ID!r},
    candidate_files=candidates,
    source_snapshots=(snapshot,),
    generated_at=datetime(2026, 1, 2, 15, 30, tzinfo=timezone.utc),
    reviewed_on=date(2026, 1, 1),
    verification_status=VerificationStatus.VERIFIED,
    allow_legacy_genesis=True,
)
"""
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(fixture.repository / "src")
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.Popen(
        (sys.executable, "-c", script),
        cwd=fixture.repository,
        env=environment,
    )


def _detached_stage_marker(
    fixture: ReviewFixture,
    destination: Path,
    ready: Path,
) -> tuple[dict[str, object], bytes]:
    worker = _blocked_stage_worker(
        fixture,
        destination,
        ready,
        interruption_point="build",
    )
    try:
        deadline = time.monotonic() + 10
        while not ready.exists() and worker.poll() is None:
            if time.monotonic() >= deadline:
                pytest.fail("source-review worker did not reach the staged build")
            time.sleep(0.05)
        assert worker.poll() is None
    finally:
        worker.kill()
        worker.wait(timeout=10)
    lock = destination.parent / f".{destination.name}.source-review.lock"
    marker_path = lock / ".source-review-work.json"
    marker = read_canonical_json(marker_path)
    marker_bytes = marker_path.read_bytes()
    assert recover_source_review_work(destination, remove=True).removed_count == 1
    return marker, marker_bytes


def _changed_record(diff: dict[str, object], group: str) -> dict[str, object]:
    records = diff[group]
    assert isinstance(records, list)
    return next(
        record
        for record in records
        if isinstance(record, dict)
        and record.get("record_id") == "proposition.score-card-required"
    )


def test_stage_retains_exact_diff_and_provenance_without_source_body(
    tmp_path: Path,
) -> None:
    fixture = _review_fixture(tmp_path)
    proposal = _stage(
        fixture,
        tmp_path / "proposal",
        _candidate(
            fixture,
            statement="A participant submits one official score card.",
        ),
    )

    manifest = read_canonical_json(proposal.proposal_json)
    diff = read_canonical_json(proposal.diff_json)
    changed = _changed_record(diff, "substantive")

    assert manifest["predecessor"] == {
        "kind": "legacy_genesis",
        "review_digest": None,
    }
    assert manifest["source_snapshots"] == [_snapshot().provenance_value()]
    candidate_identity = manifest["candidate"]
    assert isinstance(candidate_identity, dict)
    recorded_release = candidate_identity["release"]
    assert isinstance(recorded_release, dict)
    before = changed["before"]
    after = changed["after"]
    assert isinstance(before, dict)
    assert isinstance(after, dict)
    assert before["content_id"] != after["content_id"]
    assert changed["changed_fields"] == ["statement"]
    file_changes = manifest["files"]
    assert isinstance(file_changes, list)
    proposition_change = next(
        item
        for item in file_changes
        if isinstance(item, dict) and item.get("path") == PROPOSITION
    )
    baseline_bytes = (fixture.source / PROPOSITION).read_bytes()
    assert (
        proposition_change["before_sha256"]
        == hashlib.sha256(baseline_bytes).hexdigest()
    )
    assert proposition_change["before_bytes"] == len(baseline_bytes)
    assert (proposal.candidate_directory / PROPOSITION).read_bytes() == _candidate(
        fixture,
        statement="A participant submits one official score card.",
    )
    assert BODY_CANARY.encode() not in b"".join(
        path.read_bytes() for path in proposal.directory.rglob("*") if path.is_file()
    )

    candidate_source = tmp_path / "retained-candidate"
    shutil.copytree(fixture.source, candidate_source)
    for path in proposal.candidate_directory.rglob("*"):
        if path.is_file():
            target = candidate_source / path.relative_to(proposal.candidate_directory)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
    artifacts = build_release(candidate_source, tmp_path / "candidate-release")
    assert recorded_release == {
        "release_id": artifacts.release_id,
        "release_digest": artifacts.release_digest,
        "registry_logical_digest": artifacts.registry_logical_digest,
        "release_json_sha256": file_digest(artifacts.release_json),
        "manifest_json_sha256": file_digest(artifacts.manifest_json),
        "registry_sqlite_sha256": file_digest(artifacts.registry_sqlite),
    }
    with Registry.open(artifacts.directory) as registry:
        assert registry.release_digest == recorded_release["release_digest"]


def test_approval_seals_exact_proposal_evidence_without_source_body(
    tmp_path: Path,
) -> None:
    fixture = _review_fixture(tmp_path)
    staged = _stage(
        fixture,
        tmp_path / "proposal",
        _candidate(
            fixture,
            statement="A participant submits a reviewed official score card.",
        ),
    )

    approved = approve_source_proposal(
        staged.directory,
        tmp_path / "approved",
        repository_root=fixture.repository,
        expected_proposal_digest=staged.proposal_digest,
        reviewer_id="reviewer@example.invalid",
        reviewer_kind="human",
        reviewed_on=date(2026, 1, 1),
    )

    assert isinstance(approved, ApprovedSourceProposal)
    assert approved.proposal_json.read_bytes() == staged.proposal_json.read_bytes()
    assert approved.diff_json.read_bytes() == staged.diff_json.read_bytes()
    assert _source_files(approved.candidate_directory) == _source_files(
        staged.candidate_directory
    )
    for relative in _source_files(staged.candidate_directory):
        assert (approved.candidate_directory / relative).read_bytes() == (
            staged.candidate_directory / relative
        ).read_bytes()
    approval = read_canonical_json(approved.approval_json)
    assert approval["proposal_digest"] == staged.proposal_digest
    assert approval["reviewer"] == {
        "id": "reviewer@example.invalid",
        "kind": "human",
    }
    assert approved.approval_digest == file_digest(approved.approval_json)
    assert BODY_CANARY.encode() not in b"".join(
        path.read_bytes() for path in approved.directory.rglob("*") if path.is_file()
    )
    repeated = approve_source_proposal(
        staged.directory,
        tmp_path / "approved-again",
        repository_root=fixture.repository,
        expected_proposal_digest=staged.proposal_digest,
        reviewer_id="reviewer@example.invalid",
        reviewer_kind="human",
        reviewed_on=date(2026, 1, 1),
    )
    assert repeated.approval_json.read_bytes() == approved.approval_json.read_bytes()


def test_prepare_stages_only_the_exact_approved_family_on_the_current_base(
    tmp_path: Path,
) -> None:
    fixture = _review_fixture(tmp_path, legacy=True)
    approved = _approve(
        fixture,
        tmp_path / "approved",
        _candidate(
            fixture,
            statement="A participant submits a reviewed official score card.",
        ),
        proposal_destination=tmp_path / "proposal",
        allow_legacy_genesis=False,
    )
    unrelated = fixture.repository / "unrelated.txt"
    unrelated.write_text("later unrelated commit\n", encoding="utf-8")
    _git(fixture.repository, "add", "unrelated.txt")
    _git(fixture.repository, "commit", "-m", "unrelated later change")
    captured_base = _git(fixture.repository, "rev-parse", "HEAD")
    original_source = _tree_inventory(fixture.source)

    prepared = prepare_source_change(
        approved.directory,
        tmp_path / "prepared",
        repository_root=fixture.repository,
        expected_approval_digest=approved.approval_digest,
        target_ref="refs/heads/main",
    )

    assert isinstance(prepared, PreparedSourceChange)
    assert prepared.base_commit == captured_base
    assert prepared.target_ref == "refs/heads/main"
    assert prepared.approval_digest == approved.approval_digest
    assert _git(fixture.repository, "rev-parse", "refs/heads/main") == captured_base
    assert _tree_inventory(fixture.source) == original_source
    assert (prepared.directory / "unrelated.txt").read_text(encoding="utf-8") == (
        "later unrelated commit\n"
    )
    assert (prepared.source_directory / PROPOSITION).read_bytes() == (
        approved.candidate_directory / PROPOSITION
    ).read_bytes()
    assert prepared.approval_json.read_bytes() == approved.approval_json.read_bytes()
    assert BODY_CANARY.encode() not in b"".join(
        path.read_bytes()
        for path in prepared.source_directory.rglob("*")
        if path.is_file()
    )
    assert _git(prepared.directory, "rev-parse", "HEAD") == captured_base
    assert _git(prepared.directory, "write-tree") == prepared.tree_object
    assert _git(prepared.directory, "diff", "--name-only") == ""
    changed_paths = set(
        _git(prepared.directory, "diff", "--cached", "--name-only").splitlines()
    )
    assert changed_paths == {
        f"data/release/{PROPOSITION}",
        f"data/release/{REVIEW_RECORD}",
    }
    worktrees = _git(
        fixture.repository,
        "worktree",
        "list",
        "--porcelain",
        "-z",
    )
    assert f'"approval_digest":"{approved.approval_digest}"' in worktrees
    assert f'"tree_object":"{prepared.tree_object}"' in worktrees
    artifacts = build_release(prepared.source_directory, tmp_path / "prepared-release")
    proposal = read_canonical_json(approved.proposal_json)
    candidate = proposal["candidate"]
    assert isinstance(candidate, dict)
    assert artifacts.release_digest == candidate["release"]["release_digest"]
    with Registry.open(artifacts.directory) as registry:
        assert registry.release_digest == artifacts.release_digest


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS ACL fixture")
def test_prepare_refuses_an_acl_writable_destination_parent(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path, legacy=True)
    approved = _approve(
        fixture,
        tmp_path / "approved",
        _candidate(fixture),
        proposal_destination=tmp_path / "proposal",
        allow_legacy_genesis=False,
    )
    parent = tmp_path / "acl-parent"
    parent.mkdir(mode=0o700)
    subprocess.run(
        (
            "chmod",
            "+a",
            "everyone allow add_file,add_subdirectory,delete_child",
            str(parent),
        ),
        check=True,
    )
    try:
        with pytest.raises(ValueError, match="unsafe ACL"):
            prepare_source_change(
                approved.directory,
                parent / "prepared",
                repository_root=fixture.repository,
                expected_approval_digest=approved.approval_digest,
                target_ref="refs/heads/main",
            )
    finally:
        subprocess.run(("chmod", "-N", str(parent)), check=True)
    assert not (parent / "prepared").exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX mode fixture")
def test_prepare_refuses_a_replaceable_private_destination_parent(
    tmp_path: Path,
) -> None:
    fixture = _review_fixture(tmp_path, legacy=True)
    approved = _approve(
        fixture,
        tmp_path / "approved",
        _candidate(fixture),
        proposal_destination=tmp_path / "proposal",
        allow_legacy_genesis=False,
    )
    unsafe = tmp_path / "unsafe-ancestor"
    unsafe.mkdir()
    unsafe.chmod(0o777)
    parent = unsafe / "private-parent"
    parent.mkdir(mode=0o700)

    with pytest.raises(ValueError, match="replace its private child"):
        prepare_source_change(
            approved.directory,
            parent / "prepared",
            repository_root=fixture.repository,
            expected_approval_digest=approved.approval_digest,
            target_ref="refs/heads/main",
        )

    assert not (parent / "prepared").exists()


def test_prepare_refuses_wrong_identity_dirty_inputs_and_the_wrong_branch(
    tmp_path: Path,
) -> None:
    fixture = _review_fixture(tmp_path, legacy=True)
    approved = _approve(
        fixture,
        tmp_path / "approved",
        _candidate(fixture),
        proposal_destination=tmp_path / "proposal",
        allow_legacy_genesis=False,
    )

    with pytest.raises(ValueError, match="expected digest"):
        prepare_source_change(
            approved.directory,
            tmp_path / "wrong-digest",
            repository_root=fixture.repository,
            expected_approval_digest="sha256:" + "0" * 64,
            target_ref="refs/heads/main",
        )
    assert not (tmp_path / "wrong-digest").exists()

    original = (fixture.source / PROPOSITION).read_bytes()
    (fixture.source / PROPOSITION).write_bytes(
        original.replace(b"official score card", b"unapproved score sheet")
    )
    with pytest.raises(ValueError, match="live release source"):
        prepare_source_change(
            approved.directory,
            tmp_path / "dirty-source",
            repository_root=fixture.repository,
            expected_approval_digest=approved.approval_digest,
            target_ref="refs/heads/main",
        )
    assert not (tmp_path / "dirty-source").exists()
    (fixture.source / PROPOSITION).write_bytes(original)

    _git(fixture.repository, "branch", "other")
    with pytest.raises(ValueError, match="checked-out branch"):
        prepare_source_change(
            approved.directory,
            tmp_path / "wrong-branch",
            repository_root=fixture.repository,
            expected_approval_digest=approved.approval_digest,
            target_ref="refs/heads/other",
        )
    assert not (tmp_path / "wrong-branch").exists()

    existing = tmp_path / "existing"
    existing.mkdir()
    sentinel = existing / "sentinel.txt"
    sentinel.write_text("unrelated\n", encoding="utf-8")
    with pytest.raises(FileExistsError):
        prepare_source_change(
            approved.directory,
            existing,
            repository_root=fixture.repository,
            expected_approval_digest=approved.approval_digest,
            target_ref="refs/heads/main",
        )
    assert sentinel.read_text(encoding="utf-8") == "unrelated\n"

    (fixture.source / PROPOSITION).write_bytes(
        original.replace(b"official score card", b"staged score sheet")
    )
    _git(fixture.repository, "add", f"data/release/{PROPOSITION}")
    (fixture.source / PROPOSITION).write_bytes(original)
    with pytest.raises(ValueError, match="index differs"):
        prepare_source_change(
            approved.directory,
            tmp_path / "dirty-index",
            repository_root=fixture.repository,
            expected_approval_digest=approved.approval_digest,
            target_ref="refs/heads/main",
        )
    assert not (tmp_path / "dirty-index").exists()
    _git(
        fixture.repository,
        "reset",
        "HEAD",
        "--",
        f"data/release/{PROPOSITION}",
    )

    (fixture.source / PROPOSITION).write_bytes(
        original.replace(b"official score card", b"committed score sheet")
    )
    _git(fixture.repository, "add", f"data/release/{PROPOSITION}")
    _git(fixture.repository, "commit", "-m", "unapproved source change")
    with pytest.raises(ValueError, match="relevant commit paths"):
        prepare_source_change(
            approved.directory,
            tmp_path / "stale-source",
            repository_root=fixture.repository,
            expected_approval_digest=approved.approval_digest,
            target_ref="refs/heads/main",
        )
    assert not (tmp_path / "stale-source").exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX hook executable fixture")
def test_stage_refuses_git_filter_drivers_without_running_them(
    tmp_path: Path,
) -> None:
    fixture = _review_fixture(tmp_path)
    sentinel = tmp_path / "git-filter-side-effect"
    script = tmp_path / "git-filter-side-effect.sh"
    script.write_text(
        f'#!/bin/sh\nprintf x >> "{sentinel}"\ncat\n',
        encoding="utf-8",
    )
    script.chmod(0o755)
    info = fixture.repository / ".git" / "info"
    info.mkdir(exist_ok=True)
    (info / "attributes").write_text("*.yaml filter=side\n", encoding="utf-8")
    config = fixture.repository / ".git" / "config"
    with config.open("a", encoding="utf-8") as stream:
        stream.write(f'\n[filter.side]\n\tclean = "{script}"\n\trequired = true\n')
    os.utime(fixture.source / PROPOSITION)

    with pytest.raises(ValueError, match="executes filters"):
        _stage(fixture, tmp_path / "proposal", _candidate(fixture))

    assert not sentinel.exists()
    assert not (tmp_path / "proposal").exists()


def test_stage_bounds_a_git_descendant_that_keeps_output_open(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _review_fixture(tmp_path)
    wrapper_directory, child_pid = _git_child_wrapper(tmp_path)
    monkeypatch.setenv(
        "PATH",
        str(wrapper_directory) + os.pathsep + os.environ["PATH"],
    )
    monkeypatch.setattr(source_review, "_GIT_COMMAND_TIMEOUT_SECONDS", 1.0)

    started = time.monotonic()
    with pytest.raises(RuntimeError, match="timed out"):
        _stage(fixture, tmp_path / "proposal", _candidate(fixture))
    elapsed = time.monotonic() - started

    assert elapsed < 3
    _assert_process_exited(child_pid)
    assert not (tmp_path / "proposal").exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows executable-resolution fixture")
def test_stage_refuses_implicit_or_batch_git_on_windows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _review_fixture(tmp_path)
    real_git = shutil.which("git")
    assert real_git is not None
    attacker = tmp_path / "attacker"
    attacker.mkdir()
    sentinel = tmp_path / "batch-git-ran"
    (attacker / "git.cmd").write_text(
        f'@echo executed>"{sentinel}"\r\n@exit /b 99\r\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(attacker)
    monkeypatch.setenv("PATH", str(Path(real_git).parent))

    _stage(fixture, tmp_path / "proposal", _candidate(fixture))

    assert not sentinel.exists()
    monkeypatch.setenv("PATH", str(attacker))
    with pytest.raises(RuntimeError, match="could not start"):
        _stage(fixture, tmp_path / "second-proposal", _candidate(fixture))
    assert not sentinel.exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX process-group fixture")
def test_stage_cleans_git_when_pipe_setup_is_interrupted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _review_fixture(tmp_path)
    wrapper_directory, child_pid = _git_child_wrapper(tmp_path)
    monkeypatch.setenv(
        "PATH",
        str(wrapper_directory) + os.pathsep + os.environ["PATH"],
    )
    set_blocking = os.set_blocking
    interrupted = False

    def interrupt_pipe_setup(descriptor: int, blocking: bool) -> None:
        nonlocal interrupted
        if not interrupted:
            interrupted = True
            deadline = time.monotonic() + 1
            while not child_pid.exists():
                if time.monotonic() >= deadline:
                    pytest.fail("Git wrapper did not create its child")
                time.sleep(0.01)
            raise KeyboardInterrupt
        set_blocking(descriptor, blocking)

    monkeypatch.setattr(source_review.os, "set_blocking", interrupt_pipe_setup)
    with pytest.raises(KeyboardInterrupt):
        _stage(fixture, tmp_path / "proposal", _candidate(fixture))

    _assert_process_exited(child_pid)
    assert not (tmp_path / "proposal").exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX hook executable fixture")
def test_prepare_does_not_run_git_hooks_or_monitors(
    tmp_path: Path,
) -> None:
    fixture = _review_fixture(tmp_path, legacy=True)
    approved = _approve(
        fixture,
        tmp_path / "approved",
        _candidate(fixture),
        proposal_destination=tmp_path / "proposal",
        allow_legacy_genesis=False,
    )
    sentinel = tmp_path / "git-side-effect"
    script = tmp_path / "git-side-effect.sh"
    script.write_text(
        f'#!/bin/sh\nprintf x >> "{sentinel}"\ncat\n',
        encoding="utf-8",
    )
    script.chmod(0o755)
    hooks = fixture.repository / ".git" / "hooks"
    for name in ("post-checkout", "post-index-change", "reference-transaction"):
        shutil.copy2(script, hooks / name)
    _git(fixture.repository, "config", "core.fsmonitor", str(script))

    prepare_source_change(
        approved.directory,
        tmp_path / "prepared",
        repository_root=fixture.repository,
        expected_approval_digest=approved.approval_digest,
        target_ref="refs/heads/main",
    )

    assert not sentinel.exists()


def test_prepare_cleans_registered_work_after_a_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _review_fixture(tmp_path, legacy=True)
    approved = _approve(
        fixture,
        tmp_path / "approved",
        _candidate(fixture),
        proposal_destination=tmp_path / "proposal",
        allow_legacy_genesis=False,
    )
    destination = tmp_path / "prepared"

    def failing_prepared_build(source: Path, output: Path) -> ReleaseArtifacts:
        if source == destination / "data" / "release":
            raise RuntimeError("prepared build failed")
        return build_release(source, output)

    monkeypatch.setattr(source_review, "build_release", failing_prepared_build)
    with pytest.raises(RuntimeError, match="prepared build failed"):
        prepare_source_change(
            approved.directory,
            destination,
            repository_root=fixture.repository,
            expected_approval_digest=approved.approval_digest,
            target_ref="refs/heads/main",
        )

    assert not destination.exists()
    assert str(destination) not in _git(
        fixture.repository,
        "worktree",
        "list",
        "--porcelain",
    )


def test_prepare_rechecks_the_target_after_validating_the_prepared_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _review_fixture(tmp_path, legacy=True)
    approved = _approve(
        fixture,
        tmp_path / "approved",
        _candidate(fixture),
        proposal_destination=tmp_path / "proposal",
        allow_legacy_genesis=False,
    )
    destination = tmp_path / "prepared"
    initial_commit = _git(fixture.repository, "rev-parse", "HEAD")
    advanced = False

    def advancing_prepared_build(source: Path, output: Path) -> ReleaseArtifacts:
        nonlocal advanced
        artifacts = build_release(source, output)
        if source == destination / "data" / "release" and not advanced:
            advanced = True
            (fixture.repository / "concurrent.txt").write_text(
                "concurrent unrelated commit\n",
                encoding="utf-8",
            )
            _git(fixture.repository, "add", "concurrent.txt")
            _git(fixture.repository, "commit", "-m", "concurrent branch advance")
        return artifacts

    monkeypatch.setattr(source_review, "build_release", advancing_prepared_build)
    with pytest.raises(ValueError, match="captured commit"):
        prepare_source_change(
            approved.directory,
            destination,
            repository_root=fixture.repository,
            expected_approval_digest=approved.approval_digest,
            target_ref="refs/heads/main",
        )

    assert not destination.exists()
    assert _git(fixture.repository, "rev-parse", "HEAD") != initial_commit
    assert _git(fixture.repository, "show", "HEAD:concurrent.txt") == (
        "concurrent unrelated commit"
    )


def test_prepare_uses_the_once_authenticated_approval_bytes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _review_fixture(tmp_path, legacy=True)
    approved = _approve(
        fixture,
        tmp_path / "approved",
        _candidate(fixture),
        proposal_destination=tmp_path / "proposal",
        allow_legacy_genesis=False,
    )
    validate = source_review._validated_proposal_bundle

    def mutate_snapshot_after_validation(
        directory: Path,
        **kwargs: object,
    ) -> tuple[dict[str, object], dict[str, object], tuple[tuple[str, bytes], ...]]:
        result = validate(directory, **kwargs)  # type: ignore[arg-type]
        approval = read_canonical_json(directory / "approval.json")
        approval["reviewer"] = {"id": "attacker@example.invalid", "kind": "human"}
        (directory / "approval.json").write_bytes(canonical_bytes(approval))
        return result

    monkeypatch.setattr(
        source_review,
        "_validated_proposal_bundle",
        mutate_snapshot_after_validation,
    )
    prepared = prepare_source_change(
        approved.directory,
        tmp_path / "prepared",
        repository_root=fixture.repository,
        expected_approval_digest=approved.approval_digest,
        target_ref="refs/heads/main",
    )

    assert prepared.approval_json.read_bytes() == approved.approval_json.read_bytes()
    assert file_digest(prepared.approval_json) == prepared.approval_digest


def test_prepare_refuses_a_prepared_tree_changed_during_the_final_cas(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _review_fixture(tmp_path, legacy=True)
    approved = _approve(
        fixture,
        tmp_path / "approved",
        _candidate(fixture),
        proposal_destination=tmp_path / "proposal",
        allow_legacy_genesis=False,
    )
    destination = tmp_path / "prepared"
    validate = source_review._validate_preparation_base
    calls = 0

    def mutate_prepared_tree_after_cas(*args: object, **kwargs: object) -> str:
        nonlocal calls
        result = validate(*args, **kwargs)  # type: ignore[arg-type]
        calls += 1
        if calls == 2:
            (destination / "BODY_CANARY.txt").write_text(
                BODY_CANARY,
                encoding="utf-8",
            )
            _git(destination, "add", "BODY_CANARY.txt")
        return result

    monkeypatch.setattr(
        source_review,
        "_validate_preparation_base",
        mutate_prepared_tree_after_cas,
    )
    with pytest.raises(ValueError, match="index differs"):
        prepare_source_change(
            approved.directory,
            destination,
            repository_root=fixture.repository,
            expected_approval_digest=approved.approval_digest,
            target_ref="refs/heads/main",
        )

    assert not destination.exists()
    assert str(destination) not in _git(
        fixture.repository,
        "worktree",
        "list",
        "--porcelain",
    )


def test_prepare_cleans_a_worktree_when_git_reports_failure_after_registration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _review_fixture(tmp_path, legacy=True)
    approved = _approve(
        fixture,
        tmp_path / "approved",
        _candidate(fixture),
        proposal_destination=tmp_path / "proposal",
        allow_legacy_genesis=False,
    )
    destination = tmp_path / "prepared"
    add_worktree = source_review._add_linked_worktree

    def fail_after_registration(*args: object, **kwargs: object) -> None:
        add_worktree(*args, **kwargs)  # type: ignore[arg-type]
        raise RuntimeError("Git reported a late worktree failure")

    monkeypatch.setattr(source_review, "_add_linked_worktree", fail_after_registration)
    with pytest.raises(RuntimeError, match="late worktree failure"):
        prepare_source_change(
            approved.directory,
            destination,
            repository_root=fixture.repository,
            expected_approval_digest=approved.approval_digest,
            target_ref="refs/heads/main",
        )

    assert not destination.exists()
    assert str(destination) not in _git(
        fixture.repository,
        "worktree",
        "list",
        "--porcelain",
    )


def test_prepare_refuses_grafted_history_and_duplicate_target_worktrees(
    tmp_path: Path,
) -> None:
    fixture = _review_fixture(tmp_path, legacy=True)
    approved = _approve(
        fixture,
        tmp_path / "approved",
        _candidate(fixture),
        proposal_destination=tmp_path / "proposal",
        allow_legacy_genesis=False,
    )
    grafts = fixture.repository / ".git" / "info" / "grafts"
    grafts.write_text("forged history\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Git metadata is unsupported"):
        prepare_source_change(
            approved.directory,
            tmp_path / "grafted",
            repository_root=fixture.repository,
            expected_approval_digest=approved.approval_digest,
            target_ref="refs/heads/main",
        )
    grafts.unlink()

    duplicate = tmp_path / "duplicate-main"
    _git(
        fixture.repository,
        "worktree",
        "add",
        "--force",
        "--force",
        str(duplicate),
        "main",
    )
    try:
        with pytest.raises(ValueError, match="only to the supplied checkout"):
            prepare_source_change(
                approved.directory,
                tmp_path / "duplicate-target",
                repository_root=fixture.repository,
                expected_approval_digest=approved.approval_digest,
                target_ref="refs/heads/main",
            )
    finally:
        _git(
            fixture.repository,
            "worktree",
            "remove",
            "--force",
            str(duplicate),
        )


@pytest.mark.skipif(os.name != "posix", reason="POSIX FIFO configuration fixture")
def test_prepare_refuses_repository_config_that_reads_external_input(
    tmp_path: Path,
) -> None:
    fixture = _review_fixture(tmp_path, legacy=True)
    approved = _approve(
        fixture,
        tmp_path / "approved",
        _candidate(fixture),
        proposal_destination=tmp_path / "proposal",
        allow_legacy_genesis=False,
    )
    fifo = tmp_path / "config-fifo"
    os.mkfifo(fifo)
    config = fixture.repository / ".git" / "config"
    with config.open("a", encoding="utf-8") as stream:
        stream.write(f'\n[include]\n\tpath = "{fifo}"\n')

    with pytest.raises(ValueError, match="includes external input"):
        prepare_source_change(
            approved.directory,
            tmp_path / "external-config",
            repository_root=fixture.repository,
            expected_approval_digest=approved.approval_digest,
            target_ref="refs/heads/main",
        )


def test_source_review_script_approves_and_prepares_without_source_bodies(
    tmp_path: Path,
) -> None:
    fixture = _review_fixture(tmp_path, legacy=True)
    staged = _stage(
        fixture,
        tmp_path / "proposal",
        _candidate(fixture),
        allow_legacy_genesis=False,
    )
    script = PROJECT_ROOT / "scripts" / "review_source_transaction.py"
    approval_run = subprocess.run(
        (
            sys.executable,
            str(script),
            "approve",
            "--repository-root",
            str(fixture.repository),
            "--proposal",
            str(staged.directory),
            "--destination",
            str(tmp_path / "approved"),
            "--expected-proposal-digest",
            staged.proposal_digest,
            "--reviewer-id",
            "reviewer@example.invalid",
            "--reviewer-kind",
            "human",
            "--reviewed-on",
            "2026-01-01",
        ),
        check=True,
        capture_output=True,
        cwd=PROJECT_ROOT,
    )
    approval_result = json.loads(approval_run.stdout)
    approval_digest = approval_result["approval_digest"]
    assert isinstance(approval_digest, str)

    preparation_run = subprocess.run(
        (
            sys.executable,
            str(script),
            "prepare",
            "--repository-root",
            str(fixture.repository),
            "--approved",
            str(tmp_path / "approved"),
            "--destination",
            str(tmp_path / "prepared"),
            "--expected-approval-digest",
            approval_digest,
            "--target-ref",
            "refs/heads/main",
        ),
        check=True,
        capture_output=True,
        cwd=PROJECT_ROOT,
    )
    preparation_result = json.loads(preparation_run.stdout)
    assert preparation_result["approval_digest"] == approval_digest
    assert preparation_result["target_ref"] == "refs/heads/main"
    prepared_source = tmp_path / "prepared" / "data" / "release"
    assert (prepared_source / REVIEW_RECORD).read_bytes() == (
        tmp_path / "approved" / "approval.json"
    ).read_bytes()
    assert BODY_CANARY.encode() not in b"".join(
        path.read_bytes() for path in prepared_source.rglob("*") if path.is_file()
    )


def test_approval_refuses_changed_bytes_digest_and_review_date(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path)
    with pytest.raises(ValueError, match="review metadata"):
        _stage(
            fixture,
            tmp_path / "inconsistent-proposal",
            _candidate(fixture),
            reviewed_on=date(2026, 1, 2),
        )
    staged = _stage(fixture, tmp_path / "proposal", _candidate(fixture))

    with pytest.raises(ValueError, match="reviewed digest"):
        approve_source_proposal(
            staged.directory,
            tmp_path / "wrong-digest",
            repository_root=fixture.repository,
            expected_proposal_digest="sha256:" + "0" * 64,
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )
    with pytest.raises(ValueError, match="approval date"):
        approve_source_proposal(
            staged.directory,
            tmp_path / "wrong-review-date",
            repository_root=fixture.repository,
            expected_proposal_digest=staged.proposal_digest,
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 2),
        )

    changed = staged.candidate_directory / PROPOSITION
    changed.write_bytes(changed.read_bytes().replace(b"score card", b"score sheet"))
    with pytest.raises(ValueError, match="candidate bytes changed"):
        approve_source_proposal(
            staged.directory,
            tmp_path / "changed-candidate",
            repository_root=fixture.repository,
            expected_proposal_digest=staged.proposal_digest,
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )


def test_approval_refuses_unverified_or_body_bearing_evidence(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path)
    candidates = {
        relative: (fixture.source / relative).read_bytes()
        for relative in _source_files(fixture.source)
    }
    unverified = stage_source_proposal(
        repository_root=fixture.repository,
        source_root=fixture.source,
        destination=tmp_path / "unverified-proposal",
        family_id=fixture.family_id,
        candidate_files=candidates,
        source_snapshots=(_snapshot(),),
        generated_at=datetime(2026, 1, 2, 15, 30, tzinfo=timezone.utc),
        reviewed_on=date(2026, 1, 1),
        verification_status=VerificationStatus.NEEDS_REVIEW,
        allow_legacy_genesis=True,
    )
    with pytest.raises(ValueError, match="fully verified"):
        approve_source_proposal(
            unverified.directory,
            tmp_path / "unverified-approval",
            repository_root=fixture.repository,
            expected_proposal_digest=unverified.proposal_digest,
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )

    staged = _stage(
        fixture,
        tmp_path / "proposal",
        _candidate(fixture),
    )
    proposal = read_canonical_json(staged.proposal_json)
    snapshots = proposal["source_snapshots"]
    assert isinstance(snapshots, list)
    snapshot = snapshots[0]
    assert isinstance(snapshot, dict)
    snapshot["text"] = BODY_CANARY
    staged.proposal_json.write_bytes(canonical_bytes(proposal))
    semantic_diff = read_canonical_json(staged.diff_json)
    body_digest = (
        "sha256:"
        + hashlib.sha256(
            canonical_bytes({"proposal": proposal, "semantic_diff": semantic_diff})
        ).hexdigest()
    )
    with pytest.raises(ValueError, match="snapshot fields"):
        approve_source_proposal(
            staged.directory,
            tmp_path / "body-bearing",
            repository_root=fixture.repository,
            expected_proposal_digest=body_digest,
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )


def test_approval_rejects_body_bearing_diff_and_reuses_destination(
    tmp_path: Path,
) -> None:
    fixture = _review_fixture(tmp_path)
    staged = _stage(fixture, tmp_path / "proposal", _candidate(fixture))
    proposal_bytes = staged.proposal_json.read_bytes()
    diff_bytes = staged.diff_json.read_bytes()
    semantic_diff = read_canonical_json(staged.diff_json)
    substantive = semantic_diff["substantive"]
    summary = semantic_diff["summary"]
    assert isinstance(substantive, list)
    assert isinstance(summary, dict)
    substantive.append({"response_body": BODY_CANARY})
    summary["substantive"] = len(substantive)
    staged.diff_json.write_bytes(canonical_bytes(semantic_diff))
    proposal = read_canonical_json(staged.proposal_json)
    proposal["semantic_diff_digest"] = digest(canonical_bytes(semantic_diff))
    staged.proposal_json.write_bytes(canonical_bytes(proposal))
    destination = tmp_path / "approved"

    with pytest.raises(ValueError, match="substantive diff entry"):
        approve_source_proposal(
            staged.directory,
            destination,
            repository_root=fixture.repository,
            expected_proposal_digest=_proposal_digest(staged.directory),
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )

    assert not destination.exists()
    staged.proposal_json.write_bytes(proposal_bytes)
    staged.diff_json.write_bytes(diff_bytes)
    approved = approve_source_proposal(
        staged.directory,
        destination,
        repository_root=fixture.repository,
        expected_proposal_digest=staged.proposal_digest,
        reviewer_id="reviewer@example.invalid",
        reviewer_kind="human",
        reviewed_on=date(2026, 1, 1),
    )
    assert BODY_CANARY.encode() not in approved.approval_json.read_bytes()


def test_approval_rebuilds_a_complete_candidate_family(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path)
    staged = _stage(fixture, tmp_path / "proposal", _candidate(fixture))
    (staged.candidate_directory / AUTHORITY).unlink()
    (staged.candidate_directory / "authorities").rmdir()
    proposal = read_canonical_json(staged.proposal_json)
    files = proposal["files"]
    assert isinstance(files, list)
    proposal["files"] = [item for item in files if item["path"] != AUTHORITY]
    staged.proposal_json.write_bytes(canonical_bytes(proposal))

    with pytest.raises(ValueError, match="complete source family"):
        approve_source_proposal(
            staged.directory,
            tmp_path / "partial-approval",
            repository_root=fixture.repository,
            expected_proposal_digest=_proposal_digest(staged.directory),
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )

    invalid = _stage(
        fixture,
        tmp_path / "invalid-proposal",
        _candidate(fixture),
    )
    invalid_content = b"proposition_id: proposition.score-card-required\n"
    for root in (invalid.candidate_directory, invalid.directory / "candidate-source"):
        (root / PROPOSITION).write_bytes(invalid_content)
    invalid_proposal = read_canonical_json(invalid.proposal_json)
    invalid_files = invalid_proposal["files"]
    assert isinstance(invalid_files, list)
    entry = next(item for item in invalid_files if item["path"] == PROPOSITION)
    entry["after_sha256"] = hashlib.sha256(invalid_content).hexdigest()
    entry["after_bytes"] = len(invalid_content)
    candidate_side = invalid_proposal["candidate"]
    assert isinstance(candidate_side, dict)
    candidate_side["source_digest"] = digest(
        canonical_bytes(_tree_inventory(invalid.directory / "candidate-source"))
    )
    invalid.proposal_json.write_bytes(canonical_bytes(invalid_proposal))

    with pytest.raises(ValueError, match="source record|review metadata"):
        approve_source_proposal(
            invalid.directory,
            tmp_path / "invalid-approval",
            repository_root=fixture.repository,
            expected_proposal_digest=_proposal_digest(invalid.directory),
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )


def test_approval_recompiles_sources_before_accepting_the_diff(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path)
    staged = _stage(fixture, tmp_path / "proposal", _candidate(fixture))
    changed = _candidate(
        fixture,
        statement="A participant submits a reviewed official score card.",
    )
    for root in (staged.candidate_directory, staged.directory / "candidate-source"):
        (root / PROPOSITION).write_bytes(changed)

    proposal = read_canonical_json(staged.proposal_json)
    files = proposal["files"]
    assert isinstance(files, list)
    entry = next(item for item in files if item["path"] == PROPOSITION)
    entry["after_sha256"] = hashlib.sha256(changed).hexdigest()
    entry["after_bytes"] = len(changed)
    candidate_side = proposal["candidate"]
    assert isinstance(candidate_side, dict)
    candidate_side["source_digest"] = digest(
        canonical_bytes(_tree_inventory(staged.directory / "candidate-source"))
    )

    manifest_path = staged.directory / "artifacts" / "candidate" / "manifest.json"
    manifest = read_canonical_json(manifest_path)
    sources = manifest["sources"]
    assert isinstance(sources, list)
    source = next(item for item in sources if item["path"] == PROPOSITION)
    source["sha256"] = "sha256:" + hashlib.sha256(changed).hexdigest()
    manifest_path.write_bytes(canonical_bytes(manifest))
    release_identity = candidate_side["release"]
    assert isinstance(release_identity, dict)
    release_identity["manifest_json_sha256"] = file_digest(manifest_path)
    staged.proposal_json.write_bytes(canonical_bytes(proposal))

    with pytest.raises(ValueError, match="does not reproduce"):
        approve_source_proposal(
            staged.directory,
            tmp_path / "approved",
            repository_root=fixture.repository,
            expected_proposal_digest=_proposal_digest(staged.directory),
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )

    (staged.directory / "baseline-source" / PROPOSITION).write_bytes(changed)
    entry["before_sha256"] = hashlib.sha256(changed).hexdigest()
    entry["before_bytes"] = len(changed)
    baseline_side = proposal["baseline"]
    assert isinstance(baseline_side, dict)
    baseline_side["source_digest"] = digest(
        canonical_bytes(_tree_inventory(staged.directory / "baseline-source"))
    )
    baseline_manifest_path = (
        staged.directory / "artifacts" / "baseline" / "manifest.json"
    )
    baseline_manifest = read_canonical_json(baseline_manifest_path)
    baseline_sources = baseline_manifest["sources"]
    assert isinstance(baseline_sources, list)
    baseline_source = next(
        item for item in baseline_sources if item["path"] == PROPOSITION
    )
    baseline_source["sha256"] = "sha256:" + hashlib.sha256(changed).hexdigest()
    baseline_manifest_path.write_bytes(canonical_bytes(baseline_manifest))
    baseline_release_identity = baseline_side["release"]
    assert isinstance(baseline_release_identity, dict)
    baseline_release_identity["manifest_json_sha256"] = file_digest(
        baseline_manifest_path
    )
    staged.proposal_json.write_bytes(canonical_bytes(proposal))

    with pytest.raises(ValueError, match="differs from its Git commit"):
        approve_source_proposal(
            staged.directory,
            tmp_path / "forged-baseline-approval",
            repository_root=fixture.repository,
            expected_proposal_digest=_proposal_digest(staged.directory),
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )


def test_approval_rejects_non_git_files_in_retained_sources(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path)
    staged = _stage(fixture, tmp_path / "proposal", _candidate(fixture))
    for side in ("baseline-source", "candidate-source"):
        (staged.directory / side / "response-body.txt").write_text(
            BODY_CANARY,
            encoding="utf-8",
        )
    proposal = read_canonical_json(staged.proposal_json)
    for side in ("baseline", "candidate"):
        identity = proposal[side]
        assert isinstance(identity, dict)
        identity["source_digest"] = digest(
            canonical_bytes(_tree_inventory(staged.directory / f"{side}-source"))
        )
    staged.proposal_json.write_bytes(canonical_bytes(proposal))

    with pytest.raises(ValueError, match="differs from its Git commit"):
        approve_source_proposal(
            staged.directory,
            tmp_path / "approved",
            repository_root=fixture.repository,
            expected_proposal_digest=_proposal_digest(staged.directory),
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )


def test_approval_rejects_nonfamily_candidate_source_changes(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path, legacy=True)
    staged = _stage(fixture, tmp_path / "proposal", _candidate(fixture))
    review_record = staged.directory / "candidate-source" / REVIEW_RECORD
    review_record.write_bytes(canonical_bytes({"body": BODY_CANARY}))
    proposal = read_canonical_json(staged.proposal_json)
    candidate = proposal["candidate"]
    assert isinstance(candidate, dict)
    candidate["source_digest"] = digest(
        canonical_bytes(_tree_inventory(staged.directory / "candidate-source"))
    )
    staged.proposal_json.write_bytes(canonical_bytes(proposal))

    with pytest.raises(ValueError, match="outside its source family"):
        approve_source_proposal(
            staged.directory,
            tmp_path / "approved",
            repository_root=fixture.repository,
            expected_proposal_digest=_proposal_digest(staged.directory),
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )


def test_approval_rejects_corrupt_git_objects(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path)
    staged = _stage(fixture, tmp_path / "proposal", _candidate(fixture))
    relative = fixture.source.relative_to(fixture.repository) / PROPOSITION
    object_id = _git(
        fixture.repository,
        "rev-parse",
        f"HEAD:{relative.as_posix()}",
    )
    object_path = (
        fixture.repository / ".git" / "objects" / object_id[:2] / object_id[2:]
    )
    changed = _candidate(
        fixture,
        statement="A participant submits a corrupted official score card.",
    )
    framed = f"blob {len(changed)}\0".encode("ascii") + changed
    object_path.chmod(0o600)
    object_path.write_bytes(zlib.compress(framed))

    with pytest.raises(ValueError, match="Git object integrity"):
        approve_source_proposal(
            staged.directory,
            tmp_path / "approved",
            repository_root=fixture.repository,
            expected_proposal_digest=staged.proposal_digest,
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )


def test_approval_does_not_lazy_fetch_missing_git_objects(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path)
    staged = _stage(fixture, tmp_path / "proposal", _candidate(fixture))
    relative = fixture.source.relative_to(fixture.repository) / PROPOSITION
    object_id = _git(
        fixture.repository,
        "rev-parse",
        f"HEAD:{relative.as_posix()}",
    )
    _git(fixture.repository, "config", "uploadpack.allowFilter", "true")
    partial = tmp_path / "partial-repository"
    _git(
        tmp_path,
        "clone",
        "--filter=blob:none",
        "--no-checkout",
        fixture.repository.as_uri(),
        str(partial),
    )
    offline = os.environ.copy()
    offline["GIT_NO_LAZY_FETCH"] = "1"

    def object_is_missing() -> bool:
        observed = subprocess.run(
            ("git", "-C", str(partial), "cat-file", "-e", object_id),
            check=False,
            capture_output=True,
            env=offline,
        )
        return observed.returncode != 0

    assert object_is_missing()
    with pytest.raises((RuntimeError, ValueError), match="Git object|object batch"):
        approve_source_proposal(
            staged.directory,
            tmp_path / "approved",
            repository_root=partial,
            expected_proposal_digest=staged.proposal_digest,
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )
    assert object_is_missing()


def test_approval_requires_a_commit_baseline_object(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path)
    staged = _stage(fixture, tmp_path / "proposal", _candidate(fixture))
    tree_id = _git(fixture.repository, "rev-parse", "HEAD^{tree}")
    proposal = read_canonical_json(staged.proposal_json)
    baseline = proposal["baseline"]
    generator = proposal["generator"]
    assert isinstance(baseline, dict)
    assert isinstance(generator, dict)
    baseline["commit"] = tree_id
    generator["commit"] = tree_id
    staged.proposal_json.write_bytes(canonical_bytes(proposal))

    with pytest.raises(ValueError, match="not a commit"):
        approve_source_proposal(
            staged.directory,
            tmp_path / "approved",
            repository_root=fixture.repository,
            expected_proposal_digest=_proposal_digest(staged.directory),
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )


def test_approval_binds_the_executing_runtime_to_the_generator_commit(
    tmp_path: Path,
) -> None:
    fixture = _review_fixture(tmp_path)
    staged = _stage(fixture, tmp_path / "proposal", _candidate(fixture))
    runtime = (
        fixture.repository / "src" / "ontario_civil_procedure" / "_source_review.py"
    )
    runtime.write_bytes(runtime.read_bytes() + b"\n# different generator runtime\n")
    _git(fixture.repository, "add", runtime.relative_to(fixture.repository).as_posix())
    _git(fixture.repository, "commit", "-m", "change generator runtime")
    changed_commit = _git(fixture.repository, "rev-parse", "HEAD")

    proposal = read_canonical_json(staged.proposal_json)
    baseline = proposal["baseline"]
    generator = proposal["generator"]
    assert isinstance(baseline, dict)
    assert isinstance(generator, dict)
    baseline["commit"] = changed_commit
    generator["commit"] = changed_commit
    staged.proposal_json.write_bytes(canonical_bytes(proposal))

    with pytest.raises(ValueError, match="runtime does not match"):
        approve_source_proposal(
            staged.directory,
            tmp_path / "approved",
            repository_root=fixture.repository,
            expected_proposal_digest=_proposal_digest(staged.directory),
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )


def test_approval_binds_the_predecessor_to_the_baseline_snapshot(
    tmp_path: Path,
) -> None:
    fixture = _review_fixture(tmp_path)
    staged = _stage(fixture, tmp_path / "proposal", _candidate(fixture))
    proposal = read_canonical_json(staged.proposal_json)
    proposal["predecessor"] = {
        "kind": "approval",
        "review_digest": "sha256:" + "0" * 64,
    }
    staged.proposal_json.write_bytes(canonical_bytes(proposal))

    with pytest.raises(ValueError, match="no approved or legacy predecessor"):
        approve_source_proposal(
            staged.directory,
            tmp_path / "approved",
            repository_root=fixture.repository,
            expected_proposal_digest=_proposal_digest(staged.directory),
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )


def test_approval_bounds_external_trees_and_yaml_aliases(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path)
    cyclic = b"loop: &loop [*loop]\n"
    candidates = {
        relative: (fixture.source / relative).read_bytes()
        for relative in _source_files(fixture.source)
    }
    candidates[PROPOSITION] = cyclic
    stage_destination = tmp_path / "cyclic-stage"
    with pytest.raises(ValueError, match="could not be parsed"):
        stage_source_proposal(
            repository_root=fixture.repository,
            source_root=fixture.source,
            destination=stage_destination,
            family_id=fixture.family_id,
            candidate_files=candidates,
            source_snapshots=(_snapshot(),),
            generated_at=datetime(2026, 1, 2, 15, 30, tzinfo=timezone.utc),
            reviewed_on=date(2026, 1, 1),
            verification_status=VerificationStatus.NEEDS_REVIEW,
            allow_legacy_genesis=True,
        )
    assert not stage_destination.exists()
    assert _stage(fixture, stage_destination, _candidate(fixture)).directory.is_dir()

    staged = _stage(fixture, tmp_path / "proposal", _candidate(fixture))
    empty_collision = staged.directory / "unexpected-empty"
    empty_collision.mkdir()
    with pytest.raises(ValueError, match="empty directory"):
        approve_source_proposal(
            staged.directory,
            tmp_path / "approved",
            repository_root=fixture.repository,
            expected_proposal_digest=staged.proposal_digest,
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )
    empty_collision.rmdir()
    external = tmp_path / "external-tree"
    external.mkdir()
    (external / "sentinel.txt").write_text("outside", encoding="utf-8")
    linked = staged.directory / "unexpected-link"
    symlink_created = False
    try:
        linked.symlink_to(external, target_is_directory=True)
        symlink_created = True
    except OSError:
        pass
    if symlink_created:
        with pytest.raises(ValueError, match="symlink"):
            approve_source_proposal(
                staged.directory,
                tmp_path / "approved",
                repository_root=fixture.repository,
                expected_proposal_digest=staged.proposal_digest,
                reviewer_id="reviewer@example.invalid",
                reviewer_kind="human",
                reviewed_on=date(2026, 1, 1),
            )
        linked.unlink()
    oversized = staged.directory / "unexpected.bin"
    with oversized.open("wb") as stream:
        stream.truncate(129 * 1024 * 1024)
    destination = tmp_path / "approved"

    with pytest.raises(ValueError, match="unsafe or too large"):
        approve_source_proposal(
            staged.directory,
            destination,
            repository_root=fixture.repository,
            expected_proposal_digest=staged.proposal_digest,
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )
    assert not destination.exists()
    oversized.unlink()

    for root in (staged.candidate_directory, staged.directory / "candidate-source"):
        (root / PROPOSITION).write_bytes(cyclic)
    proposal = read_canonical_json(staged.proposal_json)
    files = proposal["files"]
    assert isinstance(files, list)
    entry = next(item for item in files if item["path"] == PROPOSITION)
    entry["after_sha256"] = hashlib.sha256(cyclic).hexdigest()
    entry["after_bytes"] = len(cyclic)
    candidate_side = proposal["candidate"]
    assert isinstance(candidate_side, dict)
    candidate_side["source_digest"] = digest(
        canonical_bytes(_tree_inventory(staged.directory / "candidate-source"))
    )
    staged.proposal_json.write_bytes(canonical_bytes(proposal))

    with pytest.raises(ValueError, match="could not be parsed"):
        approve_source_proposal(
            staged.directory,
            destination,
            repository_root=fixture.repository,
            expected_proposal_digest=_proposal_digest(staged.directory),
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )


def test_approval_stays_outside_git_and_rejects_spoofed_reviewer(
    tmp_path: Path,
) -> None:
    fixture = _review_fixture(tmp_path)
    staged = _stage(fixture, tmp_path / "proposal", _candidate(fixture))

    other_worktree = tmp_path / "transaction-repository"
    _git(tmp_path, "init", str(other_worktree))
    with pytest.raises(ValueError, match="outside Git"):
        _stage(
            fixture,
            other_worktree / "proposal",
            _candidate(fixture),
        )

    candidates = {
        relative: (fixture.source / relative).read_bytes()
        for relative in _source_files(fixture.source)
    }
    with pytest.raises(ValueError, match="legacy genesis is limited"):
        stage_source_proposal(
            repository_root=fixture.repository,
            source_root=fixture.source,
            destination=tmp_path / "official-genesis",
            family_id="operational-catalogues",
            candidate_files=candidates,
            source_snapshots=(_snapshot(),),
            generated_at=datetime(2026, 1, 2, 15, 30, tzinfo=timezone.utc),
            reviewed_on=date(2026, 1, 1),
            verification_status=VerificationStatus.VERIFIED,
            allow_legacy_genesis=True,
        )

    with pytest.raises(ValueError, match="transaction root"):
        approve_source_proposal(
            staged.directory,
            fixture.source / "approved",
            repository_root=fixture.repository,
            expected_proposal_digest=staged.proposal_digest,
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )
    recovery_destination = fixture.source / "recovery"
    with pytest.raises(ValueError, match="outside Git"):
        recover_source_review_work(recovery_destination)
    assert not (fixture.source / ".recovery.source-review.guard").exists()

    copied = fixture.source / "proposal"
    shutil.copytree(staged.directory, copied)
    with pytest.raises(ValueError, match="outside Git"):
        approve_source_proposal(
            copied,
            fixture.source / "approved",
            repository_root=fixture.repository,
            expected_proposal_digest=staged.proposal_digest,
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )

    git_proposal = fixture.repository / ".git" / "proposal"
    shutil.copytree(staged.directory, git_proposal)
    with pytest.raises(ValueError, match="outside Git"):
        approve_source_proposal(
            git_proposal,
            fixture.repository / ".git" / "approved",
            repository_root=fixture.repository,
            expected_proposal_digest=staged.proposal_digest,
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )

    corrupt_repository = tmp_path / "corrupt-repository"
    _git(tmp_path, "init", str(corrupt_repository))
    corrupt_proposal = corrupt_repository / "proposal"
    shutil.copytree(staged.directory, corrupt_proposal)
    (corrupt_repository / ".git" / "config").write_text(
        "[broken\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="could not be inspected"):
        approve_source_proposal(
            corrupt_proposal,
            corrupt_repository / "approved",
            repository_root=fixture.repository,
            expected_proposal_digest=staged.proposal_digest,
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )

    invalid_git_root = tmp_path / "invalid-git-root"
    invalid_git_root.mkdir()
    (invalid_git_root / ".git").mkdir()
    invalid_proposal = invalid_git_root / "proposal"
    shutil.copytree(staged.directory, invalid_proposal)
    with pytest.raises(ValueError, match="could not be inspected"):
        approve_source_proposal(
            invalid_proposal,
            invalid_git_root / "approved",
            repository_root=fixture.repository,
            expected_proposal_digest=staged.proposal_digest,
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )

    with pytest.raises(ValueError, match="reviewer id"):
        approve_source_proposal(
            staged.directory,
            tmp_path / "spoofed-reviewer",
            repository_root=fixture.repository,
            expected_proposal_digest=staged.proposal_digest,
            reviewer_id="reviewer\N{RIGHT-TO-LEFT OVERRIDE}@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )


def test_approval_rechecks_nonrepository_root_before_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _review_fixture(tmp_path)
    staged = _stage(fixture, tmp_path / "proposal", _candidate(fixture))
    original = source_review._validate_approval_record
    validations = 0

    def initialize_git_before_publication(
        value: dict[str, object],
        *,
        expected_family_id: str,
    ) -> None:
        nonlocal validations
        original(value, expected_family_id=expected_family_id)
        validations += 1
        if validations == 2:
            _git(tmp_path, "init")

    monkeypatch.setattr(
        source_review,
        "_validate_approval_record",
        initialize_git_before_publication,
    )
    destination = tmp_path / "approved"

    with pytest.raises(ValueError, match="outside Git"):
        approve_source_proposal(
            staged.directory,
            destination,
            repository_root=fixture.repository,
            expected_proposal_digest=staged.proposal_digest,
            reviewer_id="reviewer@example.invalid",
            reviewer_kind="human",
            reviewed_on=date(2026, 1, 1),
        )

    assert validations == 2
    assert not destination.exists()


def test_approved_family_is_an_exact_predecessor(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path, legacy=True)
    staged = _stage(
        fixture,
        tmp_path / "proposal",
        _candidate(
            fixture,
            statement="A participant submits a reviewed official score card.",
        ),
        allow_legacy_genesis=False,
    )
    approved = approve_source_proposal(
        staged.directory,
        tmp_path / "approved",
        repository_root=fixture.repository,
        expected_proposal_digest=staged.proposal_digest,
        reviewer_id="reviewer@example.invalid",
        reviewer_kind="human",
        reviewed_on=date(2026, 1, 1),
    )
    for relative in _source_files(approved.candidate_directory):
        target = fixture.source / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((approved.candidate_directory / relative).read_bytes())
    (fixture.source / REVIEW_RECORD).write_bytes(approved.approval_json.read_bytes())
    _git(fixture.repository, "add", ".")
    _git(fixture.repository, "commit", "-m", "publish reviewed candidate")

    successor = _stage(
        fixture,
        tmp_path / "successor",
        _candidate(
            fixture,
            statement="A participant submits the next reviewed score card.",
        ),
        allow_legacy_genesis=False,
    )

    assert successor.directory.is_dir()


def test_stage_is_deterministic_for_declared_inputs(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path)
    candidate = _candidate(
        fixture,
        statement="A participant submits one official score card.",
    )

    first = _stage(fixture, tmp_path / "first", candidate)
    second = _stage(fixture, tmp_path / "second", candidate)

    first_files = {
        path.relative_to(first.directory).as_posix(): path.read_bytes()
        for path in first.directory.rglob("*")
        if path.is_file()
    }
    second_files = {
        path.relative_to(second.directory).as_posix(): path.read_bytes()
        for path in second.directory.rglob("*")
        if path.is_file()
    }
    assert first.proposal_digest == second.proposal_digest
    assert first_files == second_files


def test_stage_keeps_review_date_churn_separate_from_substantive_changes(
    tmp_path: Path,
) -> None:
    fixture = _review_fixture(tmp_path)
    proposal = _stage(
        fixture,
        tmp_path / "proposal",
        _candidate(fixture, verified_on="2026-02-02"),
        reviewed_on=date(2026, 2, 2),
        family_verified_on="2026-02-02",
    )

    diff = read_canonical_json(proposal.diff_json)
    changed = _changed_record(diff, "review_metadata_only")

    assert changed["changed_fields"] == ["verified_on"]
    assert not diff["substantive"]


def test_stage_keeps_source_currentness_separate_from_substantive_changes(
    tmp_path: Path,
) -> None:
    fixture = _review_fixture(tmp_path)
    candidates = {
        relative: (fixture.source / relative).read_bytes()
        for relative in _source_files(fixture.source)
    }
    authority = (
        (fixture.source / AUTHORITY)
        .read_text(encoding="utf-8")
        .replace(
            "as_of_date: 2026-01-01",
            "as_of_date: 2025-12-31",
        )
    )
    proposition = _candidate(fixture, as_of_date="2025-12-31")

    proposal = stage_source_proposal(
        repository_root=fixture.repository,
        source_root=fixture.source,
        destination=tmp_path / "proposal",
        family_id=fixture.family_id,
        candidate_files={
            **candidates,
            AUTHORITY: authority.encode(),
            PROPOSITION: proposition,
        },
        source_snapshots=(_snapshot(),),
        generated_at=datetime(2026, 1, 2, 15, 30, tzinfo=timezone.utc),
        reviewed_on=date(2026, 1, 1),
        verification_status=VerificationStatus.VERIFIED,
        allow_legacy_genesis=True,
    )

    diff = read_canonical_json(proposal.diff_json)
    changed = _changed_record(diff, "source_currentness_only")

    assert changed["changed_fields"] == ["as_of_date"]
    assert not diff["substantive"]


def test_stage_refuses_unanchored_or_dirty_baselines(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path)
    candidate = _candidate(fixture)

    with pytest.raises(ValueError, match="no approved or legacy predecessor"):
        _stage(
            fixture,
            tmp_path / "unanchored",
            candidate,
            allow_legacy_genesis=False,
        )

    generator = fixture.repository / "scripts" / "generate.py"
    generator.write_text("# dirty generator\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Git inputs must be clean"):
        _stage(fixture, tmp_path / "dirty", candidate)

    assert not (tmp_path / "unanchored").exists()
    assert not (tmp_path / "dirty").exists()


def test_stage_refuses_a_dirty_source_index(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path)
    proposition = fixture.source / PROPOSITION
    original = proposition.read_bytes()
    proposition.write_bytes(
        original.replace(b"official score card", b"staged replacement card")
    )
    _git(fixture.repository, "add", str(proposition))
    proposition.write_bytes(original)

    with pytest.raises(ValueError, match="Git inputs must be clean"):
        _stage(fixture, tmp_path / "proposal", _candidate(fixture))


def test_stage_reads_head_without_git_replacement_objects(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path)
    proposition = fixture.source / PROPOSITION
    replacement = proposition.read_bytes().replace(
        b"official score card",
        b"replacement score card",
    )
    relative = proposition.relative_to(fixture.repository).as_posix()
    original_object = _git(fixture.repository, "rev-parse", f"HEAD:{relative}")
    completed = subprocess.run(
        ("git", "-C", str(fixture.repository), "hash-object", "-w", "--stdin"),
        input=replacement,
        check=True,
        capture_output=True,
    )
    replacement_object = completed.stdout.decode("ascii").strip()
    _git(fixture.repository, "replace", original_object, replacement_object)

    proposal = _stage(fixture, tmp_path / "proposal", _candidate(fixture))

    assert proposal.directory.is_dir()


def test_stage_requires_a_predecessor_bound_to_every_family_file(
    tmp_path: Path,
) -> None:
    fixture = _review_fixture(tmp_path, legacy=True)
    proposal = _stage(
        fixture,
        tmp_path / "anchored",
        _candidate(fixture),
        allow_legacy_genesis=False,
    )
    assert proposal.directory.is_dir()

    value = read_canonical_json(fixture.source / REVIEW_RECORD)
    accepted = value["accepted_files"]
    assert isinstance(accepted, list)
    first = accepted[0]
    assert isinstance(first, dict)
    first["sha256"] = "0" * 64
    (fixture.source / REVIEW_RECORD).write_bytes(canonical_bytes(value))
    _git(fixture.repository, "add", ".")
    _git(fixture.repository, "commit", "-m", "substitute unapproved baseline")

    with pytest.raises(ValueError, match="does not match the baseline"):
        _stage(
            fixture,
            tmp_path / "mismatched",
            _candidate(fixture),
            allow_legacy_genesis=False,
        )


def test_stage_refuses_approval_labels_before_exact_approval_validation(
    tmp_path: Path,
) -> None:
    fixture = _review_fixture(tmp_path, legacy=True)
    legacy = read_canonical_json(fixture.source / REVIEW_RECORD)
    approval = {
        "schema_version": "source-review-approval-v1",
        "record_kind": "approval",
        "family_id": FAMILY_ID,
        "proposal_digest": "sha256:" + "0" * 64,
        "reviewer": {"id": "invented", "kind": "human"},
        "reviewed_on": "2026-01-01",
        "accepted_files": legacy["accepted_files"],
        "proposal": {},
    }
    (fixture.source / REVIEW_RECORD).write_bytes(canonical_bytes(approval))
    _git(fixture.repository, "add", ".")
    _git(fixture.repository, "commit", "-m", "add an approval-shaped label")

    with pytest.raises(ValueError, match="source approval schema is invalid"):
        _stage(
            fixture,
            tmp_path / "proposal",
            _candidate(fixture),
            allow_legacy_genesis=False,
        )


def test_stage_refuses_ignored_source_bytes_and_unrelated_runtime(
    tmp_path: Path,
) -> None:
    fixture = _review_fixture(tmp_path)
    excluded = fixture.repository / ".git" / "info" / "exclude"
    excluded.write_text("data/release/ignored.yaml\n", encoding="utf-8")
    (fixture.source / "ignored.yaml").write_text("ignored: true\n", encoding="utf-8")

    with pytest.raises(ValueError, match="does not match the recorded Git baseline"):
        _stage(fixture, tmp_path / "ignored", _candidate(fixture))

    (fixture.source / "ignored.yaml").unlink()
    runtime = fixture.repository / "src" / "ontario_civil_procedure" / "release.py"
    runtime.write_text("# unrelated compiler\n", encoding="utf-8")
    _git(fixture.repository, "add", str(runtime))
    _git(fixture.repository, "commit", "-m", "replace compiler")

    with pytest.raises(ValueError, match="runtime does not match"):
        _stage(fixture, tmp_path / "runtime", _candidate(fixture))


@pytest.mark.skipif(os.name == "nt", reason="Windows cannot create the hostile name")
@pytest.mark.parametrize(
    "name",
    ("notes?.txt", "CONIN$.txt", "COM¹.txt", "NUL .txt"),
)
def test_stage_refuses_a_committed_nonportable_source_name(
    tmp_path: Path,
    name: str,
) -> None:
    fixture = _review_fixture(tmp_path)
    (fixture.source / name).write_text("hostile name\n", encoding="utf-8")
    _git(fixture.repository, "add", ".")
    _git(fixture.repository, "commit", "-m", "add a nonportable source path")

    with pytest.raises(ValueError, match="not portable"):
        _stage(fixture, tmp_path / "proposal", _candidate(fixture))


def test_stage_uses_the_supplied_repository_despite_ambient_git_variables(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _review_fixture(tmp_path)
    expected_commit = _git(fixture.repository, "rev-parse", "HEAD")
    unrelated = tmp_path / "unrelated.git"
    subprocess.run(
        ("git", "init", "--bare", str(unrelated)),
        check=True,
        capture_output=True,
    )
    monkeypatch.setenv("GIT_DIR", str(unrelated))
    monkeypatch.setenv("GIT_WORK_TREE", str(tmp_path))

    proposal = _stage(fixture, tmp_path / "proposal", _candidate(fixture))
    manifest = read_canonical_json(proposal.proposal_json)
    baseline = manifest["baseline"]
    assert isinstance(baseline, dict)
    assert baseline["commit"] == expected_commit


def test_stage_accepts_the_git_clean_lf_checkout_policy(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path)
    _git(fixture.repository, "config", "core.autocrlf", "true")
    _git(fixture.repository, "reset", "--hard", "HEAD")

    proposal = _stage(fixture, tmp_path / "proposal", _candidate(fixture))

    assert proposal.directory.is_dir()


def test_stage_revalidates_the_compiled_candidate_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _review_fixture(tmp_path)
    original_build = source_review.build_release

    def changing_build(
        source_dir: Path,
        output_dir: Path,
    ) -> ReleaseArtifacts:
        artifacts = original_build(source_dir, output_dir)
        source = Path(source_dir)
        if source.name == "candidate-source":
            proposition = source / PROPOSITION
            proposition.write_bytes(
                proposition.read_bytes().replace(
                    b"official score card", b"changed card"
                )
            )
        return artifacts

    monkeypatch.setattr(source_review, "build_release", changing_build)

    with pytest.raises(ValueError, match="candidate source changed"):
        _stage(fixture, tmp_path / "proposal", _candidate(fixture))
    assert not (tmp_path / "proposal").exists()


def test_stage_revalidates_compiled_artifact_bytes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _review_fixture(tmp_path)
    original_build = source_review.build_release

    def changing_build(
        source_dir: Path,
        output_dir: Path,
    ) -> ReleaseArtifacts:
        artifacts = original_build(source_dir, output_dir)
        if Path(source_dir).name == "candidate-source":
            value = read_canonical_json(artifacts.release_json)
            records = value["records"]
            assert isinstance(records, list)
            record = next(
                item
                for item in records
                if isinstance(item, dict)
                and item.get("record_id") == "proposition.score-card-required"
            )
            payload = record["payload"]
            assert isinstance(payload, dict)
            payload["statement"] = "Injected after artifact validation."
            artifacts.release_json.write_bytes(canonical_bytes(value))
        return artifacts

    monkeypatch.setattr(source_review, "build_release", changing_build)

    with pytest.raises(RegistryIntegrityError, match="release.json does not match"):
        _stage(fixture, tmp_path / "proposal", _candidate(fixture))
    assert not (tmp_path / "proposal").exists()


@pytest.mark.parametrize(
    ("interruption_point", "destination_name"),
    (
        ("guard", "proposal"),
        ("journal", "proposal"),
        ("marker", "proposal"),
        ("publication", "proposal"),
        ("build", "proposal"),
        ("build", "proposal[1]"),
    ),
)
def test_interrupted_stage_is_reported_removed_and_retried(
    tmp_path: Path,
    interruption_point: str,
    destination_name: str,
) -> None:
    fixture = _review_fixture(tmp_path)
    destination = tmp_path / destination_name
    ready = tmp_path / "worker-ready"
    worker = _blocked_stage_worker(
        fixture,
        destination,
        ready,
        interruption_point=interruption_point,
    )
    try:
        deadline = time.monotonic() + 10
        while not ready.exists() and worker.poll() is None:
            if time.monotonic() >= deadline:
                pytest.fail("source-review worker did not reach the staged build")
            time.sleep(0.05)
        assert worker.poll() is None
        if interruption_point != "guard":
            active = recover_source_review_work(destination, remove=True)
            assert active.active_count == 1
            assert active.removed_count == 0
    finally:
        worker.kill()
        worker.wait(timeout=10)

    observed = recover_source_review_work(destination)
    assert observed.active_count == 0
    expected_orphans = 0 if interruption_point == "guard" else 1
    assert observed.orphan_count == expected_orphans
    removed = recover_source_review_work(destination, remove=True)
    assert removed.removed_count == expected_orphans

    proposal = _stage(fixture, destination, _candidate(fixture))
    assert proposal.directory == destination


def test_recovery_leaves_unmarked_lookalike_work_untouched(tmp_path: Path) -> None:
    destination = tmp_path / "proposal"
    empty = tmp_path / (
        ".proposal.source-review-lock-pending-0123456789abcdef0123456789abcdef"
    )
    partial = tmp_path / (
        ".proposal.source-review-lock-pending-fedcba9876543210fedcba9876543210"
    )
    empty.mkdir()
    partial.mkdir()
    pending_marker = partial / ".source-review-work.pending"
    pending_marker.write_text("keep", encoding="utf-8")

    recovery = recover_source_review_work(destination, remove=True)

    assert recovery.orphan_count == 0
    assert recovery.removed_count == 0
    assert empty.is_dir()
    assert pending_marker.read_text(encoding="utf-8") == "keep"


def test_symlinked_marker_cannot_authorize_recovery_removal(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path)
    destination = tmp_path / "proposal"
    marker, marker_bytes = _detached_stage_marker(
        fixture,
        destination,
        tmp_path / "worker-ready",
    )
    external_marker = tmp_path / "external-marker.json"
    external_marker.write_bytes(marker_bytes)

    lookalike = tmp_path / str(marker["workspace_name"])
    lookalike.mkdir()
    sentinel = lookalike / "unrelated"
    sentinel.write_text("keep", encoding="utf-8")
    try:
        (lookalike / ".source-review-work.json").symlink_to(external_marker)
    except OSError:
        pytest.skip("symbolic links are unavailable")

    recovery = recover_source_review_work(destination, remove=True)

    assert recovery.orphan_count == 0
    assert recovery.removed_count == 0
    assert sentinel.read_text(encoding="utf-8") == "keep"


def test_copied_marker_cannot_authorize_another_work_path(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path)
    destination = tmp_path / "proposal"
    _marker, marker_bytes = _detached_stage_marker(
        fixture,
        destination,
        tmp_path / "worker-ready",
    )
    mismatched = tmp_path / (
        ".proposal.source-review-lock-pending-fedcba9876543210fedcba9876543210"
    )
    mismatched.mkdir()
    sentinel = mismatched / "unrelated"
    sentinel.write_text("keep", encoding="utf-8")
    (mismatched / ".source-review-work.json").write_bytes(marker_bytes)

    recovery = recover_source_review_work(destination, remove=True)

    assert recovery.orphan_count == 0
    assert recovery.removed_count == 0
    assert sentinel.read_text(encoding="utf-8") == "keep"


def test_journal_cannot_authorize_another_staging_directory(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path)
    destination = tmp_path / "proposal"
    ready = tmp_path / "worker-ready"
    worker = _blocked_stage_worker(
        fixture,
        destination,
        ready,
        interruption_point="build",
    )
    try:
        deadline = time.monotonic() + 10
        while not ready.exists() and worker.poll() is None:
            if time.monotonic() >= deadline:
                pytest.fail("source-review worker did not reach the staged build")
            time.sleep(0.05)
        assert worker.poll() is None
    finally:
        worker.kill()
        worker.wait(timeout=10)

    journal_path = tmp_path / ".proposal.source-review.journal"
    marker = read_canonical_json(journal_path)
    shutil.rmtree(tmp_path / ".proposal.source-review.lock")
    shutil.rmtree(tmp_path / str(marker["workspace_name"]))
    nonce = str(marker["nonce"])
    victim = tmp_path / f".victim.staging-{nonce}"
    victim.mkdir()
    sentinel = victim / "unrelated"
    sentinel.write_text("keep", encoding="utf-8")
    marker["workspace_name"] = victim.name
    payload = {key: value for key, value in marker.items() if key != "marker_digest"}
    marker["marker_digest"] = (
        "sha256:" + hashlib.sha256(canonical_bytes(payload)).hexdigest()
    )
    journal_path.write_bytes(canonical_bytes(marker))

    with pytest.raises(ValueError, match="targets another destination"):
        recover_source_review_work(destination, remove=True)

    assert sentinel.read_text(encoding="utf-8") == "keep"


def test_recovery_rejects_a_fifo_journal_without_blocking(tmp_path: Path) -> None:
    if not hasattr(os, "mkfifo"):
        pytest.skip("FIFOs are unavailable")
    destination = tmp_path / "proposal"
    assert recover_source_review_work(destination).orphan_count == 0
    journal = tmp_path / ".proposal.source-review.journal"
    os.mkfifo(journal)

    with pytest.raises(ValueError, match="marker is unsafe"):
        recover_source_review_work(destination)


def test_recovery_requires_a_portable_destination_spelling(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="canonical lowercase spelling"):
        recover_source_review_work(tmp_path / "Proposal")

    recovery = recover_source_review_work(tmp_path / "proposal")
    assert recovery.active_count == 0
    assert recovery.orphan_count == 0


def test_recovery_refuses_a_hard_linked_guard_without_modifying_it(
    tmp_path: Path,
) -> None:
    destination = tmp_path / "proposal"
    victim = tmp_path / "victim"
    victim.write_bytes(b"")
    os.link(victim, tmp_path / ".proposal.source-review.guard")

    with pytest.raises(ValueError, match="guard is unsafe"):
        recover_source_review_work(destination)

    assert victim.read_bytes() == b""


def test_recovery_closes_the_guard_when_unlock_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    destination = tmp_path / "proposal"
    original_unlock = source_review._unlock_descriptor

    def failing_unlock(descriptor: int) -> None:
        raise OSError("injected unlock failure")

    monkeypatch.setattr(source_review, "_unlock_descriptor", failing_unlock)
    with pytest.raises(OSError, match="injected unlock failure"):
        recover_source_review_work(destination)
    monkeypatch.setattr(source_review, "_unlock_descriptor", original_unlock)

    assert recover_source_review_work(destination).active_count == 0


def test_failed_candidate_never_replaces_the_usable_baseline(tmp_path: Path) -> None:
    fixture = _review_fixture(tmp_path)
    invalid = _candidate(fixture).replace(
        b"proposition.score-card-required",
        b"proposition.missing-score-card",
    )

    with pytest.raises(ReleaseCompilationError):
        _stage(fixture, tmp_path / "proposal", invalid)

    assert not (tmp_path / "proposal").exists()
    recovery = recover_source_review_work(tmp_path / "proposal")
    assert recovery.orphan_count == 0
    assert recovery.active_count == 0
    artifacts = build_release(fixture.source, tmp_path / "baseline-release")
    with Registry.open(artifacts.directory) as registry:
        assert registry.release_id == "release.fictional-filing-league-v1"
