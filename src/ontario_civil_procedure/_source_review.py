"""Stage, approve, and prepare exact generated-source families."""

from __future__ import annotations

import _thread
import errno
import hashlib
import importlib
import json
import os
import re
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path, PurePosixPath
from typing import IO, Any, Literal, overload
from urllib.parse import urldefrag, urlsplit, urlunsplit

import yaml
from yaml.tokens import (
    AliasToken,
    AnchorToken,
    BlockEndToken,
    BlockMappingStartToken,
    BlockSequenceStartToken,
    FlowMappingEndToken,
    FlowMappingStartToken,
    FlowSequenceEndToken,
    FlowSequenceStartToken,
)

from ._artifacts import canonical_bytes, digest, file_digest, read_canonical_json
from ._elaws import ELAWS_CURRENCY_URL, ELAWS_FEES_URL, ELAWS_RULES_URL
from ._elaws_rules import RULES_URL
from ._fee_catalog import FEES_URL
from ._legislation_source_binding import (
    LEGISLATION_PATHS,
    LEGISLATION_SOURCE_URLS,
    LEGISLATION_SOURCES,
    validate_legislation_candidate_source,
)
from ._publication import publish_directory, publish_path
from ._record_types import RECORD_MODELS, SOURCE_MODELS
from ._rules_catalog import RuleGroup
from ._rules_source_binding import validate_rules_candidate_source
from ._source_fetch import SourceSnapshot
from .compiler import compile_release
from .model import ReleaseContentKind, VerificationStatus
from .registry import Registry
from .release import ReleaseArtifacts, build_release

