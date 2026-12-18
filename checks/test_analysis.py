from datetime import date
from pathlib import Path

from ontario_civil_procedure import (
    Registry,
    build_release,
    explore_issue,
)
from ontario_civil_procedure.experimental import (
    AnalysisRequest,
    GroundedPacket,
    analyze_ontario_civil_procedure,
)

FIXTURE = Path(__file__).parents[1] / "examples" / "non_legal_release"


def test_selected_analysis_does_not_inherit_discovery_bounds_or_truncation(
    ontario_registry: Path,
) -> None:
    exact_issue_id = "issue.common-misconceptions-and-out-of-scope-routing"
    over_search_token_limit = " ".join(f"token{number}" for number in range(65))

    with Registry.open(ontario_registry) as registry:
        long_query_packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=exact_issue_id,
                query=over_search_token_limit,
                max_adjacent_rooms=10,
            ),
        )
        analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id=exact_issue_id,
                query="rule",
                max_adjacent_rooms=10,
            ),
        )

    assert long_query_packet.issue_matches[0].issue.issue_id == exact_issue_id
    assert long_query_packet.normalized_task == over_search_token_limit


def _proposition_provision_ids(
    packet: GroundedPacket,
) -> dict[str, tuple[str | None, ...]]:
    propositions = (
        packet.propositions.governing
        + packet.propositions.supporting
        + packet.propositions.limiting
        + packet.propositions.contrary
        + packet.propositions.exception
        + packet.propositions.context
    )
    return {
        proposition.proposition_id: tuple(
            authority.provision_id for authority in proposition.authority_refs
        )
        for proposition in propositions
    }


def test_analysis_returns_the_grounded_defence_and_default_path(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.statement-of-defence-after-service",
        query=(
            "I was served with a statement of claim in Ontario on June 11, "
            "2026. Am I automatically in default, which form applies, and "
            "when does the twenty-day defence period end?"
        ),
        claims_to_check=(
            "i am automatically in default as soon as my defence deadline passes",
        ),
        facts={
            "effective-service-date": "2026-06-11",
            "service-location": "ontario",
            "notice-of-intent-delivered": False,
            "prescribed-time-modified": False,
        },
        audience="public",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert packet.issue_matches[0].issue.issue_id == (
        "issue.statement-of-defence-after-service"
    )
    assert packet.claim_assessments[0].determination.value == "contradicted"
    assert packet.claim_assessments[0].basis[0].record_id == (
        "premise.defence-deadline-automatically-causes-default"
    )
    assert {form.form_number for form in packet.forms} == {"4A", "4C", "18A", "18B"}
    assert packet.deadline_results[0].final_date == date(2026, 7, 2)
    assert packet.deadline_results[0].calendar is not None
    assert "provision.rules-1.03" in {
        provision.provision_id for provision in packet.provisions
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.governing
    } >= {
        "proposition.defence-due-after-ontario-service",
        "proposition.defence-period-does-not-automatically-note-default",
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.limiting
    } == {"proposition.defence-may-be-delivered-before-noting-default"}
    assert packet.coverage_limits
    assert packet.legal_information_notice


def test_analysis_returns_no_deadline_when_branch_facts_are_missing(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.statement-of-defence-after-service",
        query="When is my defence due after I was served in Ontario?",
        facts={"effective-service-date": "2026-06-11"},
        audience="public",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    result = packet.deadline_results[0]
    assert result.status.value == "not_determined"
    assert result.final_date is None
    assert result.unresolved_inputs == (
        "service-location",
        "notice-of-intent-delivered",
        "prescribed-time-modified",
    )


def test_selected_room_does_not_import_a_premise_from_another_issue(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id="issue.evidence-by-witnesses-and-affidavit",
                query="Confirm the procedures in Rules 53.01 and 53.02.",
                claims_to_check=(
                    "i am automatically in default as soon as my defence "
                    "deadline passes",
                ),
            ),
        )

    assert packet.claim_assessments[0].determination.value == "not_determined"
    assert not packet.claim_assessments[0].candidate_premise_ids
    assert not packet.premises
    assert {
        proposition.proposition_id for proposition in packet.propositions.governing
    } == {
        "proposition.trial-witnesses-ordinarily-examined-orally-in-court",
        "proposition.trial-judge-controls-witness-examination",
        "proposition.calling-party-provides-qualifying-witness-interpreter",
        "proposition.affidavit-evidence-order-is-subject-to-cross-examination-request",
    }


def test_boolean_premise_conditions_do_not_accept_numeric_facts(
    tmp_path: Path,
) -> None:
    artifacts = build_release(FIXTURE, tmp_path / "release")
    with Registry.open(artifacts.directory) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id="issue.submit-score",
                query="Can I use email after a waiver?",
                claims_to_check=("i can use email if staff waived the score card",),
                facts={"staff-waiver": 1},
            ),
        )

    assert packet.claim_assessments[0].determination.value == "not_determined"
    assert packet.claim_assessments[0].resolved_conditions[0].resolved_value == 1


