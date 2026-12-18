from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from statistics import mean, median
from typing import Any
from uuid import uuid4

from .benchmark_scoring import (
    CITATION_NORMALIZER_SHA256,
    BenchmarkScore,
    ExpectedBenchmark,
    ExpectedResult,
    ExpectedSourceReference,
    score_source_results,
)
from .codex import McpResult
from .evaluator_identity import evaluator_digest
from .mcp_web_comparison import (
    McpWebComparison,
    OfficialPageSnapshot,
    accepted_source_snapshot,
    comparison_claim_failures,
    comparison_reports,
    source_quality_metrics,
)
from .operational_question_corpus import (
    FEES_URL,
    OPERATIONAL_QUESTION_VERSION,
    OPERATIONAL_V1_QUESTIONS,
    RULES_URL,
    OperationalQuestion,
)
from .retrieval_evidence import evidence_call_failures, evidence_retrieval_report
from .source_evaluation import URL_IDENTITY_MAP_SHA256
from .source_snapshots import (
    FEES_CONTENT_SHA256,
    PROVINCIAL_PRACTICE_DIRECTION_CONTENT_SHA256,
    PROVINCIAL_PRACTICE_DIRECTION_URL,
    RULES_CONTENT_SHA256,
)
from .verified_source_snapshots import (
    load_verified_source_snapshots,
    source_url_key,
)

ROOT = Path(__file__).parents[1]
OPERATIONAL_BENCHMARK_VERSION = "operational-retrieval-v1.4"
_REGIONAL_SOURCE_MANIFEST = (
    ROOT
    / "data"
    / "ontario"
    / "packages"
    / "criminal-regional-v1"
    / "manifests"
    / "criminal-regional-sources-v1.json"
)
_REGIONAL_SOURCE_SNAPSHOTS = load_verified_source_snapshots(
    (_REGIONAL_SOURCE_MANIFEST,)
)


def _regional_page_digest(url: str) -> str:
    snapshot = _REGIONAL_SOURCE_SNAPSHOTS.pages.get(source_url_key(url))
    if snapshot is None:
        raise ValueError(f"regional source manifest has no digest for {url}")
    return snapshot.content_sha256

RULES_SOURCE = "Rules of Civil Procedure"
FORMS_SOURCE = "Rules of Civil Procedure Forms"
SCHEDULING_SOURCE = "Superior Court civil scheduling contact directory"
CALENDLY_SOURCE = "Superior Court civil and estates Calendly directory"
FILING_SOURCE = "File civil or Divisional Court documents online"
FEE_WAIVER_SOURCE = "Have your court fees waived"
CASE_CENTER_SOURCE = "Case Center guidance"
FEES_SOURCE = "Superior Court of Justice and Court of Appeal — Fees"
PROVINCIAL_SOURCE = "Consolidated Civil Provincial Practice Direction"
CENTRAL_WEST_SOURCE = "Consolidated Practice Direction for the Central West Region"
CENTRAL_EAST_SOURCE = "Consolidated Practice Direction for the Central East Region"
CENTRAL_WEST_URL = (
    "https://www.ontariocourts.ca/scj/practice_directions/"
    "consolidated-practice-direction-for-the-central-west-region/"
)
CENTRAL_EAST_URL = (
    "https://www.ontariocourts.ca/scj/practice_directions/"
    "consolidated-practice-direction-for-the-central-east-region/"
)

RULES_AUTHORITY = "authority.rules-of-civil-procedure"
FORMS_AUTHORITY = "authority.ontario-rules-civil-forms-catalog"
SCHEDULING_AUTHORITY = "authority.ontario-scj-civil-scheduling-directory"
CALENDLY_AUTHORITY = "authority.ontario-scj-civil-estates-calendly-directory"
FILING_AUTHORITY = "authority.ontario-civil-online-filing-guidance"
FEE_WAIVER_AUTHORITY = "authority.ontario-court-fee-waiver-guidance"
CASE_CENTER_AUTHORITY = "authority.ontario-scj-case-center-guidance"
FEES_AUTHORITY = "authority.oreg-293-92-superior-court-fees"
PROVINCIAL_AUTHORITY = "authority.scj-consolidated-civil-provincial-practice-direction"
CENTRAL_WEST_AUTHORITY = "authority.scj-central-west-consolidated-practice-direction"
CENTRAL_EAST_AUTHORITY = "authority.scj-central-east-consolidated-practice-direction"

OPERATIONAL_SOURCE_TITLES = (
    RULES_SOURCE,
    FORMS_SOURCE,
    SCHEDULING_SOURCE,
    CALENDLY_SOURCE,
    FILING_SOURCE,
    FEE_WAIVER_SOURCE,
    CASE_CENTER_SOURCE,
    FEES_SOURCE,
    PROVINCIAL_SOURCE,
    CENTRAL_WEST_SOURCE,
    CENTRAL_EAST_SOURCE,
)
OPERATIONAL_SOURCE_TITLES_BY_AUTHORITY = {
    RULES_AUTHORITY: RULES_SOURCE,
    FORMS_AUTHORITY: FORMS_SOURCE,
    "authority.ontario-rules-civil-form-content": FORMS_SOURCE,
    "authority.ontario-rules-civil-estate-form-content": FORMS_SOURCE,
    SCHEDULING_AUTHORITY: SCHEDULING_SOURCE,
    CALENDLY_AUTHORITY: CALENDLY_SOURCE,
    FILING_AUTHORITY: FILING_SOURCE,
    FEE_WAIVER_AUTHORITY: FEE_WAIVER_SOURCE,
    CASE_CENTER_AUTHORITY: CASE_CENTER_SOURCE,
    FEES_AUTHORITY: FEES_SOURCE,
    PROVINCIAL_AUTHORITY: PROVINCIAL_SOURCE,
    CENTRAL_WEST_AUTHORITY: CENTRAL_WEST_SOURCE,
    CENTRAL_EAST_AUTHORITY: CENTRAL_EAST_SOURCE,
}
_PAGE_SNAPSHOTS = {
    PROVINCIAL_PRACTICE_DIRECTION_URL: (
        PROVINCIAL_PRACTICE_DIRECTION_CONTENT_SHA256
    ),
    CENTRAL_WEST_URL: _regional_page_digest(CENTRAL_WEST_URL),
    CENTRAL_EAST_URL: _regional_page_digest(CENTRAL_EAST_URL),
}


@dataclass(frozen=True, slots=True)
class OperationalReference:
    provision_id: str
    authority_id: str
    source: str
    pinpoint: str
    equivalent_pinpoints: tuple[str, ...] = ()
    exact_pinpoint: bool = True
    form_id: str | None = None


@dataclass(frozen=True, slots=True)
class OperationalExpectedBenchmark:
    common: ExpectedBenchmark
    required_provision_ids: frozenset[str]
    required_authority_ids: frozenset[str]
    required_form_ids: frozenset[str] = frozenset()
    acceptable_evidence_ids: tuple[tuple[str, frozenset[str]], ...] = ()


