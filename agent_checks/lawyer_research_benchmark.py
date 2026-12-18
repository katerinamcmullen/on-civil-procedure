from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from statistics import median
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
from .evaluator_identity import evaluator_digest, evaluator_manifest
from .lawyer_question_corpus import question
from .mcp_web_comparison import (
    McpWebComparison,
    OfficialPageSnapshot,
    accepted_source_snapshot,
    comparison_reports,
    run_comparison,
    source_quality_metrics,
)
from .retrieval_evidence import evidence_call_failures, evidence_retrieval_report
from .source_evaluation import URL_IDENTITY_MAP_SHA256
from .source_snapshots import (
    FEES_CONTENT_SHA256,
    PROVINCIAL_PRACTICE_DIRECTION_CONTENT_SHA256,
)
from .verified_source_snapshots import (
    load_verified_source_snapshots,
    source_url_key,
)

RULES_SOURCE = "Rules of Civil Procedure"
FORMS_SOURCE = "Rules of Civil Procedure Forms"
PROVINCIAL_SOURCE = "Consolidated Civil Provincial Practice Direction"
TORONTO_SOURCE = "Consolidated Practice Direction — Toronto Region"
CENTRAL_WEST_SOURCE = "Consolidated Practice Direction for the Central West Region"
CENTRAL_EAST_SOURCE = "Consolidated Practice Direction for the Central East Region"
EAST_SOURCE = "Consolidated Practice Direction for the East Region"
ONLINE_FILING_SOURCE = "File civil or Divisional Court documents online"
FEES_SOURCE = "Superior Court of Justice and Court of Appeal — Fees"
INTERPRETER_SOURCE = "Get a court interpreter"
TRANSCRIPT_SOURCE = "Ordering a court transcript"
DAILY_LISTS_SOURCE = "Superior Court of Justice Daily Court Lists guidance"
RULES_URL = "https://www.ontario.ca/laws/regulation/900194"
FORMS_URL = "https://ontariocourtforms.on.ca/en/rules-of-civil-procedure-forms/"
PROVINCIAL_URL = (
    "https://www.ontariocourts.ca/scj/filing-procedures/provincial/"
    "consolidated-civil-provincial-practice-direction/"
)
TORONTO_URL = (
    "https://www.ontariocourts.ca/scj/practice_directions/"
    "consolidated-practice-direction-toronto-region/"
)
CENTRAL_WEST_URL = (
    "https://www.ontariocourts.ca/scj/practice_directions/"
    "consolidated-practice-direction-for-the-central-west-region/"
)
CENTRAL_EAST_URL = (
    "https://www.ontariocourts.ca/scj/practice_directions/"
    "consolidated-practice-direction-for-the-central-east-region/"
)
EAST_URL = (
    "https://www.ontariocourts.ca/scj/practice_directions/"
    "practice-direction-for-the-east-region/"
)
ONLINE_FILING_URL = (
    "https://www.ontario.ca/page/file-civil-or-divisional-court-documents-online"
)
FEES_URL = "https://www.ontario.ca/laws/regulation/920293"
INTERPRETER_URL = "https://www.ontario.ca/page/get-court-interpreter"
TRANSCRIPT_URL = "https://www.ontario.ca/page/ordering-court-transcript"
DAILY_LISTS_URL = (
    "https://www.ontariocourts.ca/scj/court-locations/find-my-case/daily-court-lists/"
)
RULES_AUTHORITY = "authority.rules-of-civil-procedure"
PROVINCIAL_AUTHORITY = "authority.scj-consolidated-civil-provincial-practice-direction"
TORONTO_AUTHORITY = "authority.scj-toronto-consolidated-practice-direction"
CENTRAL_WEST_AUTHORITY = "authority.scj-central-west-consolidated-practice-direction"
CENTRAL_EAST_AUTHORITY = "authority.scj-central-east-consolidated-practice-direction"
EAST_AUTHORITY = "authority.scj-east-region-practice-direction"
ONLINE_FILING_AUTHORITY = "authority.ontario-civil-online-filing-guidance"
FEES_AUTHORITY = "authority.oreg-293-92-superior-court-fees"
INTERPRETER_AUTHORITY = "authority.ontario-court-interpreter-guidance"
TRANSCRIPT_AUTHORITY = "authority.ontario-court-transcript-ordering-guidance"
DAILY_LISTS_AUTHORITY = "authority.scj-daily-court-lists-guidance"
BENCHMARK_VERSION = "v13"
_OPERATIONAL_SOURCE_MANIFEST = (
    Path(__file__).parents[1]
    / "data"
    / "ontario"
    / "ontario-civil-procedure-v1"
    / "manifests"
    / "operational-sources-v1.json"
)
_REGIONAL_SOURCE_MANIFEST = (
    Path(__file__).parents[1]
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
_EVALUATOR_IMPLEMENTATION_FILES = (
    "benchmark_scoring.py",
    "lawyer_research_benchmark.py",
    "mcp_web_comparison.py",
    "reporting.py",
    "source_evaluation.py",
    "verified_source_snapshots.py",
)
_EVALUATOR_POLICY = {
    "version": BENCHMARK_VERSION,
    "required_recall_is_independent_from_contextual_citation_minimality": True,
    "official_link_identity_is_independent_from_currentness": True,
    "duplicate_scenario_results_are_merged_for_scoring_but_fail_schema": True,
    "duplicate_citations_are_deduplicated_for_scoring": True,
    "isolated_question_result_count": 1,
    "answer_prose_scored": False,
    "malformed_mcp_results_fail_closed": True,
    "retrieval_discovery_is_separate_from_evidence_completion": True,
    "returned_record_counts_use_typed_public_results": True,
    "citation_normalizer_sha256": CITATION_NORMALIZER_SHA256,
    "url_identity_map_sha256": URL_IDENTITY_MAP_SHA256,
    "implementation_files": evaluator_manifest(_EVALUATOR_IMPLEMENTATION_FILES),
}
EVALUATOR_SHA256 = evaluator_digest(
    BENCHMARK_VERSION,
    agent_files=_EVALUATOR_IMPLEMENTATION_FILES,
    policy=_EVALUATOR_POLICY,
)


@dataclass(frozen=True, slots=True)
class LawyerResearchScenario:
    scenario_id: str
    question: str


@dataclass(frozen=True, slots=True)
class LawyerResearchExpectedBenchmark:
    common: ExpectedBenchmark
    required_provision_ids: frozenset[str]
    required_authority_ids: frozenset[str]
    required_form_ids: frozenset[str]


@dataclass(frozen=True, slots=True)
class LawyerResearchSource:
    title: str
    url: str
    authority_id: str | None
    provision_prefixes: tuple[str, ...]
    content_sha256: str | None = None


def _operational_page_digest(url: str) -> str:
    manifest = json.loads(_OPERATIONAL_SOURCE_MANIFEST.read_text(encoding="utf-8"))
    sources = manifest.get("sources")
    if not isinstance(sources, list):
        raise ValueError("operational source manifest has no sources")
    matches = {
        item.get("visible_content_sha256")
        for item in sources
        if isinstance(item, dict) and item.get("url") == url
    }
    if len(matches) != 1:
        raise ValueError(f"operational source manifest has no unique digest for {url}")
    digest = matches.pop()
    if not isinstance(digest, str):
        raise ValueError(f"operational source manifest has no unique digest for {url}")
    return digest


def regional_page_digest(url: str) -> str:
    snapshot = _REGIONAL_SOURCE_SNAPSHOTS.pages.get(source_url_key(url))
    if snapshot is None:
        raise ValueError(f"regional source manifest has no digest for {url}")
    return snapshot.content_sha256


SOURCES = (
    LawyerResearchSource(
        RULES_SOURCE,
        RULES_URL,
        RULES_AUTHORITY,
        ("provision.rules-",),
    ),
    LawyerResearchSource(
        FORMS_SOURCE,
        FORMS_URL,
        None,
        (),
        _operational_page_digest(FORMS_URL),
    ),
    LawyerResearchSource(
        PROVINCIAL_SOURCE,
        PROVINCIAL_URL,
        PROVINCIAL_AUTHORITY,
        ("provision.scj-civil-pd-",),
        PROVINCIAL_PRACTICE_DIRECTION_CONTENT_SHA256,
    ),
    LawyerResearchSource(
        TORONTO_SOURCE,
        TORONTO_URL,
        TORONTO_AUTHORITY,
        ("provision.scj-toronto-pd-",),
        regional_page_digest(TORONTO_URL),
    ),
    LawyerResearchSource(
        CENTRAL_WEST_SOURCE,
        CENTRAL_WEST_URL,
        CENTRAL_WEST_AUTHORITY,
        ("provision.scj-central-west-pd-",),
        regional_page_digest(CENTRAL_WEST_URL),
    ),
    LawyerResearchSource(
        CENTRAL_EAST_SOURCE,
        CENTRAL_EAST_URL,
        CENTRAL_EAST_AUTHORITY,
        ("provision.scj-central-east-pd-",),
        regional_page_digest(CENTRAL_EAST_URL),
    ),
    LawyerResearchSource(
        EAST_SOURCE,
        EAST_URL,
        EAST_AUTHORITY,
        ("provision.scj-east-pd-",),
        regional_page_digest(EAST_URL),
    ),
    LawyerResearchSource(
        ONLINE_FILING_SOURCE,
        ONLINE_FILING_URL,
        ONLINE_FILING_AUTHORITY,
        ("provision.ontario-civil-online-filing-",),
        _operational_page_digest(ONLINE_FILING_URL),
    ),
    LawyerResearchSource(
        FEES_SOURCE,
        FEES_URL,
        FEES_AUTHORITY,
        ("provision.oreg-293-92-",),
        "a02e17eab0e5a742f646f8f921320cf8db9c3d196bc641d63455fc9e57297266",
    ),
    LawyerResearchSource(
        INTERPRETER_SOURCE,
        INTERPRETER_URL,
        INTERPRETER_AUTHORITY,
        ("provision.court-interpreter-",),
        "b508019c1b59798e63ca3624415581096faf3702443ba50e34e4560a16c3fcff",
    ),
    LawyerResearchSource(
        TRANSCRIPT_SOURCE,
        TRANSCRIPT_URL,
        TRANSCRIPT_AUTHORITY,
        ("provision.court-transcript-",),
        "2b652a5f2329dc3cb1589ae72fdf473aef731594ecceb6776d4cb8b68817105c",
    ),
    LawyerResearchSource(
        DAILY_LISTS_SOURCE,
        DAILY_LISTS_URL,
        DAILY_LISTS_AUTHORITY,
        ("provision.scj-daily-lists-",),
        "f714d872de5d387522ea45ea1720723ef323880e863569411983eb4c988ea19d",
    ),
)


BASE_CASE_IDS = (
    "forms-prescribed-use",
    "pleading-material-facts",
    "pleading-amendment-leave",
    "service-business-recipient",
    "service-mail-effective-date",
    "service-proof",
    "default-consequences",
    "default-registrar-requisition",
    "motion-notice-content",
    "application-record",
    "discovery-plan",
    "discovery-proportionality",
    "discovery-nonparty",
    "pretrial-attendance",
    "pretrial-confidentiality",
    "pretrial-orders",
    "settlement-offer-acceptance",
    "costs-factors",
    "orders-issuance-delivery",
    "enforcement-money-order",
    "enforcement-garnishment",
    "enforcement-nonmonetary-order",
    "timing-computation",
    "timing-originating-process-service",
    "variable-moving-long-motion",
    "variable-responding-motion-record",
    "variable-noticed-motion-confirmation",
    "variable-outside-toronto-case-center",
    "variable-ontario-defence-with-intent",
    "variable-unacknowledged-mail-service",
)


EXPANSION_CASE_IDS = (
    "filing-toronto-route",
    "filing-submitted-versus-issued",
    "filing-case-center-transfer",
    "forms-electronic-signature",
    "fees-statement-of-claim",
    "commencement-action-or-application",
    "pleading-strike",
    "default-judge-motion",
    "default-set-aside",
    "discontinuance-and-costs",
    "evidence-affidavit-form",
    "evidence-expert-duty",
    "evidence-expert-report",
    "discovery-affidavit-of-documents",
    "discovery-answer-follow-up",
    "settlement-offer-cost-consequences",
    "settlement-partial-disclosure",
    "appeal-automatic-stay",
    "appeal-perfection",
    "operations-interpreter",
    "operations-transcript",
    "variable-discovery-plan-early-attempt",
    "variable-default-registrar-declines",
    "variable-rule-74-application-record",
    "post-set-down-restrictions",
    "variable-over-cap-motion-factum",
    "regional-brampton-short-motion",
    "regional-central-east-pretrial",
    "variable-toronto-judge-confirmation",
    "variable-toronto-associate-judge-confirmation",
)


FOLLOWUP_CASE_IDS = (
    "motion-material-timing",
    "timing-motion-confirmation",
    "regional-ottawa-short-motion",
    "operations-daily-list",
    "trial-witness-exclusion",
)


FORM_CASE_IDS = (
    "form-general-document-parts",
    "form-affidavit",
    "form-action-commencement",
    "form-application-commencement",
    "form-service-proof",
    "form-defence-and-intent",
    "form-motion-documents",
    "form-application-response-and-confirmation",
)


CASE_IDS = (
    *BASE_CASE_IDS,
    *EXPANSION_CASE_IDS,
    *FOLLOWUP_CASE_IDS,
    *FORM_CASE_IDS,
)


CHALLENGE_V11_CASE_IDS = (
    "filing-toronto-route",
    "filing-submitted-versus-issued",
    "filing-case-center-transfer",
    "variable-outside-toronto-case-center",
    "variable-moving-long-motion",
    "variable-responding-motion-record",
    "variable-noticed-motion-confirmation",
    "variable-over-cap-motion-factum",
    "post-set-down-restrictions",
    "commencement-action-or-application",
    "default-set-aside",
    "variable-default-registrar-declines",
    "variable-ontario-defence-with-intent",
    "variable-unacknowledged-mail-service",
    "discovery-affidavit-of-documents",
    "discovery-answer-follow-up",
    "evidence-expert-duty",
    "evidence-expert-report",
    "settlement-offer-cost-consequences",
    "settlement-partial-disclosure",
    "discontinuance-and-costs",
    "regional-brampton-short-motion",
    "regional-central-east-pretrial",
    "variable-toronto-judge-confirmation",
    "variable-toronto-associate-judge-confirmation",
    "operations-interpreter",
    "operations-daily-list",
)


# Kept as a compatibility alias for existing commands and frozen artifacts.
HARD_CASE_IDS = CHALLENGE_V11_CASE_IDS


SUITE_CASE_IDS = {
    "breadth": CASE_IDS,
    "challenge-v11": CHALLENGE_V11_CASE_IDS,
    "hard": HARD_CASE_IDS,
}


REQUIRED_PROVISION_IDS_BY_CASE = {
    "forms-prescribed-use": frozenset({"provision.rules-1.06"}),
    "pleading-material-facts": frozenset({"provision.rules-25.06"}),
    "pleading-amendment-leave": frozenset(
        {"provision.rules-26.01", "provision.rules-26.02"}
    ),
    "service-business-recipient": frozenset({"provision.rules-16.02"}),
    "service-mail-effective-date": frozenset({"provision.rules-16.06"}),
    "service-proof": frozenset({"provision.rules-16.09"}),
    "default-consequences": frozenset({"provision.rules-19.02"}),
    "default-registrar-requisition": frozenset({"provision.rules-19.04"}),
    "motion-notice-content": frozenset({"provision.rules-37.06"}),
    "application-record": frozenset({"provision.rules-38.09"}),
    "discovery-plan": frozenset({"provision.rules-29.1.03"}),
    "discovery-proportionality": frozenset({"provision.rules-29.2.03"}),
    "discovery-nonparty": frozenset({"provision.rules-31.10"}),
    "pretrial-attendance": frozenset({"provision.rules-50.05"}),
    "pretrial-confidentiality": frozenset(
        {"provision.rules-50.09", "provision.rules-50.10"}
    ),
    "pretrial-orders": frozenset({"provision.rules-50.07"}),
    "settlement-offer-acceptance": frozenset({"provision.rules-49.07"}),
    "costs-factors": frozenset({"provision.rules-57.01"}),
    "orders-issuance-delivery": frozenset({"provision.rules-59.04"}),
    "enforcement-money-order": frozenset({"provision.rules-60.02"}),
    "enforcement-garnishment": frozenset({"provision.rules-60.08"}),
    "enforcement-nonmonetary-order": frozenset({"provision.rules-60.05"}),
    "timing-computation": frozenset({"provision.rules-3.01"}),
    "timing-originating-process-service": frozenset({"provision.rules-14.08"}),
    "variable-moving-long-motion": frozenset(
        {"provision.rules-37.10", "provision.scj-civil-pd-41"}
    ),
    "variable-responding-motion-record": frozenset({"provision.rules-37.10"}),
    "variable-noticed-motion-confirmation": frozenset({"provision.rules-37.10.1"}),
    "variable-outside-toronto-case-center": frozenset(
        {
            "provision.rules-4.05.3",
            "provision.scj-civil-pd-22",
            "provision.scj-civil-pd-26",
        }
    ),
    "variable-ontario-defence-with-intent": frozenset(
        {
            "provision.rules-3.01",
            "provision.rules-18.01",
            "provision.rules-18.02",
        }
    ),
    "variable-unacknowledged-mail-service": frozenset({"provision.rules-16.06"}),
    "filing-toronto-route": frozenset(
        {
            "provision.rules-4.05.2.1",
            "provision.ontario-civil-online-filing-toronto-route-and-status",
        }
    ),
    "filing-submitted-versus-issued": frozenset(
        {"provision.ontario-civil-online-filing-toronto-route-and-status"}
    ),
    "filing-case-center-transfer": frozenset(
        {"provision.scj-toronto-pd-2-to-5-portal-and-case-center"}
    ),
    "forms-electronic-signature": frozenset(
        {"provision.rules-4.01", "provision.rules-4.01.1"}
    ),
    "fees-statement-of-claim": frozenset({"provision.oreg-293-92-1-1-1-i"}),
    "commencement-action-or-application": frozenset(
        {"provision.rules-14.02", "provision.rules-14.05"}
    ),
    "pleading-strike": frozenset({"provision.rules-25.11"}),
    "default-judge-motion": frozenset({"provision.rules-19.05"}),
    "default-set-aside": frozenset({"provision.rules-19.03", "provision.rules-19.08"}),
    "discontinuance-and-costs": frozenset(
        {"provision.rules-23.01", "provision.rules-23.05"}
    ),
    "evidence-affidavit-form": frozenset({"provision.rules-4.06"}),
    "evidence-expert-duty": frozenset(
        {"provision.rules-4.1.01", "provision.rules-53.03"}
    ),
    "evidence-expert-report": frozenset({"provision.rules-53.03"}),
    "discovery-affidavit-of-documents": frozenset(
        {
            "provision.rules-30.03-1-to-3",
            "provision.rules-30.03-4",
            "provision.rules-30.03-5",
        }
    ),
    "discovery-answer-follow-up": frozenset({"provision.rules-31.07"}),
    "settlement-offer-cost-consequences": frozenset(
        {"provision.rules-49.10", "provision.rules-49.13"}
    ),
    "settlement-partial-disclosure": frozenset({"provision.rules-49.14"}),
    "appeal-automatic-stay": frozenset({"provision.rules-63.01"}),
    "appeal-perfection": frozenset({"provision.rules-61.09"}),
    "operations-interpreter": frozenset(
        {
            "provision.court-interpreter-civil-service-availability",
            "provision.court-interpreter-counsel-request-route",
        }
    ),
    "operations-transcript": frozenset(
        {"provision.court-transcript-authorized-ordering-route"}
    ),
    "variable-discovery-plan-early-attempt": frozenset({"provision.rules-29.1.03"}),
    "variable-default-registrar-declines": frozenset(
        {"provision.rules-19.04", "provision.rules-19.05"}
    ),
    "variable-rule-74-application-record": frozenset({"provision.rules-38.09"}),
    "post-set-down-restrictions": frozenset(
        {
            "provision.rules-48.04-1",
            "provision.rules-48.04-2",
            "provision.rules-48.04-3",
        }
    ),
    "variable-over-cap-motion-factum": frozenset({"provision.scj-civil-pd-41"}),
    "regional-brampton-short-motion": frozenset(
        {"provision.scj-central-west-pd-26-to-29-short-classification"}
    ),
    "regional-central-east-pretrial": frozenset(
        {"provision.scj-central-east-pd-117-to-121"}
    ),
    "variable-toronto-judge-confirmation": frozenset(
        {"provision.scj-toronto-pd-judge-motion-confirmation"}
    ),
    "variable-toronto-associate-judge-confirmation": frozenset(
        {"provision.scj-toronto-pd-associate-judge-motion-confirmation"}
    ),
    "motion-material-timing": frozenset({"provision.rules-37.10"}),
    "timing-motion-confirmation": frozenset({"provision.rules-37.10.1"}),
    "regional-ottawa-short-motion": frozenset(
        {"provision.scj-east-pd-21-short-motion-and-application"}
    ),
    "operations-daily-list": frozenset(
        {"provision.scj-daily-lists-omissions-and-contact"}
    ),
    "trial-witness-exclusion": frozenset({"provision.rules-52.06"}),
    "form-general-document-parts": frozenset({"provision.rules-4.02"}),
    "form-affidavit": frozenset({"provision.rules-4.06"}),
    "form-action-commencement": frozenset({"provision.rules-14.03"}),
    "form-application-commencement": frozenset(
        {"provision.rules-14.05", "provision.rules-38.04"}
    ),
    "form-service-proof": frozenset({"provision.rules-16.09"}),
    "form-defence-and-intent": frozenset(
        {"provision.rules-18.01", "provision.rules-18.02"}
    ),
    "form-motion-documents": frozenset(
        {
            "provision.rules-37.01",
            "provision.rules-37.06",
            "provision.rules-37.10.1",
        }
    ),
    "form-application-response-and-confirmation": frozenset(
        {"provision.rules-38.07", "provision.rules-38.09.1"}
    ),
}


REQUIRED_FORM_IDS_BY_CASE = {
    "service-proof": frozenset(
        {
            "form.affidavit-of-service-16b",
            "form.lawyer-certificate-of-service-16b-1",
            "form.sheriff-certificate-of-service-16c-2022-08-01",
        }
    ),
    "evidence-affidavit-form": frozenset({"form.affidavit-4d"}),
    "evidence-expert-duty": frozenset(
        {
            "form.acknowledgment-of-expert-duty-53-2024-09-01",
            "form.acknowledgment-of-expert-duty-53-2026-06-01",
        }
    ),
    "discovery-affidavit-of-documents": frozenset(
        {"form.affidavit-of-documents-individual-30a"}
    ),
    "settlement-partial-disclosure": frozenset(
        {"form.terms-of-partial-settlement-49e"}
    ),
    "form-general-document-parts": frozenset(
        {
            "form.general-heading-actions-4a",
            "form.general-heading-applications-4b",
            "form.backsheet-4c",
        }
    ),
    "form-affidavit": frozenset({"form.affidavit-4d"}),
    "form-action-commencement": frozenset(
        {
            "form.statement-of-claim-14a",
            "form.notice-of-action-14c",
            "form.statement-of-claim-after-notice-of-action-14d",
            "form.information-for-court-use-14f",
        }
    ),
    "form-application-commencement": frozenset(
        {
            "form.notice-of-application-14e",
            "form.information-for-court-use-14f",
        }
    ),
    "form-service-proof": frozenset(
        {
            "form.affidavit-of-service-16b",
            "form.lawyer-certificate-of-service-16b-1",
        }
    ),
    "form-defence-and-intent": frozenset(
        {
            "form.statement-of-defence-18a",
            "form.notice-of-intent-to-defend-18b",
        }
    ),
    "form-motion-documents": frozenset(
        {"form.notice-of-motion-37a", "form.confirmation-of-motion-37b"}
    ),
    "form-application-response-and-confirmation": frozenset(
        {"form.notice-of-appearance-38a", "form.confirmation-of-application-38b"}
    ),
}


def _sources_for_cases(
    case_ids: tuple[str, ...],
) -> tuple[LawyerResearchSource, ...]:
    provision_ids = {
        provision_id
        for case_id in case_ids
        for provision_id in REQUIRED_PROVISION_IDS_BY_CASE[case_id]
    }
    unmatched = {
        provision_id
        for provision_id in provision_ids
        if not any(
            provision_id.startswith(prefix)
            for source in SOURCES
            for prefix in source.provision_prefixes
        )
    }
    if unmatched:
        raise ValueError(f"benchmark provision has no source: {min(unmatched)}")
    return tuple(
        source
        for source in SOURCES
        if (
            source.title == FORMS_SOURCE
            and any(REQUIRED_FORM_IDS_BY_CASE.get(case_id) for case_id in case_ids)
        )
        or any(
            provision_id.startswith(prefix)
            for provision_id in provision_ids
            for prefix in source.provision_prefixes
        )
    )


def _validate_case_ids(case_ids: tuple[str, ...]) -> None:
    if not case_ids:
        raise ValueError("at least one lawyer research case is required")
    if len(case_ids) != len(set(case_ids)):
        raise ValueError("lawyer research case ids must be unique")
    unknown = tuple(case_id for case_id in case_ids if case_id not in CASE_IDS)
    if unknown:
        raise ValueError(f"unknown lawyer research case: {unknown[0]}")


def scenarios(
    *,
    surface: int = 0,
    case_ids: tuple[str, ...] = CASE_IDS,
) -> tuple[LawyerResearchScenario, ...]:
    _validate_case_ids(case_ids)
    return tuple(
        LawyerResearchScenario(case_id, question(case_id, surface=surface))
        for case_id in case_ids
    )


SCENARIOS = scenarios()


def response_schema(
    selected: tuple[LawyerResearchScenario, ...],
) -> dict[str, Any]:
    scenario_id_schema: dict[str, Any]
    if len(selected) == 1:
        scenario_id_schema = {"type": "string", "const": selected[0].scenario_id}
    else:
        scenario_id_schema = {
            "type": "string",
            "enum": [scenario.scenario_id for scenario in selected],
        }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {
            "results": {
                "type": "array",
                "minItems": len(selected),
                "maxItems": len(selected),
                "items": {
                    "type": "object",
                    "properties": {
                        "scenario_id": {
                            **scenario_id_schema,
                        },
                        "answer": {"type": "string", "maxLength": 1200},
                        "source_references": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "source": {
                                        "type": "string",
                                        "enum": [source.title for source in SOURCES],
                                    },
                                    "pinpoint": {
                                        "type": "string",
                                        "minLength": 1,
                                        "maxLength": 160,
                                    },
                                },
                                "required": ["source", "pinpoint"],
                                "additionalProperties": False,
                            },
                        },
                    },
                    "required": [
                        "scenario_id",
                        "answer",
                        "source_references",
                    ],
                    "additionalProperties": False,
                },
            },
            "official_urls": {
                "type": "array",
                "items": {"type": "string"},
            },
        },
        "required": ["results", "official_urls"],
        "additionalProperties": False,
    }


