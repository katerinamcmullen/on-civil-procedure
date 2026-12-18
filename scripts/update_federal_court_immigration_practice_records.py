"""Build current Federal Court immigration practice records."""

from __future__ import annotations

import hashlib
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import date
from importlib.metadata import version
from pathlib import Path

import yaml

from ontario_civil_procedure._artifacts import canonical_bytes
from ontario_civil_procedure._authority_yaml import authority_yaml
from ontario_civil_procedure._headed_pdf_guidance import (
    PdfHeading,
    parse_headed_pdf_guidance,
)
from ontario_civil_procedure._numbered_pdf_guidance import (
    parse_numbered_pdf_guidance,
)
from ontario_civil_procedure._official_guidance import (
    GeneratedGuidanceFamily,
    GuidanceFamilySpec,
    GuidanceSectionWindow,
    GuidanceSourceSpec,
    build_guidance_authority,
    generate_guidance_family,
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
    ROOT / "data" / "canada" / "packages" / "federal-court-immigration-practice-v1"
)
MANIFEST_PATH = "manifests/federal-court-immigration-practice-sources-v1.json"
OPERATIONAL_MANIFEST_PATH = (
    "manifests/federal-court-immigration-operational-sources-v1.json"
)

GUIDELINE_TITLE = (
    "Consolidated Practice Guidelines for Citizenship, Immigration, and Refugee "
    "Protection Proceedings"
)
GUIDELINE_URL = (
    "https://www.fct-cf.ca/Content/assets/pdf/base/"
    "2026-08-12-Consolidated-Immigration-Practice-Guidelines.pdf"
)
GUIDELINE_DATE = date(2026, 8, 12)
GUIDELINE_PARAGRAPHS = tuple(str(number) for number in range(1, 73))

C12_TITLE = (
    "Practice Direction and Special Order — Constitutional Challenges to Sections "
    "101(1)(b.1) and 101(1)(b.2) of the Immigration and Refugee Protection Act"
)
C12_URL = (
    "https://www.fct-cf.ca/Content/assets/pdf/base/"
    "2026-08-20-C-12-Constitutional-Challenge-Notice-to-the-Profession.pdf"
)
C12_DATE = date(2026, 8, 20)

_PDF_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.fct-cf.ca"}),
    accepted_content_types=frozenset({"application/pdf"}),
    max_response_bytes=8 * 1024 * 1024,
    max_attempts=3,
    connect_timeout_seconds=20,
    response_timeout_seconds=60,
)
_HTML_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.fct-cf.ca"}),
    max_attempts=3,
    connect_timeout_seconds=20,
    response_timeout_seconds=60,
)
_SIGNATURES = frozenset(
    {
        "Paul S. Crampton Chief Justice",
        "Paul S. Crampton",
        "Alan S. Diner Chief Justice",
        "Alan S. Diner",
        "Chief Justice",
    }
)


@dataclass(frozen=True, slots=True)
class _OrderSpec:
    key: str
    title: str
    marker: str
    first_page: int
    last_page: int
    effective_on: date
    expected_paragraphs: tuple[str, ...]

    @property
    def source(self) -> GuidanceSourceSpec:
        return GuidanceSourceSpec(
            key=self.key,
            authority_id=f"authority.{self.key}",
            title=self.title,
            citation=f"Federal Court, {self.title} ({self.effective_on.isoformat()})",
            url=GUIDELINE_URL,
            minimum_records=1,
            kind="practice_direction",
            effective_on=self.effective_on,
        )


_ORDERS = (
    _OrderSpec(
        key="federal-court-immigration-reduced-memorandum-order",
        title="Special Order — Reduced Length of Memorandum of Fact and Law",
        marker="Reduced length of memorandum of fact and law",
        first_page=31,
        last_page=31,
        effective_on=date(2025, 6, 20),
        expected_paragraphs=(),
    ),
    _OrderSpec(
        key="federal-court-immigration-family-application-order",
        title="Special Order — Single Application for Members of the Same Family",
        marker=(
            "Single filing of Application for leave and judicial review for members "
            "of the same family"
        ),
        first_page=32,
        last_page=33,
        effective_on=date(2025, 6, 20),
        expected_paragraphs=("1", "2", "3", "4"),
    ),
    _OrderSpec(
        key="federal-court-immigration-backlog-order",
        title=(
            "Special Order — Backlog in Processing Applications for Leave and "
            "Judicial Review"
        ),
        marker=("Backlog in processing applications for leave and for judicial review"),
        first_page=34,
        last_page=35,
        effective_on=GUIDELINE_DATE,
        expected_paragraphs=("1", "2", "3", "4", "5"),
    ),
)