def _ref(
    provision_id: str,
    authority_id: str,
    source: str,
    pinpoint: str,
    *,
    equivalent_pinpoints: tuple[str, ...] = (),
    exact_pinpoint: bool = True,
) -> OperationalReference:
    return OperationalReference(
        provision_id,
        authority_id,
        source,
        pinpoint,
        equivalent_pinpoints,
        exact_pinpoint,
    )


_EXPECTED_REFERENCES: dict[str, tuple[OperationalReference, ...]] = {
    "form-16c-current-version": (
        _ref(
            "provision.ontario-civil-form.16c-2022-08-01",
            FORMS_AUTHORITY,
            FORMS_SOURCE,
            "Form 16C (August 1, 2022 version)",
        ),
        _ref(
            "provision.ontario-civil-form.16c-2005-11-01",
            FORMS_AUTHORITY,
            FORMS_SOURCE,
            "Form 16C (November 1, 2005 version)",
        ),
        _ref("provision.rules-16.09", RULES_AUTHORITY, RULES_SOURCE, "16.09"),
    ),
    "form-53-current-and-future-version": (
        _ref(
            "provision.ontario-civil-form.53-2024-09-01",
            FORMS_AUTHORITY,
            FORMS_SOURCE,
            "Form 53 (September 1, 2024 version)",
        ),
        _ref(
            "provision.ontario-civil-form.53-2026-06-01",
            FORMS_AUTHORITY,
            FORMS_SOURCE,
            "Form 53 (June 1, 2026 version)",
        ),
    ),
    "form-1a-downloads": (
        _ref(
            "provision.ontario-civil-form.1a-2020-09-01",
            FORMS_AUTHORITY,
            FORMS_SOURCE,
            "Form 1A (September 1, 2020 version)",
        ),
    ),
    "form-37b-downloads": (
        _ref(
            "provision.ontario-civil-form.37b-2024-05-15",
            FORMS_AUTHORITY,
            FORMS_SOURCE,
            "Form 37B (May 15, 2024 version)",
        ),
        _ref(
            "provision.rules-37.10.1",
            RULES_AUTHORITY,
            RULES_SOURCE,
            "37.10.1",
        ),
    ),
    "form-60a-downloads": (
        _ref(
            "provision.ontario-civil-form.60a-2025-05-01",
            FORMS_AUTHORITY,
            FORMS_SOURCE,
            "Form 60A (May 1, 2025 version)",
        ),
    ),
    "form-64a-downloads": (
        _ref(
            "provision.ontario-civil-form.64a-2020-09-01",
            FORMS_AUTHORITY,
            FORMS_SOURCE,
            "Form 64A (September 1, 2020 version)",
        ),
    ),
    "brampton-short-motion-booking": (
        _ref(
            "provision.ontario-civil-calendly.central-west-region-brampton-civil-regular-motions-less-than-1-hour-before-a-judge",
            CALENDLY_AUTHORITY,
            CALENDLY_SOURCE,
            "Central West Region — Brampton — Civil – Regular Motions (less than 1 hour) before a Judge",
        ),
        _ref(
            "provision.ontario-civil-scheduling.scj-locations-brampton-regular-motions",
            SCHEDULING_AUTHORITY,
            SCHEDULING_SOURCE,
            "Brampton — Civil Scheduling Events — Regular Motions",
        ),
        _ref(
            "provision.scj-central-west-pd-23-to-25-civil-calendly",
            CENTRAL_WEST_AUTHORITY,
            CENTRAL_WEST_SOURCE,
            "23",
            equivalent_pinpoints=("Part 1, paragraphs 23 to 25, civil matters",),
        ),
    ),
    "newmarket-civil-pretrial-contact": (
        _ref(
            "provision.ontario-civil-scheduling.scj-locations-newmarket-pre-trials",
            SCHEDULING_AUTHORITY,
            SCHEDULING_SOURCE,
            "Newmarket — Civil Scheduling Events — Pre-trials",
        ),
    ),
    "hamilton-long-motion-contact": (
        _ref(
            "provision.ontario-civil-scheduling.scj-locations-hamilton-sopinka-motions",
            SCHEDULING_AUTHORITY,
            SCHEDULING_SOURCE,
            "Hamilton (John Sopinka) — Civil Scheduling Events — Motions",
        ),
    ),
    "london-civil-trial-contact": (
        _ref(
            "provision.ontario-civil-scheduling.scj-locations-london-trials",
            SCHEDULING_AUTHORITY,
            SCHEDULING_SOURCE,
            "London — Civil Scheduling Events — Trials",
        ),
    ),
    "ottawa-short-motion-calendly": (
        _ref(
            "provision.ontario-civil-calendly.east-region-ottawa-civil-short-motions",
            CALENDLY_AUTHORITY,
            CALENDLY_SOURCE,
            "East Region — Ottawa — Civil – Short Motions",
        ),
    ),
    "sudbury-civil-pretrial-calendly": (
        _ref(
            "provision.ontario-civil-calendly.northeast-region-sudbury-civil-pre-trial-conferences",
            CALENDLY_AUTHORITY,
            CALENDLY_SOURCE,
            "Northeast Region — Sudbury — Civil – Pre-Trial Conferences",
        ),
    ),
    "northwest-virtual-trial-pretrial-calendly": (
        _ref(
            "provision.ontario-civil-calendly.northwest-region-regional-civil-pre-trials-for-matters-proceeding-during-the-northwest-re-679156b16f",
            CALENDLY_AUTHORITY,
            CALENDLY_SOURCE,
            "Northwest Region — Regional — Civil – Pre-trials for matters proceeding during the Northwest Region Virtual Civil Trial Sittings",
        ),
    ),
    "toronto-civil-practice-court-calendly": (
        _ref(
            "provision.ontario-civil-calendly.toronto-toronto-civil-civil-practice-court",
            CALENDLY_AUTHORITY,
            CALENDLY_SOURCE,
            "Toronto — Toronto — Civil – Civil Practice Court",
        ),
    ),
    "toronto-estates-scheduling-calendly": (
        _ref(
            "provision.ontario-civil-calendly.toronto-toronto-estates-9-30-am-scheduling-appointment",
            CALENDLY_AUTHORITY,
            CALENDLY_SOURCE,
            "Toronto — Toronto — Estates – 9:30 AM Scheduling Appointment",
        ),
    ),
    "outside-toronto-fee-waiver-issuance": (
        _ref(
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-fee-waiver-notice",
            FILING_AUTHORITY,
            FILING_SOURCE,
            "Documents you can file online (outside of Toronto) — Fee waiver notice",
        ),
        _ref(
            "provision.ontario-court-fee-waiver.section.how-to-apply-step-4-submit-your-request-submit-online",
            FEE_WAIVER_AUTHORITY,
            FEE_WAIVER_SOURCE,
            "How to apply — Step 4: Submit your request — Submit online",
        ),
        _ref("provision.rules-4.05.2", RULES_AUTHORITY, RULES_SOURCE, "4.05.2"),
    ),
    "near-deadline-filing-exception": (
        _ref(
            "provision.scj-civil-pd-11",
            PROVINCIAL_AUTHORITY,
            PROVINCIAL_SOURCE,
            "11",
        ),
        _ref(
            "provision.scj-central-east-pd-11-to-14",
            CENTRAL_EAST_AUTHORITY,
            CENTRAL_EAST_SOURCE,
            "11",
            equivalent_pinpoints=("Part 1, paragraphs 11 to 14, civil matters",),
        ),
    ),
    "online-submission-status": (
        _ref(
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-after-you-submit",
            FILING_AUTHORITY,
            FILING_SOURCE,
            "Documents you can file online (Toronto region) — After you submit",
        ),
        _ref(
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-after-you-submit-if-your-documents-are-accepted",
            FILING_AUTHORITY,
            FILING_SOURCE,
            "Documents you can file online (Toronto region) — After you submit — If your documents are accepted",
        ),
        _ref(
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-after-you-submit-if-your-documents-are-rejected",
            FILING_AUTHORITY,
            FILING_SOURCE,
            "Documents you can file online (Toronto region) — After you submit — If your documents are rejected",
        ),
    ),
    "rejected-online-filing-correction": (
        _ref(
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-after-you-submit-if-your-documents-are-rejected",
            FILING_AUTHORITY,
            FILING_SOURCE,
            "Documents you can file online (Toronto region) — After you submit — If your documents are rejected",
        ),
        _ref(
            "provision.rules-4.05.2.1",
            RULES_AUTHORITY,
            RULES_SOURCE,
            "4.05.2.1",
        ),
    ),
    "online-filing-unavailable-document": (
        _ref(
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-civil-claims-online",
            FILING_AUTHORITY,
            FILING_SOURCE,
            "Documents you can file online (outside of Toronto) — Civil claims online",
        ),
        _ref(
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-civil-submissions-online",
            FILING_AUTHORITY,
            FILING_SOURCE,
            "Documents you can file online (outside of Toronto) — Civil submissions online",
        ),
        _ref("provision.rules-4.05.2", RULES_AUTHORITY, RULES_SOURCE, "4.05.2"),
    ),
    "sealed-document-filing-route": (
        _ref(
            "provision.scj-civil-pd-11",
            PROVINCIAL_AUTHORITY,
            PROVINCIAL_SOURCE,
            "11",
        ),
    ),
    "online-filing-payment-and-receipt": (
        _ref(
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-how-to-file-online-before-you-submit",
            FILING_AUTHORITY,
            FILING_SOURCE,
            "Documents you can file online (outside of Toronto) — How to file online — Before you submit",
        ),
        _ref(
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-after-you-submit-after-you-submit-a-docu-0b328512bd",
            FILING_AUTHORITY,
            FILING_SOURCE,
            "Documents you can file online (outside of Toronto) — After you submit — After you submit a document through Civil Submissions Online",
        ),
    ),
    "case-center-filing-versus-upload": (
        _ref(
            "provision.ontario-scj-case-center.requirements-for-uploading-file-documents-first-upload-to-case-center-second",
            CASE_CENTER_AUTHORITY,
            CASE_CENTER_SOURCE,
            "Requirements for Uploading — File documents first, upload to Case Center second",
        ),
        _ref(
            "provision.rules-4.05.3",
            RULES_AUTHORITY,
            RULES_SOURCE,
            "4.05.3",
        ),
    ),
    "case-center-missing-invitation": (
        _ref(
            "provision.ontario-scj-case-center.accessing-your-case-overview",
            CASE_CENTER_AUTHORITY,
            CASE_CENTER_SOURCE,
            "Accessing Your Case — Overview",
        ),
    ),
    "case-center-accepted-materials-only": (
        _ref(
            "provision.ontario-scj-case-center.requirements-for-uploading-file-documents-first-upload-to-case-center-second",
            CASE_CENTER_AUTHORITY,
            CASE_CENTER_SOURCE,
            "Requirements for Uploading — File documents first, upload to Case Center second",
        ),
        _ref(
            "provision.rules-4.05.3",
            RULES_AUTHORITY,
            RULES_SOURCE,
            "4.05.3",
        ),
    ),
    "case-center-upload-deadline": (
        _ref(
            "provision.rules-4.05.3",
            RULES_AUTHORITY,
            RULES_SOURCE,
            "4.05.3",
        ),
        _ref(
            "provision.ontario-scj-case-center.requirements-for-uploading-overview",
            CASE_CENTER_AUTHORITY,
            CASE_CENTER_SOURCE,
            "Requirements for Uploading — Overview",
        ),
    ),
    "case-center-do-not-delete": (
        _ref(
            "provision.ontario-scj-case-center.case-center-overview",
            CASE_CENTER_AUTHORITY,
            CASE_CENTER_SOURCE,
            "Case Center — Overview",
        ),
    ),
    "case-center-document-organization": (
        _ref(
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-uploading-a-document-to-case-center",
            CASE_CENTER_AUTHORITY,
            CASE_CENTER_SOURCE,
            "How to Organize & Upload Documents — Uploading a document to Case Center",
        ),
        _ref(
            "provision.ontario-scj-case-center.requirements-for-uploading-document-proposed-to-become-an-exhibit-at-trial",
            CASE_CENTER_AUTHORITY,
            CASE_CENTER_SOURCE,
            "Requirements for Uploading — Document proposed to become an Exhibit at Trial",
        ),
        _ref(
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-uploading-draft-orders-and-forms-with-fillable-fields-in-01842dbfa4",
            CASE_CENTER_AUTHORITY,
            CASE_CENTER_SOURCE,
            "How to Organize & Upload Documents — Uploading draft orders and forms with fillable fields into Case Center",
        ),
    ),
    "case-center-support-contact": (
        _ref(
            "provision.ontario-scj-case-center.case-center-contact-information-for-case-center-support",
            CASE_CENTER_AUTHORITY,
            CASE_CENTER_SOURCE,
            "Case Center — Contact Information for Case Center Support",
        ),
    ),
    "case-center-in-person-hearing-use": (
        _ref(
            "provision.ontario-scj-case-center.case-center-overview",
            CASE_CENTER_AUTHORITY,
            CASE_CENTER_SOURCE,
            "Case Center — Overview",
        ),
        _ref(
            "provision.ontario-scj-case-center.how-to-use-case-center-effectively-during-your-appearance-refer-the-judicial-official-to-2d3f7bb434",
            CASE_CENTER_AUTHORITY,
            CASE_CENTER_SOURCE,
            "How to Use Case Center Effectively During Your Appearance — Refer the judicial official to a specific page in your materials",
        ),
    ),
    "fee-statement-of-claim": (
        _ref(
            "provision.oreg-293-92-1-1-1-i",
            FEES_AUTHORITY,
            FEES_SOURCE,
            "section 1 (1), paragraph 1, subparagraph i",
        ),
    ),
    "fee-notice-of-motion": (
        _ref(
            "provision.oreg-293-92-section-1-1-paragraph-3-subparagraph-iv",
            FEES_AUTHORITY,
            FEES_SOURCE,
            "section 1 (1), paragraph 3, subparagraph iv",
        ),
        _ref(
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-how-to-file-online-fees",
            FILING_AUTHORITY,
            FILING_SOURCE,
            "Documents you can file online (outside of Toronto) — How to file online — Fees",
        ),
        _ref(
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-fee-waiver-notice",
            FILING_AUTHORITY,
            FILING_SOURCE,
            "Documents you can file online (outside of Toronto) — Fee waiver notice",
        ),
        _ref(
            "provision.ontario-court-fee-waiver.section.how-to-apply-step-4-submit-your-request-submit-online",
            FEE_WAIVER_AUTHORITY,
            FEE_WAIVER_SOURCE,
            "How to apply — Step 4: Submit your request — Submit online",
        ),
    ),
    "fee-final-order-appeal": (
        _ref(
            "provision.oreg-293-92-section-1-1-paragraph-3-subparagraph-xii",
            FEES_AUTHORITY,
            FEES_SOURCE,
            "section 1 (1), paragraph 3, subparagraph xii",
        ),
    ),
    "fee-court-certificate": (
        _ref(
            "provision.oreg-293-92-section-1-1-paragraph-1-subparagraph-v",
            FEES_AUTHORITY,
            FEES_SOURCE,
            "section 1 (1), paragraph 1, subparagraph v",
        ),
    ),
    "fee-construction-claim-threshold": (
        _ref(
            "provision.oreg-293-92-3-1-1-to-2-i",
            FEES_AUTHORITY,
            FEES_SOURCE,
            "section 3 (1), paragraphs 1 and 2 i",
        ),
    ),
    "fee-2027-adjustment-and-waiver": (
        _ref(
            "provision.oreg-293-92-6-1",
            FEES_AUTHORITY,
            FEES_SOURCE,
            "section 6 (1)",
        ),
        _ref(
            "provision.ontario-court-fee-waiver.section.overview",
            FEE_WAIVER_AUTHORITY,
            FEE_WAIVER_SOURCE,
            "Overview",
        ),
    ),
}


