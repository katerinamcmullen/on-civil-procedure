"""Build current specialized Federal Court practice records."""

from __future__ import annotations

import hashlib
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from importlib.metadata import version
from pathlib import Path

from ontario_civil_procedure._artifacts import canonical_bytes
from ontario_civil_procedure._authority_yaml import authority_yaml
from ontario_civil_procedure._headed_pdf_guidance import (
    PdfHeading,
    parse_headed_pdf_guidance,
)
from ontario_civil_procedure._numbered_pdf_checklist import (
    parse_numbered_pdf_checklist,
)
from ontario_civil_procedure._numbered_pdf_guidance import (
    parse_numbered_pdf_guidance,
)
from ontario_civil_procedure._official_guidance import (
    GuidanceSourceSpec,
    build_guidance_authority,
)
from ontario_civil_procedure._official_html import GuidanceSection
from ontario_civil_procedure._source_fetch import (
    BinarySourceSnapshot,
    SourceFetchBudget,
    SourceFetchPolicy,
    fetch_https_bytes,
)
from ontario_civil_procedure.model import Authority, VerificationStatus
from ontario_civil_procedure.source_update import (
    GeneratedUpdate,
    run_generated_update,
)

ROOT = Path(__file__).parents[1]
DEFAULT_SOURCE_ROOT = (
    ROOT / "data" / "canada" / "packages" / "federal-court-specialized-practice-v1"
)
MANIFEST_PATH = "manifests/federal-court-specialized-practice-sources-v1.json"

COMPLEX_TITLE = (
    "Case and Trial Management Guidelines for Complex Proceedings, Proceedings "
    "under the PM(NOC) Regulations, and Appeals under Subsection 56(1) of the "
    "Trademarks Act"
)
COMPLEX_URL = (
    "https://www.fct-cf.ca/Content/assets/pdf/base/"
    "2026-06-22-Case-and-Trial-Management-Guidelines-for-Complex-Proceedings-"
    "and-Proceedings-under-the-PM%28NOC%29-Regs.pdf"
)
PMNOC_CHECKLIST_TITLE = (
    "Timetable Checklist for Proceedings under the Patented Medicines "
    "(Notice of Compliance) Regulations"
)
PMNOC_CHECKLIST_URL = (
    "https://www.fct-cf.ca/Content/assets/pdf/base/"
    "2024-11-28-Timetable-Checklist-for-Proceedings-under-the-Patented-Medicines.pdf"
)
AI_TITLE = "Notice on the Use of Artificial Intelligence in Court Proceedings"
AI_URL = "https://www.fct-cf.ca/Content/assets/pdf/base/FC-Updated-AI-Notice-EN.pdf"
INDIGENOUS_TITLE = "Practice Guidelines for Aboriginal Law Proceedings (4th Edition)"
INDIGENOUS_URL = (
    "https://www.fct-cf.ca/Content/assets/pdf/base/"
    "Aboriginal%20Law%20Practice%20Guidelines%20Sept-2021%20%28ENG%29%20FINAL.pdf"
)
ITA_TITLE = "Days for Income Tax Act Motions at Montreal"
ITA_URL = (
    "https://www.fct-cf.ca/Content/assets/pdf/base/"
    "2024-05-10-Notice-cancellation-ITA-General-Sittings-ENG.pdf"
)
RETENTION_TITLE = "Document Retention Schedule"
RETENTION_URL = (
    "https://www.fct-cf.ca/Content/assets/pdf/base/"
    "Notice%20-%20retention%20schedule%20sept-20-2021%20ENG%20FINAL.pdf"
)

