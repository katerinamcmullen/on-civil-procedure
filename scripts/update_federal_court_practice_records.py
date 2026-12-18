"""Build current Federal Court practice and filing guidance records."""

from __future__ import annotations

import hashlib
from datetime import date
from importlib.metadata import version
from pathlib import Path

import yaml

from ontario_civil_procedure._artifacts import canonical_bytes
from ontario_civil_procedure._authority_yaml import authority_yaml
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
    ROOT / "data" / "canada" / "packages" / "federal-court-practice-v1"
)

GENERAL_URL = (
    "https://www.fct-cf.ca/Content/assets/pdf/base/"
    "2025-06-20__Amended-Consolidated-General-Practice-Guidelines.pdf"
)
GENERAL_PATH = "authorities/federal-court-general-practice-guidelines.yaml"
GENERAL_MANIFEST_PATH = (
    "manifests/federal-court-general-practice-source-v1.json"
)
GENERAL_TITLE = "Amended Consolidated General Practice Guidelines"
GENERAL_PARAGRAPHS = tuple(str(number) for number in range(1, 95))
GENERAL_EFFECTIVE_ON = date(2025, 6, 23)

_HTML_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.fct-cf.ca"}),
    max_attempts=3,
    connect_timeout_seconds=20,
    response_timeout_seconds=60,
)
_PDF_POLICY = SourceFetchPolicy(
    allowed_hosts=frozenset({"www.fct-cf.ca"}),
    accepted_content_types=frozenset({"application/pdf"}),
    max_response_bytes=8 * 1024 * 1024,
    max_attempts=3,
    connect_timeout_seconds=20,
    response_timeout_seconds=60,
)

