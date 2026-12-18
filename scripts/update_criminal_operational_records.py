"""Build reviewed OCJ operational criminal-form and guide records."""

from __future__ import annotations

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Iterable

import yaml

from ontario_civil_procedure._artifacts import canonical_bytes, text_sha256
from ontario_civil_procedure._authority_yaml import authority_yaml
from ontario_civil_procedure._court_forms import (
    CourtFormDownload,
    ExtractedCourtForm,
    chunk_court_form_items,
    extract_court_form,
    extract_pdf_choice_items,
    preferred_form_download,
)
from ontario_civil_procedure._criminal_operations import (
    OcjCriminalFormListing,
    parse_expanded_surety_downloads,
    parse_ocj_criminal_form_listings,
    parse_ocj_french_criminal_form_listings,
    parse_written_consent_release_downloads,
)
from ontario_civil_procedure._official_html import slug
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
DEFAULT_SOURCE_ROOT = (
    ROOT / "data" / "ontario" / "packages" / "criminal-operations-v1"
)
ENGLISH_CATALOGUE_URL = (
    "https://www.ontariocourts.ca/ocj/criminal-court/criminal-court-forms/"
)
FRENCH_CATALOGUE_URL = (
    "https://www.ontariocourts.ca/ocj/fr/criminal-court/criminal-court-forms/"
)
EXPANDED_SURETY_URL = (
    "https://www.ontariocourts.ca/ocj/notices/"
    "expanded-surety-declaration-pilot-project-protocol/"
)
WRITTEN_CONSENT_RELEASE_URL = (
    "https://www.ontariocourts.ca/ocj/notices/written-consent-release-pilot/"
)
FORM_AUTHORITY_ID = "authority.ocj-criminal-operational-form-content"
FORM_PREFIX = "provision.ocj-criminal-operational-form-content"
ISSUE_ID = "issue.ocj-criminal-operational-forms"
FORM_AUTHORITY_PATH = "authorities/ocj-criminal-operational-form-content.yaml"
FORM_PATH = "forms/generated-ocj-criminal-operational-forms.yaml"
MANIFEST_PATH = "manifests/ocj-criminal-operational-sources-v1.json"
NOTICE_OVERRIDE = DEFAULT_SOURCE_ROOT / "text-overrides" / "notice-election-EN.txt"
NOTICE_EN_SHA256 = (
    "3f5c7a27e1a92e077eaf8bd7976e2a89bd09a17073b66fb61fe27e2be0e5bdec"
)
STALE_NOTICE_FR_SHA256 = (
    "60860495aa0942d81c80277e81cee58495b1d3f38f4b00e52ba9eb6440a92db2"
)

_PAGE_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.ontariocourts.ca"}),
    max_redirects=3,
    max_attempts=2,
)
_DOCUMENT_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.ontariocourts.ca"}),
    accepted_content_types=frozenset(
        {
            "application/msword",
            "application/octet-stream",
            "application/pdf",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        }
    ),
    max_response_bytes=16 * 1024 * 1024,
    max_redirects=3,
    max_attempts=2,
)


@dataclass(frozen=True, slots=True)
class FormSpec:
    position: int | None
    key: str
    number: str
    title: str
    anchor: tuple[str, str]
    revised_on: date | None = None
    bilingual_document: bool = False


@dataclass(frozen=True, slots=True)
class DocumentUse:
    language: str
    download: CourtFormDownload
    extract_as: str | None = None
    included: bool = True
    exclusion_reason: str | None = None
    reviewed_text: Path | None = None


@dataclass(frozen=True, slots=True)
class FormSource:
    spec: FormSpec
    source_url: str
    primary_url: str
    documents: tuple[DocumentUse, ...]
    languages: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class GuideSource:
    key: str
    authority_id: str
    title: str
    citation: str
    documents: tuple[DocumentUse, ...]
    semantic_sections: bool = False