_COMPLEX_PARAGRAPHS = (
    *(str(number) for number in range(1, 34)),
    "33.1",
    *(str(number) for number in range(34, 58)),
)
_PMNOC_PHASES = (
    "Pleadings and related motions phase",
    "Documentary discovery and related motions phase",
    "Dispute resolution phase",
    "Examinations for discovery and related motions phase",
    "Expert evidence and related motions phase",
    "Trial preparation and related motions phase",
    "Trial phase",
)
_PMNOC_OVERVIEW = (
    "Target dates are only intended for guidance for the parties. There is "
    "flexibility to set a schedule in any given case based on the particular "
    "circumstances of each case."
)
_INDIGENOUS_HEADINGS = (
    PdfHeading("PART I - PREAMBLE", "Preamble", 1),
    PdfHeading("PART II - FLEXIBLE PROCEDURES", "Flexible Procedures", 1),
    PdfHeading(
        "A. APPOINTMENT OF A NEUTRAL ADVISOR TO THE COURT REGARDING INDIGENOUS "
        "LAW OR TRADITIONS",
        "Appointment of a Neutral Advisor Regarding Indigenous Law or Traditions",
        2,
    ),
    PdfHeading(
        "B. INDIGENOUS LANGUAGE DECISION SUMMARIES",
        "Indigenous Language Decision Summaries",
        2,
    ),
    PdfHeading("C. WEBCASTING OF HEARINGS", "Webcasting of Hearings", 2),
    PdfHeading("PART III - PRACTICE GUIDELINES", "Practice Guidelines", 1),
    PdfHeading(
        "A. DISPUTE RESOLUTION THROUGH DIALOGUE",
        "Dispute Resolution Through Dialogue",
        2,
    ),
    PdfHeading("B. ACTIONS", "Actions", 2),
    PdfHeading("1. The Pre-Claim Phase", "Pre-Claim Phase", 3),
    PdfHeading("2. Filing a Claim", "Filing a Claim", 3),
    PdfHeading("3. Case Management / Mediation", "Case Management / Mediation", 3),
    PdfHeading("4. Trial Management", "Trial Management", 3),
    PdfHeading("5. Trial", "Trial", 3),
    PdfHeading("6. Post-Trial", "Post-Trial", 3),
    PdfHeading(
        "C. APPLICATIONS FOR JUDICIAL REVIEW",
        "Applications for Judicial Review",
        2,
    ),
    PdfHeading("1. The 30-day Pre-Notice Phase", "30-day Pre-Notice Phase", 3),
    PdfHeading(
        "2. Filing a Notice of Application", "Filing a Notice of Application", 3
    ),
    PdfHeading(
        "3. Service and Filing of Documents",
        "Service and Filing of Documents",
        3,
    ),
    PdfHeading(
        "4. Affidavit Evidence: Filing Documents in an Application",
        "Affidavit Evidence",
        3,
    ),
    PdfHeading("5. Case Management / Mediation", "Case Management / Mediation", 3),
    PdfHeading("6. Hearing", "Hearing", 3),
    PdfHeading(
        "D. ELDER TESTIMONY & ORAL HISTORY PROTOCOL",
        "Elder Testimony and Oral History Protocol",
        2,
    ),
    PdfHeading(
        "Annex A - Checklist of Matters to Consider When Preparing an Indigenous "
        "Law Case",
        "Checklist for Preparing an Indigenous Law Case",
        1,
    ),
)


@dataclass(frozen=True, slots=True)
class _Source:
    key: str
    title: str
    citation: str
    url: str
    issued_on: date
    effective_on: date
    page_count: int
    minimum_records: int
    kind: str = "court_guidance"
    structured_paragraphs: bool = True

    @property
    def authority_id(self) -> str:
        return f"authority.{self.key}"

    @property
    def authority_path(self) -> str:
        return f"authorities/{self.key}.yaml"