RESPONSE_SCHEMA = response_schema(SCENARIOS)


def expected_lawyer_research_benchmark(
    case_ids: tuple[str, ...] = CASE_IDS,
) -> LawyerResearchExpectedBenchmark:
    _validate_case_ids(case_ids)
    all_results = {
        "forms-prescribed-use": _expected_result((RULES_SOURCE, "1.06")),
        "pleading-material-facts": _expected_result((RULES_SOURCE, "25.06")),
        "pleading-amendment-leave": _expected_result(
            (RULES_SOURCE, "26.01"),
            (RULES_SOURCE, "26.02"),
        ),
        "service-business-recipient": _expected_result((RULES_SOURCE, "16.02")),
        "service-mail-effective-date": _expected_result((RULES_SOURCE, "16.06")),
        "service-proof": _expected_result(
            (FORMS_SOURCE, "Form 16B"),
            (FORMS_SOURCE, "Form 16B.1"),
            (FORMS_SOURCE, "Form 16C (August 1, 2022 version)"),
            (RULES_SOURCE, "16.09"),
        ),
        "default-consequences": _expected_result(
            (RULES_SOURCE, "19.02"),
            optional_references=((RULES_SOURCE, "19.03"),),
        ),
        "default-registrar-requisition": _expected_result((RULES_SOURCE, "19.04")),
        "motion-notice-content": _expected_result(
            (RULES_SOURCE, "37.06"),
            optional_references=((RULES_SOURCE, "37.01"),),
        ),
        "application-record": _expected_result((RULES_SOURCE, "38.09")),
        "discovery-plan": _expected_result(
            (RULES_SOURCE, "29.1.03"),
            optional_references=((RULES_SOURCE, "29.1.01"),),
        ),
        "discovery-proportionality": _expected_result(
            (RULES_SOURCE, "29.2.03"),
            optional_references=(
                (RULES_SOURCE, "1.04"),
                (RULES_SOURCE, "29.1.03"),
            ),
        ),
        "discovery-nonparty": _expected_result((RULES_SOURCE, "31.10")),
        "pretrial-attendance": _expected_result(
            (RULES_SOURCE, "50.05"),
            optional_references=((RULES_SOURCE, "50.06"),),
        ),
        "pretrial-confidentiality": _expected_result(
            (RULES_SOURCE, "50.09"),
            (RULES_SOURCE, "50.10"),
        ),
        "pretrial-orders": _expected_result((RULES_SOURCE, "50.07")),
        "settlement-offer-acceptance": _expected_result((RULES_SOURCE, "49.07")),
        "costs-factors": _expected_result((RULES_SOURCE, "57.01")),
        "orders-issuance-delivery": _expected_result(
            (RULES_SOURCE, "59.04"),
            optional_references=(
                (PROVINCIAL_SOURCE, "39"),
                (PROVINCIAL_SOURCE, "119"),
            ),
        ),
        "enforcement-money-order": _expected_result(
            (RULES_SOURCE, "60.02"),
            optional_references=((RULES_SOURCE, "60.01"),),
        ),
        "enforcement-garnishment": _expected_result((RULES_SOURCE, "60.08")),
        "enforcement-nonmonetary-order": _expected_result((RULES_SOURCE, "60.05")),
        "timing-computation": _expected_result(
            (RULES_SOURCE, "3.01"),
            optional_references=((RULES_SOURCE, "3.02"),),
        ),
        "timing-originating-process-service": _expected_result((RULES_SOURCE, "14.08")),
        "variable-moving-long-motion": _expected_result(
            (RULES_SOURCE, "37.10"),
            (PROVINCIAL_SOURCE, "41"),
        ),
        "variable-responding-motion-record": _expected_result((RULES_SOURCE, "37.10")),
        "variable-noticed-motion-confirmation": _expected_result(
            (RULES_SOURCE, "37.10.1"),
            optional_references=((FORMS_SOURCE, "Form 37B"),),
        ),
        "variable-outside-toronto-case-center": _expected_result(
            (RULES_SOURCE, "4.05.3"),
            (PROVINCIAL_SOURCE, "22"),
            (PROVINCIAL_SOURCE, "26"),
        ),
        "variable-ontario-defence-with-intent": _expected_result(
            (RULES_SOURCE, "3.01"),
            (RULES_SOURCE, "18.01"),
            (RULES_SOURCE, "18.02"),
            optional_references=(
                (RULES_SOURCE, "3.02"),
                (RULES_SOURCE, "1.03"),
            ),
        ),
        "variable-unacknowledged-mail-service": _expected_result(
            (RULES_SOURCE, "16.06"),
            optional_references=((RULES_SOURCE, "16.03"),),
        ),
        "filing-toronto-route": _expected_result(
            (RULES_SOURCE, "4.05.2.1"),
            optional_references=((TORONTO_SOURCE, "1"), (TORONTO_SOURCE, "3")),
            source_only_references=(
                (
                    ONLINE_FILING_SOURCE,
                    "Toronto online filing, submission status, and correction route",
                ),
            ),
        ),
        "filing-submitted-versus-issued": _expected_result(
            optional_references=((RULES_SOURCE, "4.05.2.1"),),
            source_only_references=(
                (
                    ONLINE_FILING_SOURCE,
                    "Toronto online filing, submission status, and correction route",
                ),
            ),
        ),
        "filing-case-center-transfer": _expected_result(
            (TORONTO_SOURCE, "4"),
            optional_references=tuple(
                (TORONTO_SOURCE, pinpoint) for pinpoint in ("2", "3", "5", "8", "9")
            ),
        ),
        "forms-electronic-signature": _expected_result(
            (RULES_SOURCE, "4.01"),
            (RULES_SOURCE, "4.01.1"),
        ),
        "fees-statement-of-claim": _expected_result(
            (FEES_SOURCE, "section 1 (1), paragraph 1, subparagraph i"),
            optional_references=((FEES_SOURCE, "section 6 (1)"),),
        ),
        "commencement-action-or-application": _expected_result(
            (RULES_SOURCE, "14.02"),
            (RULES_SOURCE, "14.05"),
        ),
        "pleading-strike": _expected_result((RULES_SOURCE, "25.11")),
        "default-judge-motion": _expected_result((RULES_SOURCE, "19.05")),
        "default-set-aside": _expected_result(
            (RULES_SOURCE, "19.03"),
            (RULES_SOURCE, "19.08"),
        ),
        "discontinuance-and-costs": _expected_result(
            (RULES_SOURCE, "23.01"),
            (RULES_SOURCE, "23.05"),
            optional_references=(
                (RULES_SOURCE, "7.07.1"),
                (RULES_SOURCE, "37.01"),
                (FORMS_SOURCE, "Form 23A"),
                (FORMS_SOURCE, "Form 37A"),
                (FORMS_SOURCE, "Form 37B"),
            ),
        ),
        "evidence-affidavit-form": _expected_result(
            (FORMS_SOURCE, "Form 4D"),
            (RULES_SOURCE, "4.06"),
            optional_references=((RULES_SOURCE, "4.02"),),
        ),
        "evidence-expert-duty": _expected_result(
            (FORMS_SOURCE, "Form 53 (September 1, 2024 version)"),
            (FORMS_SOURCE, "Form 53 (June 1, 2026 version)"),
            (RULES_SOURCE, "4.1.01"),
            (RULES_SOURCE, "53.03"),
        ),
        "evidence-expert-report": _expected_result(
            (RULES_SOURCE, "53.03"),
            optional_references=(
                (RULES_SOURCE, "4.1.01"),
                (FORMS_SOURCE, "Form 53 (September 1, 2024 version)"),
            ),
        ),
        "discovery-affidavit-of-documents": _expected_result(
            (FORMS_SOURCE, "Form 30A (September 1, 2020 version)"),
            (RULES_SOURCE, "30.03"),
        ),
        "discovery-answer-follow-up": _expected_result((RULES_SOURCE, "31.07")),
        "settlement-offer-cost-consequences": _expected_result(
            (RULES_SOURCE, "49.10"),
            (RULES_SOURCE, "49.13"),
            optional_references=((RULES_SOURCE, "49.03"),),
        ),
        "settlement-partial-disclosure": ExpectedResult(
            source_references=(
                ExpectedSourceReference(
                    FORMS_SOURCE,
                    "Form 49E (March 1, 2025 version)",
                    equivalent_pinpoints=("Form 49E (June 16, 2025 version)",),
                ),
                ExpectedSourceReference(RULES_SOURCE, "49.14"),
            ),
        ),
        "appeal-automatic-stay": _expected_result((RULES_SOURCE, "63.01")),
        "appeal-perfection": _expected_result((RULES_SOURCE, "61.09")),
        "operations-interpreter": _expected_result(
            (INTERPRETER_SOURCE, "Overview"),
            (INTERPRETER_SOURCE, "If you are counsel"),
        ),
        "operations-transcript": _expected_result(
            (TRANSCRIPT_SOURCE, "How to order a court transcript"),
            optional_references=(
                (TRANSCRIPT_SOURCE, "Overview"),
                (TRANSCRIPT_SOURCE, "Restrictions and cost to order a transcript"),
            ),
        ),
        "variable-discovery-plan-early-attempt": _expected_result(
            (RULES_SOURCE, "29.1.03")
        ),
        "variable-default-registrar-declines": _expected_result(
            (RULES_SOURCE, "19.04(3)"),
            (RULES_SOURCE, "19.04(3.1)"),
            (RULES_SOURCE, "19.05(1)"),
            optional_references=(
                (RULES_SOURCE, "19.05(2)"),
                (RULES_SOURCE, "19.05(3)"),
            ),
        ),
        "variable-rule-74-application-record": _expected_result(
            (RULES_SOURCE, "38.09")
        ),
        "post-set-down-restrictions": _expected_result(
            (RULES_SOURCE, "48.04"),
            optional_references=tuple(
                (RULES_SOURCE, pinpoint)
                for pinpoint in (
                    "6.1.01",
                    "29.1.03",
                    "30.07",
                    "30.09",
                    "31.07",
                    "31.09",
                    "51.02",
                    "51.03",
                    "53.03",
                )
            ),
        ),
        "variable-over-cap-motion-factum": _expected_result((PROVINCIAL_SOURCE, "41")),
        "regional-brampton-short-motion": _expected_result(
            (CENTRAL_WEST_SOURCE, "26"),
            (CENTRAL_WEST_SOURCE, "28"),
            optional_references=(
                (CENTRAL_WEST_SOURCE, "27"),
                (CENTRAL_WEST_SOURCE, "29"),
            ),
        ),
        "regional-central-east-pretrial": _expected_result(
            (CENTRAL_EAST_SOURCE, "117"),
            (CENTRAL_EAST_SOURCE, "118"),
            (CENTRAL_EAST_SOURCE, "119"),
            optional_references=(
                (CENTRAL_EAST_SOURCE, "120"),
                (CENTRAL_EAST_SOURCE, "121"),
                (RULES_SOURCE, "50.02"),
            ),
        ),
        "variable-toronto-judge-confirmation": _expected_result((TORONTO_SOURCE, "28")),
        "variable-toronto-associate-judge-confirmation": _expected_result(
            (TORONTO_SOURCE, "41(4)")
        ),
        "motion-material-timing": _expected_result((RULES_SOURCE, "37.10")),
        "timing-motion-confirmation": _expected_result((RULES_SOURCE, "37.10.1")),
        "regional-ottawa-short-motion": _expected_result(
            (EAST_SOURCE, "21"),
            optional_references=(
                (EAST_SOURCE, "24"),
                (EAST_SOURCE, "Part 2.B, paragraphs 24 and 25"),
            ),
        ),
        "operations-daily-list": _expected_result(
            source_only_references=(
                (DAILY_LISTS_SOURCE, "Daily Court Lists, omissions and court contact"),
            ),
        ),
        "trial-witness-exclusion": _expected_result((RULES_SOURCE, "52.06")),
        "form-general-document-parts": _expected_result(
            (FORMS_SOURCE, "Form 4A"),
            (FORMS_SOURCE, "Form 4B"),
            (FORMS_SOURCE, "Form 4C"),
            (RULES_SOURCE, "4.02"),
        ),
        "form-affidavit": _expected_result(
            (FORMS_SOURCE, "Form 4D"),
            (RULES_SOURCE, "4.06"),
            optional_references=((RULES_SOURCE, "4.02"),),
        ),
        "form-action-commencement": _expected_result(
            (FORMS_SOURCE, "Form 14A"),
            (FORMS_SOURCE, "Form 14C"),
            (FORMS_SOURCE, "Form 14D"),
            (FORMS_SOURCE, "Form 14F"),
            (RULES_SOURCE, "14.03"),
            optional_references=(
                (FORMS_SOURCE, "Form 4A"),
                (FORMS_SOURCE, "Form 4C"),
                (RULES_SOURCE, "4.02"),
            ),
        ),
        "form-application-commencement": _expected_result(
            (FORMS_SOURCE, "Form 14E"),
            (FORMS_SOURCE, "Form 14F"),
            (RULES_SOURCE, "14.05"),
            (RULES_SOURCE, "38.04"),
            optional_references=(
                (FORMS_SOURCE, "Form 4B"),
                (FORMS_SOURCE, "Form 4C"),
                (RULES_SOURCE, "4.02"),
            ),
        ),
        "form-service-proof": _expected_result(
            (FORMS_SOURCE, "Form 16B"),
            (FORMS_SOURCE, "Form 16B.1"),
            (RULES_SOURCE, "16.09"),
            optional_references=(
                (FORMS_SOURCE, "Form 4A"),
                (FORMS_SOURCE, "Form 4B"),
                (FORMS_SOURCE, "Form 4C"),
                (RULES_SOURCE, "4.02"),
            ),
        ),
        "form-defence-and-intent": _expected_result(
            (FORMS_SOURCE, "Form 18A"),
            (FORMS_SOURCE, "Form 18B"),
            (RULES_SOURCE, "18.01"),
            (RULES_SOURCE, "18.02"),
            optional_references=(
                (FORMS_SOURCE, "Form 4A"),
                (FORMS_SOURCE, "Form 4C"),
                (RULES_SOURCE, "4.02"),
            ),
        ),
        "form-motion-documents": _expected_result(
            (FORMS_SOURCE, "Form 37A"),
            (FORMS_SOURCE, "Form 37B"),
            (RULES_SOURCE, "37.01"),
            (RULES_SOURCE, "37.06"),
            (RULES_SOURCE, "37.10.1"),
            optional_references=(
                (FORMS_SOURCE, "Form 4A"),
                (FORMS_SOURCE, "Form 4B"),
                (FORMS_SOURCE, "Form 4C"),
                (RULES_SOURCE, "4.02"),
            ),
        ),
        "form-application-response-and-confirmation": _expected_result(
            (FORMS_SOURCE, "Form 38A"),
            (FORMS_SOURCE, "Form 38B"),
            (RULES_SOURCE, "38.07"),
            (RULES_SOURCE, "38.09.1"),
            optional_references=(
                (FORMS_SOURCE, "Form 4B"),
                (FORMS_SOURCE, "Form 4C"),
                (RULES_SOURCE, "4.02"),
            ),
        ),
    }
    results = {case_id: all_results[case_id] for case_id in case_ids}
    required_provision_ids = frozenset(
        provision_id
        for case_id in case_ids
        for provision_id in REQUIRED_PROVISION_IDS_BY_CASE[case_id]
    )
    required_form_ids = frozenset(
        form_id
        for case_id in case_ids
        for form_id in REQUIRED_FORM_IDS_BY_CASE.get(case_id, ())
    )
    required_sources = _sources_for_cases(case_ids)
    return LawyerResearchExpectedBenchmark(
        common=ExpectedBenchmark(
            results=results,
            required_official_urls=tuple(source.url for source in required_sources),
        ),
        required_provision_ids=required_provision_ids,
        required_authority_ids=frozenset(
            source.authority_id
            for source in required_sources
            if source.authority_id is not None
        ),
        required_form_ids=required_form_ids,
    )


