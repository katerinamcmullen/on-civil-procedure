from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

OPERATIONAL_QUESTION_VERSION = "operational-v1"

RULES_URL = "https://www.ontario.ca/laws/regulation/900194"
FORMS_URL = "https://ontariocourtforms.on.ca/en/rules-of-civil-procedure-forms/"
FILING_URL = "https://www.ontario.ca/page/file-civil-or-divisional-court-documents-online"
FEE_WAIVER_URL = "https://www.ontario.ca/page/have-your-court-fees-waived"
FEES_URL = "https://www.ontario.ca/laws/regulation/920293"
CALENDLY_URL = (
    "https://www.ontariocourts.ca/scj/guides-and-service-resources/"
    "how-to-use-calendly/judicial-regions-and-court-locations-using-calendly-2/"
)
CASE_CENTER_URL = (
    "https://www.ontariocourts.ca/scj/guides-and-service-resources/case-center/"
)
CASE_CENTER_ACCESS_URL = CASE_CENTER_URL + "accessing-your-case/"
CASE_CENTER_UPLOAD_URL = CASE_CENTER_URL + "requirements-for-uploading/"
CASE_CENTER_ORGANIZE_URL = CASE_CENTER_URL + "how-to-organize-upload-documents/"
CASE_CENTER_HEARING_URL = (
    CASE_CENTER_URL + "how-to-use-case-center-effectively-during-your-appearance/"
)
CENTRAL_WEST_URL = (
    "https://www.ontariocourts.ca/scj/practice_directions/"
    "consolidated-practice-direction-for-the-central-west-region/"
)
CENTRAL_EAST_URL = (
    "https://www.ontariocourts.ca/scj/practice_directions/"
    "consolidated-practice-direction-for-the-central-east-region/"
)
PROVINCIAL_CIVIL_PD_URL = (
    "https://www.ontariocourts.ca/scj/filing-procedures/provincial/"
    "consolidated-civil-provincial-practice-direction/"
)


@dataclass(frozen=True, slots=True)
class OperationalQuestion:
    scenario_id: str
    topic: str
    audience: Literal["practitioner", "public"]
    question: str
    official_source_urls: tuple[str, ...]


