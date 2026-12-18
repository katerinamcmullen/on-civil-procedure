"""Readable, source-resolved family-procedure development questions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal, cast, get_args

from ontario_civil_procedure.model import CompiledRelease

from .reviewed_question_bank import QuestionBankSpec, load_resolved_question_bank

FAMILY_QUESTION_BANK = Path(__file__).with_name("family_question_bank.yaml")

FamilyQuestionLane = Literal[
    "forum_and_starting",
    "service_filing_records",
    "disclosure_and_support",
    "motions_and_conferences",
    "evidence_experts_trial",
    "orders_costs_enforcement",
    "child_protection_secure_treatment",
    "adoption_parenting_divorce",
    "arbitration_cross_border_abduction",
    "children_safety_privacy",
    "appeals_case_management_bjdr",
    "forms_and_workflows",
]
FamilyQueryForm = Literal["comparison", "multi_part", "workflow"]

_AUTHORITY_ALIASES = {
    "rules": "authority.family-law-rules",
    "guide": "authority.ontario-family-court-guide",
    "ocj_case": "authority.ocj-family-case-guide",
    "ocj_case_center": "authority.ocj-family-case-center-guide",
    "ocj_protection": "authority.ocj-child-protection-guide",
    "ocj_protection_court": "authority.ocj-child-protection-court-guide",
    "ocj_trial": "authority.ocj-family-trial-guide",
    "ocj_scheduling": "authority.ocj-family-scheduling-guidance",
    "scj_pd": "authority.scj-family-practice-direction",
    "coa_appeal": "authority.coa-family-appeal-guide",
    "divisional_appeal": "authority.ontario-divisional-court-appeal-guide",
    "ocl": "authority.ontario-childrens-lawyer-family-guidance",
    "fro": "authority.ontario-support-enforcement-guidance",
    "arbitration": "authority.ontario-family-arbitration-guidance",
    "iso": "authority.ontario-interjurisdictional-support-guidance",
    "abduction": "authority.ontario-international-child-abduction-guidance",
    "secure": "authority.ontario-secure-treatment-guidance",
    "court_files": "authority.ontario-family-court-file-access-guidance",
    "family_services": "authority.ontario-family-justice-services-guidance",
    "online_filing": "authority.ontario-family-online-filing-guidance",
}
_FORM_AUTHORITIES = {"form": "authority.ontario-family-law-form-content"}
_LANES = frozenset(get_args(FamilyQuestionLane))
_SPEC = QuestionBankSpec(
    label="family",
    lanes=_LANES,
    authority_aliases=_AUTHORITY_ALIASES,
    form_authorities=_FORM_AUTHORITIES,
    minimum_sources=2,
    partitioned=False,
)


@dataclass(frozen=True, slots=True)
class FamilyQuestion:
    scenario_id: str
    lane: FamilyQuestionLane
    query_form: FamilyQueryForm
    question: str
    source_refs: tuple[str, ...]
    authority_ids: tuple[str, ...]
    required_provision_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class FamilyQuestionCorpus:
    version: str
    reviewed_on: date
    questions: tuple[FamilyQuestion, ...]


def load_family_question_corpus(
    compiled: CompiledRelease,
    path: Path = FAMILY_QUESTION_BANK,
) -> FamilyQuestionCorpus:
    """Load the bank and resolve readable source references exactly once."""

    bank = load_resolved_question_bank(compiled, path, _SPEC)
    questions = tuple(
        FamilyQuestion(
            scenario_id=item.scenario_id,
            lane=cast(FamilyQuestionLane, item.lane),
            query_form=cast(FamilyQueryForm, item.query_form),
            question=item.question,
            source_refs=item.source_refs,
            authority_ids=item.authority_ids,
            required_provision_ids=item.required_provision_ids,
        )
        for item in bank.questions
    )
    return FamilyQuestionCorpus(bank.version, bank.reviewed_on, questions)