def score_lawyer_research(
    response: dict[str, Any],
    expected: LawyerResearchExpectedBenchmark,
) -> BenchmarkScore:
    return score_source_results(response, expected.common)


def lawyer_research_mcp_failures(
    _response: dict[str, Any],
    expected: LawyerResearchExpectedBenchmark,
    mcp_results: tuple[McpResult, ...] = (),
) -> tuple[str, ...]:
    return evidence_call_failures(
        mcp_results,
        required_provision_ids=expected.required_provision_ids,
        required_authority_ids=expected.required_authority_ids,
        required_form_ids=expected.required_form_ids,
    )


def lawyer_research_mcp_evidence(
    expected: LawyerResearchExpectedBenchmark,
    mcp_results: tuple[McpResult, ...] = (),
) -> dict[str, Any]:
    return evidence_retrieval_report(
        mcp_results,
        required_provision_ids=expected.required_provision_ids,
        required_authority_ids=expected.required_authority_ids,
        required_form_ids=expected.required_form_ids,
    )


def evaluator_metadata() -> dict[str, str]:
    return {
        "version": BENCHMARK_VERSION,
        "evaluator_sha256": EVALUATOR_SHA256,
        "citation_normalizer_sha256": CITATION_NORMALIZER_SHA256,
        "url_identity_map_sha256": URL_IDENTITY_MAP_SHA256,
    }