def operational_questions(
    case_ids: tuple[str, ...] | None = None,
) -> tuple[OperationalQuestion, ...]:
    selected_ids = (
        tuple(question.scenario_id for question in OPERATIONAL_V1_QUESTIONS)
        if case_ids is None
        else case_ids
    )
    by_id = {question.scenario_id: question for question in OPERATIONAL_V1_QUESTIONS}
    unknown = set(selected_ids) - by_id.keys()
    if unknown:
        raise ValueError(f"unknown operational question: {', '.join(sorted(unknown))}")
    return tuple(by_id[case_id] for case_id in selected_ids)


def expected_operational_benchmark(
    case_ids: tuple[str, ...] | None = None,
) -> OperationalExpectedBenchmark:
    questions = operational_questions(case_ids)
    results: dict[str, ExpectedResult] = {}
    provision_ids: set[str] = set()
    authority_ids: set[str] = set()
    official_urls: list[str] = []
    for question in questions:
        references = _EXPECTED_REFERENCES[question.scenario_id]
        results[question.scenario_id] = ExpectedResult(
            source_references=tuple(
                ExpectedSourceReference(
                    reference.source,
                    reference.pinpoint,
                    exact_pinpoint=reference.exact_pinpoint,
                    equivalent_pinpoints=operational_equivalent_pinpoints(reference),
                )
                for reference in references
            )
        )
        provision_ids.update(reference.provision_id for reference in references)
        authority_ids.update(reference.authority_id for reference in references)
        for url in question.official_source_urls:
            if url not in official_urls:
                official_urls.append(url)
    return OperationalExpectedBenchmark(
        common=ExpectedBenchmark(
            results=results,
            required_official_urls=tuple(official_urls),
        ),
        required_provision_ids=frozenset(provision_ids),
        required_authority_ids=frozenset(authority_ids),
    )


