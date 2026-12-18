"""Build searchable records from official Ontario court-form catalogues."""

from __future__ import annotations

import argparse
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterable

import yaml

from ontario_civil_procedure import compile_profile, compile_release
from ontario_civil_procedure._artifacts import canonical_bytes, text_sha256
from ontario_civil_procedure._court_forms import (
    CourtFormDownload,
    CourtFormRow,
    ExtractedCourtForm,
    chunk_court_form_items,
    extract_court_form,
    parse_court_form_catalog,
    parse_linked_court_form_page,
    parse_listed_court_form_page,
    parse_untabled_court_form_page,
    preferred_form_download,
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
    CompiledRelease,
    Form,
    Provision,
    VerificationStatus,
)

ROOT = Path(__file__).parents[1]
DEFAULT_SOURCE_ROOT = ROOT / "data" / "ontario" / "ontario-civil-procedure-v1"
FAMILY_SOURCE_ROOT = ROOT / "data" / "ontario" / "ontario-family-procedure-v1"
SHARED_SOURCE_ROOT = ROOT / "data" / "ontario" / "packages" / "shared-court-v1"
CIVIL_SHARED_SOURCE_ROOT = (
    ROOT / "data" / "ontario" / "packages" / "civil-shared-court-v1"
)
SPECIALIST_SOURCE_ROOT = ROOT / "data" / "ontario" / "packages" / "civil-specialist-v1"
CRIMINAL_SOURCE_ROOT = ROOT / "data" / "ontario" / "packages" / "criminal-forms-v1"
CIVIL_PROFILE = ROOT / "data" / "profiles" / "ontario-civil-procedure-v1.yaml"
CRIMINAL_PROFILE = ROOT / "data" / "profiles" / "ontario-criminal-procedure-v1.yaml"
RCP_FORMS_URL = "https://ontariocourtforms.on.ca/en/rules-of-civil-procedure-forms/"
ESTATE_FORMS_URL = RCP_FORMS_URL + "pre-formatted-fillable-estates-forms/"
SMALL_CLAIMS_FORMS_URL = (
    "https://ontariocourtforms.on.ca/en/rules-of-the-small-claims-court-forms/"
)
FAMILY_FORMS_URL = "https://ontariocourtforms.on.ca/en/family-law-rules-forms/"
OCJ_CRIMINAL_FORMS_URL = (
    "https://ontariocourtforms.on.ca/en/"
    "forms-under-the-criminal-rules-of-the-ontario-court-of-justice/"
)
SCJ_CRIMINAL_FORMS_URL = (
    "https://ontariocourtforms.on.ca/en/"
    "forms-under-the-criminal-proceedings-rules-of-the-superior-court-of-justice/"
)
COA_CRIMINAL_APPEAL_FORMS_URL = (
    "https://ontariocourtforms.on.ca/en/criminal-appeal-rules-forms/"
)
SCJ_CRIMINAL_PAGE_URL = (
    "https://www.ontariocourts.ca/scj/areas-of-law/criminal/criminal-rules-forms/"
)
SCJ_PUBLICATION_BAN_PAGE_URL = (
    "https://www.ontariocourts.ca/scj/guides-and-service-resources/"
    "publication-bans-media-notification/"
)
SCJ_PUBLICATION_BAN_FORM_URL = (
    "https://www.publicationban.scj-csj.ca/pubban_request.php"
)
SCJ_MEDIA_SUBSCRIBER_FORM_URL = (
    "https://www.publicationban.scj-csj.ca/pubban_subscribe.html"
)
OCJ_TORONTO_SELF_REPRESENTED_PAGE_URL = (
    "https://www.ontariocourts.ca/ocj/notices/self-rep-toronto-pilot-pd/"
)
OCJ_TORONTO_FIRST_APPEARANCE_CHECKLIST_URL = (
    "https://www.ontariocourts.ca/ocj/wp-content/uploads/2026/08/"
    "Toronto-Self-Represented-Court-First-Appearance-Checklist.docx"
)
OCJ_OSHAWA_STREAMLINED_PAGE_URL = (
    "https://www.ontariocourts.ca/ocj/notices/"
    "oshawa-courthouse-streamlined-case-management-pilot-project-protocol/"
)
OCJ_OSHAWA_FIRST_APPEARANCE_CHECKLIST_URL = (
    "https://www.ontariocourts.ca/ocj/wp-content/uploads/2026/04/"
    "First_Appearance_Checklist_ENG.docx"
)
COA_PRACTICE_INDEX_URL = (
    "https://www.ontariocourts.ca/coa/how-to-proceed-court/"
    "practice-directions-guidelines/"
)
COA_APPEAL_MANAGEMENT_WORD_URL = (
    "https://www.ontariocourts.ca/coa/files/rules-forms/Appeal-management-Form-EN.docx"
)
COA_APPEAL_MANAGEMENT_PDF_URL = (
    "https://www.ontariocourts.ca/coa/files/rules-forms/Appeal-management-Form-EN.pdf"
)
COA_COUNSEL_SLIP_URL = (
    "https://www.ontariocourts.ca/coa/files/rules-forms/"
    "Counsel-Slip-and-Hearing-Info-Form.docx"
)
COA_INMATE_APPEAL_ADDENDUM_URL = (
    "https://www.ontariocourts.ca/coa/files/notices/"
    "Addendum-Notice-of-Appeal-Inmate-Appeals-Only-EN.pdf"
)
COA_INMATE_ABANDONMENT_ADDENDUM_URL = (
    "https://www.ontariocourts.ca/coa/files/notices/"
    "Addendum-Notice-of-Abandonment-Inmate-Appeals-Only-EN.pdf"
)
SCJ_JPT_URL = (
    "https://www.ontariocourts.ca/scj/files/forms/-ph-JPT-form-EN.pdf?id=32358"
)
GENERATED_FORM_PATH = "forms/generated-court-forms.yaml"
MANIFEST_PATH = "manifests/court-form-sources-v1.json"
_DOCUMENT_CONTENT_TYPES = frozenset(
    {
        "application/msword",
        "application/octet-stream",
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/xhtml+xml",
        "text/html",
    }
)
_CATALOG_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"ontariocourtforms.on.ca", "www.ontariocourts.ca"}),
    max_redirects=3,
    max_attempts=2,
)
_DOCUMENT_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset(
        {
            "ontariocourtforms.on.ca",
            "www.ontariocourts.ca",
            "www.publicationban.scj-csj.ca",
        }
    ),
    accepted_content_types=_DOCUMENT_CONTENT_TYPES,
    max_response_bytes=16 * 1024 * 1024,
    max_redirects=3,
    max_attempts=2,
)
_MAX_CONTENT_REFS = 20
_LEGACY_TEXT_OVERRIDES = {
    (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/"
        "civil/74_44/rcp-e-74-44-0822.doc"
    ): (
        "489b87bf88e91dd447249efb0d1542b73ad45f90012a7c9285155bd5c2d7081d",
        ROOT
        / "data"
        / "ontario"
        / "court-form-text-overrides"
        / "rcp-e-74-44-0822.txt",
    ),
    (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/"
        "civil/75_01A/rcp-e-75-1a-feb21.doc"
    ): (
        "8fa7d8c05044a4b2702b7864296f726da1ad41348ceaa5a8d7ff137878fb8f73",
        ROOT
        / "data"
        / "ontario"
        / "court-form-text-overrides"
        / "rcp-e-75-1a-feb21.txt",
    ),
    (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/"
        "civil/75_01C/rcp-e-75-1c-feb21.doc"
    ): (
        "c7a5a7bde6da61194070aaf44b436823d0268fe6d3f2b73b39ca284c6afb9f59",
        ROOT
        / "data"
        / "ontario"
        / "court-form-text-overrides"
        / "rcp-e-75-1c-feb21.txt",
    ),
    (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/"
        "civil/75_01D/rcp-e-75-1d-feb21.doc"
    ): (
        "c0510cc1891232488e29debe74e8c8dff741566e6fc5756f9283803614e455ee",
        ROOT
        / "data"
        / "ontario"
        / "court-form-text-overrides"
        / "rcp-e-75-1d-feb21.txt",
    ),
}
_ADDITIONAL_LEGACY_DOCUMENTS = (
    (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/jury/2/juries-form-2-rev0418-web.doc",
        "2a300b9ebce20597604d7d799108918e0ff04192b405d161232de08968445006",
    ),
    (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/jury/4/juries-form-4-en-jan2023-web.doc",
        "a1edf87fd3b7050844ff913a9e496c6c6b51227bf3efeab541c39a460e87b52d",
    ),
    (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/jury/7/juries-form-7-rev1221-en.doc",
        "26bdc3fd132c1c92e3bbeeaac6dc2478cb26096f1447a57d7aa7527e5332db91",
    ),
    (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/jury/8/juries-form-8-rev1221-en.doc",
        "69403284cb5bce168c3c39ee31f6eba8b98430ea3ec09323dd061ae51ac44736",
    ),
    (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/civil/rr3007/rr-3007-0821-fil-en.doc",
        "2b42349da955e3c55c0ebc55ce5af548da2ba73067313749d7315ccefb21a27f",
    ),
    (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/civil/rr3008/rr-3008-0821-fil-en.doc",
        "fcb1014406cb63abef8e106ae427783674206a2f288dafb189cc9b5b77152872",
    ),
    (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/civil/manmed/application-form-sept02-en.doc",
        "99986ab05855f67835906d76a91803ef94a92b9b43486162d9a2d2b28ff96553",
    ),
    *tuple(
        (
            "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/"
            f"prhta/{number}/prhta-form-{number}-jun2021-en.doc",
            digest,
        )
        for number, digest in (
            (1, "d26068766572e498acb6f207be4aea5ed0dbfbd136c230fe1e9f3cbbffe1067a"),
            (2, "a1c4e9be899c328ec9084baaffec6dc53250ccfb06b8d9f21bf54c42f725b648"),
            (3, "9ce2b57953b25a60c21b4f8dc0fb5bc0ca94f9d2ac2a8acd69bc24c15f8d762a"),
            (4, "05441ff3fa8a4d23c26a7dd7f0a39aedd8d236c5a2b3b2e66ecf7562947691f6"),
            (5, "0665037bac0cb130b2d39c6dd0aabf9e943d224312452d0359f4f7aa98d8c528"),
            (6, "eb926c06f59475c02220f2f3d2ae90cb580cd3fb3511f3e594393bf2a254769d"),
            (7, "7aec541fd096408028aeab815a94fd2e082b85b869940617fa2dbadcdb46a0a5"),
            (8, "500d98ff4702c2e4572704b982c6c86ec7123c815540c7628da2a657551922a2"),
            (9, "94565db78cdf5989530b96cdf621dc0a73378a28480354e03bd79e87d0d446e8"),
            (10, "b4dded1d879679ece7cf324f2cda0d66936dd1d88022d0e70567bdef5e57731e"),
            (11, "b1321b7a0a5c3d1c01cb629955c2310f56d6efd69a35cedec0eed6b3e9d5af9f"),
        )
    ),
)
_ADDITIONAL_LEGACY_TEXT_OVERRIDES = {
    url: (
        raw_sha256,
        ROOT
        / "data"
        / "ontario"
        / "court-form-text-overrides"
        / f"{Path(url.rpartition('/')[2]).stem}.txt",
    )
    for url, raw_sha256 in _ADDITIONAL_LEGACY_DOCUMENTS
}
_ADDITIONAL_LEGACY_TEXT_OVERRIDES[
    "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/"
    "civil/succession/3053e_v2.pdf"
] = (
    "df74614a1b6320de2e829149f910beab4e36080109404a7fa38ec412c2bb180d",
    ROOT / "data" / "ontario" / "court-form-text-overrides" / "3053e_v2.txt",
)
_CRIMINAL_LEGACY_DOCUMENTS = (
    (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/ocj/"
        "cor-ocj-1-rev0412b.doc",
        "c7bd4abae77c3d9be0134b065c739d3f33f16f9bdceaf95ac7d48252cd87103a",
    ),
    (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/ocj/"
        "cor-ocj-2-rev0412b.doc",
        "8aa663addddf2f12cb4bc797c50bfc1cd344e1f7272fd3de6ed9df4c08de3b71",
    ),
    (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/ocj/"
        "cor-ocj-3-rev0412b.doc",
        "f9a7190e699def06af9633a3554777e45760563b53f9056072430b8c180039b4",
    ),
    (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/ocj/"
        "cao_650.01_csd_rev0906_fil.doc",
        "158e65d2a964a3cb46d266d811f1c5d271a77dc971f98f0ea3535988f3a85198",
    ),
    (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/scjcpr/"
        "form04/csr-4-rev1113-fil-en.doc",
        "0643cd7186d3853e673a9da83b47ad26ee6cac6cbd2fd8b1b34b1bdc9bf90d5d",
    ),
    (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/scjcpr/"
        "form18/csr-650-01-rev0820-fil-en.doc",
        "2e49a8ad14da40dbbfe50e2395b41f02b11e3028397fde109340691d1f65ec38",
    ),
    (
        "https://ontariocourtforms.on.ca/static/media/uploads/courtforms/scjcpr/"
        "form20/csr-20-rev1113-fil-en.doc",
        "07c2a659ad9c7f9737a53bacd1fb65722c5d8ca32a724b212598828173de3b82",
    ),
)
_CRIMINAL_LEGACY_TEXT_OVERRIDES = {
    url: (
        raw_sha256,
        ROOT
        / "data"
        / "ontario"
        / "court-form-text-overrides"
        / f"{Path(url.rpartition('/')[2]).stem}.txt",
    )
    for url, raw_sha256 in _CRIMINAL_LEGACY_DOCUMENTS
}


