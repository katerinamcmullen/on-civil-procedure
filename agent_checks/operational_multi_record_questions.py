from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

MULTI_RECORD_CORPUS_VERSION = "operational-multi-record-development-v1"
MULTI_RECORD_REVIEWED_ON = "2026-08-19"

SourceFamily = Literal[
    "forms",
    "scheduling",
    "calendly",
    "filing",
    "case_center",
    "fees",
]
QueryForm = Literal["list", "comparison", "multi_part"]


@dataclass(frozen=True, slots=True)
class MultiRecordQuestion:
    scenario_id: str
    source_family: SourceFamily
    authority_id: str
    query_form: QueryForm
    question: str
    required_provision_ids: tuple[str, ...]
    relevant_provision_ids: tuple[str, ...]
    rationale: str
    reviewed_on: str = MULTI_RECORD_REVIEWED_ON


def _case(
    scenario_id: str,
    source_family: SourceFamily,
    authority_id: str,
    query_form: QueryForm,
    question: str,
    provision_ids: tuple[str, ...],
    rationale: str,
    *,
    relevant_provision_ids: tuple[str, ...] | None = None,
) -> MultiRecordQuestion:
    return MultiRecordQuestion(
        scenario_id=scenario_id,
        source_family=source_family,
        authority_id=authority_id,
        query_form=query_form,
        question=question,
        required_provision_ids=provision_ids,
        relevant_provision_ids=relevant_provision_ids or provision_ids,
        rationale=rationale,
    )


FORMS_AUTHORITY = "authority.ontario-rules-civil-forms-catalog"
SCHEDULING_AUTHORITY = "authority.ontario-scj-civil-scheduling-directory"
CALENDLY_AUTHORITY = "authority.ontario-scj-civil-estates-calendly-directory"
FILING_AUTHORITY = "authority.ontario-civil-online-filing-guidance"
CASE_CENTER_AUTHORITY = "authority.ontario-scj-case-center-guidance"
FEES_AUTHORITY = "authority.oreg-293-92-superior-court-fees"