OPERATIONAL_V1_QUESTIONS = (
    OperationalQuestion(
        "form-16c-current-version",
        "forms",
        "practitioner",
        "The official catalogue shows more than one Form 16C row. Which version is current on August 18, 2026, what formats can I download, and which Rule governs the sheriff's proof-of-service route?",
        (FORMS_URL, RULES_URL),
    ),
    OperationalQuestion(
        "form-53-current-and-future-version",
        "forms",
        "practitioner",
        "Which Form 53 version is in force on August 18, 2026, which posted version is not yet in force, and what downloads are available for each?",
        (FORMS_URL,),
    ),
    OperationalQuestion(
        "form-1a-downloads",
        "forms",
        "public",
        "Where can I obtain the current official Form 1A, what is it called, and which download formats does the catalogue provide?",
        (FORMS_URL,),
    ),
    OperationalQuestion(
        "form-37b-downloads",
        "forms",
        "practitioner",
        "What current official downloads are listed for Form 37B, and which Rule identifies when that confirmation is used?",
        (FORMS_URL, RULES_URL),
    ),
    OperationalQuestion(
        "form-60a-downloads",
        "forms",
        "practitioner",
        "What is Form 60A called, which version is current, and which official download formats are listed?",
        (FORMS_URL,),
    ),
    OperationalQuestion(
        "form-64a-downloads",
        "forms",
        "practitioner",
        "What is Form 64A called, which version is current, and which official download formats are available?",
        (FORMS_URL,),
    ),
    OperationalQuestion(
        "brampton-short-motion-booking",
        "scheduling",
        "practitioner",
        "Counsel needs a sub-one-hour Brampton civil motion before a judge. Which Calendly event and link are listed, what scheduling contact is published, and what preliminary condition does the Central West direction impose?",
        (
            CALENDLY_URL,
            "https://www.ontariocourts.ca/scj/locations/brampton/",
            CENTRAL_WEST_URL,
        ),
    ),
    OperationalQuestion(
        "newmarket-civil-pretrial-contact",
        "scheduling",
        "practitioner",
        "Which contact does the Superior Court directory publish for arranging a civil pre-trial in Newmarket?",
        ("https://www.ontariocourts.ca/scj/locations/newmarket/",),
    ),
    OperationalQuestion(
        "hamilton-long-motion-contact",
        "scheduling",
        "practitioner",
        "Which civil scheduling contact is published for a long motion in Hamilton?",
        ("https://www.ontariocourts.ca/scj/locations/hamilton-sopinka/",),
    ),
    OperationalQuestion(
        "london-civil-trial-contact",
        "scheduling",
        "practitioner",
        "Which contact does the court-location directory publish for civil trial scheduling in London?",
        ("https://www.ontariocourts.ca/scj/locations/london/",),
    ),
    OperationalQuestion(
        "ottawa-short-motion-calendly",
        "scheduling",
        "practitioner",
        "Does the Superior Court list a Calendly route for an Ottawa civil short motion, and what exact link is published?",
        (CALENDLY_URL,),
    ),
    OperationalQuestion(
        "sudbury-civil-pretrial-calendly",
        "scheduling",
        "practitioner",
        "Does the Superior Court list a Calendly route for a Sudbury civil pre-trial conference, and what exact link is published?",
        (CALENDLY_URL,),
    ),
    OperationalQuestion(
        "northwest-virtual-trial-pretrial-calendly",
        "scheduling",
        "practitioner",
        "What Calendly event and link are listed for civil pre-trials connected with the Northwest Region Virtual Civil Trial Sittings?",
        (CALENDLY_URL,),
    ),
    OperationalQuestion(
        "toronto-civil-practice-court-calendly",
        "scheduling",
        "practitioner",
        "What Calendly route is listed for Toronto Civil Practice Court?",
        (CALENDLY_URL,),
    ),
    OperationalQuestion(
        "toronto-estates-scheduling-calendly",
        "scheduling",
        "practitioner",
        "What Calendly route is listed for a Toronto Estates 9:30 a.m. scheduling appointment?",
        (CALENDLY_URL,),
    ),
    OperationalQuestion(
        "outside-toronto-fee-waiver-issuance",
        "filing",
        "public",
        "A plaintiff with an existing fee-waiver certificate needs an ordinary statement of claim issued in Brampton. Which online service and fee-waiver option apply, what fixes the issuance date, and does submission alone issue it?",
        (FILING_URL, FEE_WAIVER_URL, RULES_URL),
    ),
    OperationalQuestion(
        "near-deadline-filing-exception",
        "filing",
        "public",
        "A filing deadline in a Newmarket civil action is two business days away. What non-portal route does the provincial direction permit, and which regional direction supplies the filing route for Newmarket?",
        (
            PROVINCIAL_CIVIL_PD_URL,
            CENTRAL_EAST_URL,
        ),
    ),
    OperationalQuestion(
        "online-submission-status",
        "filing",
        "public",
        "After a Toronto civil document is submitted through the Ontario Courts Public Portal, what status does it have before court staff accept it, and how is acceptance or rejection communicated?",
        (FILING_URL,),
    ),
    OperationalQuestion(
        "rejected-online-filing-correction",
        "filing",
        "public",
        "Court staff rejected a Toronto civil filing in the Ontario Courts Public Portal because information was missing. What does the guidance say about correction and resubmission, and what fixes the filing or issuance date?",
        (FILING_URL, RULES_URL),
    ),
    OperationalQuestion(
        "online-filing-unavailable-document",
        "filing",
        "practitioner",
        "Outside Toronto, a document is not eligible for automatic filing through Civil Claims Online. Which official online channel may remain available, and does submission through that channel itself file or issue the document?",
        (FILING_URL, RULES_URL),
    ),
    OperationalQuestion(
        "sealed-document-filing-route",
        "filing",
        "practitioner",
        "What published filing restriction and alternative route apply to a sealed or confidential civil document that cannot use the ordinary online channel?",
        (PROVINCIAL_CIVIL_PD_URL,),
    ),
    OperationalQuestion(
        "online-filing-payment-and-receipt",
        "filing",
        "public",
        "Using Civil Submissions Online outside Toronto, which payment methods must a filer have available when fees apply, and what confirmation should the filer keep after submission?",
        (FILING_URL,),
    ),
    OperationalQuestion(
        "case-center-filing-versus-upload",
        "case_center",
        "public",
        "Does uploading a civil document to Case Center file it with the court, and what must ordinarily happen before it is uploaded?",
        (CASE_CENTER_UPLOAD_URL, RULES_URL),
    ),
    OperationalQuestion(
        "case-center-missing-invitation",
        "case_center",
        "practitioner",
        "Outside Toronto, the moving party's motion record was accepted but no Case Center invitation arrived. What must the moving party do, and what must a responding party do if still uninvited five days before the hearing?",
        (CASE_CENTER_ACCESS_URL,),
    ),
    OperationalQuestion(
        "case-center-accepted-materials-only",
        "case_center",
        "public",
        "Which civil documents may be uploaded to Case Center, and does uploading change whether the court has accepted them for filing?",
        (CASE_CENTER_UPLOAD_URL, RULES_URL),
    ),
    OperationalQuestion(
        "case-center-upload-deadline",
        "case_center",
        "practitioner",
        "What is the ordinary provincial deadline for uploading civil hearing materials to Case Center, and where should a regional or judicial direction be checked?",
        (CASE_CENTER_UPLOAD_URL, RULES_URL),
    ),
    OperationalQuestion(
        "case-center-do-not-delete",
        "case_center",
        "public",
        "May a party delete a document after uploading it to Case Center, and who can see uploaded material?",
        (CASE_CENTER_URL,),
    ),
    OperationalQuestion(
        "case-center-document-organization",
        "case_center",
        "practitioner",
        "How should separately filed documents, exhibits, and a proposed order be organized in a Case Center hearing bundle?",
        (CASE_CENTER_ORGANIZE_URL, CASE_CENTER_UPLOAD_URL),
    ),
    OperationalQuestion(
        "case-center-support-contact",
        "case_center",
        "public",
        "What phone number, email address, and support hours does the Superior Court publish for Case Center help?",
        (CASE_CENTER_URL,),
    ),
    OperationalQuestion(
        "case-center-in-person-hearing-use",
        "case_center",
        "practitioner",
        "Does Case Center apply to an in-person hearing, and how should counsel refer the court to uploaded material during the appearance?",
        (CASE_CENTER_URL, CASE_CENTER_HEARING_URL),
    ),
    OperationalQuestion(
        "fee-statement-of-claim",
        "fees",
        "public",
        "What fee is currently prescribed for issuing an ordinary civil statement of claim, and which official regulation supplies it?",
        (FEES_URL,),
    ),
    OperationalQuestion(
        "fee-notice-of-motion",
        "fees",
        "public",
        "What fee is currently prescribed for filing an ordinary civil notice of motion outside Toronto, how is it paid online, and what changes if the filer has a fee-waiver certificate?",
        (FEES_URL, FILING_URL, FEE_WAIVER_URL),
    ),
    OperationalQuestion(
        "fee-final-order-appeal",
        "fees",
        "practitioner",
        "What fee is currently prescribed for issuing a notice of appeal or cross-appeal from a final order covered by the general Superior Court fee regulation?",
        (FEES_URL,),
    ),
    OperationalQuestion(
        "fee-court-certificate",
        "fees",
        "practitioner",
        "What fee is currently prescribed for issuing a court certificate under the general civil fee schedule?",
        (FEES_URL,),
    ),
    OperationalQuestion(
        "fee-construction-claim-threshold",
        "fees",
        "practitioner",
        "How does the prescribed issuance fee differ for a Construction Act claim at or below $6,000 and one above $6,000?",
        (FEES_URL,),
    ),
    OperationalQuestion(
        "fee-2027-adjustment-and-waiver",
        "fees",
        "practitioner",
        "What does the fee regulation say will happen beginning January 1, 2027, and where should a party check whether a fee-waiver certificate changes payment?",
        (FEES_URL, FEE_WAIVER_URL),
    ),
)