_SOURCES = (
    _Source(
        key="federal-court-complex-proceedings-guidelines",
        title=COMPLEX_TITLE,
        citation=f"Federal Court, {COMPLEX_TITLE} (June 22, 2026)",
        url=COMPLEX_URL,
        issued_on=date(2026, 6, 22),
        effective_on=date(2026, 6, 22),
        page_count=18,
        minimum_records=9,
        kind="practice_direction",
    ),
    _Source(
        key="federal-court-pmnoc-timetable-checklist",
        title=PMNOC_CHECKLIST_TITLE,
        citation=f"Federal Court, {PMNOC_CHECKLIST_TITLE} (November 28, 2024)",
        url=PMNOC_CHECKLIST_URL,
        issued_on=date(2024, 11, 28),
        effective_on=date(2024, 11, 28),
        page_count=6,
        minimum_records=13,
    ),
    _Source(
        key="federal-court-ai-notice",
        title=AI_TITLE,
        citation=f"Federal Court, {AI_TITLE} (May 7, 2024)",
        url=AI_URL,
        issued_on=date(2024, 5, 7),
        effective_on=date(2024, 5, 7),
        page_count=4,
        minimum_records=5,
        kind="practice_direction",
    ),
    _Source(
        key="federal-court-indigenous-law-guidelines",
        title=INDIGENOUS_TITLE,
        citation=f"Federal Court, {INDIGENOUS_TITLE} (September 28, 2021)",
        url=INDIGENOUS_URL,
        issued_on=date(2021, 9, 28),
        effective_on=date(2021, 9, 28),
        page_count=62,
        minimum_records=22,
    ),
    _Source(
        key="federal-court-ita-montreal-motions-notice",
        title=ITA_TITLE,
        citation=f"Federal Court, {ITA_TITLE} (May 10, 2024)",
        url=ITA_URL,
        issued_on=date(2024, 5, 10),
        effective_on=date(2024, 7, 1),
        page_count=1,
        minimum_records=1,
        kind="practice_direction",
    ),
    _Source(
        key="federal-court-document-retention-schedule",
        title=RETENTION_TITLE,
        citation=(
            "Federal Court, Document Retention Schedule (amended September 20, 2021)"
        ),
        url=RETENTION_URL,
        issued_on=date(2021, 9, 20),
        effective_on=date(2021, 9, 20),
        page_count=3,
        minimum_records=7,
        kind="practice_direction",
    ),
)

_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.fct-cf.ca"}),
    accepted_content_types=frozenset({"application/pdf"}),
    max_response_bytes=16 * 1024 * 1024,
    max_attempts=3,
    connect_timeout_seconds=20,
    response_timeout_seconds=60,
)


def _fetch_sources() -> dict[str, BinarySourceSnapshot]:
    budget = SourceFetchBudget(
        max_requests=20,
        max_bytes=96 * 1024 * 1024,
        timeout_seconds=300,
    )

    def fetch(source: _Source) -> BinarySourceSnapshot:
        return fetch_https_bytes(source.url, policy=_POLICY, budget=budget)

    with ThreadPoolExecutor(max_workers=5) as executor:
        snapshots = tuple(executor.map(fetch, _SOURCES))
    return {
        source.key: snapshot
        for source, snapshot in zip(_SOURCES, snapshots, strict=True)
    }


def _complex_sections(snapshot: BinarySourceSnapshot) -> tuple[GuidanceSection, ...]:
    overview = parse_headed_pdf_guidance(
        snapshot.body,
        source_url=COMPLEX_URL,
        title=COMPLEX_TITLE,
        title_marker=COMPLEX_TITLE,
        expected_page_count=18,
        first_page=1,
        last_page=1,
        ignored_blocks=(
            re.escape(COMPLEX_TITLE),
            r"(?:June 22, 2026|July 18, 2025|November 28, 2024|October 18, 2023|May 17, 2021)",
            r"AMENDMENTS HISTORY",
            r"Paragraphs .+",
        ),
    )
    numbered = parse_numbered_pdf_guidance(
        snapshot.body,
        source_url=COMPLEX_URL,
        title=COMPLEX_TITLE,
        expected_page_count=18,
        toc_page_count=3,
        expected_paragraphs=_COMPLEX_PARAGRAPHS,
    )
    return (*overview, *numbered)


def _pmnoc_checklist_sections(
    snapshot: BinarySourceSnapshot,
) -> tuple[GuidanceSection, ...]:
    return parse_numbered_pdf_checklist(
        snapshot.body,
        source_url=PMNOC_CHECKLIST_URL,
        title=PMNOC_CHECKLIST_TITLE,
        expected_page_count=6,
        expected_phases=_PMNOC_PHASES,
        expected_items=tuple(range(1, 78)),
        overview_text=_PMNOC_OVERVIEW,
    )