def test_analysis_reports_truncated_claim_candidate_search(
    tmp_path: Path,
) -> None:
    artifacts = build_release(FIXTURE, tmp_path / "release")
    with Registry.open(artifacts.directory) as registry:
        packet = analyze_ontario_civil_procedure(
            registry,
            AnalysisRequest(
                issue_id="issue.submit-score",
                query="Check the email claim.",
                claims_to_check=("email",),
                max_results=1,
                max_adjacent_rooms=10,
            ),
        )

    assert packet.claim_assessments[0].candidate_premise_ids
    assert packet.claim_search_truncated
    assert packet.truncated


def test_analysis_returns_rule_53_witness_and_affidavit_evidence(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.evidence-by-witnesses-and-affidavit",
        query="Confirm the procedures in Rules 53.01 and 53.02.",
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert packet.issue_matches[0].issue.issue_id == (
        "issue.evidence-by-witnesses-and-affidavit"
    )
    assert {
        proposition.proposition_id for proposition in packet.propositions.governing
    } == {
        "proposition.trial-witnesses-ordinarily-examined-orally-in-court",
        "proposition.trial-judge-controls-witness-examination",
        "proposition.calling-party-provides-qualifying-witness-interpreter",
        "proposition.affidavit-evidence-order-is-subject-to-cross-examination-request",
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.limiting
    } == {"proposition.trial-judge-may-revisit-pretrial-affidavit-evidence-order"}
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-53.01",
        "provision.rules-53.02",
    }
    assert not packet.forms
    assert not packet.deadline_results


def test_analysis_returns_rule_53_expert_report_and_testimony_requirements(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.expert-reports-and-testimony",
        query="Confirm the expert-report and testimony requirements in Rule 53.03.",
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert _proposition_provision_ids(packet) == {
        "proposition.expert-reports-have-ninety-and-sixty-day-pretrial-service-periods": (
            "provision.rules-53.03",
        ),
        "proposition.expert-report-content-includes-current-authenticity-material": (
            "provision.rules-53.03",
        ),
        "proposition.expert-authenticity-certification-has-stated-carve-outs": (
            "provision.rules-53.03",
        ),
        "proposition.parties-schedule-expert-report-service-after-set-down": (
            "provision.rules-53.03",
        ),
        "proposition.expert-testimony-is-limited-to-served-report-issues-without-leave": (
            "provision.rules-53.03",
        ),
        "proposition.expert-report-time-may-be-altered-through-stated-routes": (
            "provision.rules-53.03",
        ),
    }
    content = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.expert-report-content-includes-current-authenticity-material"
    )
    assert "signed authenticity certification" in content
    assert "details of doubts" in content
    testimony_limit = packet.propositions.limiting[0].statement
    assert "at least 45 days before trial" in testimony_limit
    assert "at least 15 days before trial" in testimony_limit
    time_adjustment = next(
        proposition.statement
        for proposition in packet.propositions.exception
        if proposition.proposition_id
        == "proposition.expert-report-time-may-be-altered-through-stated-routes"
    )
    assert "written consent" in time_adjustment
    assert "may not extend time in a way that affects the scheduled trial date" in (
        time_adjustment
    )
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-4.1.01",
        "provision.rules-53.03",
    }
    assert {
        (form.form_number, form.effective_on)
        for form in packet.forms
        if form.form_id.startswith("form.acknowledgment-of-expert-duty-53-")
    } == {
        ("53", date(2024, 12, 1)),
        ("53", date(2026, 9, 1)),
    }
    assert not packet.deadline_results


def test_analysis_returns_rule_53_conjunctive_evidence_leave_test(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.evidence-requiring-trial-leave",
        query="Confirm the leave test and listed failures in Rule 53.08.",
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert _proposition_provision_ids(packet) == {
        "proposition.listed-evidence-failures-share-conjunctive-leave-test": (
            "provision.rules-53.08",
        ),
        "proposition.rule-53.08-leave-test-is-limited-to-six-failures": (
            "provision.rules-53.08",
        ),
    }
    test = packet.propositions.governing[0].statement
    assert "reasonable explanation" in test
    assert "compensation by costs or an adjournment" in test
    assert "undue trial delay" in test
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-53.08"
    }
    assert not packet.forms
    assert not packet.deadline_results


def test_analysis_returns_rule_53_trial_witness_attendance_routes(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.trial-witness-attendance",
        query="Confirm the witness-attendance routes in Rules 53.04 to 53.06.",
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    expected_grounding = {
        "proposition.ontario-trial-witness-may-be-summoned-to-attend-and-produce": (
            "provision.rules-53.04",
        ),
        "proposition.registrar-may-issue-blank-witness-summons": (
            "provision.rules-53.04",
        ),
        "proposition.original-record-summons-needs-leave-when-certified-copy-will-prove-it": (
            "provision.rules-53.04",
        ),
        "proposition.witness-summons-requires-personal-service-and-attendance-money": (
            "provision.rules-53.04",
        ),
        "proposition.witness-summons-continues-until-attendance-is-no-longer-required": (
            "provision.rules-53.04",
        ),
        "proposition.summoned-material-witness-nonattendance-permits-warrant-and-orders": (
            "provision.rules-53.04",
        ),
        "proposition.outside-ontario-witness-uses-interprovincial-subpoena-form": (
            "provision.rules-53.05",
        ),
        "proposition.court-may-order-material-witness-in-custody-produced": (
            "provision.rules-53.06",
        ),
    }
    assert _proposition_provision_ids(packet) == expected_grounding
    personal_service = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.witness-summons-requires-personal-service-and-attendance-money"
    )
    assert "not by an alternative to personal service" in personal_service
    assert "at the same time" in personal_service
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-53.04",
        "provision.rules-53.05",
        "provision.rules-53.06",
    }
    assert not packet.forms
    assert not packet.deadline_results


