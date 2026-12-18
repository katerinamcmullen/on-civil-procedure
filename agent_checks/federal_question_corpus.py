"""Reviewed source-led questions for Federal Courts procedure."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal, cast, get_args

from ontario_civil_procedure.model import CompiledRelease

from .reviewed_question_bank import QuestionBankSpec, load_resolved_question_bank

FEDERAL_QUESTION_BANK = Path(__file__).with_name("federal_question_bank.yaml")

FederalQuestionLane = Literal[
    "jurisdiction_and_remedies",
    "actions_and_pleadings",
    "evidence_discovery_and_trial",
    "filing_service_and_time",
    "applications_motions_and_management",
    "confidentiality_language_and_access",
    "judgments_costs_and_enforcement",
    "appeals_and_fca",
    "specialized_proceedings_and_court_policy",
    "immigration_commencement_and_records",
    "immigration_post_leave_and_appeals",
    "immigration_urgent_and_settlement",
    "immigration_current_orders_and_operations",
]
FederalQueryForm = Literal["comparison", "multi_part", "workflow"]
FederalQuestionPartition = Literal["development", "holdout"]

_AUTHORITY_ALIASES = {
    "act": "authority.federal-courts-act",
    "rules": "authority.federal-courts-rules",
    "crown": "authority.crown-liability-and-proceedings-act",
    "evidence": "authority.canada-evidence-act",
    "interpretation": "authority.interpretation-act",
    "languages": "authority.official-languages-act",
    "general": "authority.federal-court-general-practice-guidelines",
    "deadline": "authority.federal-court-deadline-guideline",
    "efile": "authority.federal-court-e-filing",
    "emotion": "authority.federal-court-e-motion",
    "eorder": "authority.federal-court-e-order",
    "registry": "authority.federal-court-registry",
    "registry_services": "authority.federal-court-registry-services",
    "action_chart": "authority.federal-court-action-chart",
    "action_check": "authority.federal-court-action-checklist",
    "simplified_chart": "authority.federal-court-simplified-action-chart",
    "jr_chart": "authority.federal-court-judicial-review-chart",
    "jr_check": "authority.federal-court-judicial-review-checklist",
    "motion_chart": "authority.federal-court-motion-chart",
    "costs_guide": "authority.federal-court-bill-of-costs-guide",
    "unit_value": "authority.federal-court-tariff-b-unit-value",
    "fca_direction": "authority.fca-consolidated-practice-direction",
    "fca_efile": "authority.fca-e-filing-guide",
    "fca_efile_intro": "authority.fca-e-filing-introduction",
    "fca_terms": "authority.fca-e-filing-terms",
    "fca_efile_faq": "authority.fca-e-filing-faq",
    "fca_comparison": "authority.fca-appeal-jr-comparison",
    "fca_charts": "authority.fca-procedural-charts",
    "fca_examples": "authority.fca-document-examples",
    "fca_hearing": "authority.fca-hearing-guide",
    "fca_costs": "authority.fca-costs-guide",
    "fca_interpreter": "authority.fca-interpreter-guidance",
    "fca_faq": "authority.fca-frequently-asked-questions",
    "fca_registry": "authority.fca-registry-guidance",
    "complex": "authority.federal-court-complex-proceedings-guidelines",
    "pmnoc": "authority.patented-medicines-notice-of-compliance-regulations",
    "pmnoc_checklist": "authority.federal-court-pmnoc-timetable-checklist",
    "indigenous": "authority.federal-court-indigenous-law-guidelines",
    "ai": "authority.federal-court-ai-notice",
    "model_orders": "authority.federal-court-model-order-content",
    "ita": "authority.federal-court-ita-montreal-motions-notice",
    "retention": "authority.federal-court-document-retention-schedule",
    "irpa": (
        "authority.immigration-and-refugee-protection-act-"
        "federal-court-procedure"
    ),
    "citizenship": "authority.citizenship-act-federal-court-procedure",
    "ir_rules": (
        "authority.federal-courts-citizenship-immigration-"
        "refugee-protection-rules"
    ),
    "ir_guidelines": "authority.federal-court-immigration-practice-guidelines",
    "backlog": "authority.federal-court-immigration-backlog-order",
    "family_order": "authority.federal-court-immigration-family-application-order",
    "reduced_order": (
        "authority.federal-court-immigration-reduced-memorandum-order"
    ),
    "settlements": "authority.federal-court-immigration-settlement-templates",
    "c12": "authority.federal-court-irpa-constitutional-challenge-order",
    "immigration_guide": "authority.federal-court-immigration-application-guide",
    "citizenship_guide": "authority.federal-court-citizenship-application-guide",
    "immigration_chart": "authority.federal-court-immigration-procedural-chart",
    "citizenship_chart": "authority.federal-court-citizenship-procedural-chart",
    "immigration_check": "authority.federal-court-immigration-filing-checklist",
    "citizenship_check": "authority.federal-court-citizenship-filing-checklist",
    "ir1_online": "authority.federal-court-ir-1-online-guidance",
    "representation": "authority.federal-court-immigration-representation-guidance",
}
_FORM_AUTHORITIES = {
    "form": "authority.federal-courts-rules",
    "ir_form": (
        "authority.federal-courts-citizenship-immigration-"
        "refugee-protection-rules"
    ),
    "fca_form": "authority.fca-administrative-form-content",
}
_SPEC = QuestionBankSpec(
    label="federal",
    lanes=frozenset(get_args(FederalQuestionLane)),
    authority_aliases=_AUTHORITY_ALIASES,
    form_authorities=_FORM_AUTHORITIES,
    minimum_sources=2,
    partitioned=True,
    forms_are_root_provisions=False,
)


@dataclass(frozen=True, slots=True)
class FederalQuestion:
    scenario_id: str
    lane: FederalQuestionLane
    query_form: FederalQueryForm
    partition: FederalQuestionPartition
    question: str
    source_refs: tuple[str, ...]
    authority_ids: tuple[str, ...]
    required_provision_ids: tuple[str, ...]
    citation_pinpoints: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class FederalQuestionCorpus:
    version: str
    reviewed_on: date
    questions: tuple[FederalQuestion, ...]


def load_federal_question_corpus(
    compiled: CompiledRelease,
    path: Path = FEDERAL_QUESTION_BANK,
) -> FederalQuestionCorpus:
    bank = load_resolved_question_bank(compiled, path, _SPEC)
    questions = tuple(
        FederalQuestion(
            scenario_id=item.scenario_id,
            lane=cast(FederalQuestionLane, item.lane),
            query_form=cast(FederalQueryForm, item.query_form),
            partition=cast(FederalQuestionPartition, item.partition),
            question=item.question,
            source_refs=item.source_refs,
            authority_ids=item.authority_ids,
            required_provision_ids=item.required_provision_ids,
            citation_pinpoints=tuple(
                (provision.provision_id, _form_pinpoint(alias, locator))
                for source_ref, provision in zip(
                    item.source_refs,
                    item.provisions,
                    strict=True,
                )
                for alias, separator, locator in (source_ref.partition("::"),)
                if separator and alias in _FORM_AUTHORITIES
            ),
        )
        for item in bank.questions
    )
    return FederalQuestionCorpus(bank.version, bank.reviewed_on, questions)


def _form_pinpoint(alias: str, locator: str) -> str:
    if alias in {"form", "ir_form"}:
        return f"Form {locator}"
    return locator