_A = {
    "private": (
        "authority.ocj-private-prosecution-guide",
        "provision.ocj-private-prosecution-guide.english",
    ),
    "peace": (
        "authority.ocj-peace-bond-guide",
        "provision.ocj-peace-bond-guide.english",
    ),
    "special_bail": (
        "authority.ocj-bail-hearing-direction",
        "provision.ocj-bail-hearing-direction.6-complex-bail-matters-practice-direction-regarding-bail-hearings-6-complex-bail-matters",
    ),
    "surety": (
        "authority.ocj-bail-hearing-direction",
        "provision.ocj-bail-hearing-direction.4-sureties-practice-direction-regarding-bail-hearings-4-sureties",
    ),
    "bail_variation": (
        "authority.ocj-consent-variation-procedures",
        "provision.ocj-consent-variation-procedures.consent-variation-procedures-for-release-orders-and-police-undertakings-in-the-ontario-co-6bf031ad5d",
    ),
    "police_variation": (
        "authority.ocj-consent-variation-procedures",
        "provision.ocj-consent-variation-procedures.consent-variation-procedures-for-release-orders-and-police-undertakings-in-the-ontario-co-ca936f6d47",
    ),
    "waiver": (
        "authority.ocj-custody-appearance-waiver",
        "provision.ocj-custody-appearance-waiver.waiver-of-personal-attendance-and-request-for-adjournment-remand-by-accused-persons-in-cu-7d1c7f8f41",
    ),
    "scheduling": (
        "authority.ocj-trial-scheduling-procedure",
        "provision.ocj-trial-scheduling-procedure.practice-direction-procedure-for-scheduling-of-criminal-trials-and-preliminary-inquiries-f4d63bfce6",
    ),
    "election": (
        "authority.ocj-trial-scheduling-procedure",
        "provision.ocj-trial-scheduling-procedure.practice-direction-procedure-for-scheduling-of-criminal-trials-and-preliminary-inquiries-53ce7af9c8",
    ),
    "recording": (
        "authority.ocj-digital-recording-policy",
        "provision.ocj-digital-recording-policy.public-access-to-court-recordings-and-records-policy-regarding-access-to-digital-audio-re-46d3312f70",
    ),
    "plea": (
        "authority.ocj-criminal-mode-appearance",
        "provision.ocj-criminal-mode-appearance.mode-of-appearance-for-ontario-court-of-justice-criminal-proceedings-a-mode-of-appearance-ea5128dd6d",
    ),
    "expanded": (
        "authority.ocj-expanded-surety-protocol",
        "provision.ocj-expanded-surety-protocol.expanded-surety-declaration-provincial-protocol-preamble-3-process",
    ),
    "written_release": (
        "authority.ocj-written-consent-release-pilot",
        "provision.ocj-written-consent-release-pilot.written-consent-release-pilot-project-practice-direction-2-written-consent-release-applic-f5b643dbdd",
    ),
}