def test_analysis_returns_rule_53_adverse_party_witness_route(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.calling-adverse-party-at-trial",
        query="Confirm the adverse-party witness route in Rule 53.07.",
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert _proposition_provision_ids(packet) == {
        "proposition.rule-53.07-covers-three-adverse-person-categories": (
            "provision.rules-53.07",
        ),
        "proposition.adverse-person-attendance-may-use-summons-or-ten-day-notice": (
            "provision.rules-53.07",
        ),
        "proposition.adverse-person-already-attending-needs-no-summons-or-money": (
            "provision.rules-53.07",
        ),
        "proposition.adverse-person-calling-has-two-bars-and-stated-examination-rights": (
            "provision.rules-53.07",
        ),
        "proposition.adverse-person-refusal-permits-judgment-adjournment-or-just-order": (
            "provision.rules-53.07",
        ),
    }
    attendance = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.adverse-person-attendance-may-use-summons-or-ten-day-notice"
    )
    assert "at least 10 days before trial" in attendance
    assert "at the same time" in attendance
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-53.07"
    }
    assert not packet.forms
    assert not packet.deadline_results


def test_analysis_returns_rule_53_damages_and_interest_rates_without_calculating(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.future-damages-and-prejudgment-interest",
        query="Confirm the rates and formula in Rules 53.09 and 53.10.",
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert _proposition_provision_ids(packet) == {
        "proposition.future-pecuniary-damages-use-two-period-discount-rates": (
            "provision.rules-53.09",
        ),
        "proposition.future-damages-gross-up-uses-fixed-income-assumption-and-formula": (
            "provision.rules-53.09",
        ),
        "proposition.pre-2014-trials-use-prior-rule-53.09": ("provision.rules-53.09",),
        "proposition.government-posted-rule-53.09-rates-may-be-used": (
            "provision.rules-53.09",
        ),
        "proposition.personal-injury-nonpecuniary-prejudgment-interest-is-five-percent": (
            "provision.rules-53.10",
        ),
    }
    discount_rate = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.future-pecuniary-damages-use-two-period-discount-rates"
    )
    assert "Series V80691347" in discount_rate
    assert "less one-half per cent" in discount_rate
    assert "2.5 per cent per year" in discount_rate
    gross_up = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.future-damages-gross-up-uses-fixed-income-assumption-and-formula"
    )
    assert "g = (1 + i) / (1 + d) - 1" in gross_up
    assert "Series V80691331" in gross_up
    interest = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.personal-injury-nonpecuniary-prejudgment-interest-is-five-percent"
    )
    assert "5 per cent per year" in interest
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-53.09",
        "provision.rules-53.10",
    }
    assert not packet.forms
    assert not packet.deadline_results


def test_analysis_returns_rule_54_reference_direction_requirements(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.directing-a-reference",
        query="Confirm when and how a reference may be directed under Rules 54.01 to 54.04.",
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert _proposition_provision_ids(packet) == {
        "proposition.rules-54-and-55-govern-specified-directed-references": (
            "provision.rules-54.01",
        ),
        "proposition.judge-may-direct-whole-proceeding-or-issue-reference-on-three-grounds": (
            "provision.rules-54.02",
        ),
        "proposition.judge-may-direct-reference-for-five-listed-issue-types": (
            "provision.rules-54.02",
        ),
        "proposition.reference-may-be-directed-to-listed-referees": (
            "provision.rules-54.03",
        ),
        "proposition.judge-has-three-options-for-agreed-referee-remuneration": (
            "provision.rules-54.03",
        ),
        "proposition.reference-order-must-identify-reference-and-referee": (
            "provision.rules-54.04",
        ),
        "proposition.associate-judge-or-registrar-reference-does-not-report-back": (
            "provision.rules-54.04",
        ),
        "proposition.referee-powers-remain-subject-to-reference-order": (
            "provision.rules-54.04",
        ),
    }
    grounds = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.judge-may-direct-whole-proceeding-or-issue-reference-on-three-grounds"
    )
    assert "right to have an issue tried by a jury" in grounds
    assert "all affected parties consent" in grounds
    assert "taking of accounts" in grounds
    report_back = next(
        proposition.statement
        for proposition in packet.propositions.limiting
        if proposition.proposition_id
        == "proposition.associate-judge-or-registrar-reference-does-not-report-back"
    )
    assert "shall not require a report back" in report_back
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-54.01",
        "provision.rules-54.02",
        "provision.rules-54.03",
        "provision.rules-54.04",
    }
    assert not packet.forms
    assert not packet.deadline_results