@dataclass(frozen=True, slots=True)
class _CatalogSpec:
    key: str
    url: str
    expected_rows: int
    authority_id: str
    provision_prefix: str
    output_path: str
    title: str
    citation: str
    governing_authority_id: str
    issue_id: str
    has_manual_versions: bool = False
    numbered_issue_prefix: str | None = None
    fallback_pinpoint: str | None = None
    fallback_form_numbers: tuple[str, ...] = ()
    excluded_form_numbers: tuple[str, ...] = ()
    infer_rule_from_form_number: bool = True
    foreign_form_qualifiers: tuple[str, ...] = ()
    use_title_form_number: bool = False
    languages: tuple[str, ...] = ("English",)
    untabled_page_title: str | None = None
    untabled_form_title: str | None = None
    linked_form: _LinkedFormSpec | None = None
    listed_forms: _ListedFormsSpec | None = None
    source_note: str | None = None


@dataclass(frozen=True, slots=True)
class _LinkedFormSpec:
    expected_page_title: str
    expected_section_title: str
    expected_effective_note: str
    row: CourtFormRow


@dataclass(frozen=True, slots=True)
class _ListedFormsSpec:
    expected_page_title: str
    forms: tuple[_ListedFormSpec, ...]


@dataclass(frozen=True, slots=True)
class _ListedFormSpec:
    row: CourtFormRow
    rule_ref: tuple[str, str]


def _listed_form(
    number: str,
    title: str,
    *downloads: CourtFormDownload,
    rule_ref: tuple[str, str],
    listing_note: str | None = None,
) -> _ListedFormSpec:
    return _ListedFormSpec(
        row=CourtFormRow(
            number=number,
            title=title,
            version_date=None,
            effective_date=None,
            effective_until=None,
            effective_note="Not stated at the official source",
            downloads=downloads,
            future=False,
            listing_note=listing_note,
        ),
        rule_ref=rule_ref,
    )


def _manual_ref(
    authority_id: str,
    *pinpoint: str,
) -> tuple[str, str]:
    return authority_id, " — ".join(pinpoint)


@dataclass(frozen=True, slots=True)
class _Catalog:
    spec: _CatalogSpec
    snapshot: SourceSnapshot
    rows: tuple[CourtFormRow, ...]
    documents: tuple[BinarySourceSnapshot, ...]
    extractions: tuple[ExtractedCourtForm, ...]


@dataclass(frozen=True, slots=True)
class _Profile:
    source_root: Path
    catalogs: tuple[_CatalogSpec, ...]
    generated_form_path: str
    manifest_path: str
    legacy_text_overrides: dict[str, tuple[str, Path]]
    reference_profile: Path | None = None


