from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

CROSS_SOURCE_CORPUS_VERSION = "operational-cross-source-development-v1"
CROSS_SOURCE_REVIEWED_ON = "2026-08-19"

SourceFamily = Literal[
    "form_rule",
    "form_fee",
    "filing_fee_waiver",
    "directory_calendly",
    "regional_overlay",
    "guide_rule_direction",
]
QueryForm = Literal["list", "comparison", "multi_part"]


@dataclass(frozen=True, slots=True)
class CrossSourceQuestion:
    scenario_id: str
    source_family: SourceFamily
    query_form: QueryForm
    question: str
    authority_ids: tuple[str, ...]
    required_provision_ids: tuple[str, ...]
    relevant_provision_ids: tuple[str, ...]
    rationale: str
    reviewed_on: str = CROSS_SOURCE_REVIEWED_ON


def _case(
    scenario_id: str,
    source_family: SourceFamily,
    query_form: QueryForm,
    question: str,
    authority_ids: tuple[str, ...],
    provision_ids: tuple[str, ...],
    rationale: str,
    *,
    relevant_provision_ids: tuple[str, ...] | None = None,
) -> CrossSourceQuestion:
    return CrossSourceQuestion(
        scenario_id=scenario_id,
        source_family=source_family,
        query_form=query_form,
        question=question,
        authority_ids=authority_ids,
        required_provision_ids=provision_ids,
        relevant_provision_ids=relevant_provision_ids or provision_ids,
        rationale=rationale,
    )


FORMS = "authority.ontario-rules-civil-forms-catalog"
RULES = "authority.rules-of-civil-procedure"
FEES = "authority.oreg-293-92-superior-court-fees"
FILING = "authority.ontario-civil-online-filing-guidance"
FEE_WAIVER = "authority.ontario-court-fee-waiver-guidance"
SCHEDULING = "authority.ontario-scj-civil-scheduling-directory"
CALENDLY = "authority.ontario-scj-civil-estates-calendly-directory"
PROVINCIAL_PD = "authority.scj-consolidated-civil-provincial-practice-direction"
CENTRAL_EAST_PD = "authority.scj-central-east-consolidated-practice-direction"
CENTRAL_SOUTH_PD = "authority.scj-central-south-consolidated-practice-direction"
EAST_PD = "authority.scj-east-region-practice-direction"
NORTHWEST_PD = "authority.scj-northwest-consolidated-practice-direction"
TORONTO_PD = "authority.scj-toronto-consolidated-practice-direction"
CASE_CENTER = "authority.ontario-scj-case-center-guidance"