def mcp_prompt(selected: tuple[LawyerResearchScenario, ...] = SCENARIOS) -> str:
    return f"""\
Use only the Ontario Civil Procedure MCP tools. Do not use the shell, inspect
repository files, or use web search.

Answer these questions:

{_cases(selected)}

{_response_instructions()}
"""


def web_prompt(selected: tuple[LawyerResearchScenario, ...] = SCENARIOS) -> str:
    return f"""\
Use live web search and current official Ontario sources only. Do not inspect
the local repository or use any local Ontario MCP.

Answer these questions:

{_cases(selected)}

{_response_instructions()}
"""


def _cases(selected: tuple[LawyerResearchScenario, ...]) -> str:
    return "\n\n".join(
        f"SCENARIO: {scenario.scenario_id}\nQUESTION: {scenario.question}"
        for scenario in selected
    )


def _response_instructions() -> str:
    return """\
Return exactly one result object for each scenario. Keep each answer to at most
60 words. Generated prose is returned for inspection
but is not scored. In `source_references`, use the source titles allowed by the
schema. For Rules and numbered directions, use one item per relevant provision
or paragraph with a bare numeric pinpoint such as `37.10` or `41`. For
the Rules of Civil Procedure Forms source, use one item per form with a
pinpoint such as `Form 37B`. Where the official catalogue has multiple rows for
the same form number or the question turns on currentness, add the version date,
for example
`Form 53 (September 1, 2024 version)`. For other authorities, use the clearest
official heading or paragraph identifier available. In the top-level
`official_urls`, include each direct official source page used across the batch
once. Copy every URL exactly from the retrieved source; do not reconstruct or
alter it. Return only the requested JSON."""