_FEE_CITATION_EQUIVALENTS = {
    "section 1 (1), paragraph 1, subparagraph i": (
        "O. Reg. 293/92, s. 1(1), para. 1, subpara. i",
        "O. Reg. 293/92, s. 1(1), para. 1(i)",
        "s. 1(1), item 1(i)",
    ),
    "section 1 (1), paragraph 3, subparagraph iv": (
        "O. Reg. 293/92, s. 1(1), para. 3, subpara. iv",
        "O. Reg. 293/92, s. 1(1), para. 3(iv)",
    ),
    "section 1 (1), paragraph 3, subparagraph xii": (
        "O. Reg. 293/92, s. 1(1), para. 3, subpara. xii",
        "O. Reg. 293/92, s. 1(1), para. 3(xii)",
    ),
    "section 1 (1), paragraph 1, subparagraph v": (
        "O. Reg. 293/92, s. 1(1), para. 1, subpara. v",
        "O. Reg. 293/92, s. 1(1), para. 1(v)",
        "section 1 (1), paragraph 1 v",
    ),
    "section 3 (1), paragraphs 1 and 2 i": (
        "O. Reg. 293/92, s. 3(1), paras. 1 and 2(i)",
        "section 3 (1), paragraph 1; section 3 (1), paragraph 2, subparagraph i",
        "O. Reg. 293/92, s. 3(1)1 and s. 3(1)2 i",
    ),
    "section 6 (1)": ("O. Reg. 293/92, s. 6(1)",),
}


def operational_equivalent_pinpoints(
    reference: OperationalReference,
) -> tuple[str, ...]:
    values = list(reference.equivalent_pinpoints)
    if reference.source == FILING_SOURCE:
        parts = reference.pinpoint.split(" — ")
        if len(parts) > 2:
            values.append(" — ".join((parts[0], parts[-1])))
    if reference.source == CALENDLY_SOURCE:
        parts = reference.pinpoint.split(" — ")
        if len(parts) == 3 and parts[1].casefold() != "regional":
            values.append(" — ".join(parts[1:]))
    if reference.source in {
        SCHEDULING_SOURCE,
        FEE_WAIVER_SOURCE,
        CASE_CENTER_SOURCE,
    }:
        leaf = reference.pinpoint.rsplit(" — ", 1)[-1]
        if leaf != reference.pinpoint:
            values.append(leaf)
            if leaf.casefold() == "overview":
                values.append(reference.pinpoint.rsplit(" — ", 1)[0])
        if reference.source == SCHEDULING_SOURCE:
            values.extend(
                (
                    f"Civil Scheduling Contact Information — {leaf}",
                    f"Civil Scheduling Contact Information — “{leaf}” row",
                )
            )
    if reference.source == FEES_SOURCE:
        values.extend(_FEE_CITATION_EQUIVALENTS.get(reference.pinpoint, ()))
        values.extend(_fee_citation_equivalents(reference.pinpoint))
    return tuple(dict.fromkeys(values))