def test_rule_54_palace_routes_from_direction_through_reporting_to_confirmation(
    ontario_registry: Path,
) -> None:
    with Registry.open(ontario_registry) as registry:
        direction = explore_issue(registry, "issue.directing-a-reference")
        reporting = explore_issue(
            registry,
            "issue.motions-and-reports-on-a-reference",
        )
        confirmation = explore_issue(
            registry,
            "issue.confirming-and-continuing-a-reference",
        )

    assert {room.issue_id for room in direction.adjacent_issues} >= {
        "issue.motions-and-reports-on-a-reference",
    }
    assert {room.issue_id for room in reporting.adjacent_issues} >= {
        "issue.directing-a-reference",
        "issue.confirming-and-continuing-a-reference",
        "issue.computation-and-extension-of-time",
    }
    assert {room.issue_id for room in confirmation.adjacent_issues} >= {
        "issue.motions-and-reports-on-a-reference",
        "issue.computation-and-extension-of-time",
    }


def test_analysis_returns_rule_54_reference_motion_and_report_requirements(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.motions-and-reports-on-a-reference",
        query="Confirm the motion and report rules in Rules 54.05 to 54.07.",
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert _proposition_provision_ids(packet) == {
        "proposition.referee-ordinarily-disposes-of-reference-motions": (
            "provision.rules-54.05",
        ),
        "proposition.reference-motion-before-referee-is-exempt-from-rule-37.03": (
            "provision.rules-54.05",
        ),
        "proposition.affected-person-has-seven-day-route-to-challenge-referee-motion-order": (
            "provision.rules-54.05",
        ),
        "proposition.referee-report-must-state-findings-and-conclusions": (
            "provision.rules-54.06",
        ),
        "proposition.reference-report-has-no-effect-until-confirmed-and-is-then-entered": (
            "provision.rules-54.07",
        ),
    }
    challenge = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.affected-person-has-seven-day-route-to-challenge-referee-motion-order"
    )
    assert "within seven days after the order" in challenge
    assert "at least three days after service" in challenge
    effect = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.reference-report-has-no-effect-until-confirmed-and-is-then-entered"
    )
    assert "has no effect until confirmed" in effect
    assert "entered immediately" in effect
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-54.05",
        "provision.rules-54.06",
        "provision.rules-54.07",
    }
    assert not packet.forms
    assert not packet.deadline_results


def test_analysis_returns_rule_54_reference_confirmation_and_continuation_routes(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.confirming-and-continuing-a-reference",
        query="Confirm the report-confirmation and continuation routes in Rules 54.08 to 54.10.",
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert _proposition_provision_ids(packet) == {
        "proposition.report-back-reference-requires-noticed-confirmation-motion": (
            "provision.rules-54.08",
        ),
        "proposition.unavailable-directing-judge-may-be-replaced-for-confirmation-motion": (
            "provision.rules-54.08",
        ),
        "proposition.confirmation-judge-has-stated-reasons-and-disposition-powers": (
            "provision.rules-54.08",
            "provision.rules-54.09",
        ),
        "proposition.no-report-back-reference-has-two-confirmation-routes": (
            "provision.rules-54.09",
        ),
        "proposition.opposition-to-confirmation-has-stated-judge-notice-and-timing-requirements": (
            "provision.rules-54.09",
        ),
        "proposition.party-may-seek-immediate-confirmation-before-fifteen-days-expire": (
            "provision.rules-54.09",
        ),
        "proposition.unavailable-referee-has-consent-or-judge-directions-route": (
            "provision.rules-54.10",
        ),
    }
    passage = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.no-report-back-reference-has-two-confirmation-routes"
    )
    assert "fifteen days" in passage
    assert "proof of service on every appearing party" in passage
    opposition = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.opposition-to-confirmation-has-stated-judge-notice-and-timing-requirements"
    )
    assert "judge other than the judge who conducted the reference" in opposition
    assert "at least three days after service" in opposition
    continuation = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.unavailable-referee-has-consent-or-judge-directions-route"
    )
    assert "appoint a new referee by consent" in continuation
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-54.08",
        "provision.rules-54.09",
        "provision.rules-54.10",
    }
    assert not packet.forms
    assert not packet.deadline_results


def test_analysis_returns_rule_52_trial_attendance_and_adjournment(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.trial-attendance-and-adjournment",
        query="Confirm the procedures in Rules 52.01 and 52.02.",
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert {
        proposition.proposition_id for proposition in packet.propositions.governing
    } == {
        "proposition.all-party-trial-nonattendance-may-remove-action-from-trial-list",
        "proposition.party-trial-nonattendance-permits-stated-orders",
        "proposition.trial-may-be-adjourned-on-just-terms",
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.limiting
    } == {"proposition.judgment-against-absent-trial-party-may-be-revisited"}
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-52.01",
        "provision.rules-52.02",
    }
    assert not packet.forms
    assert not packet.deadline_results