_FORM_SPECS = (
    FormSpec(6, "private-prosecution", "Private prosecution application", "Private Prosecution Application Form", _A["private"]),
    FormSpec(7, "peace-bond", "Peace bond application", "Peace Bond Application Form", _A["peace"]),
    FormSpec(8, "special-bail-hearing", "Special bail hearing request", "Request for Special Bail Hearing Form", _A["special_bail"]),
    FormSpec(9, "surety-declaration", "Form 12", "Surety Declaration Form", _A["surety"], bilingual_document=True),
    FormSpec(10, "consent-bail-variation", "Consent bail variation", "Application for Consent Variation of Bail Form", _A["bail_variation"], date(2020, 6, 2)),
    FormSpec(11, "consent-police-undertaking-variation", "Consent police undertaking variation", "Application for Consent Variation of Police Undertaking Form", _A["police_variation"], date(2020, 5, 5)),
    FormSpec(12, "custody-appearance-waiver", "Custody appearance waiver", "Waiver and Request for Adjournment/Remand in Accused Person's Absence", _A["waiver"]),
    FormSpec(13, "trial-scheduling", "Trial/preliminary inquiry scheduling", "Trial/Preliminary Inquiry Scheduling Form", _A["scheduling"]),
    FormSpec(14, "notice-election", "Notice of election", "Notice of Election Form", _A["election"], bilingual_document=True),
    FormSpec(15, "digital-recording-public", "Digital recording access — public", "Undertaking to the Court for Access to Digital Court Recordings/Request Form", _A["recording"], date(2023, 1, 1)),
    FormSpec(16, "digital-recording-counsel", "Digital recording access — counsel/paralegal", "Undertaking of Counsel/Licensed Paralegal of Record to the Court for Access to Digital Court Recordings/Request Form:", _A["recording"], date(2023, 1, 1)),
    FormSpec(17, "virtual-plea", "Virtual plea application", "Virtual Plea Application (On Consent) Form", _A["plea"]),
)
_EXPANDED_SPEC = FormSpec(
    None,
    "expanded-surety-declaration",
    "Expanded surety declaration",
    "Expanded Surety Declaration Form",
    _A["expanded"],
)
_WRITTEN_RELEASE_SPEC = FormSpec(
    None,
    "proposed-consent-release",
    "Proposed consent release",
    "Proposed Consent Release",
    _A["written_release"],
)


def _fetch_sources(
    *, max_workers: int
) -> tuple[
    tuple[SourceSnapshot, ...],
    tuple[FormSource, ...],
    tuple[GuideSource, ...],
    dict[str, BinarySourceSnapshot],
    dict[str, ExtractedCourtForm],
]:
    budget = SourceFetchBudget(
        max_requests=160,
        max_bytes=384 * 1024 * 1024,
        timeout_seconds=900,
    )
    page_urls = (
        ENGLISH_CATALOGUE_URL,
        FRENCH_CATALOGUE_URL,
        EXPANDED_SURETY_URL,
        WRITTEN_CONSENT_RELEASE_URL,
    )
    pages = tuple(
        fetch_https_source(url, policy=_PAGE_POLICY, budget=budget)
        for url in page_urls
    )
    english = parse_ocj_criminal_form_listings(
        pages[0].text, source_url=pages[0].final_url
    )
    french = parse_ocj_french_criminal_form_listings(
        pages[1].text, source_url=pages[1].final_url
    )
    expanded = parse_expanded_surety_downloads(
        pages[2].text, source_url=pages[2].final_url
    )
    written_release = parse_written_consent_release_downloads(
        pages[3].text, source_url=pages[3].final_url
    )
    _validate_catalogues(english, french)
    forms = tuple(
        _catalogue_form(
            spec,
            english[spec.position - 1],
            french[spec.position - 1],
        )
        for spec in _FORM_SPECS
        if spec.position is not None
    ) + (
        _expanded_form(expanded),
        _written_release_form(written_release[0]),
    )
    guides = (
        *_guides(english, french),
        *_written_release_guides(written_release[1:]),
    )
    form_uses = tuple(
        use
        for source in forms
        for use in source.documents
    )
    guide_uses = tuple(
        use
        for source in guides
        for use in source.documents
    )
    uses = form_uses + guide_uses
    urls = tuple(dict.fromkeys(use.download.url for use in uses))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        snapshots = tuple(
            executor.map(
                lambda url: fetch_https_bytes(
                    url, policy=_DOCUMENT_POLICY, budget=budget
                ),
                urls,
            )
        )
    documents = dict(zip(urls, snapshots, strict=True))
    _validate_notice(forms, documents)
    extractions = {
        use.download.url: _extract(use, documents[use.download.url])
        for use in uses
        if use.extract_as is not None
    }
    return pages, forms, guides, documents, extractions