def _fee_citation_equivalents(pinpoint: str) -> tuple[str, ...]:
    match = re.fullmatch(
        r"section (\d+) \((\d+)\), paragraph (\d+)"
        r"(?:, subparagraph ([ivxlcdm]+))?",
        pinpoint,
    )
    if match is None:
        return ()
    section, subsection, paragraph, subparagraph = match.groups()
    prefix = f"O. Reg. 293/92, s. {section}({subsection})"
    if subparagraph is None:
        return (f"{prefix}, para. {paragraph}",)
    return (
        f"{prefix}, para. {paragraph}, subpara. {subparagraph}",
        f"{prefix}, para. {paragraph}({subparagraph})",
        f"s. {section}({subsection}), item {paragraph}({subparagraph})",
    )


def score_operational_research(
    response: dict[str, Any],
    expected: OperationalExpectedBenchmark,
) -> BenchmarkScore:
    return score_source_results(response, expected.common)


def operational_mcp_failures(
    _response: dict[str, Any],
    expected: OperationalExpectedBenchmark,
    mcp_results: tuple[McpResult, ...] = (),
) -> tuple[str, ...]:
    return evidence_call_failures(
        mcp_results,
        required_provision_ids=expected.required_provision_ids,
        required_authority_ids=expected.required_authority_ids,
        required_form_ids=expected.required_form_ids,
        acceptable_evidence_ids=dict(expected.acceptable_evidence_ids),
    )


def operational_mcp_evidence(
    expected: OperationalExpectedBenchmark,
    mcp_results: tuple[McpResult, ...] = (),
) -> dict[str, Any]:
    return evidence_retrieval_report(
        mcp_results,
        required_provision_ids=expected.required_provision_ids,
        required_authority_ids=expected.required_authority_ids,
        required_form_ids=expected.required_form_ids,
        acceptable_evidence_ids=dict(expected.acceptable_evidence_ids),
    )


def response_schema(
    question: OperationalQuestion,
    *,
    source_titles: tuple[str, ...] = OPERATIONAL_SOURCE_TITLES,
) -> dict[str, Any]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {
            "results": {
                "type": "array",
                "minItems": 1,
                "maxItems": 1,
                "items": {
                    "type": "object",
                    "properties": {
                        "scenario_id": {
                            "type": "string",
                            "const": question.scenario_id,
                        },
                        "answer": {"type": "string", "maxLength": 1200},
                        "source_references": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": 8,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "source": {
                                        "type": "string",
                                        "enum": list(source_titles),
                                    },
                                    "pinpoint": {
                                        "type": "string",
                                        "minLength": 1,
                                        "maxLength": 220,
                                    },
                                },
                                "required": ["source", "pinpoint"],
                                "additionalProperties": False,
                            },
                        },
                    },
                    "required": ["scenario_id", "answer", "source_references"],
                    "additionalProperties": False,
                },
            },
            "official_urls": {
                "type": "array",
                "minItems": 1,
                "items": {"type": "string"},
            },
        },
        "required": ["results", "official_urls"],
        "additionalProperties": False,
    }


def mcp_prompt(
    question: OperationalQuestion,
    *,
    source_references_are_exhaustive: bool = True,
) -> str:
    return _prompt(
        question,
        retrieval="the configured court-procedure MCP tools only",
        source_references_are_exhaustive=source_references_are_exhaustive,
    )


def web_prompt(
    question: OperationalQuestion,
    *,
    source_references_are_exhaustive: bool = True,
) -> str:
    return _prompt(
        question,
        retrieval="live web search and current official sources only",
        source_references_are_exhaustive=source_references_are_exhaustive,
    )


def _prompt(
    question: OperationalQuestion,
    *,
    retrieval: str,
    source_references_are_exhaustive: bool,
) -> str:
    source_reporting = _source_reporting_prompt(
        source_references_are_exhaustive
    )
    return f"""\
Use {retrieval}. Do not inspect local repository files or use another retrieval
channel.

QUESTION: {question.question}

Return one result with scenario_id `{question.scenario_id}`. Keep the answer to
at most 100 words. The answer is retained for human inspection but is not
semantically scored. {source_reporting} In
`official_urls`, include the direct current official page for every source used.
When a provision or form has its own official page or download, use that URL
instead of an authority index or forms catalogue.
Return only the requested JSON.
"""


def _source_reporting_prompt(source_references_are_exhaustive: bool) -> str:
    if source_references_are_exhaustive:
        scope = "Cite only the official sections needed for the answer."
    else:
        scope = (
            "Cite every official source needed to address each distinct "
            "requirement in the question, and no others, even when the short "
            "answer summarizes it."
        )
    return (
        f"{scope} In `source_references`, use a source title allowed by the "
        "schema and the exact numbered provision, catalogue label, directory "
        "row, or page heading. Use one object for each source and pinpoint; "
        "do not combine multiple provisions or headings in one object. Use the "
        "shortest exact locator: do not repeat the source or page title inside "
        "the pinpoint. Copy the source title belonging to the retrieved record; "
        "do not substitute a different court, form collection, or direction. When "
        "several relevant subprovisions share a governing parent rule or "
        "section, cite that narrowest common parent instead of listing every "
        "subprovision. Before returning, check that every independently "
        "requested rule, form, report, certificate, direction, protocol, or "
        "guide used in the answer has its own source reference and direct "
        "official URL. A URL without a matching source reference is incomplete."
    )


def comparison(case_id: str) -> McpWebComparison:
    question = operational_questions((case_id,))[0]
    return McpWebComparison(
        benchmark_id=f"{OPERATIONAL_BENCHMARK_VERSION}-{case_id}",
        description="Compare MCP and official-web retrieval for one operational question.",
        scope=(
            "The same raw operational question, model, reasoning effort, and "
            "structured source-reporting schema on both arms. Only retrieval "
            "access differs. Exact source selection, MCP evidence, official "
            "links, and elapsed time are measured; answer prose is not scored."
            " URLs are diagnostics only and do not affect points or passes."
        ),
        temporary_prefix="ontario-operational-retrieval-",
        response_schema=response_schema(question),
        mcp_prompt=lambda: mcp_prompt(question),
        web_prompt=lambda: web_prompt(question),
        expected=lambda: expected_operational_benchmark((case_id,)),
        score=score_operational_research,
        mcp_failures=operational_mcp_failures,
        mcp_evidence=operational_mcp_evidence,
        reasoning="medium",
        official_page_snapshots=operational_page_snapshots(question),
        oracle_sha256=_oracle_sha256(question),
        evaluator=evaluator_metadata(),
        rules_content_sha256=RULES_CONTENT_SHA256,
        fees_content_sha256=(
            FEES_CONTENT_SHA256 if FEES_URL in question.official_source_urls else None
        ),
    )