def _ai_sections(snapshot: BinarySourceSnapshot) -> tuple[GuidanceSection, ...]:
    return parse_headed_pdf_guidance(
        snapshot.body,
        source_url=AI_URL,
        title=AI_TITLE,
        title_marker=(
            "NOTICE TO THE PARTIES AND THE PROFESSION The Use of Artificial "
            "Intelligence in Court Proceedings May 7, 2024"
        ),
        expected_page_count=4,
        first_page=1,
        last_page=4,
        headings=(
            PdfHeading(
                "1. Declaration for AI-Generated Content",
                "Declaration for AI-Generated Content",
                1,
            ),
            PdfHeading("Sample Declaration", "Sample Declaration", 2),
            PdfHeading(
                "2. Principles on the Use of AI", "Principles on the Use of AI", 1
            ),
            PdfHeading(
                "3. Explanation of this Notice", "Explanation of this Notice", 1
            ),
        ),
        ignored_blocks=(
            r"Federal Court",
            r"Cour fédérale",
            r"Federal Court\s+Cour fédérale",
            r"NOTICE TO THE PARTIES AND THE PROFESSION",
            r"The Use of Artificial Intelligence in Court Proceedings",
            r"May 7, 2024",
            r"Paul S\. Crampton Chief Justice",
        ),
        text_replacements=(
            ("justice syste m", "justice system"),
            ("gen erating", "generating"),
            ("pre -set", "pre-set"),
            ("O fficers", "Officers"),
        ),
    )


def _indigenous_sections(
    snapshot: BinarySourceSnapshot,
) -> tuple[GuidanceSection, ...]:
    return parse_headed_pdf_guidance(
        snapshot.body,
        source_url=INDIGENOUS_URL,
        title=INDIGENOUS_TITLE,
        title_marker=(
            "FEDERAL COURT PRACTICE GUIDELINES FOR ABORIGINAL LAW PROCEEDINGS "
            "SEPTEMBER 2021 (4th EDITION)"
        ),
        expected_page_count=62,
        first_page=2,
        last_page=57,
        headings=_INDIGENOUS_HEADINGS,
        ignored_blocks=(
            r"SEPTEMBER 2021",
            r"Page \d+ of 62",
            r"SEPTEMBER 2021\s+Page \d+ of 62",
        ),
    )


def _ita_sections(snapshot: BinarySourceSnapshot) -> tuple[GuidanceSection, ...]:
    return parse_headed_pdf_guidance(
        snapshot.body,
        source_url=ITA_URL,
        title=ITA_TITLE,
        title_marker=(
            "NOTICE TO THE PARTIES AND THE PROFESSION Days for ITA Motions at "
            "Montreal May 10, 2024"
        ),
        expected_page_count=1,
        first_page=1,
        last_page=1,
        ignored_blocks=(
            r"Federal Court",
            r"Cour fédérale",
            r"Federal Court\s+Cour fédérale",
            r"NOTICE TO THE PARTIES AND THE PROFESSION",
            r"Days for ITA Motions at Montreal",
            r"May 10, 2024",
            r"Paul S\. Crampton Chief Justice",
        ),
        text_replacements=(("Court’swebsite", "Court’s website"),),
    )


def _retention_sections(
    snapshot: BinarySourceSnapshot,
) -> tuple[GuidanceSection, ...]:
    return parse_headed_pdf_guidance(
        snapshot.body,
        source_url=RETENTION_URL,
        title=RETENTION_TITLE,
        title_marker=(
            "DOCUMENT RETENTION SCHEDULE PURSUANT TO RULE 23.1 OF THE "
            "FEDERAL COURTS RULES"
        ),
        expected_page_count=3,
        first_page=1,
        last_page=2,
        headings=(
            PdfHeading("Preamble", "Preamble", 1),
            PdfHeading("RETENTION SCHEDULE", "Retention Schedule", 1),
            PdfHeading(
                "A. Court files that were NOT adjudicated on the merits:",
                "Files Not Adjudicated on the Merits",
                2,
            ),
            PdfHeading(
                "B. Court files that were adjudicated on the merits:",
                "Files Adjudicated on the Merits",
                2,
            ),
            PdfHeading("C. Advance Notice:", "Advance Notice", 2),
            PdfHeading(
                "D. Retention of Electronic Version of Documents:",
                "Electronic Versions",
                2,
            ),
            PdfHeading("E. Implementation:", "Implementation", 2),
        ),
        ignored_blocks=(
            r"Federal Court",
            r"Cour fédérale",
            r"Federal Court\s+Cour fédérale",
            r"NOTICE TO THE PARTIES AND THE PROFESSION",
            r"DOCUMENT RETENTION SCHEDULE",
            r"PURSUANT TO RULE 23\.1 OF THE FEDERAL COURTS RULES",
            r"Issued January 18, 2021: Phase I",
            r"Amended September 20, 2021: Phase II",
            r"Paul Crampton, Chief Justice",
        ),
        text_replacements=(("a pplicable", "applicable"),),
    )