def _validate_catalogues(
    english: tuple[OcjCriminalFormListing, ...],
    french: tuple[OcjCriminalFormListing, ...],
) -> None:
    expected = tuple(range(1, 18))
    if tuple(item.number for item in english) != expected:
        raise RuntimeError("English OCJ criminal-form catalogue changed")
    if tuple(item.number for item in french) != expected:
        raise RuntimeError("French OCJ criminal-form catalogue changed")
    for spec in _FORM_SPECS:
        assert spec.position is not None
        if english[spec.position - 1].title != spec.title:
            raise RuntimeError(f"OCJ criminal form {spec.position} title changed")
    if english[4].title != "Sample Enhanced Designation of Counsel":
        raise RuntimeError("retired Enhanced Designation catalogue row changed")


def _catalogue_form(
    spec: FormSpec,
    english: OcjCriminalFormListing,
    french: OcjCriminalFormListing,
) -> FormSource:
    uses = _merged_uses(english.downloads, french.downloads)
    en_selected = preferred_form_download(english.downloads)
    fr_selected = preferred_form_download(french.downloads)
    values: list[DocumentUse] = []
    for use in uses:
        if use.download.url == en_selected.url:
            language = "English and French" if spec.bilingual_document else "English"
            use = replace(
                use,
                extract_as=language,
                reviewed_text=NOTICE_OVERRIDE if spec.position == 14 else None,
            )
        elif not spec.bilingual_document and use.download.url == fr_selected.url:
            use = replace(use, extract_as="French")
        if spec.position == 14 and use.download.url == fr_selected.url:
            use = replace(
                use,
                extract_as=None,
                included=False,
                exclusion_reason=(
                    "French catalogue file names the Queen; the current English "
                    "catalogue file is bilingual and names the King."
                ),
            )
        values.append(use)
    return FormSource(
        spec,
        ENGLISH_CATALOGUE_URL,
        en_selected.url,
        tuple(values),
        ("English", "French"),
    )


def _merged_uses(
    english: tuple[CourtFormDownload, ...],
    french: tuple[CourtFormDownload, ...],
) -> tuple[DocumentUse, ...]:
    values: list[DocumentUse] = []
    for language, downloads in (("English", english), ("French", french)):
        for download in downloads:
            existing = next(
                (item for item in values if item.download.url == download.url),
                None,
            )
            if existing is None:
                values.append(DocumentUse(language, download))
            else:
                values[values.index(existing)] = replace(
                    existing, language="English and French"
                )
    return tuple(values)


def _expanded_form(downloads: tuple[CourtFormDownload, ...]) -> FormSource:
    return FormSource(
        _EXPANDED_SPEC,
        EXPANDED_SURETY_URL,
        downloads[0].url,
        (
            DocumentUse("English", downloads[0]),
            DocumentUse("English", downloads[1], extract_as="English"),
        ),
        ("English",),
    )


def _written_release_form(download: CourtFormDownload) -> FormSource:
    return FormSource(
        _WRITTEN_RELEASE_SPEC,
        WRITTEN_CONSENT_RELEASE_URL,
        download.url,
        (DocumentUse("English", download, extract_as="English"),),
        ("English",),
    )


def _written_release_guides(
    downloads: tuple[CourtFormDownload, ...],
) -> tuple[GuideSource, ...]:
    definitions = (
        (
            "thunder-bay-written-consent-release-process",
            "Thunder Bay Process Document for the Written Consent Release",
        ),
        (
            "brantford-written-consent-release-process",
            "Brantford Process Document for the Written Consent Release",
        ),
    )
    if len(downloads) != len(definitions):
        raise RuntimeError("written consent release process documents changed")
    return tuple(
        GuideSource(
            key,
            f"authority.ocj-{key}",
            title,
            f"Ontario Court of Justice, {title}",
            (DocumentUse("English", download, extract_as="English"),),
        )
        for (key, title), download in zip(definitions, downloads, strict=True)
    )