_HTML_FAMILY = GuidanceFamilySpec(
    sources=(
        GuidanceSourceSpec(
            key="federal-court-e-filing",
            authority_id="authority.federal-court-e-filing",
            title="E-Filing",
            citation="Federal Court, E-Filing",
            url="https://www.fct-cf.ca/en/pages/online-access/e-filing",
            minimum_records=12,
            excluded_roots=(
                "How to submit documents online",
                "Notice",
                "Study Permit Pilot Project (Suspended June 30, 2025)",
                "Resources - Court Procedures and Rules",
                "Delays in processing documents - Updated March 18, 2025",
            ),
            section_windows=(
                GuidanceSectionWindow(
                    root="Before you submit documents",
                    start_prefix="Before you start, you must have:",
                ),
            ),
        ),
        GuidanceSourceSpec(
            key="federal-court-deadline-guideline",
            authority_id="authority.federal-court-deadline-guideline",
            title=(
                "How to calculate the due date for service and filing of "
                "your documents"
            ),
            citation="Federal Court, Deadline Calculator Guideline",
            url=(
                "https://www.fct-cf.ca/en/pages/representing-yourself/"
                "deadlines-calculator/guideline"
            ),
            minimum_records=6,
            maximum_section_depth=3,
        ),
        GuidanceSourceSpec(
            key="federal-court-registry",
            authority_id="authority.federal-court-registry",
            title="Registry",
            citation="Federal Court, Registry",
            url=(
                "https://www.fct-cf.ca/en/pages/representing-yourself/registry"
            ),
            minimum_records=1,
        ),
        GuidanceSourceSpec(
            key="federal-court-registry-services",
            authority_id="authority.federal-court-registry-services",
            title="Registry services",
            citation="Federal Court, Registry services",
            url=(
                "https://www.fct-cf.ca/en/pages/representing-yourself/registry/"
                "registry-services"
            ),
            minimum_records=3,
            section_windows=(
                GuidanceSectionWindow(
                    root="The Registry",
                    stop_prefix="Informing litigants on rules of practice",
                ),
                GuidanceSectionWindow(
                    root="The Registry",
                    start_prefix="Until your matter is heard by the Court",
                ),
            ),
        ),
        GuidanceSourceSpec(
            key="federal-court-action-chart",
            authority_id="authority.federal-court-action-chart",
            title="Typical Steps in an Action",
            citation="Federal Court, Procedural Chart — Action",
            url=(
                "https://www.fct-cf.ca/en/pages/representing-yourself/"
                "procedural-charts/action"
            ),
            minimum_records=1,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="federal-court-simplified-action-chart",
            authority_id="authority.federal-court-simplified-action-chart",
            title="Typical Steps in a Simplified Action",
            citation="Federal Court, Procedural Chart — Simplified Action",
            url=(
                "https://www.fct-cf.ca/en/pages/representing-yourself/"
                "procedural-charts/simplified-action"
            ),
            minimum_records=1,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="federal-court-judicial-review-chart",
            authority_id="authority.federal-court-judicial-review-chart",
            title="Typical Steps in an Application for Judicial Review",
            citation=(
                "Federal Court, Procedural Chart — Application for Judicial Review"
            ),
            url=(
                "https://www.fct-cf.ca/en/pages/representing-yourself/"
                "procedural-charts/application-for-judicial-review"
            ),
            minimum_records=1,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="federal-court-motion-chart",
            authority_id="authority.federal-court-motion-chart",
            title="Typical Steps in a Motion",
            citation="Federal Court, Procedural Chart — Motion",
            url=(
                "https://www.fct-cf.ca/en/pages/representing-yourself/"
                "procedural-charts/motion"
            ),
            minimum_records=2,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="federal-court-action-checklist",
            authority_id="authority.federal-court-action-checklist",
            title="Action and Simplified Action Checklist",
            citation="Federal Court, Action and Simplified Action Checklist",
            url=(
                "https://www.fct-cf.ca/en/pages/representing-yourself/"
                "checklists/action-and-simplified-action"
            ),
            minimum_records=2,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="federal-court-judicial-review-checklist",
            authority_id="authority.federal-court-judicial-review-checklist",
            title="Application for Judicial Review Checklist",
            citation="Federal Court, Application for Judicial Review Checklist",
            url=(
                "https://www.fct-cf.ca/en/pages/representing-yourself/"
                "checklists/application-for-judicial-review"
            ),
            minimum_records=1,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="federal-court-bill-of-costs-guide",
            authority_id="authority.federal-court-bill-of-costs-guide",
            title="Filing a Bill of Costs",
            citation="Federal Court, Filing a Bill of Costs",
            url=(
                "https://www.fct-cf.ca/en/pages/law-and-practice/"
                "court-costs/filing-a-bill-of-costs"
            ),
            minimum_records=10,
            excluded_roots=("[5] Sample Bill of Costs",),
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="federal-court-tariff-b-unit-value",
            authority_id="authority.federal-court-tariff-b-unit-value",
            title="Tariff B Unit Value",
            citation="Federal Court, Tariff B — Unit Value (March 30, 2026)",
            url=(
                "https://www.fct-cf.ca/en/pages/law-and-practice/"
                "court-costs/unit-value---tariff-b"
            ),
            minimum_records=1,
            effective_on=date(2026, 4, 1),
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="federal-court-e-motion",
            authority_id="authority.federal-court-e-motion",
            title="E-Motion",
            citation="Federal Court, E-Motion",
            url="https://www.fct-cf.ca/en/pages/online-access/e-motion",
            minimum_records=1,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="federal-court-e-order",
            authority_id="authority.federal-court-e-order",
            title="E-Order",
            citation="Federal Court, E-Order",
            url="https://www.fct-cf.ca/en/pages/online-access/e-order",
            minimum_records=1,
            structured_paragraphs=False,
        ),
    ),
    manifest_path="manifests/federal-court-operational-sources-v1.json",
    fetch_policy=_HTML_POLICY,
    max_requests=48,
    max_bytes=64 * 1024 * 1024,
    timeout_seconds=300,
    max_workers=4,
)

