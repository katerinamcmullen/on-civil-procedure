"""Build official insolvency forms and Ontario court guidance records."""

from __future__ import annotations

import argparse
import logging
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterable

import yaml
from pydantic import HttpUrl

from ontario_civil_procedure._artifacts import canonical_bytes, text_sha256
from ontario_civil_procedure._authority_yaml import authority_yaml
from ontario_civil_procedure._court_forms import (
    CourtFormDownload,
    ExtractedCourtForm,
    chunk_court_form_items,
    extract_court_form,
)
from ontario_civil_procedure._insolvency_forms import (
    CommercialDocument,
    OsbFormRow,
    parse_bankruptcy_request_documents,
    parse_commercial_documents,
    parse_osb_form_catalog,
    parse_osb_standalone_form,
)
from ontario_civil_procedure._official_html import (
    chunk_section,
    official_page_digest,
    parse_html,
    parse_page_sections,
    slug,
)
from ontario_civil_procedure._official_html import (
    text as html_text,
)
from ontario_civil_procedure._source_fetch import (
    BinarySourceSnapshot,
    SourceFetchBudget,
    SourceFetchPolicy,
    SourceSnapshot,
    fetch_https_bytes,
    fetch_https_source,
)
from ontario_civil_procedure.model import (
    Authority,
    AuthorityAnchor,
    AuthorityKind,
    Form,
    Provision,
    VerificationStatus,
)

ROOT = Path(__file__).parents[1]
DEFAULT_SOURCE_ROOT = ROOT / "data" / "canada" / "packages" / "insolvency-procedure-v1"
FORMS_PATH = "forms/generated-insolvency-forms.yaml"
MANIFEST_PATH = "manifests/insolvency-form-sources-v1.json"

OSB_FORMS_URL = "https://ised-isde.canada.ca/site/office-superintendent-bankruptcy/en/forms"
EIS_URL = (
    "https://ised-isde.canada.ca/site/office-superintendent-bankruptcy/en/"
    "licensed-insolvency-trustees/estate-information-summary"
)
RA1_URL = (
    "https://ised-isde.canada.ca/site/office-superintendent-bankruptcy/en/"
    "licensed-insolvency-trustees/forms/remittance-advice-form-ra1"
)
RA2_URL = (
    "https://ised-isde.canada.ca/site/office-superintendent-bankruptcy/en/"
    "remittance-advice-form-ra2"
)
COMMERCIAL_FORMS_URL = (
    "https://www.ontariocourts.ca/scj/commercial-list-forms-and-model-orders/"
)
TORONTO_PD_URL = (
    "https://www.ontariocourts.ca/scj/practice_directions/"
    "consolidated-practice-direction-toronto-region/"
)
PAGE_URLS = (
    OSB_FORMS_URL,
    EIS_URL,
    RA1_URL,
    RA2_URL,
    COMMERCIAL_FORMS_URL,
    TORONTO_PD_URL,
)
ISSUE_ID = "issue.canada-insolvency-procedure"
TRANSITION_DATE = date(2024, 9, 16)
E_SERVICE_GUIDE_EFFECTIVE_ON = date(2014, 7, 1)
EXPECTED_OSB_ROWS = 100
EXPECTED_BANKRUPTCY_SECTIONS = 8

OSB_AUTHORITY_ID = "authority.osb-insolvency-form-content"
OSB_PROVISION_PREFIX = "provision.osb-insolvency-form"
COMMERCIAL_AUTHORITY_ID = "authority.ontario-commercial-bankruptcy-form-content"
COMMERCIAL_PROVISION_PREFIX = "provision.ontario-commercial-bankruptcy-form"
GUIDE_AUTHORITY_ID = "authority.commercial-list-e-service-guide"
GUIDE_PROVISION_PREFIX = "provision.commercial-list-e-service-guide"
BANKRUPTCY_PD_AUTHORITY_ID = "authority.toronto-bankruptcy-practice-direction"
BANKRUPTCY_PD_PROVISION_PREFIX = "provision.toronto-bankruptcy-pd"