_CIVIL_CATALOGS = (
    _CatalogSpec(
        key="rules-civil",
        url=RCP_FORMS_URL,
        expected_rows=188,
        authority_id="authority.ontario-rules-civil-form-content",
        provision_prefix="provision.ontario-rules-civil-form-content",
        output_path="authorities/rules-of-civil-procedure-form-content.yaml",
        title="Rules of Civil Procedure official form text",
        citation="Ontario Court Services, Rules of Civil Procedure Forms",
        governing_authority_id="authority.rules-of-civil-procedure",
        issue_id="issue.rules-of-civil-procedure-forms",
        has_manual_versions=True,
    ),
    _CatalogSpec(
        key="rules-civil-estates",
        url=ESTATE_FORMS_URL,
        expected_rows=54,
        authority_id="authority.ontario-rules-civil-estate-form-content",
        provision_prefix="provision.ontario-rules-civil-estate-form-content",
        output_path="authorities/rules-of-civil-procedure-estate-form-content.yaml",
        title="Rules of Civil Procedure official estate form text",
        citation=("Ontario Court Services, Estate Forms under Rules 74, 74.1 and 75"),
        governing_authority_id="authority.rules-of-civil-procedure",
        issue_id="issue.rules-of-civil-procedure-estate-forms",
    ),
    _CatalogSpec(
        key="small-claims",
        url=SMALL_CLAIMS_FORMS_URL,
        expected_rows=46,
        authority_id="authority.ontario-small-claims-form-content",
        provision_prefix="provision.ontario-small-claims-form-content",
        output_path="authorities/small-claims-court-form-content.yaml",
        title="Rules of the Small Claims Court official form text",
        citation="Ontario Court Services, Small Claims Court Forms",
        governing_authority_id="authority.oreg-258-98-small-claims-court-rules",
        issue_id="issue.small-claims-court-forms",
    ),
)
_FAMILY_CATALOGS = (
    _CatalogSpec(
        key="family-law",
        url=FAMILY_FORMS_URL,
        expected_rows=140,
        authority_id="authority.ontario-family-law-form-content",
        provision_prefix="provision.ontario-family-law-form-content",
        output_path="authorities/family-law-rules-form-content.yaml",
        title="Family Law Rules official form text",
        citation="Ontario Court Services, Family Law Rules Forms",
        governing_authority_id="authority.family-law-rules",
        issue_id="issue.family-law-rules-forms",
        numbered_issue_prefix="issue.family-rule-",
    ),
)
_SHARED_CATALOGS = (
    _CatalogSpec(
        key="juries",
        url="https://ontariocourtforms.on.ca/en/juries-act-forms/",
        expected_rows=9,
        authority_id="authority.ontario-juries-form-content",
        provision_prefix="provision.ontario-juries-form-content",
        output_path="authorities/juries-form-content.yaml",
        title="Juries Act official form text",
        citation="Ontario Court Services, Juries Act forms",
        governing_authority_id="authority.rro-1990-reg-680-juries-general",
        issue_id="issue.ontario-shared-court-forms",
        fallback_pinpoint="Juries Act forms",
    ),
    _CatalogSpec(
        key="evidence-certificates",
        url="https://ontariocourtforms.on.ca/en/evidence-act-forms/",
        expected_rows=3,
        authority_id="authority.ontario-evidence-certificate-form-content",
        provision_prefix="provision.ontario-evidence-certificate-form-content",
        output_path="authorities/evidence-certificate-form-content.yaml",
        title="Evidence Act official certificate form text",
        citation="Ontario Court Services, Evidence Act forms",
        governing_authority_id=("authority.oreg-158-03-recordings-and-transcripts"),
        issue_id="issue.ontario-shared-court-forms",
        fallback_pinpoint="O. Reg. 158/03 forms",
    ),
    _CatalogSpec(
        key="bilingual-proceedings",
        url="https://ontariocourtforms.on.ca/en/french-language-services-forms/",
        expected_rows=2,
        authority_id="authority.ontario-bilingual-proceeding-form-content",
        provision_prefix="provision.ontario-bilingual-proceeding-form-content",
        output_path="authorities/bilingual-proceeding-form-content.yaml",
        title="Ontario bilingual-proceeding official form text",
        citation="Ontario Court Services, French Language Services forms",
        governing_authority_id="authority.oreg-53-01-bilingual-proceedings",
        issue_id="issue.ontario-shared-court-forms",
        fallback_pinpoint="O. Reg. 53/01 forms",
    ),
    _CatalogSpec(
        key="superior-court-documents",
        url=(
            "https://ontariocourtforms.on.ca/en/"
            "other-documents-related-to-the-superior-court-of-justice/"
        ),
        expected_rows=2,
        authority_id="authority.ontario-superior-court-document-content",
        provision_prefix="provision.ontario-superior-court-document-content",
        output_path="authorities/superior-court-document-content.yaml",
        title="Superior Court of Justice official document text",
        citation="Ontario Court Services, Superior Court of Justice documents",
        governing_authority_id="authority.ontario-superior-court-document-content",
        issue_id="issue.ontario-shared-court-forms",
        fallback_pinpoint="Superior Court of Justice documents",
    ),
    _CatalogSpec(
        key="access-to-exhibits",
        url="https://ontariocourtforms.on.ca/en/access-to-exhibits-1/",
        expected_rows=1,
        authority_id="authority.ontario-access-to-exhibits-form-content",
        provision_prefix="provision.ontario-access-to-exhibits-form-content",
        output_path="authorities/access-to-exhibits-form-content.yaml",
        title="Ontario access-to-exhibits official request-form text",
        citation="Ontario Court Services, Access to Exhibits",
        governing_authority_id="authority.ontario-access-to-exhibits-form-content",
        issue_id="issue.ontario-shared-court-forms",
        fallback_pinpoint="Access to exhibits",
        untabled_page_title="Access to Exhibits",
        untabled_form_title="Request Form - Access to Exhibits",
    ),
)
_CIVIL_SHARED_CATALOGS = (
    _CatalogSpec(
        key="fee-waiver",
        url=("https://ontariocourtforms.on.ca/en/court-fee-waiver-guide-and-forms/"),
        expected_rows=6,
        authority_id="authority.ontario-fee-waiver-form-content",
        provision_prefix="provision.ontario-fee-waiver-form-content",
        output_path="authorities/fee-waiver-form-content.yaml",
        title="Ontario court fee-waiver official form text",
        citation="Ontario Court Services, Court Fee Waiver Forms",
        governing_authority_id="authority.oreg-2-05-fee-waiver",
        issue_id="issue.ontario-civil-shared-court-forms",
        fallback_pinpoint="O. Reg. 2/05 forms",
    ),
)
_SPECIALIST_CATALOGS = (
    _CatalogSpec(
        key="solicitors-assessment",
        url=(
            "https://ontariocourtforms.on.ca/en/"
            "solicitors-act-assessment-forms-non-prescribed/"
        ),
        expected_rows=8,
        authority_id="authority.ontario-solicitors-assessment-form-content",
        provision_prefix="provision.ontario-solicitors-assessment-form-content",
        output_path="authorities/solicitors-assessment-form-content.yaml",
        title="Solicitors Act assessment official form text",
        citation="Ontario Court Services, Solicitors Act assessment forms",
        governing_authority_id="authority.solicitors-act",
        issue_id="issue.ontario-civil-specialist-forms",
        fallback_pinpoint="Solicitors Act assessment forms",
    ),
    _CatalogSpec(
        key="construction",
        url="https://ontariocourtforms.on.ca/en/construction-lien-act-forms/",
        expected_rows=39,
        authority_id="authority.ontario-construction-form-content",
        provision_prefix="provision.ontario-construction-form-content",
        output_path="authorities/construction-form-content.yaml",
        title="Construction Act official form text",
        citation="Ontario Court Services, Construction Act forms",
        governing_authority_id="authority.oreg-303-18-construction-forms",
        issue_id="issue.ontario-civil-specialist-forms",
        fallback_pinpoint="O. Reg. 303/18 forms",
    ),
    _CatalogSpec(
        key="succession",
        url=("https://ontariocourtforms.on.ca/en/succession-law-reform-act-forms/"),
        expected_rows=1,
        authority_id="authority.ontario-succession-form-content",
        provision_prefix="provision.ontario-succession-form-content",
        output_path="authorities/succession-form-content.yaml",
        title="Succession Law Reform Act official form text",
        citation="Ontario Court Services, Succession Law Reform Act forms",
        governing_authority_id="authority.succession-law-reform-act",
        issue_id="issue.ontario-civil-specialist-forms",
        fallback_pinpoint="Succession Law Reform Act forms",
    ),
    _CatalogSpec(
        key="small-claims-documents",
        url=("https://ontariocourtforms.on.ca/en/other-documents-related-to-scc/"),
        expected_rows=4,
        authority_id="authority.ontario-small-claims-document-content",
        provision_prefix="provision.ontario-small-claims-document-content",
        output_path="authorities/small-claims-document-content.yaml",
        title="Small Claims Court official related document text",
        citation="Ontario Court Services, Small Claims Court related documents",
        governing_authority_id=("authority.oreg-258-98-small-claims-court-rules"),
        issue_id="issue.ontario-civil-specialist-forms",
        fallback_pinpoint="Small Claims Court related documents",
        excluded_form_numbers=("1", "2"),
    ),
    _CatalogSpec(
        key="civil-procedure-documents",
        url=(
            "https://ontariocourtforms.on.ca/en/"
            "other-documents-related-to-the-rules-of-civil-procedure-1/"
        ),
        expected_rows=3,
        authority_id="authority.ontario-civil-procedure-document-content",
        provision_prefix="provision.ontario-civil-procedure-document-content",
        output_path="authorities/civil-procedure-document-content.yaml",
        title="Rules of Civil Procedure official related document text",
        citation=("Ontario Court Services, Rules of Civil Procedure related documents"),
        governing_authority_id="authority.rules-of-civil-procedure",
        issue_id="issue.ontario-civil-specialist-forms",
        fallback_pinpoint="Rules of Civil Procedure related documents",
    ),
    _CatalogSpec(
        key="human-trafficking",
        url=(
            "https://ontariocourtforms.on.ca/en/prevention-of-and-remedies-for-"
            "human-trafficking-act-2017-forms/"
        ),
        expected_rows=11,
        authority_id="authority.ontario-human-trafficking-form-content",
        provision_prefix="provision.ontario-human-trafficking-form-content",
        output_path="authorities/human-trafficking-form-content.yaml",
        title="Human-trafficking restraining-order official form text",
        citation="Ontario Court Services, Human Trafficking Act forms",
        governing_authority_id=("authority.oreg-346-18-human-trafficking-applications"),
        issue_id="issue.ontario-civil-specialist-forms",
        fallback_pinpoint="O. Reg. 346/18 forms",
    ),
    _CatalogSpec(
        key="mortgages",
        url="https://ontariocourtforms.on.ca/en/mortgage-act-forms/",
        expected_rows=1,
        authority_id="authority.ontario-mortgages-form-content",
        provision_prefix="provision.ontario-mortgages-form-content",
        output_path="authorities/mortgages-form-content.yaml",
        title="Mortgages Act official form text",
        citation="Ontario Court Services, Mortgages Act Forms",
        governing_authority_id="authority.oreg-814-21-mortgages-forms",
        issue_id="issue.ontario-civil-specialist-forms",
        fallback_pinpoint="O. Reg. 814/21 forms",
    ),
    _CatalogSpec(
        key="estates-administration",
        url=("https://ontariocourtforms.on.ca/en/estates-administration-act-forms/"),
        expected_rows=3,
        authority_id="authority.ontario-estates-administration-form-content",
        provision_prefix="provision.ontario-estates-administration-form-content",
        output_path="authorities/estates-administration-form-content.yaml",
        title="Estates Administration Act official form text",
        citation="Ontario Court Services, Estates Administration Act Forms",
        governing_authority_id=("authority.oreg-811-21-estates-administration-forms"),
        issue_id="issue.ontario-civil-specialist-forms",
        fallback_pinpoint="O. Reg. 811/21 forms",
    ),
    _CatalogSpec(
        key="interprovincial-summonses",
        url=("https://ontariocourtforms.on.ca/en/interprovincial-summonses-act-forms/"),
        expected_rows=1,
        authority_id="authority.ontario-interprovincial-summons-form-content",
        provision_prefix="provision.ontario-interprovincial-summons-form-content",
        output_path="authorities/interprovincial-summons-form-content.yaml",
        title="Interprovincial Summonses Act official form text",
        citation="Ontario Court Services, Interprovincial Summonses Act Forms",
        governing_authority_id=(
            "authority.oreg-813-21-interprovincial-summonses-forms"
        ),
        issue_id="issue.ontario-civil-specialist-forms",
        fallback_pinpoint="O. Reg. 813/21 forms",
    ),
)
_CRIMINAL_CATALOGS = (
    _CatalogSpec(
        key="ocj-criminal",
        url=OCJ_CRIMINAL_FORMS_URL,
        expected_rows=4,
        authority_id="authority.ontario-ocj-criminal-form-content",
        provision_prefix="provision.ontario-ocj-criminal-form-content",
        output_path="authorities/ocj-criminal-form-content.yaml",
        title="Ontario Court of Justice criminal-rules official form text",
        citation="Ontario Court Services, OCJ Criminal Rules forms",
        governing_authority_id="authority.ocj-criminal-rules",
        issue_id="issue.ocj-criminal-forms",
        fallback_pinpoint="rule 1.4",
        fallback_form_numbers=("CAO-650.01",),
        infer_rule_from_form_number=False,
        use_title_form_number=True,
        languages=("English", "French"),
        source_note=(
            "Version dates follow the official catalogue. Current files with "
            "older catalogue dates use 'His Majesty'; document digests identify "
            "the reviewed bytes."
        ),
    ),
    _CatalogSpec(
        key="scj-criminal",
        url=SCJ_CRIMINAL_FORMS_URL,
        expected_rows=31,
        authority_id="authority.ontario-scj-criminal-form-content",
        provision_prefix="provision.ontario-scj-criminal-form-content",
        output_path="authorities/scj-criminal-form-content.yaml",
        title="Superior Court of Justice criminal-rules official form text",
        citation="Ontario Court Services, SCJ Criminal Proceedings Rules forms",
        governing_authority_id="authority.scj-criminal-rules",
        issue_id="issue.scj-criminal-forms",
        excluded_form_numbers=("17 & 18A1",),
        infer_rule_from_form_number=False,
        foreign_form_qualifiers=("Criminal Appeal Rules",),
        source_note=(
            "Version dates follow the official catalogue. Current files with "
            "older catalogue dates use 'His Majesty'; document digests identify "
            "the reviewed bytes."
        ),
    ),
    _CatalogSpec(
        key="scj-criminal-jpt",
        url=SCJ_CRIMINAL_PAGE_URL,
        expected_rows=1,
        authority_id="authority.ontario-scj-criminal-jpt-form-content",
        provision_prefix="provision.ontario-scj-criminal-jpt-form-content",
        output_path="authorities/scj-criminal-jpt-form-content.yaml",
        title="SCJ criminal pre-trial conference official form text",
        citation="Superior Court of Justice, Criminal Rules & Forms",
        governing_authority_id="authority.scj-criminal-rules",
        issue_id="issue.scj-criminal-forms",
        infer_rule_from_form_number=False,
        linked_form=_LinkedFormSpec(
            expected_page_title="Rules & Forms – Criminal",
            expected_section_title="JPT Form: Pre-Trial Conference Form",
            expected_effective_note=(
                "Effective May 27, 2024 (updated October 10, 2024)."
            ),
            row=CourtFormRow(
                number="17 & 18A1",
                title="Combined Form 17 and Form 18-A1 (province wide)",
                version_date=date(2024, 5, 27),
                effective_date=date(2024, 5, 27),
                effective_until=None,
                effective_note=("Effective May 27, 2024 (updated October 10, 2024)."),
                downloads=(CourtFormDownload("PDF", SCJ_JPT_URL),),
                future=False,
            ),
        ),
        source_note=(
            "The Court Services catalogue lists May 27, 2024 as both the version "
            "and effective date; the SCJ download page separately says the form "
            "was updated October 10, 2024."
        ),
    ),
    _CatalogSpec(
        key="scj-publication-ban",
        url=SCJ_PUBLICATION_BAN_PAGE_URL,
        expected_rows=2,
        authority_id="authority.ontario-scj-publication-ban-form-content",
        provision_prefix="provision.ontario-scj-publication-ban-form-content",
        output_path="authorities/scj-publication-ban-form-content.yaml",
        title="SCJ publication-ban notice official form text",
        citation="Superior Court of Justice, Publication Bans & Media Notification",
        governing_authority_id="authority.scj-criminal-practice-direction",
        issue_id="issue.scj-criminal-forms",
        infer_rule_from_form_number=False,
        listed_forms=_ListedFormsSpec(
            expected_page_title="Publication Bans & Media Notification",
            forms=(
                _listed_form(
                    "Unnumbered",
                    "Notice of Request for Publication Ban",
                    CourtFormDownload("HTML", SCJ_PUBLICATION_BAN_FORM_URL),
                    rule_ref=_manual_ref(
                        "authority.scj-criminal-practice-direction",
                        "Consolidated Provincial Practice Direction for Criminal Proceedings",
                        "Part IX: General Provisions",
                        "D. Publication Bans",
                        "3. Notification of the Media",
                    ),
                ),
                _listed_form(
                    "Media subscriber request",
                    "Media Notification List",
                    CourtFormDownload("HTML", SCJ_MEDIA_SUBSCRIBER_FORM_URL),
                    rule_ref=_manual_ref(
                        "authority.scj-criminal-practice-direction",
                        "Consolidated Provincial Practice Direction for Criminal Proceedings",
                        "Part IX: General Provisions",
                        "D. Publication Bans",
                        "3. Notification of the Media",
                    ),
                ),
            ),
        ),
        source_note=(
            "Current live SCJ notice and media-subscriber forms; the official "
            "page states no version dates."
        ),
    ),
    _CatalogSpec(
        key="ocj-toronto-first-appearance-checklist",
        url=OCJ_TORONTO_SELF_REPRESENTED_PAGE_URL,
        expected_rows=1,
        authority_id="authority.ocj-toronto-first-appearance-checklist-content",
        provision_prefix="provision.ocj-toronto-first-appearance-checklist-content",
        output_path="authorities/ocj-toronto-first-appearance-checklist-content.yaml",
        title="Toronto Self-Represented Court first-appearance checklist text",
        citation=(
            "Ontario Court of Justice, Toronto Self-Represented Court First "
            "Appearance Checklist"
        ),
        governing_authority_id="authority.ocj-toronto-self-represented-court",
        issue_id="issue.ocj-criminal-operational-forms",
        infer_rule_from_form_number=False,
        listed_forms=_ListedFormsSpec(
            expected_page_title=(
                "Self-Represented Person’s Court – Toronto Pilot Practice Direction"
            ),
            forms=(
                _listed_form(
                    "Toronto first appearance checklist",
                    "Toronto Self-Represented Court First Appearance Checklist",
                    CourtFormDownload(
                        "Microsoft Word",
                        OCJ_TORONTO_FIRST_APPEARANCE_CHECKLIST_URL,
                    ),
                    rule_ref=_manual_ref(
                        "authority.ocj-toronto-self-represented-court",
                        (
                            "Self-Represented Person’s Court – Toronto Pilot "
                            "Practice Direction"
                        ),
                        "Overview",
                        "part 4",
                    ),
                ),
            ),
        ),
        source_note=(
            "The official page links the current checklist without stating a "
            "version date."
        ),
    ),
    _CatalogSpec(
        key="ocj-oshawa-first-appearance-checklist",
        url=OCJ_OSHAWA_STREAMLINED_PAGE_URL,
        expected_rows=1,
        authority_id="authority.ocj-oshawa-first-appearance-checklist-content",
        provision_prefix="provision.ocj-oshawa-first-appearance-checklist-content",
        output_path="authorities/ocj-oshawa-first-appearance-checklist-content.yaml",
        title="Oshawa first-appearance checklist text",
        citation="Ontario Court of Justice, First Appearance Checklist (Oshawa)",
        governing_authority_id="authority.ocj-oshawa-streamlined-case-management",
        issue_id="issue.ocj-criminal-operational-forms",
        infer_rule_from_form_number=False,
        listed_forms=_ListedFormsSpec(
            expected_page_title=(
                "Oshawa Courthouse Streamlined Case Management Pilot Project Protocol"
            ),
            forms=(
                _listed_form(
                    "Oshawa first appearance checklist",
                    "First Appearance Checklist",
                    CourtFormDownload(
                        "Microsoft Word",
                        OCJ_OSHAWA_FIRST_APPEARANCE_CHECKLIST_URL,
                    ),
                    rule_ref=_manual_ref(
                        "authority.ocj-oshawa-streamlined-case-management",
                        (
                            "Oshawa Courthouse Streamlined Case Management Pilot "
                            "Project Protocol"
                        ),
                        "4. Streamlined Case Management Process for Self-Represented Accused",
                        "Third Appearance:",
                    ),
                ),
            ),
        ),
        source_note=(
            "The official page links the current checklist without stating a "
            "version date."
        ),
    ),
    _CatalogSpec(
        key="coa-criminal-appeal",
        url=COA_CRIMINAL_APPEAL_FORMS_URL,
        expected_rows=22,
        authority_id="authority.ontario-coa-criminal-appeal-form-content",
        provision_prefix=("provision.ontario-coa-criminal-appeal-form-content"),
        output_path="authorities/coa-criminal-appeal-form-content.yaml",
        title="Court of Appeal criminal-rules official form text",
        citation="Ontario Court Services, Criminal Appeal Rules forms",
        governing_authority_id="authority.coa-criminal-appeal-rules",
        issue_id="issue.coa-criminal-appeal-forms",
        infer_rule_from_form_number=False,
    ),
    _CatalogSpec(
        key="coa-criminal-practice",
        url=COA_PRACTICE_INDEX_URL,
        expected_rows=4,
        authority_id=("authority.ontario-coa-criminal-practice-form-content"),
        provision_prefix=("provision.ontario-coa-criminal-practice-form-content"),
        output_path="authorities/coa-criminal-practice-form-content.yaml",
        title="Court of Appeal current criminal-practice form text",
        citation=("Court of Appeal for Ontario, criminal-practice forms and addenda"),
        governing_authority_id="authority.coa-general-practice-direction",
        issue_id="issue.coa-criminal-appeal-forms",
        infer_rule_from_form_number=False,
        listed_forms=_ListedFormsSpec(
            expected_page_title="Practice Directions, Rules and Forms",
            forms=(
                _listed_form(
                    "Schedule A",
                    (
                        "Appeal Management Form Re Allegations of Incompetence "
                        "of Trial Counsel in Criminal Cases"
                    ),
                    CourtFormDownload(
                        "Microsoft Word",
                        COA_APPEAL_MANAGEMENT_WORD_URL,
                    ),
                    CourtFormDownload("PDF", COA_APPEAL_MANAGEMENT_PDF_URL),
                    rule_ref=_manual_ref(
                        "authority.coa-criminal-appeal-practice-direction",
                        "Practice Direction Concerning Criminal Appeals at the Court of Appeal for Ontario",
                        "15. ALLEGATIONS OF INEFFECTIVE ASSISTANCE OF COUNSEL",
                        "part 2",
                    ),
                ),
                _listed_form(
                    "Counsel slip",
                    "Counsel Slip and Hearing Information Form",
                    CourtFormDownload("Microsoft Word", COA_COUNSEL_SLIP_URL),
                    rule_ref=_manual_ref(
                        "authority.coa-general-practice-direction",
                        "General Practice Direction Regarding All Proceedings in the Court of Appeal",
                        "III. Scheduling and Conduct of Hearings",
                        "C. Counsel Slip and Hearing Information Form",
                    ),
                    listing_note="April 2026",
                ),
                _listed_form(
                    "Inmate appeal addendum",
                    "Addendum to Notice of Appeal – Inmate Appeals Only",
                    CourtFormDownload(
                        "PDF",
                        COA_INMATE_APPEAL_ADDENDUM_URL,
                    ),
                    rule_ref=_manual_ref(
                        "authority.coa-general-practice-direction",
                        "General Practice Direction Regarding All Proceedings in the Court of Appeal",
                        "II. Service and Filing of Documents",
                        "B. Requirements for Electronic Materials",
                        "(i) Inmate Notices of Appeal",
                    ),
                    listing_note="May 2025",
                ),
                _listed_form(
                    "Inmate abandonment addendum",
                    "Addendum to Notice of Abandonment – Inmate Appeals Only",
                    CourtFormDownload(
                        "PDF",
                        COA_INMATE_ABANDONMENT_ADDENDUM_URL,
                    ),
                    rule_ref=_manual_ref(
                        "authority.coa-general-practice-direction",
                        "General Practice Direction Regarding All Proceedings in the Court of Appeal",
                        "II. Service and Filing of Documents",
                        "B. Requirements for Electronic Materials",
                        "(k) Inmate Notices of Abandonment",
                    ),
                    listing_note="May 2025",
                ),
            ),
        ),
        source_note=(
            "Month-only labels are retained as official listing notes rather than "
            "converted into invented exact dates."
        ),
    ),
)
_PROFILES = {
    "civil": _Profile(
        source_root=DEFAULT_SOURCE_ROOT,
        catalogs=_CIVIL_CATALOGS,
        generated_form_path=GENERATED_FORM_PATH,
        manifest_path=MANIFEST_PATH,
        legacy_text_overrides=_LEGACY_TEXT_OVERRIDES,
    ),
    "family": _Profile(
        source_root=FAMILY_SOURCE_ROOT,
        catalogs=_FAMILY_CATALOGS,
        generated_form_path="forms/generated-family-law-forms.yaml",
        manifest_path="manifests/family-court-form-sources-v1.json",
        legacy_text_overrides={},
    ),
    "shared": _Profile(
        source_root=SHARED_SOURCE_ROOT,
        catalogs=_SHARED_CATALOGS,
        generated_form_path="forms/generated-shared-court-forms.yaml",
        manifest_path="manifests/shared-court-form-sources-v1.json",
        legacy_text_overrides=_ADDITIONAL_LEGACY_TEXT_OVERRIDES,
        reference_profile=CIVIL_PROFILE,
    ),
    "civil-shared": _Profile(
        source_root=CIVIL_SHARED_SOURCE_ROOT,
        catalogs=_CIVIL_SHARED_CATALOGS,
        generated_form_path="forms/generated-civil-shared-court-forms.yaml",
        manifest_path="manifests/civil-shared-court-form-sources-v1.json",
        legacy_text_overrides={},
        reference_profile=CIVIL_PROFILE,
    ),
    "civil-specialist": _Profile(
        source_root=SPECIALIST_SOURCE_ROOT,
        catalogs=_SPECIALIST_CATALOGS,
        generated_form_path="forms/generated-civil-specialist-forms.yaml",
        manifest_path="manifests/civil-specialist-form-sources-v1.json",
        legacy_text_overrides=_ADDITIONAL_LEGACY_TEXT_OVERRIDES,
        reference_profile=CIVIL_PROFILE,
    ),
    "criminal": _Profile(
        source_root=CRIMINAL_SOURCE_ROOT,
        catalogs=_CRIMINAL_CATALOGS,
        generated_form_path="forms/generated-criminal-forms.yaml",
        manifest_path="manifests/criminal-form-sources-v1.json",
        legacy_text_overrides=_CRIMINAL_LEGACY_TEXT_OVERRIDES,
        reference_profile=CRIMINAL_PROFILE,
    ),
}


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data: object) -> bool:
        return True