_EXPECTED_HTML_RECORD_COUNTS = {
    "federal-court-e-filing": 12,
    "federal-court-deadline-guideline": 6,
    "federal-court-registry": 1,
    "federal-court-registry-services": 3,
    "federal-court-action-chart": 1,
    "federal-court-simplified-action-chart": 2,
    "federal-court-judicial-review-chart": 1,
    "federal-court-motion-chart": 2,
    "federal-court-action-checklist": 2,
    "federal-court-judicial-review-checklist": 1,
    "federal-court-bill-of-costs-guide": 10,
    "federal-court-tariff-b-unit-value": 1,
    "federal-court-e-motion": 1,
    "federal-court-e-order": 1,
}

_REQUIRED_HTML_TEXT = {
    "federal-court-action-chart": (
        "Within 30 days (in Canada or in U.S.) or 60 days (elsewhere)",
        "Not later than 40 days before trial",
    ),
    "federal-court-simplified-action-chart": (
        "maximum of 50 questions",
        "At least 10 days before trial",
    ),
    "federal-court-judicial-review-chart": (
        "Within 30 days after decision is communicated to applicant",
        "Within 10 days after service of Respondent's record",
    ),
    "federal-court-motion-chart": (
        "At least 3 days before the hearing",
        "Within 10 days after being served with the moving party’s motion record",
        "Within 4 days of service of the responding party’s motion record",
    ),
    "federal-court-action-checklist": (
        "A statement of claim against his Majesty the King only",
        "Clearly indicated Simplified action in the heading",
    ),
    "federal-court-judicial-review-checklist": (
        "Used the proper form ( Form 301",
        "your application must be limited to one decision",
    ),
    "federal-court-bill-of-costs-guide": (
        "introduced amendments to Tariff B",
        "A x B + C",
        "at least 10 days before the date fixed for the assessment",
        "within 10 days after the assessment, serve and file a notice of motion",
    ),
    "federal-court-tariff-b-unit-value": (
        "unit value of the Tariff, effective April 1, 2026",
        "is 200",
    ),
    "federal-court-e-motion": (
        "Only confirmation of motion documents may be submitted using this service",
    ),
    "federal-court-e-order": (
        "Only draft order documents may be submitted using this service",
    ),
}


def _html_authority(
    generated: GeneratedGuidanceFamily,
    key: str,
) -> Authority:
    content = dict(generated.files)[f"authorities/{key}.yaml"]
    return Authority.model_validate(yaml.safe_load(content))


def _validate_html(generated: GeneratedGuidanceFamily) -> None:
    counts = dict(generated.record_counts)
    if counts != _EXPECTED_HTML_RECORD_COUNTS:
        raise RuntimeError(f"Federal Court practice record counts changed: {counts}")
    for key, required_fragments in _REQUIRED_HTML_TEXT.items():
        authority = _html_authority(generated, key)
        text = "\n".join(item.text or "" for item in authority.provisions)
        for fragment in required_fragments:
            if fragment not in text:
                raise RuntimeError(f"Federal Court {key} lost {fragment!r}")
    bill_text = "\n".join(
        item.text or ""
        for item in _html_authority(
            generated, "federal-court-bill-of-costs-guide"
        ).provisions
    )
    if "$180.00" in bill_text or "[5] Sample Bill of Costs" in bill_text:
        raise RuntimeError("Federal Court costs guide retained its stale sample")


def _fetch_general_guidelines() -> BinarySourceSnapshot:
    budget = SourceFetchBudget(
        max_requests=12,
        max_bytes=32 * 1024 * 1024,
        timeout_seconds=180,
    )
    return fetch_https_bytes(GENERAL_URL, policy=_PDF_POLICY, budget=budget)