def test_analysis_returns_rule_52_trial_exhibit_lifecycle(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.trial-exhibits",
        query="Confirm the exhibit procedures in Rule 52.04.",
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert {
        proposition.proposition_id for proposition in packet.propositions.governing
    } == {
        "proposition.trial-exhibits-are-consecutively-marked-and-listed",
        "proposition.trial-exhibits-remain-with-registrar-through-appeal",
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.exception
    } == {"proposition.early-return-of-trial-exhibit-requires-requisition-and-consent"}
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-52.04"
    }
    assert not packet.forms
    assert not packet.deadline_results


def test_analysis_returns_rule_52_trial_witness_exclusion(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.trial-witness-exclusion",
        query="Confirm the witness-exclusion procedures in Rule 52.06.",
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert {
        proposition.proposition_id for proposition in packet.propositions.governing
    } == {
        "proposition.trial-judge-may-exclude-witness-until-called",
        "proposition.excluded-witness-must-not-receive-absent-evidence",
        "proposition.trial-judge-may-exclude-person-interfering-with-trial",
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.limiting
    } == {"proposition.party-and-essential-instructing-witness-are-not-excluded"}
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-52.06"
    }
    assert not packet.forms
    assert not packet.deadline_results


def test_analysis_returns_the_deemed_undertaking_rule_and_its_limits(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.deemed-undertaking-discovery-use",
        query=(
            "Can evidence or information obtained through discovery be used "
            "for a different Ontario court proceeding?"
        ),
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert packet.issue_matches[0].issue.issue_id == (
        "issue.deemed-undertaking-discovery-use"
    )
    assert {
        proposition.proposition_id for proposition in packet.propositions.governing
    } == {"proposition.deemed-undertaking-restricts-discovery-use"}
    assert {
        proposition.proposition_id for proposition in packet.propositions.limiting
    } == {"proposition.deemed-undertaking-has-bounded-application"}
    assert {
        proposition.proposition_id for proposition in packet.propositions.exception
    } == {
        "proposition.deemed-undertaking-enumerated-exceptions",
        "proposition.court-may-lift-deemed-undertaking",
    }
    assert _proposition_provision_ids(packet) == {
        "proposition.deemed-undertaking-restricts-discovery-use": (
            "provision.rules-30.1.01-3",
        ),
        "proposition.deemed-undertaking-has-bounded-application": (
            "provision.rules-30.1.01-1-and-2",
        ),
        "proposition.deemed-undertaking-enumerated-exceptions": (
            "provision.rules-30.1.01-4-to-7",
        ),
        "proposition.court-may-lift-deemed-undertaking": ("provision.rules-30.1.01-8",),
    }
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-30.1.01-1-and-2",
        "provision.rules-30.1.01-3",
        "provision.rules-30.1.01-4-to-7",
        "provision.rules-30.1.01-8",
    }
    assert not packet.forms
    assert not packet.deadline_results
    assert packet.coverage_limits


def test_analysis_returns_affidavit_content_and_continuing_disclosure(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.affidavit-of-documents-and-continuing-disclosure",
        query=(
            "Under Rules 30.03, 30.07 and 48.04(2), summarize affidavit "
            "content, service and filing, later corrections, and continuing "
            "disclosure after setting down."
        ),
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert packet.issue_matches[0].issue.issue_id == (
        "issue.affidavit-of-documents-and-continuing-disclosure"
    )
    expected_grounding = {
        "proposition.affidavit-of-documents-discloses-relevant-documents": (
            "provision.rules-30.03-1-to-3",
        ),
        "proposition.represented-party-affidavit-needs-lawyer-certificate": (
            "provision.rules-30.03-4",
        ),
        "proposition.affidavit-of-documents-is-served-not-ordinarily-filed": (
            "provision.rules-30.03-5",
        ),
        "proposition.supplementary-affidavit-required-after-document-or-error-discovered": (
            "provision.rules-30.07",
        ),
        "proposition.rule-30.07-duty-survives-setting-down": (
            "provision.rules-48.04-2",
        ),
    }
    assert _proposition_provision_ids(packet) == expected_grounding
    assert {provision.provision_id for provision in packet.provisions} == {
        provision_id
        for authority_refs in expected_grounding.values()
        for provision_id in authority_refs
    }
    affidavit_scope = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.affidavit-of-documents-discloses-relevant-documents"
    )
    assert "grounds for each claim" in affidavit_scope
    assert "when and how possession, control, or power was lost" in affidavit_scope
    assert "present location" in affidavit_scope
    assert {form.form_number for form in packet.forms} == {"30A", "30B"}
    assert not packet.deadline_results
    assert packet.coverage_limits