_GUIDELINE_SOURCE = GuidanceSourceSpec(
    key="federal-court-immigration-practice-guidelines",
    authority_id="authority.federal-court-immigration-practice-guidelines",
    title=GUIDELINE_TITLE,
    citation=f"Federal Court, {GUIDELINE_TITLE} (August 12, 2026)",
    url=GUIDELINE_URL,
    minimum_records=21,
    kind="practice_direction",
    effective_on=GUIDELINE_DATE,
)
_TEMPLATE_SOURCE = GuidanceSourceSpec(
    key="federal-court-immigration-settlement-templates",
    authority_id="authority.federal-court-immigration-settlement-templates",
    title="Federal Court Immigration Settlement Notices and Judgment Template",
    citation=f"Federal Court, {GUIDELINE_TITLE}, Annexes A–B (August 12, 2026)",
    url=GUIDELINE_URL,
    minimum_records=4,
    kind="court_guidance",
    effective_on=GUIDELINE_DATE,
    structured_paragraphs=False,
)
_C12_SOURCE = GuidanceSourceSpec(
    key="federal-court-irpa-constitutional-challenge-order",
    authority_id="authority.federal-court-irpa-constitutional-challenge-order",
    title=C12_TITLE,
    citation=f"Federal Court, {C12_TITLE} (August 20, 2026)",
    url=C12_URL,
    minimum_records=4,
    kind="practice_direction",
    effective_on=C12_DATE,
)

_OPERATIONAL_FAMILY = GuidanceFamilySpec(
    sources=(
        GuidanceSourceSpec(
            key="federal-court-immigration-application-guide",
            authority_id="authority.federal-court-immigration-application-guide",
            title=(
                "How to file an Application for Leave and for Judicial Review "
                "(Immigration)"
            ),
            citation=(
                "Federal Court, How to file an Application for Leave and for "
                "Judicial Review (Immigration)"
            ),
            url=(
                "https://www.fct-cf.ca/en/pages/representing-yourself/"
                "practice-guides/how-to-file-an-application-for-leave-and-for-"
                "judicial-review-immigration"
            ),
            minimum_records=15,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="federal-court-citizenship-application-guide",
            authority_id="authority.federal-court-citizenship-application-guide",
            title=(
                "How to file an Application for Leave and for Judicial Review "
                "(Citizenship)"
            ),
            citation=(
                "Federal Court, How to file an Application for Leave and for "
                "Judicial Review (Citizenship)"
            ),
            url=(
                "https://www.fct-cf.ca/en/pages/representing-yourself/"
                "practice-guides/how-to-file-an-application-for-leave-and-for-"
                "judicial-review-citizenship"
            ),
            minimum_records=15,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="federal-court-immigration-procedural-chart",
            authority_id="authority.federal-court-immigration-procedural-chart",
            title="Application for Leave and for Judicial Review (Immigration)",
            citation=(
                "Federal Court, Procedural Chart — Application for Leave and for "
                "Judicial Review (Immigration)"
            ),
            url=(
                "https://www.fct-cf.ca/en/pages/representing-yourself/"
                "procedural-charts/application-for-leave-and-for-judicial-review-"
                "immigration"
            ),
            minimum_records=1,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="federal-court-citizenship-procedural-chart",
            authority_id="authority.federal-court-citizenship-procedural-chart",
            title="Application for Leave and for Judicial Review (Citizenship)",
            citation=(
                "Federal Court, Procedural Chart — Application for Leave and for "
                "Judicial Review (Citizenship)"
            ),
            url=(
                "https://www.fct-cf.ca/en/pages/representing-yourself/"
                "procedural-charts/application-for-leave-and-for-judicial-review-"
                "citizenship"
            ),
            minimum_records=1,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="federal-court-immigration-filing-checklist",
            authority_id="authority.federal-court-immigration-filing-checklist",
            title="Application for Leave and Judicial Review — Immigration Checklist",
            citation=(
                "Federal Court, Application for Leave and Judicial Review — "
                "Immigration Checklist"
            ),
            url=(
                "https://www.fct-cf.ca/en/pages/representing-yourself/checklists/"
                "application-for-leave-and-judicial-review---immigration"
            ),
            minimum_records=1,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="federal-court-citizenship-filing-checklist",
            authority_id="authority.federal-court-citizenship-filing-checklist",
            title="Application for Leave and Judicial Review — Citizenship Checklist",
            citation=(
                "Federal Court, Application for Leave and Judicial Review — "
                "Citizenship Checklist"
            ),
            url=(
                "https://www.fct-cf.ca/en/pages/representing-yourself/checklists/"
                "application-for-leave-and-judicial-review---citizenship"
            ),
            minimum_records=1,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="federal-court-ir-1-online-guidance",
            authority_id="authority.federal-court-ir-1-online-guidance",
            title="IR-1 Online Form Guidance",
            citation="Federal Court, IR-1 Online Form Guidance",
            url="https://www.fct-cf.ca/en/pages/online-access/ir-1",
            minimum_records=1,
            section_windows=(
                GuidanceSectionWindow(
                    root="Overview",
                    start_prefix="Please fill in all of the required information",
                ),
            ),
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="federal-court-immigration-representation-guidance",
            authority_id=(
                "authority.federal-court-immigration-representation-guidance"
            ),
            title=(
                "Who may represent you in an immigration, refugee protection, or "
                "citizenship matter in Federal Court"
            ),
            citation="Federal Court, Immigration and Citizenship Representation",
            url=(
                "https://www.fct-cf.ca/en/pages/who-may-represent-you-in-an-"
                "immigration-refugee-protection-or-citizenship-matter-in-federal-"
                "court"
            ),
            minimum_records=1,
            structured_paragraphs=False,
        ),
    ),
    manifest_path=OPERATIONAL_MANIFEST_PATH,
    fetch_policy=_HTML_POLICY,
    max_requests=24,
    max_bytes=32 * 1024 * 1024,
    timeout_seconds=300,
    max_workers=4,
)

