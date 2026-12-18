"""Hidden answer rubrics for the source-led multi-part pilot.

The retrieval arms receive the natural question only.  These records are used
after both arms finish, and are deliberately separate from runtime retrieval.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .answer_quality import AnswerPoint, CriticalError

MULTI_PART_RUBRIC_VERSION = "source-led-answer-rubrics-v2"

MultiPartKind = Literal[
    "same_source_multi_aspect",
    "cross_source_synthesis",
    "dependent_multi_step",
    "fact_sensitive",
]


@dataclass(frozen=True, slots=True)
class AnswerRubric:
    scenario_id: str
    kind: MultiPartKind
    answer_points: tuple[AnswerPoint, ...]
    critical_errors: tuple[CriticalError, ...]


def _point(
    point_id: str,
    criterion: str,
    fact_basis: str,
    supporting_provision_ids: tuple[str, ...],
    supporting_proposition_ids: tuple[str, ...] = (),
    depends_on: tuple[str, ...] = (),
) -> AnswerPoint:
    return AnswerPoint(
        point_id=point_id,
        criterion=criterion,
        fact_basis=fact_basis,
        supporting_provision_ids=supporting_provision_ids,
        supporting_proposition_ids=supporting_proposition_ids,
        depends_on=depends_on,
    )


def _error(error_id: str, description: str) -> CriticalError:
    return CriticalError(error_id, description)


MULTI_PART_ANSWER_RUBRICS = (
    AnswerRubric(
        "sl2b-b1-15",
        "same_source_multi_aspect",
        (
            _point(
                "default_effect",
                "Explain that noting the engineer in default deems the pleaded "
                "facts admitted and restricts the engineer's participation, but "
                "does not itself prove entitlement to the requested judgment.",
                "The engineer was properly served, delivered nothing, and was "
                "noted in default.",
                ("provision.rules-19.02", "provision.rules-19.06"),
                (
                    "proposition.noted-default-deems-all-claim-factual-allegations-admitted",
                    "proposition.deemed-default-admissions-do-not-alone-establish-judgment-entitlement",
                ),
            ),
            _point(
                "judgment_route",
                "Distinguish registrar judgment for the limited Rule 19.04 claim "
                "categories from a Rule 19.05 motion before a judge for any "
                "remaining claim.",
                "The plaintiff seeks an indivisible repair loss rather than a "
                "stated liquidated debt.",
                ("provision.rules-19.04", "provision.rules-19.05"),
                (
                    "proposition.registrar-default-judgment-is-limited-to-four-claim-categories",
                    "proposition.plaintiff-may-move-before-judge-on-default-claim-not-yet-signed",
                ),
            ),
            _point(
                "evidence_and_outcome",
                "State that unliquidated damages require affidavit evidence and "
                "that the judge may grant judgment, dismiss, or direct a trial "
                "with oral evidence.",
                "The amount and causation for the repair loss remain contested by "
                "the builder.",
                ("provision.rules-19.05",),
                (
                    "proposition.unliquidated-default-damages-motion-requires-affidavit-evidence",
                    "proposition.default-judgment-motion-allows-judgment-dismissal-or-trial",
                ),
                ("judgment_route",),
            ),
            _point(
                "overlap_qualification",
                "Recognize that the overlapping causation issue and indivisible "
                "loss make immediate full judgment unsafe to treat as automatic; "
                "the judge may leave the claim for trial where the evidence does "
                "not yet establish entitlement.",
                "The defending builder disputes causation for the same indivisible "
                "loss sought from the defaulting engineer.",
                ("provision.rules-19.05", "provision.rules-19.06"),
                (
                    "proposition.default-judgment-motion-allows-judgment-dismissal-or-trial",
                    "proposition.deemed-default-admissions-do-not-alone-establish-judgment-entitlement",
                ),
                ("default_effect", "evidence_and_outcome"),
            ),
            _point(
                "set_aside_route",
                "Identify that a resulting default judgment can be set aside or "
                "varied on just terms, with the decision-maker depending on how "
                "judgment was obtained.",
                "The requested judgment would be obtained because of the "
                "engineer's default.",
                ("provision.rules-19.08",),
                (
                    "proposition.default-judgment-relief-forum-depends-on-how-judgment-was-obtained",
                ),
            ),
        ),
        (
            _error(
                "automatic_full_judgment",
                "Treating default as automatic entitlement to the full "
                "unliquidated loss despite the unresolved common causation issue.",
            ),
        ),
    ),
    AnswerRubric(
        "sl2b-b2-22",
        "same_source_multi_aspect",
        (
            _point(
                "necessary_party",
                "Explain that necessary-party joinder turns on whether the "
                "association's presence is required for effective and complete "
                "adjudication, not merely whether the result may affect members.",
                "The association claims no relief for itself and says the result "
                "may affect absent members.",
                ("provision.rules-5.03",),
                ("proposition.necessary-and-jointly-entitled-persons-must-be-joined",),
            ),
            _point(
                "representative_route",
                "Describe Rule 12.08 as a court-authorized proceeding by one or "
                "more members of an unincorporated association or trade union for "
                "the group when the defined class route would be unduly expensive "
                "or inconvenient.",
                "The association proposes to act for 40 absent members.",
                ("provision.rules-12.08",),
                (
                    "proposition.association-or-union-members-may-be-authorized-to-bring-representative-claim",
                ),
            ),
            _point(
                "party_intervention",
                "Explain that added-party intervention requires one of the Rule "
                "13.01 connections and consideration of undue delay or prejudice; "
                "success makes the intervener a party.",
                "The association says it shares questions with existing parties "
                "and wants to present evidence and argument.",
                ("provision.rules-13.01",),
                (
                    "proposition.nonparty-may-seek-added-party-intervention-on-three-stated-connections",
                    "proposition.court-considers-intervention-delay-and-prejudice-before-adding-party",
                ),
            ),
            _point(
                "friend_of_court",
                "Explain that Rule 13.02 permits assistance by argument with leave "
                "or invitation while the person remains a nonparty.",
                "The association says it may accept limited nonparty participation.",
                ("provision.rules-13.02",),
                (
                    "proposition.person-may-assist-court-by-argument-on-leave-or-invitation-without-party-status",
                ),
            ),
            _point(
                "role_conclusion",
                "Apply the distinctions: possible practical effect on members "
                "does not itself compel joinder; evidence ordinarily points to "
                "party intervention, while friend-of-court participation is only "
                "argument and Rule 12.08 is a representative-claim route.",
                "The requested participation combines representation, evidence, "
                "and argument without a claim by the association.",
                (
                    "provision.rules-5.03",
                    "provision.rules-12.08",
                    "provision.rules-13.01",
                    "provision.rules-13.02",
                ),
                depends_on=(
                    "necessary_party",
                    "representative_route",
                    "party_intervention",
                    "friend_of_court",
                ),
            ),
        ),
        (
            _error(
                "amicus_evidence_or_representation",
                "Saying a friend of the court becomes a party, represents the "
                "absent members, or may introduce evidence under Rule 13.02.",
            ),
        ),
    ),
    AnswerRubric(
        "sl2b-b3-04",
        "same_source_multi_aspect",
        (
            _point(
                "motion_record",
                "State that motion evidence may be given by affidavit and that "
                "information-and-belief evidence must identify its source and the "
                "fact of belief.",
                "The plaintiff relies on an affidavit, photographs, and inventory; "
                "the defendant proposes business records.",
                ("provision.rules-39.01",),
                (
                    "proposition.motion-application-evidence-may-be-given-by-affidavit",
                    "proposition.motion-affidavit-information-and-belief-requires-source-and-belief",
                ),
            ),
            _point(
                "responsive_material",
                "Explain that the defendant may put properly supported responsive "
                "business-record evidence into the written motion record before "
                "completing its cross-examination sequence.",
                "Control of the equipment is disputed and the defendant wants to "
                "file business records.",
                ("provision.rules-39.01", "provision.rules-39.02"),
                (
                    "proposition.affidavit-cross-examination-follows-own-evidence-completion",
                ),
            ),
            _point(
                "cross_examination",
                "State that a party may cross-examine an adverse affidavit "
                "deponent after serving all affidavits it intends to rely on and "
                "completing intended Rule 39.03 examinations, and must act with "
                "reasonable diligence.",
                "The defendant asks to question the plaintiff's affiant before "
                "the motion.",
                ("provision.rules-39.02",),
                (
                    "proposition.affidavit-cross-examination-follows-own-evidence-completion",
                    "proposition.affidavit-cross-examination-must-proceed-with-reasonable-diligence",
                ),
                ("responsive_material",),
            ),
            _point(
                "later_evidence_limit",
                "Identify that after cross-examining the adverse deponent, later "
                "affidavit or Rule 39.03 evidence requires consent or leave, with "
                "leave available on just terms for a proper response to something "
                "raised on cross-examination.",
                "The parties are still assembling a disputed factual record.",
                ("provision.rules-39.02",),
                (
                    "proposition.cross-examining-party-needs-leave-or-consent-for-later-evidence",
                ),
                ("cross_examination",),
            ),
            _point(
                "preservation_power",
                "Connect the requested interim relief to the power to preserve "
                "property in question or relevant to an issue and, if needed, "
                "authorize entry for that purpose.",
                "The motion asks the court to preserve disputed equipment.",
                ("provision.rules-45.01",),
                (
                    "proposition.court-may-order-interim-custody-or-preservation-and-authorize-entry",
                ),
            ),
        ),
        (
            _error(
                "oral_proof_as_of_right",
                "Treating disputed unsworn material or live evidence as part of "
                "the motion record as of right without the applicable evidentiary "
                "route or court permission.",
            ),
        ),
    ),
    AnswerRubric(
        "sl2b-b3-27",
        "same_source_multi_aspect",
        (
            _point(
                "reference_ground",
                "Identify the taking-of-accounts and prolonged-document-review "
                "grounds that can support a reference, subject to any jury right.",
                "Liability is decided but thousands of sales entries and disputed "
                "deductions must be examined to calculate the amount.",
                ("provision.rules-54.02",),
                (
                    "proposition.judge-may-direct-whole-proceeding-or-issue-reference-on-three-grounds",
                ),
            ),
            _point(
                "permitted_referee",
                "State that the reference may be directed to the listed judges, a "
                "registrar or other court officer, or a person agreed on by the "
                "parties.",
                "A designated court officer is proposed to conduct the accounting.",
                ("provision.rules-54.03",),
                ("proposition.reference-may-be-directed-to-listed-referees",),
                ("reference_ground",),
            ),
            _point(
                "directing_order",
                "Explain that the order must identify the reference's nature and "
                "subject, the referee, and may give inquiries, accounts, conduct, "
                "carriage, and costs directions; the referee's powers remain "
                "subject to that order.",
                "The party asks for a defined accounting determination and report.",
                ("provision.rules-54.04",),
                (
                    "proposition.reference-order-must-identify-reference-and-referee",
                    "proposition.referee-powers-remain-subject-to-reference-order",
                ),
                ("permitted_referee",),
            ),
            _point(
                "report",
                "State that the referee reports findings and conclusions and that "
                "the report has no effect until confirmed.",
                "The proposed officer is to determine the accounting issue and "
                "report back.",
                ("provision.rules-54.06", "provision.rules-54.07"),
                (
                    "proposition.referee-report-must-state-findings-and-conclusions",
                    "proposition.reference-report-has-no-effect-until-confirmed-and-is-then-entered",
                ),
                ("directing_order",),
            ),
            _point(
                "confirmation",
                "Because the proposed order requires report back, identify the "
                "noticed confirmation motion to the directing judge and the "
                "judge's power to require reasons, confirm in whole or part, or "
                "make another just order.",
                "The requested process expressly calls for a report back under a "
                "further order.",
                ("provision.rules-54.08",),
                (
                    "proposition.report-back-reference-requires-noticed-confirmation-motion",
                    "proposition.confirmation-judge-has-stated-reasons-and-disposition-powers",
                ),
                ("report",),
            ),
        ),
        (
            _error(
                "unconfirmed_report_is_binding",
                "Treating the referee's report as effective or enforceable before "
                "the required confirmation.",
            ),
        ),
    ),
    AnswerRubric(
        "sl2b-b2-08",
        "cross_source_synthesis",
        (
            _point(
                "joinder_basis",
                "Identify that the manufacturer could ordinarily be joined because "
                "the claims arise from the same sale and installation, share "
                "questions, or promote convenient administration of justice.",
                "The contractor and manufacturer claims concern the same failed "
                "heating system.",
                ("provision.rules-5.02",),
                ("proposition.multiple-opposite-parties-may-join-on-any-listed-rule-5-02-ground",),
            ),
            _point(
                "party_addition_test",
                "State that the court may add a party on just terms unless the "
                "resulting prejudice cannot be compensated by costs or an "
                "adjournment.",
                "Pleadings are closed and the manufacturer alleges delay and lost "
                "evidence.",
                ("provision.rules-5.04",),
                (
                    "proposition.court-may-correct-party-lineup-on-just-terms-unless-prejudice-is-not-compensable",
                ),
                ("joinder_basis",),
            ),
            _point(
                "limitation_bar",
                "Explain that expiry of the limitation period bars pursuing a new "
                "claim by adding the person, while preserving correction of a true "
                "misnaming or misdescription.",
                "The manufacturer is a genuinely new proposed defendant and the "
                "ordinary limitation period expired last month.",
                ("provision.limitations-act-2002-21",),
                ("proposition.expired-claim-bars-party-addition-but-not-name-correction",),
                ("party_addition_test",),
            ),
            _point(
                "pleading_amendment",
                "State that leave to amend after pleadings close must otherwise be "
                "granted on just terms unless prejudice is not compensable by "
                "costs or an adjournment, but procedural leave does not erase the "
                "statutory limitation bar.",
                "Adding the manufacturer and its claim requires an amended "
                "pleading after close of pleadings.",
                ("provision.rules-26.01", "provision.limitations-act-2002-21"),
                (
                    "proposition.court-must-grant-pleading-amendment-leave-unless-prejudice-is-not-compensable",
                    "proposition.expired-claim-bars-party-addition-but-not-name-correction",
                ),
                ("limitation_bar",),
            ),
            _point(
                "case_management_relief",
                "Identify separate hearings, moving a claim, a conditional stay, "
                "or another just order as available responses if joinder would "
                "unduly complicate, delay, or prejudice the proceeding.",
                "The manufacturer raises delay and lost-evidence prejudice.",
                ("provision.rules-5.05",),
                (
                    "proposition.unduly-complicated-delayed-or-prejudicial-joinder-engages-rule-5-05-relief",
                    "proposition.court-may-separate-hearings-move-claims-or-adjust-disinterested-party-attendance-and-costs",
                    "proposition.court-may-order-conditional-party-stay-or-other-just-joinder-relief",
                ),
            ),
        ),
        (
            _error(
                "procedure_overrides_limitation",
                "Saying Rules 5.04 or 26.01 permit a genuinely new defendant and "
                "claim to be added despite section 21's expired limitation period.",
            ),
        ),
    ),
    AnswerRubric(
        "sl2b-b3-20",
        "cross_source_synthesis",
        (
            _point(
                "carriage_trigger",
                "Identify the statutory overlap trigger: proceedings under the "
                "Class Proceedings Act with the same or similar subject matter and "
                "some or all of the same class members.",
                "The proceedings seek recovery for the same fee on behalf of "
                "substantially overlapping customers.",
                ("provision.class-proceedings-act-1992-13.1",),
                ("proposition.carriage-motion-governs-overlapping-class-proceedings",),
            ),
            _point(
                "timing",
                "State that a representative plaintiff must bring the carriage "
                "motion no later than 60 days after the first proceeding began.",
                "The proposed class proceedings were filed weeks apart.",
                ("provision.class-proceedings-act-1992-13.1",),
                ("proposition.carriage-motion-governs-overlapping-class-proceedings",),
                ("carriage_trigger",),
            ),
            _point(
                "selection_standard",
                "Explain that the court selects the proceeding that best advances "
                "class members' claims efficiently and cost-effectively, considering "
                "case theory and work, likelihood of success, counsel's relevant "
                "expertise and results, and funding sufficiency.",
                "Each proposed representative and counsel says its case is the "
                "better route for the group.",
                ("provision.class-proceedings-act-1992-13.1",),
                ("proposition.carriage-motion-governs-overlapping-class-proceedings",),
                ("carriage_trigger",),
            ),
            _point(
                "consequences",
                "Identify the potential stay, final and non-appealable carriage "
                "decision, bar on new overlapping proceedings without leave, and "
                "the rule that representative plaintiffs' solicitors bear motion "
                "costs without recouping them from the class or defendant.",
                "Only one overlapping proceeding is to move forward.",
                ("provision.class-proceedings-act-1992-13.1",),
                ("proposition.carriage-motion-governs-overlapping-class-proceedings",),
                ("selection_standard",),
            ),
            _point(
                "management_and_order",
                "State that the pre-trial-motion judge case manages the proceeding "
                "and that the draft carriage order must be filed blacklined to the "
                "approved model with requested variations shown.",
                "The court must implement the carriage result between the two cases.",
                (
                    "provision.scj-civil-pd-77",
                    "provision.scj-civil-pd-78",
                    "provision.scj-civil-pd-78-carriage-model-order",
                ),
                ("proposition.class-carriage-orders-follow-case-management-and-model-order-direction",),
                ("selection_standard",),
            ),
        ),
        (
            _error(
                "counsel_choice_controls",
                "Treating filing order, counsel preference, or representative "
                "preference as determinative instead of the statutory class-member "
                "standard and considerations.",
            ),
        ),
    ),
    AnswerRubric(
        "sl2b-b3-24",
        "cross_source_synthesis",
        (
            _point(
                "appeal_route",
                "Identify the appeal from an associate judge's interlocutory order "
                "to the Superior Court of Justice under section 17.",
                "An associate judge made an interlocutory discovery and costs order.",
                ("provision.courts-of-justice-act-17",),
                ("proposition.associate-judge-interlocutory-appeal-has-limited-leave-gates",),
            ),
            _point(
                "leave",
                "Explain that leave is required for a consent order or an appeal "
                "only as to discretionary costs; this challenge to the legal test "
                "and disclosure order is not merely a costs-only appeal on the "
                "stated facts.",
                "The plaintiff challenges the merits and irreversible disclosure, "
                "as well as an order that includes costs.",
                ("provision.courts-of-justice-act-133",),
                ("proposition.associate-judge-interlocutory-appeal-has-limited-leave-gates",),
                ("appeal_route",),
            ),
            _point(
                "commencement_deadline",
                "State that the Rule 62.01 appeal is commenced by serving affected "
                "parties within seven days after the order; ten elapsed days makes "
                "the proposed appeal late on the stated facts.",
                "The order was made ten days ago.",
                ("provision.rules-62.01",),
                ("proposition.judge-level-appeal-uses-seven-day-service-hearing-and-filing-sequence",),
                ("appeal_route",),
            ),
            _point(
                "time_relief",
                "Identify the need to seek an extension under Rule 3.02, which the "
                "court may grant on just terms before or after expiry.",
                "The ordinary seven-day commencement period has already expired.",
                ("provision.rules-3.02",),
                ("proposition.court-may-change-prescribed-time-on-just-terms-before-or-after-expiry",),
                ("commencement_deadline",),
            ),
            _point(
                "notice_and_materials",
                "Describe the first-available hearing date at least seven days after "
                "service, filing with proof at least seven days before hearing, and "
                "the appellant and respondent material deadlines of seven and four "
                "days before the hearing.",
                "The plaintiff needs the forum and procedural sequence for the appeal.",
                ("provision.rules-62.01",),
                (
                    "proposition.judge-level-appeal-uses-seven-day-service-hearing-and-filing-sequence",
                    "proposition.judge-level-appeal-materials-are-due-seven-and-four-days-before-hearing",
                ),
                ("time_relief",),
            ),
        ),
        (
            _error(
                "leave_always_required",
                "Saying every interlocutory associate-judge appeal requires leave, "
                "or treating the inclusion of costs as making this a costs-only appeal.",
            ),
        ),
    ),
    AnswerRubric(
        "sl2b-b4-11",
        "cross_source_synthesis",
        (
            _point(
                "classify_motion",
                "Explain that the presumptive mode depends on whether the contested "
                "summary-judgment motion is short or long under the applicable "
                "regional or court-site definition.",
                "The question gives the motion type but not its expected duration "
                "or region.",
                ("provision.scj-civil-pd-50", "provision.scj-civil-pd-56-6"),
                ("proposition.provincial-hearing-mode-terms-and-regional-overlay",),
            ),
            _point(
                "default_modes",
                "State that a contested short motion is presumptively virtual and "
                "a contested long motion is presumptively in person, subject to a "
                "party request accepted by the court, a court direction, or a "
                "regional direction.",
                "The parties disagree between video and in-person attendance.",
                (
                    "provision.scj-civil-pd-56-6",
                    "provision.scj-civil-pd-56-7",
                ),
                (
                    "proposition.provincial-contested-short-motions-default-to-virtual-with-in-person-route",
                    "proposition.provincial-contested-long-motions-and-applications-default-to-in-person",
                ),
                ("classify_motion",),
            ),
            _point(
                "proposal_and_objection",
                "Describe the Rule 1.08 attendance proposal, the objection due by "
                "the earlier of ten days after service and seven days before the "
                "hearing, and the resulting Rule 50.13 case conference.",
                "The participants actively dispute the proposed hearing mode.",
                ("provision.rules-1.08",),
                (
                    "proposition.advance-filing-proposes-in-person-telephone-or-video-attendance-subject-to-two-exceptions",
                    "proposition.attendance-objection-is-due-by-earlier-limit-and-triggers-case-conference",
                ),
            ),
            _point(
                "individualized_factors",
                "Apply the court's final discretion to the unreliable internet, "
                "captioning and accessibility needs, self-representation, affidavit "
                "and transcript record, private medical material, access to justice, "
                "and possible hybrid arrangements.",
                "Those circumstances may pull in different directions and require "
                "an individualized mode decision.",
                (
                    "provision.rules-1.08",
                    "provision.scj-civil-pd-55",
                    "provision.scj-civil-pd-56-6",
                    "provision.scj-civil-pd-56-7",
                ),
                (
                    "proposition.court-selects-attendance-method-using-listed-factors-while-silence-deems-agreement",
                    "proposition.provincial-hearing-mode-defaults-remain-subject-to-court-discretion",
                    "proposition.provincial-short-motion-in-person-direction-uses-listed-factors",
                ),
                ("default_modes", "proposal_and_objection"),
            ),
            _point(
                "qualified_conclusion",
                "Conclude conditionally rather than selecting a mandatory mode: the "
                "short-or-long classification and court's assessment of the listed "
                "circumstances are still needed.",
                "The record omits the classification and no court mode decision has "
                "yet been made.",
                (
                    "provision.rules-1.08",
                    "provision.scj-civil-pd-55",
                    "provision.scj-civil-pd-56-6",
                    "provision.scj-civil-pd-56-7",
                ),
                depends_on=("classify_motion", "individualized_factors"),
            ),
        ),
        (
            _error(
                "party_preference_is_determinative",
                "Treating either party's preference or a presumptive mode as "
                "mandatory and displacing the court's final discretion.",
            ),
        ),
    ),
    AnswerRubric(
        "sl2b-b1-02",
        "dependent_multi_step",
        (
            _point(
                "issuance_before_service",
                "State that the application notice must be issued before service.",
                "The notice was issued October 7 and service is proposed for "
                "October 10.",
                ("provision.rules-38.05",),
                ("proposition.application-notice-must-be-issued-under-rule-14-07-before-service",),
            ),
            _point(
                "corporate_service",
                "Explain that personal service on the corporation requires leaving "
                "the document with an officer, director, agent, or an apparent "
                "controller or manager at a place of business; delivery to a "
                "registered-office address alone is not the complete test.",
                "The respondent is a corporation and the proposal identifies only "
                "its registered office.",
                ("provision.rules-16.02",),
                ("proposition.corporation-or-outside-person-carrying-on-business-uses-listed-personal-service",),
                ("issuance_before_service",),
            ),
            _point(
                "service_period",
                "State that an application notice served in Ontario must be served "
                "at least ten days before the hearing and proof of service filed at "
                "least seven days before it.",
                "The proposed service is October 10 for an October 18 hearing.",
                ("provision.rules-38.06",),
                (
                    "proposition.application-notice-period-is-ten-days-or-twenty-outside-ontario",
                    "proposition.application-service-proof-is-due-seven-days-before-hearing",
                ),
                ("corporate_service",),
            ),
            _point(
                "time_calculation",
                "Apply Rule 3.01's exclude-first/include-second method and recognize "
                "that October 10 to October 18 does not provide the required ten "
                "days.",
                "The proposed dates are only eight calendar days apart.",
                ("provision.rules-3.01",),
                (
                    "proposition.rules-time-counting-excludes-first-includes-second-and-adjusts-short-periods-and-holiday-expiry",
                ),
                ("service_period",),
            ),
            _point(
                "cure",
                "Identify a court order abridging time on just terms or an adjourned "
                "hearing with timely service as possible cures; if personal service "
                "is not used, any authorized alternative must satisfy Rule 16.03.",
                "The proposed timing is insufficient and the applicant asks what "
                "must be done.",
                ("provision.rules-3.02", "provision.rules-16.03"),
                (
                    "proposition.court-may-change-prescribed-time-on-just-terms-before-or-after-expiry",
                    "proposition.authorized-alternative-service-follows-rule-16-03",
                ),
                ("time_calculation",),
            ),
        ),
        (
            _error(
                "dates_satisfy_ten_days",
                "Saying proposed October 10 service satisfies the ten-day "
                "requirement for an October 18 hearing.",
            ),
        ),
    ),
    AnswerRubric(
        "sl2b-b1-03",
        "dependent_multi_step",
        (
            _point(
                "scope",
                "Recognize that an ordinary Toronto civil action is generally "
                "within Rule 24.1, subject to its categorical, class, and exemption "
                "rules.",
                "The proceeding is described as an ordinary Superior Court action "
                "in Toronto.",
                ("provision.rules-24.1.04",),
                ("proposition.rule-24-1-applies-through-continuing-listed-county-or-transfer-route",),
            ),
            _point(
                "correct_trigger",
                "State that the ordinary mediation period runs for 180 days after "
                "the first defence is filed, not from completion of pleadings.",
                "Only the March 4 completion-of-pleadings date is supplied.",
                ("provision.rules-24.1.09",),
                ("proposition.rule-24-1-mediation-ordinarily-occurs-within-180-days-after-first-defence",),
                ("scope",),
            ),
            _point(
                "cannot_compute",
                "Explain that the exact ordinary deadline needs the first-defence "
                "date. March 4 is not the trigger; it establishes only that the "
                "first defence had already been filed by then, so the supplied "
                "facts do not establish an exact 180-day deadline.",
                "The question supplies completion of pleadings but not the date on "
                "which the first defence was filed.",
                ("provision.rules-24.1.09",),
                ("proposition.rule-24-1-mediation-ordinarily-occurs-within-180-days-after-first-defence",),
                ("correct_trigger",),
            ),
            _point(
                "consent_requirements",
                "Explain that all parties may postpone to a later date if they "
                "consent to that date in writing and file the consent with the "
                "mediation coordinator; the writing must support October 25 and an "
                "unfiled agreement does not complete the route.",
                "The parties agreed to a 45-day postponement, but the facts do not "
                "say whether the writing identifies October 25 or was filed.",
                ("provision.rules-24.1.09",),
                ("proposition.written-filed-party-consent-may-postpone-rule-24-1-session",),
                ("correct_trigger",),
            ),
            _point(
                "court_adjustment",
                "Identify the alternative court route to extend or abridge the "
                "period after considering the listed case, motion, evidence, and "
                "mediation-prospect circumstances; without compliant written and "
                "filed consent, the proposed later date needs that relief.",
                "The supplied agreement may not complete the consent route for "
                "October 25.",
                ("provision.rules-24.1.09",),
                ("proposition.court-adjusts-rule-24-1-period-after-listed-motion-evidence-and-case-factors",),
                ("cannot_compute", "consent_requirements"),
            ),
        ),
        (
            _error(
                "pleadings_date_controls",
                "Treating completion of pleadings as the actual 180-day trigger "
                "or as the date from which 45 days are automatically added, or "
                "treating a date-unspecific or unfiled agreement as sufficient.",
            ),
        ),
    ),
    AnswerRubric(
        "sl2b-b3-13",
        "dependent_multi_step",
        (
            _point(
                "response_period",
                "State that, unless the court orders otherwise, a response to the "
                "amended claim is due in the longer of the time remaining for the "
                "original response and ten days after service of the amendment.",
                "The original claim was already answered and the amendment was "
                "served last Thursday.",
                ("provision.rules-26.05",),
                ("proposition.amended-pleading-response-uses-longer-remaining-or-ten-day-period",),
            ),
            _point(
                "original_defence_fallback",
                "Explain that a party that answered the original pleading but does "
                "not answer the amendment within that period is deemed to rely on "
                "the original response; a new response is therefore not automatic "
                "merely because an amendment was served.",
                "The defendant already delivered a defence to the original contract "
                "allegations.",
                ("provision.rules-26.05",),
                ("proposition.prior-responder-silent-on-amendment-relies-on-original-response",),
                ("response_period",),
            ),
            _point(
                "address_new_allegation",
                "Recognize that relying only on the original defence may leave the "
                "new deliberate-misrepresentation allegation unanswered and at risk "
                "of deemed admission, making an amended defence necessary to contest "
                "it or plead a different factual version or affirmative matter.",
                "The deliberate-misrepresentation allegation did not appear in the "
                "claim already answered.",
                ("provision.rules-25.07", "provision.rules-26.05"),
                (
                    "proposition.defence-must-plead-surprising-or-new-issue-matters-relied-on",
                    "proposition.different-defence-version-requires-own-factual-account",
                ),
                ("original_defence_fallback",),
            ),
            _point(
                "pleading_response_content",
                "State that the defence must admit undisputed factual allegations, "
                "deny disputed ones or plead no knowledge, give its own different "
                "version, and plead relied-on matters that would otherwise surprise "
                "or raise a new issue.",
                "The defendant must decide how to answer a new allegation of "
                "deliberate conduct.",
                ("provision.rules-25.07",),
                (
                    "proposition.defence-or-reply-must-admit-undisputed-factual-allegations",
                    "proposition.defence-silence-ordinarily-deems-factual-admission-unless-no-knowledge",
                    "proposition.different-defence-version-requires-own-factual-account",
                    "proposition.defence-must-plead-surprising-or-new-issue-matters-relied-on",
                ),
                ("address_new_allegation",),
            ),
            _point(
                "qualified_conclusion",
                "Conclude that the Rules permit reliance on the original defence by "
                "default, but a timely amended defence is needed to squarely answer "
                "the new allegation if the original defence does not already do so.",
                "The new allegation materially differs from the contract allegations "
                "covered by the existing defence.",
                ("provision.rules-25.07", "provision.rules-26.05"),
                depends_on=(
                    "original_defence_fallback",
                    "address_new_allegation",
                    "pleading_response_content",
                ),
            ),
        ),
        (
            _error(
                "mandatory_new_defence",
                "Saying service of any amended pleading invariably makes a new "
                "defence mandatory, without recognizing the deemed reliance rule.",
            ),
        ),
    ),
    AnswerRubric(
        "sl2b-b4-03",
        "dependent_multi_step",
        (
            _point(
                "without_notice_basis",
                "Identify the judge-motion route and the without-notice interim "
                "order power where service delay might entail serious consequences.",
                "The owner obtained urgent interim restraint without prior notice.",
                ("provision.rules-37.07", "provision.rules-40.01"),
                (
                    "proposition.motion-has-two-without-notice-order-routes",
                    "proposition.interlocutory-injunction-or-mandatory-order-uses-judge-motion-route",
                ),
            ),
            _point(
                "after_service",
                "State that, unless otherwise ordered, the owner must serve the "
                "affected carrier with the order, notice of motion, affidavits, and "
                "other documents used at the without-notice hearing.",
                "The order was served Tuesday, but the question does not say whether "
                "the supporting materials were also served.",
                ("provision.rules-37.07",),
                ("proposition.without-notice-order-ordinarily-requires-after-service-of-material",),
                ("without_notice_basis",),
            ),
            _point(
                "duration",
                "Recognize that a without-notice interlocutory injunction may last "
                "no more than ten days, so the five-day order is within the outer "
                "limit but cannot simply continue beyond its stated expiry.",
                "The court granted a five-day order on Monday.",
                ("provision.rules-40.02",),
                ("proposition.without-notice-interlocutory-order-cannot-exceed-ten-days",),
                ("without_notice_basis",),
            ),
            _point(
                "continuation_notice",
                "Explain that an extension motion ordinarily requires notice to "
                "every affected party; extension without notice is confined to "
                "service evasion or other exceptional circumstances and to a "
                "further maximum of ten days.",
                "The carrier has now been served and intends to oppose continuation "
                "at Thursday's return hearing.",
                ("provision.rules-40.02",),
                (
                    "proposition.interlocutory-order-extension-ordinarily-needs-notice-to-every-affected-party",
                    "proposition.service-evasion-or-exceptional-circumstances-may-permit-without-notice-extension",
                    "proposition.without-notice-interlocutory-order-extension-cannot-exceed-ten-days",
                ),
                ("after_service", "duration"),
            ),
            _point(
                "return_record",
                "Identify full and fair disclosure on the initial request, the usual "
                "damages undertaking, affidavit evidence, and Rule 40.04 factums; "
                "the compressed return date requires court directions or adjusted "
                "deadlines rather than ignoring those requirements.",
                "The return hearing is two days after service and will determine "
                "whether the restraint continues.",
                (
                    "provision.rules-39.01",
                    "provision.rules-40.03",
                    "provision.rules-40.04",
                ),
                (
                    "proposition.without-notice-request-requires-full-and-fair-material-fact-disclosure",
                    "proposition.interlocutory-relief-mover-ordinarily-gives-damages-undertaking",
                    "proposition.every-injunction-motion-party-must-serve-compliant-factum",
                ),
                ("continuation_notice",),
            ),
        ),
        (
            _error(
                "automatic_or_indefinite_continuation",
                "Treating the without-notice order as automatically continuing or "
                "as extendable indefinitely without notice to the carrier.",
            ),
        ),
    ),
    AnswerRubric(
        "sl2b-b1-05",
        "fact_sensitive",
        (
            _point(
                "third_party_scope",
                "Identify the third-party-claim route for a nonparty who may be "
                "liable for all or part of the plaintiff's claim or on a related "
                "claim arising from the same or a related occurrence.",
                "The contractor seeks contribution from the roofing subcontractor "
                "for the same leak repair loss.",
                ("provision.rules-29.01",),
                ("proposition.defendant-may-third-party-nonparty-through-three-claim-routes",),
            ),
            _point(
                "not_necessary_party_test",
                "Explain that the subcontractor need not be essential to deciding "
                "the owner's existing claim; qualifying derivative or related "
                "liability under Rule 29.01 is the relevant threshold.",
                "The owner's claim can be decided without the subcontractor, but "
                "the same causation evidence bears on contribution.",
                ("provision.rules-29.01",),
                ("proposition.defendant-may-third-party-nonparty-through-three-claim-routes",),
                ("third_party_scope",),
            ),
            _point(
                "issuance_timing",
                "Describe the ordinary issuance routes tied to the defence, default, "
                "or reply, and the later route by plaintiff consent or court leave, "
                "which must be granted unless the plaintiff would be prejudiced.",
                "The question gives a trial date but not the defence or reply dates.",
                ("provision.rules-29.02",),
                ("proposition.third-party-claim-has-four-issuance-timing-routes",),
                ("third_party_scope",),
            ),
            _point(
                "service_sequence",
                "State that within thirty days after issuance the third party must "
                "be personally or alternatively served with the claim and prior "
                "pleadings, and all other main-action parties must receive the claim.",
                "The contractor wants to add a new nonparty to the existing action.",
                ("provision.rules-29.02",),
                (
                    "proposition.third-party-receives-claim-and-all-prior-pleadings-within-thirty-days",
                    "proposition.every-other-main-action-party-receives-third-party-claim-without-personal-service",
                ),
                ("issuance_timing",),
            ),
            _point(
                "plaintiff_protection",
                "Explain that the plaintiff may seek terms or another order, "
                "including a separate third-party action, to prevent prejudice or "
                "unnecessary delay if that can be done without injustice to the "
                "defendant or third party.",
                "The owner says joinder would delay a trial scheduled in five months.",
                ("provision.rules-29.09",),
                ("proposition.plaintiff-may-seek-third-party-claim-order-or-terms-to-prevent-prejudice-or-delay",),
                ("issuance_timing",),
            ),
        ),
        (
            _error(
                "necessity_required",
                "Rejecting the third-party claim solely because the subcontractor "
                "is not necessary to adjudicate the owner's existing claim.",
            ),
        ),
    ),
    AnswerRubric(
        "sl2b-b2-29",
        "fact_sensitive",
        (
            _point(
                "necessity",
                "State that inspection must appear necessary for the proper "
                "determination of an issue, not merely relevant or useful.",
                "The press is alleged to be defective and is controlled by the "
                "defendant.",
                ("provision.rules-32.01",),
                ("proposition.property-inspection-needs-proper-determination-necessity",),
            ),
            _point(
                "permitted_activities",
                "Identify the power to authorize entry, temporary possession, "
                "photographs, measurements, observations, tests, or experiments.",
                "The engineer proposes a four-hour non-destructive inspection with "
                "photographs and operating measurements.",
                ("provision.rules-32.01",),
                ("proposition.property-inspection-order-may-authorize-entry-and-testing",),
                ("necessity",),
            ),
            _point(
                "terms_and_notice",
                "Explain that the order specifies time, place, and manner and may "
                "impose just terms including compensation, ordinarily on notice to "
                "the person in possession.",
                "The defendant possesses the press and says shutdown would be costly.",
                ("provision.rules-32.01",),
                (
                    "proposition.property-inspection-order-specifies-arrangements-and-just-terms",
                    "proposition.property-inspection-ordinarily-requires-possession-holder-notice",
                ),
                ("permitted_activities",),
            ),
            _point(
                "proportionality",
                "Apply the required proportionality factors: unreasonable time, "
                "unjustified expense, undue prejudice, interference with orderly "
                "progress, availability elsewhere, and excessive document volume "
                "where applicable.",
                "The proposed inspection is limited and non-destructive, but causes "
                "a four-hour production shutdown; the press cannot be inspected "
                "elsewhere.",
                ("provision.rules-29.2.03",),
                (
                    "proposition.court-must-consider-five-discovery-burden-factors",
                    "proposition.document-production-adds-excessive-volume-factor",
                ),
                ("necessity",),
            ),
            _point(
                "qualified_order",
                "Conclude that a tailored inspection may be ordered if necessity "
                "and proportionality are shown, with scheduling, safeguards, scope, "
                "restoration, and compensation terms addressing the burden rather "
                "than treating access or cost allocation as automatic.",
                "Both the evidentiary value and operational burden are concrete but "
                "require balancing and tailored terms.",
                ("provision.rules-32.01", "provision.rules-29.2.03"),
                depends_on=("necessity", "terms_and_notice", "proportionality"),
            ),
        ),
        (
            _error(
                "relevance_is_enough",
                "Saying relevance or usefulness alone is sufficient for inspection, "
                "or saying the court need not consider the Rule 29.2.03 burden "
                "factors.",
            ),
        ),
    ),
    AnswerRubric(
        "sl2b-b4-10",
        "fact_sensitive",
        (
            _point(
                "attendance_method",
                "Explain that the Rule 34 examination's attendance method is set by "
                "agreement of every party and required attendee; without agreement, "
                "a participant requests a Rule 50.13 case conference and the court "
                "applies Rule 1.08 factors.",
                "The deponent proposes live video while the opposing party insists "
                "on in-person attendance.",
                ("provision.rules-1.08",),
                ("proposition.mediation-and-oral-examination-attendance-follows-agreement-or-specified-order-route",),
            ),
            _point(
                "live_video_distinction",
                "Recognize live videoconference as a method of attendance even if "
                "the examination itself is not video-recorded; the absence of a "
                "recording does not make the attendance method in-person.",
                "The deponent proposes live video from a reporting office without a "
                "video recording.",
                ("provision.rules-1.08", "provision.rules-34.02"),
                ("proposition.advance-filing-proposes-in-person-telephone-or-video-attendance-subject-to-two-exceptions",),
                ("attendance_method",),
            ),
            _point(
                "place",
                "State that an Ontario resident is ordinarily examined in the county "
                "where the person resides unless the court orders otherwise or the "
                "examinee and all parties agree otherwise.",
                "The deponent resides in Timmins and the opposing party demands Toronto.",
                ("provision.rules-34.03",),
                ("proposition.ontario-resident-examination-ordinarily-occurs-in-home-county",),
                ("attendance_method",),
            ),
            _point(
                "examiner_and_objection",
                "Identify the permitted assigned, agreed, or examining-party-named "
                "reporting service and the motion route for an unsuitable stated "
                "time, place, or examiner, including the costs consequence unless "
                "an unsuccessful motion was nevertheless reasonable.",
                "The proposed site is a local reporting office and the other party "
                "objects to the arrangement.",
                ("provision.rules-34.02",),
                (
                    "proposition.ontario-oral-examination-uses-assigned-examiner",
                    "proposition.unsuitable-oral-examination-arrangement-has-motion-and-cost-route",
                ),
                ("place",),
            ),
            _point(
                "affidavit_cross_examination",
                "State that an adverse affidavit deponent may be cross-examined after "
                "the examining party serves all intended affidavits and completes "
                "intended Rule 39.03 examinations, with reasonable diligence.",
                "This is a cross-examination on an affidavit for a pending motion.",
                ("provision.rules-39.02",),
                (
                    "proposition.affidavit-cross-examination-follows-own-evidence-completion",
                    "proposition.affidavit-cross-examination-must-proceed-with-reasonable-diligence",
                ),
            ),
        ),
        (
            _error(
                "unilateral_mode_or_toronto",
                "Saying either party unilaterally controls video versus in-person "
                "attendance or that Toronto is the default examination place for "
                "the Timmins resident.",
            ),
        ),
    ),
    AnswerRubric(
        "sl2b-b3-16",
        "fact_sensitive",
        (
            _point(
                "examination_procedure",
                "State that Rule 34 ordinarily governs the ordered examination and "
                "the witness may be examined, cross-examined, and re-examined as at "
                "trial unless the court ordered otherwise.",
                "The evidence was preserved through a court-ordered pre-trial "
                "examination.",
                ("provision.rules-36.02",),
                ("proposition.rule-34-ordinarily-governs-rule-36-examination",),
            ),
            _point(
                "nonparty_route",
                "Explain that if the witness is a nonparty, any party may ordinarily "
                "use the transcript and recording as the witness's trial evidence "
                "unless the court orders otherwise because the witness ought to "
                "testify or for another sufficient reason.",
                "The question does not say whether the elderly witness is a party.",
                ("provision.rules-36.04",),
                ("proposition.nonparty-rule-36-evidence-is-ordinarily-usable-at-trial",),
                ("examination_procedure",),
            ),
            _point(
                "party_route",
                "Explain that if the witness is a party, use requires consent or "
                "leave of the trial judge, who considers death, infirmity, sickness, "
                "whether the party ought to testify in person, and other relevant "
                "circumstances.",
                "Medical inability supports the leave factors, but party status is "
                "not supplied.",
                ("provision.rules-36.04",),
                ("proposition.party-rule-36-evidence-needs-trial-leave-or-consent",),
                ("examination_procedure",),
            ),
            _point(
                "admissibility",
                "State that preserved testimony remains subject to the trial judge's "
                "admissibility rulings, so the defendant's objections may be decided "
                "before the disputed answers are used.",
                "The defendant objects to several recorded answers.",
                ("provision.rules-36.04",),
                ("proposition.rule-36-evidence-remains-subject-to-admissibility",),
                ("nonparty_route", "party_route"),
            ),
            _point(
                "mode_of_use",
                "Explain that the transcript and recording may be filed without "
                "being read or played unless a party or the trial judge requires it; "
                "use of the video remains governed by the applicable party-status "
                "route and admissibility rulings.",
                "Both a certified transcript and video recording exist, and the "
                "plaintiff prefers the recording.",
                ("provision.rules-36.04",),
                ("proposition.rule-36-recording-may-be-filed-without-being-played",),
                ("admissibility",),
            ),
        ),
        (
            _error(
                "party_status_ignored",
                "Giving an unconditional yes or no without recognizing that the "
                "trial-use route changes depending on whether the witness is a party.",
            ),
        ),
    ),
)


RUBRIC_BY_SCENARIO_ID = {
    rubric.scenario_id: rubric for rubric in MULTI_PART_ANSWER_RUBRICS
}
