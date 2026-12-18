"""Load the local source-bound premise-aware corpus."""

from __future__ import annotations

from functools import cache
from pathlib import Path

from ontario_civil_procedure import compile_profile, compile_release
from ontario_civil_procedure.model import CompiledRelease

from .civil_question_corpus import CivilQuestion, load_civil_question_corpus
from .criminal_question_corpus import CriminalQuestion, load_criminal_question_corpus
from .family_question_corpus import FamilyQuestion, load_family_question_corpus
from .federal_question_corpus import FederalQuestion, load_federal_question_corpus
from .premise_question_corpus import PremiseQuestionCorpus, load_premise_question_corpus

ROOT = Path(__file__).parents[1]
PRIVATE_CORPUS = ROOT / ".private/premise-aware"
PREMISE_PILOT_QUESTIONS = PRIVATE_CORPUS / "questions.yaml"
PREMISE_PILOT_ORACLES = PRIVATE_CORPUS / "oracles.yaml"


def load_premise_pilot(
    question_path: Path = PREMISE_PILOT_QUESTIONS,
    oracle_path: Path = PREMISE_PILOT_ORACLES,
) -> PremiseQuestionCorpus:
    """Compile the reviewed releases and resolve the local premise corpus."""

    releases, controls = _pilot_inputs()
    return load_premise_question_corpus(
        question_path,
        oracle_path,
        releases=releases,
        controls=controls,
    )


@cache
def _pilot_inputs() -> tuple[
    dict[str, CompiledRelease],
    dict[
        str,
        tuple[CivilQuestion | FamilyQuestion | CriminalQuestion | FederalQuestion, ...],
    ],
]:
    civil = compile_profile(ROOT / "data/profiles/ontario-civil-procedure-v1.yaml")
    family = compile_release(ROOT / "data/ontario/ontario-family-procedure-v1")
    criminal = compile_profile(
        ROOT / "data/profiles/ontario-criminal-procedure-v1.yaml"
    )
    federal = compile_profile(
        ROOT / "data/profiles/canada-federal-court-immigration-procedure-v1.yaml"
    )
    federal_controls = load_federal_question_corpus(federal).questions
    return (
        {
            "ontario_civil": civil,
            "ontario_family": family,
            "ontario_criminal": criminal,
            "federal_courts": federal,
            "federal_immigration": federal,
        },
        {
            "ontario_civil": load_civil_question_corpus(civil).questions,
            "ontario_family": load_family_question_corpus(family).questions,
            "ontario_criminal": load_criminal_question_corpus(criminal).questions,
            "federal_courts": federal_controls,
            "federal_immigration": federal_controls,
        },
    )
