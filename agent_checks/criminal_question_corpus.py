"""Readable, source-resolved questions for Ontario criminal procedure."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal, cast, get_args

from ontario_civil_procedure.model import CompiledRelease, Provision

from .reviewed_question_bank import (
    QuestionBankSpec,
    load_resolved_question_bank,
    normalize_pinpoint,
)

CRIMINAL_QUESTION_BANK = Path(__file__).with_name("criminal_question_bank.yaml")

CriminalQuestionLane = Literal[
    "ocj_applications",
    "appearance_and_filing",
    "bail_and_release",
    "case_management_and_pretrials",
    "scj_applications",
    "trial_scheduling",
    "summary_conviction_appeals",
    "coa_commencement",
    "coa_perfection",
    "coa_special_proceedings",
    "court_access_and_technology",
    "public_and_local_workflows",
    "jury_and_shared_scj_operations",
    "federal_bail_and_process",
    "youth_criminal_procedure",
    "evidence_and_statutory_forms",
]
CriminalQueryForm = Literal["comparison", "multi_part", "workflow"]
CriminalQuestionPartition = Literal["development", "holdout"]

_AUTHORITY_ALIASES = {
    "ocj_rules": "authority.ocj-criminal-rules",
    "ocj_commentary": "authority.ocj-criminal-rules-commentary",
    "scj_rules": "authority.scj-criminal-rules",
    "scj_rule_notes": "authority.scj-criminal-rules-guidance",
    "coa_rules": "authority.coa-criminal-appeal-rules",
    "ocj_filing": "authority.ocj-criminal-serving-filing",
    "ocj_appearance": "authority.ocj-criminal-mode-appearance",
    "ocj_remote": "authority.ocj-remote-appearance-code",
    "ocj_bail": "authority.ocj-bail-hearing-direction",
    "ocj_surety": "authority.ocj-expanded-surety-protocol",
    "ocj_variation": "authority.ocj-consent-variation-procedures",
    "ocj_case_management": "authority.ocj-criminal-case-management",
    "ocj_jordan": "authority.ocj-jordan-trial-scheduling",
    "ocj_twelve_week": "authority.ocj-twelve-week-adjournment",
    "ocj_waiver": "authority.ocj-custody-appearance-waiver",
    "ocj_intensive": "authority.ocj-intensive-case-management",
    "ocj_jpt": "authority.ocj-judicial-pretrial-best-practices",
    "ocj_scheduling": "authority.ocj-trial-scheduling-procedure",
    "ocj_trial_dates": "authority.ocj-trial-dates-direction",
    "ocj_11b": "authority.ocj-section-11b-direction",
    "ocj_private": "authority.ocj-private-prosecution-guide",
    "ocj_peace_bond": "authority.ocj-peace-bond-guide",
    "ocj_devices": "authority.ocj-public-access-electronic-devices",
    "ocj_media": "authority.ocj-media-proceeding-access",
    "ocj_media_recordings": "authority.ocj-media-recording-access",
    "designated_media": "authority.joint-courts-designated-media",
    "ocj_recordings": "authority.ocj-digital-recording-policy",
    "criminal_files": "authority.ontario-criminal-court-file-access",
    "criminal_exhibits": "authority.ontario-criminal-exhibit-access",
    "criminal_access_fees": "authority.ontario-criminal-record-access-fees",
    "scj_devices": "authority.scj-electronic-devices",
    "scj_recordings": "authority.scj-digital-recordings-transcripts",
    "scj_virtual": "authority.scj-virtual-courtroom-etiquette",
    "scj_pd": "authority.scj-criminal-practice-direction",
    "scj_central_east": "authority.scj-central-east-criminal-direction",
    "scj_central_south": "authority.scj-central-south-criminal-direction",
    "scj_central_west": "authority.scj-central-west-criminal-direction",
    "scj_east": "authority.scj-east-criminal-direction",
    "scj_northeast": "authority.scj-northeast-criminal-direction",
    "scj_northwest": "authority.scj-northwest-criminal-direction",
    "scj_southwest": "authority.scj-southwest-criminal-direction",
    "scj_toronto": "authority.scj-toronto-criminal-direction",
    "ocj_bail_waiver": "authority.ocj-bail-waiver-bring-forward",
    "ocj_north_bay": "authority.ocj-north-bay-streamlined-case-management",
    "ocj_oshawa": "authority.ocj-oshawa-streamlined-case-management",
    "ocj_windsor": "authority.ocj-windsor-streamlined-case-management",
    "ocj_written_release": "authority.ocj-written-consent-release-pilot",
    "ocj_thunder_bay": "authority.ocj-thunder-bay-written-consent-release-process",
    "ocj_brantford": "authority.ocj-brantford-written-consent-release-process",
    "ocj_toronto_srp": "authority.ocj-toronto-self-represented-court",
    "ocj_idvc": "authority.ocj-toronto-integrated-domestic-violence-court",
    "coa_pd": "authority.coa-criminal-appeal-practice-direction",
    "coa_general": "authority.coa-general-practice-direction",
    "coa_naming": "authority.coa-electronic-material-naming-conventions",
    "coa_lower_records": "authority.coa-criminal-lower-court-records-direction",
    "juries_act": "authority.juries-act",
    "jury_reg": "authority.rro-1990-reg-680-juries-general",
    "criminal_code": "authority.criminal-code",
    "ycja": "authority.youth-criminal-justice-act",
    "canada_evidence": "authority.canada-evidence-act",
    "cdsa": "authority.controlled-drugs-and-substances-act",
    "recording_reg": "authority.oreg-158-03-recordings-and-transcripts",
    "cja": "authority.courts-of-justice-act",
}
_FORM_AUTHORITIES = {
    "ops_form": "authority.ocj-criminal-operational-form-content",
    "ocj_form": "authority.ontario-ocj-criminal-form-content",
    "scj_form": "authority.ontario-scj-criminal-form-content",
    "scj_jpt_form": "authority.ontario-scj-criminal-jpt-form-content",
    "coa_form": "authority.ontario-coa-criminal-appeal-form-content",
    "coa_practice_form": "authority.ontario-coa-criminal-practice-form-content",
    "jury_form": "authority.ontario-juries-form-content",
    "scj_shared_form": "authority.ontario-superior-court-document-content",
    "scj_publication_form": "authority.ontario-scj-publication-ban-form-content",
    "evidence_form": "authority.ontario-evidence-certificate-form-content",
    "toronto_checklist": (
        "authority.ocj-toronto-first-appearance-checklist-content"
    ),
    "oshawa_checklist": "authority.ocj-oshawa-first-appearance-checklist-content",
}
_LANES = frozenset(get_args(CriminalQuestionLane))
_SPEC = QuestionBankSpec(
    label="criminal",
    lanes=_LANES,
    authority_aliases=_AUTHORITY_ALIASES,
    form_authorities=_FORM_AUTHORITIES,
    minimum_sources=1,
    partitioned=True,
)


@dataclass(frozen=True, slots=True)
class CriminalQuestion:
    scenario_id: str
    lane: CriminalQuestionLane
    query_form: CriminalQueryForm
    partition: CriminalQuestionPartition
    question: str
    source_refs: tuple[str, ...]
    authority_ids: tuple[str, ...]
    required_provision_ids: tuple[str, ...]
    citation_pinpoints: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class CriminalQuestionCorpus:
    version: str
    reviewed_on: date
    questions: tuple[CriminalQuestion, ...]


def load_criminal_question_corpus(
    compiled: CompiledRelease,
    path: Path = CRIMINAL_QUESTION_BANK,
) -> CriminalQuestionCorpus:
    """Load readable source references and resolve each reviewed oracle."""

    bank = load_resolved_question_bank(compiled, path, _SPEC)
    questions = tuple(
        CriminalQuestion(
            scenario_id=item.scenario_id,
            lane=cast(CriminalQuestionLane, item.lane),
            query_form=cast(CriminalQueryForm, item.query_form),
            partition=cast(CriminalQuestionPartition, item.partition),
            question=item.question,
            source_refs=item.source_refs,
            authority_ids=item.authority_ids,
            required_provision_ids=item.required_provision_ids,
            citation_pinpoints=tuple(
                (
                    provision.provision_id,
                    (
                        _form_citation_pinpoint(locator, provision)
                        if alias in _FORM_AUTHORITIES
                        else locator
                    ),
                )
                for source_ref, provision in zip(
                    item.source_refs,
                    item.provisions,
                    strict=True,
                )
                for alias, separator, locator in (source_ref.partition("::"),)
                if separator
                and normalize_pinpoint(locator)
                != normalize_pinpoint(provision.pinpoint)
            ),
        )
        for item in bank.questions
    )
    return CriminalQuestionCorpus(bank.version, bank.reviewed_on, questions)


def _form_citation_pinpoint(locator: str, provision: Provision) -> str:
    if re.fullmatch(r"\d+[A-Za-z]?(?:\s*&\s*\d+[A-Za-z]?)?", locator):
        return f"Form {locator}"
    return provision.pinpoint