_EXPECTED_OPERATIONAL_RECORD_COUNTS = {
    "federal-court-immigration-application-guide": 15,
    "federal-court-citizenship-application-guide": 15,
    "federal-court-immigration-procedural-chart": 1,
    "federal-court-citizenship-procedural-chart": 1,
    "federal-court-immigration-filing-checklist": 1,
    "federal-court-citizenship-filing-checklist": 1,
    "federal-court-ir-1-online-guidance": 1,
    "federal-court-immigration-representation-guidance": 1,
}

_REQUIRED_OPERATIONAL_TEXT = {
    "federal-court-immigration-application-guide": (
        "within 15 days (for a matter arising in Canada) OR 60 days",
        "request for an anonymity order under rule 8.1",
        "no sooner than 30 days and no later than 90 days",
    ),
    "federal-court-citizenship-application-guide": (
        "within 30 days after the day on which an applicant is notified",
        "request for an anonymity order under rule 8.1",
        "no sooner than 30 days and no later than 90 days",
    ),
    "federal-court-immigration-procedural-chart": (
        "Within 15 days if in Canada OR 60 days if outside Canada",
        "Within 10 days following service of Application for Leave",
        "Form IR-3",
    ),
    "federal-court-citizenship-procedural-chart": (
        "Within 30 days after notification of decision",
        "Within 10 days after service of Application",
        "Form IR-3",
    ),
    "federal-court-immigration-filing-checklist": (
        "Used the proper form ( Form IR-1",
        "time limit of 15 or 60 days under section 72",
    ),
    "federal-court-citizenship-filing-checklist": (
        "Used the proper form ( Form IR-1",
        "time limit of 30 days under section 22.1",
    ),
    "federal-court-ir-1-online-guidance": (
        "Completing this form does not mean that you have filed your application",
        "none of the information you enter is saved or stored",
        "For Citizenship matters (under section 22.1 of the Citizenship Act)",
    ),
    "federal-court-immigration-representation-guidance": (
        "A citizenship or immigration consultant",
        "may neither represent you in a Federal Court proceeding",
        "Such a request may be made only by filing a motion",
    ),
}


def _operational_authority(
    generated: GeneratedGuidanceFamily,
    key: str,
) -> Authority:
    content = dict(generated.files)[f"authorities/{key}.yaml"]
    return Authority.model_validate(yaml.safe_load(content))