def _guides(
    english: tuple[OcjCriminalFormListing, ...],
    french: tuple[OcjCriminalFormListing, ...],
) -> tuple[GuideSource, ...]:
    definitions = (
        (
            6,
            "private-prosecution-guide",
            "authority.ocj-private-prosecution-guide",
            "Guide for Applying for a Private Prosecution",
        ),
        (
            7,
            "peace-bond-guide",
            "authority.ocj-peace-bond-guide",
            "Guide for Applying for a Peace Bond",
        ),
    )
    values: list[GuideSource] = []
    for position, key, authority_id, title in definitions:
        en_url = english[position - 1].reference_url
        fr_url = french[position - 1].reference_url
        if en_url is None or fr_url is None:
            raise RuntimeError(f"OCJ criminal form {position} lost its guide")
        documents = (
            DocumentUse(
                "English", CourtFormDownload("PDF", en_url), extract_as="English"
            ),
            DocumentUse(
                "French", CourtFormDownload("PDF", fr_url), extract_as="French"
            ),
        )
        if any(not item.download.url.casefold().endswith(".pdf") for item in documents):
            raise RuntimeError(f"OCJ criminal form {position} guide is not a PDF")
        values.append(
            GuideSource(
                key,
                authority_id,
                title,
                f"Ontario Court of Justice, {title}",
                documents,
                semantic_sections=True,
            )
        )
    return tuple(values)


def _validate_notice(
    forms: tuple[FormSource, ...],
    documents: dict[str, BinarySourceSnapshot],
) -> None:
    notice = next(item for item in forms if item.spec.position == 14)
    stale = next(item for item in notice.documents if not item.included)
    if documents[notice.primary_url].raw_sha256 != NOTICE_EN_SHA256:
        raise RuntimeError("current Notice of Election changed; review required")
    if documents[stale.download.url].raw_sha256 != STALE_NOTICE_FR_SHA256:
        raise RuntimeError("French Notice of Election changed; reconsider its exclusion")


def _extract(
    use: DocumentUse,
    document: BinarySourceSnapshot,
) -> ExtractedCourtForm:
    reviewed = (
        use.reviewed_text.read_text(encoding="utf-8")
        if use.reviewed_text is not None
        else None
    )
    extraction = extract_court_form(
        use.download, document.body, reviewed_text=reviewed
    )
    if use.download.format not in {"PDF", "Static PDF"}:
        return extraction
    choices = extract_pdf_choice_items(document.body)
    if not choices:
        return extraction
    return replace(
        extraction,
        items=tuple(dict.fromkeys((*extraction.items, *choices))),
    )