def evaluator_metadata() -> dict[str, str]:
    return {
        "version": OPERATIONAL_BENCHMARK_VERSION,
        "evaluator_sha256": _evaluator_sha256(),
        "citation_normalizer_sha256": CITATION_NORMALIZER_SHA256,
        "url_identity_map_sha256": URL_IDENTITY_MAP_SHA256,
    }


def assemble_operational_comparison_report(
    *,
    questions: tuple[OperationalQuestion, ...],
    reports: tuple[dict[str, Any], ...],
    model: str,
    reasoning: str,
    skip_web: bool,
    benchmark_version: str,
    question_corpus: str,
    evaluator: dict[str, str],
    source_snapshot: dict[str, Any],
    question_metadata: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if len(questions) != len(reports):
        raise ValueError("one comparison report is required per question")
    per_question = tuple(
        {
            "scenario_id": question.scenario_id,
            "topic": question.topic,
            "audience": question.audience,
            "question": question.question,
            **(question_metadata or {}).get(question.scenario_id, {}),
            **report,
        }
        for question, report in zip(questions, reports, strict=True)
    )
    completed = all(report.get("completed") is True for report in reports)
    mcp_score, mcp_maximum = _score_totals(reports, "mcp")
    web_score, web_maximum = _score_totals(reports, "web")
    mcp_passed = sum(report.get("mcp", {}).get("passed") is True for report in reports)
    web_passed = sum(report.get("web", {}).get("passed") is True for report in reports)
    evidence_complete = sum(
        report.get("mcp", {}).get("evidence", {}).get("complete") is True
        for report in reports
    )
    diagnostic_failures: list[str] = []
    if not completed:
        diagnostic_failures.append("at least one question did not complete")
    if evidence_complete != len(questions):
        diagnostic_failures.append(
            "MCP evidence did not expose every required source record"
        )
    failures = list(diagnostic_failures)
    web_valid = all(report.get("web", {}).get("valid") is True for report in reports)
    if skip_web:
        failures.append("MCP-only diagnostic cannot establish a comparative claim")
    else:
        if not web_valid:
            failures.append("at least one web arm was not a valid comparison run")
        if mcp_score <= web_score:
            failures.append("MCP aggregate common score did not exceed web")
    mcp_times = _elapsed_values(reports, "mcp")
    web_times = _elapsed_values(reports, "web")
    paired = tuple(
        float(report["mcp"]["elapsed_seconds"])
        - float(report["web"]["elapsed_seconds"])
        for report in reports
        if isinstance(report.get("mcp"), dict)
        and isinstance(report.get("web"), dict)
        and isinstance(report["mcp"].get("elapsed_seconds"), (int, float))
        and isinstance(report["web"].get("elapsed_seconds"), (int, float))
    )
    failure_classification = classify_operational_failures(questions, reports)
    mcp_release = _shared_mcp_release(reports)
    return {
        "completed": completed,
        "benchmark_id": benchmark_version
        + ("-mcp-only-diagnostic" if skip_web else ""),
        "comparison_mode": "mcp_only_diagnostic" if skip_web else "paired",
        "question_corpus": question_corpus,
        "questions": len(questions),
        "model": model,
        "reasoning": reasoning,
        "execution_run_id": uuid4().hex,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "evaluator": evaluator,
        "source_snapshot": source_snapshot,
        **({} if mcp_release is None else {"mcp_release": mcp_release}),
        "retrieval_quality": {
            "score_policy": "citations-only-v1",
            "mcp": {
                "strict_source_output_passes": mcp_passed,
                "common_score": mcp_score,
                "common_score_maximum": mcp_maximum,
                "evidence_complete": evidence_complete,
            },
            **(
                {}
                if skip_web
                else {
                    "web": {
                        "strict_source_output_passes": web_passed,
                        "common_score": web_score,
                        "common_score_maximum": web_maximum,
                    },
                    "paired_score": _paired_score(reports),
                }
            ),
        },
        "latency_seconds": {
            "mcp": _latency_summary(mcp_times),
            **({} if skip_web else {"web": _latency_summary(web_times)}),
            **(
                {}
                if skip_web
                else {
                    "paired": {
                        "mcp_faster": sum(value < 0 for value in paired),
                        "web_faster": sum(value > 0 for value in paired),
                        "ties": sum(value == 0 for value in paired),
                        "median_mcp_minus_web": (
                            round(median(paired), 3) if paired else None
                        ),
                    }
                }
            ),
        },
        "claim_passed": not failures,
        "claim_failures": failures,
        "failure_classification": failure_classification,
        **({"diagnostic_passed": not diagnostic_failures} if skip_web else {}),
        "per_question": list(per_question),
    }


def _shared_mcp_release(
    reports: tuple[dict[str, Any], ...],
) -> dict[str, str] | None:
    identities = {
        tuple(sorted(identity.items()))
        for report in reports
        if isinstance((identity := report.get("mcp_release")), dict)
        and all(
            isinstance(key, str) and isinstance(value, str)
            for key, value in identity.items()
        )
    }
    if len(identities) > 1:
        raise ValueError("comparison reports used different MCP releases")
    return None if not identities else dict(next(iter(identities)))


def operational_comparison_report(
    *,
    questions: tuple[OperationalQuestion, ...],
    reports: tuple[dict[str, Any], ...],
    model: str,
    reasoning: str,
    skip_web: bool,
) -> dict[str, Any]:
    return assemble_operational_comparison_report(
        questions=questions,
        reports=reports,
        model=model,
        reasoning=reasoning,
        skip_web=skip_web,
        benchmark_version=OPERATIONAL_BENCHMARK_VERSION,
        question_corpus=OPERATIONAL_QUESTION_VERSION,
        evaluator=evaluator_metadata(),
        source_snapshot=_suite_source_snapshot(questions),
    )


def classify_operational_failures(
    questions: tuple[OperationalQuestion, ...],
    reports: tuple[dict[str, Any], ...],
) -> dict[str, Any]:
    categories = {
        "corpus": 0,
        "retrieval": 0,
        "model_use": 0,
        "citation_output": 0,
    }
    items: list[dict[str, str]] = []

    def add(
        scenario_id: str,
        arm: str,
        category: str,
        failure: str,
    ) -> None:
        categories[category] += 1
        items.append(
            {
                "scenario_id": scenario_id,
                "arm": arm,
                "category": category,
                "failure": failure,
            }
        )

    for question, report in zip(questions, reports, strict=True):
        scenario_id = question.scenario_id
        preflight = report.get("source_preflight_error")
        if isinstance(preflight, str):
            preflight_kind = report.get("source_preflight_kind")
            category = (
                "corpus"
                if preflight_kind
                in {
                    "snapshot_drift",
                    "source_structure_drift",
                    "source_configuration_error",
                }
                else "model_use"
            )
            add(scenario_id, "comparison", category, preflight)
        for error_field, arm in (("mcp_error", "mcp"), ("web_error", "web")):
            error = report.get(error_field)
            if isinstance(error, str):
                add(scenario_id, arm, "model_use", error)
        for arm in ("mcp", "web"):
            arm_report = report.get(arm)
            if not isinstance(arm_report, dict):
                continue
            arm_failures = arm_report.get("failures")
            if not isinstance(arm_failures, list):
                continue
            for failure in arm_failures:
                if not isinstance(failure, str):
                    continue
                add(
                    scenario_id,
                    arm,
                    _operational_failure_category(failure),
                    failure,
                )
        if report.get("completed") is False and not any(
            item["scenario_id"] == scenario_id for item in items
        ):
            add(
                scenario_id,
                "comparison",
                "model_use",
                "comparison did not complete",
            )
    return {"counts": categories, "items": items}


def _operational_failure_category(failure: str) -> str:
    if failure.startswith("MCP results did not expose required"):
        return "retrieval"
    if "used disallowed tools" in failure or "did not complete a web search" in failure:
        return "model_use"
    return "citation_output"


def run_operational_comparison(argv: list[str] | None = None) -> int:
    case_ids = tuple(question.scenario_id for question in OPERATIONAL_V1_QUESTIONS)
    topics = tuple(sorted({question.topic for question in OPERATIONAL_V1_QUESTIONS}))
    parser = argparse.ArgumentParser(
        description="Compare MCP and live-web operational retrieval one question at a time."
    )
    parser.add_argument("--model", default="gpt-5.6-luna")
    parser.add_argument("--reasoning", default="medium")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--counterbalance-arms", action="store_true")
    parser.add_argument("--case-id", action="append", choices=case_ids)
    parser.add_argument("--topic", action="append", choices=topics)
    parser.add_argument("--skip-web", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--rescore", type=Path)
    args = parser.parse_args(argv)
    if args.rescore is not None:
        if args.case_id or args.topic or args.skip_web:
            parser.error("--rescore cannot be combined with question filters")
        frozen = json.loads(args.rescore.read_text(encoding="utf-8"))
        if not isinstance(frozen, dict):
            parser.error("--rescore input must contain a JSON object")
        report = rescore_frozen_operational_report(frozen)
        _emit_report(report, args.output)
        if not report["completed"]:
            return 2
        return _report_exit_code(report)
    selected = operational_questions(tuple(args.case_id) if args.case_id else None)
    if args.topic:
        topic_set = set(args.topic)
        selected = tuple(
            question for question in selected if question.topic in topic_set
        )
    if not selected:
        parser.error("no operational questions selected")
    reports = comparison_reports(
        tuple(comparison(question.scenario_id) for question in selected),
        model=args.model,
        reasoning=args.reasoning,
        timeout=args.timeout,
        skip_web=args.skip_web,
        workers=args.workers,
        counterbalance_arms=args.counterbalance_arms,
    )
    report = operational_comparison_report(
        questions=selected,
        reports=reports,
        model=args.model,
        reasoning=args.reasoning,
        skip_web=args.skip_web,
    )
    _emit_report(report, args.output)
    if not report["completed"]:
        return 2
    return _report_exit_code(report)


def rescore_frozen_operational_report(frozen: dict[str, Any]) -> dict[str, Any]:
    raw_questions = frozen.get("per_question")
    if not isinstance(raw_questions, list) or not raw_questions:
        raise ValueError("frozen operational report has no per-question results")
    case_ids = tuple(_frozen_scenario_id(item) for item in raw_questions)
    questions = operational_questions(case_ids)
    skip_web = all(
        isinstance(item, dict) and "web" not in item for item in raw_questions
    )
    reports = tuple(
        _rescore_frozen_question(item, question)
        for item, question in zip(raw_questions, questions, strict=True)
    )
    report = operational_comparison_report(
        questions=questions,
        reports=reports,
        model=str(frozen.get("model", "unknown")),
        reasoning=str(frozen.get("reasoning", "unknown")),
        skip_web=skip_web,
    )
    source_bytes = json.dumps(
        frozen,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    report["benchmark_id"] += "-offline-rescore"
    report["execution_run_id"] = str(
        frozen.get("execution_run_id")
        or f"legacy-{sha256(source_bytes).hexdigest()[:16]}"
    )
    report["generated_at"] = frozen.get("generated_at")
    report["generated_under_evaluator"] = _frozen_evaluator_version(frozen)
    report["scored_under_evaluator"] = OPERATIONAL_BENCHMARK_VERSION
    report["rescore_of"] = {
        "benchmark_id": frozen.get("benchmark_id"),
        "report_sha256": sha256(source_bytes).hexdigest(),
        "tool_trace_available": True,
        "evidence_status": "preserved from the fresh execution artifact",
    }
    if isinstance(frozen.get("source_snapshot"), dict):
        report["source_snapshot"] = frozen["source_snapshot"]
    return report


def _frozen_scenario_id(value: object) -> str:
    scenario_id = value.get("scenario_id") if isinstance(value, dict) else None
    if not isinstance(scenario_id, str):
        raise ValueError("frozen operational report has an invalid scenario id")
    return scenario_id


def _rescore_frozen_question(
    value: object,
    question: OperationalQuestion,
) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"invalid frozen result for {question.scenario_id}")
    expected = expected_operational_benchmark((question.scenario_id,))
    result: dict[str, Any] = {
        "completed": value.get("completed") is True,
        "benchmark_id": f"{OPERATIONAL_BENCHMARK_VERSION}-{question.scenario_id}",
        "oracle_sha256": _oracle_sha256(question),
        "evaluator": evaluator_metadata(),
    }
    for arm in ("mcp", "web"):
        old_arm = value.get(arm)
        if not isinstance(old_arm, dict) or not isinstance(
            old_arm.get("response"), dict
        ):
            continue
        score = score_operational_research(old_arm["response"], expected)
        operational_failures = _frozen_operational_failures(
            old_arm.get("failures"), arm=arm
        )
        failures = (*score.failures, *operational_failures)
        rescored = {
            field: old_arm.get(field)
            for field in (
                "elapsed_seconds",
                "model",
                "reasoning",
                "tool_calls",
                "failed_tool_calls",
            )
            if field in old_arm
        }
        rescored.update(
            {
                "passed": not failures,
                "common_score": score.points,
                "common_score_maximum": score.maximum,
                "failures": list(failures),
                "response": old_arm["response"],
                **source_quality_metrics(score),
            }
        )
        if arm == "web":
            rescored["valid"] = not operational_failures
        evidence = old_arm.get("evidence")
        if arm == "mcp" and isinstance(evidence, dict):
            rescored["evidence"] = evidence
        result[arm] = rescored
    if isinstance(result.get("mcp"), dict) and isinstance(result.get("web"), dict):
        claim_failures = comparison_claim_failures(result["mcp"], result["web"])
        result["claim_passed"] = not claim_failures
        result["claim_failures"] = list(claim_failures)
        result["comparison"] = _rescored_comparison(value, result)
    return result


def _frozen_operational_failures(value: object, *, arm: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    prefixes = (
        ("MCP arm used disallowed tools", "MCP results did not expose")
        if arm == "mcp"
        else ("web arm",)
    )
    return tuple(
        item for item in value if isinstance(item, str) and item.startswith(prefixes)
    )


def _rescored_comparison(
    frozen: dict[str, Any],
    rescored: dict[str, Any],
) -> dict[str, Any]:
    old = frozen.get("comparison")
    result = dict(old) if isinstance(old, dict) else {}
    mcp_score = int(rescored["mcp"].get("common_score", 0))
    web_score = int(rescored["web"].get("common_score", 0))
    result["higher_common_score"] = (
        "mcp" if mcp_score > web_score else "web" if web_score > mcp_score else "tie"
    )
    return result


def _frozen_evaluator_version(frozen: dict[str, Any]) -> str:
    evaluator = frozen.get("evaluator")
    if isinstance(evaluator, dict) and isinstance(evaluator.get("version"), str):
        return str(evaluator["version"])
    return "unknown"


def _emit_report(report: dict[str, Any], output: Path | None) -> None:
    encoded = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if output is None:
        sys.stdout.write(encoded)
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(encoded, encoding="utf-8")


def _report_exit_code(report: dict[str, Any]) -> int:
    if report.get("comparison_mode") == "mcp_only_diagnostic":
        return 0 if report.get("diagnostic_passed") is True else 1
    return 0 if report.get("claim_passed") is True else 1


def operational_page_snapshots(
    question: OperationalQuestion,
) -> tuple[OfficialPageSnapshot, ...]:
    accepted = {**_operational_page_snapshots(), **_PAGE_SNAPSHOTS}
    snapshots: list[OfficialPageSnapshot] = []
    for url in question.official_source_urls:
        page_url = url.partition("#")[0]
        if page_url in {RULES_URL, FEES_URL}:
            continue
        digest = accepted.get(url) or accepted.get(page_url)
        if digest is None:
            raise ValueError(f"no accepted official-page snapshot for {url}")
        snapshots.append(OfficialPageSnapshot(page_url, digest))
    return tuple(snapshots)


def _operational_page_snapshots() -> dict[str, str]:
    manifest_path = (
        ROOT
        / "data"
        / "ontario"
        / "ontario-civil-procedure-v1"
        / "manifests"
        / "operational-sources-v1.json"
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    sources = manifest.get("sources")
    if not isinstance(sources, list):
        raise ValueError("operational source manifest has no sources")
    snapshots: dict[str, str] = {}
    for item in sources:
        if not isinstance(item, dict):
            continue
        url = item.get("url")
        digest = item.get("visible_content_sha256")
        if isinstance(url, str) and isinstance(digest, str):
            snapshots[url] = digest
    return snapshots


def _oracle_sha256(question: OperationalQuestion) -> str:
    expected = expected_operational_benchmark((question.scenario_id,))
    result = expected.common.results[question.scenario_id]
    payload = {
        "question": {
            "scenario_id": question.scenario_id,
            "topic": question.topic,
            "audience": question.audience,
            "question": question.question,
        },
        "source_references": [
            {
                "source": reference.source,
                "pinpoint": reference.pinpoint,
                "equivalent_pinpoints": reference.equivalent_pinpoints,
                "exact_pinpoint": reference.exact_pinpoint,
            }
            for reference in result.source_references
        ],
        "required_official_urls": expected.common.required_official_urls,
        "required_provision_ids": sorted(expected.required_provision_ids),
        "required_authority_ids": sorted(expected.required_authority_ids),
        "required_form_ids": sorted(expected.required_form_ids),
    }
    return sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def _evaluator_sha256() -> str:
    files = (
        "benchmark_scoring.py",
        "mcp_web_comparison.py",
        "operational_research_benchmark.py",
        "reporting.py",
        "source_evaluation.py",
        "source_snapshots.py",
        "verified_source_snapshots.py",
    )
    return evaluator_digest(
        OPERATIONAL_BENCHMARK_VERSION,
        agent_files=files,
    )


def _suite_source_snapshot(
    questions: tuple[OperationalQuestion, ...],
) -> dict[str, Any]:
    snapshots: dict[str, str] = {}
    for question in questions:
        for snapshot in operational_page_snapshots(question):
            snapshots[snapshot.url] = snapshot.content_sha256
    sample = comparison(questions[0].scenario_id)
    accepted = accepted_source_snapshot(sample)
    accepted["official_pages"] = [
        {"url": url, "content_sha256": digest}
        for url, digest in sorted(snapshots.items())
    ]
    if any(FEES_URL in question.official_source_urls for question in questions):
        accepted["fees_content_sha256"] = FEES_CONTENT_SHA256
        accepted["fees_match_policy"] = "legal-content-equivalent"
    return accepted


def _score_totals(
    reports: tuple[dict[str, Any], ...],
    arm: str,
) -> tuple[int, int]:
    return (
        sum(int(report.get(arm, {}).get("common_score", 0)) for report in reports),
        sum(
            int(report.get(arm, {}).get("common_score_maximum", 0))
            for report in reports
        ),
    )


def _elapsed_values(
    reports: tuple[dict[str, Any], ...],
    arm: str,
) -> tuple[float, ...]:
    return tuple(
        float(report[arm]["elapsed_seconds"])
        for report in reports
        if isinstance(report.get(arm), dict)
        and isinstance(report[arm].get("elapsed_seconds"), (int, float))
    )


def _latency_summary(values: tuple[float, ...]) -> dict[str, float | int | None]:
    return {
        "samples": len(values),
        "total": round(sum(values), 3) if values else None,
        "mean": round(mean(values), 3) if values else None,
        "median": round(median(values), 3) if values else None,
        "p90": round(_percentile(values, 0.9), 3) if values else None,
        "p95": round(_percentile(values, 0.95), 3) if values else None,
    }


def _percentile(values: tuple[float, ...], percentile: float) -> float:
    ordered = tuple(sorted(values))
    position = (len(ordered) - 1) * percentile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * fraction


def _paired_score(reports: tuple[dict[str, Any], ...]) -> dict[str, int]:
    result = {"mcp_higher": 0, "web_higher": 0, "ties": 0}
    for report in reports:
        if not isinstance(report.get("mcp"), dict) or not isinstance(
            report.get("web"), dict
        ):
            continue
        mcp_score = int(report["mcp"].get("common_score", 0))
        web_score = int(report["web"].get("common_score", 0))
        if mcp_score > web_score:
            result["mcp_higher"] += 1
        elif web_score > mcp_score:
            result["web_higher"] += 1
        else:
            result["ties"] += 1
    return result


def main(argv: list[str] | None = None) -> int:
    return run_operational_comparison(argv)


if __name__ == "__main__":
    sys.exit(main())