_PAGE_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset(
        {"ised-isde.canada.ca", "www.ontariocourts.ca"}
    ),
    accepted_content_types=frozenset({"text/html"}),
    max_response_bytes=8 * 1024 * 1024,
    max_redirects=3,
    max_attempts=2,
)
_DOCUMENT_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset(
        {"ised-isde.canada.ca", "www.ontariocourts.ca"}
    ),
    accepted_content_types=frozenset(
        {
            "application/msword",
            "application/octet-stream",
            "application/pdf",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        }
    ),
    max_response_bytes=20 * 1024 * 1024,
    max_redirects=3,
    max_attempts=2,
)

_OVERRIDE_ROOT = ROOT / "data" / "canada" / "insolvency-form-text-overrides"
_OVERRIDE_MANIFEST = _OVERRIDE_ROOT / "manifest.yaml"


def _load_reviewed_text_overrides() -> dict[str, tuple[str, str]]:
    data = yaml.safe_load(_OVERRIDE_MANIFEST.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") != "1":
        raise ValueError("invalid reviewed-text override manifest")
    rows = data.get("overrides")
    if not isinstance(rows, list):
        raise ValueError("reviewed-text override manifest has no records")
    overrides: dict[str, tuple[str, str]] = {}
    expected_keys = {"requested_url", "source_sha256", "text_file", "reason"}
    for row in rows:
        if not isinstance(row, dict) or set(row) != expected_keys:
            raise ValueError("invalid reviewed-text override record")
        url = row["requested_url"]
        digest = row["source_sha256"]
        filename = row["text_file"]
        reason = row["reason"]
        if not all(isinstance(value, str) for value in (url, digest, filename, reason)):
            raise ValueError("reviewed-text override values must be strings")
        if re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            raise ValueError(f"invalid reviewed-text source digest: {url}")
        if Path(filename).name != filename or not filename.endswith(".txt"):
            raise ValueError(f"invalid reviewed-text filename: {filename}")
        if url in overrides:
            raise ValueError(f"duplicate reviewed-text source: {url}")
        overrides[url] = (digest, filename)
    listed = {filename for _, filename in overrides.values()}
    available = {path.name for path in _OVERRIDE_ROOT.glob("*.txt")}
    if listed != available:
        raise ValueError("reviewed-text manifest and text files differ")
    return overrides


_REVIEWED_TEXT_OVERRIDES = _load_reviewed_text_overrides()


@dataclass(frozen=True, slots=True)
class _Document:
    key: str
    form_number: str
    title: str
    scope: str
    category: str
    landing_url: str
    download: CourtFormDownload
    is_form: bool = True


@dataclass(frozen=True, slots=True)
class _FetchedDocument:
    document: _Document
    snapshot: BinarySourceSnapshot
    extraction: ExtractedCourtForm


def _fetch_pages() -> dict[str, SourceSnapshot]:
    budget = SourceFetchBudget(
        max_requests=len(PAGE_URLS)
        * _PAGE_POLICY.max_attempts
        * (_PAGE_POLICY.max_redirects + 1),
        max_bytes=64 * 1024 * 1024,
        timeout_seconds=300,
    )
    snapshots = tuple(
        fetch_https_source(url, policy=_PAGE_POLICY, budget=budget)
        for url in PAGE_URLS
    )
    return {snapshot.requested_url: snapshot for snapshot in snapshots}


def _documents(pages: dict[str, SourceSnapshot]) -> tuple[_Document, ...]:
    rows = parse_osb_form_catalog(
        pages[OSB_FORMS_URL].text,
        source_url=OSB_FORMS_URL,
    )
    if len(rows) != EXPECTED_OSB_ROWS:
        raise ValueError(f"OSB current form count changed: {len(rows)}")
    standalone = (
        parse_osb_standalone_form(
            pages[EIS_URL].text,
            source_url=EIS_URL,
            expected_title="Estate Information Summary",
            number="EIS",
            title="Estate Information Summary",
            estate_scope="Estates filed on or after September 16, 2024",
            expected_downloads=1,
        ),
        parse_osb_standalone_form(
            pages[RA1_URL].text,
            source_url=RA1_URL,
            expected_title="Remittance Advice Form—RA1",
            number="RA1",
            title="Remittance Advice Form-RA1",
            estate_scope="Current remittances other than unclaimed dividends",
            expected_downloads=2,
        ),
        parse_osb_standalone_form(
            pages[RA2_URL].text,
            source_url=RA2_URL,
            expected_title="Remittance Advice Form—RA2",
            number="RA2",
            title="Remittance Advice Form-RA2",
            estate_scope="Current unclaimed-dividend remittances",
            expected_downloads=1,
        ),
    )
    osb = tuple(_osb_document(row, rows) for row in (*rows, *standalone))

    commercial_rows = parse_commercial_documents(
        pages[COMMERCIAL_FORMS_URL].text,
        source_url=COMMERCIAL_FORMS_URL,
    )
    bankruptcy_rows = parse_bankruptcy_request_documents(
        pages[TORONTO_PD_URL].text,
        source_url=TORONTO_PD_URL,
    )
    commercial = tuple(
        _commercial_document(row, landing_url=COMMERCIAL_FORMS_URL)
        for row in commercial_rows
    ) + tuple(
        _commercial_document(row, landing_url=TORONTO_PD_URL)
        for row in bankruptcy_rows
    )
    keys = tuple(item.key for item in (*osb, *commercial))
    if len(keys) != len(set(keys)):
        raise ValueError("insolvency documents have duplicate record keys")
    return (*osb, *commercial)


def _osb_document(row: OsbFormRow, all_rows: tuple[OsbFormRow, ...]) -> _Document:
    duplicates = sum(candidate.number == row.number for candidate in all_rows) > 1
    variant = ""
    if duplicates or row.number in {"31", "EIS"}:
        variant = "-pre-2024" if "before" in row.estate_scope else "-post-2024"
    key = f"osb-{slug(row.number)}{variant}"
    return _Document(
        key=key,
        form_number=row.number,
        title=row.title,
        scope=row.estate_scope,
        category="OSB Forms",
        landing_url=row.landing_url,
        download=row.download,
    )


def _commercial_document(
    row: CommercialDocument,
    *,
    landing_url: str,
) -> _Document:
    return _Document(
        key=f"ontario-{slug(row.title, maximum=70)}",
        form_number="Unnumbered",
        title=row.title,
        scope=row.category,
        category=row.category,
        landing_url=landing_url,
        download=row.download,
        is_form=row.category != "Guide Concerning Commercial List E-Service",
    )


def _fetch_documents(documents: tuple[_Document, ...]) -> tuple[_FetchedDocument, ...]:
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    budget = SourceFetchBudget(
        max_requests=len(documents)
        * _DOCUMENT_POLICY.max_attempts
        * (_DOCUMENT_POLICY.max_redirects + 1),
        max_bytes=512 * 1024 * 1024,
        timeout_seconds=900,
    )

    def fetch(document: _Document) -> _FetchedDocument:
        snapshot = fetch_https_bytes(
            document.download.url,
            policy=_DOCUMENT_POLICY,
            budget=budget,
        )
        reviewed_text = _reviewed_text(document.download.url, snapshot.raw_sha256)
        extraction = extract_court_form(
            document.download,
            snapshot.body,
            reviewed_text=reviewed_text,
        )
        return _FetchedDocument(document, snapshot, extraction)

    with ThreadPoolExecutor(max_workers=8) as executor:
        return tuple(executor.map(fetch, documents))


def _reviewed_text(url: str, source_sha256: str) -> str | None:
    override = _REVIEWED_TEXT_OVERRIDES.get(url)
    if override is None:
        return None
    expected_sha256, filename = override
    if source_sha256 != expected_sha256:
        raise ValueError(f"reviewed-text source document changed: {url}")
    path = _OVERRIDE_ROOT / filename
    return path.read_text(encoding="utf-8")


def _content_authority(
    records: tuple[_FetchedDocument, ...],
    *,
    authority_id: str,
    provision_prefix: str,
    title: str,
    citation: str,
    official_url: str,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> Authority:
    provisions = tuple(
        provision
        for record in records
        for provision in _content_provisions(
            record,
            authority_id=authority_id,
            provision_prefix=provision_prefix,
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        )
    )
    return Authority(
        authority_id=authority_id,
        provision_id_prefix=provision_prefix,
        authority_kind=AuthorityKind.COURT_FORM_INSTRUCTIONS,
        title=title,
        citation=citation,
        official_url=HttpUrl(official_url),
        provisions=provisions,
        as_of_date=reviewed_on,
        verified_on=reviewed_on,
        verification_status=verification_status,
        official_source=HttpUrl(official_url),
    )


def _content_provisions(
    record: _FetchedDocument,
    *,
    authority_id: str,
    provision_prefix: str,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> tuple[Provision, ...]:
    root_id = f"{provision_prefix}.{record.document.key}"
    pinpoint = (
        f"Form {record.document.form_number} — {record.document.title}"
        if record.document.category == "OSB Forms"
        else record.document.title
    )
    effective_on = (
        TRANSITION_DATE
        if "on or after September 16, 2024" in record.document.scope
        else None
    )
    common = {
        "authority_id": authority_id,
        "official_locator": record.document.download.url,
        "as_of_date": reviewed_on,
        "verified_on": reviewed_on,
        "verification_status": verification_status,
        "official_source": record.document.download.url,
        "effective_on": effective_on,
    }
    root_text = (
        f"{record.document.title}. Applicability: {record.document.scope}. "
        f"Official page: {record.document.landing_url}. Extracted from "
        f"{record.document.download.format}; source document SHA-256: "
        f"{record.extraction.source_sha256}; extracted text SHA-256: "
        f"{record.extraction.text_sha256}."
    )
    provisions = [
        Provision.model_validate(
            {
                **common,
                "provision_id": root_id,
                "pinpoint": pinpoint,
                "heading": record.document.title,
                "text": root_text,
                "text_sha256": text_sha256(root_text),
            }
        )
    ]
    for index, part in enumerate(
        chunk_court_form_items(record.extraction.items),
        start=1,
    ):
        provisions.append(
            Provision.model_validate(
                {
                    **common,
                    "provision_id": f"{root_id}.part-{index:03d}",
                    "parent_provision_id": root_id,
                    "pinpoint": f"{pinpoint}, extracted text part {index}",
                    "text": part,
                    "text_sha256": text_sha256(part),
                }
            )
        )
    return tuple(provisions)


def _guide_authority(
    record: _FetchedDocument,
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> Authority:
    text_parts = chunk_court_form_items(record.extraction.items, max_chars=5000)
    provisions = tuple(
        Provision(
            provision_id=f"{GUIDE_PROVISION_PREFIX}.part-{index:03d}",
            authority_id=GUIDE_AUTHORITY_ID,
            pinpoint=f"extracted text part {index}",
            heading=record.document.title if index == 1 else None,
            text=part,
            text_sha256=text_sha256(part),
            official_locator=HttpUrl(record.document.download.url),
            as_of_date=reviewed_on,
            verified_on=reviewed_on,
            verification_status=verification_status,
            official_source=HttpUrl(record.document.download.url),
            effective_on=E_SERVICE_GUIDE_EFFECTIVE_ON,
        )
        for index, part in enumerate(text_parts, start=1)
    )
    return Authority(
        authority_id=GUIDE_AUTHORITY_ID,
        provision_id_prefix=GUIDE_PROVISION_PREFIX,
        authority_kind=AuthorityKind.COURT_GUIDANCE,
        title=record.document.title,
        citation="Ontario Superior Court of Justice, Commercial List E-Service Guide",
        official_url=HttpUrl(record.document.download.url),
        provisions=provisions,
        as_of_date=reviewed_on,
        verified_on=reviewed_on,
        verification_status=verification_status,
        official_source=HttpUrl(record.document.download.url),
        effective_on=E_SERVICE_GUIDE_EFFECTIVE_ON,
    )


def _bankruptcy_guidance_authority(
    page: SourceSnapshot,
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> Authority:
    root_heading = "H. Matters Heard by Associate Judges sitting as Registrars in Bankruptcy"
    if "Effective October 14, 2025" not in html_text(parse_html(page.text)):
        raise ValueError("Toronto practice-direction effective date changed")
    sections = tuple(
        section
        for section in parse_page_sections(page.text, url=TORONTO_PD_URL)
        if len(section.path) >= 3 and section.path[1] == root_heading
    )
    if len(sections) != EXPECTED_BANKRUPTCY_SECTIONS:
        raise ValueError("Toronto bankruptcy practice-direction sections changed")
    effective_on = date(2025, 10, 14)
    chunks = tuple(chunk for section in sections for chunk in chunk_section(section))
    provisions = tuple(
        Provision(
            provision_id=(
                f"{BANKRUPTCY_PD_PROVISION_PREFIX}."
                f"{slug(' - '.join(chunk.path[2:]), maximum=90)}"
            ),
            authority_id=BANKRUPTCY_PD_AUTHORITY_ID,
            pinpoint=f"Part H, {', '.join(chunk.path[2:])}",
            heading=chunk.path[-1],
            text="\n".join(chunk.fragments),
            text_sha256=text_sha256("\n".join(chunk.fragments)),
            official_locator=HttpUrl(chunk.url),
            as_of_date=effective_on,
            verified_on=reviewed_on,
            verification_status=verification_status,
            official_source=HttpUrl(chunk.url),
            effective_on=effective_on,
        )
        for chunk in chunks
    )
    return Authority(
        authority_id=BANKRUPTCY_PD_AUTHORITY_ID,
        provision_id_prefix=BANKRUPTCY_PD_PROVISION_PREFIX,
        authority_kind=AuthorityKind.PRACTICE_DIRECTION,
        title="Toronto Bankruptcy Practice Direction",
        citation="Consolidated Practice Direction – Toronto Region, Part H",
        official_url=HttpUrl(TORONTO_PD_URL),
        provisions=provisions,
        as_of_date=effective_on,
        verified_on=reviewed_on,
        verification_status=verification_status,
        official_source=HttpUrl(TORONTO_PD_URL),
        effective_on=effective_on,
    )


def _forms(
    records: tuple[_FetchedDocument, ...],
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> tuple[Form, ...]:
    forms = [
        _document_form(
            record,
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        )
        for record in records
        if record.document.is_form
    ]
    forms.extend(
        _ccaa_schedule_forms(
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        )
    )
    return tuple(forms)


def _document_form(
    record: _FetchedDocument,
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> Form:
    osb = record.document.category == "OSB Forms"
    authority_id = OSB_AUTHORITY_ID if osb else COMMERCIAL_AUTHORITY_ID
    prefix = OSB_PROVISION_PREFIX if osb else COMMERCIAL_PROVISION_PREFIX
    root_id = f"{prefix}.{record.document.key}"
    content_parts = chunk_court_form_items(record.extraction.items)
    if record.document.category == "Bankruptcy Request Forms":
        rule_refs = (
            AuthorityAnchor(
                authority_id=BANKRUPTCY_PD_AUTHORITY_ID,
                provision_id=f"{BANKRUPTCY_PD_PROVISION_PREFIX}.h-1-general-procedures",
            ),
        )
    elif osb:
        rule_refs = (
            AuthorityAnchor(
                authority_id="authority.bankruptcy-and-insolvency-general-rules",
                provision_id="provision.bankruptcy-and-insolvency-general-rules.rule-2",
            ),
        )
    else:
        rule_refs = (
            AuthorityAnchor(authority_id=authority_id, provision_id=root_id),
        )
    effective_on = (
        TRANSITION_DATE
        if "on or after September 16, 2024" in record.document.scope
        else None
    )
    qualified_title = record.document.title
    if record.document.scope.startswith("Estates filed"):
        qualified_title = f"{qualified_title} — {record.document.scope}"
    return Form(
        form_id=f"form.{record.document.key}",
        form_number=record.document.form_number,
        title=qualified_title,
        official_download_url=HttpUrl(record.document.download.url),
        rule_refs=rule_refs,
        content_refs=tuple(
            AuthorityAnchor(
                authority_id=authority_id,
                provision_id=f"{root_id}.part-{index:03d}",
            )
            for index in range(1, len(content_parts) + 1)
        ),
        issue_ids=(ISSUE_ID,),
        language_availability=("English",),
        available_formats=(record.document.download.format,),
        as_of_date=reviewed_on,
        verified_on=reviewed_on,
        verification_status=verification_status,
        official_source=HttpUrl(record.document.landing_url),
        effective_on=effective_on,
    )


def _ccaa_schedule_forms(
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> tuple[Form, ...]:
    authority_id = "authority.companies-creditors-arrangement-regulations"
    prefix = "provision.companies-creditors-arrangement-regulations"
    source = "https://laws-lois.justice.gc.ca/eng/regulations/SOR-2009-219/"
    values = (
        (
            "1",
            "Information Pertaining to Initial Order",
            (
                f"{prefix}.section-9.paragraph-a",
                f"{prefix}.section-11.subsection-1",
            ),
        ),
        (
            "2",
            "Debtor Company Information Summary (Commencement of Proceedings)",
            (f"{prefix}.section-9.paragraph-c",),
        ),
        (
            "3",
            "Debtor Company Information Summary (Following the Order Discharging the Monitor)",
            (f"{prefix}.section-9.paragraph-d",),
        ),
        (
            "4",
            "Notice by Debtor Company To Disclaim or Resiliate an Agreement",
            (f"{prefix}.section-13",),
        ),
    )
    return tuple(
        Form(
            form_id=f"form.ccaa-regulations-schedule-{number}",
            form_number=number,
            title=title,
            official_download_url=HttpUrl(source),
            rule_refs=tuple(
                AuthorityAnchor(authority_id=authority_id, provision_id=rule_id)
                for rule_id in rule_ids
            ),
            content_refs=(
                AuthorityAnchor(
                    authority_id=authority_id,
                    provision_id=f"{prefix}.schedule.form-{number}",
                ),
            ),
            issue_ids=(ISSUE_ID,),
            language_availability=("English",),
            available_formats=("HTML",),
            as_of_date=date(2026, 6, 21),
            verified_on=reviewed_on,
            verification_status=verification_status,
            official_source=HttpUrl(source),
        )
        for number, title, rule_ids in values
    )


def _generated(
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> dict[str, bytes]:
    pages = _fetch_pages()
    documents = _documents(pages)
    fetched = _fetch_documents(documents)
    unused_overrides = set(_REVIEWED_TEXT_OVERRIDES) - {
        record.document.download.url for record in fetched
    }
    if unused_overrides:
        raise ValueError(
            "reviewed-text overrides no longer match current documents: "
            + ", ".join(sorted(unused_overrides))
        )
    osb = tuple(item for item in fetched if item.document.category == "OSB Forms")
    commercial = tuple(
        item
        for item in fetched
        if item.document.category
        not in {"OSB Forms", "Guide Concerning Commercial List E-Service"}
    )
    guide = next(
        item
        for item in fetched
        if item.document.category == "Guide Concerning Commercial List E-Service"
    )
    authorities = (
        _content_authority(
            osb,
            authority_id=OSB_AUTHORITY_ID,
            provision_prefix=OSB_PROVISION_PREFIX,
            title="Office of the Superintendent of Bankruptcy Form Content",
            citation="OSB prescribed and estate-administration forms",
            official_url=OSB_FORMS_URL,
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        ),
        _content_authority(
            commercial,
            authority_id=COMMERCIAL_AUTHORITY_ID,
            provision_prefix=COMMERCIAL_PROVISION_PREFIX,
            title="Ontario Commercial List and Bankruptcy Form Content",
            citation="Ontario Superior Court Commercial List and Toronto Bankruptcy forms",
            official_url=COMMERCIAL_FORMS_URL,
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        ),
        _guide_authority(
            guide,
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        ),
        _bankruptcy_guidance_authority(
            pages[TORONTO_PD_URL],
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        ),
    )
    forms = _forms(
        fetched,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    files = {
        "authorities/osb-insolvency-form-content.yaml": authority_yaml(
            authorities[0]
        ).encode(),
        "authorities/ontario-commercial-bankruptcy-form-content.yaml": authority_yaml(
            authorities[1]
        ).encode(),
        "authorities/commercial-list-e-service-guide.yaml": authority_yaml(
            authorities[2]
        ).encode(),
        "authorities/toronto-bankruptcy-practice-direction.yaml": authority_yaml(
            authorities[3]
        ).encode(),
        FORMS_PATH: _yaml(tuple(form.model_dump(mode="json") for form in forms)),
    }
    files[MANIFEST_PATH] = _manifest(
        pages,
        fetched,
        authorities,
        forms,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    return files


def _manifest(
    pages: dict[str, SourceSnapshot],
    records: tuple[_FetchedDocument, ...],
    authorities: tuple[Authority, ...],
    forms: tuple[Form, ...],
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> bytes:
    return canonical_bytes(
        {
            "schema_version": "1",
            "reviewed_on": reviewed_on.isoformat(),
            "verification_status": verification_status.value,
            "pages": [
                {
                    "requested_url": page.requested_url,
                    "final_url": page.final_url,
                    "redirect_urls": list(page.redirect_urls),
                    "official_page_sha256": official_page_digest(page.text),
                }
                for page in pages.values()
            ],
            "documents": [
                {
                    "key": record.document.key,
                    "title": record.document.title,
                    "scope": record.document.scope,
                    "requested_url": record.snapshot.requested_url,
                    "redirect_urls": list(record.snapshot.redirect_urls),
                    "final_url": record.snapshot.final_url,
                    "raw_sha256": record.snapshot.raw_sha256,
                    "raw_byte_length": record.snapshot.raw_byte_length,
                    "content_type": record.snapshot.content_type,
                    "extracted_text_sha256": record.extraction.text_sha256,
                    "reviewed_text_override": (
                        record.document.download.url in _REVIEWED_TEXT_OVERRIDES
                    ),
                }
                for record in records
            ],
            "record_counts": {
                "authorities": len(authorities),
                "provisions": sum(
                    len(authority.provisions) for authority in authorities
                ),
                "forms": len(forms),
            },
        }
    ) + b"\n"


def _yaml(value: object) -> bytes:
    return yaml.safe_dump(
        value,
        allow_unicode=True,
        sort_keys=False,
        width=100,
    ).encode()


def _differences(source_root: Path, files: dict[str, bytes]) -> tuple[str, ...]:
    differences = []
    for relative, content in files.items():
        path = source_root / relative
        if not path.is_file():
            differences.append(f"missing generated file: {relative}")
        elif path.read_bytes() != content:
            differences.append(f"generated file differs: {relative}")
    return tuple(differences)


def _write(source_root: Path, files: Iterable[tuple[str, bytes]]) -> None:
    for relative, content in files:
        path = source_root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE_ROOT)
    parser.add_argument("--reviewed-on", type=date.fromisoformat, required=True)
    parser.add_argument(
        "--verification-status",
        choices=tuple(item.value for item in VerificationStatus),
        default=VerificationStatus.VERIFIED.value,
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    arguments = parser.parse_args(argv)

    files = _generated(
        reviewed_on=arguments.reviewed_on,
        verification_status=VerificationStatus(arguments.verification_status),
    )
    if arguments.check:
        differences = _differences(arguments.source_root, files)
        if differences:
            print("\n".join(differences), file=sys.stderr)
            return 1
    else:
        _write(arguments.source_root, files.items())
    manifest = yaml.safe_load(files[MANIFEST_PATH])
    counts = manifest["record_counts"]
    print(
        f"{counts['authorities']} official authorities; "
        f"{counts['provisions']} searchable provisions; "
        f"{counts['forms']} forms"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