def _general_authority(
    snapshot: BinarySourceSnapshot,
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> tuple[Authority, int]:
    sections = parse_numbered_pdf_guidance(
        snapshot.body,
        source_url=GENERAL_URL,
        title=GENERAL_TITLE,
        expected_page_count=27,
        toc_page_count=2,
        expected_paragraphs=GENERAL_PARAGRAPHS,
        repeated_headers=("June 20, 2025",),
    )
    source = GuidanceSourceSpec(
        key="federal-court-general-practice-guidelines",
        authority_id="authority.federal-court-general-practice-guidelines",
        title=GENERAL_TITLE,
        citation=(
            "Federal Court, Amended Consolidated General Practice Guidelines "
            "(June 20, 2025)"
        ),
        url=GENERAL_URL,
        minimum_records=42,
        kind="practice_direction",
        effective_on=GENERAL_EFFECTIVE_ON,
    )
    authority = build_guidance_authority(
        source,
        sections,
        verified_on=verified_on,
        verification_status=verification_status,
    )
    numbered = tuple(
        provision.pinpoint
        for provision in authority.provisions
        if provision.pinpoint.isdecimal()
    )
    if numbered != GENERAL_PARAGRAPHS:
        raise RuntimeError("Federal Court guideline paragraph structure changed")
    by_pinpoint = {item.pinpoint: item for item in authority.provisions}
    paragraph_19e = by_pinpoint.get("19 — (e)")
    if (
        paragraph_19e is None
        or paragraph_19e.parent_provision_id
        != by_pinpoint["19"].provision_id
    ):
        raise RuntimeError("Federal Court e-filing paragraph hierarchy changed")
    return authority, len(sections)


def _binary_provenance(snapshot: BinarySourceSnapshot) -> dict[str, object]:
    return {
        "requested_url": snapshot.requested_url,
        "redirect_urls": list(snapshot.redirect_urls),
        "final_url": snapshot.final_url,
        "raw_sha256": snapshot.raw_sha256,
        "raw_byte_length": snapshot.raw_byte_length,
        "content_type": snapshot.content_type,
    }


def _general_manifest(
    snapshot: BinarySourceSnapshot,
    authority: Authority,
    section_count: int,
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> bytes:
    records = [
        {
            "provision_id": item.provision_id,
            "pinpoint": item.pinpoint,
            "text_sha256": item.text_sha256,
        }
        for item in authority.provisions
    ]
    return canonical_bytes(
        {
            "schema_version": "1",
            "verified_on": verified_on.isoformat(),
            "verification_status": verification_status.value,
            "question_specific_metadata_added": False,
            "source_snapshot": _binary_provenance(snapshot),
            "source_identity": {
                "title": GENERAL_TITLE,
                "issued_on": "2025-06-20",
                "effective_on": GENERAL_EFFECTIVE_ON.isoformat(),
                "page_count": 27,
                "numbered_paragraphs": len(GENERAL_PARAGRAPHS),
            },
            "parser": {
                "name": "numbered-pdf-guidance-v2",
                "pypdf_version": version("pypdf"),
            },
            "extracted_records_sha256": hashlib.sha256(
                canonical_bytes(records)
            ).hexdigest(),
            "record_counts": {
                "sections": section_count,
                "provisions": len(authority.provisions),
            },
        }
    ) + b"\n"


def _generated(
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> tuple[dict[str, bytes], int]:
    html = generate_guidance_family(
        _HTML_FAMILY,
        verified_on=verified_on,
        verification_status=verification_status,
    )
    _validate_html(html)
    snapshot = _fetch_general_guidelines()
    general, section_count = _general_authority(
        snapshot,
        verified_on=verified_on,
        verification_status=verification_status,
    )
    files = dict(html.files)
    files[GENERAL_PATH] = authority_yaml(general).encode()
    files[GENERAL_MANIFEST_PATH] = _general_manifest(
        snapshot,
        general,
        section_count,
        verified_on=verified_on,
        verification_status=verification_status,
    )
    return files, html.total_records + len(general.provisions)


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
        ownership_manifest=GENERAL_MANIFEST_PATH,
        legacy_owned_paths=tuple(files),
        summary=(
            f"{len(_HTML_FAMILY.sources) + 1} Federal Court practice sources; "
            f"{record_count} records"
        ),
    )


if __name__ == "__main__":
    raise SystemExit(main())