def _build_records(
    forms: tuple[FormSource, ...],
    guides: tuple[GuideSource, ...],
    extractions: dict[str, ExtractedCourtForm],
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> tuple[Authority, tuple[Form, ...], tuple[Authority, ...]]:
    form_provisions: list[Provision] = []
    content_refs: dict[str, tuple[AuthorityAnchor, ...]] = {}
    for source in forms:
        refs: list[AuthorityAnchor] = []
        for use in source.documents:
            if use.extract_as is None:
                continue
            root_id = _root_id(source.spec.key, use.extract_as)
            provisions, part_ids = _provisions(
                authority_id=FORM_AUTHORITY_ID,
                root_id=root_id,
                heading=f"{source.spec.title} — {use.extract_as}",
                extraction=extractions[use.download.url],
                reviewed_on=reviewed_on,
                verification_status=verification_status,
            )
            form_provisions.extend(provisions)
            refs.extend(
                AuthorityAnchor(
                    authority_id=FORM_AUTHORITY_ID, provision_id=part_id
                )
                for part_id in part_ids
            )
        content_refs[source.spec.key] = tuple(refs)
    form_authority = _authority(
        authority_id=FORM_AUTHORITY_ID,
        prefix=FORM_PREFIX,
        kind=AuthorityKind.COURT_FORM_INSTRUCTIONS,
        title="Ontario Court of Justice operational criminal-form text",
        citation="Ontario Court of Justice, Criminal Court Forms",
        official_url=ENGLISH_CATALOGUE_URL,
        provisions=tuple(form_provisions),
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    form_records = tuple(
        _form_record(
            source,
            content_refs[source.spec.key],
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        )
        for source in forms
    )
    guide_authorities = tuple(
        _guide_authority(
            guide,
            extractions,
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        )
        for guide in guides
    )
    return form_authority, form_records, guide_authorities


def _form_record(
    source: FormSource,
    content_refs: tuple[AuthorityAnchor, ...],
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> Form:
    included = tuple(item for item in source.documents if item.included)
    urls = tuple(dict.fromkeys(item.download.url for item in included))
    formats = tuple(dict.fromkeys(item.download.format for item in included))
    return Form.model_validate(
        {
            "form_id": f"form.ocj-criminal-operational-{source.spec.key}",
            "form_number": source.spec.number,
            "title": source.spec.title,
            "official_download_url": source.primary_url,
            "alternate_download_urls": tuple(
                url for url in urls if url != source.primary_url
            ),
            "revised_on": source.spec.revised_on,
            "rule_refs": (
                AuthorityAnchor(
                    authority_id=source.spec.anchor[0],
                    provision_id=source.spec.anchor[1],
                ),
            ),
            "content_refs": content_refs,
            "issue_ids": (ISSUE_ID,),
            "language_availability": source.languages,
            "available_formats": formats,
            "as_of_date": reviewed_on,
            "verified_on": reviewed_on,
            "verification_status": verification_status,
            "official_source": source.source_url,
        }
    )


def _guide_authority(
    guide: GuideSource,
    extractions: dict[str, ExtractedCourtForm],
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> Authority:
    provisions: list[Provision] = []
    for use in guide.documents:
        assert use.extract_as is not None
        build = _guide_provisions if guide.semantic_sections else _provisions
        generated, _part_ids = build(
            authority_id=guide.authority_id,
            root_id=f"provision.ocj-{guide.key}.{use.extract_as.casefold()}",
            heading=f"{guide.title} — {use.extract_as}",
            extraction=extractions[use.download.url],
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        )
        provisions.extend(generated)
    return _authority(
        authority_id=guide.authority_id,
        prefix=f"provision.ocj-{guide.key}",
        kind=AuthorityKind.COURT_GUIDANCE,
        title=guide.title,
        citation=guide.citation,
        official_url=guide.documents[0].download.url,
        provisions=tuple(provisions),
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )


def _provisions(
    *,
    authority_id: str,
    root_id: str,
    heading: str,
    extraction: ExtractedCourtForm,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> tuple[tuple[Provision, ...], tuple[str, ...]]:
    root_text = (
        f"{heading}. Extracted from {extraction.download.format}; source document "
        f"SHA-256: {extraction.source_sha256}; extracted text SHA-256: "
        f"{extraction.text_sha256}."
    )
    common = {
        "authority_id": authority_id,
        "official_locator": extraction.download.url,
        "as_of_date": reviewed_on,
        "verified_on": reviewed_on,
        "verification_status": verification_status,
        "official_source": extraction.download.url,
    }
    values: list[Provision] = [
        Provision.model_validate(
            {
                **common,
                "provision_id": root_id,
                "pinpoint": heading,
                "heading": heading,
                "text": root_text,
                "text_sha256": text_sha256(root_text),
            }
        )
    ]
    part_ids: list[str] = []
    for index, text in enumerate(chunk_court_form_items(extraction.items), 1):
        part_id = f"{root_id}.part-{index:03d}"
        part_ids.append(part_id)
        values.append(
            Provision.model_validate(
                {
                    **common,
                    "provision_id": part_id,
                    "parent_provision_id": root_id,
                    "pinpoint": f"{heading}, extracted text part {index}",
                    "text": text,
                    "text_sha256": text_sha256(text),
                }
            )
        )
    return tuple(values), tuple(part_ids)


def _guide_provisions(
    *,
    authority_id: str,
    root_id: str,
    heading: str,
    extraction: ExtractedCourtForm,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> tuple[tuple[Provision, ...], tuple[str, ...]]:
    generated, _part_ids = _provisions(
        authority_id=authority_id,
        root_id=root_id,
        heading=heading,
        extraction=extraction,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    root = generated[:1]
    common = {
        "authority_id": authority_id,
        "parent_provision_id": root_id,
        "official_locator": extraction.download.url,
        "as_of_date": reviewed_on,
        "verified_on": reviewed_on,
        "verification_status": verification_status,
        "official_source": extraction.download.url,
    }
    sections = _semantic_guide_sections(
        extraction.items,
        overview_label=f"{heading} — Overview",
    )
    ids = tuple(f"{root_id}.{slug(label)}" for label, _text in sections)
    if len(ids) != len(set(ids)):
        raise RuntimeError(f"guide repeats a semantic heading: {heading}")
    provisions = tuple(
        Provision.model_validate(
            {
                **common,
                "provision_id": provision_id,
                "pinpoint": label,
                "heading": label,
                "text": text,
                "text_sha256": text_sha256(text),
            }
        )
        for provision_id, (label, text) in zip(ids, sections, strict=True)
    )
    return (*root, *provisions), ids


def _semantic_guide_sections(
    items: tuple[str, ...],
    *,
    overview_label: str,
) -> tuple[tuple[str, str], ...]:
    sections: list[tuple[str, str]] = []
    label = overview_label
    body: list[str] = []

    def finish() -> None:
        retained = tuple(item for item in body if not item.strip().isdecimal())
        if retained:
            sections.append((label, "\n".join((label, *retained))))
        body.clear()

    for item in items:
        if item.strip().endswith("?"):
            finish()
            label = item.strip()
        else:
            body.append(item)
    finish()
    if len(sections) < 2:
        raise RuntimeError("guide extraction has no semantic question headings")
    return tuple(sections)


def _authority(
    *,
    authority_id: str,
    prefix: str,
    kind: AuthorityKind,
    title: str,
    citation: str,
    official_url: str,
    provisions: tuple[Provision, ...],
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> Authority:
    return Authority.model_validate(
        {
            "authority_id": authority_id,
            "provision_id_prefix": prefix,
            "authority_kind": kind,
            "title": title,
            "citation": citation,
            "official_url": official_url,
            "provisions": provisions,
            "as_of_date": reviewed_on,
            "verified_on": reviewed_on,
            "verification_status": verification_status,
            "official_source": official_url,
        }
    )


def _root_id(key: str, language: str) -> str:
    token = language.casefold().replace(" and ", "-").replace(" ", "-")
    return f"{FORM_PREFIX}.{key}.{token}"


def _manifest(
    pages: tuple[SourceSnapshot, ...],
    forms: tuple[FormSource, ...],
    guides: tuple[GuideSource, ...],
    documents: dict[str, BinarySourceSnapshot],
    extractions: dict[str, ExtractedCourtForm],
    record_counts: dict[str, int],
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> bytes:
    page_values = [
        {
            "requested_url": item.requested_url,
            "final_url": item.final_url,
            "redirect_urls": list(item.redirect_urls),
            "content_type": item.content_type,
            "raw_sha256": item.raw_sha256,
            "raw_byte_length": item.raw_byte_length,
            "text_sha256": item.text_sha256,
        }
        for item in pages
    ]
    document_values = []
    for scope, key, uses, primary in (
        *(
            ("form", item.spec.key, item.documents, item.primary_url)
            for item in forms
        ),
        *(("guide", item.key, item.documents, None) for item in guides),
    ):
        for use in uses:
            source = documents[use.download.url]
            extraction = extractions.get(use.download.url)
            document_values.append(
                {
                    "scope": scope,
                    "key": key,
                    "language": use.language,
                    "format": use.download.format,
                    "url": use.download.url,
                    "included": use.included,
                    **(
                        {"exclusion_reason": use.exclusion_reason}
                        if use.exclusion_reason is not None
                        else {}
                    ),
                    "primary_download": use.download.url == primary,
                    "selected_for_text": use.extract_as is not None,
                    "final_url": source.final_url,
                    "redirect_urls": list(source.redirect_urls),
                    "content_type": source.content_type,
                    "raw_sha256": source.raw_sha256,
                    "raw_byte_length": source.raw_byte_length,
                    **(
                        {
                            "extracted_text_sha256": extraction.text_sha256,
                            "extracted_items": len(extraction.items),
                        }
                        if extraction is not None
                        else {}
                    ),
                }
            )
    return canonical_bytes(
        {
            "schema_version": "1",
            "reviewed_on": reviewed_on.isoformat(),
            "verification_status": verification_status.value,
            "question_specific_metadata_added": False,
            "catalogue_sources": page_values,
            "excluded_catalogue_rows": [
                {
                    "positions": [1, 2, 3, 4],
                    "reason": "Prescribed forms are owned by criminal-forms-v1.",
                },
                {
                    "positions": [5],
                    "reason": "Enhanced Designation guidance is retired.",
                },
            ],
            "documents": document_values,
            "record_counts": record_counts,
        }
    ) + b"\n"


def _generated_files(
    pages: tuple[SourceSnapshot, ...],
    forms: tuple[FormSource, ...],
    guides: tuple[GuideSource, ...],
    documents: dict[str, BinarySourceSnapshot],
    extractions: dict[str, ExtractedCourtForm],
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> tuple[tuple[str, bytes], ...]:
    form_authority, form_records, guide_authorities = _build_records(
        forms,
        guides,
        extractions,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    record_counts = {
        "forms": len(form_records),
        "form_content_provisions": len(form_authority.provisions),
        "guide_authorities": len(guide_authorities),
        "guide_provisions": sum(len(item.provisions) for item in guide_authorities),
    }
    return (
        (FORM_AUTHORITY_PATH, authority_yaml(form_authority).encode()),
        *tuple(
            (
                f"authorities/{item.authority_id.removeprefix('authority.')}.yaml",
                authority_yaml(item).encode(),
            )
            for item in guide_authorities
        ),
        (
            FORM_PATH,
            yaml.safe_dump(
                [
                    item.model_dump(
                        mode="json",
                        exclude_none=True,
                        exclude={"required_items"},
                    )
                    for item in form_records
                ],
                allow_unicode=True,
                sort_keys=False,
                width=100,
            ).encode(),
        ),
        (
            MANIFEST_PATH,
            _manifest(
                pages,
                forms,
                guides,
                documents,
                extractions,
                record_counts,
                reviewed_on=reviewed_on,
                verification_status=verification_status,
            ),
        ),
    )


def _differences(
    source_root: Path, files: Iterable[tuple[str, bytes]]
) -> tuple[str, ...]:
    return tuple(
        f"generated file differs: {relative}"
        for relative, content in files
        if not (path := source_root / relative).is_file()
        or path.read_bytes() != content
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE_ROOT)
    parser.add_argument("--verified-on", type=date.fromisoformat, required=True)
    parser.add_argument(
        "--verification-status",
        choices=tuple(item.value for item in VerificationStatus),
        default=VerificationStatus.VERIFIED.value,
    )
    parser.add_argument("--max-workers", type=int, default=8)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    arguments = parser.parse_args(argv)
    if not 1 <= arguments.max_workers <= 16:
        parser.error("--max-workers must be between 1 and 16")
    pages, forms, guides, documents, extractions = _fetch_sources(
        max_workers=arguments.max_workers
    )
    files = _generated_files(
        pages,
        forms,
        guides,
        documents,
        extractions,
        reviewed_on=arguments.verified_on,
        verification_status=VerificationStatus(arguments.verification_status),
    )
    if arguments.check:
        differences = _differences(arguments.source_root, files)
        if differences:
            print("\n".join(differences), file=sys.stderr)
            return 1
    else:
        for relative, content in files:
            path = arguments.source_root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    print(f"{len(forms)} operational criminal forms; {len(guides)} official guides")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