def _sections(
    source: _Source,
    snapshot: BinarySourceSnapshot,
) -> tuple[GuidanceSection, ...]:
    parsers = {
        "federal-court-complex-proceedings-guidelines": _complex_sections,
        "federal-court-pmnoc-timetable-checklist": _pmnoc_checklist_sections,
        "federal-court-ai-notice": _ai_sections,
        "federal-court-indigenous-law-guidelines": _indigenous_sections,
        "federal-court-ita-montreal-motions-notice": _ita_sections,
        "federal-court-document-retention-schedule": _retention_sections,
    }
    return parsers[source.key](snapshot)


def _authority(
    source: _Source,
    sections: tuple[GuidanceSection, ...],
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> Authority:
    return build_guidance_authority(
        GuidanceSourceSpec(
            key=source.key,
            authority_id=source.authority_id,
            title=source.title,
            citation=source.citation,
            url=source.url,
            minimum_records=source.minimum_records,
            kind=source.kind,
            effective_on=source.effective_on,
            structured_paragraphs=source.structured_paragraphs,
        ),
        sections,
        verified_on=verified_on,
        verification_status=verification_status,
    )


def _validate(
    authorities: dict[str, Authority],
    section_counts: dict[str, int],
) -> None:
    expected_sections = {
        "federal-court-complex-proceedings-guidelines": 9,
        "federal-court-pmnoc-timetable-checklist": 13,
        "federal-court-ai-notice": 5,
        "federal-court-indigenous-law-guidelines": 22,
        "federal-court-ita-montreal-motions-notice": 1,
        "federal-court-document-retention-schedule": 7,
    }
    if section_counts != expected_sections:
        raise RuntimeError(
            f"specialized Federal Court sections changed: {section_counts}"
        )
    expected_provisions = {
        "federal-court-complex-proceedings-guidelines": 155,
        "federal-court-pmnoc-timetable-checklist": 90,
        "federal-court-ai-notice": 5,
        "federal-court-indigenous-law-guidelines": 629,
        "federal-court-ita-montreal-motions-notice": 1,
        "federal-court-document-retention-schedule": 13,
    }
    provision_counts = {
        key: len(value.provisions) for key, value in authorities.items()
    }
    if provision_counts != expected_provisions:
        raise RuntimeError(
            f"specialized Federal Court records changed: {provision_counts}"
        )

    complex_authority = authorities["federal-court-complex-proceedings-guidelines"]
    numbered = tuple(
        item.pinpoint
        for item in complex_authority.provisions
        if re.fullmatch(r"\d+(?:\.\d+)?", item.pinpoint)
    )
    if numbered != _COMPLEX_PARAGRAPHS:
        raise RuntimeError("complex-proceedings paragraph structure changed")

    checklist = authorities["federal-court-pmnoc-timetable-checklist"]
    items = tuple(
        item.pinpoint for item in checklist.provisions if item.pinpoint.isdecimal()
    )
    if items != tuple(str(number) for number in range(1, 78)):
        raise RuntimeError("PM(NOC) timetable item structure changed")
    checklist_by_pinpoint = {item.pinpoint: item for item in checklist.provisions}
    for pinpoint, target in (
        ("25", "after expert reports in chief are delivered"),
        ("29", "6 months from close of pleadings"),
        ("43", "5 months before commencement of trial"),
        ("44", "5 months before commencement of trial"),
        ("46", "3 months before commencement of trial"),
        ("47", "3 months before commencement of trial"),
        ("49", "2 months before commencement of trial"),
        ("51", "No later than 3 weeks before the trial"),
    ):
        if target not in (checklist_by_pinpoint[pinpoint].text or ""):
            raise RuntimeError(
                f"PM(NOC) timetable item {pinpoint} lost its target date"
            )

    required_text = {
        "federal-court-complex-proceedings-guidelines": (
            "complement and not derogate from the Federal Courts Rules",
            "twenty-one (21) months from the date of commencement",
        ),
        "federal-court-ai-notice": (
            "resembles that of a co-author",
            "a Declaration is not required if AI was used to merely suggest changes",
            "Officers of the Court",
        ),
        "federal-court-indigenous-law-guidelines": (
            "Indigenous Law Advisory Committee",
        ),
        "federal-court-ita-montreal-motions-notice": (
            "abolished as of July 1, 2024",
            "returnable at any General Sittings",
        ),
        "federal-court-document-retention-schedule": (
            "7-year retention schedule",
            "15-year retention schedule",
            "period of at least 3 months prior to the scheduled destruction",
            "index and docket entries, which shall be maintained in perpetuity",
        ),
    }
    for key, required in required_text.items():
        text = "\n".join(item.text or "" for item in authorities[key].provisions)
        for value in required:
            if value not in text:
                raise RuntimeError(f"{key} lost reviewed text {value!r}")
        for extraction_error in ("gen erating", "O fficers", "Court’swebsite"):
            if extraction_error in text:
                raise RuntimeError(f"{key} contains a PDF extraction spacing error")

    indigenous = authorities["federal-court-indigenous-law-guidelines"]
    if not any(
        "Elder Testimony and Oral History Protocol" in item.pinpoint
        for item in indigenous.provisions
    ):
        raise RuntimeError("Indigenous-law guidance lost the oral-history protocol")
    language = min(
        (
            item
            for item in indigenous.provisions
            if (item.text or "").startswith(
                "- What language is preferred / understood by your client?"
            )
        ),
        key=lambda item: len(item.text or ""),
    )
    interpreter = next(
        item
        for item in indigenous.provisions
        if item.text == "o Is there a need for an interpreter?"
    )
    if interpreter.parent_provision_id != language.provision_id:
        raise RuntimeError("Indigenous-law checklist hierarchy changed")
    preamble = next(
        item
        for item in indigenous.provisions
        if item.pinpoint == f"{INDIGENOUS_TITLE} — Preamble"
    )
    litigation_outcome = next(
        item
        for item in indigenous.provisions
        if item.pinpoint == f"{INDIGENOUS_TITLE} — Preamble — item 3"
    )
    if "A core purpose of these practice guidelines" not in (preamble.text or ""):
        raise RuntimeError("Indigenous-law preamble lost its purpose paragraph")
    if "A core purpose of these practice guidelines" in (
        litigation_outcome.text or ""
    ):
        raise RuntimeError("Indigenous-law purpose paragraph attached to a list item")
    logistics = next(
        item
        for item in indigenous.provisions
        if (item.text or "").startswith("5. Logistics of the hearing")
    )
    if not str(logistics.official_locator).endswith("#page=56"):
        raise RuntimeError("Indigenous-law checklist locator lost its source page")
    paragraph_89d = next(
        item for item in indigenous.provisions if item.pinpoint == "89 — (d)"
    )
    if "from whom they learned of the event" not in (paragraph_89d.text or ""):
        raise RuntimeError("Indigenous-law cross-page paragraph was detached")
    if any("Page 54 of 62" in (item.text or "") for item in indigenous.provisions):
        raise RuntimeError("Indigenous-law page footer entered reviewed text")

    retention = authorities["federal-court-document-retention-schedule"]
    retention_by_pinpoint = {item.pinpoint: item for item in retention.provisions}
    retention_parent = retention_by_pinpoint[
        "Document Retention Schedule — Retention Schedule — "
        "Files Not Adjudicated on the Merits"
    ]
    if {
        retention_by_pinpoint[
            f"{retention_parent.pinpoint} — ({label})"
        ].parent_provision_id
        for label in ("i", "ii", "iii", "iv")
    } != {retention_parent.provision_id}:
        raise RuntimeError("retention-schedule alternatives lost sibling structure")
    last_alternative = retention_by_pinpoint[f"{retention_parent.pinpoint} — (iv)"]
    destruction_text = "Destruction of Documents: subject to Advance Notice"
    if destruction_text not in (retention_parent.text or ""):
        raise RuntimeError("retention-schedule parent lost its destruction rule")
    if destruction_text in (last_alternative.text or ""):
        raise RuntimeError("retention-schedule rule attached to an alternative")


def _provenance(snapshot: BinarySourceSnapshot) -> dict[str, object]:
    return {
        "requested_url": snapshot.requested_url,
        "redirect_urls": list(snapshot.redirect_urls),
        "final_url": snapshot.final_url,
        "raw_sha256": snapshot.raw_sha256,
        "raw_byte_length": snapshot.raw_byte_length,
        "content_type": snapshot.content_type,
    }


def _manifest(
    snapshots: dict[str, BinarySourceSnapshot],
    authorities: dict[str, Authority],
    section_counts: dict[str, int],
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> bytes:
    parsers = {
        "federal-court-complex-proceedings-guidelines": (
            "structured-headed-pdf-v3 + numbered-pdf-guidance-v2"
        ),
        "federal-court-pmnoc-timetable-checklist": "numbered-pdf-checklist-v1",
        "federal-court-ai-notice": "structured-headed-pdf-v3",
        "federal-court-indigenous-law-guidelines": "structured-headed-pdf-v3",
        "federal-court-ita-montreal-motions-notice": "structured-headed-pdf-v3",
        "federal-court-document-retention-schedule": "structured-headed-pdf-v3",
    }
    records = [
        {
            "provision_id": provision.provision_id,
            "pinpoint": provision.pinpoint,
            "text_sha256": provision.text_sha256,
        }
        for source in _SOURCES
        for provision in authorities[source.key].provisions
    ]
    return (
        canonical_bytes(
            {
                "schema_version": "1",
                "verified_on": verified_on.isoformat(),
                "verification_status": verification_status.value,
                "question_specific_metadata_added": False,
                "sources": [
                    {
                        "authority_id": source.authority_id,
                        "title": source.title,
                        "issued_on": source.issued_on.isoformat(),
                        "effective_on": source.effective_on.isoformat(),
                        "page_count": source.page_count,
                        **(
                            {"included_pages": "2-57"}
                            if source.key == "federal-court-indigenous-law-guidelines"
                            else {"included_pages": "1-2"}
                            if source.key == "federal-court-document-retention-schedule"
                            else {}
                        ),
                        "parser": parsers[source.key],
                        "source_snapshot": _provenance(snapshots[source.key]),
                        "record_counts": {
                            "sections": section_counts[source.key],
                            "provisions": len(authorities[source.key].provisions),
                        },
                    }
                    for source in _SOURCES
                ],
                "excluded_source_material": [
                    {
                        "title": "Indigenous Laws and Legal Orders Case Reference List",
                        "reason": "case-law source outside this package",
                    },
                    {
                        "title": "Checklist of Matters to Consider When Preparing an Indigenous Law Case",
                        "reason": "same checklist already included as Annex A of the guidelines",
                    },
                    {
                        "title": "Document Retention Schedule Annex — Phase II",
                        "reason": "completed 2021 disposal phase, not current procedure",
                    },
                ],
                "parser_versions": {
                    "pdfminer.six": version("pdfminer.six"),
                    "pypdf": version("pypdf"),
                },
                "extracted_records_sha256": hashlib.sha256(
                    canonical_bytes(records)
                ).hexdigest(),
                "record_count": len(records),
            }
        )
        + b"\n"
    )


def _generated(
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> tuple[dict[str, bytes], int]:
    snapshots = _fetch_sources()
    sections = {
        source.key: _sections(source, snapshots[source.key]) for source in _SOURCES
    }
    authorities = {
        source.key: _authority(
            source,
            sections[source.key],
            verified_on=verified_on,
            verification_status=verification_status,
        )
        for source in _SOURCES
    }
    section_counts = {key: len(value) for key, value in sections.items()}
    _validate(authorities, section_counts)
    files = {
        source.authority_path: authority_yaml(authorities[source.key]).encode()
        for source in _SOURCES
    }
    files[MANIFEST_PATH] = _manifest(
        snapshots,
        authorities,
        section_counts,
        verified_on=verified_on,
        verification_status=verification_status,
    )
    return files, sum(len(item.provisions) for item in authorities.values())


def main(argv: list[str] | None = None) -> int:
    return run_generated_update(
        argv,
        default_source_root=DEFAULT_SOURCE_ROOT,
        build=_build_update,
    )


def _build_update(
    _source_root: Path,
    verified_on: date,
    verification_status: VerificationStatus,
) -> GeneratedUpdate:
    files, record_count = _generated(
        verified_on=verified_on,
        verification_status=verification_status,
    )
    return GeneratedUpdate(
        files=tuple(files.items()),
        ownership_manifest=MANIFEST_PATH,
        legacy_owned_paths=tuple(files),
        summary=(
            f"{len(_SOURCES)} specialized Federal Court sources; "
            f"{record_count} records"
        ),
    )


if __name__ == "__main__":
    raise SystemExit(main())