def _validate_operational(generated: GeneratedGuidanceFamily) -> None:
    counts = dict(generated.record_counts)
    if counts != _EXPECTED_OPERATIONAL_RECORD_COUNTS:
        raise RuntimeError(
            f"Federal Court immigration operational record counts changed: {counts}"
        )
    forbidden = (
        "TEMPORARY E-FILING",
        "June 20, 2026",
        "Study Permit Pilot",
        "Date modified:",
        "This is a Modal Popup Form",
    )
    for key, required in _REQUIRED_OPERATIONAL_TEXT.items():
        authority = _operational_authority(generated, key)
        text = "\n".join(item.text or "" for item in authority.provisions)
        for fragment in required:
            if fragment not in text:
                raise RuntimeError(f"Federal Court {key} lost {fragment!r}")
        for fragment in forbidden:
            if fragment in text:
                raise RuntimeError(f"Federal Court {key} retained {fragment!r}")


def _fetch_sources() -> dict[str, BinarySourceSnapshot]:
    urls = {"guideline": GUIDELINE_URL, "c12": C12_URL}

    def fetch(url: str) -> BinarySourceSnapshot:
        return fetch_https_bytes(
            url,
            policy=_PDF_POLICY,
            budget=SourceFetchBudget(
                max_requests=4,
                max_bytes=32 * 1024 * 1024,
                timeout_seconds=180,
            ),
        )

    with ThreadPoolExecutor(max_workers=len(urls)) as executor:
        snapshots = executor.map(fetch, urls.values())
    return dict(zip(urls, snapshots, strict=True))


def _page_number(section: GuidanceSection) -> int:
    try:
        return int(section.url.rsplit("#page=", 1)[1])
    except (IndexError, ValueError) as error:
        raise RuntimeError("immigration guideline section lost its page") from error


def _guideline_sections(
    snapshot: BinarySourceSnapshot,
) -> tuple[tuple[GuidanceSection, ...], tuple[GuidanceSection, ...]]:
    sections = parse_numbered_pdf_guidance(
        snapshot.body,
        source_url=GUIDELINE_URL,
        title=GUIDELINE_TITLE,
        expected_page_count=35,
        toc_page_count=3,
        expected_paragraphs=GUIDELINE_PARAGRAPHS,
        repeated_headers=("August 12, 2026",),
    )
    guidelines = tuple(section for section in sections if _page_number(section) <= 25)
    templates = tuple(
        section
        for section in sections
        if section.path[-1].startswith("NOTICE #")
        or section.path[-1] == "ANNEX B – JUDGMENT ON CONSENT"
    )
    if len(guidelines) != 21 or len(templates) != 4:
        raise RuntimeError("immigration guideline outline changed")
    return guidelines, templates


def _normalized_order_section(section: GuidanceSection) -> GuidanceSection:
    normalized: list[str] = []
    levels: list[int | None] = []
    urls: list[str] = []
    pending_number: tuple[str, int | None, str] | None = None
    outline_levels = section.outline_levels or (None,) * len(section.fragments)
    fragment_urls = section.fragment_urls or (section.url,) * len(section.fragments)
    for fragment, level, url in zip(
        section.fragments,
        outline_levels,
        fragment_urls,
        strict=True,
    ):
        if fragment in _SIGNATURES:
            continue
        marker = re.fullmatch(r"(\d+)[-.]", fragment)
        if marker is not None:
            pending_number = marker.group(1), level, url
            continue
        numbered = re.fullmatch(r"(\d+)-\s*(.*)", fragment)
        if numbered is not None:
            fragment = f"{numbered.group(1)}. {numbered.group(2)}"
        if pending_number is not None:
            number, level, url = pending_number
            fragment = f"{number}. {fragment}"
            pending_number = None
        normalized.append(fragment)
        levels.append(level)
        urls.append(url)
    if pending_number is not None:
        raise RuntimeError("immigration special order ended after a paragraph marker")
    return replace(
        section,
        fragments=tuple(normalized),
        outline_levels=tuple(levels),
        fragment_urls=tuple(urls),
    )


def _order_sections(
    snapshot: BinarySourceSnapshot,
    order: _OrderSpec,
) -> tuple[GuidanceSection, ...]:
    sections = parse_headed_pdf_guidance(
        snapshot.body,
        source_url=GUIDELINE_URL,
        title=order.title,
        title_marker=GUIDELINE_TITLE,
        expected_page_count=35,
        first_page=order.first_page,
        last_page=order.last_page,
        headings=(PdfHeading(order.marker, "Order", 1),),
        ignored_blocks=(re.escape(GUIDELINE_TITLE), r"\d+"),
    )
    return tuple(
        _normalized_order_section(section)
        for section in sections
        if "Order" in section.path
    )