def _expected_result(
    *references: tuple[str, str],
    optional_references: tuple[tuple[str, str], ...] = (),
    source_only_references: tuple[tuple[str, str], ...] = (),
    optional_source_only_references: tuple[tuple[str, str], ...] = (),
) -> ExpectedResult:
    return ExpectedResult(
        source_references=(
            *(
                ExpectedSourceReference(source, pinpoint)
                for source, pinpoint in references
            ),
            *(
                ExpectedSourceReference(source, pinpoint, exact_pinpoint=False)
                for source, pinpoint in source_only_references
            ),
        ),
        optional_source_references=(
            *(
                ExpectedSourceReference(source, pinpoint)
                for source, pinpoint in optional_references
            ),
            *(
                ExpectedSourceReference(source, pinpoint, exact_pinpoint=False)
                for source, pinpoint in optional_source_only_references
            ),
        ),
    )


def _oracle_sha256(*, surface: int, case_ids: tuple[str, ...]) -> str:
    expected = expected_lawyer_research_benchmark(case_ids)
    selected = scenarios(surface=surface, case_ids=case_ids)
    payload = {
        "surface": surface,
        "questions": [
            {
                "scenario_id": scenario.scenario_id,
                "question": scenario.question,
            }
            for scenario in selected
        ],
        "results": {
            scenario_id: {
                "required": [
                    {
                        "source": reference.source,
                        "pinpoint": reference.pinpoint,
                        "exact_pinpoint": reference.exact_pinpoint,
                        "equivalent_pinpoints": reference.equivalent_pinpoints,
                    }
                    for reference in result.source_references
                ],
                "optional": [
                    {
                        "source": reference.source,
                        "pinpoint": reference.pinpoint,
                        "exact_pinpoint": reference.exact_pinpoint,
                        "equivalent_pinpoints": reference.equivalent_pinpoints,
                    }
                    for reference in result.optional_source_references
                ],
            }
            for scenario_id, result in expected.common.results.items()
        },
        "required_official_urls": expected.common.required_official_urls,
        "required_provision_ids": sorted(expected.required_provision_ids),
        "required_authority_ids": sorted(expected.required_authority_ids),
        "required_form_ids": sorted(expected.required_form_ids),
    }
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return sha256(encoded).hexdigest()


