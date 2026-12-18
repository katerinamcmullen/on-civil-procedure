"""Readable, source-resolved questions for the composed civil release."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal, cast, get_args

from ontario_civil_procedure.model import CompiledRelease

from .reviewed_question_bank import (
    QuestionBankSpec,
    load_resolved_question_bank,
    normalize_pinpoint,
)

CIVIL_QUESTION_BANK = Path(__file__).with_name("civil_question_bank.yaml")

CivilQuestionLane = Literal[
    "core_litigation",
    "court_access_and_records",
    "small_claims_and_construction",
    "estates_trusts_and_property",
    "public_cross_border_and_arbitration",
    "judgment_enforcement_and_creditors",
    "bankruptcy_and_proposals",
    "restructuring_and_commercial_list",
]
CivilQueryForm = Literal["comparison", "multi_part", "workflow"]
CivilQuestionPartition = Literal["development", "holdout"]

_AUTHORITY_ALIASES = {
    "rules": "authority.rules-of-civil-procedure",
    "aja": "authority.administration-of-justice-act",
    "fee_reg": "authority.oreg-2-05-fee-waiver",
    "transcript_fees": "authority.oreg-94-14-court-transcript-fees",
    "sheriff_fees": "authority.oreg-294-92-sheriffs-fees",
    "bilingual_reg": "authority.oreg-53-01-bilingual-proceedings",
    "recording_reg": "authority.oreg-158-03-recordings-and-transcripts",
    "juries": "authority.juries-act",
    "small_claims_rules": "authority.oreg-258-98-small-claims-court-rules",
    "small_claims_limit": "authority.oreg-626-00-small-claims-court-jurisdiction",
    "construction": "authority.construction-act",
    "small_estates": "authority.oreg-110-21-small-estates",
    "partition": "authority.partition-act",
    "trustee": "authority.trustee-act",
    "variation": "authority.variation-of-trusts-act",
    "mortgages": "authority.mortgages-act",
    "mortgage_forms_reg": "authority.oreg-814-21-mortgages-forms",
    "judicial_review": "authority.judicial-review-procedure-act",
    "crown": "authority.crown-liability-and-proceedings-act-2019",
    "arbitration": "authority.arbitration-act-1991",
    "international_arbitration": (
        "authority.international-commercial-arbitration-act-2017"
    ),
    "interprovincial": "authority.interprovincial-summonses-act",
    "interprovincial_forms_reg": (
        "authority.oreg-813-21-interprovincial-summonses-forms"
    ),
    "reciprocal": "authority.reciprocal-enforcement-of-judgments-act",
    "reciprocal_jurisdictions": "authority.oreg-322-92-reciprocal-judgments",
    "execution": "authority.execution-act",
    "execution_exemptions": "authority.oreg-657-05-exemptions",
    "absconding": "authority.absconding-debtors-act",
    "creditors_relief": "authority.creditors-relief-act-2010",
    "crown_garnishment": "authority.oreg-210-19-crown-garnishment",
    "assignments": "authority.assignments-and-preferences-act",
    "bia": "authority.bankruptcy-and-insolvency-act",
    "bia_rules": "authority.bankruptcy-and-insolvency-general-rules",
    "ccaa": "authority.companies-creditors-arrangement-act",
    "ccaa_reg": "authority.companies-creditors-arrangement-regulations",
    "wura": "authority.winding-up-and-restructuring-act",
    "toronto_bankruptcy": "authority.toronto-bankruptcy-practice-direction",
}
_FORM_AUTHORITIES = {
    "civil_form": "authority.ontario-rules-civil-form-content",
    "estate_form": "authority.ontario-rules-civil-estate-form-content",
    "fee_form": "authority.ontario-fee-waiver-form-content",
    "bilingual_form": "authority.ontario-bilingual-proceeding-form-content",
    "evidence_form": "authority.ontario-evidence-certificate-form-content",
    "jury_form": "authority.ontario-juries-form-content",
    "small_claims_form": "authority.ontario-small-claims-form-content",
    "construction_form": "authority.ontario-construction-form-content",
    "interprovincial_form": (
        "authority.ontario-interprovincial-summons-form-content"
    ),
    "mortgage_form": "authority.ontario-mortgages-form-content",
    "commercial_form": "authority.ontario-commercial-bankruptcy-form-content",
    "osb_form": "authority.osb-insolvency-form-content",
}
_LANES = frozenset(get_args(CivilQuestionLane))
_SPEC = QuestionBankSpec(
    label="civil",
    lanes=_LANES,
    authority_aliases=_AUTHORITY_ALIASES,
    form_authorities=_FORM_AUTHORITIES,
    minimum_sources=2,
    partitioned=True,
)


@dataclass(frozen=True, slots=True)
class CivilQuestion:
    scenario_id: str
    lane: CivilQuestionLane
    query_form: CivilQueryForm
    partition: CivilQuestionPartition
    question: str
    source_refs: tuple[str, ...]
    authority_ids: tuple[str, ...]
    required_provision_ids: tuple[str, ...]
    citation_pinpoints: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class CivilQuestionCorpus:
    version: str
    reviewed_on: date
    questions: tuple[CivilQuestion, ...]


def load_civil_question_corpus(
    compiled: CompiledRelease,
    path: Path = CIVIL_QUESTION_BANK,
) -> CivilQuestionCorpus:
    """Load readable source references and resolve every oracle exactly once."""

    bank = load_resolved_question_bank(compiled, path, _SPEC)
    questions = tuple(
        CivilQuestion(
            scenario_id=item.scenario_id,
            lane=cast(CivilQuestionLane, item.lane),
            query_form=cast(CivilQueryForm, item.query_form),
            partition=cast(CivilQuestionPartition, item.partition),
            question=item.question,
            source_refs=item.source_refs,
            authority_ids=item.authority_ids,
            required_provision_ids=item.required_provision_ids,
            citation_pinpoints=tuple(
                (provision.provision_id, locator)
                for source_ref, provision in zip(
                    item.source_refs,
                    item.provisions,
                    strict=True,
                )
                for alias, separator, locator in (source_ref.partition("::"),)
                if separator
                and alias in _FORM_AUTHORITIES
                and normalize_pinpoint(locator)
                != normalize_pinpoint(provision.pinpoint)
            ),
        )
        for item in bank.questions
    )
    return CivilQuestionCorpus(bank.version, bank.reviewed_on, questions)