def test_analysis_returns_document_inspection_request_and_response(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.document-inspection-after-disclosure",
        query=(
            "Under Rules 30.04(1)-(3) and 30.05, summarize inspection requests, "
            "response arrangements, and the no-admission rule."
        ),
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert packet.issue_matches[0].issue.issue_id == (
        "issue.document-inspection-after-disclosure"
    )
    expected_grounding = {
        "proposition.request-to-inspect-reaches-listed-and-referred-documents": (
            "provision.rules-30.04",
        ),
        "proposition.served-party-must-offer-inspection-date-forthwith": (
            "provision.rules-30.04",
        ),
        "proposition.request-to-inspect-has-no-fixed-service-period": (
            "provision.rules-30.04",
        ),
        "proposition.inspection-production-does-not-admit-relevance": (
            "provision.rules-30.05",
        ),
    }
    assert _proposition_provision_ids(packet) == expected_grounding
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-30.04",
        "provision.rules-30.05",
    }
    response_rule = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.served-party-must-offer-inspection-date-forthwith"
    )
    assert "forthwith" in response_rule
    assert "within five days after service" in response_rule
    assert "between 9:30 a.m. and 4:30 p.m." in response_rule
    assert not packet.forms
    assert not packet.deadline_results
    assert packet.coverage_limits


def test_analysis_returns_documentary_disclosure_scope_and_special_routes(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.documentary-discovery-scope",
        query=(
            "Under Rules 30.01 and 30.02, define document and power, distinguish "
            "disclosure from production, and explain the corporate-group route."
        ),
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert packet.issue_matches[0].issue.issue_id == (
        "issue.documentary-discovery-scope"
    )
    expected_grounding = {
        "proposition.rule-30-document-definition-is-inclusive": (
            "provision.rules-30.01",
        ),
        "proposition.document-is-in-party-power-if-entitled-to-obtain": (
            "provision.rules-30.01",
        ),
        "proposition.rule-30-defines-subsidiary-and-affiliation": (
            "provision.rules-30.01",
        ),
        "proposition.documentary-disclosure-and-production-have-distinct-scope": (
            "provision.rules-30.02",
        ),
        "proposition.court-may-order-corporate-group-document-disclosure": (
            "provision.rules-30.02",
        ),
    }
    assert _proposition_provision_ids(packet) == expected_grounding
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-30.01",
        "provision.rules-30.02",
    }
    assert {
        proposition.proposition_id for proposition in packet.propositions.exception
    } == {"proposition.court-may-order-corporate-group-document-disclosure"}
    assert not packet.forms
    assert not packet.deadline_results
    assert packet.coverage_limits


def test_analysis_returns_discovery_answer_follow_up_rules(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.discovery-answer-follow-up",
        query=(
            "Under Rules 31.07 to 31.09, explain lawyer-answer attribution, "
            "refusal, advisement and undertaking deadlines, correction duties, "
            "verification rights, and trial-use consequences."
        ),
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert packet.issue_matches[0].issue.issue_id == (
        "issue.discovery-answer-follow-up"
    )
    expected_grounding = {
        "proposition.discovery-refusal-is-immediate-failure-to-answer": (
            "provision.rules-31.07",
        ),
        "proposition.discovery-advisement-or-undertaking-has-60-day-answer-limit": (
            "provision.rules-31.07",
        ),
        "proposition.discovery-failure-to-answer-limits-trial-use": (
            "provision.rules-31.07",
        ),
        "proposition.discovery-undertaking-remains-obligatory": (
            "provision.rules-31.07",
        ),
        "proposition.unobjected-lawyer-answer-is-deemed-the-examinees": (
            "provision.rules-31.08",
        ),
        "proposition.discovery-answer-error-must-be-corrected-forthwith": (
            "provision.rules-31.09",
        ),
        "proposition.discovery-correction-allows-verification-or-further-examination": (
            "provision.rules-31.09",
        ),
        "proposition.uncorrected-discovery-information-has-trial-consequences": (
            "provision.rules-31.09",
        ),
    }
    assert _proposition_provision_ids(packet) == expected_grounding
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-31.07",
        "provision.rules-31.08",
        "provision.rules-31.09",
    }
    answer_period = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.discovery-advisement-or-undertaking-has-60-day-answer-limit"
    )
    assert "within 60 days after that response" in answer_period
    assert "not from preparation or delivery of a transcript" in answer_period
    correction = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.discovery-answer-error-must-be-corrected-forthwith"
    )
    assert "forthwith" in correction
    assert "in writing to every other party" in correction
    assert not packet.forms
    assert not packet.deadline_results
    assert packet.coverage_limits