def comparison(
    *,
    surface: int = 0,
    case_ids: tuple[str, ...] = CASE_IDS,
    suite: str | None = None,
) -> McpWebComparison:
    selected = scenarios(surface=surface, case_ids=case_ids)
    benchmark_suffix = (
        f"-{suite}"
        if suite is not None
        else ("" if case_ids == CASE_IDS else f"-{case_ids[0]}")
    )
    required_sources = _sources_for_cases(case_ids)
    return McpWebComparison(
        benchmark_id=(
            f"ontario-lawyer-source-retrieval-{BENCHMARK_VERSION}-surface-"
            f"{surface}{benchmark_suffix}"
        ),
        description=(
            "Compare Palace and official-web source retrieval over routine "
            "lawyer questions."
        ),
        scope=(
            f"The same {len(selected)} raw lawyer questions and model "
            "configuration on both arms, differing only in access to Ontario "
            "MCP or live official-web search under the same structured "
            "source-reporting schema. Common scoring covers exact sources, "
            "pinpoints, forms, and official links; MCP evidence is observed "
            "without prescribing a room or call sequence. Generated prose and "
            "legal application are not scored."
        ),
        temporary_prefix="ontario-lawyer-research-benchmark-",
        response_schema=response_schema(selected),
        mcp_prompt=lambda: mcp_prompt(selected),
        web_prompt=lambda: web_prompt(selected),
        expected=lambda: expected_lawyer_research_benchmark(case_ids),
        score=score_lawyer_research,
        mcp_failures=lawyer_research_mcp_failures,
        mcp_evidence=lawyer_research_mcp_evidence,
        reasoning="medium",
        official_page_snapshots=tuple(
            OfficialPageSnapshot(source.url, source.content_sha256)
            for source in required_sources
            if source.content_sha256 is not None and source.url != FEES_URL
        ),
        oracle_sha256=_oracle_sha256(surface=surface, case_ids=case_ids),
        evaluator=evaluator_metadata(),
        fees_content_sha256=(
            FEES_CONTENT_SHA256
            if any(source.url == FEES_URL for source in required_sources)
            else None
        ),
    )


COMPARISON = comparison(suite="breadth")


def per_question_comparison_report(
    *,
    surface: int,
    model: str,
    reasoning: str,
    reports: tuple[dict[str, Any], ...],
    case_ids: tuple[str, ...] = CASE_IDS,
    suite: str | None = None,
) -> dict[str, Any]:
    selected = scenarios(surface=surface, case_ids=case_ids)
    if len(reports) != len(selected):
        raise ValueError("one comparison report is required per question")

    question_reports = tuple(
        _question_report(scenario, report)
        for scenario, report in zip(selected, reports, strict=True)
    )
    completed = all(item["completed"] for item in question_reports)
    mcp_passed = sum(item.get("mcp", {}).get("passed") is True for item in reports)
    web_passed = sum(item.get("web", {}).get("passed") is True for item in reports)
    web_valid = all(item.get("web", {}).get("valid") is True for item in reports)
    mcp_score = sum(int(item.get("mcp", {}).get("common_score", 0)) for item in reports)
    mcp_maximum = sum(
        int(item.get("mcp", {}).get("common_score_maximum", 0)) for item in reports
    )
    web_score = sum(int(item.get("web", {}).get("common_score", 0)) for item in reports)
    web_maximum = sum(
        int(item.get("web", {}).get("common_score_maximum", 0)) for item in reports
    )
    mcp_reference_quality = _aggregate_reference_quality(reports, "mcp")
    web_reference_quality = _aggregate_reference_quality(reports, "web")
    mcp_evidence = _aggregate_mcp_evidence(question_reports)
    mcp_times = tuple(
        float(item["mcp"]["elapsed_seconds"])
        for item in reports
        if isinstance(item.get("mcp"), dict)
        and isinstance(item["mcp"].get("elapsed_seconds"), (int, float))
    )
    web_times = tuple(
        float(item["web"]["elapsed_seconds"])
        for item in reports
        if isinstance(item.get("web"), dict)
        and isinstance(item["web"].get("elapsed_seconds"), (int, float))
    )
    paired_differences = tuple(
        item["mcp"]["elapsed_seconds"] - item["web"]["elapsed_seconds"]
        for item in question_reports
        if "mcp" in item and "web" in item
    )
    failures: list[str] = []
    for item in question_reports:
        if not item["completed"]:
            failures.append(f"{item['scenario_id']}: comparison did not complete")
    if mcp_evidence["questions_complete"] != len(selected):
        failures.append("MCP evidence did not expose every required record")
    if not web_valid:
        failures.append("at least one web arm was not a valid comparison run")
    if mcp_score <= web_score:
        failures.append("MCP aggregate common score did not exceed web")

    benchmark_suffix = (
        f"-{suite}"
        if suite is not None
        else ("" if case_ids == CASE_IDS else f"-sample-{case_ids[0]}")
    )
    benchmark = comparison(surface=surface, case_ids=case_ids, suite=suite)
    timestamp = _utc_timestamp()
    report = {
        "completed": completed,
        "benchmark_id": (
            f"ontario-lawyer-source-retrieval-{BENCHMARK_VERSION}-per-question-"
            f"surface-{surface}"
            f"{benchmark_suffix}"
        ),
        "oracle_sha256": benchmark.oracle_sha256,
        "evaluator": evaluator_metadata(),
        "source_snapshot": accepted_source_snapshot(benchmark),
        "scope": (
            "Each question ran in its own fresh same-model session, paired once "
            "with Ontario MCP retrieval and once with live official-web search "
            "under the same structured source-reporting schema."
        ),
        "model": model,
        "reasoning": reasoning,
        "questions": len(selected),
        "execution_run_id": uuid4().hex,
        "response_sha256": _responses_sha256(question_reports),
        "generated_under_evaluator": BENCHMARK_VERSION,
        "scored_under_evaluator": BENCHMARK_VERSION,
        "rescore_of": None,
        "generated_at": timestamp,
        "scored_at": timestamp,
        "retrieval_quality": {
            "mcp": {
                "strict_exact_citation_output_passes": mcp_passed,
                "common_score": mcp_score,
                "common_score_maximum": mcp_maximum,
                **mcp_reference_quality,
            },
            "web": {
                "strict_exact_citation_output_passes": web_passed,
                "common_score": web_score,
                "common_score_maximum": web_maximum,
                **web_reference_quality,
            },
            "paired_common_score": _paired_common_score(question_reports),
        },
        "mcp_evidence": mcp_evidence,
        "mcp_retrieval_path": _aggregate_retrieval_path(question_reports),
        "latency_seconds": {
            "mcp": _latency_summary(mcp_times),
            "web": _latency_summary(web_times),
            "paired": {
                "mcp_faster": sum(value < 0 for value in paired_differences),
                "web_faster": sum(value > 0 for value in paired_differences),
                "ties": sum(value == 0 for value in paired_differences),
                "median_mcp_minus_web": (
                    round(median(paired_differences), 3) if paired_differences else None
                ),
            },
        },
        "claim_passed": not failures,
        "claim_failures": failures,
        "per_question": list(question_reports),
    }
    return report