def _represent_string(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _represent_string)


def _yaml(value: object) -> bytes:
    return yaml.dump(
        value,
        Dumper=_Dumper,
        allow_unicode=True,
        sort_keys=False,
        width=100,
    ).encode("utf-8")


def _fetch_catalogs(
    profile: _Profile,
    *,
    max_workers: int,
) -> tuple[_Catalog, ...]:
    max_attempt_requests = max(
        _CATALOG_POLICY.max_attempts * (_CATALOG_POLICY.max_redirects + 1),
        _DOCUMENT_POLICY.max_attempts * (_DOCUMENT_POLICY.max_redirects + 1),
    )
    max_sources = len(profile.catalogs) + sum(
        spec.expected_rows for spec in profile.catalogs
    )
    budget = SourceFetchBudget(
        max_requests=max_sources * max_attempt_requests,
        max_bytes=512 * 1024 * 1024,
        timeout_seconds=900.0,
    )
    snapshots = tuple(
        fetch_https_source(spec.url, policy=_CATALOG_POLICY, budget=budget)
        for spec in profile.catalogs
    )
    parsed_rows_by_catalog = tuple(
        _catalog_rows(spec, snapshot)
        for spec, snapshot in zip(profile.catalogs, snapshots, strict=True)
    )
    mismatches = tuple(
        f"{spec.key}: expected {spec.expected_rows}, found {len(rows)}"
        for spec, rows in zip(profile.catalogs, parsed_rows_by_catalog, strict=True)
        if len(rows) != spec.expected_rows
    )
    if mismatches:
        raise RuntimeError(
            "court-form catalogue count changed; " + "; ".join(mismatches)
        )
    rows_by_catalog = tuple(
        tuple(row for row in rows if row.number not in spec.excluded_form_numbers)
        for spec, rows in zip(profile.catalogs, parsed_rows_by_catalog, strict=True)
    )

    selected = tuple(
        preferred_form_download(row.downloads)
        for rows in rows_by_catalog
        for row in rows
    )
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        documents = tuple(
            executor.map(
                lambda download: fetch_https_bytes(
                    download.url,
                    policy=_DOCUMENT_POLICY,
                    budget=budget,
                ),
                selected,
            )
        )
    extractions = tuple(
        _extract_document(
            download,
            document,
            legacy_text_overrides=profile.legacy_text_overrides,
        )
        for download, document in zip(selected, documents, strict=True)
    )

    catalogs: list[_Catalog] = []
    offset = 0
    for spec, snapshot, rows in zip(
        profile.catalogs,
        snapshots,
        rows_by_catalog,
        strict=True,
    ):
        end = offset + len(rows)
        catalogs.append(
            _Catalog(
                spec=spec,
                snapshot=snapshot,
                rows=rows,
                documents=documents[offset:end],
                extractions=extractions[offset:end],
            )
        )
        offset = end
    return tuple(catalogs)