def _c12_sections(snapshot: BinarySourceSnapshot) -> tuple[GuidanceSection, ...]:
    sections = parse_headed_pdf_guidance(
        snapshot.body,
        source_url=C12_URL,
        title=C12_TITLE,
        title_marker="Practice Direction and Special Order",
        expected_page_count=4,
        first_page=1,
        last_page=4,
        headings=(
            PdfHeading(
                "Special Management of C-12 Applications",
                "Special management of C-12 applications",
                1,
            ),
            PdfHeading(
                "Distribution of the Special Order",
                "Distribution of the special order",
                1,
            ),
            PdfHeading(
                "Date: 20260820",
                "Special order dated August 20, 2026",
                1,
            ),
        ),
        ignored_blocks=(
            r"Practice Direction and Special Order",
            (
                r"Constitutional Challenges to Sections 101\(1\)\(b\.1\) and "
                r"101\(1\)\(b\.2\) of the"
            ),
            r"Immigration and Refugee Protection Act",
            r"August 20, 2026",
            r"Alan S\. Diner Chief Justice",
            r"\d+",
        ),
    )
    return tuple(_normalized_order_section(section) for section in sections)


def _authorities(
    snapshots: dict[str, BinarySourceSnapshot],
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> tuple[dict[str, Authority], dict[str, int]]:
    guideline = snapshots["guideline"]
    guideline_sections, template_sections = _guideline_sections(guideline)
    section_sets = {
        _GUIDELINE_SOURCE.key: guideline_sections,
        _TEMPLATE_SOURCE.key: template_sections,
        **{order.key: _order_sections(guideline, order) for order in _ORDERS},
        _C12_SOURCE.key: _c12_sections(snapshots["c12"]),
    }
    sources = (
        _GUIDELINE_SOURCE,
        _TEMPLATE_SOURCE,
        *(order.source for order in _ORDERS),
        _C12_SOURCE,
    )
    authorities = {
        source.key: build_guidance_authority(
            source,
            section_sets[source.key],
            verified_on=verified_on,
            verification_status=verification_status,
        )
        for source in sources
    }
    section_counts = {key: len(value) for key, value in section_sets.items()}
    _validate(authorities, section_counts)
    return authorities, section_counts


def _validate(
    authorities: dict[str, Authority], section_counts: dict[str, int]
) -> None:
    expected_sections = {
        "federal-court-immigration-practice-guidelines": 21,
        "federal-court-immigration-settlement-templates": 4,
        "federal-court-immigration-reduced-memorandum-order": 1,
        "federal-court-immigration-family-application-order": 1,
        "federal-court-immigration-backlog-order": 1,
        "federal-court-irpa-constitutional-challenge-order": 4,
    }
    expected_provisions = {
        "federal-court-immigration-practice-guidelines": 152,
        "federal-court-immigration-settlement-templates": 4,
        "federal-court-immigration-reduced-memorandum-order": 1,
        "federal-court-immigration-family-application-order": 5,
        "federal-court-immigration-backlog-order": 6,
        "federal-court-irpa-constitutional-challenge-order": 17,
    }
    provision_counts = {
        key: len(authority.provisions) for key, authority in authorities.items()
    }
    if section_counts != expected_sections or provision_counts != expected_provisions:
        raise RuntimeError(
            "immigration practice structure changed: "
            f"sections={section_counts}, provisions={provision_counts}"
        )

    guidelines = authorities[_GUIDELINE_SOURCE.key]
    by_pinpoint = {item.pinpoint: item for item in guidelines.provisions}
    if (
        tuple(
            item.pinpoint for item in guidelines.provisions if item.pinpoint.isdecimal()
        )
        != GUIDELINE_PARAGRAPHS
    ):
        raise RuntimeError("immigration guideline paragraph sequence changed")
    if (
        "Failure to provide a satisfactory explanation"
        not in (by_pinpoint["16"].text or "")
        or "Failure to provide a satisfactory explanation"
        in (by_pinpoint["16 — (c)"].text or "")
        or by_pinpoint["57 — (ii)"].parent_provision_id
        != by_pinpoint["57"].provision_id
    ):
        raise RuntimeError("immigration guideline hierarchy changed")

    for order in _ORDERS:
        actual = tuple(
            item.pinpoint
            for item in authorities[order.key].provisions
            if item.pinpoint.isdecimal()
        )
        if actual != order.expected_paragraphs:
            raise RuntimeError(f"{order.title} paragraph sequence changed")
    backlog = {
        item.pinpoint: item
        for item in authorities["federal-court-immigration-backlog-order"].provisions
    }
    if "extension of time of 90 days" not in (backlog["4"].text or ""):
        raise RuntimeError("immigration backlog order duration changed")

    c12 = {item.pinpoint: item for item in authorities[_C12_SOURCE.key].provisions}
    c12_paragraphs = tuple(pinpoint for pinpoint in c12 if pinpoint.isdecimal())
    if c12_paragraphs != tuple(str(number) for number in range(1, 8)):
        raise RuntimeError("C-12 special order paragraph sequence changed")
    if (
        "all timelines being suspended" not in " ".join((c12["3"].text or "").split())
        or "filing Form IR-5" not in (c12["4"].text or "")
        or "30 days" not in (c12["6"].text or "")
    ):
        raise RuntimeError("C-12 special order operative terms changed")


def _provenance(snapshot: BinarySourceSnapshot) -> dict[str, object]:
    return {
        "requested_url": snapshot.requested_url,
        "redirect_urls": list(snapshot.redirect_urls),
        "final_url": snapshot.final_url,
        "content_type": snapshot.content_type,
        "raw_byte_length": snapshot.raw_byte_length,
        "raw_sha256": snapshot.raw_sha256,
    }


def _manifest(
    snapshots: dict[str, BinarySourceSnapshot],
    authorities: dict[str, Authority],
    section_counts: dict[str, int],
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> bytes:
    records = [
        {
            "provision_id": provision.provision_id,
            "pinpoint": provision.pinpoint,
            "text_sha256": provision.text_sha256,
        }
        for authority in authorities.values()
        for provision in authority.provisions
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
                        "title": GUIDELINE_TITLE,
                        "issued_on": GUIDELINE_DATE.isoformat(),
                        "effective_on": GUIDELINE_DATE.isoformat(),
                        "page_count": 35,
                        "numbered_paragraphs": len(GUIDELINE_PARAGRAPHS),
                        "parser": (
                            "numbered-pdf-guidance-v2 + structured-headed-pdf-v3"
                        ),
                        "source_snapshot": _provenance(snapshots["guideline"]),
                        "record_counts": {
                            key: {
                                "sections": section_counts[key],
                                "provisions": len(authorities[key].provisions),
                            }
                            for key in (
                                _GUIDELINE_SOURCE.key,
                                _TEMPLATE_SOURCE.key,
                                *(order.key for order in _ORDERS),
                            )
                        },
                    },
                    {
                        "authority_id": _C12_SOURCE.authority_id,
                        "title": C12_TITLE,
                        "issued_on": C12_DATE.isoformat(),
                        "effective_on": C12_DATE.isoformat(),
                        "page_count": 4,
                        "parser": "structured-headed-pdf-v3",
                        "source_snapshot": _provenance(snapshots["c12"]),
                        "record_counts": {
                            "sections": section_counts[_C12_SOURCE.key],
                            "provisions": len(authorities[_C12_SOURCE.key].provisions),
                        },
                    },
                ],
                "parser_versions": {
                    "pypdf_version": version("pypdf"),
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
    *, verified_on: date, verification_status: VerificationStatus
) -> tuple[dict[str, bytes], int]:
    operational = generate_guidance_family(
        _OPERATIONAL_FAMILY,
        verified_on=verified_on,
        verification_status=verification_status,
    )
    _validate_operational(operational)
    snapshots = _fetch_sources()
    authorities, section_counts = _authorities(
        snapshots,
        verified_on=verified_on,
        verification_status=verification_status,
    )
    files = dict(operational.files)
    files.update(
        {
            f"authorities/{key}.yaml": authority_yaml(authority).encode()
            for key, authority in authorities.items()
        }
    )
    files[MANIFEST_PATH] = _manifest(
        snapshots,
        authorities,
        section_counts,
        verified_on=verified_on,
        verification_status=verification_status,
    )
    return (
        files,
        operational.total_records
        + sum(len(authority.provisions) for authority in authorities.values()),
    )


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
        legacy_owned_paths=(
            *files,
            "authorities/federal-court-immigration-processing-delays.yaml",
        ),
        summary=(
            f"{len(_OPERATIONAL_FAMILY.sources) + 6} Federal Court immigration "
            f"authorities; {record_count} records"
        ),
    )


if __name__ == "__main__":
    raise SystemExit(main())
