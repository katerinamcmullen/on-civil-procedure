from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import pytest

from agent_checks.federal_question_corpus import load_federal_question_corpus
from ontario_civil_procedure import (
    Registry,
    build_profile,
    compile_profile,
    confirm_rule,
    search_palace,
)
from ontario_civil_procedure.model import AuthorityKind
from ontario_civil_procedure.registry import RegistryQueryError

PROFILE = (
    Path(__file__).parents[1]
    / "data"
    / "profiles"
    / "canada-federal-court-immigration-procedure-v1.yaml"
)


@pytest.fixture(scope="module")
def immigration_registry(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[Registry]:
    output = tmp_path_factory.mktemp("federal-immigration-release") / "registry"
    artifacts = build_profile(PROFILE, output)
    with Registry.open(artifacts.directory) as registry:
        yield registry


def test_immigration_profile_compiles_governing_law_practice_and_forms() -> None:
    release = compile_profile(PROFILE)
    authorities = {item.authority_id: item for item in release.authorities}
    forms = {item.form_number: item for item in release.forms}

    assert release.manifest.release_id == (
        "release.canada-federal-court-immigration-procedure-v1"
    )
    assert {
        authority_id: len(authorities[authority_id].provisions)
        for authority_id in (
            "authority.federal-courts-citizenship-immigration-refugee-protection-rules",
            "authority.immigration-and-refugee-protection-act-federal-court-procedure",
            "authority.irpr-removal-stay",
            "authority.citizenship-act-federal-court-procedure",
            "authority.federal-court-immigration-practice-guidelines",
            "authority.federal-court-immigration-backlog-order",
            "authority.federal-court-irpa-constitutional-challenge-order",
        )
    } == {
        "authority.federal-courts-citizenship-immigration-refugee-protection-rules": 121,
        "authority.immigration-and-refugee-protection-act-federal-court-procedure": 172,
        "authority.irpr-removal-stay": 14,
        "authority.citizenship-act-federal-court-procedure": 50,
        "authority.federal-court-immigration-practice-guidelines": 152,
        "authority.federal-court-immigration-backlog-order": 6,
        "authority.federal-court-irpa-constitutional-challenge-order": 17,
    }
    assert {
        "authority.federal-court-immigration-application-guide",
        "authority.federal-court-citizenship-application-guide",
        "authority.federal-court-immigration-procedural-chart",
        "authority.federal-court-citizenship-procedural-chart",
        "authority.federal-court-immigration-filing-checklist",
        "authority.federal-court-citizenship-filing-checklist",
        "authority.federal-court-ir-1-online-guidance",
        "authority.federal-court-immigration-representation-guidance",
        "authority.federal-court-complex-proceedings-guidelines",
        "authority.federal-court-indigenous-law-guidelines",
        "authority.federal-court-pmnoc-timetable-checklist",
        "authority.patented-medicines-notice-of-compliance-regulations",
    } <= authorities.keys()
    assert all(
        authority.authority_kind is not AuthorityKind.JUDICIAL_DECISION
        for authority in authorities.values()
    )
    assert len(forms) == 97
    assert set(forms).issuperset({"IR-1", "IR-2", "IR-3", "IR-4", "IR-5"})
    assert forms["IR-1"].issue_ids == (
        "issue.canada-federal-court-immigration-procedure",
    )
    assert forms["IR-1"].content_refs[0].provision_id == (
        "provision.federal-courts-citizenship-immigration-refugee-protection-"
        "rules.schedule.form-ir-1"
    )

    legislation = (
        authorities[
            "authority.federal-courts-citizenship-immigration-refugee-protection-rules"
        ],
        authorities[
            "authority.immigration-and-refugee-protection-act-federal-court-procedure"
        ],
        authorities["authority.irpr-removal-stay"],
        authorities["authority.citizenship-act-federal-court-procedure"],
    )
    assert all(
        authority.currency_date is not None
        and authority.currency_date.isoformat() == "2026-06-21"
        for authority in legislation
    )

    backlog = authorities["authority.federal-court-immigration-backlog-order"]
    backlog_by_pinpoint = {item.pinpoint: item for item in backlog.provisions}
    assert "extension of time of 90 days" in (backlog_by_pinpoint["2"].text or "")
    assert "hereby rescinded" in (backlog_by_pinpoint["1"].text or "")

    c12 = authorities["authority.federal-court-irpa-constitutional-challenge-order"]
    c12_by_pinpoint = {item.pinpoint: item for item in c12.provisions}
    summary = next(
        item
        for item in c12.provisions
        if item.pinpoint.endswith("Special management of C-12 applications")
    )
    assert {
        item.parent_provision_id
        for item in c12.provisions
        if item.pinpoint.startswith(f"{summary.pinpoint} — item ")
    } == {summary.provision_id}
    assert str(c12_by_pinpoint["2"].official_locator).endswith("#page=4")


@pytest.mark.parametrize(
    ("question", "authority_id"),
    (
        (
            "What is the current deadline to file an applicant's record in a "
            "Federal Court immigration leave application?",
            "authority.federal-court-immigration-backlog-order",
        ),
        (
            "Can my immigration consultant represent me in Federal Court?",
            "authority.federal-court-immigration-representation-guidance",
        ),
        (
            "What happens to timelines in a C-12 constitutional challenge, and "
            "how can I request anonymity?",
            "authority.federal-court-irpa-constitutional-challenge-order",
        ),
        (
            "Does seeking leave to review a Refugee Appeal Division rejection "
            "automatically stay removal?",
            "authority.irpr-removal-stay",
        ),
    ),
)
def test_immigration_questions_recover_current_reviewed_sources(
    immigration_registry: Registry,
    question: str,
    authority_id: str,
) -> None:
    result = search_palace(immigration_registry, question, limit=5)
    provided_authorities = {
        *(hit.provision.authority_id for hit in result.source_hits),
        *(
            source.authority.authority_id
            for source in result.grounded_sources
            if source.provisions
        ),
    }

    assert authority_id in provided_authorities


def test_ir_1_query_returns_the_prescribed_form(
    immigration_registry: Registry,
) -> None:
    result = search_palace(
        immigration_registry,
        "Where can I get Federal Court Form IR-1?",
        limit=3,
    )

    forms = tuple(form for hit in result.hits for form in hit.forms)
    ir_1 = next(form for form in forms if form.form_number == "IR-1")
    assert ir_1.title == "Application for Leave and for Judicial Review"
    assert str(ir_1.official_download_url).endswith("/formIR-1_e.rtf")


def test_exact_rule_confirmation_disambiguates_composed_federal_rules(
    immigration_registry: Registry,
) -> None:
    general = confirm_rule(
        immigration_registry,
        "Federal Courts Rules rule 8",
    )
    immigration = confirm_rule(
        immigration_registry,
        "immigration rule 8",
    )
    unique = confirm_rule(immigration_registry, "rule 204")

    assert general.provision is not None
    assert general.provision.provision_id == "provision.federal-courts-rules.rule-8"
    assert immigration.provision is not None
    assert immigration.provision.provision_id == (
        "provision.federal-courts-citizenship-immigration-refugee-protection-"
        "rules.rule-8"
    )
    assert unique.provision is not None
    assert unique.provision.provision_id == ("provision.federal-courts-rules.rule-204")
    with pytest.raises(RegistryQueryError, match="ambiguous"):
        confirm_rule(immigration_registry, "rule 8")


def test_federal_questions_open_their_reviewed_records(
    immigration_registry: Registry,
) -> None:
    corpus = load_federal_question_corpus(compile_profile(PROFILE))

    assert len(corpus.questions) == 150
    assert Counter(item.partition for item in corpus.questions) == {
        "development": 118,
        "holdout": 32,
    }
    assert Counter(item.lane for item in corpus.questions) == {
        "jurisdiction_and_remedies": 8,
        "actions_and_pleadings": 9,
        "evidence_discovery_and_trial": 8,
        "filing_service_and_time": 8,
        "applications_motions_and_management": 9,
        "confidentiality_language_and_access": 8,
        "judgments_costs_and_enforcement": 10,
        "appeals_and_fca": 21,
        "specialized_proceedings_and_court_policy": 20,
        "immigration_commencement_and_records": 14,
        "immigration_post_leave_and_appeals": 12,
        "immigration_urgent_and_settlement": 12,
        "immigration_current_orders_and_operations": 11,
    }
    for question in corpus.questions:
        opened = {
            immigration_registry.provision(provision_id).provision_id
            for provision_id in question.required_provision_ids
        }
        assert opened == set(question.required_provision_ids)