_PROPOSAL_VERSION = "source-review-proposal-v1"
_DIFF_VERSION = "source-review-diff-v1"
_LEGACY_VERSION = "source-review-legacy-v1"
_APPROVAL_VERSION = "source-review-approval-v1"
_PREPARATION_VERSION = "source-review-preparation-v1"
_WORK_VERSION = "source-review-work-v1"
_GUARD_VERSION = "source-review-guard-v1"
_WORK_MARKER_NAME = ".source-review-work.json"
_GUARD_JOURNAL_SUFFIX = ".source-review.journal"
_WORK_OPERATIONS = frozenset({"stage", "approve", "prepare"})
_COMMIT = re.compile(r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_GIT_OBJECT = re.compile(r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")
_REVIEW_FIELDS = frozenset({"verification_status", "verified_on"})
_CURRENTNESS_FIELDS = frozenset({"as_of_date", "currency_date"})
_RUNTIME_PATH = "src/ontario_civil_procedure"
_RUNTIME_FILES = (".gitattributes", "pyproject.toml", "uv.lock")
_SYNTHETIC_FAMILY_ID = "fictional-release"
_OPERATIONAL_FAMILY_ID = "operational-catalogues"
_RULES_FAMILY_ID = "rules-catalogue"
_LEGISLATION_FAMILY_ID = "legislation-catalogue"
_MIB = 1024 * 1024
_MAX_PROPOSAL_BYTES = 16 * _MIB
_MAX_DIFF_BYTES = 64 * _MIB
_MAX_APPROVAL_BYTES = 96 * _MIB
_MAX_BUNDLE_FILE_BYTES = _MAX_APPROVAL_BYTES
_MAX_BUNDLE_BYTES = 384 * _MIB
_MAX_STAGED_BUNDLE_BYTES = _MAX_BUNDLE_BYTES - _MAX_APPROVAL_BYTES
_MAX_GIT_TREE_BYTES = 96 * _MIB
_GIT_COMMAND_TIMEOUT_SECONDS = 60.0
_GIT_GATE = b"\x00"
_GIT_START_ERROR = b"source-review Git command could not start"
_GIT_SUPERVISOR = r"""import os, subprocess, sys, threading

def start_error():
    sys.stderr.write("source-review Git command could not start")
    raise SystemExit(125)

def windows_job():
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class IoCounters(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_ulonglong),
            ("WriteOperationCount", ctypes.c_ulonglong),
            ("OtherOperationCount", ctypes.c_ulonglong),
            ("ReadTransferCount", ctypes.c_ulonglong),
            ("WriteTransferCount", ctypes.c_ulonglong),
            ("OtherTransferCount", ctypes.c_ulonglong),
        ]

    class BasicLimits(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", BasicLimits),
            ("IoInfo", IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD
    ]
    kernel.SetInformationJobObject.restype = wintypes.BOOL
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.AssignProcessToJobObject.restype = wintypes.BOOL
    handle = kernel.CreateJobObjectW(None, None)
    if handle is None:
        start_error()
    limits = ExtendedLimits()
    limits.BasicLimitInformation.LimitFlags = 0x00002000
    if not kernel.SetInformationJobObject(
        handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)
    ) or not kernel.AssignProcessToJobObject(handle, kernel.GetCurrentProcess()):
        start_error()
    return kernel, handle

job = windows_job()
gate = []

def read_gate():
    try:
        gate.append(os.read(sys.stdin.fileno(), 1))
    except OSError:
        gate.append(b"")

reader = threading.Thread(target=read_gate, daemon=True)
reader.start()
reader.join(2.0)
if gate != [b"\x00"]:
    raise SystemExit(125)
try:
    child = subprocess.Popen(sys.argv[1:])
except OSError:
    start_error()
try:
    return_code = child.wait()
except BaseException:
    child.kill()
    child.wait()
    raise
raise SystemExit(return_code)
"""
_MAX_BUNDLE_ENTRIES = 20_000
_MAX_BUNDLE_DEPTH = 32
_MAX_SOURCE_FILE_BYTES = 8 * _MIB
_MAX_SOURCE_FAMILY_BYTES = 64 * _MIB
_MAX_DOCUMENT_NODES = 250_000
_MAX_DOCUMENT_DEPTH = 64
_MAX_GIT_COMMAND_OUTPUT_BYTES = 16 * _MIB
_OPERATIONAL_PATHS = (
    "authorities/ontario-civil-online-filing-guidance.yaml",
    "authorities/ontario-court-fee-waiver-guidance.yaml",
    "authorities/oreg-293-92-superior-court-fees.yaml",
    "authorities/rules-of-civil-procedure-forms-catalog.yaml",
    "authorities/scj-case-center-guidance.yaml",
    "authorities/scj-civil-estates-calendly-directory.yaml",
    "authorities/scj-civil-scheduling-directory.yaml",
    "manifests/operational-sources-v1.json",
)
_OPERATIONAL_COUNT_AUTHORITIES = {
    "forms": "authority.ontario-rules-civil-forms-catalog",
    "civil_scheduling": "authority.ontario-scj-civil-scheduling-directory",
    "civil_estates_calendly": (
        "authority.ontario-scj-civil-estates-calendly-directory"
    ),
    "filing_guidance": "authority.ontario-civil-online-filing-guidance",
    "fee_waiver_guidance": "authority.ontario-court-fee-waiver-guidance",
    "case_center_guidance": "authority.ontario-scj-case-center-guidance",
    "superior_court_fees": "authority.oreg-293-92-superior-court-fees",
}
_PROVENANCE_V1_CONTENT_TYPES = frozenset(
    {"application/xhtml+xml", "text/html", "text/plain"}
)
_PROVENANCE_V1_JSON_CONTENT_TYPES = frozenset({"application/json"})
_PROVENANCE_V1_MAX_REDIRECTS = 3
_PROVENANCE_V1_MAX_RESPONSE_BYTES = 8_000_000
_OPERATIONAL_V1_MAX_SOURCE_COUNT = 112
_OPERATIONAL_V1_MAX_TOTAL_BYTES = 256 * _MIB
_OPERATIONAL_V1_SOURCE_HOSTS = frozenset(
    {
        "ontariocourtforms.on.ca",
        "www.ontario.ca",
        "www.ontariocourts.ca",
    }
)
_OPERATIONAL_V1_FORMS_URL = (
    "https://ontariocourtforms.on.ca/en/rules-of-civil-procedure-forms/"
)
_OPERATIONAL_V1_CURRENCY_URL = ELAWS_CURRENCY_URL
_OPERATIONAL_V1_FEES_URL = FEES_URL
_OPERATIONAL_V1_FEES_SOURCE_URL = ELAWS_FEES_URL
_OPERATIONAL_V1_FILING_URL = (
    "https://www.ontario.ca/page/file-civil-or-divisional-court-documents-online"
)
_OPERATIONAL_V1_FEE_WAIVER_URL = (
    "https://www.ontario.ca/page/have-your-court-fees-waived"
)
_OPERATIONAL_V1_LOCATIONS_URL = (
    "https://www.ontariocourts.ca/scj/court-locations/all-court-locations/"
)
_OPERATIONAL_V1_CASE_CENTER_URL = (
    "https://www.ontariocourts.ca/scj/guides-and-service-resources/case-center/"
)
_OPERATIONAL_V1_CASE_CENTER_URLS = frozenset(
    {
        _OPERATIONAL_V1_CASE_CENTER_URL,
        _OPERATIONAL_V1_CASE_CENTER_URL + "accessing-your-case/",
        _OPERATIONAL_V1_CASE_CENTER_URL + "how-to-organize-upload-documents/",
        _OPERATIONAL_V1_CASE_CENTER_URL
        + "how-to-use-case-center-effectively-during-your-appearance/",
        _OPERATIONAL_V1_CASE_CENTER_URL + "requirements-for-uploading/",
    }
)
_OPERATIONAL_V1_CALENDLY_URL = (
    "https://www.ontariocourts.ca/scj/guides-and-service-resources/"
    "how-to-use-calendly/judicial-regions-and-court-locations-using-calendly-2/"
)
_OPERATIONAL_V1_AUTHORITY_OFFICIAL_URLS = {
    "authority.ontario-civil-online-filing-guidance": _OPERATIONAL_V1_FILING_URL,
    "authority.ontario-court-fee-waiver-guidance": (
        _OPERATIONAL_V1_FEE_WAIVER_URL
    ),
    "authority.ontario-rules-civil-forms-catalog": _OPERATIONAL_V1_FORMS_URL,
    "authority.ontario-scj-case-center-guidance": _OPERATIONAL_V1_CASE_CENTER_URL,
    "authority.ontario-scj-civil-estates-calendly-directory": (
        _OPERATIONAL_V1_CALENDLY_URL
    ),
    "authority.ontario-scj-civil-scheduling-directory": (
        _OPERATIONAL_V1_LOCATIONS_URL
    ),
    "authority.oreg-293-92-superior-court-fees": _OPERATIONAL_V1_FEES_URL,
}
_OPERATIONAL_V1_PATH_AUTHORITIES = {
    "authorities/ontario-civil-online-filing-guidance.yaml": (
        "authority.ontario-civil-online-filing-guidance"
    ),
    "authorities/ontario-court-fee-waiver-guidance.yaml": (
        "authority.ontario-court-fee-waiver-guidance"
    ),
    "authorities/oreg-293-92-superior-court-fees.yaml": (
        "authority.oreg-293-92-superior-court-fees"
    ),
    "authorities/rules-of-civil-procedure-forms-catalog.yaml": (
        "authority.ontario-rules-civil-forms-catalog"
    ),
    "authorities/scj-case-center-guidance.yaml": (
        "authority.ontario-scj-case-center-guidance"
    ),
    "authorities/scj-civil-estates-calendly-directory.yaml": (
        "authority.ontario-scj-civil-estates-calendly-directory"
    ),
    "authorities/scj-civil-scheduling-directory.yaml": (
        "authority.ontario-scj-civil-scheduling-directory"
    ),
}
_OPERATIONAL_V1_AUTHORITY_PROVISION_URLS = {
    "authority.ontario-civil-online-filing-guidance": frozenset(
        {_OPERATIONAL_V1_FILING_URL}
    ),
    "authority.ontario-court-fee-waiver-guidance": frozenset(
        {_OPERATIONAL_V1_FEE_WAIVER_URL}
    ),
    "authority.ontario-rules-civil-forms-catalog": frozenset(
        {_OPERATIONAL_V1_FORMS_URL}
    ),
    "authority.ontario-scj-case-center-guidance": _OPERATIONAL_V1_CASE_CENTER_URLS,
    "authority.ontario-scj-civil-estates-calendly-directory": frozenset(
        {_OPERATIONAL_V1_CALENDLY_URL}
    ),
    "authority.oreg-293-92-superior-court-fees": frozenset(
        {_OPERATIONAL_V1_FEES_URL}
    ),
}
_OPERATIONAL_V1_REQUIRED_URLS = frozenset(
    {
        _OPERATIONAL_V1_CURRENCY_URL,
        _OPERATIONAL_V1_FEES_SOURCE_URL,
        _OPERATIONAL_V1_LOCATIONS_URL,
        *(
            url
            for urls in _OPERATIONAL_V1_AUTHORITY_PROVISION_URLS.values()
            for url in urls
            if url != _OPERATIONAL_V1_FEES_URL
        ),
    }
)
_OPERATIONAL_V1_JSON_SOURCE_URLS = frozenset(
    {_OPERATIONAL_V1_CURRENCY_URL, _OPERATIONAL_V1_FEES_SOURCE_URL}
)
_OPERATIONAL_V1_SOURCE_HOST_OVERRIDES = {
    url: frozenset({"www.ontario.ca"})
    for url in _OPERATIONAL_V1_JSON_SOURCE_URLS
}
_RULES_V1_MAX_TOTAL_BYTES = 64 * _MIB
_RULES_V1_SOURCE_HOSTS = frozenset({"www.ontario.ca"})
_RULES_V1_CURRENCY_URL = ELAWS_CURRENCY_URL
_RULES_V1_AUTHORITY_ID = "authority.rules-of-civil-procedure"
_RULES_V1_AUTHORITY_PATH = "authorities/rules-of-civil-procedure.yaml"
_RULES_V1_RULES_URL = RULES_URL
_RULES_V1_SOURCE_URLS = frozenset(
    {_RULES_V1_CURRENCY_URL, ELAWS_RULES_URL}
)
_LEGISLATION_V1_MAX_TOTAL_BYTES = 64 * _MIB
_LEGISLATION_V1_SOURCE_HOSTS = frozenset({"www.ontario.ca"})
_WINDOWS_RESERVED = frozenset(
    {"con", "prn", "aux", "nul", "conin$", "conout$"}
    | {f"com{number}" for number in range(1, 10)}
    | {f"lpt{number}" for number in range(1, 10)}
    | {f"com{number}" for number in "¹²³"}
    | {f"lpt{number}" for number in "¹²³"}
)
_GIT_HOOKS_PATH: ContextVar[str] = ContextVar(
    "source_review_git_hooks_path",
    default=os.devnull,
)


@dataclass(frozen=True, slots=True)
class _SourceFamily:
    """One repository-owned generated family and its review boundary."""

    family_id: str
    owned_paths: tuple[str, ...]
    companion_paths: tuple[str, ...]
    review_record_path: str
    generator_paths: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class StagedSourceProposal:
    """Paths and identity for one atomically staged proposal."""

    directory: Path
    proposal_json: Path
    diff_json: Path
    candidate_directory: Path
    proposal_digest: str


@dataclass(frozen=True, slots=True)
class ApprovedSourceProposal:
    """Paths and identity for one immutable approved proposal."""

    directory: Path
    approval_json: Path
    proposal_json: Path
    diff_json: Path
    candidate_directory: Path
    approval_digest: str


@dataclass(frozen=True, slots=True)
class PreparedSourceChange:
    """One detached, validated Git tree awaiting an authorized commit."""

    directory: Path
    source_directory: Path
    approval_json: Path
    base_commit: str
    target_ref: str
    approval_digest: str
    tree_object: str


@dataclass(frozen=True, slots=True)
class SourceReviewRecovery:
    """Counts from inspecting or removing transaction-owned stale work."""

    orphan_count: int
    removed_count: int
    active_count: int


@dataclass(frozen=True, slots=True)
class ValidatedSourceReviewRecord:
    """Identity of one current generated-family predecessor."""

    family_id: str
    record_kind: str
    review_digest: str
    accepted_file_count: int


@dataclass(slots=True)
class _HeldWorkLock:
    path: Path
    descriptor: int
    workspace: Path
    marker: dict[str, object]


@dataclass(frozen=True, slots=True)
class _LinkedWorktreeIdentity:
    directory_identity: tuple[int, int]
    admin_directory: Path
    admin_identity: tuple[int, int]
    base_commit: str
    git_file: bytes
    admin_gitdir: bytes
    lock_reason: str


@dataclass(frozen=True, slots=True)
class _PreparedFile:
    path: str
    content: bytes
    mode: str


class _GitProcessOwner:
    """Own one gated Git supervisor until it is reaped."""

    def __init__(self) -> None:
        self.process: subprocess.Popen[bytes] | None = None
        self.cleanup_errors: list[BaseException] = []
        self._stopping: subprocess.Popen[bytes] | None = None
        self._stop_claimed = False
        self._stop_finished: threading.Event | None = None
        self._lock = threading.Lock()

    def publish(self, process: subprocess.Popen[bytes]) -> None:
        with self._lock:
            if self.process is not None:
                raise RuntimeError("source-review Git process ownership overlaps")
            self.process = process

    def stop(self, process: subprocess.Popen[bytes]) -> None:
        with self._lock:
            if self.process is not process:
                return
            if self._stopping is None:
                self._stop_finished = threading.Event()
                self._stopping = process
            finished = self._stop_finished
        if finished is None:
            raise AssertionError("source-review Git stop has no completion event")
        _thread.start_new_thread(self._stop_worker, (process, finished))
        while not finished.wait(0.05):
            pass

    def _stop_worker(
        self,
        process: subprocess.Popen[bytes],
        finished: threading.Event,
    ) -> None:
        with self._lock:
            if self._stopping is not process or self._stop_claimed:
                return
            self._stop_claimed = True
        problem: BaseException | None = None
        try:
            _stop_git_process(process)
        except BaseException as error:
            problem = error
        stopped = process.returncode is not None
        with self._lock:
            if problem is not None:
                self.cleanup_errors.append(problem)
            if stopped and self.process is process:
                self.process = None
            self._stopping = None
            self._stop_claimed = False
            self._stop_finished = None
            finished.set()

    def cleanup(self) -> None:
        failures = 0
        while True:
            try:
                process = self.process
                if process is None:
                    return
                prior_errors = len(self.cleanup_errors)
                self.stop(process)
                if (
                    self.process is not None
                    and len(self.cleanup_errors) > prior_errors
                ):
                    failures += 1
                    if failures >= 2:
                        return
            except (KeyboardInterrupt, SystemExit) as error:
                self.cleanup_errors.append(error)
            except BaseException as error:
                self.cleanup_errors.append(error)
                failures += 1
                if failures >= 2:
                    return


def _spawn_git_process(
    owner: _GitProcessOwner,
    command: tuple[str, ...],
    environment: Mapping[str, str],
) -> subprocess.Popen[bytes]:
    """Acquire the gated supervisor in a cancellation-independent thread."""

    cancelled = threading.Event()
    claimed = threading.Event()
    ready = threading.Event()
    finished = threading.Event()
    processes: list[subprocess.Popen[bytes]] = []
    errors: list[BaseException] = []

    def launch() -> None:
        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=0,
                env=environment,
                start_new_session=os.name == "posix",
            )
            owner.publish(process)
            processes.append(process)
            ready.set()
            deadline = time.monotonic() + 2.0
            while not claimed.is_set() and not cancelled.is_set():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                claimed.wait(min(0.05, remaining))
            if not claimed.is_set():
                owner.stop(process)
                if not cancelled.is_set():
                    errors.append(
                        RuntimeError(
                            "source-review Git launch was not claimed in time"
                        )
                    )
        except BaseException as error:
            errors.append(error)
        finally:
            ready.set()
            finished.set()

    try:
        _thread.start_new_thread(launch, ())
        while not ready.wait(0.05):
            pass
        claimed.set()
        while not finished.wait(0.05):
            pass
    except BaseException as error:
        cancelled.set()
        finished.wait(2.5)
        if errors:
            raise BaseExceptionGroup(
                "source-review Git launch and cleanup failed",
                (error, *errors),
            ) from error
        raise
    if errors:
        raise errors[0]
    if len(processes) != 1:
        raise AssertionError("source-review Git process was not acquired")
    return processes[0]


def _family_generator_paths(family_id: str) -> tuple[str, ...]:
    if family_id == _OPERATIONAL_FAMILY_ID:
        return ("scripts/update_operational_catalogs.py",)
    if family_id == _RULES_FAMILY_ID:
        return ("scripts/update_rules_catalog.py",)
    if family_id == _LEGISLATION_FAMILY_ID:
        return ("scripts/update_legislation_catalogs.py",)
    if family_id == _SYNTHETIC_FAMILY_ID:
        return ("scripts/generate.py",)
    raise ValueError(f"unknown source family: {family_id}")


def read_source_candidate_file(path: Path) -> bytes:
    """Read one external candidate as a bounded, ordinary file."""

    absolute = path.absolute()
    try:
        parent = absolute.parent.resolve(strict=True)
    except OSError as error:
        raise ValueError("source candidate parent is unsafe") from error
    if not parent.is_dir():
        raise ValueError("source candidate parent is unsafe")
    return _read_bounded_regular_file(
        parent / absolute.name,
        max_bytes=_MAX_SOURCE_FILE_BYTES,
        label="source candidate",
        root=parent,
    )


def validate_source_review_records(
    repository_root: Path,
    source_root: Path,
) -> tuple[ValidatedSourceReviewRecord, ...]:
    """Validate each current generated family against its committed predecessor."""

    repository = _repository_root(repository_root)
    source = _contained_directory(repository, source_root)
    if _git(repository, "rev-parse", "--is-shallow-repository") != "false":
        raise ValueError("source review validation requires complete Git history")
    head = _git_commit(repository)
    _validate_git_object_closure(repository, head)
    source_relative = source.relative_to(repository).as_posix()
    _require_clean_paths(repository, (source_relative,))
    inventory = _source_inventory(source)
    records: list[ValidatedSourceReviewRecord] = []
    for family_id in (
        _OPERATIONAL_FAMILY_ID,
        _RULES_FAMILY_ID,
        _LEGISLATION_FAMILY_ID,
    ):
        family = _resolve_family(family_id, source, inventory)
        baseline_files = _baseline_family_files(source, family)
        predecessor = _predecessor(
            source / family.review_record_path,
            family=family,
            baseline_files=baseline_files,
            allow_legacy_genesis=False,
        )
        kind = predecessor.get("kind")
        review_digest = predecessor.get("review_digest")
        if not isinstance(kind, str) or not isinstance(review_digest, str):
            raise AssertionError("validated source predecessor has no identity")
        current = read_canonical_json(source / family.review_record_path)
        _validate_review_record_history(
            repository,
            head,
            source_relative,
            family,
            current,
        )
        records.append(
            ValidatedSourceReviewRecord(
                family_id=family_id,
                record_kind=kind,
                review_digest=review_digest,
                accepted_file_count=len(baseline_files),
            )
        )
    return tuple(records)


def _validate_review_record_history(
    repository: Path,
    head: str,
    source_relative: str,
    family: _SourceFamily,
    current: dict[str, Any],
) -> None:
    relative = f"{source_relative}/{family.review_record_path}"
    cursor = head
    record = current
    visited: set[str] = set()
    while True:
        publication = _git(
            repository,
            "log",
            "-1",
            "--format=%H",
            cursor,
            "--",
            relative,
        )
        if _COMMIT.fullmatch(publication) is None or publication in visited:
            raise ValueError("source review record has invalid Git history")
        visited.add(publication)
        if _git_file_bytes(repository, cursor, relative) != canonical_bytes(record):
            raise ValueError("source review record differs from its Git history")
        kind = record.get("record_kind")
        if kind == "legacy_baseline":
            _validate_legacy_record_origin(repository, publication, relative, record)
            return
        if kind != "approval":
            raise ValueError("source review record kind is invalid")
        _validate_approval_record(record, expected_family_id=family.family_id)
        cursor, record = _validate_approval_git_transition(
            repository,
            publication,
            source_relative,
            relative,
            family,
            record,
        )


def _validate_legacy_record_origin(
    repository: Path,
    head: str,
    relative: str,
    current: dict[str, Any],
) -> None:
    additions = tuple(
        item
        for item in _git(
            repository,
            "log",
            "--format=%H",
            "--diff-filter=A",
            head,
            "--",
            relative,
        ).splitlines()
        if item
    )
    if len(additions) != 1 or _COMMIT.fullmatch(additions[0]) is None:
        raise ValueError("legacy source predecessor has no unique Git origin")
    introduced_raw = _git_file_bytes(repository, additions[0], relative)
    try:
        introduced = json.loads(introduced_raw)
    except (TypeError, ValueError, UnicodeError) as error:
        raise ValueError("legacy source predecessor Git origin is invalid") from error
    immutable_keys = set(current) - {"evidence_gaps"}
    introduced_gaps = (
        introduced.get("evidence_gaps") if isinstance(introduced, dict) else None
    )
    current_gaps = current.get("evidence_gaps")
    if (
        not isinstance(introduced, dict)
        or canonical_bytes(introduced) != introduced_raw
        or set(introduced) != set(current)
        or any(introduced.get(key) != current.get(key) for key in immutable_keys)
        or not isinstance(introduced_gaps, list)
        or not isinstance(current_gaps, list)
        or current_gaps[: len(introduced_gaps)] != introduced_gaps
    ):
        raise ValueError("legacy source predecessor changed after recording")


def _validate_approval_git_transition(
    repository: Path,
    publication: str,
    source_relative: str,
    review_relative: str,
    family: _SourceFamily,
    approval: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    parent_line = _git(repository, "rev-list", "--parents", "-n", "1", publication)
    parents = parent_line.split()
    if len(parents) != 2 or parents[0] != publication:
        raise ValueError("source approval publication must have one Git parent")
    parent = parents[1]
    proposal = approval.get("proposal")
    if not isinstance(proposal, dict):
        raise AssertionError("validated source approval has no proposal")
    baseline = proposal.get("baseline")
    generator = proposal.get("generator")
    predecessor = proposal.get("predecessor")
    file_changes = proposal.get("files")
    if (
        not isinstance(baseline, dict)
        or not isinstance(generator, dict)
        or not isinstance(predecessor, dict)
        or not isinstance(file_changes, list)
    ):
        raise AssertionError("validated source approval evidence is incomplete")
    baseline_commit = baseline.get("commit")
    if (
        not isinstance(baseline_commit, str)
        or baseline.get("source_path") != source_relative
    ):
        raise ValueError("source approval baseline differs from its repository")
    try:
        baseline_is_ancestor = _git_is_ancestor(
            repository,
            baseline_commit,
            parent,
        )
    except RuntimeError as error:
        raise ValueError("source approval baseline commit is unavailable") from error
    if not baseline_is_ancestor:
        raise ValueError("source approval baseline is not in publication history")
    expected_relevant = tuple(
        sorted(
            {
                source_relative,
                *_family_generator_paths(family.family_id),
                _RUNTIME_PATH,
                *_RUNTIME_FILES,
            }
        )
    )
    if generator.get("relevant_paths") != list(expected_relevant):
        raise ValueError("source approval relevant paths differ from its family")
    if generator.get("lock_sha256") != _git_file_sha256(
        repository,
        baseline_commit,
        "uv.lock",
    ):
        raise ValueError("source approval lock differs from its Git baseline")
    if family.family_id == _RULES_FAMILY_ID:
        _validate_rules_snapshot_truth(proposal.get("source_snapshots"))
    elif family.family_id == _LEGISLATION_FAMILY_ID:
        _validate_legislation_snapshot_truth(proposal.get("source_snapshots"))
    for relevant in expected_relevant:
        if _git_tree_entries(
            repository,
            baseline_commit,
            relevant,
        ) != _git_tree_entries(repository, parent, relevant):
            raise ValueError("source approval relevant paths changed before publication")

    paths = tuple(str(item["path"]) for item in file_changes)
    baseline_files = _git_family_files(
        repository,
        baseline_commit,
        source_relative,
        paths,
    )
    parent_files = _git_family_files(repository, parent, source_relative, paths)
    published_files = _git_family_files(
        repository,
        publication,
        source_relative,
        paths,
    )
    expected_changed = {review_relative}
    for item in file_changes:
        path = str(item["path"])
        before = baseline_files[path]
        parent_before = parent_files[path]
        after = published_files[path]
        if (
            _sha256(before) != item.get("before_sha256")
            or len(before) != item.get("before_bytes")
            or parent_before != before
            or _sha256(after) != item.get("after_sha256")
            or len(after) != item.get("after_bytes")
        ):
            raise ValueError("source approval files differ from their Git transition")
        if before != after:
            expected_changed.add(f"{source_relative}/{path}")
    if _git_changed_paths(repository, parent, publication) != expected_changed:
        raise ValueError("source approval was not published as one exact Git change")
    _validate_published_source_evidence(
        repository,
        baseline_commit,
        source_relative,
        family,
        proposal,
        published_files,
    )

    predecessor_kind = predecessor.get("kind")
    predecessor_digest = predecessor.get("review_digest")
    if predecessor_kind not in {"legacy_baseline", "approval"}:
        raise ValueError("official source approval cannot use legacy genesis")
    predecessor_raw = _git_file_bytes(repository, parent, review_relative)
    if digest(predecessor_raw) != predecessor_digest:
        raise ValueError("source approval predecessor differs from its Git parent")
    try:
        predecessor_record = json.loads(predecessor_raw)
    except (TypeError, ValueError, UnicodeError) as error:
        raise ValueError("source approval predecessor is invalid") from error
    if (
        not isinstance(predecessor_record, dict)
        or canonical_bytes(predecessor_record) != predecessor_raw
        or predecessor_record.get("record_kind") != predecessor_kind
        or predecessor_record.get("family_id") != family.family_id
        or predecessor_record.get("accepted_files")
        != _accepted_file_values(tuple(sorted(parent_files.items())))
    ):
        raise ValueError("source approval predecessor differs from its Git parent")
    return parent, predecessor_record


def _validate_published_source_evidence(
    repository: Path,
    baseline_commit: str,
    source_relative: str,
    family: _SourceFamily,
    proposal: dict[str, Any],
    candidate_files: Mapping[str, bytes],
) -> None:
    candidate_values = tuple(sorted(candidate_files.items()))
    _validate_candidate_review_metadata(
        family,
        candidate_values,
        None,
        require_verified=True,
    )
    reviewed_on = proposal.get("reviewed_on")
    if not isinstance(reviewed_on, str):
        raise AssertionError("validated source proposal has no review date")
    _validate_candidate_review_metadata(
        family,
        _review_metadata_files(family, candidate_values, proposal.get("files")),
        reviewed_on,
        require_verified=True,
    )
    baseline_inventory = _git_source_inventory(
        repository,
        baseline_commit,
        source_relative,
    )
    baseline_value = proposal.get("baseline")
    candidate_value = proposal.get("candidate")
    if (
        not isinstance(baseline_value, dict)
        or not isinstance(candidate_value, dict)
        or baseline_value.get("source_digest")
        != digest(canonical_bytes(baseline_inventory))
    ):
        raise ValueError("source approval baseline evidence differs from Git")
    candidate_by_path = {str(item["path"]): dict(item) for item in baseline_inventory}
    for relative, content in candidate_files.items():
        if relative not in candidate_by_path:
            raise ValueError("source approval candidate path differs from Git")
        candidate_by_path[relative] = {
            "path": relative,
            "sha256": _sha256(content),
            "bytes": len(content),
        }
    candidate_inventory = tuple(
        candidate_by_path[path] for path in sorted(candidate_by_path)
    )
    if candidate_value.get("source_digest") != digest(
        canonical_bytes(candidate_inventory)
    ):
        raise ValueError("source approval candidate evidence differs from Git")
    if proposal.get("family_id") == _OPERATIONAL_FAMILY_ID:
        _validate_operational_snapshot_truth(
            candidate_files,
            proposal.get("source_snapshots"),
            reviewed_on=proposal.get("reviewed_on"),
        )
    elif proposal.get("family_id") == _RULES_FAMILY_ID:
        _validate_rules_source_truth(candidate_files)
    elif proposal.get("family_id") == _LEGISLATION_FAMILY_ID:
        _validate_legislation_snapshot_truth(proposal.get("source_snapshots"))
        _validate_legislation_source_truth(candidate_files)


def _resolve_family(
    family_id: str,
    baseline_source: Path,
    inventory: tuple[dict[str, object], ...],
) -> _SourceFamily:
    inventory_paths = tuple(str(item["path"]) for item in inventory)
    if family_id == _OPERATIONAL_FAMILY_ID:
        return _make_family(
            family_id=family_id,
            owned_paths=_OPERATIONAL_PATHS,
            companion_paths=(),
            review_record_path="manifests/source-review-operational-v1.json",
            generator_paths=_family_generator_paths(family_id),
            inventory_paths=inventory_paths,
        )
    if family_id == _RULES_FAMILY_ID:
        rule_files = tuple(
            path for path in inventory_paths if path.startswith("rule_groups/")
        )
        rules = tuple(
            path
            for path in rule_files
            if re.fullmatch(r"rule_groups/[0-9]{3}-rule-[0-9-]+\.yaml", path)
        )
        if len(rules) != 90 or rule_files != rules:
            raise ValueError(
                "Rules source family must contain exactly its 90 canonical groups"
            )
        return _make_family(
            family_id=family_id,
            owned_paths=rules,
            companion_paths=("authorities/rules-of-civil-procedure.yaml",),
            review_record_path="manifests/source-review-rules-v1.json",
            generator_paths=_family_generator_paths(family_id),
            inventory_paths=inventory_paths,
        )
    if family_id == _LEGISLATION_FAMILY_ID:
        return _make_family(
            family_id=family_id,
            owned_paths=LEGISLATION_PATHS,
            companion_paths=(),
            review_record_path="manifests/source-review-legislation-v1.json",
            generator_paths=_family_generator_paths(family_id),
            inventory_paths=inventory_paths,
        )
    if family_id == _SYNTHETIC_FAMILY_ID:
        compiled = compile_release(baseline_source)
        if compiled.manifest.content_kind is not ReleaseContentKind.SYNTHETIC:
            raise ValueError("fictional source family requires a synthetic release")
        review_record = "manifests/source-review-fictional-v1.json"
        owned = tuple(
            path
            for path in inventory_paths
            if path not in {"release.yaml", review_record}
            and path.endswith((".yaml", ".json"))
        )
        return _make_family(
            family_id=family_id,
            owned_paths=owned,
            companion_paths=(),
            review_record_path=review_record,
            generator_paths=_family_generator_paths(family_id),
            inventory_paths=inventory_paths,
        )
    raise ValueError(f"unknown source family: {family_id}")


def _make_family(
    *,
    family_id: str,
    owned_paths: tuple[str, ...],
    companion_paths: tuple[str, ...],
    review_record_path: str,
    generator_paths: tuple[str, ...],
    inventory_paths: tuple[str, ...],
) -> _SourceFamily:
    owned = _validated_paths(owned_paths, label="owned")
    companions = _validated_paths(companion_paths, label="companion")
    generators = _validated_paths(generator_paths, label="generator")
    review_record = _safe_relative_path(review_record_path)
    _reject_casefold_collisions((*owned, *companions, review_record))
    if set(owned) & set(companions):
        raise ValueError("owned and companion source paths overlap")
    if review_record in {*owned, *companions}:
        raise ValueError("review record path overlaps the source family")
    present = set(inventory_paths)
    missing = tuple(path for path in (*owned, *companions) if path not in present)
    if missing:
        raise ValueError("baseline source family is incomplete: " + ", ".join(missing))
    return _SourceFamily(
        family_id=family_id,
        owned_paths=owned,
        companion_paths=companions,
        review_record_path=review_record,
        generator_paths=generators,
    )


def stage_source_proposal(
    *,
    repository_root: Path,
    source_root: Path,
    destination: Path,
    family_id: str,
    candidate_files: Mapping[str, bytes],
    source_snapshots: tuple[SourceSnapshot, ...],
    generated_at: datetime,
    reviewed_on: date,
    verification_status: VerificationStatus,
    allow_legacy_genesis: bool = False,
) -> StagedSourceProposal:
    """Compile and atomically stage one exact candidate without approving it."""

    repository = _repository_root(repository_root)
    source = _contained_directory(repository, source_root)
    destination = _transaction_destination(destination)
    if destination.resolve(strict=False).is_relative_to(repository):
        raise ValueError("proposal destination must be outside the repository")
    _require_nonrepository_transaction_root(destination.parent)
    if os.path.lexists(destination):
        raise FileExistsError(destination)
    if not destination.parent.is_dir():
        raise ValueError("proposal destination parent must already exist")
    timestamp = _declared_timestamp(generated_at)
    if allow_legacy_genesis and family_id != _SYNTHETIC_FAMILY_ID:
        raise ValueError("legacy genesis is limited to the fictional fixture family")
    baseline_commit = _git_commit(repository)
    generator_paths = _family_generator_paths(family_id)
    relevant_paths = _relevant_paths(repository, source, generator_paths)
    source_relative = source.relative_to(repository).as_posix()
    executable_paths = tuple(path for path in relevant_paths if path != source_relative)
    _require_clean_paths(repository, relevant_paths)
    _validate_generator_inputs(repository, baseline_commit, executable_paths)
    _validate_runtime_identity(repository, baseline_commit)
    snapshot_values = _snapshot_values(source_snapshots)

    work: _HeldWorkLock | None = None
    published = False
    try:
        work = _acquire_work_lock(
            destination,
            family_id=family_id,
            created_at=timestamp,
            operation="stage",
        )
        temporary = work.workspace
        baseline_source = temporary / "baseline-source"
        inventory = _materialize_git_source(
            repository,
            baseline_commit,
            source_relative,
            baseline_source,
        )
        _require_live_source_matches(source, inventory)
        family = _resolve_family(family_id, baseline_source, inventory)
        candidates = _candidate_files(family, candidate_files)
        baseline_family_files = _baseline_family_files(baseline_source, family)
        complete_candidates = _complete_candidate_files(
            baseline_source,
            family,
            candidates,
        )
        _validate_candidate_byte_limits(complete_candidates)
        _validate_candidate_review_metadata(
            family,
            complete_candidates,
            None,
            require_verified=verification_status is VerificationStatus.VERIFIED,
        )
        _validate_candidate_review_metadata(
            family,
            candidates,
            reviewed_on.isoformat(),
            require_verified=verification_status is VerificationStatus.VERIFIED,
        )
        if family.family_id == _RULES_FAMILY_ID:
            validate_rules_candidate_source(
                dict(complete_candidates),
                source_snapshots,
                reviewed_on=reviewed_on,
                verification_status=verification_status.value,
            )
        elif family.family_id == _LEGISLATION_FAMILY_ID:
            validate_legislation_candidate_source(
                dict(complete_candidates),
                source_snapshots,
                reviewed_on=reviewed_on,
                verification_status=verification_status.value,
            )
        predecessor = _predecessor(
            baseline_source / family.review_record_path,
            family=family,
            baseline_files=baseline_family_files,
            allow_legacy_genesis=allow_legacy_genesis,
        )
        baseline_source_digest = digest(canonical_bytes(inventory))
        candidate_source = temporary / "candidate-source"
        shutil.copytree(baseline_source, candidate_source, symlinks=True)
        complete_candidates = _complete_candidate_files(
            baseline_source,
            family,
            candidates,
        )
        for relative, content in complete_candidates:
            _write_safe_file(candidate_source, relative, content)
        candidate_inventory = _source_inventory(candidate_source)
        candidate_source_digest = digest(canonical_bytes(candidate_inventory))
        _bind_work_digests(
            work,
            baseline_source_digest=baseline_source_digest,
            candidate_source_digest=candidate_source_digest,
        )
        builds = temporary / "builds"
        builds.mkdir()
        baseline_release = build_release(
            baseline_source,
            builds / "baseline",
        )
        candidate_release = build_release(
            candidate_source,
            builds / "candidate",
        )
        if _source_inventory(baseline_source) != inventory:
            raise ValueError("baseline source changed during proposal compilation")
        if _source_inventory(candidate_source) != candidate_inventory:
            raise ValueError("candidate source changed during proposal compilation")
        baseline_identity, baseline_records = _validated_release(baseline_release)
        candidate_identity, candidate_records = _validated_release(candidate_release)
        semantic_diff = _semantic_diff(baseline_records, candidate_records)
        diff_bytes = canonical_bytes(semantic_diff)
        if len(diff_bytes) > _MAX_DIFF_BYTES:
            raise ValueError("source proposal semantic diff exceeds its byte limit")
        file_changes = _file_changes(
            baseline_family_files,
            complete_candidates,
            family,
        )
        proposal = {
            "schema_version": _PROPOSAL_VERSION,
            "family_id": family.family_id,
            "generated_at": timestamp,
            "reviewed_on": reviewed_on.isoformat(),
            "verification_status": verification_status.value,
            "predecessor": predecessor,
            "baseline": {
                "commit": baseline_commit,
                "source_path": source_relative,
                "source_digest": baseline_source_digest,
                "release": baseline_identity,
            },
            "candidate": {
                "source_digest": candidate_source_digest,
                "release": candidate_identity,
            },
            "generator": {
                "commit": baseline_commit,
                "relevant_tree_clean": True,
                "relevant_paths": list(relevant_paths),
                "lock_sha256": _git_file_sha256(
                    repository,
                    baseline_commit,
                    "uv.lock",
                ),
            },
            "files": file_changes,
            "source_snapshots": snapshot_values,
            "semantic_diff_digest": digest(diff_bytes),
        }
        proposal_bytes = canonical_bytes(proposal)
        if len(proposal_bytes) > _MAX_PROPOSAL_BYTES:
            raise ValueError("source proposal manifest exceeds its byte limit")
        _validate_retained_bundle_sizes(
            baseline_inventory=inventory,
            candidate_inventory=candidate_inventory,
            candidate_files=complete_candidates,
            baseline_artifacts=baseline_release,
            candidate_artifacts=candidate_release,
            proposal_bytes=proposal_bytes,
            diff_bytes=diff_bytes,
        )
        proposal_digest = digest(
            canonical_bytes(
                {
                    "proposal": proposal,
                    "semantic_diff": semantic_diff,
                }
            )
        )
        proposal_root = temporary / "proposal"
        proposal_root.mkdir()
        (proposal_root / "proposal.json").write_bytes(proposal_bytes)
        (proposal_root / "diff.json").write_bytes(diff_bytes)
        shutil.copytree(
            baseline_source,
            proposal_root / "baseline-source",
            symlinks=True,
        )
        shutil.copytree(
            candidate_source,
            proposal_root / "candidate-source",
            symlinks=True,
        )
        artifacts_root = proposal_root / "artifacts"
        shutil.copytree(baseline_release.directory, artifacts_root / "baseline")
        shutil.copytree(candidate_release.directory, artifacts_root / "candidate")
        candidate_root = proposal_root / "candidate"
        candidate_root.mkdir()
        for relative, content in complete_candidates:
            _write_safe_file(candidate_root, relative, content)
        proposal_ready = temporary / "proposal-ready"
        _snapshot_regular_tree(proposal_root, proposal_ready)
        _validated_proposal_bundle(
            proposal_ready,
            expected_proposal_digest=proposal_digest,
            require_approval=False,
        )
        if _git_commit(repository) != baseline_commit:
            raise ValueError("source-review Git baseline changed during staging")
        _require_clean_paths(repository, relevant_paths)
        _validate_generator_inputs(repository, baseline_commit, executable_paths)
        _validate_runtime_identity(repository, baseline_commit)
        _require_live_source_matches(source, inventory)
        _require_nonrepository_transaction_root(destination.parent)
        publish_directory(proposal_ready, destination)
        published = True
    finally:
        if work is not None:
            _release_work_lock(work)

    if not published:
        raise AssertionError("source proposal returned before publication")

    return StagedSourceProposal(
        directory=destination,
        proposal_json=destination / "proposal.json",
        diff_json=destination / "diff.json",
        candidate_directory=destination / "candidate",
        proposal_digest=proposal_digest,
    )


def approve_source_proposal(
    proposal_directory: Path,
    destination: Path,
    *,
    repository_root: Path,
    expected_proposal_digest: str,
    reviewer_id: str,
    reviewer_kind: str,
    reviewed_on: date,
) -> ApprovedSourceProposal:
    """Approve one exact staged proposal without changing its evidence."""

    repository = _repository_root(repository_root)
    source = _transaction_destination(proposal_directory)
    if source.is_symlink() or not source.is_dir() or source.resolve() != source:
        raise ValueError("staged proposal must be a regular directory")
    destination = _transaction_destination(destination)
    if source == destination:
        raise ValueError("approval destination must differ from the proposal")
    if source.parent != destination.parent:
        raise ValueError(
            "approval and proposal must share one nonrepository transaction root"
        )
    _require_nonrepository_transaction_root(source.parent)
    if destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError("approval destination must not contain the proposal")
    if os.path.lexists(destination):
        raise FileExistsError(destination)
    if not isinstance(reviewed_on, date) or isinstance(reviewed_on, datetime):
        raise TypeError("approval review date must be a date")
    reviewed_on_text = reviewed_on.isoformat()
    timestamp = f"{reviewed_on_text}T00:00:00Z"
    reviewer = _reviewer_value(reviewer_id, reviewer_kind)
    expected_proposal_digest = _required_digest(
        expected_proposal_digest,
        label="expected proposal",
    )
    preliminary = _read_canonical_regular_json(
        source / "proposal.json",
        max_bytes=_MAX_PROPOSAL_BYTES,
        label="proposal",
    )
    family_id = preliminary.get("family_id")
    if not isinstance(family_id, str):
        raise ValueError("source proposal family is invalid")

    work: _HeldWorkLock | None = None
    published = False
    approval: dict[str, object] | None = None
    try:
        work = _acquire_work_lock(
            destination,
            family_id=family_id,
            created_at=timestamp,
            operation="approve",
        )
        snapshot = work.workspace / "staged-proposal"
        _snapshot_regular_tree(source, snapshot)
        proposal, semantic_diff, candidate_files = _validated_proposal_bundle(
            snapshot,
            expected_proposal_digest=expected_proposal_digest,
        )
        _validate_git_baseline(
            repository,
            snapshot,
            work.workspace / "committed-baseline",
            proposal,
        )
        _validate_recompiled_sources(
            snapshot,
            work.workspace / "recompiled",
            proposal,
        )
        if proposal["family_id"] != family_id:
            raise ValueError("source proposal changed while approval began")
        if proposal["reviewed_on"] != reviewed_on_text:
            raise ValueError("approval date does not match the proposed review date")
        accepted_files = _accepted_file_values(candidate_files)
        approval = {
            "schema_version": _APPROVAL_VERSION,
            "record_kind": "approval",
            "family_id": family_id,
            "proposal_digest": expected_proposal_digest,
            "reviewer": reviewer,
            "reviewed_on": reviewed_on_text,
            "accepted_files": accepted_files,
            "proposal": proposal,
            "semantic_diff": semantic_diff,
        }
        approval_bytes = canonical_bytes(approval)
        if len(approval_bytes) > _MAX_APPROVAL_BYTES:
            raise ValueError("source approval exceeds its aggregate byte limit")
        _validate_approval_record(approval, expected_family_id=family_id)
        approved_root = work.workspace / "approved"
        shutil.copytree(snapshot, approved_root, symlinks=True)
        (approved_root / "approval.json").write_bytes(approval_bytes)
        validated_proposal, validated_diff, validated_candidates = (
            _validated_proposal_bundle(
                approved_root,
                expected_proposal_digest=expected_proposal_digest,
                allowed_root_files=frozenset({"approval.json"}),
            )
        )
        if (
            validated_proposal != proposal
            or validated_diff != semantic_diff
            or validated_candidates != candidate_files
        ):
            raise ValueError("approved proposal evidence changed before publication")
        validated_approval = _read_canonical_regular_json(
            approved_root / "approval.json",
            max_bytes=_MAX_APPROVAL_BYTES,
            label="approval",
        )
        _validate_approval_record(
            validated_approval,
            expected_family_id=family_id,
        )
        if validated_approval != approval:
            raise ValueError("source approval changed before publication")
        _require_nonrepository_transaction_root(destination.parent)
        publish_directory(approved_root, destination)
        published = True
    finally:
        if work is not None:
            _release_work_lock(work)

    if not published or approval is None:
        raise AssertionError("source approval returned before publication")
    approval_json = destination / "approval.json"
    return ApprovedSourceProposal(
        directory=destination,
        approval_json=approval_json,
        proposal_json=destination / "proposal.json",
        diff_json=destination / "diff.json",
        candidate_directory=destination / "candidate",
        approval_digest=file_digest(approval_json),
    )


def prepare_source_change(
    approved_directory: Path,
    destination: Path,
    *,
    repository_root: Path,
    expected_approval_digest: str,
    target_ref: str,
) -> PreparedSourceChange:
    """Prepare one exact approved family in a detached linked worktree."""

    repository = _repository_root(repository_root)
    approved = _transaction_destination(approved_directory)
    if approved.is_symlink() or not approved.is_dir() or approved.resolve() != approved:
        raise ValueError("approved proposal must be a regular directory")
    _require_nonrepository_transaction_root(approved.parent)
    destination = _transaction_destination(destination)
    if destination == approved or destination.is_relative_to(approved):
        raise ValueError("prepared worktree must be separate from its approval")
    if destination.resolve(strict=False).is_relative_to(repository):
        raise ValueError("prepared worktree must remain outside the repository")
    _require_nonrepository_transaction_root(destination.parent)
    _require_private_directory(destination.parent)
    if os.path.lexists(destination):
        raise FileExistsError(destination)
    expected_approval_digest = _required_digest(
        expected_approval_digest,
        label="expected approval",
    )
    target_ref = _target_branch_ref(target_ref)

    with tempfile.TemporaryDirectory(prefix="on-civil-source-prepare-") as raw_temp:
        temporary = Path(raw_temp).resolve(strict=True)
        _require_private_directory(temporary)
        hooks = temporary / "empty-hooks"
        hooks.mkdir(mode=0o700)
        _require_private_directory(hooks)
        with _git_policy(hooks):
            snapshot = temporary / "approved"
            _snapshot_regular_tree(approved, snapshot)
            approval_path = snapshot / "approval.json"
            approval, approval_bytes = _read_canonical_regular_json_with_bytes(
                approval_path,
                max_bytes=_MAX_APPROVAL_BYTES,
                label="approval",
            )
            if digest(approval_bytes) != expected_approval_digest:
                raise ValueError("approved proposal does not match the expected digest")
            family_id = approval.get("family_id")
            if not isinstance(family_id, str):
                raise ValueError("source approval family is invalid")
            _validate_approval_record(approval, expected_family_id=family_id)
            proposal_digest = _required_digest(
                approval.get("proposal_digest"),
                label="approved proposal",
            )
            proposal, semantic_diff, candidate_files = _validated_proposal_bundle(
                snapshot,
                expected_proposal_digest=proposal_digest,
                allowed_root_files=frozenset({"approval.json"}),
            )
            if (
                approval.get("proposal") != proposal
                or approval.get("semantic_diff") != semantic_diff
            ):
                raise ValueError("source approval differs from its retained evidence")
            _validate_git_baseline(
                repository,
                snapshot,
                temporary / "committed-baseline",
                proposal,
                validate_live_inputs=False,
            )
            _validate_recompiled_sources(
                snapshot,
                temporary / "recompiled",
                proposal,
            )
            base_commit = _validate_preparation_base(
                repository,
                snapshot,
                proposal,
                target_ref,
            )
            baseline_inventory = _source_inventory(snapshot / "baseline-source")
            family = _resolve_family(
                family_id,
                snapshot / "baseline-source",
                baseline_inventory,
            )
            baseline = proposal.get("baseline")
            if not isinstance(baseline, dict) or not isinstance(
                baseline.get("source_path"), str
            ):
                raise ValueError("source approval baseline is invalid")
            source_path = _safe_relative_path(str(baseline["source_path"]))
            updates = _prepared_updates(
                source_path,
                family,
                candidate_files,
                approval_bytes,
            )
            tree_object = _prepared_tree_object(
                repository,
                base_commit,
                updates,
                temporary / "expected-index",
            )
            lock_reason = _preparation_lock_reason(
                base_commit=base_commit,
                target_ref=target_ref,
                approval_digest=expected_approval_digest,
                tree_object=tree_object,
            )

            reserved_identity: tuple[int, int] | None = None
            linked_identity: _LinkedWorktreeIdentity | None = None
            try:
                _require_nonrepository_transaction_root(destination.parent)
                _require_private_directory(destination.parent)
                os.mkdir(destination, mode=0o700)
                reserved_identity = _platform_directory_identity(destination)
                _require_private_directory(destination)
                _require_nonrepository_transaction_root(destination.parent)
                _add_linked_worktree(
                    repository,
                    destination,
                    base_commit,
                    lock_reason,
                )
                linked_identity = _linked_worktree_identity(
                    repository,
                    destination,
                    reserved_identity,
                    base_commit,
                    lock_reason,
                )
                _populate_linked_worktree(
                    repository,
                    destination,
                    base_commit,
                    updates,
                )
                if _git(destination, "write-tree") != tree_object:
                    raise ValueError("prepared Git tree differs from its approved tree")
                prepared_source = destination / PurePosixPath(source_path)
                prepared_release = build_release(
                    prepared_source,
                    temporary / "prepared-release",
                )
                prepared_identity, _prepared_records = _validated_release(
                    prepared_release
                )
                candidate = proposal.get("candidate")
                if not isinstance(candidate, dict) or (
                    prepared_identity != candidate.get("release")
                ):
                    raise ValueError(
                        "prepared source differs from its approved release identity"
                    )
                _validate_prepared_worktree(
                    repository,
                    destination,
                    linked_identity,
                    base_commit,
                    tree_object,
                    lock_reason,
                )
                _require_nonrepository_transaction_root(destination.parent)
                _require_private_directory(destination.parent)
                _validate_preparation_base(
                    repository,
                    snapshot,
                    proposal,
                    target_ref,
                    expected_commit=base_commit,
                )
                _validate_prepared_worktree(
                    repository,
                    destination,
                    linked_identity,
                    base_commit,
                    tree_object,
                    lock_reason,
                )
            except BaseException as operation_error:
                if (
                    linked_identity is None
                    and reserved_identity is not None
                    and os.path.lexists(destination)
                ):
                    with suppress(OSError, RuntimeError, ValueError):
                        linked_identity = _linked_worktree_identity(
                            repository,
                            destination,
                            reserved_identity,
                            base_commit,
                            lock_reason,
                        )
                try:
                    _cleanup_failed_preparation(
                        repository,
                        destination,
                        reserved_identity=reserved_identity,
                        linked_identity=linked_identity,
                    )
                except BaseException as cleanup_error:
                    if isinstance(operation_error, Exception) and isinstance(
                        cleanup_error, Exception
                    ):
                        raise ExceptionGroup(
                            "source preparation and cleanup both failed",
                            [operation_error, cleanup_error],
                        ) from None
                    raise BaseExceptionGroup(
                        "source preparation and cleanup both failed",
                        [operation_error, cleanup_error],
                    ) from None
                raise

            prepared_approval = prepared_source / family.review_record_path
            return PreparedSourceChange(
                directory=destination,
                source_directory=prepared_source,
                approval_json=prepared_approval,
                base_commit=base_commit,
                target_ref=target_ref,
                approval_digest=expected_approval_digest,
                tree_object=tree_object,
            )


def _candidate_files(
    family: _SourceFamily,
    values: Mapping[str, bytes],
) -> tuple[tuple[str, bytes], ...]:
    normalized: dict[str, bytes] = {}
    folded: dict[str, str] = {}
    allowed = {*family.owned_paths, *family.companion_paths}
    for raw_path, content in values.items():
        path = _safe_relative_path(raw_path)
        if path in normalized:
            raise ValueError(f"candidate repeats a normalized path: {path}")
        prior = folded.get(path.casefold())
        if prior is not None:
            raise ValueError(
                f"candidate paths collide on case-insensitive systems: {prior}, {path}"
            )
        if path not in allowed:
            raise ValueError(f"candidate path is outside the source family: {path}")
        if not isinstance(content, bytes):
            raise TypeError("candidate source content must be bytes")
        _canonical_source_bytes(path, content)
        normalized[path] = content
        folded[path.casefold()] = path
    missing_owned = set(family.owned_paths) - set(normalized)
    if missing_owned:
        raise ValueError(
            "candidate is missing owned files: " + ", ".join(sorted(missing_owned))
        )
    return tuple(sorted(normalized.items()))


def _baseline_family_files(
    source: Path,
    family: _SourceFamily,
) -> tuple[tuple[str, bytes], ...]:
    files: list[tuple[str, bytes]] = []
    for relative in sorted((*family.owned_paths, *family.companion_paths)):
        content = (source / relative).read_bytes()
        _canonical_source_bytes(relative, content)
        files.append((relative, content))
    return tuple(files)


def _complete_candidate_files(
    source: Path,
    family: _SourceFamily,
    candidates: tuple[tuple[str, bytes], ...],
) -> tuple[tuple[str, bytes], ...]:
    supplied = dict(candidates)
    complete: list[tuple[str, bytes]] = []
    for relative in sorted((*family.owned_paths, *family.companion_paths)):
        content = supplied.get(relative, (source / relative).read_bytes())
        _canonical_source_bytes(relative, content)
        complete.append((relative, content))
    return tuple(complete)


def _review_metadata_files(
    family: _SourceFamily,
    files: tuple[tuple[str, bytes], ...],
    file_changes: object,
) -> tuple[tuple[str, bytes], ...]:
    if not isinstance(file_changes, list):
        raise ValueError("source proposal files are invalid")
    required = set(family.owned_paths)
    companions = set(family.companion_paths)
    for item in file_changes:
        if not isinstance(item, dict):
            raise ValueError("source proposal file entry is invalid")
        path = item.get("path")
        if (
            path in companions
            and (
                item.get("before_sha256") != item.get("after_sha256")
                or item.get("before_bytes") != item.get("after_bytes")
            )
        ):
            required.add(str(path))
    return tuple(item for item in files if item[0] in required)


def _validate_candidate_byte_limits(
    files: tuple[tuple[str, bytes], ...],
) -> None:
    total = 0
    for _path, content in files:
        total += len(content)
        if len(content) > _MAX_SOURCE_FILE_BYTES:
            raise ValueError("candidate source file exceeds its byte limit")
        if total > _MAX_SOURCE_FAMILY_BYTES:
            raise ValueError("candidate source family exceeds its byte limit")


def _validate_retained_bundle_sizes(
    *,
    baseline_inventory: tuple[dict[str, object], ...],
    candidate_inventory: tuple[dict[str, object], ...],
    candidate_files: tuple[tuple[str, bytes], ...],
    baseline_artifacts: ReleaseArtifacts,
    candidate_artifacts: ReleaseArtifacts,
    proposal_bytes: bytes,
    diff_bytes: bytes,
) -> None:
    total = (
        len(proposal_bytes)
        + len(diff_bytes)
        + sum(len(content) for _path, content in candidate_files)
    )
    entry_count = 2 + len(candidate_files)
    for inventory in (baseline_inventory, candidate_inventory):
        entry_count += len(inventory)
        for item in inventory:
            length = item.get("bytes")
            if (
                not isinstance(length, int)
                or isinstance(length, bool)
                or length < 0
                or length > _MAX_BUNDLE_FILE_BYTES
            ):
                raise ValueError("retained source snapshot exceeds its file limit")
            total += length
    for artifacts in (baseline_artifacts, candidate_artifacts):
        for path in (
            artifacts.release_json,
            artifacts.manifest_json,
            artifacts.registry_sqlite,
        ):
            if path.is_symlink() or not path.is_file():
                raise ValueError("retained release artifact is unsafe")
            length = path.stat().st_size
            if length > _MAX_BUNDLE_FILE_BYTES:
                raise ValueError("retained release artifact exceeds its file limit")
            total += length
            entry_count += 1
    if total > _MAX_STAGED_BUNDLE_BYTES:
        raise ValueError("retained source proposal exceeds its aggregate byte limit")
    if entry_count > _MAX_BUNDLE_ENTRIES:
        raise ValueError("retained source proposal exceeds its entry-count limit")


def _file_changes(
    baseline: tuple[tuple[str, bytes], ...],
    candidates: tuple[tuple[str, bytes], ...],
    family: _SourceFamily,
) -> list[dict[str, object]]:
    baseline_files = dict(baseline)
    companions = set(family.companion_paths)
    return [
        {
            "path": relative,
            "owner": "companion" if relative in companions else "generated",
            "before_sha256": _sha256(baseline_files[relative]),
            "before_bytes": len(baseline_files[relative]),
            "after_sha256": _sha256(content),
            "after_bytes": len(content),
        }
        for relative, content in candidates
    ]


def _semantic_diff(
    before: dict[tuple[str, str], dict[str, Any]],
    after: dict[tuple[str, str], dict[str, Any]],
) -> dict[str, object]:
    keys = sorted(set(before) | set(after))
    substantive: list[dict[str, object]] = []
    currentness: list[dict[str, object]] = []
    review_metadata: list[dict[str, object]] = []
    for key in keys:
        old = before.get(key)
        new = after.get(key)
        if (
            old is not None
            and new is not None
            and (old["content_id"] == new["content_id"])
        ):
            continue
        if old is None or new is None:
            substantive.append(
                {
                    "record_kind": key[0],
                    "record_id": key[1],
                    "change": "added" if old is None else "removed",
                    "before": old,
                    "after": new,
                }
            )
            continue
        old_payload = _payload(old)
        new_payload = _payload(new)
        changed_fields = _changed_fields(old_payload, new_payload)
        compact = {
            "record_kind": key[0],
            "record_id": key[1],
            "before_content_id": old["content_id"],
            "after_content_id": new["content_id"],
            "changed_fields": list(changed_fields),
        }
        if _without_fields(old_payload, _REVIEW_FIELDS) == _without_fields(
            new_payload,
            _REVIEW_FIELDS,
        ):
            review_metadata.append(compact)
        elif _without_fields(
            old_payload,
            _REVIEW_FIELDS | _CURRENTNESS_FIELDS,
        ) == _without_fields(
            new_payload,
            _REVIEW_FIELDS | _CURRENTNESS_FIELDS,
        ):
            currentness.append(compact)
        else:
            substantive.append(
                {
                    "record_kind": key[0],
                    "record_id": key[1],
                    "change": "changed",
                    "before": old,
                    "after": new,
                    "changed_fields": list(changed_fields),
                }
            )
    return {
        "schema_version": _DIFF_VERSION,
        "summary": {
            "substantive": len(substantive),
            "source_currentness_only": len(currentness),
            "review_metadata_only": len(review_metadata),
        },
        "substantive": substantive,
        "source_currentness_only": currentness,
        "review_metadata_only": review_metadata,
    }


def _records(value: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    records = value.get("records")
    if not isinstance(records, list):
        raise ValueError("release records are invalid")
    indexed: dict[tuple[str, str], dict[str, Any]] = {}
    for item in records:
        if not isinstance(item, dict):
            raise ValueError("release record is invalid")
        _validate_diff_release_record(item)
        kind = item.get("record_kind")
        record_id = item.get("record_id")
        content_id = item.get("content_id")
        payload = item.get("payload")
        if (
            not isinstance(kind, str)
            or not isinstance(record_id, str)
            or not isinstance(content_id, str)
            or not isinstance(payload, dict)
        ):
            raise ValueError("release record is invalid")
        key = (kind, record_id)
        if key in indexed:
            raise ValueError("release contains duplicate records")
        indexed[key] = item
    return indexed


def _payload(record: dict[str, Any]) -> dict[str, Any]:
    payload = record["payload"]
    if not isinstance(payload, dict):
        raise ValueError("release record payload is invalid")
    return payload


def _without_fields(value: object, excluded: frozenset[str]) -> object:
    if isinstance(value, dict):
        return {
            key: _without_fields(item, excluded)
            for key, item in value.items()
            if key not in excluded
        }
    if isinstance(value, list):
        return [_without_fields(item, excluded) for item in value]
    return value


def _changed_fields(before: object, after: object, prefix: str = "") -> tuple[str, ...]:
    if isinstance(before, dict) and isinstance(after, dict):
        fields: list[str] = []
        for key in sorted(set(before) | set(after)):
            path = f"{prefix}.{key}" if prefix else key
            if key not in before or key not in after:
                fields.append(path)
            else:
                fields.extend(_changed_fields(before[key], after[key], path))
        return tuple(fields)
    if isinstance(before, list) and isinstance(after, list):
        fields = []
        for index in range(max(len(before), len(after))):
            path = f"{prefix}[{index}]"
            if index >= len(before) or index >= len(after):
                fields.append(path)
            else:
                fields.extend(_changed_fields(before[index], after[index], path))
        return tuple(fields)
    return () if before == after else (prefix,)


def _source_inventory(root: Path) -> tuple[dict[str, object], ...]:
    if root.is_symlink() or not root.is_dir():
        raise ValueError("source root must be a regular directory")
    source_root = root.resolve()
    files: list[tuple[str, Path]] = []

    def visit(directory: Path, relative: PurePosixPath) -> None:
        _validated_directory_identity(directory, source_root)
        try:
            entries = sorted(os.scandir(directory), key=lambda item: item.name)
        except OSError as error:
            raise ValueError("source tree could not be inventoried") from error
        for entry in entries:
            child_relative = relative / entry.name
            rendered = _safe_relative_path(child_relative.as_posix())
            if entry.is_symlink():
                raise ValueError(f"source tree contains a symlink: {rendered}")
            if entry.is_dir(follow_symlinks=False):
                visit(Path(entry.path), child_relative)
            elif entry.is_file(follow_symlinks=False):
                files.append((rendered, Path(entry.path)))
            else:
                raise ValueError(f"source tree contains a non-regular path: {rendered}")

    visit(source_root, PurePosixPath())
    files.sort(key=lambda item: item[0])
    _reject_casefold_collisions(tuple(path for path, _ in files))
    inventory: list[dict[str, object]] = []
    for relative, path in files:
        content = _read_bounded_regular_file(
            path,
            max_bytes=_MAX_BUNDLE_FILE_BYTES,
            label="inventoried file",
            root=source_root,
        )
        inventory.append(
            {
                "path": relative,
                "sha256": _sha256(content),
                "bytes": len(content),
            }
        )
    return tuple(inventory)


def _snapshot_regular_tree(source: Path, destination: Path) -> None:
    """Copy one untrusted proposal tree under explicit regular-file bounds."""

    if source.is_symlink() or not source.is_dir():
        raise ValueError("staged proposal snapshot is unsafe")
    source_root = source.resolve()
    destination.mkdir(mode=0o700)
    entry_count = 0
    byte_count = 0

    def visit(
        source_directory: Path,
        target_directory: Path,
        relative: PurePosixPath,
        depth: int,
        expected_identity: tuple[int, int, int, int, int] | None = None,
    ) -> None:
        nonlocal entry_count, byte_count
        if depth > _MAX_BUNDLE_DEPTH:
            raise ValueError("staged proposal exceeds its directory-depth limit")
        before = _validated_directory_identity(source_directory, source_root)
        if expected_identity is not None and before != expected_identity:
            raise ValueError("staged proposal directory changed while it was copied")
        try:
            entries = sorted(os.scandir(source_directory), key=lambda item: item.name)
        except OSError as error:
            raise ValueError("staged proposal could not be copied") from error
        if not entries:
            raise ValueError("staged proposal contains an empty directory")
        for entry in entries:
            entry_count += 1
            if entry_count > _MAX_BUNDLE_ENTRIES:
                raise ValueError("staged proposal exceeds its entry-count limit")
            child_relative = relative / entry.name
            rendered = _safe_relative_path(child_relative.as_posix())
            if entry.is_symlink():
                raise ValueError(f"staged proposal contains a symlink: {rendered}")
            target = target_directory / entry.name
            if entry.is_dir(follow_symlinks=False):
                child_identity = _validated_directory_identity(
                    Path(entry.path),
                    source_root,
                )
                target.mkdir(mode=0o700)
                visit(
                    Path(entry.path),
                    target,
                    child_relative,
                    depth + 1,
                    child_identity,
                )
                continue
            if not entry.is_file(follow_symlinks=False):
                raise ValueError(
                    f"staged proposal contains a non-regular path: {rendered}"
                )
            content = _read_bounded_regular_file(
                Path(entry.path),
                max_bytes=_MAX_BUNDLE_FILE_BYTES,
                label="staged proposal file",
                root=source_root,
            )
            byte_count += len(content)
            if byte_count > _MAX_BUNDLE_BYTES:
                raise ValueError("staged proposal exceeds its aggregate byte limit")
            target.write_bytes(content)
        if _validated_directory_identity(source_directory, source_root) != before:
            raise ValueError("staged proposal directory changed while it was copied")

    visit(source, destination, PurePosixPath(), 0)


def _read_bounded_regular_file(
    path: Path,
    *,
    max_bytes: int,
    label: str,
    root: Path,
) -> bytes:
    _require_path_inside_regular_tree(path, root)
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if hasattr(os, "O_NONBLOCK"):
        flags |= os.O_NONBLOCK
    try:
        descriptor = os.open(path, flags)
    except OSError as error:
        raise ValueError(f"{label} is unsafe") from error
    try:
        path_status = os.stat(path, follow_symlinks=False)
        before = os.fstat(descriptor)
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        if (
            not stat.S_ISREG(path_status.st_mode)
            or not stat.S_ISREG(before.st_mode)
            or bool(
                reparse_flag
                and (
                    getattr(path_status, "st_file_attributes", 0)
                    | getattr(before, "st_file_attributes", 0)
                )
                & reparse_flag
            )
            or path_status.st_nlink != 1
            or before.st_nlink != 1
            or (path_status.st_dev, path_status.st_ino)
            != (before.st_dev, before.st_ino)
            or before.st_size > max_bytes
        ):
            raise ValueError(f"{label} is unsafe or too large")
        chunks: list[bytes] = []
        remaining = max_bytes + 1
        while remaining:
            chunk = os.read(descriptor, min(1024 * 1024, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        content = b"".join(chunks)
        after = os.fstat(descriptor)
        final_path_status = os.stat(path, follow_symlinks=False)
        if len(content) > max_bytes:
            raise ValueError(f"{label} exceeds its byte limit")
        stable = (
            before.st_dev,
            before.st_ino,
            before.st_size,
            before.st_mtime_ns,
            before.st_ctime_ns,
            before.st_nlink,
        )
        if (
            bool(
                reparse_flag
                and (
                    getattr(after, "st_file_attributes", 0)
                    | getattr(final_path_status, "st_file_attributes", 0)
                )
                & reparse_flag
            )
            or stable
            != (
                after.st_dev,
                after.st_ino,
                after.st_size,
                after.st_mtime_ns,
                after.st_ctime_ns,
                after.st_nlink,
            )
            or (after.st_dev, after.st_ino, after.st_nlink)
            != (
                final_path_status.st_dev,
                final_path_status.st_ino,
                final_path_status.st_nlink,
            )
        ):
            raise ValueError(f"{label} changed while it was copied")
        _require_path_inside_regular_tree(path, root)
        return content
    except OSError as error:
        raise ValueError(f"{label} could not be read") from error
    finally:
        os.close(descriptor)


def _validated_directory_identity(
    path: Path,
    root: Path,
) -> tuple[int, int, int, int, int]:
    try:
        status = os.stat(path, follow_symlinks=False)
        resolved = path.resolve(strict=True)
    except OSError as error:
        raise ValueError("staged proposal directory is unsafe") from error
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    attributes = getattr(status, "st_file_attributes", 0)
    is_junction = getattr(path, "is_junction", lambda: False)()
    if (
        not stat.S_ISDIR(status.st_mode)
        or stat.S_ISLNK(status.st_mode)
        or bool(reparse_flag and attributes & reparse_flag)
        or is_junction
        or not resolved.is_relative_to(root)
    ):
        raise ValueError("staged proposal directory is unsafe")
    return (
        status.st_dev,
        status.st_ino,
        status.st_mtime_ns,
        status.st_ctime_ns,
        status.st_nlink,
    )


def _require_path_inside_regular_tree(path: Path, root: Path) -> None:
    try:
        resolved = path.resolve(strict=True)
    except OSError as error:
        raise ValueError("staged proposal file is unsafe") from error
    if not resolved.is_relative_to(root):
        raise ValueError("staged proposal file escapes its transaction root")
    cursor = root
    for component in path.relative_to(root).parts[:-1]:
        cursor /= component
        _validated_directory_identity(cursor, root)


def _snapshot_values(
    snapshots: tuple[SourceSnapshot, ...],
) -> list[dict[str, object]]:
    if not snapshots:
        raise ValueError("source proposal requires source snapshot provenance")
    for snapshot in snapshots:
        _validate_snapshot(snapshot)
    ordered = sorted(
        (snapshot.provenance_value() for snapshot in snapshots),
        key=lambda value: (
            str(value["requested_url"]),
            str(value["final_url"]),
        ),
    )
    requested = [str(value["requested_url"]) for value in ordered]
    if len(requested) != len(set(requested)):
        raise ValueError("source proposal repeats a requested URL")
    return ordered


def _validate_snapshot(snapshot: SourceSnapshot) -> None:
    urls = (
        snapshot.requested_url,
        *snapshot.redirect_urls,
        snapshot.final_url,
    )
    for url in urls:
        parsed = urlsplit(url)
        if (
            parsed.scheme.casefold() != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in {None, 443}
            or parsed.fragment
        ):
            raise ValueError("source snapshot URL is invalid")
    raw = snapshot.text.encode("utf-8")
    if snapshot.raw_byte_length != len(raw):
        raise ValueError("source snapshot byte length does not match its text")
    if snapshot.raw_sha256 != _sha256(raw):
        raise ValueError("source snapshot raw digest does not match its text")
    if snapshot.text_sha256 != _sha256(raw):
        raise ValueError("source snapshot text digest does not match its text")
    if not snapshot.content_type or snapshot.content_type != (
        snapshot.content_type.strip().casefold()
    ):
        raise ValueError("source snapshot content type is invalid")


def _validated_proposal_bundle(
    directory: Path,
    *,
    expected_proposal_digest: str,
    allowed_root_files: frozenset[str] = frozenset(),
    require_approval: bool = True,
) -> tuple[
    dict[str, Any],
    dict[str, Any],
    tuple[tuple[str, bytes], ...],
]:
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("staged proposal snapshot is unsafe")
    proposal = _read_canonical_regular_json(
        directory / "proposal.json",
        max_bytes=_MAX_PROPOSAL_BYTES,
        label="proposal",
    )
    semantic_diff = _read_canonical_regular_json(
        directory / "diff.json",
        max_bytes=_MAX_DIFF_BYTES,
        label="semantic diff",
    )
    expected_files = _validate_proposal_record(
        proposal,
        semantic_diff,
        require_verified=require_approval,
    )
    actual_digest = digest(
        canonical_bytes(
            {
                "proposal": proposal,
                "semantic_diff": semantic_diff,
            }
        )
    )
    if actual_digest != expected_proposal_digest:
        raise ValueError("staged proposal does not match the reviewed digest")
    baseline_source = directory / "baseline-source"
    candidate_source = directory / "candidate-source"
    baseline_inventory = _source_inventory(baseline_source)
    candidate_inventory = _source_inventory(candidate_source)
    if tuple(item["path"] for item in baseline_inventory) != tuple(
        item["path"] for item in candidate_inventory
    ):
        raise ValueError("staged proposal source snapshots have different paths")
    baseline = proposal["baseline"]
    candidate_value = proposal["candidate"]
    if (
        not isinstance(baseline, dict)
        or digest(canonical_bytes(baseline_inventory)) != baseline.get("source_digest")
        or not isinstance(candidate_value, dict)
        or digest(canonical_bytes(candidate_inventory))
        != candidate_value.get("source_digest")
    ):
        raise ValueError("staged proposal source snapshot identity differs")
    family = _resolve_family(
        str(proposal["family_id"]),
        baseline_source,
        baseline_inventory,
    )
    family_paths = tuple(sorted((*family.owned_paths, *family.companion_paths)))
    family_path_set = set(family_paths)
    baseline_by_path = {str(item["path"]): item for item in baseline_inventory}
    candidate_by_path = {str(item["path"]): item for item in candidate_inventory}
    if any(
        candidate_by_path[path] != baseline_item
        for path, baseline_item in baseline_by_path.items()
        if path not in family_path_set
    ):
        raise ValueError("candidate source changed a path outside its source family")
    expected_paths = tuple(str(item["path"]) for item in expected_files)
    if expected_paths != family_paths:
        raise ValueError("staged proposal does not contain the complete source family")
    baseline_family_files = _baseline_family_files(baseline_source, family)
    predecessor_value = proposal["predecessor"]
    if not isinstance(predecessor_value, dict):
        raise ValueError("staged proposal predecessor is invalid")
    expected_predecessor = _predecessor(
        baseline_source / family.review_record_path,
        family=family,
        baseline_files=baseline_family_files,
        allow_legacy_genesis=(
            family.family_id == _SYNTHETIC_FAMILY_ID
            and predecessor_value.get("kind") == "legacy_genesis"
        ),
    )
    if predecessor_value != expected_predecessor:
        raise ValueError("staged proposal predecessor differs from its baseline")
    candidate_family_files = _baseline_family_files(candidate_source, family)
    if proposal["files"] != _file_changes(
        baseline_family_files,
        candidate_family_files,
        family,
    ):
        raise ValueError(
            "staged proposal file evidence differs from its source snapshots"
        )
    candidate = directory / "candidate"
    inventory = _source_inventory(candidate)
    actual_paths = tuple(str(item["path"]) for item in inventory)
    if actual_paths != expected_paths:
        raise ValueError("staged proposal candidate family is incomplete")
    candidate_files: list[tuple[str, bytes]] = []
    for expected in expected_files:
        relative = str(expected["path"])
        content = (candidate / relative).read_bytes()
        _canonical_source_bytes(relative, content)
        if _sha256(content) != expected["sha256"] or len(content) != expected["bytes"]:
            raise ValueError("staged proposal candidate bytes changed")
        candidate_files.append((relative, content))
    root_inventory = _source_inventory(directory)
    allowed = {
        "proposal.json",
        "diff.json",
        *(f"candidate/{path}" for path in expected_paths),
        *(f"baseline-source/{item['path']}" for item in baseline_inventory),
        *(f"candidate-source/{item['path']}" for item in candidate_inventory),
        "artifacts/baseline/release.json",
        "artifacts/baseline/manifest.json",
        "artifacts/baseline/registry.sqlite3",
        "artifacts/candidate/release.json",
        "artifacts/candidate/manifest.json",
        "artifacts/candidate/registry.sqlite3",
        *allowed_root_files,
    }
    if {str(item["path"]) for item in root_inventory} != allowed:
        raise ValueError("staged proposal contains unexpected files")
    bundle_limit = (
        _MAX_BUNDLE_BYTES
        if "approval.json" in allowed_root_files
        else _MAX_STAGED_BUNDLE_BYTES
    )
    bundle_bytes = 0
    for item in root_inventory:
        length = item["bytes"]
        if not isinstance(length, int) or isinstance(length, bool):
            raise ValueError("staged proposal file length is invalid")
        bundle_bytes += length
    if bundle_bytes > bundle_limit:
        raise ValueError("staged proposal exceeds its aggregate byte limit")
    reviewed_on = str(proposal["reviewed_on"])
    require_full_verification = (
        require_approval
        or proposal["verification_status"] == VerificationStatus.VERIFIED.value
    )
    _validate_candidate_review_metadata(
        family,
        tuple(candidate_files),
        None,
        require_verified=require_full_verification,
    )
    _validate_candidate_review_metadata(
        family,
        _review_metadata_files(
            family,
            tuple(candidate_files),
            proposal["files"],
        ),
        reviewed_on,
        require_verified=require_full_verification,
    )
    baseline_artifacts = _retained_release_artifacts(
        directory / "artifacts" / "baseline",
        baseline["release"],
    )
    candidate_artifacts = _retained_release_artifacts(
        directory / "artifacts" / "candidate",
        candidate_value["release"],
    )
    baseline_identity, baseline_records = _validated_release(baseline_artifacts)
    candidate_identity, candidate_records = _validated_release(candidate_artifacts)
    if baseline_identity != baseline["release"]:
        raise ValueError("staged proposal baseline release identity differs")
    if candidate_identity != candidate_value["release"]:
        raise ValueError("staged proposal candidate release identity differs")
    _validate_artifact_sources(baseline_artifacts, baseline_inventory)
    _validate_artifact_sources(candidate_artifacts, candidate_inventory)
    if family.family_id == _OPERATIONAL_FAMILY_ID:
        _validate_operational_manifest_truth(
            candidate_files=tuple(candidate_files),
            candidate_records=candidate_records,
            source_snapshots=proposal["source_snapshots"],
        )
    elif family.family_id == _RULES_FAMILY_ID:
        _validate_rules_snapshot_truth(proposal["source_snapshots"])
        _validate_rules_source_truth(dict(candidate_files))
    elif family.family_id == _LEGISLATION_FAMILY_ID:
        _validate_legislation_snapshot_truth(proposal["source_snapshots"])
        _validate_legislation_source_truth(dict(candidate_files))
    if _semantic_diff(baseline_records, candidate_records) != semantic_diff:
        raise ValueError("staged proposal semantic diff differs from its sources")
    if _source_inventory(baseline_source) != baseline_inventory:
        raise ValueError("staged proposal baseline source changed during validation")
    if _source_inventory(candidate_source) != candidate_inventory:
        raise ValueError("staged proposal candidate source changed during validation")
    return proposal, semantic_diff, tuple(candidate_files)


def _validate_proposal_record(
    proposal: dict[str, Any],
    semantic_diff: dict[str, Any],
    *,
    require_verified: bool = True,
) -> list[dict[str, object]]:
    if (
        set(proposal)
        != {
            "schema_version",
            "family_id",
            "generated_at",
            "reviewed_on",
            "verification_status",
            "predecessor",
            "baseline",
            "candidate",
            "generator",
            "files",
            "source_snapshots",
            "semantic_diff_digest",
        }
        or proposal.get("schema_version") != _PROPOSAL_VERSION
    ):
        raise ValueError("source proposal schema is invalid")
    family_id = proposal.get("family_id")
    if not isinstance(family_id, str):
        raise ValueError("source proposal family is invalid")
    _family_generator_paths(family_id)
    _declared_timestamp_value(proposal.get("generated_at"))
    reviewed_on = _declared_date(proposal.get("reviewed_on"))
    verification_status = proposal.get("verification_status")
    if verification_status not in {
        VerificationStatus.VERIFIED.value,
        VerificationStatus.NEEDS_REVIEW.value,
    }:
        raise ValueError("source proposal verification status is invalid")
    if require_verified and verification_status != VerificationStatus.VERIFIED.value:
        raise ValueError("only a fully verified proposal can be approved")
    _validate_predecessor_value(proposal.get("predecessor"))
    baseline = _validate_proposal_release_side(proposal.get("baseline"), "baseline")
    candidate = _validate_proposal_release_side(
        proposal.get("candidate"),
        "candidate",
    )
    if baseline["release_id"] != candidate["release_id"]:
        raise ValueError("proposal release identity changed")
    _validate_generator_value(proposal.get("generator"), baseline)
    expected_files = _proposal_after_files(proposal.get("files"))
    _validate_snapshot_values(proposal.get("source_snapshots"))
    _validate_semantic_diff(semantic_diff)
    if proposal.get("semantic_diff_digest") != digest(canonical_bytes(semantic_diff)):
        raise ValueError("proposal semantic diff digest does not match")
    if reviewed_on != str(proposal["reviewed_on"]):
        raise AssertionError("declared review date was not canonical")
    return expected_files


def _validate_predecessor_value(value: object) -> None:
    if not isinstance(value, dict) or set(value) != {"kind", "review_digest"}:
        raise ValueError("source proposal predecessor is invalid")
    if value.get("kind") not in {"legacy_genesis", "legacy_baseline", "approval"}:
        raise ValueError("source proposal predecessor kind is invalid")
    review_digest = value.get("review_digest")
    if value.get("kind") == "legacy_genesis":
        if review_digest is not None:
            raise ValueError("legacy genesis cannot name a predecessor digest")
    else:
        _required_digest(review_digest, label="predecessor review")


def _validate_proposal_release_side(
    value: object,
    label: str,
) -> dict[str, Any]:
    required = {"source_digest", "release"}
    if label == "baseline":
        required.update(("commit", "source_path"))
    if not isinstance(value, dict) or set(value) != required:
        raise ValueError(f"proposal {label} identity is invalid")
    _required_digest(value.get("source_digest"), label=f"{label} source")
    if label == "baseline" and (
        not isinstance(value.get("commit"), str)
        or _COMMIT.fullmatch(str(value["commit"])) is None
    ):
        raise ValueError("proposal baseline commit is invalid")
    if label == "baseline":
        source_path = value.get("source_path")
        if not isinstance(source_path, str) or _safe_relative_path(source_path) != (
            source_path
        ):
            raise ValueError("proposal baseline source path is invalid")
    release = value.get("release")
    if not isinstance(release, dict) or set(release) != {
        "release_id",
        "release_digest",
        "registry_logical_digest",
        "release_json_sha256",
        "manifest_json_sha256",
        "registry_sqlite_sha256",
    }:
        raise ValueError(f"proposal {label} release identity is invalid")
    if not isinstance(release.get("release_id"), str):
        raise ValueError(f"proposal {label} release id is invalid")
    for key in set(release) - {"release_id"}:
        _required_digest(release.get(key), label=f"{label} {key}")
    return {**value, "release_id": release["release_id"]}


def _validate_generator_value(value: object, baseline: dict[str, Any]) -> None:
    if not isinstance(value, dict) or set(value) != {
        "commit",
        "relevant_tree_clean",
        "relevant_paths",
        "lock_sha256",
    }:
        raise ValueError("source proposal generator identity is invalid")
    if value.get("commit") != baseline.get("commit"):
        raise ValueError("source proposal generator commit is invalid")
    if value.get("relevant_tree_clean") is not True:
        raise ValueError("source proposal generator tree was not clean")
    paths = value.get("relevant_paths")
    if (
        not isinstance(paths, list)
        or not paths
        or paths != sorted(paths)
        or len(paths) != len(set(paths))
    ):
        raise ValueError("source proposal generator paths are invalid")
    for path in paths:
        if not isinstance(path, str):
            raise ValueError("source proposal generator path is invalid")
        _safe_relative_path(path)
    lock_sha256 = value.get("lock_sha256")
    if not isinstance(lock_sha256, str) or _SHA256.fullmatch(lock_sha256) is None:
        raise ValueError("source proposal lock digest is invalid")


def _proposal_after_files(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list) or not value:
        raise ValueError("source proposal files are invalid")
    accepted: list[dict[str, object]] = []
    paths: list[str] = []
    for item in value:
        if not isinstance(item, dict) or set(item) != {
            "path",
            "owner",
            "before_sha256",
            "before_bytes",
            "after_sha256",
            "after_bytes",
        }:
            raise ValueError("source proposal file entry is invalid")
        path = item.get("path")
        if not isinstance(path, str) or _safe_relative_path(path) != path:
            raise ValueError("source proposal file path is invalid")
        if item.get("owner") not in {"generated", "companion"}:
            raise ValueError("source proposal file owner is invalid")
        for side in ("before", "after"):
            sha256 = item.get(f"{side}_sha256")
            length = item.get(f"{side}_bytes")
            if (
                not isinstance(sha256, str)
                or _SHA256.fullmatch(sha256) is None
                or not isinstance(length, int)
                or isinstance(length, bool)
                or length < 0
            ):
                raise ValueError("source proposal file identity is invalid")
        paths.append(path)
        accepted.append(
            {
                "path": path,
                "sha256": item["after_sha256"],
                "bytes": item["after_bytes"],
            }
        )
    if paths != sorted(paths) or len(paths) != len(set(paths)):
        raise ValueError("source proposal file paths are not canonical")
    return accepted


def _validate_snapshot_values(value: object) -> None:
    if not isinstance(value, list) or not value:
        raise ValueError("source proposal snapshot provenance is invalid")
    requested_urls: list[str] = []
    for snapshot in value:
        if not isinstance(snapshot, dict) or set(snapshot) != {
            "requested_url",
            "redirect_urls",
            "final_url",
            "raw_sha256",
            "raw_byte_length",
            "content_type",
            "text_sha256",
        }:
            raise ValueError("source proposal snapshot fields are invalid")
        urls = [snapshot.get("requested_url"), snapshot.get("final_url")]
        redirects = snapshot.get("redirect_urls")
        if not isinstance(redirects, list):
            raise ValueError("source proposal redirects are invalid")
        urls[1:1] = redirects
        if not all(isinstance(url, str) for url in urls):
            raise ValueError("source proposal snapshot URL is invalid")
        for url in urls:
            parsed = urlsplit(str(url))
            if (
                parsed.scheme.casefold() != "https"
                or not parsed.hostname
                or parsed.username is not None
                or parsed.password is not None
                or parsed.port not in {None, 443}
                or parsed.fragment
            ):
                raise ValueError("source proposal snapshot URL is invalid")
        for key in ("raw_sha256", "text_sha256"):
            item = snapshot.get(key)
            if not isinstance(item, str) or _SHA256.fullmatch(item) is None:
                raise ValueError("source proposal snapshot digest is invalid")
        length = snapshot.get("raw_byte_length")
        content_type = snapshot.get("content_type")
        if (
            not isinstance(length, int)
            or isinstance(length, bool)
            or length < 0
            or not isinstance(content_type, str)
            or not content_type
            or content_type != content_type.strip().casefold()
        ):
            raise ValueError("source proposal snapshot metadata is invalid")
        requested_urls.append(str(snapshot["requested_url"]))
    if requested_urls != sorted(requested_urls) or len(requested_urls) != len(
        set(requested_urls)
    ):
        raise ValueError("source proposal snapshots are not canonical")


def _validate_rules_snapshot_truth(value: object) -> None:
    _validate_v1_snapshot_policy(
        value,
        allowed_hosts=_RULES_V1_SOURCE_HOSTS,
        max_total_bytes=_RULES_V1_MAX_TOTAL_BYTES,
        label="Rules",
        json_source_urls=_RULES_V1_SOURCE_URLS,
    )
    assert isinstance(value, list)
    requested = [snapshot.get("requested_url") for snapshot in value]
    if len(value) != 2 or set(requested) != _RULES_V1_SOURCE_URLS:
        raise ValueError("Rules source provenance is incomplete")


def _validate_rules_source_truth(candidate_files: Mapping[str, bytes]) -> None:
    observed = 0
    observed_authority = False
    for path, content in candidate_files.items():
        document = _load_candidate_document(path, content)
        if not isinstance(document, dict):
            raise ValueError("candidate Rules source record is invalid")
        if path == _RULES_V1_AUTHORITY_PATH:
            provisions = document.get("provisions", [])
            if (
                document.get("authority_id") != _RULES_V1_AUTHORITY_ID
                or document.get("official_url") != _RULES_V1_RULES_URL
                or document.get("official_source") != _RULES_V1_RULES_URL
                or not isinstance(provisions, list)
            ):
                raise ValueError("candidate Rules companion provenance is invalid")
            for provision in provisions:
                locator = (
                    provision.get("official_locator")
                    if isinstance(provision, dict)
                    else None
                )
                if (
                    not isinstance(locator, str)
                    or provision.get("authority_id") != _RULES_V1_AUTHORITY_ID
                    or urldefrag(locator).url != _RULES_V1_RULES_URL
                    or provision.get("official_source") != locator
                ):
                    raise ValueError(
                        "candidate Rules companion provenance is invalid"
                    )
            observed_authority = True
            continue
        if not path.startswith("rule_groups/"):
            raise ValueError("candidate Rules source path is invalid")
        locator = document.get("official_locator")
        provisions = document.get("provisions")
        if (
            document.get("authority_id") != _RULES_V1_AUTHORITY_ID
            or not isinstance(locator, str)
            or urldefrag(locator).url != _RULES_V1_RULES_URL
            or document.get("official_source") != locator
            or not isinstance(provisions, list)
        ):
            raise ValueError("candidate Rules source provenance is invalid")
        for provision in provisions:
            provision_locator = (
                provision.get("official_locator")
                if isinstance(provision, dict)
                else None
            )
            if (
                not isinstance(provision_locator, str)
                or urldefrag(provision_locator).url != _RULES_V1_RULES_URL
            ):
                raise ValueError("candidate Rules provision provenance is invalid")
        observed += 1
    if observed != 90 or not observed_authority:
        raise ValueError("candidate Rules source family is incomplete")


def _validate_legislation_snapshot_truth(value: object) -> None:
    _validate_v1_snapshot_policy(
        value,
        allowed_hosts=_LEGISLATION_V1_SOURCE_HOSTS,
        max_total_bytes=_LEGISLATION_V1_MAX_TOTAL_BYTES,
        label="legislation",
        json_source_urls=LEGISLATION_SOURCE_URLS,
    )
    assert isinstance(value, list)
    requested = [snapshot.get("requested_url") for snapshot in value]
    if len(value) != len(LEGISLATION_SOURCE_URLS) or set(requested) != set(
        LEGISLATION_SOURCE_URLS
    ):
        raise ValueError("legislation source provenance is incomplete")


def _validate_legislation_source_truth(
    candidate_files: Mapping[str, bytes],
) -> None:
    if set(candidate_files) != set(LEGISLATION_PATHS):
        raise ValueError("candidate legislation source family is incomplete")
    for source in LEGISLATION_SOURCES:
        document = _load_candidate_document(
            source.path,
            candidate_files[source.path],
        )
        if not isinstance(document, dict):
            raise ValueError("candidate legislation authority is invalid")
        url = str(source.spec.official_url)
        provisions = document.get("provisions")
        if (
            document.get("authority_id") != source.spec.authority_id
            or document.get("provision_id_prefix")
            != source.spec.provision_id_prefix
            or document.get("authority_kind") != source.spec.authority_kind.value
            or document.get("title") != source.spec.title
            or document.get("citation") != source.spec.identity.citation
            or document.get("official_url") != url
            or document.get("official_source") != url
            or not isinstance(provisions, list)
            or not provisions
        ):
            raise ValueError("candidate legislation authority provenance is invalid")
        for provision in provisions:
            locator = (
                provision.get("official_locator")
                if isinstance(provision, dict)
                else None
            )
            if (
                not isinstance(locator, str)
                or provision.get("authority_id") != source.spec.authority_id
                or not str(provision.get("provision_id", "")).startswith(
                    f"{source.spec.provision_id_prefix}-"
                )
                or urldefrag(locator).url != url
                or provision.get("official_source") != locator
            ):
                raise ValueError(
                    "candidate legislation provision provenance is invalid"
                )


def _validate_v1_snapshot_policy(
    value: object,
    *,
    allowed_hosts: frozenset[str],
    max_total_bytes: int,
    label: str,
    json_source_urls: frozenset[str] = frozenset(),
    source_host_overrides: Mapping[str, frozenset[str]] | None = None,
) -> None:
    if not isinstance(value, list):
        raise ValueError(f"{label} source provenance is invalid")
    total_bytes = 0
    for snapshot in value:
        if not isinstance(snapshot, dict):
            raise ValueError(f"{label} source provenance is invalid")
        redirects = snapshot.get("redirect_urls")
        raw_bytes = snapshot.get("raw_byte_length")
        requested_url = snapshot.get("requested_url")
        snapshot_hosts = (
            allowed_hosts
            if source_host_overrides is None or not isinstance(requested_url, str)
            else source_host_overrides.get(requested_url, allowed_hosts)
        )
        accepted_content_types = (
            _PROVENANCE_V1_JSON_CONTENT_TYPES
            if requested_url in json_source_urls
            else _PROVENANCE_V1_CONTENT_TYPES
        )
        if (
            not isinstance(redirects, list)
            or len(redirects) > _PROVENANCE_V1_MAX_REDIRECTS
            or not isinstance(raw_bytes, int)
            or isinstance(raw_bytes, bool)
            or raw_bytes > _PROVENANCE_V1_MAX_RESPONSE_BYTES
            or snapshot.get("content_type") not in accepted_content_types
            or snapshot.get("raw_sha256") != snapshot.get("text_sha256")
        ):
            raise ValueError(f"{label} source provenance exceeds its fetch policy")
        total_bytes += raw_bytes
        if total_bytes > max_total_bytes:
            raise ValueError(f"{label} source provenance exceeds its fetch policy")
        final_url = snapshot.get("final_url")
        if final_url != (redirects[-1] if redirects else requested_url):
            raise ValueError(f"{label} source provenance exceeds its fetch policy")
        urls = [requested_url, *redirects, final_url]
        for url in urls:
            try:
                canonical_url = _v1_canonical_source_url(url, snapshot_hosts)
            except ValueError as error:
                raise ValueError(
                    f"{label} source provenance leaves the official hosts"
                ) from error
            if canonical_url != url:
                raise ValueError(
                    f"{label} source provenance exceeds its fetch policy"
                )


def _v1_canonical_source_url(
    value: object,
    allowed_hosts: frozenset[str],
) -> str:
    if not isinstance(value, str):
        raise ValueError("source provenance URL is invalid")
    parsed = urlsplit(value)
    if (
        parsed.scheme.casefold() != "https"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.hostname is None
        or parsed.port not in {None, 443}
    ):
        raise ValueError("source provenance URL is invalid")
    if _v1_canonical_source_host(parsed.hostname) not in allowed_hosts:
        raise ValueError("source provenance host is invalid")
    path = "/" if not parsed.path else parsed.path
    return urlunsplit(("https", parsed.netloc, path, parsed.query, ""))


def _v1_canonical_source_host(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("source provenance host is invalid")
    host = value.strip().rstrip(".").casefold()
    if not host or "/" in host or ":" in host:
        raise ValueError("source provenance host is invalid")
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError as error:
        raise ValueError("source provenance host is invalid") from error


def _validate_semantic_diff(value: dict[str, Any]) -> None:
    groups = ("substantive", "source_currentness_only", "review_metadata_only")
    if (
        set(value) != {"schema_version", "summary", *groups}
        or value.get("schema_version") != _DIFF_VERSION
    ):
        raise ValueError("source proposal semantic diff is invalid")
    summary = value.get("summary")
    if not isinstance(summary, dict) or set(summary) != set(groups):
        raise ValueError("source proposal semantic diff summary is invalid")
    observed: set[tuple[str, str]] = set()
    for group in groups:
        entries = value.get(group)
        count = summary.get(group)
        if (
            not isinstance(entries, list)
            or not isinstance(count, int)
            or isinstance(count, bool)
            or count != len(entries)
        ):
            raise ValueError("source proposal semantic diff summary does not match")
        keys: list[tuple[str, str]] = []
        for entry in entries:
            key = (
                _validate_substantive_diff_entry(entry)
                if group == "substantive"
                else _validate_compact_diff_entry(entry, group=group)
            )
            if key in observed:
                raise ValueError("source proposal semantic diff repeats a record")
            observed.add(key)
            keys.append(key)
        if keys != sorted(keys):
            raise ValueError("source proposal semantic diff is not canonical")


def _validate_substantive_diff_entry(value: object) -> tuple[str, str]:
    if not isinstance(value, dict):
        raise ValueError("source proposal substantive diff entry is invalid")
    change = value.get("change")
    required = {"record_kind", "record_id", "change", "before", "after"}
    if change == "changed":
        required.add("changed_fields")
    if change not in {"added", "removed", "changed"} or set(value) != required:
        raise ValueError("source proposal substantive diff entry is invalid")
    key = _diff_record_key(value)
    before = value.get("before")
    after = value.get("after")
    if change == "added":
        if before is not None or _validate_diff_release_record(after) != key:
            raise ValueError("source proposal added record diff is invalid")
    elif change == "removed":
        if after is not None or _validate_diff_release_record(before) != key:
            raise ValueError("source proposal removed record diff is invalid")
    else:
        if (
            _validate_diff_release_record(before) != key
            or _validate_diff_release_record(after) != key
            or not isinstance(before, dict)
            or not isinstance(after, dict)
            or before["content_id"] == after["content_id"]
        ):
            raise ValueError("source proposal changed record diff is invalid")
        changed_fields = _validate_changed_fields(value.get("changed_fields"))
        if changed_fields != _changed_fields(_payload(before), _payload(after)):
            raise ValueError("source proposal changed fields do not match")
    return key


def _validate_compact_diff_entry(
    value: object,
    *,
    group: str,
) -> tuple[str, str]:
    if not isinstance(value, dict) or set(value) != {
        "record_kind",
        "record_id",
        "before_content_id",
        "after_content_id",
        "changed_fields",
    }:
        raise ValueError("source proposal compact diff entry is invalid")
    key = _diff_record_key(value)
    before = _required_digest(value.get("before_content_id"), label="before content")
    after = _required_digest(value.get("after_content_id"), label="after content")
    if before == after:
        raise ValueError("source proposal compact diff content ids are unchanged")
    changed_fields = _validate_changed_fields(value.get("changed_fields"))
    allowed = (
        _REVIEW_FIELDS
        if group == "review_metadata_only"
        else _REVIEW_FIELDS | _CURRENTNESS_FIELDS
    )
    leaves = {field.rsplit(".", 1)[-1].split("[", 1)[0] for field in changed_fields}
    if not leaves <= allowed:
        raise ValueError("source proposal compact diff fields are invalid")
    if group == "source_currentness_only" and not leaves & _CURRENTNESS_FIELDS:
        raise ValueError("source currentness diff has no currentness field")
    return key


def _diff_record_key(value: dict[str, Any]) -> tuple[str, str]:
    kind = value.get("record_kind")
    record_id = value.get("record_id")
    if kind not in RECORD_MODELS or not isinstance(record_id, str) or not record_id:
        raise ValueError("source proposal diff record identity is invalid")
    return str(kind), record_id


def _validate_diff_release_record(value: object) -> tuple[str, str]:
    if not isinstance(value, dict) or set(value) != {
        "record_kind",
        "record_id",
        "content_id",
        "payload",
    }:
        raise ValueError("source proposal release record diff is invalid")
    key = _diff_record_key(value)
    content_id = _required_digest(value.get("content_id"), label="record content")
    payload = value.get("payload")
    if not isinstance(payload, dict):
        raise ValueError("source proposal release record payload is invalid")
    model, id_field = RECORD_MODELS[key[0]]
    try:
        validated = model.model_validate({id_field: key[1], **payload})
    except (TypeError, ValueError) as error:
        raise ValueError("source proposal release record payload is invalid") from error
    exclude = {id_field}
    if key[0] == "authority":
        exclude.add("provisions")
    if validated.model_dump(mode="json", exclude=exclude) != payload:
        raise ValueError("source proposal release record payload is not canonical")
    expected = digest(
        canonical_bytes(
            {
                "record_kind": key[0],
                "record_id": key[1],
                "payload": payload,
            }
        )
    )
    if content_id != expected:
        raise ValueError("source proposal release record content id is invalid")
    return key


def _validate_changed_fields(value: object) -> tuple[str, ...]:
    if (
        not isinstance(value, list)
        or not value
        or not all(isinstance(item, str) and item for item in value)
    ):
        raise ValueError("source proposal changed fields are invalid")
    fields = tuple(value)
    if len(fields) != len(set(fields)):
        raise ValueError("source proposal changed fields repeat a path")
    return fields


def _validate_candidate_review_metadata(
    family: _SourceFamily,
    files: tuple[tuple[str, bytes], ...],
    reviewed_on: str | None,
    *,
    require_verified: bool = True,
) -> None:
    _validate_candidate_byte_limits(files)
    for path, content in files:
        value = _load_candidate_document(path, content)
        if path == "manifests/operational-sources-v1.json":
            if family.family_id != _OPERATIONAL_FAMILY_ID:
                raise ValueError("candidate provenance manifest is outside its family")
            _validate_operational_manifest(
                value,
                reviewed_on if require_verified else None,
            )
            continue
        if not path.endswith(".yaml"):
            raise ValueError("candidate family contains an unsupported source file")
        source_directory = PurePosixPath(path).parts[0]
        if source_directory == "rule_groups":
            model: Any = RuleGroup
        else:
            model = next(
                (
                    candidate_model
                    for directory, candidate_model, _id_field in SOURCE_MODELS
                    if directory == source_directory
                ),
                None,
            )
        if model is None:
            raise ValueError("candidate source path has no record schema")
        try:
            record = model.model_validate(value)
        except (TypeError, ValueError) as error:
            raise ValueError("candidate source record is invalid") from error
        if require_verified:
            _validate_record_review_metadata(
                record.model_dump(mode="json"),
                reviewed_on,
            )


def _validate_record_review_metadata(
    value: object,
    reviewed_on: str | None,
) -> None:
    observed = 0
    nodes = 0
    stack: list[tuple[object, int]] = [(value, 0)]
    while stack:
        item, depth = stack.pop()
        nodes += 1
        if nodes > _MAX_DOCUMENT_NODES or depth > _MAX_DOCUMENT_DEPTH:
            raise ValueError("candidate review metadata exceeds its shape limit")
        if isinstance(item, dict):
            if "verification_status" in item or "verified_on" in item:
                if item.get("verification_status") != VerificationStatus.VERIFIED.value:
                    raise ValueError("candidate source record is not fully verified")
                if reviewed_on is not None and (
                    _metadata_date(item.get("verified_on")) != reviewed_on
                ):
                    raise ValueError(
                        "candidate review metadata does not match the approval date"
                    )
                observed += 1
            stack.extend((nested, depth + 1) for nested in item.values())
        elif isinstance(item, list):
            stack.extend((nested, depth + 1) for nested in item)
    if observed == 0:
        raise ValueError("candidate source record has no review metadata")


def _validate_operational_manifest(
    value: object,
    reviewed_on: str | None,
) -> None:
    count_keys = {
        "forms",
        "civil_scheduling",
        "civil_estates_calendly",
        "filing_guidance",
        "fee_waiver_guidance",
        "case_center_guidance",
        "superior_court_fees",
    }
    locator_keys = {"filing_guidance", "fee_waiver_guidance"}
    if not isinstance(value, dict) or set(value) != {
        "version",
        "reviewed_on",
        "question_specific_metadata_added",
        "record_counts",
        "locator_record_counts",
        "sources",
    }:
        raise ValueError("candidate operational provenance manifest is invalid")
    if (
        value.get("version") != "operational-sources-v1"
        or _metadata_date(value.get("reviewed_on")) is None
        or (
            reviewed_on is not None
            and _metadata_date(value.get("reviewed_on")) != reviewed_on
        )
        or value.get("question_specific_metadata_added") is not False
    ):
        raise ValueError("candidate operational provenance metadata is invalid")
    for key, expected_keys in (
        ("record_counts", count_keys),
        ("locator_record_counts", locator_keys),
    ):
        counts = value.get(key)
        if (
            not isinstance(counts, dict)
            or set(counts) != expected_keys
            or not all(
                isinstance(count, int) and not isinstance(count, bool) and count >= 0
                for count in counts.values()
            )
        ):
            raise ValueError("candidate operational provenance counts are invalid")
    sources = value.get("sources")
    if not isinstance(sources, list) or not sources:
        raise ValueError("candidate operational provenance sources are invalid")
    urls: list[str] = []
    all_record_ids: list[str] = []
    for source in sources:
        if not isinstance(source, dict) or set(source) != {
            "url",
            "visible_content_sha256",
            "record_ids",
        }:
            raise ValueError("candidate operational provenance source is invalid")
        url = source.get("url")
        parsed = urlsplit(url) if isinstance(url, str) else None
        visible_digest = source.get("visible_content_sha256")
        record_ids = source.get("record_ids")
        if (
            parsed is None
            or parsed.scheme.casefold() != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in {None, 443}
            or parsed.fragment
            or not isinstance(visible_digest, str)
            or _SHA256.fullmatch(visible_digest) is None
            or not isinstance(record_ids, list)
            or not all(isinstance(record_id, str) for record_id in record_ids)
            or len(record_ids) != len(set(record_ids))
        ):
            raise ValueError("candidate operational provenance source is invalid")
        urls.append(str(url))
        all_record_ids.extend(record_ids)
    if len(urls) != len(set(urls)) or len(all_record_ids) != len(set(all_record_ids)):
        raise ValueError("candidate operational provenance repeats source evidence")


def _validate_operational_manifest_truth(
    *,
    candidate_files: tuple[tuple[str, bytes], ...],
    candidate_records: dict[tuple[str, str], dict[str, Any]],
    source_snapshots: object,
) -> None:
    manifest = _validate_operational_snapshot_truth(
        dict(candidate_files),
        source_snapshots,
        reviewed_on=None,
    )
    sources = manifest["sources"]
    if not isinstance(sources, list):
        raise AssertionError("validated operational manifest has no sources")

    authority_ids = set(_OPERATIONAL_COUNT_AUTHORITIES.values())
    provisions = {
        record_id: _payload(record)
        for (kind, record_id), record in candidate_records.items()
        if kind == "provision" and _payload(record).get("authority_id") in authority_ids
    }
    manifest_record_ids = {
        str(record_id) for source in sources for record_id in source["record_ids"]
    }
    if manifest_record_ids != set(provisions):
        raise ValueError("candidate operational provenance record ids are incomplete")
    for source in sources:
        source_url = str(source["url"])
        for record_id in source["record_ids"]:
            payload = provisions.get(str(record_id))
            locator = None if payload is None else payload.get("official_locator")
            if not isinstance(locator, str) or urldefrag(locator).url != source_url:
                raise ValueError(
                    "candidate operational provenance source mapping is invalid"
                )

    expected_counts = {
        label: sum(
            1
            for payload in provisions.values()
            if payload.get("authority_id") == authority_id
            and payload.get("text") is not None
        )
        for label, authority_id in _OPERATIONAL_COUNT_AUTHORITIES.items()
    }
    if manifest.get("record_counts") != expected_counts:
        raise ValueError("candidate operational provenance record counts differ")
    expected_locator_counts = {
        label: sum(
            1
            for payload in provisions.values()
            if payload.get("authority_id") == _OPERATIONAL_COUNT_AUTHORITIES[label]
            and payload.get("text") is None
        )
        for label in ("filing_guidance", "fee_waiver_guidance")
    }
    if manifest.get("locator_record_counts") != expected_locator_counts:
        raise ValueError("candidate operational locator counts differ")


def _validate_operational_snapshot_truth(
    candidate_files: Mapping[str, bytes],
    source_snapshots: object,
    *,
    reviewed_on: object,
) -> dict[str, Any]:
    manifest_content = candidate_files.get("manifests/operational-sources-v1.json")
    if manifest_content is None:
        raise ValueError("candidate operational provenance manifest is missing")
    try:
        manifest_value: object = json.loads(manifest_content)
    except (TypeError, ValueError, UnicodeError) as error:
        raise ValueError("candidate operational provenance manifest is invalid") from error
    if not isinstance(manifest_value, dict):
        raise ValueError("candidate operational provenance manifest is invalid")
    manifest: dict[str, Any] = manifest_value
    _validate_operational_manifest(
        manifest,
        reviewed_on if isinstance(reviewed_on, str) else None,
    )
    sources = manifest["sources"]
    if not isinstance(sources, list) or not isinstance(source_snapshots, list):
        raise ValueError("candidate operational provenance evidence is invalid")
    manifest_urls = [str(source["url"]) for source in sources]
    snapshot_urls = [str(snapshot["requested_url"]) for snapshot in source_snapshots]
    manifest_snapshot_urls = [
        (
            _OPERATIONAL_V1_FEES_URL
            if url == _OPERATIONAL_V1_FEES_SOURCE_URL
            else url
        )
        for url in snapshot_urls
    ]
    if set(manifest_urls) != set(manifest_snapshot_urls):
        raise ValueError("candidate operational sources differ from fetch provenance")
    if (
        len(snapshot_urls) > _OPERATIONAL_V1_MAX_SOURCE_COUNT
        or not _OPERATIONAL_V1_REQUIRED_URLS.issubset(snapshot_urls)
    ):
        raise ValueError("candidate operational source provenance is incomplete")
    _validate_v1_snapshot_policy(
        source_snapshots,
        allowed_hosts=_OPERATIONAL_V1_SOURCE_HOSTS,
        max_total_bytes=_OPERATIONAL_V1_MAX_TOTAL_BYTES,
        label="operational",
        json_source_urls=_OPERATIONAL_V1_JSON_SOURCE_URLS,
        source_host_overrides=_OPERATIONAL_V1_SOURCE_HOST_OVERRIDES,
    )
    _validate_operational_source_manifest_truth(candidate_files, manifest)
    return manifest


def _validate_operational_source_manifest_truth(
    candidate_files: Mapping[str, bytes],
    manifest: dict[str, Any],
) -> None:
    provisions_by_authority: dict[str, list[dict[str, Any]]] = {}
    provision_ids: set[str] = set()
    expected_ids_by_url: dict[str, set[str]] = {}
    for path, expected_authority_id in _OPERATIONAL_V1_PATH_AUTHORITIES.items():
        content = candidate_files.get(path)
        if content is None:
            raise ValueError("candidate operational source family is incomplete")
        document = _load_candidate_document(path, content)
        if not isinstance(document, dict):
            raise ValueError("candidate operational source record is invalid")
        authority_id = document.get("authority_id")
        provisions = document.get("provisions")
        if (
            not isinstance(authority_id, str)
            or authority_id != expected_authority_id
            or authority_id in provisions_by_authority
            or document.get("official_url")
            != _OPERATIONAL_V1_AUTHORITY_OFFICIAL_URLS.get(authority_id)
            or document.get("official_source") != document.get("official_url")
            or not isinstance(provisions, list)
        ):
            raise ValueError("candidate operational source record is invalid")
        allowed_provision_urls = _OPERATIONAL_V1_AUTHORITY_PROVISION_URLS.get(
            authority_id
        )
        validated: list[dict[str, Any]] = []
        for provision in provisions:
            if not isinstance(provision, dict):
                raise ValueError("candidate operational source provision is invalid")
            provision_id = provision.get("provision_id")
            locator = provision.get("official_locator")
            text = provision.get("text")
            if (
                not isinstance(provision_id, str)
                or provision_id in provision_ids
                or provision.get("authority_id") != authority_id
                or not isinstance(locator, str)
                or not (isinstance(text, str) or text is None)
            ):
                raise ValueError("candidate operational source provision is invalid")
            locator_url = urldefrag(locator).url
            if (
                allowed_provision_urls is not None
                and locator_url not in allowed_provision_urls
            ):
                raise ValueError("candidate operational source role is invalid")
            expected_official_source = locator if isinstance(text, str) else locator_url
            if provision.get("official_source") != expected_official_source:
                raise ValueError("candidate operational provision source is invalid")
            provision_ids.add(provision_id)
            expected_ids_by_url.setdefault(locator_url, set()).add(provision_id)
            validated.append(provision)
        provisions_by_authority[authority_id] = validated
    if set(provisions_by_authority) != set(_OPERATIONAL_COUNT_AUTHORITIES.values()):
        raise ValueError("candidate operational source family is incomplete")

    sources = manifest.get("sources")
    if not isinstance(sources, list):
        raise ValueError("candidate operational provenance evidence is invalid")
    actual_ids_by_url = {
        str(source["url"]): {str(record_id) for record_id in source["record_ids"]}
        for source in sources
    }
    if set().union(*actual_ids_by_url.values()) != provision_ids or any(
        actual_ids != expected_ids_by_url.get(url, set())
        for url, actual_ids in actual_ids_by_url.items()
    ):
        raise ValueError("candidate operational provenance source mapping is invalid")

    expected_counts = {
        label: sum(
            provision.get("text") is not None
            for provision in provisions_by_authority[authority_id]
        )
        for label, authority_id in _OPERATIONAL_COUNT_AUTHORITIES.items()
    }
    if manifest.get("record_counts") != expected_counts:
        raise ValueError("candidate operational provenance record counts differ")
    expected_locator_counts = {
        label: sum(
            provision.get("text") is None
            for provision in provisions_by_authority[
                _OPERATIONAL_COUNT_AUTHORITIES[label]
            ]
        )
        for label in ("filing_guidance", "fee_waiver_guidance")
    }
    if manifest.get("locator_record_counts") != expected_locator_counts:
        raise ValueError("candidate operational locator counts differ")


def _load_candidate_document(path: str, content: bytes) -> object:
    try:
        if path.endswith(".json"):
            return json.loads(content)
        depth = 0
        starts = (
            BlockMappingStartToken,
            BlockSequenceStartToken,
            FlowMappingStartToken,
            FlowSequenceStartToken,
        )
        ends = (BlockEndToken, FlowMappingEndToken, FlowSequenceEndToken)
        for tokens, token in enumerate(
            yaml.scan(content.decode("utf-8")),
            start=1,
        ):
            if tokens > _MAX_DOCUMENT_NODES:
                raise ValueError("candidate YAML exceeds its token limit")
            if isinstance(token, (AliasToken, AnchorToken)):
                raise ValueError("candidate YAML aliases are not allowed")
            if isinstance(token, starts):
                depth += 1
                if depth > _MAX_DOCUMENT_DEPTH:
                    raise ValueError("candidate YAML exceeds its depth limit")
            elif isinstance(token, ends):
                depth -= 1
        return yaml.safe_load(content)
    except (
        RecursionError,
        TypeError,
        UnicodeError,
        ValueError,
        yaml.YAMLError,
    ) as error:
        raise ValueError("candidate review metadata could not be parsed") from error


def _metadata_date(value: object) -> str | None:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.isoformat()
    return value if isinstance(value, str) else None


def _reviewer_value(reviewer_id: str, reviewer_kind: str) -> dict[str, str]:
    if (
        not isinstance(reviewer_id, str)
        or not reviewer_id
        or reviewer_id != reviewer_id.strip()
        or unicodedata.normalize("NFKC", reviewer_id) != reviewer_id
        or len(reviewer_id) > 200
        or any(not character.isprintable() for character in reviewer_id)
    ):
        raise ValueError("source reviewer id is invalid")
    if not isinstance(reviewer_kind, str) or reviewer_kind not in {
        "human",
        "automated",
    }:
        raise ValueError("source reviewer kind is invalid")
    return {"id": reviewer_id, "kind": reviewer_kind}


def _required_digest(value: object, *, label: str) -> str:
    if (
        not isinstance(value, str)
        or re.fullmatch(r"sha256:[0-9a-f]{64}", value) is None
    ):
        raise ValueError(f"{label} digest is invalid")
    return value


def _declared_date(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("source review date is invalid")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as error:
        raise ValueError("source review date is invalid") from error
    if parsed.isoformat() != value:
        raise ValueError("source review date is invalid")
    return value


def _validate_approval_record(
    value: dict[str, Any],
    *,
    expected_family_id: str,
) -> None:
    if set(value) != {
        "schema_version",
        "record_kind",
        "family_id",
        "proposal_digest",
        "reviewer",
        "reviewed_on",
        "accepted_files",
        "proposal",
        "semantic_diff",
    } or (
        value.get("schema_version") != _APPROVAL_VERSION
        or value.get("record_kind") != "approval"
        or value.get("family_id") != expected_family_id
    ):
        raise ValueError("source approval schema is invalid")
    reviewer = value.get("reviewer")
    if not isinstance(reviewer, dict) or set(reviewer) != {"id", "kind"}:
        raise ValueError("source approval reviewer is invalid")
    reviewer_id = reviewer.get("id")
    reviewer_kind = reviewer.get("kind")
    if not isinstance(reviewer_id, str) or not isinstance(reviewer_kind, str):
        raise ValueError("source approval reviewer is invalid")
    _reviewer_value(reviewer_id, reviewer_kind)
    reviewed_on = _declared_date(value.get("reviewed_on"))
    proposal = value.get("proposal")
    semantic_diff = value.get("semantic_diff")
    if not isinstance(proposal, dict) or not isinstance(semantic_diff, dict):
        raise ValueError("source approval evidence is invalid")
    expected_files = _validate_proposal_record(proposal, semantic_diff)
    if proposal.get("family_id") != expected_family_id:
        raise ValueError("source approval proposal family differs")
    if proposal.get("reviewed_on") != reviewed_on:
        raise ValueError("source approval date differs from its proposal")
    proposal_digest = digest(
        canonical_bytes({"proposal": proposal, "semantic_diff": semantic_diff})
    )
    if value.get("proposal_digest") != proposal_digest:
        raise ValueError("source approval proposal digest does not match")
    if value.get("accepted_files") != expected_files:
        raise ValueError("source approval files do not match its proposal")


def _predecessor(
    path: Path,
    *,
    family: _SourceFamily,
    baseline_files: tuple[tuple[str, bytes], ...],
    allow_legacy_genesis: bool,
) -> dict[str, object]:
    if not path.exists():
        if not allow_legacy_genesis:
            raise ValueError("source family has no approved or legacy predecessor")
        return {"kind": "legacy_genesis", "review_digest": None}
    if path.is_symlink() or not path.is_file():
        raise ValueError("source family predecessor is unsafe")
    value = read_canonical_json(path)
    if value.get("family_id") != family.family_id:
        raise ValueError("source family predecessor has the wrong family id")
    kind = value.get("record_kind")
    if kind not in {"legacy_baseline", "approval"}:
        raise ValueError("source family predecessor kind is invalid")
    expected_version = (
        _LEGACY_VERSION if kind == "legacy_baseline" else _APPROVAL_VERSION
    )
    if value.get("schema_version") != expected_version:
        raise ValueError("source family predecessor schema is invalid")
    accepted_files = value.get("accepted_files")
    if not isinstance(accepted_files, list):
        raise ValueError("source family predecessor files are invalid")
    expected_files = _accepted_file_values(baseline_files)
    if accepted_files != expected_files:
        raise ValueError("source family predecessor does not match the baseline")
    if kind == "legacy_baseline":
        if set(value) != {
            "schema_version",
            "record_kind",
            "family_id",
            "recorded_at",
            "accepted_files",
            "evidence_gaps",
        }:
            raise ValueError("legacy source predecessor has unexpected fields")
        _declared_timestamp_value(value.get("recorded_at"))
        gaps = value.get("evidence_gaps")
        if (
            not isinstance(gaps, list)
            or not gaps
            or not all(isinstance(item, str) and item.strip() for item in gaps)
        ):
            raise ValueError("legacy source predecessor evidence gaps are invalid")
    else:
        _validate_approval_record(value, expected_family_id=family.family_id)
        proposal = value.get("proposal")
        if not isinstance(proposal, dict):
            raise AssertionError("validated approval has no proposal")
        _validate_candidate_review_metadata(
            family,
            baseline_files,
            None,
        )
        _validate_candidate_review_metadata(
            family,
            _review_metadata_files(
                family,
                baseline_files,
                proposal.get("files"),
            ),
            str(value["reviewed_on"]),
        )
    return {
        "kind": kind,
        "review_digest": digest(path.read_bytes()),
    }


def _accepted_file_values(
    files: tuple[tuple[str, bytes], ...],
) -> list[dict[str, object]]:
    return [
        {
            "path": path,
            "sha256": _sha256(content),
            "bytes": len(content),
        }
        for path, content in files
    ]


def _release_identity(artifacts: ReleaseArtifacts) -> dict[str, str]:
    return {
        "release_id": artifacts.release_id,
        "release_digest": artifacts.release_digest,
        "registry_logical_digest": artifacts.registry_logical_digest,
        "release_json_sha256": file_digest(artifacts.release_json),
        "manifest_json_sha256": file_digest(artifacts.manifest_json),
        "registry_sqlite_sha256": file_digest(artifacts.registry_sqlite),
    }


def _validated_release(
    artifacts: ReleaseArtifacts,
) -> tuple[dict[str, str], dict[tuple[str, str], dict[str, Any]]]:
    before = _release_identity(artifacts)
    with Registry.open(artifacts.directory) as registry:
        if (
            registry.release_id != artifacts.release_id
            or registry.release_digest != artifacts.release_digest
            or registry.registry_logical_digest != artifacts.registry_logical_digest
        ):
            raise ValueError("compiled release identities do not match")
    value = read_canonical_json(artifacts.release_json)
    after = _release_identity(artifacts)
    if before != after:
        raise ValueError("compiled release artifacts changed during validation")
    return after, _records(value)


def _validate_recompiled_sources(
    proposal_directory: Path,
    destination: Path,
    proposal: dict[str, Any],
) -> None:
    """Prove retained sources still compile to the reviewed artifact identities."""

    destination.mkdir()
    for side in ("baseline", "candidate"):
        source = proposal_directory / f"{side}-source"
        before = _source_inventory(source)
        artifacts = build_release(source, destination / side)
        identity, _records_by_id = _validated_release(artifacts)
        side_value = proposal.get(side)
        if not isinstance(side_value, dict) or identity != side_value.get("release"):
            raise ValueError(
                "retained source does not reproduce its reviewed release artifacts"
            )
        if _source_inventory(source) != before:
            raise ValueError("retained source changed during approval recompilation")


def _validate_git_baseline(
    repository: Path,
    proposal_directory: Path,
    destination: Path,
    proposal: dict[str, Any],
    *,
    validate_live_inputs: bool = True,
) -> None:
    baseline = proposal.get("baseline")
    generator = proposal.get("generator")
    family_id = proposal.get("family_id")
    if not isinstance(baseline, dict) or not isinstance(generator, dict):
        raise ValueError("source proposal Git evidence is invalid")
    commit = baseline.get("commit")
    source_path = baseline.get("source_path")
    if not isinstance(commit, str) or not isinstance(source_path, str):
        raise ValueError("source proposal Git baseline is invalid")
    if _git(repository, "cat-file", "-t", commit) != "commit":
        raise ValueError("source proposal Git baseline object is not a commit")
    _validate_git_object_closure(repository, commit)
    committed_inventory = _materialize_git_source(
        repository,
        commit,
        source_path,
        destination,
    )
    retained_inventory = _source_inventory(proposal_directory / "baseline-source")
    if committed_inventory != retained_inventory:
        raise ValueError("retained baseline source differs from its Git commit")

    expected_paths = tuple(
        sorted(
            {
                source_path,
                *_family_generator_paths(str(family_id)),
                _RUNTIME_PATH,
                *_RUNTIME_FILES,
            }
        )
    )
    if generator.get("relevant_paths") != list(expected_paths):
        raise ValueError("source proposal generator paths differ from its family")
    executable_paths = tuple(path for path in expected_paths if path != source_path)
    if validate_live_inputs:
        _validate_generator_inputs(repository, commit, executable_paths)
    else:
        for relative in executable_paths:
            entries = _git_tree_entries(repository, commit, relative)
            if not entries or any(
                mode not in {"100644", "100755"} for _, mode, _ in entries
            ):
                raise ValueError(f"source-review Git input is not regular: {relative}")
    _validate_runtime_identity(repository, commit)
    if generator.get("lock_sha256") != _git_file_sha256(
        repository,
        commit,
        "uv.lock",
    ):
        raise ValueError("source proposal lock differs from its Git commit")


def _retained_release_artifacts(
    directory: Path,
    identity: object,
) -> ReleaseArtifacts:
    if not isinstance(identity, dict):
        raise ValueError("retained release identity is invalid")
    inventory = _source_inventory(directory)
    if tuple(item["path"] for item in inventory) != (
        "manifest.json",
        "registry.sqlite3",
        "release.json",
    ):
        raise ValueError("retained release artifact set is incomplete")
    return ReleaseArtifacts(
        directory=directory,
        release_json=directory / "release.json",
        registry_sqlite=directory / "registry.sqlite3",
        manifest_json=directory / "manifest.json",
        release_id=str(identity["release_id"]),
        release_digest=str(identity["release_digest"]),
        registry_logical_digest=str(identity["registry_logical_digest"]),
    )


def _validate_artifact_sources(
    artifacts: ReleaseArtifacts,
    source_inventory: tuple[dict[str, object], ...],
) -> None:
    manifest = read_canonical_json(artifacts.manifest_json)
    expected = [
        {
            "path": item["path"],
            "sha256": f"sha256:{item['sha256']}",
        }
        for item in source_inventory
        if str(item["path"]).endswith(".yaml")
    ]
    if manifest.get("sources") != expected:
        raise ValueError("retained release sources differ from the source snapshot")


def _target_branch_ref(value: object) -> str:
    if not isinstance(value, str) or not value.startswith("refs/heads/"):
        raise ValueError("preparation target must be a full branch reference")
    try:
        value.encode("ascii")
    except UnicodeEncodeError as error:
        raise ValueError("preparation target reference must be ASCII") from error
    if value != value.strip():
        raise ValueError("preparation target reference is not canonical")
    return value


def _validate_preparation_base(
    repository: Path,
    approved_snapshot: Path,
    proposal: dict[str, Any],
    target_ref: str,
    *,
    expected_commit: str | None = None,
) -> str:
    _validate_local_git_metadata(repository)
    _git(repository, "check-ref-format", target_ref)
    symbolic_head = _git_symbolic_head(repository)
    if symbolic_head != target_ref:
        raise ValueError("preparation target is not the checked-out branch")
    _require_unique_target_worktree(repository, target_ref)
    head_commit = _git_commit(repository)
    target_commit = _git(
        repository,
        "rev-parse",
        "--verify",
        f"{target_ref}^{{commit}}",
    )
    if target_commit != head_commit or (
        expected_commit is not None and head_commit != expected_commit
    ):
        raise ValueError("preparation target changed from its captured commit")
    _validate_git_object_closure(repository, head_commit)

    baseline = proposal.get("baseline")
    generator = proposal.get("generator")
    if not isinstance(baseline, dict) or not isinstance(generator, dict):
        raise ValueError("source approval Git evidence is invalid")
    baseline_commit = baseline.get("commit")
    source_path = baseline.get("source_path")
    raw_relevant_paths = generator.get("relevant_paths")
    if (
        not isinstance(baseline_commit, str)
        or not isinstance(source_path, str)
        or not isinstance(raw_relevant_paths, list)
        or not all(isinstance(item, str) for item in raw_relevant_paths)
    ):
        raise ValueError("source approval Git evidence is invalid")
    relevant_paths = _validated_paths(
        tuple(raw_relevant_paths),
        label="relevant",
    )
    if source_path not in relevant_paths:
        raise ValueError("source approval omits its source from relevant paths")
    if not _git_is_ancestor(repository, baseline_commit, head_commit):
        raise ValueError("preparation target does not descend from its approved base")
    for relative in relevant_paths:
        if _git_tree_entries(repository, baseline_commit, relative) != (
            _git_tree_entries(repository, head_commit, relative)
        ):
            raise ValueError("preparation relevant commit paths changed")
    _require_index_matches_commit(repository, head_commit, relevant_paths)
    _require_live_relevant_paths(
        repository,
        head_commit,
        relevant_paths,
        source_path=source_path,
        expected_source_inventory=_source_inventory(
            approved_snapshot / "baseline-source"
        ),
    )
    _validate_runtime_identity(repository, head_commit)
    if (
        _git_symbolic_head(repository) != target_ref
        or _git_commit(repository) != head_commit
        or _git(
            repository,
            "rev-parse",
            "--verify",
            f"{target_ref}^{{commit}}",
        )
        != head_commit
    ):
        raise ValueError("preparation target changed during validation")
    _require_unique_target_worktree(repository, target_ref)
    _validate_local_git_metadata(repository)
    return head_commit


def _require_unique_target_worktree(repository: Path, target_ref: str) -> None:
    output = _bounded_git_output(
        repository,
        ("worktree", "list", "--porcelain", "-z"),
        max_bytes=1 * _MIB,
    )
    matched: list[Path] = []
    target = b"branch " + target_ref.encode("ascii")
    for raw_block in output.split(b"\0\0"):
        fields = raw_block.split(b"\0")
        if target not in fields:
            continue
        if not fields or not fields[0].startswith(b"worktree "):
            raise ValueError("preparation target worktree is invalid")
        try:
            worktree = Path(os.fsdecode(fields[0].removeprefix(b"worktree "))).resolve(
                strict=True
            )
        except (OSError, UnicodeError) as error:
            raise ValueError("preparation target worktree is invalid") from error
        matched.append(worktree)
    if matched != [repository]:
        raise ValueError("preparation target must belong only to the supplied checkout")


def _git_is_ancestor(repository: Path, ancestor: str, descendant: str) -> bool:
    completed = _run_git_process(
        repository,
        "merge-base",
        "--is-ancestor",
        ancestor,
        descendant,
    )
    if completed.returncode not in {0, 1}:
        raise RuntimeError("could not compare source-review Git history")
    return completed.returncode == 0


def _prepared_updates(
    source_path: str,
    family: _SourceFamily,
    candidate_files: tuple[tuple[str, bytes], ...],
    approval_bytes: bytes,
) -> tuple[_PreparedFile, ...]:
    updates = [
        _PreparedFile(
            path=_safe_relative_path(
                (PurePosixPath(source_path) / relative).as_posix()
            ),
            content=content,
            mode="100644",
        )
        for relative, content in candidate_files
    ]
    updates.append(
        _PreparedFile(
            path=_safe_relative_path(
                (PurePosixPath(source_path) / family.review_record_path).as_posix()
            ),
            content=approval_bytes,
            mode="100644",
        )
    )
    paths = tuple(item.path for item in updates)
    if len(paths) != len(set(paths)):
        raise ValueError("prepared source files overlap")
    _reject_casefold_collisions(paths)
    return tuple(sorted(updates, key=lambda item: item.path))


def _prepared_tree_object(
    repository: Path,
    base_commit: str,
    updates: tuple[_PreparedFile, ...],
    index_path: Path,
) -> str:
    environment = _git_environment()
    environment["GIT_INDEX_FILE"] = str(index_path)
    _git(repository, "read-tree", base_commit, environment=environment)
    _stage_prepared_updates(repository, updates, environment=environment)
    tree_object = _git(repository, "write-tree", environment=environment)
    if not _GIT_OBJECT.fullmatch(tree_object):
        raise ValueError("Git returned an invalid prepared tree identity")
    if _git(repository, "cat-file", "-t", tree_object) != "tree":
        raise ValueError("prepared Git object is not a tree")
    return tree_object


def _stage_prepared_updates(
    repository: Path,
    updates: tuple[_PreparedFile, ...],
    *,
    environment: Mapping[str, str] | None = None,
) -> None:
    for update in updates:
        object_id = _write_git_blob(
            repository,
            update.content,
            environment=environment,
        )
        _git(
            repository,
            "update-index",
            "--add",
            "--cacheinfo",
            f"{update.mode},{object_id},{update.path}",
            environment=environment,
        )


def _write_git_blob(
    repository: Path,
    content: bytes,
    *,
    environment: Mapping[str, str] | None = None,
) -> str:
    selected_environment = (
        dict(environment) if environment is not None else _git_environment()
    )
    completed = _run_git_process(
        repository,
        "hash-object",
        "-w",
        "--stdin",
        "--no-filters",
        input_data=content,
        environment=selected_environment,
    )
    if completed.returncode != 0:
        raise RuntimeError("could not write an approved Git blob")
    try:
        object_id = completed.stdout.decode("ascii").strip()
    except UnicodeDecodeError as error:
        raise RuntimeError("Git returned an invalid approved blob") from error
    object_format = _git(
        repository,
        "rev-parse",
        "--show-object-format",
        environment=selected_environment,
    )
    if object_format not in {"sha1", "sha256"} or object_id != _git_object_id(
        object_format,
        "blob",
        content,
    ):
        raise RuntimeError("Git returned an invalid approved blob")
    return object_id


def _preparation_lock_reason(
    *,
    base_commit: str,
    target_ref: str,
    approval_digest: str,
    tree_object: str,
) -> str:
    return canonical_bytes(
        {
            "approval_digest": approval_digest,
            "base_commit": base_commit,
            "schema_version": _PREPARATION_VERSION,
            "target_ref": target_ref,
            "tree_object": tree_object,
        }
    ).decode("utf-8")


def _require_private_directory(path: Path) -> None:
    identity = _platform_directory_identity(path)
    del identity
    status = os.stat(path, follow_symlinks=False)
    if os.name == "posix":
        if status.st_uid != os.geteuid() or status.st_mode & 0o022:
            raise ValueError("prepared worktree parent must be privately writable")
        _require_no_unsafe_posix_acl(path)
        _require_stable_posix_ancestors(path)
        return
    if os.name == "nt":
        _require_private_windows_directory(path)
        _require_stable_windows_ancestors(path)
        return
    raise OSError(errno.ENOTSUP, "private directory checks are unsupported", path)


def _require_no_unsafe_posix_acl(path: Path) -> None:
    if sys.platform == "darwin":
        ctypes: Any = importlib.import_module("ctypes")
        libc = ctypes.CDLL(None, use_errno=True)
        libc.acl_get_link_np.argtypes = [ctypes.c_char_p, ctypes.c_int]
        libc.acl_get_link_np.restype = ctypes.c_void_p
        libc.acl_get_entry.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        libc.acl_get_entry.restype = ctypes.c_int
        libc.acl_get_tag_type.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_int),
        ]
        libc.acl_get_tag_type.restype = ctypes.c_int
        libc.acl_free.argtypes = [ctypes.c_void_p]
        libc.acl_free.restype = ctypes.c_int
        ctypes.set_errno(0)
        acl = libc.acl_get_link_np(os.fsencode(path), 0x00000100)
        if acl:
            try:
                entry_id = 0
                while True:
                    entry = ctypes.c_void_p()
                    ctypes.set_errno(0)
                    result = libc.acl_get_entry(
                        acl,
                        entry_id,
                        ctypes.byref(entry),
                    )
                    if result == -1:
                        if ctypes.get_errno() == errno.EINVAL:
                            break
                        raise ValueError("prepared worktree ACL could not be inspected")
                    tag = ctypes.c_int()
                    if libc.acl_get_tag_type(entry, ctypes.byref(tag)) != 0:
                        raise ValueError("prepared worktree ACL could not be inspected")
                    if tag.value == 1:  # ACL_EXTENDED_ALLOW
                        raise ValueError(
                            "prepared worktree directory has an unsafe ACL"
                        )
                    if tag.value != 2:  # ACL_EXTENDED_DENY
                        raise ValueError("prepared worktree ACL could not be inspected")
                    entry_id = -1
            finally:
                libc.acl_free(acl)
            return
        acl_error = ctypes.get_errno()
        if acl_error not in {errno.ENOENT, errno.ENOTSUP}:
            raise ValueError("prepared worktree ACL could not be inspected")
        return
    if sys.platform.startswith("linux"):
        listxattr = getattr(os, "listxattr", None)
        if listxattr is None:
            raise OSError(errno.ENOTSUP, "POSIX ACL checks are unsupported", path)
        try:
            attributes = {
                os.fsdecode(attribute)
                for attribute in listxattr(path, follow_symlinks=False)
            }
        except OSError as error:
            raise ValueError("prepared worktree ACL could not be inspected") from error
        acl_attributes = {
            "system.nfs4_acl",
            "system.posix_acl_access",
            "system.posix_acl_default",
            "trusted.SGI_ACL_DEFAULT",
            "trusted.SGI_ACL_FILE",
        }
        if attributes & acl_attributes:
            raise ValueError("prepared worktree directory has an extended ACL")
        return
    raise OSError(errno.ENOTSUP, "POSIX ACL checks are unsupported", path)


def _require_stable_posix_ancestors(path: Path) -> None:
    child = path
    parent = child.parent
    while parent != child:
        _platform_directory_identity(parent)
        _require_no_unsafe_posix_acl(parent)
        parent_status = os.stat(parent, follow_symlinks=False)
        if parent_status.st_uid not in {0, os.geteuid()}:
            raise ValueError(
                "prepared worktree ancestor has an untrusted owner"
            )
        if parent_status.st_mode & 0o022:
            child_status = os.stat(child, follow_symlinks=False)
            if (
                not parent_status.st_mode & stat.S_ISVTX
                or child_status.st_uid != os.geteuid()
            ):
                raise ValueError(
                    "prepared worktree ancestor can replace its private child"
                )
        child = parent
        parent = child.parent


def _require_private_windows_directory(path: Path) -> None:
    modifying = (
        0x00000002  # FILE_WRITE_DATA / FILE_ADD_FILE
        | 0x00000004  # FILE_APPEND_DATA / FILE_ADD_SUBDIRECTORY
        | 0x00000010  # FILE_WRITE_EA
        | 0x00000040  # FILE_DELETE_CHILD
        | 0x00000100  # FILE_WRITE_ATTRIBUTES
        | 0x00010000  # DELETE
        | 0x00040000  # WRITE_DAC
        | 0x00080000  # WRITE_OWNER
        | 0x10000000  # GENERIC_ALL
        | 0x40000000  # GENERIC_WRITE
    )
    _require_windows_directory_acl(
        path,
        unsafe_access=modifying,
        require_current_owner=True,
    )


def _require_stable_windows_ancestors(path: Path) -> None:
    unsafe_replacement = (
        0x00000040  # FILE_DELETE_CHILD
        | 0x00010000  # DELETE
        | 0x00040000  # WRITE_DAC
        | 0x00080000  # WRITE_OWNER
        | 0x10000000  # GENERIC_ALL
        | 0x40000000  # GENERIC_WRITE
    )
    child = path
    parent = child.parent
    while parent != child:
        _platform_directory_identity(parent)
        _require_windows_directory_acl(
            parent,
            unsafe_access=unsafe_replacement,
            require_current_owner=False,
        )
        child = parent
        parent = child.parent


def _require_windows_directory_acl(
    path: Path,
    *,
    unsafe_access: int,
    require_current_owner: bool,
) -> None:
    ctypes: Any = importlib.import_module("ctypes")
    wintypes: Any = importlib.import_module("ctypes.wintypes")
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.argtypes = []
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    advapi.OpenProcessToken.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
    ]
    advapi.OpenProcessToken.restype = wintypes.BOOL
    advapi.GetTokenInformation.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    advapi.GetTokenInformation.restype = wintypes.BOOL
    advapi.CreateWellKnownSid.argtypes = [
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.DWORD),
    ]
    advapi.CreateWellKnownSid.restype = wintypes.BOOL
    advapi.GetNamedSecurityInfoW.argtypes = [
        wintypes.LPWSTR,
        ctypes.c_int,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    advapi.GetNamedSecurityInfoW.restype = wintypes.DWORD
    advapi.EqualSid.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    advapi.EqualSid.restype = wintypes.BOOL
    advapi.GetAce.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    advapi.GetAce.restype = wintypes.BOOL
    advapi.IsValidSid.argtypes = [ctypes.c_void_p]
    advapi.IsValidSid.restype = wintypes.BOOL
    token = ctypes.c_void_p()
    token_query = 0x0008
    if not advapi.OpenProcessToken(
        kernel.GetCurrentProcess(),
        token_query,
        ctypes.byref(token),
    ):
        raise ValueError("prepared worktree Windows owner could not be inspected")
    descriptor = ctypes.c_void_p()
    try:
        required = ctypes.c_ulong()
        advapi.GetTokenInformation(
            token,
            1,
            None,
            0,
            ctypes.byref(required),
        )
        if required.value == 0:
            raise ValueError("prepared worktree Windows owner could not be inspected")
        token_user = ctypes.create_string_buffer(required.value)
        if not advapi.GetTokenInformation(
            token,
            1,
            token_user,
            required,
            ctypes.byref(required),
        ):
            raise ValueError("prepared worktree Windows owner could not be inspected")
        current_sid = ctypes.cast(
            token_user,
            ctypes.POINTER(ctypes.c_void_p),
        ).contents
        trusted_buffers: list[Any] = []
        trusted_sids = [current_sid]
        for sid_kind in (22, 26):  # LocalSystem and Builtin Administrators.
            sid_size = ctypes.c_ulong(68)
            sid_buffer = ctypes.create_string_buffer(sid_size.value)
            if not advapi.CreateWellKnownSid(
                sid_kind,
                None,
                sid_buffer,
                ctypes.byref(sid_size),
            ):
                raise ValueError("prepared worktree Windows ACL could not be inspected")
            trusted_buffers.append(sid_buffer)
            trusted_sids.append(ctypes.cast(sid_buffer, ctypes.c_void_p))

        owner = ctypes.c_void_p()
        dacl = ctypes.c_void_p()
        result = advapi.GetNamedSecurityInfoW(
            ctypes.c_wchar_p(str(path)),
            1,  # SE_FILE_OBJECT
            0x00000001 | 0x00000004,  # OWNER + DACL
            ctypes.byref(owner),
            None,
            ctypes.byref(dacl),
            None,
            ctypes.byref(descriptor),
        )
        if result != 0 or not owner.value or not dacl.value:
            raise ValueError("prepared worktree Windows ACL is not private")
        if require_current_owner and not advapi.EqualSid(owner, current_sid):
            raise ValueError("prepared worktree Windows directory has another owner")
        if not any(advapi.EqualSid(owner, trusted) for trusted in trusted_sids):
            raise ValueError("prepared worktree Windows directory has an unsafe owner")

        raw_acl = ctypes.string_at(dacl, 8)
        ace_count = int.from_bytes(raw_acl[4:6], "little")
        allowed_types = {0, 5, 9, 11}
        for index in range(ace_count):
            ace = ctypes.c_void_p()
            if not advapi.GetAce(dacl, index, ctypes.byref(ace)) or not ace.value:
                raise ValueError("prepared worktree Windows ACL could not be inspected")
            header = ctypes.string_at(ace, 12)
            ace_type = header[0]
            ace_flags = header[1]
            ace_size = int.from_bytes(header[2:4], "little")
            if ace_flags & 0x08:  # INHERIT_ONLY_ACE
                continue
            if ace_type == 4:  # ACCESS_ALLOWED_COMPOUND_ACE_TYPE
                raise ValueError("prepared worktree Windows ACL is unsupported")
            if ace_type not in allowed_types:
                continue
            mask = int.from_bytes(header[4:8], "little")
            if not mask & unsafe_access:
                continue
            sid_offset = 8
            if ace_type in {5, 11}:
                object_flags = int.from_bytes(header[8:12], "little")
                sid_offset = 12
                if object_flags & 0x1:
                    sid_offset += 16
                if object_flags & 0x2:
                    sid_offset += 16
            if sid_offset >= ace_size:
                raise ValueError("prepared worktree Windows ACL is invalid")
            sid = ctypes.c_void_p(ace.value + sid_offset)
            if not advapi.IsValidSid(sid):
                raise ValueError("prepared worktree Windows ACL is invalid")
            if not any(advapi.EqualSid(sid, trusted) for trusted in trusted_sids):
                raise ValueError(
                    "prepared worktree Windows ACL permits another principal"
                )
        del trusted_buffers
    finally:
        if descriptor.value:
            kernel.LocalFree(descriptor)
        kernel.CloseHandle(token)


def _platform_directory_identity(path: Path) -> tuple[int, int]:
    try:
        status = os.stat(path, follow_symlinks=False)
        resolved = path.resolve(strict=True)
    except OSError as error:
        raise ValueError("prepared worktree directory is unsafe") from error
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    attributes = getattr(status, "st_file_attributes", 0)
    if (
        not stat.S_ISDIR(status.st_mode)
        or stat.S_ISLNK(status.st_mode)
        or bool(reparse_flag and attributes & reparse_flag)
        or getattr(path, "is_junction", lambda: False)()
        or resolved != path
    ):
        raise ValueError("prepared worktree directory is unsafe")
    return status.st_dev, status.st_ino


def _add_linked_worktree(
    repository: Path,
    destination: Path,
    base_commit: str,
    lock_reason: str,
) -> None:
    completed = _run_git_process(
        repository,
        "worktree",
        "add",
        "--detach",
        "--no-checkout",
        "--lock",
        "--reason",
        lock_reason,
        str(destination),
        base_commit,
    )
    if completed.returncode != 0:
        raise RuntimeError("Git could not create the prepared linked worktree")


def _linked_worktree_identity(
    repository: Path,
    destination: Path,
    reserved_identity: tuple[int, int],
    base_commit: str,
    lock_reason: str,
) -> _LinkedWorktreeIdentity:
    _require_private_directory(destination.parent)
    _require_private_directory(destination)
    if _platform_directory_identity(destination) != reserved_identity:
        raise ValueError("prepared worktree directory identity changed")
    git_file_path = destination / ".git"
    git_file = _read_bounded_regular_file(
        git_file_path,
        max_bytes=4096,
        label="prepared worktree Git file",
        root=destination,
    )
    try:
        rendered = git_file.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError("prepared worktree Git file is invalid") from error
    if not rendered.startswith("gitdir: ") or rendered.count("\n") > 1:
        raise ValueError("prepared worktree Git file is invalid")
    admin_text = rendered.removeprefix("gitdir: ").rstrip("\n")
    admin_directory = Path(admin_text)
    if not admin_directory.is_absolute():
        raise ValueError("prepared worktree Git directory is not absolute")
    common = _common_git_directory(repository)
    admin_directory = admin_directory.resolve(strict=True)
    if not admin_directory.is_relative_to(common / "worktrees"):
        raise ValueError("prepared worktree Git directory is outside Git storage")
    admin_identity = _platform_directory_identity(admin_directory)
    admin_gitdir = _read_bounded_regular_file(
        admin_directory / "gitdir",
        max_bytes=4096,
        label="prepared worktree reverse Git file",
        root=common,
    )
    try:
        reverse = Path(admin_gitdir.decode("utf-8").rstrip("\n")).resolve(strict=True)
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError("prepared worktree reverse Git file is invalid") from error
    if reverse != git_file_path.resolve(strict=True):
        raise ValueError("prepared worktree Git linkage is inconsistent")
    head = _read_bounded_regular_file(
        admin_directory / "HEAD",
        max_bytes=256,
        label="prepared worktree HEAD",
        root=common,
    )
    if head.rstrip(b"\n") != base_commit.encode("ascii"):
        raise ValueError("prepared worktree HEAD differs from its captured base")
    locked = _read_bounded_regular_file(
        admin_directory / "locked",
        max_bytes=4096,
        label="prepared worktree lock",
        root=common,
    )
    if locked.rstrip(b"\n") != lock_reason.encode("utf-8"):
        raise ValueError("prepared worktree lock identity differs")
    _validate_worktree_listing(
        repository,
        destination,
        base_commit,
        lock_reason,
    )
    return _LinkedWorktreeIdentity(
        directory_identity=reserved_identity,
        admin_directory=admin_directory,
        admin_identity=admin_identity,
        base_commit=base_commit,
        git_file=git_file,
        admin_gitdir=admin_gitdir,
        lock_reason=lock_reason,
    )


def _common_git_directory(repository: Path) -> Path:
    _git_directory, common = _filesystem_git_directories(repository)
    return common


def _validate_worktree_listing(
    repository: Path,
    destination: Path,
    base_commit: str,
    lock_reason: str,
) -> None:
    output = _bounded_git_output(
        repository,
        ("worktree", "list", "--porcelain", "-z"),
        max_bytes=1 * _MIB,
    )
    expected = destination.resolve(strict=True)
    matched = False
    for raw_block in output.split(b"\0\0"):
        fields = raw_block.split(b"\0")
        if not fields or not fields[0].startswith(b"worktree "):
            continue
        try:
            observed = Path(os.fsdecode(fields[0].removeprefix(b"worktree "))).resolve(
                strict=True
            )
        except (OSError, UnicodeError) as error:
            raise ValueError(
                "prepared worktree registration path is invalid"
            ) from error
        if observed != expected:
            continue
        if (
            b"HEAD " + base_commit.encode("ascii") not in fields
            or b"detached" not in fields
            or b"locked " + lock_reason.encode("utf-8") not in fields
        ):
            raise ValueError("prepared worktree registration differs")
        matched = True
    if not matched:
        raise ValueError("prepared worktree is not registered with Git")


def _populate_linked_worktree(
    repository: Path,
    destination: Path,
    base_commit: str,
    updates: tuple[_PreparedFile, ...],
) -> None:
    _git(destination, "read-tree", base_commit)
    entries = _git_tree_entries(repository, base_commit, ".")
    if len(entries) > _MAX_BUNDLE_ENTRIES:
        raise ValueError("prepared base exceeds its tracked-file limit")
    object_ids = tuple(entry[2] for entry in entries)
    _validate_git_blob_budget(repository, object_ids)
    blobs = _git_blobs(repository, object_ids)
    for path, mode, object_id in entries:
        if mode not in {"100644", "100755"}:
            raise ValueError(f"prepared base contains a non-regular path: {path}")
        target = destination / PurePosixPath(path)
        _write_safe_file(destination, path, blobs[object_id])
        if os.name == "posix":
            target.chmod(0o755 if mode == "100755" else 0o644)
    for update in updates:
        _write_safe_file(destination, update.path, update.content)
        if os.name == "posix":
            (destination / PurePosixPath(update.path)).chmod(0o644)
    _stage_prepared_updates(destination, updates)


def _validate_git_blob_budget(
    repository: Path,
    object_ids: tuple[str, ...],
) -> None:
    unique = tuple(dict.fromkeys(object_ids))
    completed = _run_git_process(
        repository,
        "cat-file",
        "--batch-check=%(objectname) %(objecttype) %(objectsize)",
        input_data=b"".join(object_id.encode("ascii") + b"\n" for object_id in unique),
    )
    if completed.returncode != 0:
        raise RuntimeError("could not inspect prepared Git object sizes")
    sizes: dict[str, int] = {}
    lines = completed.stdout.splitlines()
    if len(lines) != len(unique):
        raise RuntimeError("prepared Git object size output is incomplete")
    for expected, line in zip(unique, lines, strict=True):
        try:
            observed, kind, raw_size = line.decode("ascii").split()
            size = int(raw_size)
        except (UnicodeDecodeError, ValueError) as error:
            raise RuntimeError("prepared Git object size output is invalid") from error
        if (
            observed != expected
            or kind != "blob"
            or size < 0
            or size > _MAX_BUNDLE_FILE_BYTES
        ):
            raise ValueError("prepared base contains an unsafe or oversized blob")
        sizes[expected] = size
    if sum(sizes[object_id] for object_id in object_ids) > _MAX_BUNDLE_BYTES:
        raise ValueError("prepared base exceeds its tracked-byte limit")


def _validate_prepared_worktree(
    repository: Path,
    destination: Path,
    identity: _LinkedWorktreeIdentity,
    base_commit: str,
    tree_object: str,
    lock_reason: str,
) -> None:
    observed = _linked_worktree_identity(
        repository,
        destination,
        identity.directory_identity,
        base_commit,
        lock_reason,
    )
    if observed != identity:
        raise ValueError("prepared worktree linkage changed")
    expected_entries = _git_tree_entries(repository, tree_object, ".")
    if _git_index_entries(destination, (".",)) != expected_entries:
        raise ValueError("prepared worktree index differs from its approved tree")
    _require_worktree_matches_entries(destination, expected_entries)


def _require_worktree_matches_entries(
    worktree: Path,
    expected_entries: tuple[tuple[str, str, str], ...],
) -> None:
    expected = {path: (mode, object_id) for path, mode, object_id in expected_entries}
    expected_directories = {
        PurePosixPath(path).parent.as_posix()
        for path in expected
        if PurePosixPath(path).parent.as_posix() != "."
    }
    expected_directories |= {
        parent.as_posix()
        for path in expected
        for parent in PurePosixPath(path).parents
        if parent.as_posix() != "."
    }
    observed_files: set[str] = set()
    observed_directories: set[str] = set()
    total_bytes = 0
    object_format = _git(worktree, "rev-parse", "--show-object-format")
    if object_format not in {"sha1", "sha256"}:
        raise ValueError("prepared worktree Git object format is unsupported")

    def visit(directory: Path, relative: PurePosixPath) -> None:
        nonlocal total_bytes
        try:
            entries = sorted(os.scandir(directory), key=lambda entry: entry.name)
        except OSError as error:
            raise ValueError("prepared worktree could not be inventoried") from error
        for entry in entries:
            if not relative.parts and entry.name == ".git":
                continue
            rendered = _safe_relative_path((relative / entry.name).as_posix())
            if entry.is_symlink():
                raise ValueError(f"prepared worktree contains a symlink: {rendered}")
            if entry.is_dir(follow_symlinks=False):
                _platform_directory_identity(Path(entry.path))
                observed_directories.add(rendered)
                visit(Path(entry.path), relative / entry.name)
                continue
            if not entry.is_file(follow_symlinks=False):
                raise ValueError(
                    f"prepared worktree contains a non-regular path: {rendered}"
                )
            content = _read_bounded_regular_file(
                Path(entry.path),
                max_bytes=_MAX_BUNDLE_FILE_BYTES,
                label="prepared worktree file",
                root=worktree,
            )
            total_bytes += len(content)
            if total_bytes > _MAX_BUNDLE_BYTES:
                raise ValueError("prepared worktree exceeds its tracked-byte limit")
            expected_value = expected.get(rendered)
            if expected_value is None:
                raise ValueError("prepared worktree contains an unexpected file")
            mode, object_id = expected_value
            if _git_object_id(object_format, "blob", content) != object_id:
                raise ValueError("prepared worktree bytes differ from its index")
            if os.name == "posix":
                executable = bool(entry.stat(follow_symlinks=False).st_mode & 0o111)
                if executable != (mode == "100755"):
                    raise ValueError("prepared worktree mode differs from its index")
            observed_files.add(rendered)

    visit(worktree, PurePosixPath())
    if observed_files != set(expected) or observed_directories != expected_directories:
        raise ValueError("prepared worktree inventory differs from its index")


def _cleanup_failed_preparation(
    repository: Path,
    destination: Path,
    *,
    reserved_identity: tuple[int, int] | None,
    linked_identity: _LinkedWorktreeIdentity | None,
) -> None:
    if linked_identity is not None:
        _remove_linked_worktree(repository, destination, linked_identity)
        return
    if reserved_identity is None or not os.path.lexists(destination):
        return
    _require_private_directory(destination.parent)
    if _platform_directory_identity(destination) != reserved_identity:
        raise ValueError("prepared worktree reservation identity changed")
    try:
        with os.scandir(destination) as entries:
            if next(entries, None) is not None:
                raise ValueError("prepared worktree reservation is not empty")
        os.rmdir(destination)
    except OSError as error:
        raise ValueError(
            "prepared worktree reservation could not be removed"
        ) from error


def _remove_linked_worktree(
    repository: Path,
    destination: Path,
    identity: _LinkedWorktreeIdentity,
) -> None:
    observed = _linked_worktree_identity(
        repository,
        destination,
        identity.directory_identity,
        identity.base_commit,
        identity.lock_reason,
    )
    if observed != identity:
        raise ValueError("prepared worktree changed before cleanup")
    completed = _run_git_process(
        repository,
        "worktree",
        "remove",
        "--force",
        "--force",
        str(destination),
    )
    if completed.returncode != 0 or os.path.lexists(destination):
        raise RuntimeError("Git could not remove the failed prepared worktree")


def recover_source_review_work(
    destination: Path,
    *,
    remove: bool = False,
) -> SourceReviewRecovery:
    """Inspect or remove only inactive journal- or marker-bound work."""

    destination = _transaction_destination(destination)
    _require_nonrepository_transaction_root(destination.parent)
    guard = _try_acquire_guard(destination)
    if guard is None:
        _require_nonrepository_transaction_root(destination.parent)
        return SourceReviewRecovery(
            orphan_count=0,
            removed_count=0,
            active_count=1,
        )
    try:
        _require_nonrepository_transaction_root(destination.parent)
        result = _recover_inactive_source_review_work(destination, remove=remove)
        _require_nonrepository_transaction_root(destination.parent)
        return result
    finally:
        try:
            _unlock_descriptor(guard)
        finally:
            os.close(guard)


def _recover_inactive_source_review_work(
    destination: Path,
    *,
    remove: bool,
) -> SourceReviewRecovery:
    lock = destination.parent / f".{destination.name}.source-review.lock"
    workspace_prefix = f".{destination.name}.staging-"
    pending_lock_prefix = f".{destination.name}.source-review-lock-pending-"
    work_paths = {
        path
        for path in destination.parent.iterdir()
        if path.name.startswith((workspace_prefix, pending_lock_prefix))
    }
    marked: dict[str, tuple[dict[str, object], list[Path]]] = {}
    journal_marker = _read_guard_journal(destination)
    if journal_marker is not None:
        journal_paths: list[Path] = []
        pending = destination.parent / (
            pending_lock_prefix + str(journal_marker["nonce"])
        )
        workspace = destination.parent / str(journal_marker["workspace_name"])
        for path in (pending, workspace):
            if not os.path.lexists(path):
                continue
            if path.is_symlink() or not path.is_dir():
                raise ValueError("source-review journal path is unsafe")
            marker_path = path / _WORK_MARKER_NAME
            if os.path.lexists(marker_path) and not marker_path.is_symlink():
                try:
                    path_marker = _read_work_marker(path)
                except (OSError, ValueError):
                    path_marker = None
                if path_marker is not None and not _same_work_identity(
                    journal_marker,
                    path_marker,
                ):
                    raise ValueError("source-review work markers disagree")
            journal_paths.append(path)
            work_paths.discard(path)
        marked[str(journal_marker["nonce"])] = (journal_marker, journal_paths)
    lock_marker: dict[str, object] | None = None
    if os.path.lexists(lock):
        if lock.is_symlink() or not lock.is_dir():
            raise ValueError("source-review lock is unsafe")
        lock_marker = _read_work_marker(lock)
        _validate_work_marker_destination(lock_marker, destination)
        if journal_marker is not None and not _same_work_identity(
            journal_marker,
            lock_marker,
        ):
            raise ValueError("source-review work markers disagree")
        workspace = destination.parent / str(lock_marker["workspace_name"])
        if workspace.parent != destination.parent:
            raise ValueError("source-review lock names an unsafe workspace")
        paths = [lock]
        if os.path.lexists(workspace):
            if workspace.is_symlink() or not workspace.is_dir():
                raise ValueError("source-review workspace is unsafe")
            marker_path = workspace / _WORK_MARKER_NAME
            if marker_path.is_file():
                try:
                    workspace_marker = _read_work_marker(workspace)
                except (OSError, ValueError):
                    workspace_marker = None
                if workspace_marker is not None:
                    if not _same_work_identity(lock_marker, workspace_marker):
                        raise ValueError("source-review work markers disagree")
                    lock_marker = workspace_marker
            paths.append(workspace)
            work_paths.discard(workspace)
        nonce = str(lock_marker["nonce"])
        prior = marked.get(nonce)
        if prior is None:
            marked[nonce] = (lock_marker, paths)
        else:
            if not _same_work_identity(prior[0], lock_marker):
                raise ValueError("source-review work markers disagree")
            prior[1].extend(path for path in paths if path not in prior[1])
    for path in work_paths:
        if path.is_symlink() or not path.is_dir():
            continue
        marker_path = path / _WORK_MARKER_NAME
        if not os.path.lexists(marker_path):
            continue
        try:
            marker = _read_work_marker(path)
        except (OSError, ValueError):
            continue
        try:
            _validate_work_marker_path(marker, destination, path)
        except ValueError:
            continue
        nonce = str(marker["nonce"])
        prior = marked.get(nonce)
        if prior is None:
            marked[nonce] = (marker, [path])
        else:
            if not _same_work_identity(prior[0], marker):
                raise ValueError("source-review work markers disagree")
            prior[1].append(path)
    removed = 0
    for marker, paths in marked.values():
        if str(marker["destination_name"]) != destination.name:
            raise ValueError("source-review work marker targets another destination")
        if remove:
            _require_nonrepository_transaction_root(destination.parent)
            for path in paths:
                if path.is_symlink() or not path.is_dir():
                    raise ValueError("source-review recovery path is unsafe")
                shutil.rmtree(path)
            if journal_marker is not None and _same_work_identity(
                marker,
                journal_marker,
            ):
                _clear_guard_journal(destination, journal_marker)
            removed += 1
    return SourceReviewRecovery(
        orphan_count=len(marked),
        removed_count=removed,
        active_count=0,
    )


def _acquire_work_lock(
    destination: Path,
    *,
    family_id: str,
    created_at: str,
    operation: str,
) -> _HeldWorkLock:
    if operation not in _WORK_OPERATIONS:
        raise ValueError("source-review operation is invalid")
    nonce = secrets.token_hex(16)
    workspace_name = f".{destination.name}.staging-{nonce}"
    marker = _work_marker(
        destination_name=destination.name,
        family_id=family_id,
        created_at=created_at,
        workspace_name=workspace_name,
        nonce=nonce,
        operation=operation,
    )
    lock = destination.parent / f".{destination.name}.source-review.lock"
    pending_lock = (
        destination.parent / f".{destination.name}.source-review-lock-pending-{nonce}"
    )
    workspace = destination.parent / workspace_name
    descriptor = _try_acquire_guard(destination)
    if descriptor is None:
        raise RuntimeError("source-review destination has active work")
    published_lock = False
    try:
        if os.path.lexists(lock) or os.path.lexists(_guard_journal_path(destination)):
            raise RuntimeError(
                "source-review destination has active or stale work; inspect recovery"
            )
        _write_guard_journal(destination, marker)
        pending_lock.mkdir(mode=0o700)
        _write_work_marker(pending_lock, marker)
        try:
            publish_directory(pending_lock, lock)
        except FileExistsError as error:
            raise RuntimeError(
                "source-review destination has active or stale work; inspect recovery"
            ) from error
        published_lock = True
        _sync_directory(destination.parent)
        workspace.mkdir(mode=0o700)
        _write_work_marker(workspace, marker)
    except BaseException:
        try:
            for cleanup in (workspace, lock if published_lock else pending_lock):
                with suppress(OSError):
                    if cleanup.is_dir() and not cleanup.is_symlink():
                        shutil.rmtree(cleanup)
            if not any(
                os.path.lexists(path) for path in (workspace, lock, pending_lock)
            ):
                with suppress(OSError, ValueError):
                    _clear_guard_journal(destination, marker)
        finally:
            with suppress(OSError):
                _unlock_descriptor(descriptor)
            with suppress(OSError):
                os.close(descriptor)
        raise
    return _HeldWorkLock(
        path=lock,
        descriptor=descriptor,
        workspace=workspace,
        marker=marker,
    )


def _write_work_marker(directory: Path, marker: dict[str, object]) -> None:
    target = directory / _WORK_MARKER_NAME
    temporary = directory / ".source-review-work.pending"
    descriptor = os.open(
        temporary,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        0o600,
    )
    try:
        try:
            content = memoryview(canonical_bytes(marker))
            while content:
                written = os.write(descriptor, content)
                if written <= 0:
                    raise OSError("could not write source-review work marker")
                content = content[written:]
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    except BaseException:
        with suppress(OSError):
            temporary.unlink()
        raise
    os.replace(temporary, target)
    _sync_directory(directory)


def _sync_directory(directory: Path) -> None:
    if os.name == "nt":
        return
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _release_work_lock(work: _HeldWorkLock) -> None:
    destination = work.path.parent / str(work.marker["destination_name"])
    try:
        for path in (work.workspace, work.path):
            with suppress(OSError, ValueError):
                if path.is_dir() and not path.is_symlink():
                    shutil.rmtree(path)
        if not os.path.lexists(work.workspace) and not os.path.lexists(work.path):
            with suppress(OSError, ValueError):
                _clear_guard_journal(destination, work.marker)
    finally:
        with suppress(OSError):
            _unlock_descriptor(work.descriptor)
        with suppress(OSError):
            os.close(work.descriptor)


def _bind_work_digests(
    work: _HeldWorkLock,
    *,
    baseline_source_digest: str,
    candidate_source_digest: str,
) -> None:
    payload = {
        key: value for key, value in work.marker.items() if key != "marker_digest"
    }
    payload["baseline_source_digest"] = baseline_source_digest
    payload["candidate_source_digest"] = candidate_source_digest
    marker = {**payload, "marker_digest": digest(canonical_bytes(payload))}
    _write_work_marker(work.workspace, marker)


def _lock_descriptor(descriptor: int) -> None:
    if os.name == "nt":
        module = importlib.import_module("msvcrt")
        os.lseek(descriptor, 0, os.SEEK_SET)
        module.locking(descriptor, module.LK_NBLCK, 1)
        return
    module = importlib.import_module("fcntl")
    module.flock(descriptor, module.LOCK_EX | module.LOCK_NB)


def _unlock_descriptor(descriptor: int) -> None:
    if os.name == "nt":
        module = importlib.import_module("msvcrt")
        os.lseek(descriptor, 0, os.SEEK_SET)
        module.locking(descriptor, module.LK_UNLCK, 1)
        return
    module = importlib.import_module("fcntl")
    module.flock(descriptor, module.LOCK_UN)


def _try_acquire_guard(destination: Path) -> int | None:
    guard = destination.parent / f".{destination.name}.source-review.guard"
    expected = canonical_bytes(
        {
            "schema_version": _GUARD_VERSION,
            "destination_name": destination.name,
        }
    )
    _ensure_guard(guard, expected)
    flags = os.O_RDWR
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(guard, flags)
    except OSError as error:
        raise ValueError("source-review guard is unsafe") from error
    try:
        path_status = os.stat(guard, follow_symlinks=False)
        descriptor_status = os.fstat(descriptor)
        if (
            not stat.S_ISREG(path_status.st_mode)
            or path_status.st_nlink != 1
            or (path_status.st_dev, path_status.st_ino)
            != (descriptor_status.st_dev, descriptor_status.st_ino)
        ):
            raise ValueError("source-review guard is unsafe")
        if os.read(descriptor, len(expected) + 1) != expected:
            raise ValueError("source-review guard is invalid")
        if os.fstat(descriptor).st_nlink != 1:
            raise ValueError("source-review guard is invalid")
        os.lseek(descriptor, 0, os.SEEK_SET)
        try:
            _lock_descriptor(descriptor)
        except (BlockingIOError, PermissionError):
            os.close(descriptor)
            return None
        except OSError as error:
            if error.errno in {errno.EACCES, errno.EAGAIN}:
                os.close(descriptor)
                return None
            raise
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def _ensure_guard(path: Path, content: bytes) -> None:
    if os.path.lexists(path):
        return
    temporary = path.parent / f".{path.name}.pending-{secrets.token_hex(16)}"
    try:
        _write_new_file(temporary, content)
    except BaseException:
        with suppress(OSError):
            temporary.unlink()
        raise
    try:
        publish_path(temporary, path)
        _sync_directory(path.parent)
    except FileExistsError:
        pass
    finally:
        with suppress(OSError):
            temporary.unlink()


def _guard_journal_path(destination: Path) -> Path:
    return destination.parent / f".{destination.name}{_GUARD_JOURNAL_SUFFIX}"


def _write_guard_journal(
    destination: Path,
    marker: dict[str, object],
) -> None:
    target = _guard_journal_path(destination)
    temporary = target.parent / f".{target.name}.pending-{secrets.token_hex(16)}"
    try:
        _write_new_file(temporary, canonical_bytes(marker))
        publish_path(temporary, target)
        _sync_directory(target.parent)
    finally:
        with suppress(OSError):
            temporary.unlink()


def _read_guard_journal(destination: Path) -> dict[str, object] | None:
    target = _guard_journal_path(destination)
    if not os.path.lexists(target):
        return None
    marker = _read_work_marker(target)
    _validate_work_marker_destination(marker, destination)
    return marker


def _clear_guard_journal(
    destination: Path,
    marker: dict[str, object],
) -> None:
    target = _guard_journal_path(destination)
    if not os.path.lexists(target):
        return
    current = _read_guard_journal(destination)
    if current is None or not _same_work_identity(current, marker):
        raise ValueError("source-review journal identity changed")
    target.unlink()
    _sync_directory(target.parent)


def _write_new_file(path: Path, content: bytes) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        view = memoryview(content)
        while view:
            written = os.write(descriptor, view)
            if written <= 0:
                raise OSError("could not write source-review transaction file")
            view = view[written:]
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _work_marker(
    *,
    destination_name: str,
    family_id: str,
    created_at: str,
    workspace_name: str,
    nonce: str,
    operation: str,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "schema_version": _WORK_VERSION,
        "operation": operation,
        "destination_name": destination_name,
        "family_id": family_id,
        "created_at": created_at,
        "pid": os.getpid(),
        "nonce": nonce,
        "workspace_name": workspace_name,
        "baseline_source_digest": None,
        "candidate_source_digest": None,
    }
    return {**payload, "marker_digest": digest(canonical_bytes(payload))}


def _read_work_marker(path: Path) -> dict[str, object]:
    if path.is_symlink():
        raise ValueError("source-review work marker path is unsafe")
    marker_path = path / ".source-review-work.json" if path.is_dir() else path
    value = _read_canonical_regular_json(marker_path)
    required = {
        "schema_version",
        "operation",
        "destination_name",
        "family_id",
        "created_at",
        "pid",
        "nonce",
        "workspace_name",
        "baseline_source_digest",
        "candidate_source_digest",
        "marker_digest",
    }
    if set(value) != required:
        raise ValueError("source-review work marker has unexpected fields")
    marker_digest = value.pop("marker_digest")
    if (
        value.get("schema_version") != _WORK_VERSION
        or value.get("operation") not in _WORK_OPERATIONS
        or not isinstance(value.get("destination_name"), str)
        or not isinstance(value.get("family_id"), str)
        or not isinstance(value.get("pid"), int)
        or int(value["pid"]) <= 0
        or not isinstance(value.get("nonce"), str)
        or not re.fullmatch(r"[0-9a-f]{32}", str(value["nonce"]))
        or not isinstance(value.get("workspace_name"), str)
        or not _valid_workspace_name(value.get("workspace_name"))
        or not _optional_digest(value.get("baseline_source_digest"))
        or not _optional_digest(value.get("candidate_source_digest"))
        or marker_digest != digest(canonical_bytes(value))
    ):
        raise ValueError("source-review work marker is invalid")
    _declared_timestamp_value(value.get("created_at"))
    return {**value, "marker_digest": marker_digest}


def _read_canonical_regular_json(
    path: Path,
    *,
    max_bytes: int = 65_536,
    label: str = "work marker",
) -> dict[str, Any]:
    value, _raw = _read_canonical_regular_json_with_bytes(
        path,
        max_bytes=max_bytes,
        label=label,
    )
    return value


def _read_canonical_regular_json_with_bytes(
    path: Path,
    *,
    max_bytes: int,
    label: str,
) -> tuple[dict[str, Any], bytes]:
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if hasattr(os, "O_NONBLOCK"):
        flags |= os.O_NONBLOCK
    try:
        descriptor = os.open(path, flags)
    except OSError as error:
        raise ValueError(f"source-review {label} is unsafe") from error
    try:
        before = os.fstat(descriptor)
        path_status = os.stat(path, follow_symlinks=False)
        if (
            not stat.S_ISREG(before.st_mode)
            or before.st_nlink != 1
            or (before.st_dev, before.st_ino)
            != (path_status.st_dev, path_status.st_ino)
            or before.st_size > max_bytes
        ):
            raise ValueError(f"source-review {label} is unsafe")
        chunks: list[bytes] = []
        remaining = before.st_size
        while remaining:
            chunk = os.read(descriptor, remaining)
            if not chunk:
                raise ValueError(f"source-review {label} changed while reading")
            chunks.append(chunk)
            remaining -= len(chunk)
        after = os.fstat(descriptor)
        if (
            after.st_nlink != 1
            or after.st_size != before.st_size
            or after.st_mtime_ns != before.st_mtime_ns
        ):
            raise ValueError(f"source-review {label} changed while reading")
    finally:
        os.close(descriptor)
    raw = b"".join(chunks)
    try:
        value = json.loads(raw)
    except (TypeError, ValueError, UnicodeError) as error:
        raise ValueError(f"source-review {label} is not canonical JSON") from error
    if not isinstance(value, dict) or canonical_bytes(value) != raw:
        raise ValueError(f"source-review {label} is not canonical JSON")
    return value, raw


def _optional_digest(value: object) -> bool:
    return value is None or (
        isinstance(value, str)
        and re.fullmatch(r"sha256:[0-9a-f]{64}", value) is not None
    )


def _valid_workspace_name(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        _safe_relative_path(value)
    except ValueError:
        return False
    return re.fullmatch(r"\..+\.staging-[0-9a-f]{32}", value) is not None


def _same_work_identity(
    first: dict[str, object],
    second: dict[str, object],
) -> bool:
    keys = {
        "schema_version",
        "operation",
        "destination_name",
        "family_id",
        "created_at",
        "pid",
        "nonce",
        "workspace_name",
    }
    return all(first.get(key) == second.get(key) for key in keys)


def _validate_work_marker_destination(
    marker: dict[str, object],
    destination: Path,
) -> None:
    nonce = str(marker["nonce"])
    expected_workspace = f".{destination.name}.staging-{nonce}"
    if (
        marker["destination_name"] != destination.name
        or marker["workspace_name"] != expected_workspace
    ):
        raise ValueError("source-review work marker targets another destination")


def _validate_work_marker_path(
    marker: dict[str, object],
    destination: Path,
    path: Path,
) -> None:
    _validate_work_marker_destination(marker, destination)
    nonce = str(marker["nonce"])
    allowed_names = {
        str(marker["workspace_name"]),
        f".{destination.name}.source-review-lock-pending-{nonce}",
    }
    if path.parent != destination.parent or path.name not in allowed_names:
        raise ValueError("source-review work marker does not own this path")


def _repository_root(path: Path) -> Path:
    absolute = path.absolute()
    if path.is_symlink() or not path.is_dir() or absolute != path.resolve():
        raise ValueError("repository root must be a regular directory")
    root = absolute
    _require_supported_git(root)
    _validate_local_git_metadata(root)
    observed = _git(root, "rev-parse", "--show-toplevel")
    if Path(observed).resolve() != root:
        raise ValueError("repository root does not match Git")
    _validate_local_git_metadata(root)
    return root


def _require_supported_git(repository: Path) -> None:
    completed = _run_git_process(repository, "--version", text=True)
    match = re.match(r"git version (\d+)\.(\d+)\.(\d+)", completed.stdout)
    if completed.returncode != 0 or match is None:
        raise RuntimeError("source review requires a supported Git installation")
    version = tuple(int(part) for part in match.groups())
    if version < (2, 45, 0):
        raise RuntimeError("source review requires Git 2.45 or newer")


def _validate_local_git_metadata(repository: Path) -> None:
    git_directory, common = _filesystem_git_directories(repository)
    for config, root in (
        (common / "config", common),
        (git_directory / "config.worktree", git_directory),
    ):
        if not os.path.lexists(config):
            continue
        raw = _read_bounded_regular_file(
            config,
            max_bytes=1 * _MIB,
            label="Git configuration",
            root=root,
        )
        _validate_local_git_config(raw)
    for metadata in (
        common / "info" / "grafts",
        common / "objects" / "info" / "alternates",
        common / "objects" / "info" / "http-alternates",
        common / "shallow",
        git_directory / "shallow",
    ):
        if os.path.lexists(metadata):
            raise ValueError("source-review Git metadata is unsupported")
    for optional in (
        common / "info" / "exclude",
        common / "info" / "attributes",
        git_directory / "info" / "exclude",
        git_directory / "info" / "attributes",
    ):
        if os.path.lexists(optional):
            root = common if optional.is_relative_to(common) else git_directory
            _read_bounded_regular_file(
                optional,
                max_bytes=1 * _MIB,
                label="Git metadata",
                root=root,
            )


def _filesystem_git_directories(repository: Path) -> tuple[Path, Path]:
    dot_git = repository / ".git"
    if dot_git.is_dir() and not dot_git.is_symlink():
        _platform_directory_identity(dot_git)
        if os.path.lexists(dot_git / "commondir"):
            raise ValueError("source-review Git common-directory indirection is unsafe")
        return dot_git, dot_git
    raw = _read_bounded_regular_file(
        dot_git,
        max_bytes=4096,
        label="Git directory file",
        root=repository,
    )
    try:
        rendered = raw.decode("utf-8").rstrip("\n")
    except UnicodeDecodeError as error:
        raise ValueError("source-review Git directory file is invalid") from error
    if not rendered.startswith("gitdir: ") or "\n" in rendered:
        raise ValueError("source-review Git directory file is invalid")
    git_directory = Path(rendered.removeprefix("gitdir: "))
    if not git_directory.is_absolute():
        git_directory = repository / git_directory
    git_directory = git_directory.resolve(strict=True)
    _platform_directory_identity(git_directory)
    commondir_file = git_directory / "commondir"
    if os.path.lexists(commondir_file):
        raw_common = _read_bounded_regular_file(
            commondir_file,
            max_bytes=4096,
            label="Git common-directory file",
            root=git_directory,
        )
        try:
            common_text = raw_common.decode("utf-8").rstrip("\n")
        except UnicodeDecodeError as error:
            raise ValueError("source-review Git common directory is invalid") from error
        common = Path(common_text)
        if not common.is_absolute():
            common = git_directory / common
        common = common.resolve(strict=True)
    else:
        common = git_directory
    _platform_directory_identity(common)
    if git_directory != common and not git_directory.is_relative_to(
        common / "worktrees"
    ):
        raise ValueError("source-review Git directory is outside Git storage")
    return git_directory, common


def _validate_local_git_config(raw: bytes) -> None:
    if raw.startswith(b"\xef\xbb\xbf"):
        raise ValueError("source-review Git configuration is invalid")
    try:
        rendered = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError("source-review Git configuration is invalid") from error
    if "\0" in rendered or re.search(
        r"(?im)^\s*\[\s*include(?:if)?(?:\s|\])",
        rendered,
    ):
        raise ValueError("source-review Git configuration includes external input")
    if re.search(
        r"(?im)^\s*(?:excludesfile|attributesfile)\s*=",
        rendered,
    ):
        raise ValueError("source-review Git configuration names external input")
    if re.search(r"(?im)^\s*\[\s*filter(?:[.\s]|\])", rendered) or re.search(
        r"(?im)^\s*filter\.",
        rendered,
    ):
        raise ValueError("source-review Git configuration executes filters")
    if re.search(r"(?im)^\s*\[\s*fsck\s*\]", rendered) or re.search(
        r"(?im)^\s*fsck\.",
        rendered,
    ):
        raise ValueError("source-review Git configuration weakens object checks")


def _transaction_destination(path: Path) -> Path:
    if not path.is_absolute():
        raise ValueError("proposal destination must be absolute")
    if path.name != unicodedata.normalize("NFKC", path.name).casefold():
        raise ValueError(
            "proposal destination name must use canonical lowercase spelling"
        )
    _safe_relative_path(path.name)
    parent = path.parent
    if parent.is_symlink() or not parent.is_dir() or parent.resolve() != parent:
        raise ValueError("proposal destination parent must be a regular directory")
    return path


def _require_nonrepository_transaction_root(path: Path) -> None:
    try:
        completed = _run_git_process(
            path,
            "rev-parse",
            "--is-inside-work-tree",
            "--is-inside-git-dir",
            "--is-bare-repository",
            text=True,
        )
    except RuntimeError as error:
        raise ValueError("source-review Git boundary could not be inspected") from error
    if completed.returncode == 0:
        raise ValueError("source approval must remain outside Git storage")
    if "fatal: not a git repository" not in completed.stderr or _contains_git_metadata(
        path
    ):
        raise ValueError("source-review Git boundary could not be inspected")


def _contains_git_metadata(path: Path) -> bool:
    cursor = path
    while True:
        if _path_exists(cursor / ".git"):
            return True
        if all(_path_exists(cursor / name) for name in ("HEAD", "objects", "refs")):
            return True
        if cursor.parent == cursor:
            return False
        cursor = cursor.parent


def _path_exists(path: Path) -> bool:
    try:
        os.lstat(path)
    except FileNotFoundError:
        return False
    except OSError as error:
        raise ValueError("source-review Git boundary could not be inspected") from error
    return True


def _contained_directory(repository: Path, path: Path) -> Path:
    absolute = path.absolute()
    if not absolute.is_relative_to(repository):
        raise ValueError("source root must be lexically inside the repository")
    cursor = repository
    for component in absolute.relative_to(repository).parts:
        cursor /= component
        try:
            status = os.stat(cursor, follow_symlinks=False)
        except OSError as error:
            raise ValueError("source root is unsafe") from error
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        attributes = getattr(status, "st_file_attributes", 0)
        if (
            stat.S_ISLNK(status.st_mode)
            or bool(reparse_flag and attributes & reparse_flag)
            or getattr(cursor, "is_junction", lambda: False)()
        ):
            raise ValueError("source root traverses a symlink or reparse point")
    if not absolute.is_dir():
        raise ValueError("source root must be a regular directory")
    resolved = absolute.resolve()
    if not resolved.is_relative_to(repository):
        raise ValueError("source root must be inside the repository")
    return resolved


def _git_commit(repository: Path) -> str:
    commit = _git(repository, "rev-parse", "--verify", "HEAD")
    if not _COMMIT.fullmatch(commit):
        raise ValueError("Git returned an invalid commit identity")
    return commit


def _git_symbolic_head(repository: Path) -> str:
    completed = _run_git_process(
        repository,
        "symbolic-ref",
        "--quiet",
        "HEAD",
        text=True,
    )
    value = completed.stdout.strip()
    if completed.returncode != 0 or not value.startswith("refs/heads/"):
        raise ValueError("source preparation requires a checked-out branch")
    return value


def _relevant_paths(
    repository: Path,
    source: Path,
    generator_paths: tuple[str, ...],
) -> tuple[str, ...]:
    source_relative = source.relative_to(repository).as_posix()
    paths = _validated_paths(
        (
            source_relative,
            *generator_paths,
            _RUNTIME_PATH,
            *_RUNTIME_FILES,
        ),
        label="relevant",
    )
    return tuple(sorted(set(paths)))


def _require_index_matches_commit(
    repository: Path,
    commit: str,
    relative_paths: tuple[str, ...],
) -> None:
    expected: dict[str, tuple[str, str]] = {}
    for relative in relative_paths:
        for path, mode, object_id in _git_tree_entries(repository, commit, relative):
            prior = expected.get(path)
            value = (mode, object_id)
            if prior is not None and prior != value:
                raise ValueError("source-review Git paths overlap inconsistently")
            expected[path] = value
    observed = {
        path: (mode, object_id)
        for path, mode, object_id in _git_index_entries(
            repository,
            relative_paths,
        )
    }
    if observed != expected:
        raise ValueError("source-review Git index differs from its commit")


def _git_index_entries(
    repository: Path,
    relative_paths: tuple[str, ...],
) -> tuple[tuple[str, str, str], ...]:
    completed = _run_git_process(
        repository,
        "ls-files",
        "--stage",
        "-z",
        "--full-name",
        "--",
        *relative_paths,
        max_output_bytes=_MAX_GIT_TREE_BYTES,
    )
    if completed.returncode != 0:
        raise RuntimeError("could not inspect the source-review Git index")
    entries: list[tuple[str, str, str]] = []
    for raw_entry in completed.stdout.split(b"\0"):
        if not raw_entry:
            continue
        if len(entries) >= _MAX_BUNDLE_ENTRIES:
            raise ValueError("source-review Git index exceeds its entry limit")
        try:
            metadata, raw_path = raw_entry.split(b"\t", 1)
            mode, object_id, stage = metadata.decode("ascii").split()
            path = raw_path.decode("utf-8")
        except (UnicodeDecodeError, ValueError) as error:
            raise ValueError("source-review Git index is invalid") from error
        _safe_relative_path(path)
        if (
            stage != "0"
            or mode not in {"100644", "100755"}
            or not _GIT_OBJECT.fullmatch(object_id)
        ):
            raise ValueError("source-review Git index is invalid")
        entries.append((path, mode, object_id))
    flags = _run_git_process(
        repository,
        "ls-files",
        "-v",
        "-z",
        "--full-name",
        "--",
        *relative_paths,
        max_output_bytes=_MAX_GIT_TREE_BYTES,
    )
    if flags.returncode != 0:
        raise RuntimeError("could not inspect source-review Git index flags")
    for raw_entry in flags.stdout.split(b"\0"):
        if raw_entry and not raw_entry.startswith(b"H "):
            raise ValueError("source-review Git index has hidden entries")
    entries.sort()
    _reject_casefold_collisions(tuple(path for path, _, _ in entries))
    return tuple(entries)


def _require_live_relevant_paths(
    repository: Path,
    commit: str,
    relative_paths: tuple[str, ...],
    *,
    source_path: str,
    expected_source_inventory: tuple[dict[str, object], ...],
) -> None:
    source = _contained_directory(repository, repository / PurePosixPath(source_path))
    _require_live_source_matches(source, expected_source_inventory)
    entries: dict[str, tuple[str, str]] = {}
    for relative in relative_paths:
        for path, mode, object_id in _git_tree_entries(repository, commit, relative):
            value = (mode, object_id)
            prior = entries.get(path)
            if prior is not None and prior != value:
                raise ValueError("source-review Git paths overlap inconsistently")
            entries[path] = value
    object_ids = tuple(value[1] for value in entries.values())
    _validate_git_blob_budget(repository, object_ids)
    blobs = _git_blobs(repository, object_ids)
    total_bytes = 0
    for path, (mode, object_id) in entries.items():
        live = _lexical_repository_path(repository, path)
        content = _read_bounded_regular_file(
            live,
            max_bytes=_MAX_BUNDLE_FILE_BYTES,
            label="source-review live Git file",
            root=repository,
        )
        total_bytes += len(content)
        if total_bytes > _MAX_BUNDLE_BYTES:
            raise ValueError("source-review live Git inputs exceed their byte limit")
        if content != blobs[object_id]:
            raise ValueError("source-review live Git inputs differ from their commit")
        if os.name == "posix":
            executable = bool(live.stat(follow_symlinks=False).st_mode & 0o111)
            if executable != (mode == "100755"):
                raise ValueError("source-review live Git input mode differs")
    untracked = _git_other_paths(
        repository,
        relative_paths,
        ignored=False,
    )
    if untracked:
        raise ValueError("source-review relevant paths contain untracked files")
    ignored = _git_other_paths(
        repository,
        relative_paths,
        ignored=True,
    )
    unexpected_ignored = tuple(
        path for path in ignored if not _allowed_python_cache(path)
    )
    if unexpected_ignored:
        raise ValueError("source-review relevant paths contain ignored inputs")


def _git_other_paths(
    repository: Path,
    relative_paths: tuple[str, ...],
    *,
    ignored: bool,
) -> tuple[str, ...]:
    arguments = ["ls-files", "--others", "-z", "--full-name"]
    if ignored:
        arguments.extend(("--ignored", "--exclude-standard"))
    else:
        arguments.append("--exclude-standard")
    arguments.extend(("--", *relative_paths))
    completed = _run_git_process(
        repository,
        *arguments,
        max_output_bytes=_MAX_GIT_TREE_BYTES,
    )
    if completed.returncode != 0:
        raise RuntimeError("could not inspect source-review untracked paths")
    paths: list[str] = []
    for raw_path in completed.stdout.split(b"\0"):
        if not raw_path:
            continue
        try:
            path = raw_path.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ValueError("source-review untracked path is invalid") from error
        if len(paths) >= _MAX_BUNDLE_ENTRIES:
            raise ValueError("source-review untracked paths exceed their entry limit")
        paths.append(_safe_relative_path(path))
    _reject_casefold_collisions(tuple(paths))
    return tuple(sorted(paths))


def _allowed_python_cache(path: str) -> bool:
    parts = PurePosixPath(path).parts
    return (
        path.endswith(".pyc")
        and "__pycache__" in parts
        and (
            path.startswith(f"{_RUNTIME_PATH}/")
            or path.startswith("scripts/__pycache__/")
        )
    )


def _validate_generator_inputs(
    repository: Path,
    commit: str,
    relative_paths: tuple[str, ...],
) -> None:
    all_entries: list[tuple[str, str, str]] = []
    for relative in relative_paths:
        entries = _git_tree_entries(repository, commit, relative)
        if not entries:
            raise ValueError(f"source-review Git input is not tracked: {relative}")
        for path, mode, _object_id in entries:
            if mode not in {"100644", "100755"}:
                raise ValueError(f"source-review Git input is not regular: {path}")
        all_entries.extend(entries)
    blobs = _git_blobs(repository, tuple(item[2] for item in all_entries))
    for path, _, object_id in all_entries:
        live = _lexical_repository_path(repository, path)
        if live.is_symlink() or not live.is_file():
            raise ValueError(f"source-review Git input is not regular: {path}")
        if live.read_bytes() != blobs[object_id]:
            raise ValueError("source-review Git inputs must be clean")
    _require_clean_paths(repository, relative_paths)


def _validate_runtime_identity(repository: Path, commit: str) -> None:
    runtime = Path(__file__).resolve().parent
    entries = _git_tree_entries(repository, commit, _RUNTIME_PATH)
    if not entries:
        raise ValueError("source-review runtime is absent from the generator commit")
    prefix = f"{_RUNTIME_PATH}/"
    blobs = _git_blobs(repository, tuple(item[2] for item in entries))
    for path, mode, object_id in entries:
        if mode not in {"100644", "100755"} or not path.startswith(prefix):
            raise ValueError("source-review runtime identity is invalid")
        relative = _safe_relative_path(path.removeprefix(prefix))
        installed = runtime / relative
        if installed.is_symlink() or not installed.is_file():
            raise ValueError(
                "source-review runtime does not match the generator commit"
            )
        if installed.read_bytes() != blobs[object_id]:
            raise ValueError(
                "source-review runtime does not match the generator commit"
            )


def _materialize_git_source(
    repository: Path,
    commit: str,
    source_relative: str,
    destination: Path,
) -> tuple[dict[str, object], ...]:
    entries = tuple(
        sorted(
            _git_tree_entries(repository, commit, source_relative),
            key=lambda item: item[0],
        )
    )
    if not entries:
        raise ValueError("release source is absent from the generator commit")
    prefix = f"{source_relative}/"
    blobs = _git_blobs(repository, tuple(item[2] for item in entries))
    destination.mkdir()
    for path, mode, object_id in entries:
        if mode != "100644" or not path.startswith(prefix):
            raise ValueError(f"release source contains a non-regular path: {path}")
        relative = _safe_relative_path(path.removeprefix(prefix))
        _write_safe_file(destination, relative, blobs[object_id])
    return _source_inventory(destination)


def _git_tree_entries(
    repository: Path,
    commit: str,
    relative: str,
) -> tuple[tuple[str, str, str], ...]:
    output = _bounded_git_output(
        repository,
        (
            "ls-tree",
            "-r",
            "-z",
            "--full-tree",
            commit,
            "--",
            relative,
        ),
        max_bytes=_MAX_GIT_TREE_BYTES,
    )
    entries: list[tuple[str, str, str]] = []
    for raw_entry in output.split(b"\0"):
        if not raw_entry:
            continue
        if len(entries) >= _MAX_BUNDLE_ENTRIES:
            raise ValueError("source-review Git tree exceeds its entry limit")
        try:
            metadata, raw_path = raw_entry.split(b"\t", 1)
            mode, object_kind, object_id = metadata.decode("ascii").split()
            path = raw_path.decode("utf-8")
        except (UnicodeDecodeError, ValueError) as error:
            raise ValueError(
                "source-review Git tree contains an unsafe path"
            ) from error
        _safe_relative_path(path)
        if object_kind != "blob" or not _GIT_OBJECT.fullmatch(object_id):
            raise ValueError("source-review Git tree entry is invalid")
        entries.append((path, mode, object_id))
    _reject_casefold_collisions(tuple(path for path, _, _ in entries))
    return tuple(entries)


def _bounded_git_output(
    repository: Path,
    arguments: tuple[str, ...],
    *,
    max_bytes: int,
) -> bytes:
    completed = _run_git_process(
        repository,
        *arguments,
        max_output_bytes=max_bytes,
    )
    if completed.returncode != 0:
        raise RuntimeError("could not inspect source-review Git objects")
    return completed.stdout


def _git_blobs(
    repository: Path,
    object_ids: tuple[str, ...],
) -> dict[str, bytes]:
    unique = tuple(dict.fromkeys(object_ids))
    if not unique:
        return {}
    completed = _run_git_process(
        repository,
        "cat-file",
        "--batch",
        input_data=b"".join(object_id.encode("ascii") + b"\n" for object_id in unique),
        max_output_bytes=_MAX_BUNDLE_BYTES + 4 * _MIB,
    )
    if completed.returncode != 0:
        raise RuntimeError("could not read source-review Git objects")
    object_format = _git(repository, "rev-parse", "--show-object-format")
    if object_format not in {"sha1", "sha256"}:
        raise ValueError("source-review Git object format is unsupported")
    blobs: dict[str, bytes] = {}
    position = 0
    for expected in unique:
        line_end = completed.stdout.find(b"\n", position)
        if line_end < 0:
            raise RuntimeError("source-review Git object batch is truncated")
        try:
            observed, kind, raw_size = (
                completed.stdout[position:line_end].decode("ascii").split()
            )
            size = int(raw_size)
        except (UnicodeDecodeError, ValueError) as error:
            raise RuntimeError("source-review Git object batch is invalid") from error
        if observed != expected or kind != "blob" or size < 0:
            raise RuntimeError("source-review Git object batch is invalid")
        start = line_end + 1
        end = start + size
        if end >= len(completed.stdout) or completed.stdout[end : end + 1] != b"\n":
            raise RuntimeError("source-review Git object batch is truncated")
        content = completed.stdout[start:end]
        if _git_object_id(object_format, "blob", content) != expected:
            raise RuntimeError("source-review Git object content is corrupt")
        blobs[expected] = content
        position = end + 1
    if position != len(completed.stdout):
        raise RuntimeError("source-review Git object batch has trailing data")
    return blobs


def _validate_git_object_closure(repository: Path, commit: str) -> None:
    _validate_local_git_metadata(repository)
    try:
        _bounded_git_output(
            repository,
            (
                "fsck",
                "--strict",
                "--no-dangling",
                "--no-reflogs",
                commit,
            ),
            max_bytes=4 * _MIB,
        )
    except (RuntimeError, ValueError) as error:
        raise ValueError("source proposal Git object integrity check failed") from error
    _validate_local_git_metadata(repository)


def _git_object_id(object_format: str, kind: str, content: bytes) -> str:
    framed = f"{kind} {len(content)}\0".encode("ascii") + content
    return hashlib.new(object_format, framed, usedforsecurity=False).hexdigest()


def _git_file_sha256(repository: Path, commit: str, relative: str) -> str:
    return _sha256(_git_file_bytes(repository, commit, relative))


def _git_file_bytes(repository: Path, commit: str, relative: str) -> bytes:
    entries = _git_tree_entries(repository, commit, relative)
    if (
        len(entries) != 1
        or entries[0][0] != relative
        or entries[0][1] != "100644"
    ):
        raise ValueError(f"source-review Git file is invalid: {relative}")
    return _git_blobs(repository, (entries[0][2],))[entries[0][2]]


def _git_family_files(
    repository: Path,
    commit: str,
    source_relative: str,
    expected_paths: tuple[str, ...],
) -> dict[str, bytes]:
    prefix = f"{source_relative}/"
    expected = set(expected_paths)
    selected: dict[str, str] = {}
    for path, mode, object_id in _git_tree_entries(
        repository,
        commit,
        source_relative,
    ):
        if not path.startswith(prefix):
            raise ValueError("source-review Git family path is invalid")
        relative = path.removeprefix(prefix)
        if relative not in expected:
            continue
        if mode != "100644" or relative in selected:
            raise ValueError("source-review Git family file is invalid")
        selected[relative] = object_id
    if set(selected) != expected:
        raise ValueError("source-review Git family is incomplete")
    blobs = _git_blobs(repository, tuple(selected.values()))
    return {path: blobs[object_id] for path, object_id in selected.items()}


def _git_source_inventory(
    repository: Path,
    commit: str,
    source_relative: str,
) -> tuple[dict[str, object], ...]:
    prefix = f"{source_relative}/"
    entries = _git_tree_entries(repository, commit, source_relative)
    if not entries:
        raise ValueError("release source is absent from its Git baseline")
    blobs = _git_blobs(repository, tuple(object_id for _, _, object_id in entries))
    inventory: list[dict[str, object]] = []
    total_bytes = 0
    for path, mode, object_id in entries:
        if mode != "100644" or not path.startswith(prefix):
            raise ValueError(f"release source contains a non-regular path: {path}")
        relative = _safe_relative_path(path.removeprefix(prefix))
        content = blobs[object_id]
        total_bytes += len(content)
        if total_bytes > _MAX_BUNDLE_BYTES:
            raise ValueError("release source exceeds its aggregate byte limit")
        inventory.append(
            {
                "path": relative,
                "sha256": _sha256(content),
                "bytes": len(content),
            }
        )
    return tuple(inventory)


def _git_changed_paths(
    repository: Path,
    parent: str,
    commit: str,
) -> set[str]:
    output = _bounded_git_output(
        repository,
        (
            "diff-tree",
            "--no-commit-id",
            "--name-only",
            "--no-renames",
            "-r",
            "-z",
            parent,
            commit,
        ),
        max_bytes=_MAX_GIT_TREE_BYTES,
    )
    paths: list[str] = []
    for raw_path in output.split(b"\0"):
        if not raw_path:
            continue
        try:
            path = raw_path.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ValueError("source approval Git change path is invalid") from error
        paths.append(_safe_relative_path(path))
    if len(paths) != len(set(paths)):
        raise ValueError("source approval Git change paths are invalid")
    _reject_casefold_collisions(tuple(paths))
    return set(paths)


def _require_live_source_matches(
    source: Path,
    expected: tuple[dict[str, object], ...],
) -> None:
    if _source_inventory(source) != expected:
        raise ValueError("live release source does not match the recorded Git baseline")


def _write_safe_file(root: Path, relative: str, content: bytes) -> None:
    target = root
    parts = PurePosixPath(_safe_relative_path(relative)).parts
    for component in parts[:-1]:
        target /= component
        if target.is_symlink():
            raise ValueError("candidate source path traverses a symlink")
        target.mkdir(exist_ok=True)
        if not target.is_dir():
            raise ValueError("candidate source parent is not a directory")
    target /= parts[-1]
    if os.path.lexists(target) and (target.is_symlink() or not target.is_file()):
        raise ValueError("candidate source target is not a regular file")
    target.write_bytes(content)


def _lexical_repository_path(repository: Path, relative: str) -> Path:
    cursor = repository
    for component in PurePosixPath(_safe_relative_path(relative)).parts:
        cursor /= component
        if cursor.is_symlink():
            raise ValueError("source-review Git input traverses a symlink")
    if not cursor.resolve(strict=False).is_relative_to(repository):
        raise ValueError("source-review Git input escapes the repository")
    return cursor


def _require_clean_paths(repository: Path, relative_paths: tuple[str, ...]) -> None:
    completed = _run_git_process(
        repository,
        "status",
        "--porcelain=v1",
        "-z",
        "--untracked-files=all",
        "--",
        *relative_paths,
    )
    if completed.returncode != 0:
        raise RuntimeError("could not inspect source-review Git inputs")
    if completed.stdout:
        raise ValueError("source-review Git inputs must be clean")


def _git(
    repository: Path,
    *arguments: str,
    environment: Mapping[str, str] | None = None,
) -> str:
    completed = _run_git_process(
        repository,
        *arguments,
        text=True,
        environment=environment,
    )
    if completed.returncode != 0:
        raise ValueError("source review requires a Git repository")
    return completed.stdout.strip()


def _git_command(repository: Path, *arguments: str) -> tuple[str, ...]:
    return ("git", "-C", str(repository), *arguments)


@overload
def _run_git_process(
    repository: Path,
    *arguments: str,
    input_data: bytes | None = None,
    text: Literal[False] = False,
    environment: Mapping[str, str] | None = None,
    max_output_bytes: int = _MAX_GIT_COMMAND_OUTPUT_BYTES,
) -> subprocess.CompletedProcess[bytes]: ...


@overload
def _run_git_process(
    repository: Path,
    *arguments: str,
    input_data: None = None,
    text: Literal[True],
    environment: Mapping[str, str] | None = None,
    max_output_bytes: int = _MAX_GIT_COMMAND_OUTPUT_BYTES,
) -> subprocess.CompletedProcess[str]: ...


def _run_git_process(
    repository: Path,
    *arguments: str,
    input_data: bytes | None = None,
    text: bool = False,
    environment: Mapping[str, str] | None = None,
    max_output_bytes: int = _MAX_GIT_COMMAND_OUTPUT_BYTES,
) -> subprocess.CompletedProcess[Any]:
    owner = _GitProcessOwner()
    result: subprocess.CompletedProcess[Any] | None = None
    problem: BaseException | None = None
    try:
        try:
            result = _run_git_process_body(
                owner,
                repository,
                *arguments,
                input_data=input_data,
                text=text,
                environment=environment,
                max_output_bytes=max_output_bytes,
            )
        finally:
            owner.cleanup()
    except BaseException as error:
        problem = error
    finally:
        owner.cleanup()
    if problem is not None:
        if owner.cleanup_errors:
            raise BaseExceptionGroup(
                "source-review Git command and cleanup failed",
                (problem, *owner.cleanup_errors),
            ) from problem
        raise problem
    if owner.cleanup_errors:
        if len(owner.cleanup_errors) == 1:
            raise owner.cleanup_errors[0]
        raise BaseExceptionGroup(
            "source-review Git cleanup failed", tuple(owner.cleanup_errors)
        )
    if result is None:
        raise AssertionError("source-review Git command returned without a result")
    return result


def _run_git_process_body(
    owner: _GitProcessOwner,
    repository: Path,
    *arguments: str,
    input_data: bytes | None = None,
    text: bool = False,
    environment: Mapping[str, str] | None = None,
    max_output_bytes: int = _MAX_GIT_COMMAND_OUTPUT_BYTES,
) -> subprocess.CompletedProcess[Any]:
    if not 0 < max_output_bytes <= _MAX_BUNDLE_BYTES + _MAX_GIT_TREE_BYTES:
        raise ValueError("source-review Git output limit is invalid")
    command = _git_command(repository, *arguments)
    process_environment = (
        dict(environment) if environment is not None else _git_environment()
    )
    git_command = command
    if os.name == "nt":
        git_command = (_windows_git_executable(process_environment), *command[1:])
    base_executable = getattr(sys, "_base_executable", sys.executable)
    if not Path(base_executable).is_file():
        raise RuntimeError("source-review Git command could not start")
    launch_command = (
        str(base_executable),
        "-I",
        "-S",
        "-c",
        _GIT_SUPERVISOR,
        *git_command,
    )
    process_input = input_data or b""
    stdout = bytearray()
    stderr = bytearray()
    return_code: int | None = None
    try:
        process = _spawn_git_process(
            owner,
            launch_command,
            process_environment,
        )
    except OSError as error:
        raise RuntimeError("source-review Git command could not start") from error
    if process.stdin is None or process.stdout is None or process.stderr is None:
        raise RuntimeError("source-review Git output could not be captured")
    try:
        if os.write(process.stdin.fileno(), _GIT_GATE) != len(_GIT_GATE):
            raise RuntimeError("source-review Git process gate could not be opened")
    except OSError as error:
        raise RuntimeError("source-review Git process gate could not be opened") from error
    streams = (process.stdout, process.stderr)
    stdin: IO[bytes] | None = process.stdin
    try:
        for stream in streams:
            os.set_blocking(stream.fileno(), False)
        if stdin is not None:
            os.set_blocking(stdin.fileno(), False)
    except OSError as error:
        raise RuntimeError("source-review Git pipes could not be bounded") from error

    buffers = (stdout, stderr)
    open_streams = [True, True]
    input_position = 0
    deadline = time.monotonic() + _GIT_COMMAND_TIMEOUT_SECONDS
    while True:
        progressed = False
        for index, stream in enumerate(streams):
            if not open_streams[index]:
                continue
            try:
                chunk = os.read(stream.fileno(), 65_536)
            except BlockingIOError:
                continue
            except OSError as error:
                raise RuntimeError(
                    "source-review Git output could not be read"
                ) from error
            if not chunk:
                open_streams[index] = False
                continue
            progressed = True
            if len(stdout) + len(stderr) + len(chunk) > max_output_bytes:
                raise ValueError("source-review Git output exceeds its byte limit")
            buffers[index].extend(chunk)

        if stdin is not None:
            if input_position == len(process_input):
                stdin.close()
                stdin = None
            else:
                try:
                    written = os.write(
                        stdin.fileno(),
                        process_input[input_position : input_position + 65_536],
                    )
                except BlockingIOError:
                    pass
                except BrokenPipeError:
                    stdin.close()
                    stdin = None
                except OSError as error:
                    raise RuntimeError(
                        "source-review Git input could not be written"
                    ) from error
                else:
                    input_position += written
                    progressed = True

        return_code = process.poll()
        if return_code is not None and not any(open_streams):
            break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError("source-review Git command timed out")
        if not progressed:
            time.sleep(min(0.001, remaining))
    if return_code is None:
        raise AssertionError("source-review Git command returned without a status")
    raw_stdout = bytes(stdout)
    raw_stderr = bytes(stderr)
    if return_code == 125 and raw_stderr == _GIT_START_ERROR:
        raise RuntimeError("source-review Git command could not start")
    if text:
        return subprocess.CompletedProcess(
            command,
            return_code,
            os.fsdecode(raw_stdout),
            os.fsdecode(raw_stderr),
        )
    return subprocess.CompletedProcess(command, return_code, raw_stdout, raw_stderr)


def _signal_git_process(
    process: subprocess.Popen[bytes],
) -> None:
    if os.name == "posix":
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError as group_error:
            try:
                os.kill(-process.pid, signal.SIGKILL)
            except ProcessLookupError:
                if process.poll() is not None:
                    return
                with suppress(OSError):
                    process.kill()
                raise RuntimeError(
                    "source-review Git process group could not be stopped"
                ) from group_error
            except OSError:
                with suppress(OSError):
                    process.kill()
                raise RuntimeError(
                    "source-review Git process group could not be stopped"
                ) from group_error
    elif process.poll() is None:
        try:
            process.kill()
        except OSError as error:
            raise RuntimeError(
                "source-review Git process could not be stopped"
            ) from error


def _reap_git_process(
    process: subprocess.Popen[bytes],
) -> None:
    if process.poll() is None:
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired as error:
            raise RuntimeError("source-review Git process did not stop") from error


def _stop_git_process(
    process: subprocess.Popen[bytes],
) -> None:
    errors: list[BaseException] = []
    try:
        _signal_git_process(process)
    except BaseException as error:
        errors.append(error)
    try:
        _reap_git_process(process)
    except BaseException as error:
        errors.append(error)
    for stream in (
        getattr(process, "stdin", None),
        getattr(process, "stdout", None),
        getattr(process, "stderr", None),
    ):
        if stream is not None:
            with suppress(OSError):
                stream.close()
    if len(errors) == 1:
        raise errors[0]
    if errors:
        raise BaseExceptionGroup(
            "source-review Git process cleanup failed",
            tuple(errors),
        )


def _windows_git_executable(environment: Mapping[str, str]) -> str:
    path_value = next(
        (value for key, value in environment.items() if key.upper() == "PATH"), ""
    )
    for raw_directory in path_value.split(os.pathsep):
        directory_text = raw_directory.strip().strip('"')
        directory = Path(directory_text)
        if (
            not directory_text
            or not directory.is_absolute()
            or directory_text.startswith(("\\\\", "//"))
            or directory.drive.startswith(("\\\\", "//"))
            or ".." in directory.parts
            or not _windows_local_directory(directory)
        ):
            continue
        candidate = directory / "git.exe"
        try:
            candidate_status = candidate.lstat()
        except OSError:
            continue
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        if (
            not stat.S_ISREG(candidate_status.st_mode)
            or stat.S_ISLNK(candidate_status.st_mode)
            or candidate.suffix.casefold() != ".exe"
            or bool(
                reparse_flag
                and getattr(candidate_status, "st_file_attributes", 0)
                & reparse_flag
            )
        ):
            continue
        return str(candidate)
    raise RuntimeError("source-review Git command could not start")


def _windows_local_directory(directory: Path) -> bool:
    if len(directory.drive) != 2 or directory.drive[1] != ":":
        return False
    ctypes_runtime: Any = importlib.import_module("ctypes")
    wintypes_runtime: Any = importlib.import_module("ctypes.wintypes")
    kernel = ctypes_runtime.WinDLL("kernel32", use_last_error=True)
    kernel.GetDriveTypeW.argtypes = [wintypes_runtime.LPCWSTR]
    kernel.GetDriveTypeW.restype = wintypes_runtime.UINT
    if kernel.GetDriveTypeW(directory.anchor) != 3:
        return False
    cursor = Path(directory.anchor)
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    try:
        for component in directory.parts[1:]:
            cursor /= component
            status = cursor.lstat()
            if stat.S_ISLNK(status.st_mode) or bool(
                reparse_flag
                and getattr(status, "st_file_attributes", 0) & reparse_flag
            ):
                return False
        return stat.S_ISDIR(directory.lstat().st_mode)
    except OSError:
        return False


@contextmanager
def _git_policy(hooks_path: Path) -> Iterator[None]:
    if hooks_path.is_symlink() or not hooks_path.is_dir():
        raise ValueError("source-review Git hooks directory is unsafe")
    token = _GIT_HOOKS_PATH.set(str(hooks_path))
    try:
        yield
    finally:
        _GIT_HOOKS_PATH.reset(token)


def _git_environment() -> dict[str, str]:
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith("GIT_")
    }
    environment.update(
        {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_COUNT": "3",
            "GIT_CONFIG_KEY_0": "core.hooksPath",
            "GIT_CONFIG_VALUE_0": _GIT_HOOKS_PATH.get(),
            "GIT_CONFIG_KEY_1": "core.fsmonitor",
            "GIT_CONFIG_VALUE_1": "false",
            "GIT_CONFIG_KEY_2": "worktree.useRelativePaths",
            "GIT_CONFIG_VALUE_2": "false",
            "GIT_ATTR_NOSYSTEM": "1",
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_NO_REPLACE_OBJECTS": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "HOME": os.devnull,
            "LANG": "C",
            "LC_ALL": "C",
            "XDG_CONFIG_HOME": os.devnull,
        }
    )
    return environment


def _declared_timestamp(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("generation timestamp must be timezone-aware")
    return (
        value.astimezone(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _declared_timestamp_value(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("source review timestamp is invalid")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("source review timestamp is invalid") from error
    rendered = _declared_timestamp(parsed)
    if value != rendered:
        raise ValueError("source review timestamp is not canonical")
    return rendered


def _validated_paths(values: tuple[str, ...], *, label: str) -> tuple[str, ...]:
    normalized = tuple(_safe_relative_path(value) for value in values)
    if not normalized and label in {"owned", "generator"}:
        raise ValueError(f"source family requires {label} paths")
    if len(normalized) != len(set(normalized)):
        raise ValueError(f"source family repeats a {label} path")
    _reject_casefold_collisions(normalized)
    return normalized


def _safe_relative_path(value: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("source family path is invalid")
    if len(value.encode("utf-8")) > 4096:
        raise ValueError("source family path is too long")
    if (
        "\\" in value
        or ":" in value
        or any(character in '<>"|?*' for character in value)
        or any(ord(character) < 32 or ord(character) == 127 for character in value)
    ):
        raise ValueError("source family path is not portable")
    if unicodedata.normalize("NFC", value) != value:
        raise ValueError("source family path is not Unicode-normalized")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise ValueError("source family path is unsafe")
    for part in path.parts:
        if len(part.encode("utf-8")) > 255:
            raise ValueError("source family path component is too long")
        device_name = part.split(".", 1)[0].rstrip(" ").casefold()
        if (
            part.endswith((".", " "))
            or part.casefold() == ".git"
            or device_name in _WINDOWS_RESERVED
        ):
            raise ValueError("source family path is not portable")
    rendered = path.as_posix()
    if rendered != value:
        raise ValueError("source family path is not canonical")
    return rendered


def _reject_casefold_collisions(paths: tuple[str, ...]) -> None:
    folded: dict[str, str] = {}
    for path in paths:
        parts = PurePosixPath(path).parts
        for length in range(1, len(parts) + 1):
            prefix = "/".join(parts[:length])
            key = unicodedata.normalize("NFC", prefix).casefold()
            previous = folded.get(key)
            if previous is not None and previous != prefix:
                raise ValueError(
                    f"source paths collide on case-insensitive systems: "
                    f"{previous}, {prefix}"
                )
            folded[key] = prefix


def _canonical_source_bytes(path: str, content: bytes) -> None:
    if content.startswith(b"\xef\xbb\xbf"):
        raise ValueError(f"candidate source has a UTF-8 BOM: {path}")
    try:
        content.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError(f"candidate source is not UTF-8: {path}") from error
    if b"\r" in content or not content.endswith(b"\n"):
        raise ValueError(f"candidate source must use canonical LF text: {path}")


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()