def test_analysis_returns_oral_discovery_examinee_and_duration_rules(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.oral-discovery-examinees-and-duration",
        query=(
            "Under Rules 31.03 and 31.05.1, who may be examined, what limits "
            "multiple examinations, and what is the seven-hour limit?"
        ),
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert packet.issue_matches[0].issue.issue_id == (
        "issue.oral-discovery-examinees-and-duration"
    )
    expected_grounding = {
        "proposition.adverse-party-examinable-once-with-repeat-by-leave": (
            "provision.rules-31.03",
        ),
        "proposition.corporate-examinee-selection-has-substitution-and-number-limits": (
            "provision.rules-31.03",
        ),
        "proposition.partnership-or-sole-proprietorship-examinees-are-specified": (
            "provision.rules-31.03",
        ),
        "proposition.multiple-organizational-examinees-require-two-findings": (
            "provision.rules-31.03",
        ),
        "proposition.rule-31-identifies-additional-special-examinees": (
            "provision.rules-31.03",
        ),
        "proposition.court-may-limit-oppressive-multiple-examinations": (
            "provision.rules-31.03",
        ),
        "proposition.oral-discovery-has-seven-hour-total-cap": (
            "provision.rules-31.05.1",
        ),
        "proposition.seven-hour-leave-has-enumerated-factors": (
            "provision.rules-31.05.1",
        ),
    }
    assert _proposition_provision_ids(packet) == expected_grounding
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-31.03",
        "provision.rules-31.05.1",
    }
    duration = next(
        proposition.statement
        for proposition in packet.propositions.limiting
        if proposition.proposition_id
        == "proposition.oral-discovery-has-seven-hour-total-cap"
    )
    assert "seven hours in total" in duration
    assert "regardless of the number of parties or other persons" in duration
    assert "consent or leave" in duration
    assert not packet.forms
    assert not packet.deadline_results
    assert packet.coverage_limits


def test_analysis_distinguishes_discovery_read_in_from_impeachment(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.discovery-evidence-at-trial",
        query=(
            "Under Rule 31.11, distinguish an adverse-party read-in from "
            "impeachment, and explain qualifying answers, rebuttal, disability, "
            "unavailable deponents, and later actions."
        ),
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert packet.issue_matches[0].issue.issue_id == (
        "issue.discovery-evidence-at-trial"
    )
    proposition_ids = {
        "proposition.adverse-party-discovery-may-be-read-in-substantively",
        "proposition.discovery-may-impeach-the-deponent",
        "proposition.partial-discovery-use-may-require-qualifying-evidence",
        "proposition.party-may-rebut-discovery-read-in",
        "proposition.party-under-disability-discovery-use-requires-leave",
        "proposition.unavailable-deponent-discovery-use-requires-leave",
        "proposition.former-action-discovery-may-be-used-in-subsequent-action",
    }
    assert _proposition_provision_ids(packet) == {
        proposition_id: ("provision.rules-31.11",) for proposition_id in proposition_ids
    }
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-31.11"
    }
    substantive_use = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.adverse-party-discovery-may-be-read-in-substantively"
    )
    assert "into its own case against an adverse party" in substantive_use
    assert "otherwise admissible" in substantive_use
    impeachment = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.discovery-may-impeach-the-deponent"
    )
    assert "impeach the deponent's testimony" in impeachment
    assert "previous inconsistent statement" in impeachment
    assert not packet.forms
    assert not packet.deadline_results
    assert packet.coverage_limits


def test_analysis_returns_post_set_down_discovery_rules(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.discovery-after-setting-down",
        query=(
            "Under Rule 48.04, explain the discovery freeze after "
            "setting down, surviving obligations, no-leave motions, requests "
            "to admit."
        ),
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert packet.issue_matches[0].issue.issue_id == (
        "issue.discovery-after-setting-down"
    )
    expected_grounding = {
        "proposition.party-setting-down-needs-leave-for-further-motion-or-discovery": (
            "provision.rules-48.04-1",
        ),
        "proposition.discovery-undertakings-survive-setting-down": (
            "provision.rules-48.04-2",
        ),
        "proposition.rule-30.07-duty-survives-setting-down": (
            "provision.rules-48.04-2",
        ),
        "proposition.other-listed-obligations-survive-setting-down": (
            "provision.rules-48.04-2",
        ),
        "proposition.request-to-admit-remains-available-after-setting-down": (
            "provision.rules-48.04-2",
        ),
        "proposition.specified-post-set-down-motions-do-not-require-leave": (
            "provision.rules-48.04-3",
        ),
    }
    assert _proposition_provision_ids(packet) == expected_grounding
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-48.04-1",
        "provision.rules-48.04-2",
        "provision.rules-48.04-3",
    }
    freeze = next(
        proposition.statement
        for proposition in packet.propositions.limiting
        if proposition.proposition_id
        == "proposition.party-setting-down-needs-leave-for-further-motion-or-discovery"
    )
    assert "a party that has set an action down" in freeze
    assert "without leave of the court" in freeze
    no_leave = next(
        proposition.statement
        for proposition in packet.propositions.exception
        if proposition.proposition_id
        == "proposition.specified-post-set-down-motions-do-not-require-leave"
    )
    assert "motion to compel compliance" in no_leave
    assert "motion for a separate hearing" in no_leave
    assert not packet.forms
    assert not packet.deadline_results
    assert packet.coverage_limits