def _catalog_rows(
    spec: _CatalogSpec,
    snapshot: SourceSnapshot,
) -> tuple[CourtFormRow, ...]:
    if spec.listed_forms is not None:
        listed = spec.listed_forms
        return parse_listed_court_form_page(
            snapshot.text,
            source_url=spec.url,
            expected_page_title=listed.expected_page_title,
            rows=tuple(form.row for form in listed.forms),
        )
    if spec.linked_form is not None:
        linked = spec.linked_form
        return parse_linked_court_form_page(
            snapshot.text,
            source_url=spec.url,
            expected_page_title=linked.expected_page_title,
            expected_section_title=linked.expected_section_title,
            expected_effective_note=linked.expected_effective_note,
            row=linked.row,
        )
    if spec.untabled_page_title is None and spec.untabled_form_title is None:
        return parse_court_form_catalog(
            snapshot.text,
            source_url=spec.url,
            allowed_missing_download_numbers=spec.excluded_form_numbers,
        )
    if spec.untabled_page_title is None or spec.untabled_form_title is None:
        raise ValueError(f"untabled court-form identity is incomplete: {spec.key}")
    return parse_untabled_court_form_page(
        snapshot.text,
        source_url=spec.url,
        expected_page_title=spec.untabled_page_title,
        expected_form_title=spec.untabled_form_title,
    )


