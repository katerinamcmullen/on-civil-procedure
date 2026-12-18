"""Build current Federal Court of Appeal practice records."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import yaml

from ontario_civil_procedure._official_guidance import (
    GeneratedGuidanceFamily,
    GuidanceFamilySpec,
    GuidanceSourceSpec,
    generate_guidance_family,
)
from ontario_civil_procedure._source_fetch import SourceFetchPolicy
from ontario_civil_procedure.model import Authority, VerificationStatus
from ontario_civil_procedure.source_update import (
    GeneratedUpdate,
    run_generated_update,
)

ROOT = Path(__file__).parents[1]
DEFAULT_SOURCE_ROOT = (
    ROOT / "data" / "canada" / "packages" / "federal-court-appeal-practice-v1"
)

CPD_URL = (
    "https://www.fca-caf.ca/en/pages/how-to-proceed-in-the-court/"
    "consolidated-practice-direction"
)
CPD_EFFECTIVE_ON = date(2026, 7, 9)
_FCA_ROOT = "https://www.fca-caf.ca/en/pages"
_SELF_REP_ROOT = f"{_FCA_ROOT}/helpful-resources-for-unrepresented-litigants"
_HOW_TO_ROOT = f"{_FCA_ROOT}/how-to-proceed-in-the-court"
_EXPECTED_CPD_PARAGRAPHS = (
    *(str(number) for number in range(1, 25)),
    "24.1",
    "24.2",
    *(str(number) for number in range(25, 29)),
    "28.1",
    *(str(number) for number in range(29, 34)),
    "33.1",
    "33.2",
    "33.3",
    *(str(number) for number in range(34, 47)),
    "46.1",
    "46.2",
    *(str(number) for number in range(47, 57)),
    "56.1",
    "57",
    "58",
    "58.1",
    *(str(number) for number in range(59, 65)),
    "64.1",
    *(str(number) for number in range(65, 70)),
)
_EXPECTED_RECORD_COUNTS = {
    "fca-consolidated-practice-direction": 156,
    "fca-appeal-jr-comparison": 1,
    "fca-procedural-charts": 52,
    "fca-document-examples": 19,
    "fca-hearing-guide": 3,
    "fca-costs-guide": 1,
    "fca-interpreter-guidance": 1,
    "fca-frequently-asked-questions": 5,
    "fca-registry-guidance": 1,
    "fca-e-filing-guide": 24,
    "fca-e-filing-introduction": 1,
    "fca-e-filing-terms": 3,
    "fca-e-filing-faq": 18,
}
_EXPECTED_CPD_SUBPARAGRAPHS = {
    "8": 5,
    "9": 4,
    "15": 4,
    "18": 3,
    "19": 4,
    "33": 6,
    "33.1": 5,
    "33.2": 5,
    "56": 9,
    "58": 4,
    "66": 2,
}
_PINPOINT = re.compile(r"\d+(?:\.\d+)*")

_FAMILY = GuidanceFamilySpec(
    sources=(
        GuidanceSourceSpec(
            key="fca-consolidated-practice-direction",
            authority_id="authority.fca-consolidated-practice-direction",
            title="Consolidated Practice Direction",
            citation=(
                "Federal Court of Appeal, Consolidated Practice Direction "
                "(July 9, 2026)"
            ),
            url=CPD_URL,
            minimum_records=24,
            kind="practice_direction",
            effective_on=CPD_EFFECTIVE_ON,
            excluded_roots=("Overview", "Index"),
            list_labels=True,
        ),
        GuidanceSourceSpec(
            key="fca-appeal-jr-comparison",
            authority_id="authority.fca-appeal-jr-comparison",
            title="Appeals and Applications for Judicial Review — Key Differences",
            citation=(
                "Federal Court of Appeal, Some key differences between appeals and "
                "applications for judicial review"
            ),
            url=(
                f"{_SELF_REP_ROOT}/some-key-differences-between-appeals-and-"
                "applications-for-judicial-review"
            ),
            minimum_records=1,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="fca-procedural-charts",
            authority_id="authority.fca-procedural-charts",
            title="Procedural Charts",
            citation="Federal Court of Appeal, Procedural Charts",
            url=f"{_SELF_REP_ROOT}/procedural-charts",
            minimum_records=1,
            table_columns=("Narrative", "Who", "Does what", "When", "Source"),
        ),
        GuidanceSourceSpec(
            key="fca-document-examples",
            authority_id="authority.fca-document-examples",
            title="Examples of Court Documents",
            citation="Federal Court of Appeal, Examples of Court Documents",
            url=f"{_SELF_REP_ROOT}/examples-of-court-documents",
            minimum_records=5,
            document_page_count=5,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="fca-hearing-guide",
            authority_id="authority.fca-hearing-guide",
            title="What to Expect at a Hearing",
            citation="Federal Court of Appeal, What to Expect at a Hearing",
            url=f"{_SELF_REP_ROOT}/what-to-expect-at-a-hearing",
            minimum_records=1,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="fca-costs-guide",
            authority_id="authority.fca-costs-guide",
            title="Costs",
            citation="Federal Court of Appeal, Costs",
            url=f"{_SELF_REP_ROOT}/costs",
            minimum_records=1,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="fca-interpreter-guidance",
            authority_id="authority.fca-interpreter-guidance",
            title="How to Request an Interpreter",
            citation="Federal Court of Appeal, How to Request an Interpreter",
            url=f"{_HOW_TO_ROOT}/how-to-request-an-interpreter",
            minimum_records=1,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="fca-frequently-asked-questions",
            authority_id="authority.fca-frequently-asked-questions",
            title="Frequently Asked Questions",
            citation="Federal Court of Appeal, Frequently Asked Questions",
            url=f"{_HOW_TO_ROOT}/frequently-asked-questions",
            minimum_records=5,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="fca-registry-guidance",
            authority_id="authority.fca-registry-guidance",
            title="What is the Registry?",
            citation="Federal Court of Appeal, What is the Registry?",
            url=f"{_FCA_ROOT}/about-the-court/what-is-the-registry",
            minimum_records=1,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="fca-e-filing-guide",
            authority_id="authority.fca-e-filing-guide",
            title="E-Filing Guide",
            citation="Federal Court of Appeal, E-Filing Guide",
            url="https://efiling.fca-caf.ca/en/online-access/guide",
            minimum_records=24,
            button_headings=True,
        ),
        GuidanceSourceSpec(
            key="fca-e-filing-introduction",
            authority_id="authority.fca-e-filing-introduction",
            title="E-Filing Welcome Screen",
            citation="Federal Court of Appeal, E-Filing Welcome Screen",
            url="https://efiling.fca-caf.ca/en/online-access/e-filing-intro",
            minimum_records=1,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="fca-e-filing-terms",
            authority_id="authority.fca-e-filing-terms",
            title="E-Filing Terms of Use",
            citation="Federal Court of Appeal, E-Filing System Terms of Use",
            url="https://efiling.fca-caf.ca/en/online-access/Terms-Of-Use",
            minimum_records=1,
            structured_paragraphs=False,
        ),
        GuidanceSourceSpec(
            key="fca-e-filing-faq",
            authority_id="authority.fca-e-filing-faq",
            title="E-Filing FAQ",
            citation="Federal Court of Appeal, E-Filing FAQ",
            url="https://efiling.fca-caf.ca/en/online-access/faq",
            minimum_records=18,
            button_headings=True,
            structured_paragraphs=False,
        ),
    ),
    manifest_path="manifests/federal-court-appeal-practice-sources-v1.json",
    fetch_policy=SourceFetchPolicy(
        allowed_hosts=frozenset({"www.fca-caf.ca", "efiling.fca-caf.ca"}),
        max_attempts=3,
        connect_timeout_seconds=20,
        response_timeout_seconds=60,
    ),
    max_requests=24,
    max_bytes=32 * 1024 * 1024,
    timeout_seconds=240,
    max_workers=4,
)


def _authority(generated: GeneratedGuidanceFamily, key: str) -> Authority:
    path = f"authorities/{key}.yaml"
    content = dict(generated.files)[path]
    return Authority.model_validate(yaml.safe_load(content))


def _validate(generated: GeneratedGuidanceFamily) -> None:
    counts = dict(generated.record_counts)
    if counts != _EXPECTED_RECORD_COUNTS:
        raise RuntimeError(f"Federal Court of Appeal record counts changed: {counts}")

    cpd = _authority(generated, "fca-consolidated-practice-direction")
    paragraphs = tuple(
        provision.pinpoint
        for provision in cpd.provisions
        if _PINPOINT.fullmatch(provision.pinpoint)
    )
    if paragraphs != _EXPECTED_CPD_PARAGRAPHS:
        raise RuntimeError("Federal Court of Appeal practice paragraphs changed")
    expected_subparagraphs = tuple(
        f"{parent} — ({chr(ord('a') + index)})"
        for parent, count in _EXPECTED_CPD_SUBPARAGRAPHS.items()
        for index in range(count)
    )
    subparagraphs = tuple(
        provision.pinpoint
        for provision in cpd.provisions
        if " — (" in provision.pinpoint
    )
    if subparagraphs != expected_subparagraphs:
        raise RuntimeError("Federal Court of Appeal practice subparagraphs changed")
    by_pinpoint = {item.pinpoint: item for item in cpd.provisions}
    for parent, last_child, continuation in (
        ("9", "9 — (d)", "The Court’s expectation"),
        ("15", "15 — (d)", "Electronic documents are at greater risk"),
        ("56", "56 — (i)", "For more information about the pilot project"),
    ):
        if continuation not in (by_pinpoint[parent].text or ""):
            raise RuntimeError(
                f"Federal Court of Appeal paragraph {parent} lost trailing text"
            )
        if continuation in (by_pinpoint[last_child].text or ""):
            raise RuntimeError(
                f"Federal Court of Appeal {last_child} absorbed parent text"
            )
    if cpd.effective_on != CPD_EFFECTIVE_ON:
        raise RuntimeError("Federal Court of Appeal practice date changed")
    if any(item.effective_on != CPD_EFFECTIVE_ON for item in cpd.provisions):
        raise RuntimeError("Federal Court of Appeal paragraph dates are incomplete")

    guide = _authority(generated, "fca-e-filing-guide")
    guide_text = "\n".join(item.text or "" for item in guide.provisions)
    for fragment in (
        "Using OCR to make a document searchable",
        "Adding bookmarks",
        "Filing deadlines (and what happens after a document is submitted)",
        "Please do not use the e-filing system to file confidential documents",
    ):
        if fragment not in guide_text and not any(
            fragment in item.pinpoint for item in guide.provisions
        ):
            raise RuntimeError(f"Federal Court of Appeal guide lost {fragment!r}")

    introduction = _authority(generated, "fca-e-filing-introduction")
    introduction_text = "\n".join(
        item.text or "" for item in introduction.provisions
    )
    for fragment in (
        "Use of the e-filing system is optional, not mandatory.",
        "I accept the Terms of Use",
    ):
        if fragment not in introduction_text:
            raise RuntimeError(
                f"Federal Court of Appeal e-filing welcome screen lost {fragment!r}"
            )

    terms = _authority(generated, "fca-e-filing-terms")
    terms_text = "\n".join(item.text or "" for item in terms.provisions)
    for fragment in (
        "Last Updated: 2026-07-09",
        "not considered successfully filed until accepted for filing",
        "solely responsible for meeting any applicable filing deadlines",
        "The E-Filing System does not provide for service",
        "confidential documents must not be uploaded",
    ):
        if fragment not in terms_text:
            raise RuntimeError(
                f"Federal Court of Appeal e-filing terms lost {fragment!r}"
            )

    e_filing_faq = _authority(generated, "fca-e-filing-faq")
    e_filing_faq_text = "\n".join(
        item.text or "" for item in e_filing_faq.provisions
    )
    for fragment in (
        "uses the Eastern Time Zone",
        "holiday (which includes a Saturday or a Sunday",
        "You may need to file paper copies",
        "select “letter” as an option",
    ):
        if fragment not in e_filing_faq_text:
            raise RuntimeError(
                f"Federal Court of Appeal e-filing FAQ lost {fragment!r}"
            )

    charts = _authority(generated, "fca-procedural-charts")
    chart_rows = {
        process: tuple(
            item
            for item in charts.provisions
            if item.pinpoint.startswith(f"Procedural Charts — {process} — item ")
        )
        for process in (
            "Appeals",
            "Applications for judicial review",
            "Motions - other than for leave to appeal",
            "Motions - for leave to appeal to the Federal Court of Appeal",
        )
    }
    if {key: len(value) for key, value in chart_rows.items()} != {
        "Appeals": 16,
        "Applications for judicial review": 14,
        "Motions - other than for leave to appeal": 9,
        "Motions - for leave to appeal to the Federal Court of Appeal": 6,
    }:
        raise RuntimeError("Federal Court of Appeal procedural chart rows changed")

    required_text = {
        "fca-appeal-jr-comparison": (
            "Source of the Federal Court of Appeal’s jurisdiction",
            "Notice of Appeal",
            "Notice of Application",
            "By its inclusion in the appeal book",
        ),
        "fca-procedural-charts": (
            "Appellant prepares the notice of appeal",
            "Any party may make a written request for material",
            "The Moving Party initiates a motion by a notice of motion",
            "If leave is required to appeal, it is normally sought by motion in writing",
        ),
        "fca-document-examples": (
            "Parties are not required to follow these examples",
            "AGREEMENT AS TO CONTENTS OF APPEAL BOOK",
            "PART I – STATEMENT OF FACTS",
            "PART IV – ORDER SOUGHT",
        ),
        "fca-hearing-guide": (
            "three judges hear most applications and appeals",
            "New evidence (i.e. information that was not presented",
            "If you do not understand what the judges have ordered or asked",
        ),
        "fca-costs-guide": (
            "Part 11 of the Federal Courts Rules",
            "ready to speak to the issue of costs",
            "assessed by an assessment officer",
        ),
        "fca-interpreter-guidance": (
            "as early as possible",
            "less than sixteen business days",
            "languages other than English and French",
        ),
        "fca-frequently-asked-questions": (
            "Registry Officers do not contact the parties to remind them",
            "Motions are usually dealt with in writing",
            "included in the appeal book",
        ),
        "fca-registry-guidance": (
            "Help parties locate forms",
            "Calculate filing deadlines",
            "Administer oaths and affirmations",
        ),
    }
    for key, required_fragments in required_text.items():
        text = "\n".join(
            item.text or "" for item in _authority(generated, key).provisions
        )
        for fragment in required_fragments:
            if fragment not in text:
                raise RuntimeError(f"Federal Court of Appeal {key} lost {fragment!r}")


def _generated(
    *,
    verified_on: date,
    verification_status: VerificationStatus,
) -> GeneratedGuidanceFamily:
    generated = generate_guidance_family(
        _FAMILY,
        verified_on=verified_on,
        verification_status=verification_status,
    )
    _validate(generated)
    return generated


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
    generated = _generated(
        verified_on=verified_on,
        verification_status=verification_status,
    )
    return GeneratedUpdate(
        files=generated.files,
        ownership_manifest=_FAMILY.manifest_path,
        legacy_owned_paths=tuple(relative for relative, _content in generated.files),
        summary=(
            f"{len(_FAMILY.sources)} Federal Court of Appeal practice sources; "
            f"{generated.total_records} records"
        ),
    )


if __name__ == "__main__":
    raise SystemExit(main())