def test_analysis_returns_rule_36_evidence_gates(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.evidence-taken-before-trial",
        query=(
            "Under Rule 36.01, explain the pending or intended proceeding "
            "definition, leave or consent to take evidence before trial, the "
            "six factors, expert report, and advance costs."
        ),
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert packet.issue_matches[0].issue.issue_id == (
        "issue.evidence-taken-before-trial"
    )
    expected_grounding = {
        "proposition.rule-36-01-party-includes-pending-or-intended-proceeding": (
            "provision.rules-36.01",
        ),
        "proposition.pretrial-witness-examination-requires-leave-or-consent": (
            "provision.rules-36.01-2-to-5",
        ),
        "proposition.rule-36-leave-has-six-factors": ("provision.rules-36.01-2-to-5",),
        "proposition.expert-report-precedes-rule-36-leave-motion": (
            "provision.rules-36.01-2-to-5",
        ),
        "proposition.court-may-order-advance-rule-36-costs": (
            "provision.rules-36.01-2-to-5",
        ),
    }
    assert _proposition_provision_ids(packet) == expected_grounding
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-36.01",
        "provision.rules-36.01-2-to-5",
    }
    initial_gate = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.pretrial-witness-examination-requires-leave-or-consent"
    )
    assert "only with leave of the court or the parties' consent" in initial_gate
    definition = next(
        proposition.statement
        for proposition in packet.propositions.context
        if proposition.proposition_id
        == "proposition.rule-36-01-party-includes-pending-or-intended-proceeding"
    )
    assert "pending or intended proceeding" in definition
    assert not packet.forms
    assert not packet.deadline_results
    assert packet.coverage_limits


def test_analysis_returns_simplified_procedure_discovery_limits(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.simplified-procedure-discovery-limits",
        query=(
            "In a Rule 76 simplified action, are written discovery and motion "
            "witness examinations allowed, and is oral discovery capped at "
            "three or seven hours?"
        ),
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert packet.issue_matches[0].issue.issue_id == (
        "issue.simplified-procedure-discovery-limits"
    )
    assert _proposition_provision_ids(packet) == {
        "proposition.simplified-procedure-bars-three-examination-routes": (
            "provision.rules-76.04",
        ),
        "proposition.simplified-procedure-oral-discovery-has-three-hour-total-cap": (
            "provision.rules-76.04",
        ),
    }
    prohibition = next(
        proposition.statement
        for proposition in packet.propositions.limiting
        if proposition.proposition_id
        == "proposition.simplified-procedure-bars-three-examination-routes"
    )
    assert "written questions and answers under Rule 35" in prohibition
    assert "Rule 39.02" in prohibition
    assert "Rule 39.03" in prohibition
    duration = next(
        proposition.statement
        for proposition in packet.propositions.limiting
        if proposition.proposition_id
        == "proposition.simplified-procedure-oral-discovery-has-three-hour-total-cap"
    )
    assert "three hours in total" in duration
    assert "no consent or leave enlargement" in duration
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-76.04"
    }
    assert not packet.forms
    assert not packet.deadline_results
    assert packet.coverage_limits


def test_analysis_returns_discovery_plan_application_and_timing(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.discovery-plan-requirements",
        query=(
            "Under Rules 29.1.01 and 29.1.03, when is a discovery plan "
            "required, when must it be agreed to, and when does a court plan "
            "displace the rule?"
        ),
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert packet.issue_matches[0].issue.issue_id == (
        "issue.discovery-plan-requirements"
    )
    expected_grounding = {
        "proposition.enumerated-discovery-triggers-written-plan": (
            "provision.rules-29.1.03",
        ),
        "proposition.discovery-plan-has-earlier-of-timing-rule": (
            "provision.rules-29.1.03",
        ),
        "proposition.court-established-plan-displaces-rule-29.1": (
            "provision.rules-29.1.01",
        ),
    }
    assert _proposition_provision_ids(packet) == expected_grounding
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.1.01",
        "provision.rules-29.1.03",
    }
    timing_rule = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.discovery-plan-has-earlier-of-timing-rule"
    )
    assert (
        "before the earlier of (a) 60 days after the close of pleadings" in timing_rule
    )
    assert "attempting to obtain the evidence" in timing_rule
    assert not packet.forms
    assert not packet.deadline_results
    assert packet.coverage_limits


def test_analysis_returns_discovery_proportionality_application(
    ontario_registry: Path,
) -> None:
    request = AnalysisRequest(
        issue_id="issue.proportionality-in-discovery",
        query=(
            "Under Rule 29.2.02, when does discovery proportionality apply and "
            "which evidence rules are included?"
        ),
        audience="practitioner",
    )

    with Registry.open(ontario_registry) as registry:
        packet = analyze_ontario_civil_procedure(registry, request)

    assert packet.issue_matches[0].issue.issue_id == (
        "issue.proportionality-in-discovery"
    )
    expected_grounding = {
        "proposition.discovery-proportionality-applies-to-four-rules": (
            "provision.rules-29.2.02",
        ),
    }
    assert _proposition_provision_ids(packet) == expected_grounding
    assert {provision.provision_id for provision in packet.provisions} == {
        "provision.rules-29.2.02",
    }
    application = next(
        proposition.statement
        for proposition in packet.propositions.governing
        if proposition.proposition_id
        == "proposition.discovery-proportionality-applies-to-four-rules"
    )
    for expected in (
        "Rule 30",
        "31",
        "34",
        "35",
        "Rules 32 and 33 are not",
    ):
        assert expected in application
    assert not packet.forms
    assert not packet.deadline_results
    assert packet.coverage_limits
