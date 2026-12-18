from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest
import yaml

import ontario_civil_procedure._source_review as source_review
from ontario_civil_procedure._artifacts import canonical_bytes, read_canonical_json
from ontario_civil_procedure.palace import search_palace
from ontario_civil_procedure.registry import Registry
from ontario_civil_procedure.release import build_release
from scripts import update_operational_catalogs

FIXTURE = Path(__file__).parents[1] / "examples" / "non_legal_release"
PROJECT_ROOT = Path(__file__).parents[1]

FORMS_HTML = """
<table title="Rules of Civil Procedure Forms">
  <caption>Rules of Civil Procedure Forms</caption>
  <thead><tr>
    <th>Form Number</th><th>Form Title</th><th>Version Date</th>
    <th>Effective Date</th><th>HTML/PDF Form</th><th>MS Word Form</th>
  </tr></thead>
  <tbody>
    <tr class="notyeteffective">
      <td>53</td><td>Acknowledgment of Expert's Duty</td>
      <td>June 1, 2026</td><td>Sept. 1, 2026</td><td>NA</td>
      <td><a href="/forms/53-future.docx">53 future</a></td>
    </tr>
    <tr>
      <td>53</td><td>Acknowledgment of Expert's Duty</td>
      <td>Sept. 1, 2024</td><td>Dec. 1, 2024</td><td>NA</td>
      <td><a href="/forms/53-current.docx">53 current</a></td>
    </tr>
  </tbody>
</table>
"""

LOCATIONS_HTML = """
<div class="card">
  <p class="card-title">Central West</p>
  <a class="locations" href="https://www.ontariocourts.ca/scj/locations/brampton/">
    Brampton
  </a>
</div>
<div class="card">
  <p class="card-title">Central West</p>
  <a class="locations" href="https://www.ontariocourts.ca/scj/locations/small-claims/">
    Example Small Claims
  </a>
</div>
"""

BRAMPTON_HTML = """
<div id="ex1-tabs-1">
  <table>
    <caption>Civil Scheduling Events</caption>
    <thead><tr>
      <th>Court Event</th><th>Contact Email</th><th>Phone Number</th>
      <th>Calendly Link</th>
    </tr></thead>
    <tbody>
      <tr>
        <td>Regular Motions</td><td>civil.brampton@example.invalid</td>
        <td>555-0100</td><td>N/A</td>
      </tr>
      <tr>
        <td>Pre-trials</td><td>pretrial.brampton@example.invalid</td>
        <td>N/A</td><td>https://calendly.com/example-pretrial</td>
      </tr>
    </tbody>
  </table>
</div>
"""

CALENDLY_HTML = """
<span id="Collapse1" href="#CollapseSection1">
  <div class="collapse-text-wrapper">Central West Region</div>
</span>
<div id="CollapseSection1">
  <p><strong>Brampton:</strong></p>
  <ul>
    <li><a href="https://calendly.com/example-civil">Civil – Regular Motions</a></li>
    <li><a href="https://calendly.com/example-family">Family – Case Conference</a></li>
  </ul>
  <p><strong>Toronto:</strong></p>
  <ul>
    <li><a href="https://calendly.com/example-estates">
      Estates – 9:30 AM Scheduling Appointment
    </a></li>
  </ul>
</div>
"""

FILING_GUIDANCE_HTML = """
<article>
  <div class="body-field">
    <div class="callout">Toronto filings use the Ontario Courts Public Portal.</div>
    <h2>Documents you can file online (Toronto region)</h2>
    <p>Applicable fees are paid in the portal or a fee-waiver option is selected.</p>
    <h3>After you submit</h3>
    <p>A submission is Received but is not yet filed or issued. Court staff may
    approve it or reject it with a correction reason.</p>
  </div>
</article>
<footer>Updated: March 31, 2026</footer>
"""

FEE_WAIVER_HTML = """
<article>
  <div class="body-field">
    <p>A fee-waiver certificate applies to most later fees in one proceeding.</p>
    <h2>How to apply</h2>
    <p>A separate request is required for each proceeding.</p>
    <h3>Submit online</h3>
    <p>Select the appropriate fee-waiver option for a fee-bearing document.</p>
  </div>
</article>
<footer>Updated: April 09, 2026</footer>
"""