def _extract_document(
    download: CourtFormDownload,
    document: BinarySourceSnapshot,
    *,
    legacy_text_overrides: dict[str, tuple[str, Path]],
) -> ExtractedCourtForm:
    url = download.url
    override = legacy_text_overrides.get(url)
    legacy_text = None
    if override is not None:
        expected_sha256, path = override
        if document.raw_sha256 != expected_sha256:
            raise ValueError(f"legacy form changed and requires review: {url}")
        legacy_text = path.read_text(encoding="utf-8")
    return extract_court_form(download, document.body, reviewed_text=legacy_text)


def _authority(
    catalog: _Catalog,
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> Authority:
    provisions: list[Provision] = []
    for row, extraction in zip(catalog.rows, catalog.extractions, strict=True):
        root_id = _content_root_id(catalog.spec, row)
        root_pinpoint = _content_root_pinpoint(row)
        root_text = _root_text(row, extraction)
        common = {
            "authority_id": catalog.spec.authority_id,
            "official_locator": extraction.download.url,
            "as_of_date": reviewed_on,
            "verified_on": reviewed_on,
            "verification_status": verification_status,
            "official_source": extraction.download.url,
            "effective_on": row.effective_date,
            "effective_until": row.effective_until,
        }
        provisions.append(
            Provision.model_validate(
                {
                    **common,
                    "provision_id": root_id,
                    "pinpoint": root_pinpoint,
                    "heading": row.title,
                    "text": root_text,
                    "text_sha256": text_sha256(root_text),
                }
            )
        )
        for index, part in enumerate(_content_parts(extraction.items), start=1):
            provisions.append(
                Provision.model_validate(
                    {
                        **common,
                        "provision_id": f"{root_id}.part-{index:03d}",
                        "parent_provision_id": root_id,
                        "pinpoint": _content_part_pinpoint(row, index),
                        "text": part,
                        "text_sha256": text_sha256(part),
                    }
                )
            )
    return Authority.model_validate(
        {
            "authority_id": catalog.spec.authority_id,
            "provision_id_prefix": catalog.spec.provision_prefix,
            "authority_kind": AuthorityKind.COURT_FORM_INSTRUCTIONS,
            "title": catalog.spec.title,
            "citation": catalog.spec.citation,
            "official_url": catalog.spec.url,
            "provisions": provisions,
            "as_of_date": reviewed_on,
            "verified_on": reviewed_on,
            "verification_status": verification_status,
            "official_source": catalog.spec.url,
        }
    )


def _root_text(row: CourtFormRow, extraction: ExtractedCourtForm) -> str:
    status = (
        "Not yet effective at the official source."
        if row.future
        else "Officially listed version."
    )
    downloads = "; ".join(
        f"{download.format}: {download.url}" for download in row.downloads
    )
    listing_note = (
        f" Official listing note: {row.listing_note}."
        if row.listing_note is not None
        else ""
    )
    return (
        f"{_content_label(row)}. Version date: "
        f"{_version_label(row)}. Effective date: {row.effective_note}. "
        f"{status}{listing_note} Official downloads: {downloads}. Extracted from "
        f"{extraction.download.format}; source document SHA-256: "
        f"{extraction.source_sha256}; extracted text SHA-256: "
        f"{extraction.text_sha256}."
    )


def _generated_forms(
    catalogs: tuple[_Catalog, ...],
    release: CompiledRelease,
    *,
    source_root: Path,
    generated_form_path: str,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> tuple[Form, ...]:
    manual_main = _manual_main_form_versions(
        source_root,
        generated_form_path=generated_form_path,
    )
    forms: list[Form] = []
    for catalog in catalogs:
        governing_authority = next(
            authority
            for authority in release.authorities
            if authority.authority_id == catalog.spec.governing_authority_id
        )
        for row, extraction in zip(
            catalog.rows,
            catalog.extractions,
            strict=True,
        ):
            if (
                catalog.spec.has_manual_versions
                and row.version_date is not None
                and (row.number.casefold(), row.version_date) in manual_main
            ):
                continue
            rule_refs = _rule_refs(catalog.spec, row, governing_authority)
            content_parts = _content_parts(extraction.items)
            formats = tuple(dict.fromkeys(item.format for item in row.downloads))
            forms.append(
                Form.model_validate(
                    {
                        "form_id": _form_id(catalog.spec, row),
                        "form_number": _published_form_number(catalog.spec, row),
                        "title": row.title,
                        "official_download_url": extraction.download.url,
                        "revised_on": row.version_date,
                        "rule_refs": rule_refs,
                        "content_refs": tuple(
                            AuthorityAnchor(
                                authority_id=catalog.spec.authority_id,
                                provision_id=(
                                    f"{_content_root_id(catalog.spec, row)}."
                                    f"part-{index:03d}"
                                ),
                            )
                            for index in range(1, len(content_parts) + 1)
                        ),
                        "issue_ids": _form_issue_ids(
                            catalog.spec,
                            row,
                            release,
                        ),
                        "language_availability": catalog.spec.languages,
                        "available_formats": formats,
                        "effective_on": row.effective_date,
                        "effective_until": row.effective_until,
                        "as_of_date": reviewed_on,
                        "verified_on": reviewed_on,
                        "verification_status": verification_status,
                        "official_source": catalog.spec.url,
                    }
                )
            )
    return tuple(forms)


def _rule_refs(
    spec: _CatalogSpec,
    row: CourtFormRow,
    authority: Authority,
) -> tuple[AuthorityAnchor, ...]:
    if spec.listed_forms is not None:
        matches = tuple(
            form.rule_ref
            for form in spec.listed_forms.forms
            if form.row.number == row.number
        )
        if len(matches) != 1:
            raise ValueError(f"Form {row.number} has no unique listed Rule anchor")
        authority_id, pinpoint = matches[0]
        return (AuthorityAnchor(authority_id=authority_id, pinpoint=pinpoint),)
    aliases = {_normalized_form_label(row.number)}
    aliases.update(
        _normalized_form_label(label)
        for label in re.findall(
            r"\bForm\s+([0-9][0-9A-Za-z]*(?:[./-][0-9A-Za-z]+)*)",
            row.title,
            re.IGNORECASE,
        )
    )
    mentions = tuple(
        provision
        for provision in authority.provisions
        if provision.text is not None
        and aliases.intersection(
            _form_mentions(
                provision.text,
                foreign_qualifiers=spec.foreign_form_qualifiers,
            )
        )
    )
    parent_ids = {
        item.parent_provision_id
        for item in mentions
        if item.parent_provision_id is not None
    }
    leaves = tuple(item for item in mentions if item.provision_id not in parent_ids)
    rule_refs = tuple(
        AuthorityAnchor(
            authority_id=spec.governing_authority_id,
            provision_id=item.provision_id,
        )
        for item in leaves
    )
    if not rule_refs:
        if spec.fallback_pinpoint is not None and (
            not spec.fallback_form_numbers or row.number in spec.fallback_form_numbers
        ):
            return (
                AuthorityAnchor(
                    authority_id=spec.governing_authority_id,
                    pinpoint=spec.fallback_pinpoint,
                ),
            )
        if not spec.infer_rule_from_form_number:
            raise ValueError(f"Form {row.number} has no Rule anchor")
        available_rule_numbers = {
            provision.catalog.rule_number
            for provision in authority.provisions
            if provision.catalog is not None
        }
        rule_number = _form_rule_number(row.number)
        if available_rule_numbers and rule_number not in available_rule_numbers:
            raise ValueError(f"Form {row.number} has no Rule anchor")
        rule_refs = (
            AuthorityAnchor(
                authority_id=spec.governing_authority_id,
                pinpoint=f"Rule {rule_number}",
            ),
        )

    return rule_refs


def _form_mentions(
    value: str,
    *,
    foreign_qualifiers: tuple[str, ...] = (),
) -> frozenset[str]:
    label_pattern = re.compile(
        r"[0-9][0-9A-Za-z]*(?:[./-][0-9A-Za-z]+)*",
        re.IGNORECASE,
    )
    mentions: set[str] = set()
    for start in re.finditer(r"\bForms?\s+", value, re.IGNORECASE):
        cursor = start.end()
        while label := label_pattern.match(value, cursor):
            sentence_tail = re.split(r"[.;\n]", value[label.end() :], maxsplit=1)[0]
            if not any(
                qualifier.casefold() in sentence_tail.casefold()
                for qualifier in foreign_qualifiers
            ):
                mentions.add(_normalized_form_label(label.group()))
            cursor = label.end()
            parenthetical = re.match(r"\s+\([^)]*\)", value[cursor:])
            if parenthetical is not None:
                cursor += parenthetical.end()
            separator = re.match(
                r"\s*(?:(?:,\s*)?(?:and|or)|,)\s+",
                value[cursor:],
                re.IGNORECASE,
            )
            if separator is None:
                break
            cursor += separator.end()
    return frozenset(mentions)


def _normalized_form_label(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


def _content_parts(items: tuple[str, ...]) -> tuple[str, ...]:
    max_chars = max(
        2200,
        (sum(len(item) + 1 for item in items) + _MAX_CONTENT_REFS - 1)
        // _MAX_CONTENT_REFS,
    )
    parts = chunk_court_form_items(items, max_chars=max_chars)
    while len(parts) > _MAX_CONTENT_REFS:
        max_chars += max(1, max_chars // 10)
        parts = chunk_court_form_items(items, max_chars=max_chars)
    return parts


def _form_rule_candidates(number: str) -> tuple[str, ...]:
    numeric = re.search(r"\d+(?:\.\d+)*", number)
    if numeric is None:
        raise ValueError(f"Form {number} has no numeric Rule candidate")
    full = numeric.group()
    return tuple(dict.fromkeys((full, full.split(".", 1)[0])))


def _form_rule_number(number: str) -> str:
    numeric = re.search(r"\d+(?:\.\d+)*", number)
    if numeric is None:
        raise ValueError(f"Form {number} has no numeric Rule candidate")
    full = numeric.group()
    has_letter_suffix = numeric.end() < len(number) and number[numeric.end()].isalpha()
    return full if has_letter_suffix else full.split(".", 1)[0]


def _form_issue_ids(
    spec: _CatalogSpec,
    row: CourtFormRow,
    release: CompiledRelease,
) -> tuple[str, ...]:
    if spec.numbered_issue_prefix is None:
        return (spec.issue_id,)
    available = {issue.issue_id for issue in release.issues}
    for number in _form_rule_candidates(row.number):
        issue_id = f"{spec.numbered_issue_prefix}{number}"
        if issue_id in available:
            return (issue_id,)
    raise ValueError(f"Form {row.number} has no numbered issue room")


def _published_form_number(spec: _CatalogSpec, row: CourtFormRow) -> str:
    if _is_unnumbered(row):
        return "Unnumbered"
    if not spec.use_title_form_number:
        return row.number
    matched = re.search(r"\(Form\s+([^)]+)\)", row.title, re.IGNORECASE)
    if matched is None:
        return row.number
    return matched.group(1).strip()


def _is_unnumbered(row: CourtFormRow) -> bool:
    return row.number.casefold() in {"-", "unnumbered"}


def _content_label(row: CourtFormRow) -> str:
    return row.title if _is_unnumbered(row) else f"Form {row.number}: {row.title}"


def _content_root_pinpoint(row: CourtFormRow) -> str:
    prefix = row.title if _is_unnumbered(row) else f"Form {row.number} — {row.title}"
    return f"{prefix} — version {_version_label(row)}"


def _content_part_pinpoint(row: CourtFormRow, index: int) -> str:
    prefix = row.title if _is_unnumbered(row) else f"Form {row.number}"
    return f"{prefix}, extracted text part {index}"


def _manual_main_form_versions(
    source_root: Path,
    *,
    generated_form_path: str,
) -> frozenset[tuple[str, date]]:
    versions: set[tuple[str, date]] = set()
    for path in sorted((source_root / "forms").glob("*.yaml")):
        if path.name == Path(generated_form_path).name:
            continue
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            continue
        form = Form.model_validate(raw)
        if form.revised_on is not None:
            versions.add((form.form_number.casefold(), form.revised_on))
    return frozenset(versions)


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")


def _content_root_id(spec: _CatalogSpec, row: CourtFormRow) -> str:
    return f"{spec.provision_prefix}.{_row_slug(row)}-{_version_token(row)}"


def _form_id(spec: _CatalogSpec, row: CourtFormRow) -> str:
    return f"form.catalog-{spec.key}-{_row_slug(row)}-{_version_token(row)}"


def _row_slug(row: CourtFormRow) -> str:
    return _slug(row.number) or _slug(row.title)


def _version_label(row: CourtFormRow) -> str:
    return (
        row.version_date.isoformat() if row.version_date is not None else "not stated"
    )


def _version_token(row: CourtFormRow) -> str:
    return row.version_date.isoformat() if row.version_date is not None else "undated"


def _manifest(
    catalogs: tuple[_Catalog, ...],
    authorities: tuple[Authority, ...],
    forms: tuple[Form, ...],
    *,
    reviewed_on: date,
    verification_status: VerificationStatus,
    manual_form_versions: int,
    legacy_text_overrides: dict[str, tuple[str, Path]],
) -> bytes:
    sources = []
    for catalog in catalogs:
        documents = []
        for row, document, extraction in zip(
            catalog.rows,
            catalog.documents,
            catalog.extractions,
            strict=True,
        ):
            documents.append(
                {
                    "form_number": row.number,
                    "title": row.title,
                    "version_date": (
                        row.version_date.isoformat()
                        if row.version_date is not None
                        else None
                    ),
                    "effective_date": (
                        row.effective_date.isoformat()
                        if row.effective_date is not None
                        else None
                    ),
                    **(
                        {"effective_until": row.effective_until.isoformat()}
                        if row.effective_until is not None
                        else {}
                    ),
                    "effective_note": row.effective_note,
                    **(
                        {"listing_note": row.listing_note}
                        if row.listing_note is not None
                        else {}
                    ),
                    "requested_url": document.requested_url,
                    "redirect_urls": list(document.redirect_urls),
                    "final_url": document.final_url,
                    "content_type": document.content_type,
                    "raw_sha256": document.raw_sha256,
                    "raw_bytes": document.raw_byte_length,
                    "extracted_text_sha256": extraction.text_sha256,
                    "extracted_items": len(extraction.items),
                    "extraction_method": (
                        "reviewed legacy-text override"
                        if document.requested_url in legacy_text_overrides
                        else extraction.download.format
                    ),
                }
            )
        sources.append(
            {
                "key": catalog.spec.key,
                "catalog_url": catalog.spec.url,
                "catalog_sha256": catalog.snapshot.raw_sha256,
                "catalog_bytes": catalog.snapshot.raw_byte_length,
                "forms": len(catalog.rows),
                **(
                    {"source_note": catalog.spec.source_note}
                    if catalog.spec.source_note is not None
                    else {}
                ),
                "documents": documents,
            }
        )
    value = {
        "schema_version": "1",
        "reviewed_on": reviewed_on.isoformat(),
        "verification_status": verification_status.value,
        "sources": sources,
        "record_counts": {
            "catalogue_rows": sum(len(item.rows) for item in catalogs),
            "content_provisions": sum(
                len(authority.provisions) for authority in authorities
            ),
            "generated_forms": len(forms),
            "manual_form_versions": manual_form_versions,
        },
    }
    return canonical_bytes(value) + b"\n"


def _generated_files(
    catalogs: tuple[_Catalog, ...],
    *,
    profile: _Profile,
    source_root: Path,
    reviewed_on: date,
    verification_status: VerificationStatus,
) -> tuple[tuple[str, bytes], ...]:
    release = (
        compile_profile(profile.reference_profile)
        if profile.reference_profile is not None
        else compile_release(source_root)
    )
    authorities = tuple(
        _authority(
            catalog,
            reviewed_on=reviewed_on,
            verification_status=verification_status,
        )
        for catalog in catalogs
    )
    forms = _generated_forms(
        catalogs,
        release,
        source_root=source_root,
        generated_form_path=profile.generated_form_path,
        reviewed_on=reviewed_on,
        verification_status=verification_status,
    )
    files = [
        (
            catalog.spec.output_path,
            _yaml(authority.model_dump(mode="json", exclude_none=True)),
        )
        for catalog, authority in zip(catalogs, authorities, strict=True)
    ]
    files.append(
        (
            profile.generated_form_path,
            _yaml(
                [
                    form.model_dump(
                        mode="json",
                        exclude_none=True,
                        exclude={"required_items"},
                    )
                    for form in forms
                ]
            ),
        )
    )
    files.append(
        (
            profile.manifest_path,
            _manifest(
                catalogs,
                authorities,
                forms,
                reviewed_on=reviewed_on,
                verification_status=verification_status,
                manual_form_versions=len(
                    _manual_main_form_versions(
                        source_root,
                        generated_form_path=profile.generated_form_path,
                    )
                ),
                legacy_text_overrides=profile.legacy_text_overrides,
            ),
        )
    )
    return tuple(files)


def _differences(
    source_root: Path,
    generated: Iterable[tuple[str, bytes]],
) -> tuple[str, ...]:
    differences = []
    for relative, expected in generated:
        path = source_root / relative
        if not path.exists():
            differences.append(f"missing generated file: {relative}")
        elif path.read_bytes() != expected:
            differences.append(f"generated file differs: {relative}")
    return tuple(differences)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=tuple(_PROFILES), default="civil")
    parser.add_argument("--source-root", type=Path)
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

    profile = _PROFILES[arguments.profile]
    source_root = arguments.source_root or profile.source_root
    catalogs = _fetch_catalogs(profile, max_workers=arguments.max_workers)
    generated = _generated_files(
        catalogs,
        profile=profile,
        source_root=source_root,
        reviewed_on=arguments.verified_on,
        verification_status=VerificationStatus(arguments.verification_status),
    )
    if arguments.check:
        differences = _differences(source_root, generated)
        if differences:
            print("\n".join(differences), file=sys.stderr)
            return 1
    else:
        for relative, content in generated:
            path = source_root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    print(
        f"{sum(len(item.rows) for item in catalogs)} official form versions; "
        f"{sum(len(item.extractions) for item in catalogs)} documents extracted"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