CROSS_SOURCE_QUESTIONS = (
    # Prescribed form plus the Rule that supplies its procedural role.
    _case(
        "form-rule-defence-time",
        "form_rule",
        "list",
        "Which current form is the Statement of Defence, and, subject to Rule "
        "18.01's stated exceptions, what delivery periods run after service of "
        "the claim?",
        (FORMS, RULES),
        (
            "provision.ontario-civil-form.18a-2007-07-01",
            "provision.rules-18.01",
        ),
        "The catalogue supplies the current Form 18A download while Rule 18.01 "
        "supplies the Ontario, Canada/US, and elsewhere delivery periods.",
    ),
    _case(
        "form-rule-counterclaim-existing-parties",
        "form_rule",
        "comparison",
        "What current form is used for a counterclaim against parties to the main "
        "action only, and what kinds of claims may a defendant assert by "
        "counterclaim under Rule 27.01?",
        (FORMS, RULES),
        (
            "provision.ontario-civil-form.27a-2007-07-01",
            "provision.rules-27.01",
        ),
        "Form 27A identifies the existing-party form and Rule 27.01 states the "
        "counterclaim scope.",
    ),
    _case(
        "form-rule-crossclaim-scope",
        "form_rule",
        "comparison",
        "Which current form is the Crossclaim, and when does Rule 28.01 permit a "
        "defendant to crossclaim against a co-defendant?",
        (FORMS, RULES),
        (
            "provision.ontario-civil-form.28a-2007-07-01",
            "provision.rules-28.01",
        ),
        "The form catalogue identifies Form 28A and Rule 28.01 states the "
        "co-defendant claim categories.",
    ),
    _case(
        "form-rule-third-party-scope",
        "form_rule",
        "comparison",
        "Which current form is the Third Party Claim, and what claims against a "
        "non-party can be brought under Rule 29.01?",
        (FORMS, RULES),
        (
            "provision.ontario-civil-form.29a-2007-07-01",
            "provision.rules-29.01",
        ),
        "Form 29A supplies the prescribed record and Rule 29.01 supplies the "
        "permitted third-party claim categories.",
    ),
    _case(
        "form-rule-jury-notice-timing",
        "form_rule",
        "multi_part",
        "What is the current Jury Notice form, and by when does Rule 47.01 allow "
        "it to be delivered?",
        (FORMS, RULES),
        (
            "provision.ontario-civil-form.47a-2007-07-01",
            "provision.rules-47.01",
        ),
        "The catalogue identifies Form 47A and Rule 47.01 supplies the close-of-"
        "pleadings timing and statutory limitation.",
    ),
    _case(
        "form-rule-default-judgment-requisition",
        "form_rule",
        "multi_part",
        "Which current form is the Requisition for Default Judgment, and what "
        "does Rule 19.04 require before a registrar signs default judgment?",
        (FORMS, RULES),
        (
            "provision.ontario-civil-form.19d-2007-07-01",
            "provision.rules-19.04",
        ),
        "Form 19D is the downloadable requisition and Rule 19.04 supplies its "
        "registrar route and required statements.",
    ),
    _case(
        "form-rule-offer-timing",
        "form_rule",
        "multi_part",
        "Which current form is an Offer to Settle, and how does Rule 49.03 treat "
        "an offer made less than seven days before the hearing?",
        (FORMS, RULES),
        (
            "provision.ontario-civil-form.49a-2007-07-01",
            "provision.rules-49.03",
        ),
        "The catalogue supplies Form 49A and Rule 49.03 supplies the timing limit "
        "on Rule 49.10 costs consequences.",
    ),
    _case(
        "form-rule-costs-assessment-notice",
        "form_rule",
        "list",
        "Which current form starts an assessment of costs for a party entitled "
        "to costs, and what filing and service steps does Rule 58.03 require?",
        (FORMS, RULES),
        (
            "provision.ontario-civil-form.58a-2020-09-01",
            "provision.rules-58.03",
        ),
        "The Form 58A catalogue row and Rule 58.03 independently supply the form "
        "and assessment-initiation steps.",
    ),
    # Prescribed form plus its regulated court fee.
    _case(
        "form-fee-statement-defence",
        "form_fee",
        "list",
        "Which current form is the Statement of Defence, and what filing fee "
        "applies when the same party did not first file a Notice of Intent to "
        "Defend?",
        (FORMS, FEES),
        (
            "provision.ontario-civil-form.18a-2007-07-01",
            "provision.oreg-293-92-section-1-1-paragraph-3-subparagraph-ii",
        ),
        "The form row identifies Form 18A and the fee regulation supplies the "
        "conditional defence filing fee.",
    ),
    _case(
        "form-fee-counterclaim-new-party",
        "form_fee",
        "multi_part",
        "Which current counterclaim form adds a person not already a party, and "
        "what fee is prescribed when that defence and counterclaim is issued?",
        (FORMS, FEES),
        (
            "provision.ontario-civil-form.27b-2007-07-01",
            "provision.oreg-293-92-section-1-1-paragraph-1-subparagraph-iii",
        ),
        "Form 27B supplies the new-party counterclaim record and the regulation "
        "supplies the issuance fee.",
    ),
    _case(
        "form-fee-third-party-claim",
        "form_fee",
        "list",
        "Which current form is the Third Party Claim, and what fee is prescribed "
        "for issuing a third or subsequent party claim?",
        (FORMS, FEES),
        (
            "provision.ontario-civil-form.29a-2007-07-01",
            "provision.oreg-293-92-section-1-1-paragraph-1-subparagraph-ii",
        ),
        "The catalogue identifies Form 29A and the regulation supplies the "
        "issuance fee for third or subsequent party claims.",
    ),
    _case(
        "form-fee-jury-notice",
        "form_fee",
        "list",
        "Which current form is the Jury Notice, and what fee is prescribed for "
        "filing a jury notice in a civil proceeding?",
        (FORMS, FEES),
        (
            "provision.ontario-civil-form.47a-2007-07-01",
            "provision.oreg-293-92-section-1-1-paragraph-3-subparagraph-xiv",
        ),
        "The catalogue and fee regulation separately supply the current jury "
        "notice and its filing fee.",
    ),
    _case(
        "form-fee-default-requisition",
        "form_fee",
        "list",
        "Which current form is the Requisition for Default Judgment, and what "
        "fee is prescribed for filing that requisition?",
        (FORMS, FEES),
        (
            "provision.ontario-civil-form.19d-2007-07-01",
            "provision.oreg-293-92-section-1-1-paragraph-3-subparagraph-viii",
        ),
        "The form catalogue and regulation answer the form and fee parts.",
    ),
    _case(
        "form-fee-costs-assessment-appointment",
        "form_fee",
        "multi_part",
        "Which current form is the Notice of Appointment for Assessment of "
        "Costs, and what fee is prescribed when that notice is signed?",
        (FORMS, FEES),
        (
            "provision.ontario-civil-form.58a-2020-09-01",
            "provision.oreg-293-92-section-1-1-paragraph-2-subparagraph-iii",
        ),
        "The catalogue identifies Form 58A and the regulation supplies the "
        "signing fee.",
    ),
    _case(
        "form-fee-writ-seizure-sale",
        "form_fee",
        "list",
        "Which current form is the Writ of Seizure and Sale, and what fee is "
        "prescribed for issuing a writ of execution?",
        (FORMS, FEES),
        (
            "provision.ontario-civil-form.60a-2025-05-01",
            "provision.oreg-293-92-section-1-1-paragraph-1-subparagraph-vii",
        ),
        "Form 60A is the listed writ and the regulation supplies the writ-of-"
        "execution issuance fee.",
    ),
    _case(
        "form-fee-notice-appearance",
        "form_fee",
        "list",
        "Which current form is the Notice of Appearance, and what fee is "
        "prescribed for filing one?",
        (FORMS, FEES),
        (
            "provision.ontario-civil-form.38a-2007-07-01",
            "provision.oreg-293-92-section-1-1-paragraph-3-subparagraph-iii",
        ),
        "The catalogue identifies Form 38A and the regulation supplies its "
        "filing fee.",
    ),
    # Filing guidance plus a fee or fee-waiver source.
    _case(
        "filing-fee-outside-third-party",
        "filing_fee_waiver",
        "multi_part",
        "Outside Toronto, which online service provides automatic filing and "
        "issuance for a third party claim, what confirmation follows submission, "
        "and what issuance fee applies?",
        (FILING, FEES),
        (
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-civil-claims-online",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-after-you-submit-after-you-submit-a-docu-a2332c1c74",
            "provision.oreg-293-92-section-1-1-paragraph-1-subparagraph-ii",
        ),
        "The filing page supplies the Civil Claims Online route and confirmation; "
        "the regulation supplies the third-party-claim fee.",
        relevant_provision_ids=(
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-civil-claims-online",
            "provision.rules-4.05.1",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-after-you-submit-after-you-submit-a-docu-a2332c1c74",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-after-you-submit-if-your-documents-are-accepted",
            "provision.oreg-293-92-section-1-1-paragraph-1-subparagraph-ii",
        ),
    ),
    _case(
        "filing-fee-outside-defence",
        "filing_fee_waiver",
        "multi_part",
        "Outside Toronto, which Rule 4.05.1 online service accepts a Statement of "
        "Defence, when is it considered filed, and what fee applies if no Notice "
        "of Intent to Defend was filed?",
        (FILING, RULES, FEES),
        (
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-civil-claims-online",
            "provision.rules-4.05.1",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-after-you-submit-after-you-submit-a-docu-a2332c1c74",
            "provision.oreg-293-92-section-1-1-paragraph-3-subparagraph-ii",
        ),
        "The filing page and Rule 4.05.1 establish the Civil Claims Online route, "
        "the after-submission section supplies filing time, and the regulation "
        "supplies the conditional defence fee.",
    ),
    _case(
        "filing-fee-outside-jury-notice",
        "filing_fee_waiver",
        "multi_part",
        "Outside Toronto, which service and Rule 4.05.1 route accept a Jury "
        "Notice, and what fee is prescribed for filing it?",
        (FILING, RULES, FEES),
        (
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-civil-claims-online",
            "provision.rules-4.05.1",
            "provision.oreg-293-92-section-1-1-paragraph-3-subparagraph-xiv",
        ),
        "The filing page and Rule 4.05.1 establish the Civil Claims Online route "
        "and the regulation supplies the jury-notice fee.",
    ),
    _case(
        "filing-fee-toronto-motion",
        "filing_fee_waiver",
        "multi_part",
        "For a Toronto civil case, assuming no listed urgent or near-deadline "
        "exclusion applies, which portal is required for a Notice of Motion and "
        "what fee applies when the notice is filed?",
        (FILING, FEES),
        (
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region",
            "provision.oreg-293-92-section-1-1-paragraph-3-subparagraph-iv",
        ),
        "The Toronto filing page supplies the required portal and the regulation "
        "supplies the notice-of-motion fee.",
        relevant_provision_ids=(
            "provision.ontario-civil-online-filing-toronto-route-and-status",
            "provision.ontario-civil-online-filing-time-sensitive-exclusion",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region",
            "provision.rules-4.05.2.1",
            "provision.scj-toronto-pd-civil-1-to-7-electronic-filing",
            "provision.oreg-293-92-section-1-1-paragraph-3-subparagraph-iv",
        ),
    ),
    _case(
        "filing-fee-toronto-trial-record",
        "filing_fee_waiver",
        "comparison",
        "For a Toronto civil case, assuming no listed urgent or near-deadline "
        "exclusion applies, where is a trial record submitted online and what "
        "fee applies the first time it is filed?",
        (FILING, FEES),
        (
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region",
            "provision.oreg-293-92-section-1-1-paragraph-3-subparagraph-ix",
        ),
        "The filing page supplies OCPP and the fee regulation supplies the first-"
        "filing trial-record amount.",
        relevant_provision_ids=(
            "provision.ontario-civil-online-filing.section.overview",
            "provision.ontario-civil-online-filing-time-sensitive-exclusion",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region",
            "provision.oreg-293-92-section-1-1-paragraph-3-subparagraph-ix",
        ),
    ),
    _case(
        "filing-fee-toronto-default-rejection",
        "filing_fee_waiver",
        "comparison",
        "If a Toronto online Requisition for Default Judgment is rejected, what "
        "happens to the card charge and correction route, and what filing fee "
        "would apply to the requisition?",
        (FILING, FEES),
        (
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-after-you-submit-if-your-documents-are-rejected",
            "provision.oreg-293-92-section-1-1-paragraph-3-subparagraph-viii",
        ),
        "The rejection section supplies payment and resubmission treatment; the "
        "regulation supplies the requisition fee.",
        relevant_provision_ids=(
            "provision.ontario-civil-online-filing-toronto-route-and-status",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-after-you-submit",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-after-you-submit-if-your-documents-are-rejected",
            "provision.oreg-293-92-section-1-1-paragraph-3-subparagraph-viii",
        ),
    ),
    _case(
        "filing-waiver-eligibility-and-limits",
        "filing_fee_waiver",
        "comparison",
        "When the Toronto filing page points a person to a fee waiver, who may "
        "request one and which kinds of charges does the waiver page say cannot "
        "be waived?",
        (FILING, FEE_WAIVER),
        (
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-how-to-file-online-fees",
            "provision.ontario-court-fee-waiver.section.who-can-ask-for-a-fee-waiver",
            "provision.ontario-court-fee-waiver.section.fees-that-cannot-be-waived",
        ),
        "The filing page identifies the waiver route while two waiver-guide "
        "sections supply eligibility and excluded charges.",
        relevant_provision_ids=(
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-how-to-file-online-fees",
            "provision.ontario-court-fee-waiver.section.overview",
            "provision.ontario-court-fee-waiver.section.who-can-ask-for-a-fee-waiver",
            "provision.ontario-court-fee-waiver.section.fees-that-cannot-be-waived",
        ),
    ),
    _case(
        "filing-waiver-outside-form-and-oath",
        "filing_fee_waiver",
        "comparison",
        "Outside Toronto, which filing service must be used when seeking a fee "
        "waiver, which waiver forms does the guidance distinguish by circumstance, "
        "and what oath or affirmation step follows?",
        (FILING, FEE_WAIVER),
        (
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-fee-waiver-notice",
            "provision.ontario-court-fee-waiver.section.how-to-apply-step-1-get-the-correct-form",
            "provision.ontario-court-fee-waiver.section.how-to-apply-step-3-swear-or-affirm-your-form",
        ),
        "The filing page supplies the portal restriction and the waiver guide "
        "supplies the form and sworn-or-affirmed step.",
        relevant_provision_ids=(
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-fee-waiver-notice",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-civil-submissions-online",
            "provision.ontario-court-fee-waiver-online-route",
            "provision.ontario-court-fee-waiver.section.how-to-apply-step-1-get-the-correct-form",
            "provision.ontario-court-fee-waiver.section.how-to-apply-step-3-swear-or-affirm-your-form",
            "provision.ontario-court-fee-waiver.section.how-to-apply-step-4-submit-your-request-submit-online",
        ),
    ),
    # Event-specific contact directory plus the separate Calendly directory.
    _case(
        "directory-calendly-brampton-judge-motion",
        "directory_calendly",
        "list",
        "For a Brampton regular civil motion under one hour before a judge, what "
        "trial-office contact and official Calendly listing are published?",
        (SCHEDULING, CALENDLY),
        (
            "provision.ontario-civil-scheduling.scj-locations-brampton-regular-motions",
            "provision.ontario-civil-calendly.central-west-region-brampton-civil-regular-motions-less-than-1-hour-before-a-judge",
        ),
        "The scheduling directory supplies the trial-office contact and the "
        "Calendly directory supplies the event-specific booking row.",
    ),
    _case(
        "directory-calendly-milton-pretrial",
        "directory_calendly",
        "list",
        "For a Milton civil pre-trial, what scheduling contact and official "
        "Calendly listing are published?",
        (SCHEDULING, CALENDLY),
        (
            "provision.ontario-civil-scheduling.scj-locations-milton-cvpts",
            "provision.ontario-civil-calendly.central-west-region-milton-civil-pre-trial",
        ),
        "The CVPT directory row and Calendly pre-trial row supply separate contact "
        "and booking information.",
    ),
    _case(
        "directory-calendly-guelph-motion",
        "directory_calendly",
        "list",
        "For a Guelph regular civil motion under one hour, what scheduling email "
        "and Calendly listing are published?",
        (SCHEDULING, CALENDLY),
        (
            "provision.ontario-civil-scheduling.scj-locations-guelph-regular-motions",
            "provision.ontario-civil-calendly.central-west-region-guelph-civil-regular-motions-less-than-1-hour",
        ),
        "The two official directories separately supply the location email and "
        "booking row.",
    ),
    _case(
        "directory-calendly-guelph-pretrial",
        "directory_calendly",
        "list",
        "For a Guelph civil pre-trial, what CVPT contact and official Calendly "
        "listing are published?",
        (SCHEDULING, CALENDLY),
        (
            "provision.ontario-civil-scheduling.scj-locations-guelph-cvpts",
            "provision.ontario-civil-calendly.central-west-region-guelph-civil-pre-trial",
        ),
        "The scheduling and Calendly directories supply the two requested records.",
    ),
    _case(
        "directory-calendly-orangeville-motion",
        "directory_calendly",
        "list",
        "For an Orangeville regular civil motion under one hour, what trial-office "
        "contact and Calendly listing are published?",
        (SCHEDULING, CALENDLY),
        (
            "provision.ontario-civil-scheduling.scj-locations-orangeville-regular-motions",
            "provision.ontario-civil-calendly.central-west-region-orangeville-civil-regular-motions-less-than-1-hour",
        ),
        "The scheduling row supplies the contact and the Calendly row supplies the "
        "booking link.",
    ),
    _case(
        "directory-calendly-owen-sound-motion",
        "directory_calendly",
        "comparison",
        "For an Owen Sound regular civil motion under one hour, which contact is "
        "listed by the scheduling directory and which combined Owen Sound and "
        "Walkerton Calendly row supplies the booking link?",
        (SCHEDULING, CALENDLY),
        (
            "provision.ontario-civil-scheduling.scj-locations-owen-sound-regular-motions",
            "provision.ontario-civil-calendly.central-west-region-owen-sound-and-walkerton-civil-regular-motions-less-than-1-hour",
        ),
        "The contact is location-specific while the booking directory combines "
        "Owen Sound and Walkerton.",
    ),
    _case(
        "directory-calendly-walkerton-pretrial",
        "directory_calendly",
        "comparison",
        "For a Walkerton civil pre-trial, which contact is listed by the scheduling "
        "directory and which combined Owen Sound and Walkerton Calendly row "
        "supplies the booking link?",
        (SCHEDULING, CALENDLY),
        (
            "provision.ontario-civil-scheduling.scj-locations-walkerton-cvpts",
            "provision.ontario-civil-calendly.central-west-region-owen-sound-and-walkerton-civil-pre-trial",
        ),
        "The scheduling directory is location-specific and the Calendly directory "
        "uses a combined event row.",
    ),
    _case(
        "directory-calendly-ottawa-short-motion",
        "directory_calendly",
        "comparison",
        "For an Ottawa civil short motion of two hours or less, what scheduling "
        "contact and Calendly listing are published?",
        (SCHEDULING, CALENDLY),
        (
            "provision.ontario-civil-scheduling.scj-locations-ottawa-short-motions-2hrs-and-under-calendly",
            "provision.ontario-civil-calendly.east-region-ottawa-civil-short-motions",
        ),
        "The event-specific scheduling row supplies contact details and the "
        "Calendly directory supplies the official booking record.",
        relevant_provision_ids=(
            "provision.ontario-civil-scheduling.scj-locations-ottawa-short-motions-2hrs-and-under-calendly",
            "provision.ontario-civil-scheduling.scj-locations-ottawa-associate-judges-a-short-motions-b-civil-pre-trials-c-case-conferenc-2772ee2565",
            "provision.ontario-civil-calendly.east-region-ottawa-civil-short-motions",
        ),
    ),
    # Regional direction plus a province-wide direction or Rule.
    _case(
        "regional-central-east-opposed-pretrial",
        "regional_overlay",
        "multi_part",
        "When Central East parties cannot agree on a civil pre-trial date, what "
        "regional request and response route applies, and what trial-relative "
        "window does Rule 50.02 ordinarily set?",
        (CENTRAL_EAST_PD, RULES),
        (
            "provision.scj-central-east-pd-117-to-121",
            "provision.rules-50.02",
        ),
        "The regional direction supplies the opposed email route and Rule 50.02 "
        "supplies the ordinary 30-to-120-day scheduling window.",
    ),
    _case(
        "regional-toronto-written-mode-discretion",
        "regional_overlay",
        "comparison",
        "Which Toronto judge motions or applications are presumptively heard in "
        "writing, and what province-wide factors preserve the court's discretion "
        "to choose another hearing mode?",
        (TORONTO_PD, PROVINCIAL_PD),
        (
            "provision.scj-toronto-pd-civil-25-written-judge-matters",
            "provision.scj-civil-pd-55",
        ),
        "The Toronto direction supplies the written categories and the provincial "
        "direction supplies the limiting mode-discretion factors.",
    ),
    _case(
        "regional-northwest-pretrial-window",
        "regional_overlay",
        "multi_part",
        "What expert-readiness, certificate, and Running List requirements apply "
        "to a Northwest civil pre-trial, and what ordinary scheduling window does "
        "Rule 50.02 provide?",
        (NORTHWEST_PD, RULES),
        (
            "provision.scj-northwest-pd-23-to-24-pretrial-readiness-window",
            "provision.rules-50.02",
        ),
        "The Northwest direction supplies readiness and Running List details while "
        "Rule 50.02 supplies the shared scheduling framework.",
    ),
    _case(
        "regional-central-east-long-motion-package",
        "regional_overlay",
        "list",
        "For a Central East long motion or application, list the regional "
        "confirmation deadline, factum timing, and compendium requirement, and "
        "the provincial factum page cap and leave exception.",
        (CENTRAL_EAST_PD, PROVINCIAL_PD),
        (
            "provision.scj-central-east-pd-85-to-87",
            "provision.scj-central-east-pd-91-to-94",
            "provision.scj-central-east-pd-95",
            "provision.scj-civil-pd-41",
        ),
        "Three regional sections supply distinct preparation duties and the "
        "provincial direction supplies the page cap and leave route.",
    ),
    _case(
        "regional-central-east-mode-and-objection",
        "regional_overlay",
        "comparison",
        "What presumptive hearing modes does the Central East direction assign to "
        "civil events, what provincial factors may change a default, and how does "
        "Rule 1.08 handle a proposed mode and objection?",
        (CENTRAL_EAST_PD, PROVINCIAL_PD, RULES),
        (
            "provision.scj-central-east-pd-2-civil",
            "provision.scj-civil-pd-55",
            "provision.rules-1.08",
        ),
        "The regional table, provincial discretion factors, and Rule 1.08 objection "
        "mechanism answer separate parts of the mode question.",
    ),
    _case(
        "regional-central-south-mode-and-objection",
        "regional_overlay",
        "comparison",
        "What presumptive hearing modes does the Central South direction assign to "
        "civil events, what provincial factors may change a default, and how does "
        "Rule 1.08 handle a proposed mode and objection?",
        (CENTRAL_SOUTH_PD, PROVINCIAL_PD, RULES),
        (
            "provision.scj-central-south-pd-1-civil",
            "provision.scj-civil-pd-55",
            "provision.rules-1.08",
        ),
        "The regional table, provincial discretion factors, and Rule 1.08 supply "
        "three distinct layers of the attendance-mode framework.",
    ),
    _case(
        "regional-east-mode-and-objection",
        "regional_overlay",
        "comparison",
        "What presumptive hearing modes does the East Region direction assign to "
        "civil events, what provincial factors may change a default, and how does "
        "Rule 1.08 handle a proposed mode and objection?",
        (EAST_PD, PROVINCIAL_PD, RULES),
        (
            "provision.scj-east-pd-civil-mode-table",
            "provision.scj-civil-pd-55",
            "provision.rules-1.08",
        ),
        "The East table, provincial discretion factors, and Rule 1.08 each supply "
        "a necessary layer of the requested framework.",
    ),
    _case(
        "regional-east-ottawa-mediation-routes",
        "regional_overlay",
        "multi_part",
        "How does the East Region direction distinguish the mediation route for "
        "an Ottawa non-estate civil action from an Ottawa estate proceeding, and "
        "what Rules provide the non-estate exclusions and exemption and the "
        "estate exemption power?",
        (EAST_PD, RULES),
        (
            "provision.scj-east-pd-36-to-37-mediation-scope",
            "provision.rules-24.1.04",
            "provision.rules-24.1.05",
            "provision.rules-75.1.04",
        ),
        "The regional direction selects the two Rule families; Rules 24.1.04, "
        "24.1.05, and 75.1.04 supply the requested limits and exemption powers.",
    ),
    # Case Center guide plus a governing Rule or practice direction.
    _case(
        "guide-direction-orders-release",
        "guide_rule_direction",
        "list",
        "When an order or endorsement from a Case Center hearing is released, "
        "what does the provincial direction say about delivery and how does the "
        "Case Center guide say it can be downloaded?",
        (CASE_CENTER, PROVINCIAL_PD),
        (
            "provision.ontario-scj-case-center.accessing-your-case-access-orders-endorsements-and-judgments-directly-through-case-center",
            "provision.scj-civil-pd-39",
        ),
        "The provincial direction supplies the orders-bundle release rule and the "
        "guide supplies the access and download steps.",
    ),
    _case(
        "guide-directions-document-naming",
        "guide_rule_direction",
        "list",
        "What does the Case Center upload guide require for document names, and "
        "which filename fields are specified by the provincial civil direction?",
        (CASE_CENTER, PROVINCIAL_PD),
        (
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-uploading-a-document-to-case-center",
            "provision.scj-civil-pd-27",
        ),
        "The guide points users to the protocol while the provincial direction "
        "supplies the concrete filename fields.",
    ),
    _case(
        "guide-rule-compendium-page-references",
        "guide_rule_direction",
        "comparison",
        "How does Case Center apply page numbers before and after upload, and what "
        "do Rule 4.05.3 and the provincial direction require in a civil "
        "compendium's document and page references?",
        (CASE_CENTER, RULES, PROVINCIAL_PD),
        (
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-applying-page-numbers-to-your-documents-prior-to-upload",
            "provision.rules-4.05.3",
            "provision.scj-civil-pd-28-compendium-and-exhibits",
        ),
        "The guide explains generated pagination, while the Rule and provincial "
        "direction supply compendium content and locator requirements.",
        relevant_provision_ids=(
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-applying-page-numbers-to-your-documents-prior-to-upload",
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-creating-a-compendium-or-index-of-key-documents-listing-f53600fe4f",
            "provision.rules-4.05.3",
            "provision.scj-civil-pd-28-compendium-and-exhibits",
        ),
    ),
    _case(
        "guide-rule-proposed-trial-exhibits",
        "guide_rule_direction",
        "comparison",
        "How should proposed trial exhibits be organized in Case Center, and what "
        "do Rule 4.05.3 and the provincial direction say about their format and "
        "separate upload for electronic exhibit stamps?",
        (CASE_CENTER, RULES, PROVINCIAL_PD),
        (
            "provision.ontario-scj-case-center.requirements-for-uploading-document-proposed-to-become-an-exhibit-at-trial",
            "provision.rules-4.05.3",
            "provision.scj-civil-pd-28-compendium-and-exhibits",
        ),
        "The guide supplies trial-bundle organization, the Rule supplies accepted "
        "formats, and the direction supplies the separate-upload rationale.",
    ),
    _case(
        "guide-direction-long-document-upload",
        "guide_rule_direction",
        "list",
        "What workaround does the Case Center guide give for a document longer "
        "than 500 pages, and what outside-Toronto page-cap, master-bundle, and "
        "no-deletion controls does the provincial direction impose?",
        (CASE_CENTER, PROVINCIAL_PD),
        (
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-uploading-a-document-longer-than-500-pages",
            "provision.scj-civil-pd-22",
            "provision.scj-civil-pd-29-to-31",
        ),
        "The guide supplies the volume workaround and the provincial provisions "
        "supply the outside-Toronto controls that qualify it.",
    ),
    _case(
        "guide-rule-toronto-case-center-uploads",
        "guide_rule_direction",
        "comparison",
        "For a Toronto civil case, who uploads filed documents to Case Center, "
        "which materials remain party uploads, and what no-deletion rule applies?",
        (CASE_CENTER, RULES, TORONTO_PD),
        (
            "provision.ontario-scj-case-center.case-center-overview",
            "provision.rules-4.05.3",
            "provision.scj-toronto-pd-7-to-9-case-center-controls",
        ),
        "The guide supplies the general no-deletion context, Rule 4.05.3 assigns "
        "Toronto filed-document uploads to the registrar, and the Toronto "
        "direction identifies remaining party uploads.",
        relevant_provision_ids=(
            "provision.ontario-scj-case-center.case-center-overview",
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-overview",
            "provision.ontario-scj-case-center.requirements-for-uploading-file-documents-first-upload-to-case-center-second",
            "provision.rules-4.05.3",
            "provision.scj-toronto-pd-7-to-9-case-center-controls",
        ),
    ),
    _case(
        "guide-rule-case-center-bundles",
        "guide_rule_direction",
        "list",
        "Which Case Center bundles does the guide describe, which outside-Toronto "
        "bundle receives pleadings, orders, and hearing documents, and which "
        "documents does Rule 4.05.3 require a party to provide?",
        (CASE_CENTER, PROVINCIAL_PD, RULES),
        (
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-overview",
            "provision.scj-civil-pd-28-bundle-placement",
            "provision.rules-4.05.3",
        ),
        "The guide identifies the bundle structure, the provincial direction "
        "supplies outside-Toronto placement, and the Rule supplies upload scope.",
        relevant_provision_ids=(
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-overview",
            "provision.ontario-scj-case-center.how-to-use-case-center-effectively-during-your-appearance-navigating-bundles-and-documents",
            "provision.scj-civil-pd-28-bundle-placement",
            "provision.rules-4.05.3",
        ),
    ),
    _case(
        "guide-rule-draft-orders",
        "guide_rule_direction",
        "comparison",
        "What file format does the Case Center guide require for a draft order, "
        "what outside-Toronto PDF, bookmark, and Word instructions apply, and "
        "what does Rule 59.03 require for approval and issuance of a draft order?",
        (CASE_CENTER, PROVINCIAL_PD, RULES),
        (
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-uploading-draft-orders-and-forms-with-fillable-fields-in-01842dbfa4",
            "provision.scj-civil-pd-33",
            "provision.scj-civil-pd-34",
            "provision.rules-59.03",
        ),
        "The guide and provincial direction supply file-format controls while "
        "Rule 59.03 supplies the approval, form, and issuance-request route.",
        relevant_provision_ids=(
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-uploading-draft-orders-and-forms-with-fillable-fields-in-01842dbfa4",
            "provision.rules-4.05.3",
            "provision.scj-civil-pd-33",
            "provision.scj-civil-pd-34",
            "provision.rules-59.03",
        ),
    ),
)