FEES_HTML = """
<p class="section"><strong>1.</strong> (1) The following fees are payable,
except in respect of proceedings to which section 1.2 applies:</p>
<p class="paragraph-e">1. On the issue of the following:</p>
<p class="subpara-e">i. A statement of claim, notice of action or notice of
application, $243.</p>
<p class="paragraph-e">3. On the filing of the following:</p>
<p class="subpara-e">iv. A notice of motion served on another party, $339.</p>
<p class="subpara-e">xii. A notice of appeal from a final order, $243.</p>
<p class="subsection-e">(2) No fee is payable for the stated proceeding.</p>
<p class="section"><strong>1.1</strong> (1) No fee is payable for the stated
Rule 7.08 application.</p>
<p class="subsection-e">(2) Revoked.</p>
<p class="section"><strong>1.2</strong> (1) The following fees are payable in
Family Law Rules proceedings:</p>
<p class="paragraph-e">1. On filing an application, $214.</p>
<p class="section"><strong>2.</strong> (1) The following fees are payable in
estate matters:</p>
<p class="paragraph-e">1. For a certificate of succeeding estate trustee, $138.</p>
<p class="subsection-e">(2) The section 1 fees are payable in addition.</p>
<p class="section"><strong>3.</strong> (1) The following fees are payable in an
action under the Construction Act:</p>
<p class="paragraph-e">1. If the claim does not exceed $6,000, on issuing a
statement of claim, $105.</p>
<p class="paragraph-e">2. If the claim exceeds $6,000,</p>
<p class="subpara-e">i. on the issue of a statement of claim, $243,</p>
<p class="subpara-e">ii. on the filing of a statement of defence, $172.</p>
<p class="subsection-e">(2) These fees are payable in addition to other fees.</p>
<p class="section"><strong>4.</strong> (1) The following fees are payable for a
Repair and Storage Liens Act application:</p>
<p class="paragraph-e">1. On filing an application, $243.</p>
<p class="subsection-e">(2) These fees are payable in addition to other fees.</p>
<p class="section"><strong>5.</strong> (1) The following fees are payable to an
official examiner:</p>
<p class="paragraph-e">1. For an appointment, $10.</p>
<p class="subsection-e">(2) A travelling allowance is also payable.</p>
<p class="subsection-e">(3) An expedited transcript costs $1 extra per page.</p>
<p class="section"><strong>6.</strong> (1) Beginning January 1, 2027, fees are
adjusted as follows:</p>
<p class="paragraph-e">1. Fees increase by the Ontario CPI change.</p>
<p class="paragraph-e">2. Fees do not increase if the change is negative.</p>
<p class="paragraph-e">3. An adjusted fee is rounded to the nearest dollar.</p>
<p class="subsection-e">(2) Ontario CPI means the published all-items index.</p>
<p class="subsection-e">(3) A fee is not adjusted if the Minister,</p>
<p class="clause-e">(a) determines that it exceeds full cost recovery; and</p>
<p class="clause-e">(b) publishes notice on an Ontario government website.</p>
<p class="section"><strong>7.</strong> An electronic filing fee is not payable
again when a paper copy is later filed.</p>
"""

CURRENCY_TEXT = "August 13, 2026\n"


def _fees_envelope(fees_html: str) -> str:
    return json.dumps(
        {
            "alias": "regulation/920293",
            "comments": {
                "comment": (
                    '<p class="comment-e">Last amendment: '
                    "<span><a><span>395/25</span></a></span>.</p>"
                ),
                "consolidationPeriod": "December 19, 2025",
            },
            "content": fees_html,
            "dateFrom": "2025-12-19T05:00:00.000Z",
            "docSource": "elaws/920293_e.html",
            "state": "current",
            "title": "SUPERIOR COURT OF JUSTICE AND COURT OF APPEAL -  FEES",
            "volume": "O. Reg. 293/92",
        },
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )


def _case_center_html(title: str, section: str, text: str) -> str:
    return f"""
    <h1>Ontario Superior Court of Justice</h1>
    <h1>{title}</h1>
    <div class="section-content"><div class="lc-block">
      <p>{title} official overview.</p>
    </div></div>
    <span id="Collapse1" href="#CollapseSection1">
      <div class="collapse-text-wrapper">{section}</div>
    </span>
    <div id="CollapseSection1"><div class="accordion-body"><p>{text}</p></div></div>
    """