def run_per_question_comparison(
    *,
    surface: int,
    default_case_ids: tuple[str, ...] = CASE_IDS,
    suite: str | None = None,
    argv: list[str] | None = None,
) -> int:
    parser = argparse.ArgumentParser(
        description="Compare MCP and web latency one lawyer question at a time."
    )
    parser.add_argument("--model", default="gpt-5.6-luna")
    parser.add_argument("--reasoning", default="medium")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--counterbalance-arms", action="store_true")
    parser.add_argument("--case-id", action="append", choices=CASE_IDS)
    parser.add_argument("--rescore", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.rescore is not None:
        frozen = json.loads(args.rescore.read_text(encoding="utf-8"))
        if not isinstance(frozen, dict):
            raise ValueError("frozen benchmark report must be a JSON object")
        report = rescore_frozen_per_question_report(frozen)
        _emit_report(report, args.output)
        return 0 if report["claim_passed"] else 1
    case_ids = tuple(args.case_id) if args.case_id else default_case_ids
    report_suite = None if args.case_id else suite
    reports = comparison_reports(
        tuple(comparison(surface=surface, case_ids=(case_id,)) for case_id in case_ids),
        model=args.model,
        reasoning=args.reasoning,
        timeout=args.timeout,
        workers=args.workers,
        counterbalance_arms=args.counterbalance_arms,
    )
    report = per_question_comparison_report(
        surface=surface,
        model=args.model,
        reasoning=args.reasoning,
        reports=reports,
        case_ids=case_ids,
        suite=report_suite,
    )
    _emit_report(report, args.output)
    if not report["completed"]:
        return 2
    return 0 if report["claim_passed"] else 1


def rescore_frozen_per_question_report(
    frozen: dict[str, Any],
) -> dict[str, Any]:
    raw_questions = frozen.get("per_question")
    if not isinstance(raw_questions, list) or not raw_questions:
        raise ValueError("frozen report has no per-question results")
    case_id_values: list[str] = []
    for item in raw_questions:
        scenario_id = item.get("scenario_id") if isinstance(item, dict) else None
        if not isinstance(scenario_id, str):
            raise ValueError("frozen report has an invalid scenario id")
        case_id_values.append(scenario_id)
    case_ids = tuple(case_id_values)
    _validate_case_ids(case_ids)
    surface = _frozen_surface(frozen)
    reports = tuple(
        _rescore_frozen_question(item, case_id)
        for item, case_id in zip(raw_questions, case_ids, strict=True)
    )
    suite = "hard" if case_ids == HARD_CASE_IDS else None
    report = per_question_comparison_report(
        surface=surface,
        model=str(frozen.get("model", "unknown")),
        reasoning=str(frozen.get("reasoning", "unknown")),
        reports=reports,
        case_ids=case_ids,
        suite=suite,
    )
    source_bytes = json.dumps(
        frozen,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    report["benchmark_id"] += "-offline-rescore"
    report["execution_run_id"] = str(
        frozen.get("execution_run_id") or f"legacy-{report['response_sha256'][:16]}"
    )
    report["generated_under_evaluator"] = _generated_evaluator_version(frozen)
    report["scored_under_evaluator"] = BENCHMARK_VERSION
    report["generated_at"] = frozen.get("generated_at")
    report["rescore_of"] = {
        "benchmark_id": frozen.get("benchmark_id"),
        "oracle_sha256": frozen.get("oracle_sha256"),
        "report_sha256": sha256(source_bytes).hexdigest(),
        "tool_trace_available": False,
        "evidence_status": (
            "inferred from the frozen v10 validation failures; observed extra "
            "record ids are unavailable"
        ),
    }
    if isinstance(frozen.get("source_snapshot"), dict):
        report["source_snapshot"] = frozen["source_snapshot"]
    return report


def _responses_sha256(question_reports: tuple[dict[str, Any], ...]) -> str:
    payload = [
        {
            "scenario_id": item["scenario_id"],
            "mcp": item.get("mcp", {}).get("response"),
            "web": item.get("web", {}).get("response"),
        }
        for item in question_reports
    ]
    return sha256(
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def _generated_evaluator_version(frozen: dict[str, Any]) -> str:
    declared = frozen.get("generated_under_evaluator")
    if isinstance(declared, str) and declared:
        return declared
    evaluator = frozen.get("evaluator")
    if isinstance(evaluator, dict) and isinstance(evaluator.get("version"), str):
        return str(evaluator["version"])
    benchmark_id = frozen.get("benchmark_id")
    if isinstance(benchmark_id, str):
        match = re.search(r"-v(\d+)-", benchmark_id)
        if match is not None:
            return f"v{match.group(1)}"
    return "unknown"


def _utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def _rescore_frozen_question(
    frozen: object,
    case_id: str,
) -> dict[str, Any]:
    if not isinstance(frozen, dict):
        raise ValueError(f"invalid frozen result for {case_id}")
    expected = expected_lawyer_research_benchmark((case_id,))
    result: dict[str, Any] = {
        "completed": frozen.get("completed") is True,
        "benchmark_id": case_id,
    }
    for arm in ("mcp", "web"):
        old_arm = frozen.get(arm)
        if not isinstance(old_arm, dict) or not isinstance(
            old_arm.get("response"), dict
        ):
            continue
        score = score_lawyer_research(old_arm["response"], expected)
        non_scoring_failures = _legacy_non_scoring_failures(
            old_arm.get("failures"),
            arm=arm,
        )
        failures = (*score.failures, *non_scoring_failures)
        rescored: dict[str, Any] = {
            "passed": not failures,
            "valid": not non_scoring_failures,
            "common_score": score.points,
            "common_score_maximum": score.maximum,
            "elapsed_seconds": old_arm.get("elapsed_seconds"),
            "failures": list(failures),
            "response": old_arm["response"],
            **source_quality_metrics(score),
        }
        if arm == "mcp":
            rescored["evidence"] = (
                old_arm["evidence"]
                if isinstance(old_arm.get("evidence"), dict)
                else _legacy_evidence_report(
                    expected,
                    old_arm.get("failures"),
                )
            )
        result[arm] = rescored
    return result


def _legacy_non_scoring_failures(value: object, *, arm: str) -> tuple[str, ...]:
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


def _legacy_evidence_report(
    expected: LawyerResearchExpectedBenchmark,
    failures: object,
) -> dict[str, Any]:
    failure_text = (
        "\n".join(item for item in failures if isinstance(item, str))
        if isinstance(failures, list)
        else ""
    )
    kinds = {
        "provisions": expected.required_provision_ids,
        "authorities": expected.required_authority_ids,
        "forms": expected.required_form_ids,
    }
    report: dict[str, Any] = {
        "complete": "MCP results did not expose" not in failure_text,
        "legacy_inference": True,
    }
    all_missing_ids: set[str] = set()
    required_records_found = 0
    required_records_total = 0
    for kind, required_ids in kinds.items():
        marker = f"MCP results did not expose required {kind}: "
        missing_ids: set[str] = set()
        for line in failure_text.splitlines():
            if line.startswith(marker):
                missing_ids.update(line.removeprefix(marker).split(", "))
        all_missing_ids.update(missing_ids)
        required_records_found += len(required_ids - missing_ids)
        required_records_total += len(required_ids)
        report[kind] = {
            "required": len(required_ids),
            "found": len(required_ids - missing_ids),
            "required_ids": sorted(required_ids),
            "observed_ids": None,
            "missing_ids": sorted(missing_ids),
        }
    report["required_records_found"] = required_records_found
    report["required_records_total"] = required_records_total
    report["missing_record_ids"] = sorted(all_missing_ids)
    return report


def _frozen_surface(frozen: dict[str, Any]) -> int:
    benchmark_id = frozen.get("benchmark_id")
    if isinstance(benchmark_id, str):
        match = re.search(r"surface-(\d+)", benchmark_id)
        if match is not None:
            surface = int(match.group(1))
            if surface in range(3):
                return surface
    raise ValueError("frozen report does not identify a supported surface")


def _emit_report(report: dict[str, Any], output: Path | None) -> None:
    rendered = json.dumps(report, indent=2)
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


def _question_report(
    scenario: LawyerResearchScenario,
    report: dict[str, Any],
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "scenario_id": scenario.scenario_id,
        "question": scenario.question,
        "completed": report.get("completed") is True,
    }
    for field in (
        "source_preflight_error",
        "source_url",
        "live_catalog_sha256",
        "expected_catalog_sha256",
        "live_content_sha256",
        "expected_content_sha256",
        "mcp_error",
        "web_error",
    ):
        if field in report:
            result[field] = report[field]
    for arm in ("mcp", "web"):
        arm_report = report.get(arm)
        if not isinstance(arm_report, dict):
            continue
        result[arm] = {
            "passed": arm_report.get("passed") is True,
            "common_score": arm_report.get("common_score"),
            "common_score_maximum": arm_report.get("common_score_maximum"),
            "elapsed_seconds": arm_report.get("elapsed_seconds"),
            "failures": arm_report.get("failures", []),
        }
        for field in ("tool_calls", "failed_tool_calls"):
            if isinstance(arm_report.get(field), list):
                result[arm][field] = arm_report[field]
        if isinstance(arm_report.get("response"), dict):
            result[arm]["response"] = arm_report["response"]
        for metric in (
            "final_source_identity_recall",
            "exact_pinpoint_recall",
            "citation_relevance_precision",
            "citation_minimality",
            "official_link_validity",
            "source_currentness",
        ):
            if isinstance(arm_report.get(metric), dict):
                result[arm][metric] = arm_report[metric]
        if isinstance(arm_report.get("schema_conformant"), bool):
            result[arm]["schema_conformant"] = arm_report["schema_conformant"]
        if arm == "mcp" and isinstance(arm_report.get("evidence"), dict):
            evidence = dict(arm_report["evidence"])
            path = evidence.get("retrieval_path")
            if isinstance(path, dict):
                path = dict(path)
                failed_calls = result[arm].get("failed_tool_calls", [])
                path["failed_tool_calls"] = (
                    len(failed_calls) if isinstance(failed_calls, list) else 0
                )
                path["evidence_to_final_pinpoint_transfer"] = (
                    _evidence_to_final_pinpoint_transfer(
                        evidence,
                        result[arm].get("exact_pinpoint_recall"),
                    )
                )
                evidence["retrieval_path"] = path
            result[arm]["evidence"] = evidence
    if "mcp" in result and "web" in result:
        mcp_elapsed = result["mcp"]["elapsed_seconds"]
        web_elapsed = result["web"]["elapsed_seconds"]
        if mcp_elapsed == web_elapsed:
            faster_arm = "tie"
        elif mcp_elapsed < web_elapsed:
            faster_arm = "mcp"
        else:
            faster_arm = "web"
        result["faster_arm"] = faster_arm
        result["elapsed_difference_seconds"] = round(abs(mcp_elapsed - web_elapsed), 3)
    return result


def _latency_summary(values: tuple[float, ...]) -> dict[str, int | float | None]:
    if not values:
        return {"samples": 0, "total": None, "median": None, "p90": None}
    return {
        "samples": len(values),
        "total": round(sum(values), 3),
        "median": round(median(values), 3),
        "p90": round(_percentile(values, 0.9), 3),
    }


def _aggregate_reference_quality(
    reports: tuple[dict[str, Any], ...],
    arm: str,
) -> dict[str, Any]:
    totals = {
        "final_source_identity_recall": {"found": 0, "required": 0},
        "exact_pinpoint_recall": {"found": 0, "required": 0},
        "citation_relevance_precision": {"relevant": 0, "selected": 0},
        "citation_minimality": {"essential": 0, "selected": 0},
        "official_link_validity": {"found": 0, "required": 0},
        "source_currentness": {
            "current": 0,
            "stale": 0,
            "unknown": 0,
            "required": 0,
        },
    }
    schema_conformant = 0
    for report in reports:
        arm_report = report.get(arm)
        if not isinstance(arm_report, dict):
            continue
        for metric, fields in totals.items():
            observed = arm_report.get(metric)
            if not isinstance(observed, dict):
                continue
            for field in fields:
                fields[field] += int(observed.get(field, 0))
        if arm_report.get("schema_conformant") is True:
            schema_conformant += 1
    if not any(any(fields.values()) for fields in totals.values()):
        return {}
    result: dict[str, Any] = {metric: fields for metric, fields in totals.items()}
    for metric in (
        "final_source_identity_recall",
        "exact_pinpoint_recall",
        "official_link_validity",
    ):
        fields = result[metric]
        fields["rate"] = _rate(fields["found"], fields["required"])
    result["citation_relevance_precision"]["rate"] = _rate(
        result["citation_relevance_precision"]["relevant"],
        result["citation_relevance_precision"]["selected"],
    )
    result["citation_minimality"]["rate"] = _rate(
        result["citation_minimality"]["essential"],
        result["citation_minimality"]["selected"],
    )
    result["schema_conformance"] = {
        "questions": schema_conformant,
        "total": len(reports),
        "rate": _rate(schema_conformant, len(reports)),
    }
    return result


def _aggregate_mcp_evidence(
    question_reports: tuple[dict[str, Any], ...],
) -> dict[str, Any]:
    required_ids_by_kind = {
        "provisions": set[str](),
        "authorities": set[str](),
        "forms": set[str](),
    }
    found_ids_by_kind = {
        "provisions": set[str](),
        "authorities": set[str](),
        "forms": set[str](),
    }
    result: dict[str, Any] = {
        "questions_complete": 0,
        "questions_total": len(question_reports),
        "missing_by_question": [],
    }
    for question_report in question_reports:
        mcp = question_report.get("mcp")
        evidence = mcp.get("evidence") if isinstance(mcp, dict) else None
        if not isinstance(evidence, dict):
            result["missing_by_question"].append(
                {
                    "scenario_id": question_report["scenario_id"],
                    "reason": "evidence report missing",
                }
            )
            continue
        if evidence.get("complete") is True:
            result["questions_complete"] += 1
        missing: dict[str, list[str]] = {}
        for kind in ("provisions", "authorities", "forms"):
            details = evidence.get(kind)
            if not isinstance(details, dict):
                continue
            required_ids = {
                str(item)
                for item in details.get("required_ids", [])
                if isinstance(item, str)
            }
            missing_ids = details.get("missing_ids")
            missing_id_set = (
                {str(item) for item in missing_ids if isinstance(item, str)}
                if isinstance(missing_ids, list)
                else set()
            )
            required_ids_by_kind[kind].update(required_ids)
            found_ids_by_kind[kind].update(required_ids - missing_id_set)
            if missing_id_set:
                missing[kind] = sorted(missing_id_set)
        if missing:
            result["missing_by_question"].append(
                {"scenario_id": question_report["scenario_id"], **missing}
            )
    all_required_ids: set[str] = set()
    all_found_ids: set[str] = set()
    for kind in ("provisions", "authorities", "forms"):
        required_ids = required_ids_by_kind[kind]
        found_ids = found_ids_by_kind[kind]
        result[kind] = {
            "found": len(found_ids),
            "required": len(required_ids),
            "rate": _rate(len(found_ids), len(required_ids)),
        }
        all_required_ids.update(required_ids)
        all_found_ids.update(found_ids)
    result["required_records_found"] = len(all_found_ids)
    result["required_records_total"] = len(all_required_ids)
    result["missing_record_ids"] = sorted(all_required_ids - all_found_ids)
    return result


def _evidence_to_final_pinpoint_transfer(
    evidence: dict[str, Any],
    exact_pinpoint_recall: object,
) -> dict[str, int | float | bool | None]:
    if evidence.get("complete") is not True or not isinstance(
        exact_pinpoint_recall,
        dict,
    ):
        return {
            "measurable": False,
            "found": None,
            "required": None,
            "rate": None,
        }
    found = int(exact_pinpoint_recall.get("found", 0))
    required = int(exact_pinpoint_recall.get("required", 0))
    return {
        "measurable": True,
        "found": found,
        "required": required,
        "rate": _rate(found, required),
    }


def _aggregate_retrieval_path(
    question_reports: tuple[dict[str, Any], ...],
) -> dict[str, Any]:
    first_search = {"found": 0, "required": 0}
    first_five = {"found": 0, "required": 0}
    transfer = {"found": 0, "required": 0, "questions": 0}
    best_ranks: list[int] = []
    ranked_required = 0
    discovery_calls: list[int] = []
    evidence_calls: list[int] = []
    typed_records: list[int] = []
    typed_records_by_kind: dict[str, int] = {}
    failed_tool_calls = 0
    questions_measured = 0

    for question_report in question_reports:
        mcp = question_report.get("mcp")
        evidence = mcp.get("evidence") if isinstance(mcp, dict) else None
        path = evidence.get("retrieval_path") if isinstance(evidence, dict) else None
        if not isinstance(path, dict):
            continue
        questions_measured += 1
        for destination, field in (
            (first_search, "first_search_required_recall"),
            (first_five, "required_records_in_first_five"),
        ):
            value = path.get(field)
            if isinstance(value, dict):
                destination["found"] += int(value.get("found", 0))
                destination["required"] += int(value.get("required", 0))
        ranks = path.get("best_required_record_rank")
        if isinstance(ranks, dict):
            ranked_required += len(ranks)
            best_ranks.extend(
                int(value) for value in ranks.values() if isinstance(value, int)
            )
        discovery = path.get("tool_calls_to_discovery_complete")
        if isinstance(discovery, int):
            discovery_calls.append(discovery)
        evidence_calls_value = path.get("tool_calls_to_evidence_complete")
        if isinstance(evidence_calls_value, int):
            evidence_calls.append(evidence_calls_value)
        inventory = path.get("typed_records_returned")
        if isinstance(inventory, dict):
            total = inventory.get("total")
            if isinstance(total, int):
                typed_records.append(total)
            by_kind = inventory.get("by_kind")
            if isinstance(by_kind, dict):
                for kind, count in by_kind.items():
                    if isinstance(kind, str) and isinstance(count, int):
                        typed_records_by_kind[kind] = (
                            typed_records_by_kind.get(kind, 0) + count
                        )
        failed = path.get("failed_tool_calls")
        if isinstance(failed, int):
            failed_tool_calls += failed
        observed_transfer = path.get("evidence_to_final_pinpoint_transfer")
        if (
            isinstance(observed_transfer, dict)
            and observed_transfer.get("measurable") is True
        ):
            transfer["questions"] += 1
            transfer["found"] += int(observed_transfer.get("found", 0))
            transfer["required"] += int(observed_transfer.get("required", 0))

    return {
        "questions_measured": questions_measured,
        "first_search_required_recall": {
            **first_search,
            "rate": _rate(first_search["found"], first_search["required"]),
        },
        "best_required_record_rank": {
            "ranked": len(best_ranks),
            "required": ranked_required,
            "median": round(median(best_ranks), 3) if best_ranks else None,
            "p90": round(_percentile(tuple(best_ranks), 0.9), 3)
            if best_ranks
            else None,
        },
        "required_records_in_first_five": {
            **first_five,
            "rate": _rate(first_five["found"], first_five["required"]),
        },
        "tool_calls_to_discovery_complete": _count_summary(discovery_calls),
        "tool_calls_to_evidence_complete": _count_summary(evidence_calls),
        "typed_records_returned_total": _count_summary(typed_records),
        "typed_records_returned_by_kind": dict(sorted(typed_records_by_kind.items())),
        "failed_tool_calls": failed_tool_calls,
        "evidence_to_final_pinpoint_transfer": {
            **transfer,
            "rate": _rate(transfer["found"], transfer["required"]),
        },
    }


def _count_summary(values: list[int]) -> dict[str, int | float | None]:
    return {
        "samples": len(values),
        "total": sum(values) if values else None,
        "median": round(median(values), 3) if values else None,
        "p90": round(_percentile(tuple(values), 0.9), 3) if values else None,
    }


def _paired_common_score(
    question_reports: tuple[dict[str, Any], ...],
) -> dict[str, int]:
    result = {"mcp_higher": 0, "web_higher": 0, "ties": 0}
    for question_report in question_reports:
        mcp = question_report.get("mcp")
        web = question_report.get("web")
        if not isinstance(mcp, dict) or not isinstance(web, dict):
            continue
        mcp_score = int(mcp.get("common_score", 0))
        web_score = int(web.get("common_score", 0))
        if mcp_score > web_score:
            result["mcp_higher"] += 1
        elif web_score > mcp_score:
            result["web_higher"] += 1
        else:
            result["ties"] += 1
    return result


def _rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def _percentile(values: tuple[float, ...], percentile: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * fraction


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--surface", type=int, choices=range(3), default=0)
    parser.add_argument("--suite", choices=tuple(SUITE_CASE_IDS), default="breadth")
    parser.add_argument("--per-question", action="store_true")
    args, remaining = parser.parse_known_args(argv)
    case_ids = SUITE_CASE_IDS[args.suite]
    if args.per_question:
        return run_per_question_comparison(
            surface=args.surface,
            default_case_ids=case_ids,
            suite=args.suite,
            argv=remaining,
        )
    return run_comparison(
        comparison(surface=args.surface, case_ids=case_ids, suite=args.suite),
        remaining,
    )


if __name__ == "__main__":
    sys.exit(main())