SAME_SOURCE_MULTI_RECORD_QUESTIONS = (
    # Forms: related prescribed records that a user would ordinarily look up together.
    _case(
        "forms-admissions-request-response",
        "forms",
        FORMS_AUTHORITY,
        "list",
        "Which current catalogue forms are the Request to Admit and the Response "
        "to Request to Admit, and what downloads are listed for each?",
        (
            "provision.ontario-civil-form.51a-2007-07-01",
            "provision.ontario-civil-form.51b-2007-07-01",
        ),
        "Both catalogue rows are needed to identify the paired request and response "
        "forms, their versions, and downloads.",
    ),
    _case(
        "forms-counterclaim-party-scope",
        "forms",
        FORMS_AUTHORITY,
        "comparison",
        "How do the current counterclaim forms differ when the counterclaim is "
        "only against existing parties versus also against someone not already a "
        "party, and what downloads are available?",
        (
            "provision.ontario-civil-form.27a-2007-07-01",
            "provision.ontario-civil-form.27b-2007-07-01",
        ),
        "The two catalogue rows distinguish the party scope of Forms 27A and 27B.",
    ),
    _case(
        "forms-written-discovery-question-answer",
        "forms",
        FORMS_AUTHORITY,
        "multi_part",
        "For a written examination for discovery, which current form contains the "
        "questions, which contains the answers, and what official downloads does "
        "each row provide?",
        (
            "provision.ontario-civil-form.35a-2007-07-01",
            "provision.ontario-civil-form.35b-2021-02-01",
        ),
        "Answering both roles and download requests requires the 35A and 35B rows.",
    ),
    _case(
        "forms-lawyer-status-notices",
        "forms",
        FORMS_AUTHORITY,
        "list",
        "Which current forms cover a change of lawyer, appointment of a lawyer, "
        "and a party's intention to act in person, and what downloads are listed?",
        (
            "provision.ontario-civil-form.15a-2007-07-01",
            "provision.ontario-civil-form.15b-2007-07-01",
            "provision.ontario-civil-form.15c-2021-02-01",
        ),
        "The three Form 15 catalogue rows cover distinct changes in representation.",
    ),
    _case(
        "forms-service-abroad-package",
        "forms",
        FORMS_AUTHORITY,
        "comparison",
        "What are the distinct current forms for requesting service abroad, "
        "summarizing the document to be served, and giving a notice and summary, "
        "and which downloads accompany each?",
        (
            "provision.ontario-civil-form.17a-2005-11-01",
            "provision.ontario-civil-form.17b-2005-11-01",
            "provision.ontario-civil-form.17c-2005-11-01",
        ),
        "Each requested service-abroad document has its own Form 17 catalogue row.",
    ),
    _case(
        "forms-rule23-exit-election",
        "forms",
        FORMS_AUTHORITY,
        "multi_part",
        "Which current forms are used for a notice of discontinuance, an election "
        "to continue a counterclaim, and withdrawal of a defence, and what official "
        "downloads are listed for each?",
        (
            "provision.ontario-civil-form.23a-2007-07-01",
            "provision.ontario-civil-form.23b-2007-07-01",
            "provision.ontario-civil-form.23c-2007-07-01",
        ),
        "The question deliberately spans all three separately listed Form 23 rows.",
    ),
    _case(
        "forms-mediation-sequence",
        "forms",
        FORMS_AUTHORITY,
        "list",
        "List the current forms for naming a mediator and session date, notice by "
        "an assigned mediator, a statement of issues, and a certificate of "
        "non-compliance, with the downloads for each.",
        (
            "provision.ontario-civil-form.24-1a-2021-02-01",
            "provision.ontario-civil-form.24-1b-2021-05-03",
            "provision.ontario-civil-form.24-1c-2021-02-01",
            "provision.ontario-civil-form.24-1d-2021-02-01",
        ),
        "All four prescribed mediation records are independently listed in the "
        "catalogue.",
    ),
    _case(
        "forms-settlement-family",
        "forms",
        FORMS_AUTHORITY,
        "comparison",
        "How do the current forms for an offer to settle, withdrawal, acceptance, "
        "an offer to contribute, and terms of a partial settlement differ, and "
        "what downloads are available for each?",
        (
            "provision.ontario-civil-form.49a-2007-07-01",
            "provision.ontario-civil-form.49b-2007-07-01",
            "provision.ontario-civil-form.49c-2007-07-01",
            "provision.ontario-civil-form.49d-2007-07-01",
            "provision.ontario-civil-form.49e-2025-03-01",
        ),
        "The five requested settlement functions correspond to five distinct "
        "catalogue rows.",
    ),
    # Scheduling: event-specific contacts within one courthouse or city.
    _case(
        "scheduling-ottawa-short-long-motions",
        "scheduling",
        SCHEDULING_AUTHORITY,
        "list",
        "Which Superior Court scheduling contacts are listed in Ottawa for a "
        "short motion of two hours or less and for a long motion over two hours?",
        (
            "provision.ontario-civil-scheduling.scj-locations-ottawa-short-motions-2hrs-and-under-calendly",
            "provision.ontario-civil-scheduling.scj-locations-ottawa-long-motions-over-2-hrs",
        ),
        "The directory publishes separate Ottawa rows for the two duration bands.",
    ),
    _case(
        "scheduling-london-pretrial-trial",
        "scheduling",
        SCHEDULING_AUTHORITY,
        "comparison",
        "Does the London directory use the same contact for civil pre-trials and "
        "trials, or does it publish separate scheduling details for them?",
        (
            "provision.ontario-civil-scheduling.scj-locations-london-pretrials",
            "provision.ontario-civil-scheduling.scj-locations-london-trials",
        ),
        "Both event rows are required to compare their published contact details.",
    ),
    _case(
        "scheduling-windsor-assignment-case-management",
        "scheduling",
        SCHEDULING_AUTHORITY,
        "multi_part",
        "For Windsor, what contact is listed for Assignment Court and what contact "
        "is listed for a case conference or case-management event?",
        (
            "provision.ontario-civil-scheduling.scj-locations-windsor-assignment-court",
            "provision.ontario-civil-scheduling.scj-locations-windsor-case-conf-case-management",
        ),
        "The two requested events have distinct Windsor directory entries.",
    ),
    _case(
        "scheduling-kingston-motion-pretrial",
        "scheduling",
        SCHEDULING_AUTHORITY,
        "list",
        "List the Kingston scheduling contacts for short motions, long motions, "
        "and civil pre-trials.",
        (
            "provision.ontario-civil-scheduling.scj-locations-kingston-short-motions",
            "provision.ontario-civil-scheduling.scj-locations-kingston-long-motions",
            "provision.ontario-civil-scheduling.scj-locations-kingston-cvpts",
        ),
        "Each Kingston event has its own event-specific directory row.",
    ),
    _case(
        "scheduling-oshawa-motion-routes",
        "scheduling",
        SCHEDULING_AUTHORITY,
        "comparison",
        "How do Oshawa's listed contacts differ for a regular short motion, a "
        "summary-judgment motion over one hour, and CER Triage Court for long "
        "motions or trials?",
        (
            "provision.ontario-civil-scheduling.scj-locations-oshawa-short-regular-motions",
            "provision.ontario-civil-scheduling.scj-locations-oshawa-summary-judgment-motions-over-1-hour",
            "provision.ontario-civil-scheduling.scj-locations-oshawa-cer-triage-court-long-motions-trials-etc",
        ),
        "The three motion routes are separately identified in the Oshawa directory.",
    ),
    _case(
        "scheduling-thunder-bay-motion-pretrial",
        "scheduling",
        SCHEDULING_AUTHORITY,
        "multi_part",
        "In Thunder Bay, where does the directory send a short-motion scheduling "
        "request, a long-motion request, and a pre-trial request?",
        (
            "provision.ontario-civil-scheduling.scj-locations-thunderbay-short-motions",
            "provision.ontario-civil-scheduling.scj-locations-thunderbay-long-motions",
            "provision.ontario-civil-scheduling.scj-locations-thunderbay-pre-trials",
        ),
        "The requested event types occupy three separate Thunder Bay rows.",
    ),
    _case(
        "scheduling-ottawa-trial-management",
        "scheduling",
        SCHEDULING_AUTHORITY,
        "list",
        "What Ottawa contacts are listed for civil pre-trials, trials, Trial "
        "Management Court, and case conferences or case management?",
        (
            "provision.ontario-civil-scheduling.scj-locations-ottawa-cvpts",
            "provision.ontario-civil-scheduling.scj-locations-ottawa-trials",
            "provision.ontario-civil-scheduling.scj-locations-ottawa-trial-management-court",
            "provision.ontario-civil-scheduling.scj-locations-ottawa-case-conf-case-management",
        ),
        "Four event-specific Ottawa rows are needed to return the requested contacts.",
        relevant_provision_ids=(
            "provision.ontario-civil-scheduling.scj-locations-ottawa-cvpts",
            "provision.ontario-civil-scheduling.scj-locations-ottawa-trials",
            "provision.ontario-civil-scheduling.scj-locations-ottawa-trial-management-court",
            "provision.ontario-civil-scheduling.scj-locations-ottawa-case-conf-case-management",
            "provision.ontario-civil-scheduling.scj-locations-ottawa-associate-judges-a-short-motions-b-civil-pre-trials-c-case-conferenc-2772ee2565",
        ),
    ),
    _case(
        "scheduling-windsor-civil-events",
        "scheduling",
        SCHEDULING_AUTHORITY,
        "comparison",
        "Compare the Windsor scheduling details for regular or long motions, case "
        "conferences or case management, civil pre-trials, trials, and Assignment "
        "Court.",
        (
            "provision.ontario-civil-scheduling.scj-locations-windsor-regular-long-motions",
            "provision.ontario-civil-scheduling.scj-locations-windsor-case-conf-case-management",
            "provision.ontario-civil-scheduling.scj-locations-windsor-pretrials",
            "provision.ontario-civil-scheduling.scj-locations-windsor-trials",
            "provision.ontario-civil-scheduling.scj-locations-windsor-assignment-court",
        ),
        "The directory treats all five Windsor events as separate contact rows.",
    ),
    # Calendly: links grouped by region, location, or event family.
    _case(
        "calendly-central-east-regional-routes",
        "calendly",
        CALENDLY_AUTHORITY,
        "list",
        "Which official Calendly links does the Central East Region list for civil "
        "pre-trials and for administrative dismissals or Triage Court?",
        (
            "provision.ontario-civil-calendly.central-east-region-regional-civil-pre-trials",
            "provision.ontario-civil-calendly.central-east-region-regional-civil-administrative-dismissals-and-triage-court",
        ),
        "The directory provides two regional links for the two named event classes.",
    ),
    _case(
        "calendly-guelph-motion-pretrial",
        "calendly",
        CALENDLY_AUTHORITY,
        "comparison",
        "Does Guelph use the same Calendly link for a regular civil motion under an "
        "hour and a civil pre-trial, or separate links?",
        (
            "provision.ontario-civil-calendly.central-west-region-guelph-civil-regular-motions-less-than-1-hour",
            "provision.ontario-civil-calendly.central-west-region-guelph-civil-pre-trial",
        ),
        "Both Guelph rows are required to compare the event-specific links.",
    ),
    _case(
        "calendly-owen-sound-walkerton-events",
        "calendly",
        CALENDLY_AUTHORITY,
        "multi_part",
        "For Owen Sound and Walkerton, what Calendly route is listed for a regular "
        "civil motion under one hour and what route is listed for a civil pre-trial?",
        (
            "provision.ontario-civil-calendly.central-west-region-owen-sound-and-walkerton-civil-regular-motions-less-than-1-hour",
            "provision.ontario-civil-calendly.central-west-region-owen-sound-and-walkerton-civil-pre-trial",
        ),
        "The paired regional locations have distinct motion and pre-trial rows.",
    ),
    _case(
        "calendly-toronto-trial-scheduling-courts",
        "calendly",
        CALENDLY_AUTHORITY,
        "list",
        "List the official Toronto Calendly routes for Civil Practice Court, To Be "
        "Spoken To or Short Trial Scheduling Court, and Long Trial Scheduling Court.",
        (
            "provision.ontario-civil-calendly.toronto-toronto-civil-civil-practice-court",
            "provision.ontario-civil-calendly.toronto-toronto-civil-to-be-spoken-to-court-short-trial-scheduling-court",
            "provision.ontario-civil-calendly.toronto-toronto-civil-long-trial-scheduling-court",
        ),
        "The directory lists three different scheduling-court links.",
    ),
    _case(
        "calendly-central-west-regular-motions",
        "calendly",
        CALENDLY_AUTHORITY,
        "comparison",
        "Compare the regular-motion-under-one-hour Calendly links for Orangeville, "
        "Guelph, and Owen Sound or Walkerton.",
        (
            "provision.ontario-civil-calendly.central-west-region-orangeville-civil-regular-motions-less-than-1-hour",
            "provision.ontario-civil-calendly.central-west-region-guelph-civil-regular-motions-less-than-1-hour",
            "provision.ontario-civil-calendly.central-west-region-owen-sound-and-walkerton-civil-regular-motions-less-than-1-hour",
        ),
        "Three location-specific rows answer the same-event comparison.",
    ),
    _case(
        "calendly-toronto-conference-construction",
        "calendly",
        CALENDLY_AUTHORITY,
        "multi_part",
        "In Toronto, which Calendly links are listed for a case conference before a "
        "judge, a construction-lien short motion before an associate judge, and a "
        "first construction-lien trial-management conference?",
        (
            "provision.ontario-civil-calendly.toronto-toronto-civil-case-conference-before-a-judge",
            "provision.ontario-civil-calendly.toronto-toronto-civil-construction-lien-short-motions-properly-before-an-associate-judge",
            "provision.ontario-civil-calendly.toronto-toronto-civil-construction-lien-first-trial-management-conferences",
        ),
        "Each named Toronto event has a separate Calendly directory row.",
    ),
    _case(
        "calendly-central-west-pretrials",
        "calendly",
        CALENDLY_AUTHORITY,
        "list",
        "What civil pre-trial Calendly links are listed for Milton, Orangeville, "
        "Guelph, and Owen Sound or Walkerton?",
        (
            "provision.ontario-civil-calendly.central-west-region-milton-civil-pre-trial",
            "provision.ontario-civil-calendly.central-west-region-orangeville-civil-pre-trial",
            "provision.ontario-civil-calendly.central-west-region-guelph-civil-pre-trial",
            "provision.ontario-civil-calendly.central-west-region-owen-sound-and-walkerton-civil-pre-trial",
        ),
        "The four location rows are the complete requested Central West set.",
    ),
    _case(
        "calendly-central-west-five-event-routes",
        "calendly",
        CALENDLY_AUTHORITY,
        "comparison",
        "Compare the Calendly routes for regular motions under one hour and "
        "pre-trials in Orangeville and Guelph, plus regular motions under one "
        "hour in Owen Sound or Walkerton.",
        (
            "provision.ontario-civil-calendly.central-west-region-orangeville-civil-regular-motions-less-than-1-hour",
            "provision.ontario-civil-calendly.central-west-region-orangeville-civil-pre-trial",
            "provision.ontario-civil-calendly.central-west-region-guelph-civil-regular-motions-less-than-1-hour",
            "provision.ontario-civil-calendly.central-west-region-guelph-civil-pre-trial",
            "provision.ontario-civil-calendly.central-west-region-owen-sound-and-walkerton-civil-regular-motions-less-than-1-hour",
        ),
        "Five location-and-event rows are necessary for the requested comparison.",
    ),
    # Filing guidance: related sections of the same official workflow page.
    _case(
        "filing-toronto-preparation-fees",
        "filing",
        FILING_AUTHORITY,
        "list",
        "According to Ontario's civil online-filing guidance, before a Toronto "
        "OCPP submission, what account, payment, and file information should be "
        "ready, and what does it say about fees and fee waivers?",
        (
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-how-to-file-online-before-you-submit",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-how-to-file-online-fees",
        ),
        "The preparation checklist and fee guidance are separate Toronto sections.",
    ),
    _case(
        "filing-session-retention-compare",
        "filing",
        FILING_AUTHORITY,
        "comparison",
        "According to Ontario's civil online-filing guidance, how do Toronto and "
        "outside-Toronto sessions differ in inactivity limits, saved drafts, and "
        "access to submitted documents?",
        (
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-file-your-documents",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-file-your-documents",
        ),
        "The two regional file-your-documents sections state different session and "
        "retention rules.",
    ),
    _case(
        "filing-outside-claims-fee-waiver",
        "filing",
        FILING_AUTHORITY,
        "multi_part",
        "According to Ontario's civil online-filing guidance, what may go through "
        "Civil Claims Online outside Toronto, and what route and selections apply "
        "if the filer has or requests a fee waiver?",
        (
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-civil-claims-online",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-fee-waiver-notice",
        ),
        "The Civil Claims Online cross-reference and fee-waiver exception are "
        "stated in separate sections.",
    ),
    _case(
        "filing-toronto-route-acceptance-support",
        "filing",
        FILING_AUTHORITY,
        "list",
        "According to Ontario's civil online-filing guidance, which portal is "
        "required for Toronto civil cases, what status and email follow acceptance, "
        "and where should portal-support questions go?",
        (
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-after-you-submit-if-your-documents-are-accepted",
            "provision.ontario-civil-online-filing.section.contact-us",
        ),
        "The Toronto route, accepted-status branch, and support directory are "
        "separate sections.",
        relevant_provision_ids=(
            "provision.ontario-civil-online-filing.section.overview",
            "provision.ontario-civil-online-filing-toronto-route-and-status",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-after-you-submit-if-your-documents-are-accepted",
            "provision.ontario-civil-online-filing.section.contact-us",
        ),
    ),
    _case(
        "filing-outside-claims-waiver-timing",
        "filing",
        FILING_AUTHORITY,
        "comparison",
        "According to Ontario's civil online-filing guidance, compare the ordinary "
        "Civil Claims Online route outside Toronto, the fee-waiver route, and the "
        "filing-time and issued-document information after submission.",
        (
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-civil-claims-online",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-fee-waiver-notice",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-after-you-submit-after-you-submit-a-docu-a2332c1c74",
        ),
        "The ordinary route, waiver exception, and Civil Claims outcome are stated "
        "in separate sections.",
    ),
    _case(
        "filing-outside-preparation-workflow",
        "filing",
        FILING_AUTHORITY,
        "multi_part",
        "According to Ontario's civil online-filing guidance, what files and account "
        "details should be ready outside Toronto, how are fees handled, and what "
        "session or draft limits apply?",
        (
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-how-to-file-online-before-you-submit",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-how-to-file-online-fees",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-file-your-documents",
        ),
        "Three consecutive outside-Toronto sections answer preparation, fees, and "
        "session handling.",
        relevant_provision_ids=(
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-how-to-file-online-before-you-submit",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-how-to-file-online-fees",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-file-your-documents",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-fee-waiver-notice",
        ),
    ),
    _case(
        "filing-toronto-submission-pack",
        "filing",
        FILING_AUTHORITY,
        "list",
        "According to Ontario's civil online-filing guidance, identify Toronto's "
        "required portal and urgent exclusions, the pre-submission checklist, fee "
        "guidance, and session and public-access warnings.",
        (
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-how-to-file-online-before-you-submit",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-how-to-file-online-fees",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-file-your-documents",
        ),
        "The requested Toronto workflow spans four separate headings on the page.",
        relevant_provision_ids=(
            "provision.ontario-civil-online-filing.section.overview",
            "provision.ontario-civil-online-filing-toronto-route-and-status",
            "provision.ontario-civil-online-filing-time-sensitive-exclusion",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-how-to-file-online-before-you-submit",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-how-to-file-online-fees",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-file-your-documents",
        ),
    ),
    _case(
        "filing-rejection-and-support-compare",
        "filing",
        FILING_AUTHORITY,
        "comparison",
        "According to Ontario's civil online-filing guidance, compare Toronto OCPP "
        "and outside-Toronto Civil Submissions Online after submission and rejection, "
        "including correction and portal support.",
        (
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-after-you-submit",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-after-you-submit-if-your-documents-are-rejected",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-after-you-submit-after-you-submit-a-docu-0b328512bd",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-after-you-submit-if-your-documents-are-rejected",
            "provision.ontario-civil-online-filing.section.contact-us",
        ),
        "Two submission sections, two rejection branches, and the support section "
        "are necessary for the full comparison.",
        relevant_provision_ids=(
            "provision.ontario-civil-online-filing-toronto-route-and-status",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-after-you-submit",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-toronto-region-after-you-submit-if-your-documents-are-rejected",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-after-you-submit-after-you-submit-a-docu-0b328512bd",
            "provision.ontario-civil-online-filing.section.documents-you-can-file-online-outside-of-toronto-after-you-submit-if-your-documents-are-rejected",
            "provision.ontario-civil-online-filing.section.contact-us",
        ),
    ),
    # Case Center: one-page tasks whose instructions are split across subheadings.
    _case(
        "case-center-support-resources",
        "case_center",
        CASE_CENTER_AUTHORITY,
        "comparison",
        "How do the court's direct Case Center support options differ from the "
        "outside training and system resources listed on the same page?",
        (
            "provision.ontario-scj-case-center.case-center-contact-information-for-case-center-support",
            "provision.ontario-scj-case-center.case-center-other-case-center-resources",
        ),
        "The court's direct support and external resources appear in separate rows.",
    ),
    _case(
        "case-center-invite-remove-access",
        "case_center",
        CASE_CENTER_AUTHORITY,
        "comparison",
        "How does Case Center handle inviting another lawyer, assistant, or third "
        "party compared with removing a lawyer's access after counsel changes?",
        (
            "provision.ontario-scj-case-center.accessing-your-case-inviting-other-lawyers-legal-assistants-or-third-parties-to-a-case-an-62dbba7dce",
            "provision.ontario-scj-case-center.accessing-your-case-removing-case-access-for-counsel",
        ),
        "The access-addition and access-removal instructions are distinct sections.",
        relevant_provision_ids=(
            "provision.ontario-scj-case-center.accessing-your-case-overview",
            "provision.ontario-scj-case-center.accessing-your-case-inviting-other-lawyers-legal-assistants-or-third-parties-to-a-case-an-62dbba7dce",
            "provision.ontario-scj-case-center.accessing-your-case-removing-case-access-for-counsel",
        ),
    ),
    _case(
        "case-center-filed-versus-exhibit",
        "case_center",
        CASE_CENTER_AUTHORITY,
        "multi_part",
        "According to the Case Center guide, when must a document be filed before "
        "upload, and what different instruction applies to a proposed trial exhibit?",
        (
            "provision.ontario-scj-case-center.requirements-for-uploading-file-documents-first-upload-to-case-center-second",
            "provision.ontario-scj-case-center.requirements-for-uploading-document-proposed-to-become-an-exhibit-at-trial",
        ),
        "The guide separates ordinary filed documents from proposed trial exhibits.",
        relevant_provision_ids=(
            "provision.ontario-scj-case-center.case-center-overview",
            "provision.ontario-scj-case-center.requirements-for-uploading-file-documents-first-upload-to-case-center-second",
            "provision.ontario-scj-case-center.requirements-for-uploading-document-proposed-to-become-an-exhibit-at-trial",
        ),
    ),
    _case(
        "case-center-document-navigation-tools",
        "case_center",
        CASE_CENTER_AUTHORITY,
        "list",
        "What does the Case Center guide say about bookmarks and hyperlinks, links "
        "between separate documents, and a compendium or key-document index?",
        (
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-bookmarks-and-hyperlinks-in-case-center",
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-hyperlinking-separate-documents-within-the-same-bundle-t-2d9fb067a7",
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-creating-a-compendium-or-index-of-key-documents-listing-f53600fe4f",
        ),
        "Three separate subheadings address the requested navigation tools.",
        relevant_provision_ids=(
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-bookmarks-and-hyperlinks-in-case-center",
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-hyperlinking-separate-documents-within-the-same-bundle-t-2d9fb067a7",
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-creating-a-compendium-or-index-of-key-documents-listing-f53600fe4f",
            "provision.ontario-scj-case-center.how-to-use-case-center-effectively-during-your-appearance-viewing-your-documents-in-case-center",
        ),
    ),
    _case(
        "case-center-special-file-types",
        "case_center",
        CASE_CENTER_AUTHORITY,
        "comparison",
        "How do Case Center's instructions differ for videos, draft orders or "
        "fillable forms, and a document longer than 500 pages?",
        (
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-uploading-a-video-to-case-center",
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-uploading-draft-orders-and-forms-with-fillable-fields-in-01842dbfa4",
            "provision.ontario-scj-case-center.how-to-organize-upload-documents-uploading-a-document-longer-than-500-pages",
        ),
        "Each special file type has an independent instruction record.",
    ),
    _case(
        "case-center-virtual-hearing-access",
        "case_center",
        CASE_CENTER_AUTHORITY,
        "multi_part",
        "Where are virtual-hearing details found in Case Center, what options does "
        "counsel have for giving a client access to the link, and what should be "
        "done in Case Center on the hearing day?",
        (
            "provision.ontario-scj-case-center.how-to-use-case-center-effectively-during-your-appearance-accessing-virtual-hearing-details",
            "provision.ontario-scj-case-center.how-to-use-case-center-effectively-during-your-appearance-counsel-share-the-virtual-heari-79434dc9a1",
            "provision.ontario-scj-case-center.how-to-use-case-center-effectively-during-your-appearance-accessing-case-center-on-the-da-c59bb6cde7",
        ),
        "The three hearing-access actions are documented under separate subheadings.",
    ),
    _case(
        "case-center-on-screen-navigation",
        "case_center",
        CASE_CENTER_AUTHORITY,
        "list",
        "List the Case Center instructions for viewing documents, navigating bundles, "
        "returning to a previously viewed page, and displaying more than one document.",
        (
            "provision.ontario-scj-case-center.how-to-use-case-center-effectively-during-your-appearance-viewing-your-documents-in-case-center",
            "provision.ontario-scj-case-center.how-to-use-case-center-effectively-during-your-appearance-navigating-bundles-and-documents",
            "provision.ontario-scj-case-center.how-to-use-case-center-effectively-during-your-appearance-return-to-previously-viewed-pag-01f93c0185",
            "provision.ontario-scj-case-center.how-to-use-case-center-effectively-during-your-appearance-view-more-than-one-case-center-f6711e2737",
        ),
        "Four separate guide entries supply the four requested screen actions.",
    ),
    _case(
        "case-center-access-lifecycle",
        "case_center",
        CASE_CENTER_AUTHORITY,
        "list",
        "What does Case Center say about change alerts, inviting a participant, "
        "removing former counsel, getting a later-hearing bundle, and receiving "
        "orders or endorsements?",
        (
            "provision.ontario-scj-case-center.accessing-your-case-accessing-documents-in-case-center",
            "provision.ontario-scj-case-center.accessing-your-case-inviting-other-lawyers-legal-assistants-or-third-parties-to-a-case-an-62dbba7dce",
            "provision.ontario-scj-case-center.accessing-your-case-removing-case-access-for-counsel",
            "provision.ontario-scj-case-center.accessing-your-case-access-to-subsequent-hearings-in-case-center",
            "provision.ontario-scj-case-center.accessing-your-case-access-orders-endorsements-and-judgments-directly-through-case-center",
        ),
        "Five access-lifecycle subheadings are needed for the complete answer.",
        relevant_provision_ids=(
            "provision.ontario-scj-case-center.accessing-your-case-overview",
            "provision.ontario-scj-case-center.accessing-your-case-accessing-documents-in-case-center",
            "provision.ontario-scj-case-center.accessing-your-case-inviting-other-lawyers-legal-assistants-or-third-parties-to-a-case-an-62dbba7dce",
            "provision.ontario-scj-case-center.accessing-your-case-removing-case-access-for-counsel",
            "provision.ontario-scj-case-center.accessing-your-case-access-to-subsequent-hearings-in-case-center",
            "provision.ontario-scj-case-center.accessing-your-case-access-orders-endorsements-and-judgments-directly-through-case-center",
        ),
    ),
    # Fees: grouped line items from the accepted regulation, not fee calculations.
    _case(
        "fees-originating-third-party-issuance",
        "fees",
        FEES_AUTHORITY,
        "list",
        "What fees does O. Reg. 293/92 prescribe for issuing an ordinary statement "
        "of claim, notice of action, or notice of application and for issuing a "
        "third or subsequent party claim?",
        (
            "provision.oreg-293-92-1-1-1-i",
            "provision.oreg-293-92-section-1-1-paragraph-1-subparagraph-ii",
        ),
        "The two issuance categories occupy separate fee line items.",
    ),
    _case(
        "fees-file-inspection-users",
        "fees",
        FEES_AUTHORITY,
        "comparison",
        "How do the court-file inspection fees differ for a person with a Ministry "
        "bulk-inspection agreement and another person who is not a solicitor or "
        "party?",
        (
            "provision.oreg-293-92-section-1-1-paragraph-8-subparagraph-i",
            "provision.oreg-293-92-section-1-1-paragraph-8-subparagraph-ii",
        ),
        "The regulation assigns the two classes of user separate amounts.",
    ),
    _case(
        "fees-digital-recording-days",
        "fees",
        FEES_AUTHORITY,
        "multi_part",
        "For an available digital court-hearing recording on CD, what is the fee "
        "for a single day and what additional-day fee applies when requested at the "
        "same time?",
        (
            "provision.oreg-293-92-section-1-1-paragraph-11-subparagraph-i",
            "provision.oreg-293-92-section-1-1-paragraph-11-subparagraph-ii",
        ),
        "Both subparagraphs are needed to state the first-day and added-day charges.",
    ),
    _case(
        "fees-estate-objection-notice-deposit",
        "fees",
        FEES_AUTHORITY,
        "list",
        "List the estate-matter fees for a notice of objection to accounts, a "
        "request for notice of commencement, and depositing a will or codicil for "
        "safekeeping.",
        (
            "provision.oreg-293-92-section-2-1-paragraph-3",
            "provision.oreg-293-92-section-2-1-paragraph-6",
            "provision.oreg-293-92-section-2-1-paragraph-7",
        ),
        "The three requested estate services are separate paragraphs in section 2.",
    ),
    _case(
        "fees-assessment-order-signing",
        "fees",
        FEES_AUTHORITY,
        "comparison",
        "Compare the prescribed signing fees for an order directing a reference, "
        "a Solicitors Act assessment order obtained by a client, and one obtained "
        "by a solicitor.",
        (
            "provision.oreg-293-92-section-1-1-paragraph-2-subparagraph-i",
            "provision.oreg-293-92-section-1-1-paragraph-2-subparagraph-ii-item-a",
            "provision.oreg-293-92-section-1-1-paragraph-2-subparagraph-ii-item-b",
        ),
        "Three separately priced signing events must be retrieved for the comparison.",
    ),
    _case(
        "fees-expedited-transcript",
        "fees",
        FEES_AUTHORITY,
        "multi_part",
        "What base per-page fee applies to the first examination transcript, and "
        "what additional per-page fees apply when it is required within five "
        "working days or within two working days?",
        (
            "provision.oreg-293-92-section-5-1-paragraph-4-subparagraph-i",
            "provision.oreg-293-92-section-5-3-opening-words",
            "provision.oreg-293-92-section-5-4-opening-words",
        ),
        "The ordinary transcript price and two expedited surcharges are stated in "
        "three provisions.",
    ),
    _case(
        "fees-repair-storage-lien",
        "fees",
        FEES_AUTHORITY,
        "list",
        "Under O. Reg. 293/92, list the fees in a Repair and Storage Liens Act "
        "application for filing the application, filing an objection, issuing a "
        "certificate, and issuing a writ of seizure.",
        (
            "provision.oreg-293-92-section-4-1-paragraph-1",
            "provision.oreg-293-92-section-4-1-paragraph-2",
            "provision.oreg-293-92-section-4-1-paragraph-3",
            "provision.oreg-293-92-section-4-1-paragraph-4",
        ),
        "Section 4 assigns each of the four requested events its own fee line.",
    ),
    _case(
        "fees-official-examiner-components",
        "fees",
        FEES_AUTHORITY,
        "comparison",
        "Compare the official-examiner charges for an appointment, facilities, a "
        "reporter's attendance, handling an invoice, and travel for attendance "
        "outside the examiner's place of business.",
        (
            "provision.oreg-293-92-section-5-1-paragraph-1",
            "provision.oreg-293-92-section-5-1-paragraph-2",
            "provision.oreg-293-92-section-5-1-paragraph-3",
            "provision.oreg-293-92-section-5-1-paragraph-5",
            "provision.oreg-293-92-section-5-2-opening-words",
        ),
        "Five distinct section 5 components are needed to answer the comparison.",
    ),
)