def _git(repository: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ("git", "-C", str(repository), *arguments),
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def _source_pages(
    *,
    forms_html: str = FORMS_HTML,
    fees_html: str = FEES_HTML,
    fees_envelope: str | None = None,
    currency_text: str = CURRENCY_TEXT,
    locations_html: str = LOCATIONS_HTML,
    brampton_html: str = BRAMPTON_HTML,
) -> dict[str, str]:
    pages = {
        update_operational_catalogs.FORMS_URL: forms_html,
        update_operational_catalogs.LOCATIONS_URL: locations_html,
        update_operational_catalogs.CALENDLY_URL: CALENDLY_HTML,
        "https://www.ontariocourts.ca/scj/locations/brampton/": brampton_html,
        "https://www.ontariocourts.ca/scj/locations/small-claims/": "<main />",
        update_operational_catalogs.FILING_URL: FILING_GUIDANCE_HTML,
        update_operational_catalogs.FEE_WAIVER_URL: FEE_WAIVER_HTML,
        update_operational_catalogs.ELAWS_FEES_URL: (
            _fees_envelope(fees_html) if fees_envelope is None else fees_envelope
        ),
        update_operational_catalogs.ELAWS_CURRENCY_URL: currency_text,
    }
    case_center_sections = (
        ("Case Center", "Support", "Call 1-800-980-4962 for Case Center help."),
        (
            "Requirements for Uploading",
            "File documents first",
            "A document must be accepted for filing before it is uploaded.",
        ),
        (
            "Accessing Your Case",
            "Missing invitation",
            "A moving party contacts the court office if an invitation is missing.",
        ),
        (
            "How to Organize & Upload Documents",
            "Proposed orders",
            "Upload a proposed order as a separate Word document.",
        ),
        (
            "How to Use Case Center Effectively During Your Appearance",
            "In-person hearing",
            "Use Case Center page numbers for an in-person hearing.",
        ),
    )
    pages.update(
        {
            url: _case_center_html(title, section, text)
            for url, (title, section, text) in zip(
                update_operational_catalogs.CASE_CENTER_URLS,
                case_center_sections,
                strict=True,
            )
        }
    )
    return pages


def _install_source_fetch(
    monkeypatch: pytest.MonkeyPatch,
    pages: dict[str, str],
    *,
    fees_content_type: str = "application/json",
    currency_content_type: str = "application/json",
    fees_redirect_url: str | None = None,
) -> None:
    def fetch(
        url: str,
        *,
        policy: object,
        budget: object,
    ) -> update_operational_catalogs.SourceSnapshot:
        del policy, budget
        text = pages[url]
        raw = text.encode("utf-8")
        sha256 = hashlib.sha256(raw).hexdigest()
        content_type = "text/html"
        if url == update_operational_catalogs.ELAWS_FEES_URL:
            content_type = fees_content_type
        elif url == update_operational_catalogs.ELAWS_CURRENCY_URL:
            content_type = currency_content_type
        redirects = (
            (fees_redirect_url,)
            if url == update_operational_catalogs.ELAWS_FEES_URL
            and fees_redirect_url is not None
            else ()
        )
        return update_operational_catalogs.SourceSnapshot(
            requested_url=url,
            redirect_urls=redirects,
            final_url=redirects[-1] if redirects else url,
            raw_sha256=sha256,
            raw_byte_length=len(raw),
            content_type=content_type,
            text_sha256=sha256,
            text=text,
        )

    monkeypatch.setattr(update_operational_catalogs, "fetch_https_source", fetch)


def _expected_counts(
    *,
    locations: int = 2,
) -> update_operational_catalogs._ExpectedCounts:
    return update_operational_catalogs._ExpectedCounts(
        forms=2,
        locations=locations,
        scheduling_pages=1,
        scheduling_rows=2,
        calendly_rows=2,
        filing_sections=3,
        fee_waiver_sections=3,
        case_center_sections=10,
        fee_provisions=20,
    )


def _copy_runtime(repository: Path) -> None:
    paths = _git(
        PROJECT_ROOT,
        "ls-files",
        "src/ontario_civil_procedure",
        "pyproject.toml",
        "uv.lock",
    ).splitlines()
    paths.extend((".gitattributes", "scripts/update_operational_catalogs.py"))
    for relative in paths:
        source = PROJECT_ROOT / relative
        target = repository / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def _legacy_record(
    generated: update_operational_catalogs._GeneratedCatalogs,
) -> bytes:
    accepted = [
        {
            "path": relative,
            "sha256": hashlib.sha256(content).hexdigest(),
            "bytes": len(content),
        }
        for relative, content in sorted(generated.files)
    ]
    return canonical_bytes(
        {
            "schema_version": "source-review-legacy-v1",
            "record_kind": "legacy_baseline",
            "family_id": "operational-catalogues",
            "recorded_at": "2026-08-18T15:30:00Z",
            "accepted_files": accepted,
            "evidence_gaps": [
                "fictional updater fixture has no historical fetch evidence"
            ],
        }
    )


def _operational_repository(
    monkeypatch: pytest.MonkeyPatch,
    root: Path,
) -> tuple[Path, Path]:
    repository = root / "repository"
    source = repository / "data" / "release"
    source.parent.mkdir(parents=True)
    shutil.copytree(FIXTURE, source)
    _install_source_fetch(monkeypatch, _source_pages())
    generated = update_operational_catalogs._generate_catalogs(
        reviewed_on=date(2026, 8, 18),
        verification_status="verified",
        expected=_expected_counts(),
    )
    for relative, content in generated.files:
        target = source / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    review_record = source / "manifests" / "source-review-operational-v1.json"
    review_record.write_bytes(_legacy_record(generated))
    _copy_runtime(repository)
    _git(repository.parent, "init", "-b", "main", str(repository))
    _git(repository, "config", "user.email", "fixture@example.invalid")
    _git(repository, "config", "user.name", "Fixture Reviewer")
    _git(repository, "add", ".")
    _git(repository, "commit", "-m", "operational fixture baseline")
    return repository, source


def _run_updater(
    monkeypatch: pytest.MonkeyPatch,
    source: Path,
    *,
    repository_root: Path | None = None,
    proposal_output: Path | None = None,
    forms_html: str = FORMS_HTML,
    fees_html: str = FEES_HTML,
    fees_envelope: str | None = None,
    currency_text: str = CURRENCY_TEXT,
    fees_content_type: str = "application/json",
    currency_content_type: str = "application/json",
    fees_redirect_url: str | None = None,
    locations_html: str = LOCATIONS_HTML,
    brampton_html: str = BRAMPTON_HTML,
    expected_location_count: int = 2,
    check: bool = False,
    metadata: bool = True,
    verified_on: str = "2026-08-18",
    direct_outputs: bool = False,
    fetch_failure: bool = False,
) -> int:
    _install_source_fetch(
        monkeypatch,
        _source_pages(
            forms_html=forms_html,
            fees_html=fees_html,
            fees_envelope=fees_envelope,
            currency_text=currency_text,
            locations_html=locations_html,
            brampton_html=brampton_html,
        ),
        fees_content_type=fees_content_type,
        currency_content_type=currency_content_type,
        fees_redirect_url=fees_redirect_url,
    )
    if fetch_failure:

        def fail_fetch(
            url: str,
            *,
            policy: object,
            budget: object,
        ) -> update_operational_catalogs.SourceSnapshot:
            del url, policy, budget
            raise RuntimeError("fixture fetch failed")

        monkeypatch.setattr(
            update_operational_catalogs,
            "fetch_https_source",
            fail_fetch,
        )
    arguments = [
        "--source-root",
        str(source),
        "--expected-form-count",
        "2",
        "--expected-location-count",
        str(expected_location_count),
        "--expected-scheduling-page-count",
        "1",
        "--expected-scheduling-row-count",
        "2",
        "--expected-calendly-count",
        "2",
        "--expected-filing-section-count",
        "3",
        "--expected-fee-waiver-section-count",
        "3",
        "--expected-case-center-section-count",
        "10",
        "--expected-fee-provision-count",
        "20",
    ]
    if direct_outputs:
        arguments.extend(
            (
                "--authority-output",
                str(source / "authorities"),
                "--manifest-output",
                str(source / "manifests" / "operational-sources-v1.json"),
            )
        )
    if metadata:
        arguments.extend(
            (
                "--verified-on",
                verified_on,
                "--verification-status",
                "verified",
            )
        )
    if check:
        arguments.append("--check")
    else:
        arguments.extend(
            (
                "--repository-root",
                str(repository_root or source.parent),
                "--proposal-output",
                str(proposal_output or source.parent / "proposal"),
                "--generated-at",
                "2026-08-18T15:30:00+00:00",
            )
        )
    return update_operational_catalogs.main(arguments)


def test_operational_catalogs_compile_into_direct_source_search(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _operational_repository(monkeypatch, tmp_path)
    proposal = tmp_path / "proposal"

    assert (
        _run_updater(
            monkeypatch,
            source,
            repository_root=repository,
            proposal_output=proposal,
        )
        == 0
    )
    assert _run_updater(monkeypatch, source, check=True, metadata=False) == 0
    assert _git(repository, "status", "--short") == ""
    manifest = json.loads(
        (
            proposal / "candidate" / "manifests" / "operational-sources-v1.json"
        ).read_text()
    )
    assert manifest["record_counts"]["filing_guidance"] == 3
    assert manifest["record_counts"]["fee_waiver_guidance"] == 3
    assert manifest["locator_record_counts"] == {
        "fee_waiver_guidance": 1,
        "filing_guidance": 2,
    }
    manifest_urls = {source["url"] for source in manifest["sources"]}
    assert update_operational_catalogs.FEES_URL in manifest_urls
    assert update_operational_catalogs.ELAWS_FEES_URL not in manifest_urls
    proposal_value = read_canonical_json(proposal / "proposal.json")
    snapshots = {
        snapshot["requested_url"]: snapshot
        for snapshot in proposal_value["source_snapshots"]
    }
    assert (
        snapshots[update_operational_catalogs.ELAWS_FEES_URL]["content_type"]
        == "application/json"
    )
    assert (
        snapshots[update_operational_catalogs.ELAWS_CURRENCY_URL]["content_type"]
        == "application/json"
    )
    candidate_source = tmp_path / "candidate-source"
    shutil.copytree(source, candidate_source)
    candidate_family = proposal / "candidate"
    for candidate in candidate_family.rglob("*"):
        if not candidate.is_file():
            continue
        relative = candidate.relative_to(candidate_family)
        target = candidate_source / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(candidate.read_bytes())
    artifacts = build_release(candidate_source, tmp_path / "release")

    with Registry.open(artifacts.directory) as registry:
        form_result = search_palace(
            registry,
            "current official Form 53 acknowledgment expert duty",
            limit=5,
        )
        scheduling_result = search_palace(
            registry,
            "Brampton regular motions civil scheduling contact email",
            limit=5,
        )
        calendly_result = search_palace(
            registry,
            "Toronto estates 9:30 scheduling appointment Calendly",
            limit=5,
        )
        filing_result = search_palace(
            registry,
            "Toronto filing submission Received not yet filed or issued correction",
            limit=5,
        )
        waiver_result = search_palace(
            registry,
            "fee waiver option fee-bearing document",
            limit=5,
        )
        case_center_result = search_palace(
            registry,
            "accepted for filing before uploaded Case Center",
            limit=5,
        )
        fee_result = search_palace(
            registry,
            "ordinary civil notice of motion filing fee $339",
            limit=5,
        )

    current_form = next(
        hit
        for hit in form_result.source_hits
        if hit.provision.effective_on.isoformat() == "2024-12-01"
    )
    assert "Current listed version" in (current_form.provision.text or "")
    assert "53-current.docx" in (current_form.provision.text or "")
    scheduling = next(
        hit
        for hit in scheduling_result.source_hits
        if "civil.brampton@example.invalid" in (hit.provision.text or "")
    )
    assert "Phone Number: 555-0100" in (scheduling.provision.text or "")
    calendly = next(
        hit
        for hit in calendly_result.source_hits
        if "example-estates" in (hit.provision.text or "")
    )
    assert calendly.authority.authority_id == (
        "authority.ontario-scj-civil-estates-calendly-directory"
    )
    assert any(
        "not yet filed or issued" in (hit.provision.text or "")
        for hit in filing_result.source_hits
    )
    assert any(
        "fee-waiver option" in (hit.provision.text or "")
        for hit in waiver_result.source_hits
    )
    assert any(
        "accepted for filing before" in (hit.provision.text or "")
        for hit in case_center_result.source_hits
    )
    assert any("$339" in (hit.provision.text or "") for hit in fee_result.source_hits)


def test_form_search_text_does_not_change_with_the_review_date(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _operational_repository(monkeypatch, tmp_path)
    before_proposal = tmp_path / "before-proposal"
    after_proposal = tmp_path / "after-proposal"
    assert _run_updater(
        monkeypatch,
        source,
        repository_root=repository,
        proposal_output=before_proposal,
        verified_on="2026-08-18",
    ) == 0
    assert _run_updater(
        monkeypatch,
        source,
        repository_root=repository,
        proposal_output=after_proposal,
        verified_on="2026-08-19",
    ) == 0
    relative = "candidate/authorities/rules-of-civil-procedure-forms-catalog.yaml"
    before = yaml.safe_load((before_proposal / relative).read_text())
    after = yaml.safe_load((after_proposal / relative).read_text())
    before_provisions = before["provisions"]
    after_provisions = after["provisions"]
    assert isinstance(before_provisions, list)
    assert isinstance(after_provisions, list)
    assert [item["text_sha256"] for item in before_provisions] == [
        item["text_sha256"] for item in after_provisions
    ]
    assert all("2026-08-18" not in item["text"] for item in before_provisions)


def test_fee_catalog_digest_separates_legal_content_from_currency() -> None:
    before = update_operational_catalogs.parse_fee_catalog(
        FEES_HTML,
        consolidation_from=date(2025, 12, 19),
        currency_date=date(2026, 8, 13),
        last_amendment="O. Reg. 395/25",
    )
    after = update_operational_catalogs.parse_fee_catalog(
        FEES_HTML,
        consolidation_from=date(2025, 12, 19),
        currency_date=date(2026, 8, 24),
        last_amendment="O. Reg. 395/25",
    )
    changed = update_operational_catalogs.parse_fee_catalog(
        FEES_HTML.replace("$243", "$244", 1),
        consolidation_from=date(2025, 12, 19),
        currency_date=date(2026, 8, 24),
        last_amendment="O. Reg. 395/25",
    )

    assert before.content_digest == after.content_digest
    assert before.digest != after.digest
    assert changed.content_digest != after.content_digest


def test_operational_catalog_updater_refuses_changed_source_shape(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    shutil.copytree(FIXTURE, source)
    proposal = tmp_path / "proposal"

    with pytest.raises(ValueError, match="unexpected forms table headers"):
        _run_updater(
            monkeypatch,
            source,
            proposal_output=proposal,
            forms_html=FORMS_HTML.replace("Form Title", "Document Name", 1),
        )
    assert not proposal.exists()

    with pytest.raises(ValueError, match="unexpected fee regulation section"):
        _run_updater(
            monkeypatch,
            source,
            proposal_output=proposal,
            fees_html=(
                FEES_HTML
                + '<p class="section"><strong>8.</strong> New fixture fee.</p>'
            ),
        )
    assert not proposal.exists()

    with pytest.raises(ValueError, match="invalid fee section"):
        _run_updater(
            monkeypatch,
            source,
            proposal_output=proposal,
            fees_html=(
                FEES_HTML
                + '<p class="section"><strong>New unnumbered fee.</strong></p>'
            ),
        )
    assert not proposal.exists()

    disallowed_location = LOCATIONS_HTML.replace(
        "https://www.ontariocourts.ca/scj/locations/brampton/",
        "https://example.invalid/scj/locations/brampton/",
    )
    with pytest.raises(ValueError, match="source URL is not allowed"):
        _run_updater(
            monkeypatch,
            source,
            proposal_output=proposal,
            locations_html=disallowed_location,
        )
    assert not proposal.exists()


def test_operational_catalog_updater_refuses_wrong_fee_source_identity(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    shutil.copytree(FIXTURE, source)
    proposal = tmp_path / "proposal"
    envelope = json.loads(_fees_envelope(FEES_HTML))
    assert isinstance(envelope, dict)
    envelope["alias"] = "statute/920293"

    with pytest.raises(ValueError, match="alias"):
        _run_updater(
            monkeypatch,
            source,
            proposal_output=proposal,
            fees_envelope=json.dumps(envelope),
        )
    assert not proposal.exists()

    with pytest.raises(ValueError, match="content type"):
        _run_updater(
            monkeypatch,
            source,
            proposal_output=proposal,
            fees_content_type="text/html",
        )
    assert not proposal.exists()

    repository, tracked_source = _operational_repository(
        monkeypatch,
        tmp_path / "redirect-fixture",
    )
    redirect_proposal = tmp_path / "redirect-proposal"
    with pytest.raises(ValueError, match="leaves the official hosts"):
        _run_updater(
            monkeypatch,
            tracked_source,
            repository_root=repository,
            proposal_output=redirect_proposal,
            fees_redirect_url=(
                "https://www.ontariocourts.ca/impossible-elaws-redirect"
            ),
        )
    assert not redirect_proposal.exists()


def test_operational_catalog_updater_bounds_discovered_location_urls(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    shutil.copytree(FIXTURE, source)
    proposal = tmp_path / "proposal"
    too_many_locations = "\n".join(
        f"""
        <div class="card">
          <p class="card-title">Region {index}</p>
          <a class="locations"
             href="https://www.ontariocourts.ca/scj/locations/place-{index}/">
            Place {index}
          </a>
        </div>
        """
        for index in range(update_operational_catalogs.MAX_LOCATION_SOURCE_COUNT + 1)
    )

    with pytest.raises(RuntimeError, match="source URL limit"):
        _run_updater(
            monkeypatch,
            source,
            proposal_output=proposal,
            locations_html=too_many_locations,
            expected_location_count=(
                update_operational_catalogs.MAX_LOCATION_SOURCE_COUNT + 1
            ),
        )
    assert not proposal.exists()


def test_operational_catalog_updater_leaves_no_proposal_after_fetch_or_count_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    shutil.copytree(FIXTURE, source)
    proposal = tmp_path / "proposal"

    with pytest.raises(RuntimeError, match="fixture fetch failed"):
        _run_updater(
            monkeypatch,
            source,
            proposal_output=proposal,
            fetch_failure=True,
        )
    assert not proposal.exists()

    with pytest.raises(RuntimeError, match="expected 3 locations; found 2"):
        _run_updater(
            monkeypatch,
            source,
            proposal_output=proposal,
            expected_location_count=3,
        )
    assert not proposal.exists()


def test_operational_catalog_updater_stages_same_count_changes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _operational_repository(monkeypatch, tmp_path)
    proposal = tmp_path / "proposal"
    changed_schedule = BRAMPTON_HTML.replace(
        "civil.brampton@example.invalid",
        "civil.changed@example.invalid",
    )

    assert (
        _run_updater(
            monkeypatch,
            source,
            repository_root=repository,
            proposal_output=proposal,
            brampton_html=changed_schedule,
        )
        == 0
    )

    diff = read_canonical_json(proposal / "diff.json")
    assert diff["summary"]["substantive"] > 0
    assert "civil.changed@example.invalid" in json.dumps(diff["substantive"])


def test_operational_catalog_updater_has_no_direct_write_mode(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    shutil.copytree(FIXTURE, source)
    before = {
        path.relative_to(source).as_posix(): path.read_bytes()
        for path in source.rglob("*")
        if path.is_file()
    }

    with pytest.raises(SystemExit):
        _run_updater(
            monkeypatch,
            source,
            direct_outputs=True,
        )

    after = {
        path.relative_to(source).as_posix(): path.read_bytes()
        for path in source.rglob("*")
        if path.is_file()
    }
    assert after == before
    assert not (tmp_path / "proposal").exists()


def test_operational_catalog_check_requires_canonical_lf_bytes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _repository, source = _operational_repository(monkeypatch, tmp_path)
    manifest = source / "manifests" / "operational-sources-v1.json"
    manifest.write_bytes(manifest.read_bytes().replace(b"\n", b"\r\n"))

    assert _run_updater(monkeypatch, source, check=True) == 1


def test_operational_catalog_updater_leaves_no_proposal_after_compile_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _operational_repository(monkeypatch, tmp_path)
    proposal = tmp_path / "proposal"

    def fail_build(source_path: Path, output_path: Path) -> object:
        del source_path, output_path
        raise RuntimeError("fixture compilation failed")

    monkeypatch.setattr(source_review, "build_release", fail_build)
    with pytest.raises(RuntimeError, match="fixture compilation failed"):
        _run_updater(
            monkeypatch,
            source,
            repository_root=repository,
            proposal_output=proposal,
        )

    assert not proposal.exists()
    assert _git(repository, "status", "--short") == ""


def test_operational_catalog_updater_leaves_no_proposal_after_publication_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository, source = _operational_repository(monkeypatch, tmp_path)
    proposal = tmp_path / "proposal"

    def fail_publication(source_path: Path, output_path: Path) -> None:
        del source_path, output_path
        raise RuntimeError("fixture publication failed")

    monkeypatch.setattr(source_review, "publish_directory", fail_publication)
    with pytest.raises(RuntimeError, match="fixture publication failed"):
        _run_updater(
            monkeypatch,
            source,
            repository_root=repository,
            proposal_output=proposal,
        )

    assert not proposal.exists()
    assert _git(repository, "status", "--short") == ""
