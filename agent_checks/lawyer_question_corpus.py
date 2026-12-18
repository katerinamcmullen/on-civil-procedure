from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class LawyerQuestion:
    case_id: str
    topic: str
    frequency: int
    prompts: tuple[str, str, str]


QUESTIONS = (
    LawyerQuestion(
        case_id="filing-toronto-route",
        topic="filing_and_case_center",
        frequency=6,
        prompts=(
            "I need an ordinary statement of claim issued in Toronto. It is not urgent or sealed and no accessibility accommodation is needed. Which portal should I use, what fixes the issuance date, and what happens if court staff reject it?",
            "Toronto ordinary statement claim issuance portal accepted date rejection correction",
            "Please retrieve the ordinary Toronto statement-of-claim issuance channel, the court-confirmed date rule, and the rejection-and-resubmission route.",
        ),
    ),
    LawyerQuestion(
        case_id="filing-submitted-versus-issued",
        topic="filing_and_case_center",
        frequency=6,
        prompts=(
            "I submitted a Toronto document through OCPP. Is it already filed or issued?",
            "OCPP submitted versus filed issued",
            "Can you confirm what submission means before court staff accept my OCPP document?",
        ),
    ),
    LawyerQuestion(
        case_id="filing-case-center-transfer",
        topic="filing_and_case_center",
        frequency=5,
        prompts=(
            "OCPP accepted my Toronto filing. Must I upload the same document to Case Center?",
            "accepted Toronto filing duplicate Case Center upload",
            "Please check who puts an accepted Toronto court filing into Case Center.",
        ),
    ),
    LawyerQuestion(
        case_id="forms-prescribed-use",
        topic="forms_format_and_fees",
        frequency=6,
        prompts=(
            "Must a document use the prescribed Rules form when one exists?",
            "prescribed form mandatory deviations",
            "Please find the rule about using and referring to prescribed court forms.",
        ),
    ),
    LawyerQuestion(
        case_id="forms-electronic-signature",
        topic="forms_format_and_fees",
        frequency=6,
        prompts=(
            "What document format and electronic-signature rules apply to a court document?",
            "court document format electronic signature",
            "Please send the Ontario rule for document format and electronic signatures.",
        ),
    ),
    LawyerQuestion(
        case_id="fees-statement-of-claim",
        topic="forms_format_and_fees",
        frequency=5,
        prompts=(
            "What is the current fee to issue an ordinary civil statement of claim?",
            "statement of claim issuance fee 243",
            "Please find the official source for the current ordinary statement-of-claim issuance fee.",
        ),
    ),
    LawyerQuestion(
        case_id="commencement-action-or-application",
        topic="commencement_and_pleadings",
        frequency=5,
        prompts=(
            "Is a Superior Court proceeding ordinarily brought by action, and when may it instead be commenced by application?",
            "proceeding ordinarily action statute Rules application",
            "Please retrieve the action default and the statute-or-Rules application route without choosing one for me.",
        ),
    ),
    LawyerQuestion(
        case_id="pleading-material-facts",
        topic="commencement_and_pleadings",
        frequency=5,
        prompts=(
            "What belongs in a pleading: material facts, evidence, or legal argument?",
            "pleading material facts evidence law",
            "Please find the rule on facts, evidence, law, and alternative pleading.",
        ),
    ),
    LawyerQuestion(
        case_id="pleading-amendment-leave",
        topic="commencement_and_pleadings",
        frequency=4,
        prompts=(
            "When may a party amend a pleading and when is leave required?",
            "amend pleading permission leave test",
            "Please retrieve the amendment route and the court's leave test.",
        ),
    ),
    LawyerQuestion(
        case_id="pleading-strike",
        topic="commencement_and_pleadings",
        frequency=4,
        prompts=(
            "What powers and limits govern a motion to strike a pleading under Rule 25.11?",
            "Rule 25.11 strike pleading powers limits evidence",
            "Please retrieve every Rule 25.11 ground, remedy, and evidentiary limit.",
        ),
    ),
    LawyerQuestion(
        case_id="service-business-recipient",
        topic="service",
        frequency=6,
        prompts=(
            "How is a corporation or other business recipient personally served?",
            "personal service corporation business recipient",
            "Please find the ordinary personal-service routes for business entities.",
        ),
    ),
    LawyerQuestion(
        case_id="service-mail-effective-date",
        topic="service",
        frequency=6,
        prompts=(
            "When is ordinary service by mail effective and when may filing occur?",
            "mail service effective date early filing",
            "Please retrieve the mail-service date rule and its filing qualification.",
        ),
    ),
    LawyerQuestion(
        case_id="service-proof",
        topic="service",
        frequency=6,
        prompts=(
            "How may service be proved by affidavit, lawyer, or sheriff, and which current prescribed form applies to each route?",
            "current proof of service forms affidavit lawyer sheriff",
            "Please retrieve the current prescribed forms and governing Rules for affidavit, lawyer, and sheriff proof of service.",
        ),
    ),
    LawyerQuestion(
        case_id="default-consequences",
        topic="default_and_judgment",
        frequency=4,
        prompts=(
            "What can and cannot a defendant do after being noted in default?",
            "noted in default admissions step bar consent",
            "Please retrieve the default restrictions, admissions, and consent route.",
        ),
    ),
    LawyerQuestion(
        case_id="default-registrar-requisition",
        topic="default_and_judgment",
        frequency=4,
        prompts=(
            "When may default judgment be obtained by requisition to the registrar?",
            "default judgment registrar requisition",
            "Please find the registrar's default-judgment route and decision.",
        ),
    ),
    LawyerQuestion(
        case_id="default-judge-motion",
        topic="default_and_judgment",
        frequency=4,
        prompts=(
            "What evidence and outcomes apply on a motion for default judgment?",
            "default judgment motion evidence outcomes",
            "Please retrieve the judge-motion route after default.",
        ),
    ),
    LawyerQuestion(
        case_id="default-set-aside",
        topic="default_and_judgment",
        frequency=4,
        prompts=(
            "Which Rules govern setting aside a noting in default and setting aside or varying a default judgment?",
            "set aside noting default vary default judgment Rules",
            "Please retrieve the distinct Rules routes to set aside a noting in default and to set aside or vary a default judgment.",
        ),
    ),
    LawyerQuestion(
        case_id="motion-notice-content",
        topic="motions_and_applications",
        frequency=5,
        prompts=(
            "What must a notice of motion state?",
            "notice of motion required content",
            "Please find the Rules requirements for the contents of a motion notice.",
        ),
    ),
    LawyerQuestion(
        case_id="motion-material-timing",
        topic="motions_and_applications",
        frequency=6,
        prompts=(
            "For an ordinary motion, when must motion materials be served and filed?",
            "motion materials service filing deadlines",
            "Please retrieve the ordinary motion-material timing rules and qualifications.",
        ),
    ),
    LawyerQuestion(
        case_id="application-record",
        topic="motions_and_applications",
        frequency=5,
        prompts=(
            "What belongs in an application record and what are the exceptions?",
            "application record contents exceptions",
            "Please find the application-record requirements and excluded routes.",
        ),
    ),
    LawyerQuestion(
        case_id="discovery-plan",
        topic="discovery",
        frequency=4,
        prompts=(
            "When is a discovery plan required and what must it address?",
            "discovery plan requirements",
            "Please retrieve the discovery-plan duty, timing, and required subjects.",
        ),
    ),
    LawyerQuestion(
        case_id="discovery-proportionality",
        topic="discovery",
        frequency=4,
        prompts=(
            "How do burden, cost, delay, and document volume affect discovery?",
            "discovery proportionality burden volume",
            "Please find the proportionality factors governing discovery scope.",
        ),
    ),
    LawyerQuestion(
        case_id="discovery-nonparty",
        topic="discovery",
        frequency=3,
        prompts=(
            "When may a non-party be examined for discovery with leave?",
            "nonparty examination discovery leave",
            "Please retrieve the non-party discovery test and limitations.",
        ),
    ),
    LawyerQuestion(
        case_id="discovery-affidavit-of-documents",
        topic="discovery",
        frequency=5,
        prompts=(
            "An individual party is preparing an affidavit of documents. Which current form applies, what must it contain, and is it served or filed?",
            "individual affidavit documents current form schedules privilege lawyer certificate served filed",
            "Please retrieve the individual-party affidavit-of-documents form and its contents, certificate, service, and filing treatment.",
        ),
    ),
    LawyerQuestion(
        case_id="discovery-answer-follow-up",
        topic="discovery",
        frequency=4,
        prompts=(
            "What happens when a discovery question is refused, taken under advisement, or made the subject of an undertaking?",
            "discovery refusal advisement undertaking 60 days",
            "Please retrieve the Rule 31.07 treatment of refusals, advisements, undertakings, and later answers.",
        ),
    ),
    LawyerQuestion(
        case_id="evidence-affidavit-form",
        topic="evidence_and_trial",
        frequency=4,
        prompts=(
            "Which official civil affidavit form applies, and what content and exhibit requirements govern it?",
            "official civil affidavit form content exhibit requirements",
            "Please retrieve the current affidavit form and the Rules governing its content and exhibits.",
        ),
    ),
    LawyerQuestion(
        case_id="evidence-expert-duty",
        topic="evidence_and_trial",
        frequency=4,
        prompts=(
            "I need an expert's acknowledgement for a report signed on August 17, 2026. Which posted Form 53 version is in force on that date, which later version must not yet be used, and which Rules govern the duty and acknowledgement?",
            "expert acknowledgement August 17 2026 current future Form 53 effective version duty",
            "Please identify the Form 53 version in force on August 17, 2026, the posted future-effective version, and the Rules governing the expert's duty and signed acknowledgement.",
        ),
    ),
    LawyerQuestion(
        case_id="evidence-expert-report",
        topic="evidence_and_trial",
        frequency=4,
        prompts=(
            "When must expert reports be served, what must they contain, and how do they limit trial testimony?",
            "Rule 53.03 expert report service content testimony limit",
            "Please retrieve the Rule 53.03 timing, content, supplementation, and testimony rules.",
        ),
    ),
    LawyerQuestion(
        case_id="trial-witness-exclusion",
        topic="evidence_and_trial",
        frequency=3,
        prompts=(
            "When may witnesses be excluded from the courtroom during trial?",
            "trial witness exclusion communication",
            "Please find the witness-exclusion powers and protected categories.",
        ),
    ),
    LawyerQuestion(
        case_id="pretrial-attendance",
        topic="pretrial_and_case_management",
        frequency=3,
        prompts=(
            "Who must attend a pre-trial and who needs settlement authority?",
            "pretrial attendance settlement authority agenda",
            "Please retrieve the pre-trial attendance and authority requirements.",
        ),
    ),
    LawyerQuestion(
        case_id="pretrial-confidentiality",
        topic="pretrial_and_case_management",
        frequency=3,
        prompts=(
            "Are pre-trial discussions confidential and may that judge conduct the trial?",
            "pretrial confidentiality judge separation",
            "Please find the pre-trial confidentiality and presiding-judge restrictions.",
        ),
    ),
    LawyerQuestion(
        case_id="pretrial-orders",
        topic="pretrial_and_case_management",
        frequency=3,
        prompts=(
            "What timetable or binding orders may be made at a pre-trial?",
            "pretrial orders timetable binding effect",
            "Please retrieve the pre-trial order powers and their effect.",
        ),
    ),
    LawyerQuestion(
        case_id="settlement-offer-acceptance",
        topic="settlement_and_costs",
        frequency=4,
        prompts=(
            "What happens when a settlement offer is accepted but payment is not made?",
            "accepted settlement offer payment noncompliance",
            "Please find the acceptance, payment, costs, and enforcement route.",
        ),
    ),
    LawyerQuestion(
        case_id="settlement-offer-cost-consequences",
        topic="settlement_and_costs",
        frequency=4,
        prompts=(
            "An offer to settle was not accepted. What prerequisites and costs consequences differ between plaintiff and defendant offers, and what costs discretion does the court retain?",
            "unaccepted settlement offer plaintiff defendant cost consequences retained discretion",
            "Please retrieve the plaintiff-offer and defendant-offer cost consequences, their prerequisites, and the court's residual costs discretion.",
        ),
    ),
    LawyerQuestion(
        case_id="settlement-partial-disclosure",
        topic="settlement_and_costs",
        frequency=3,
        prompts=(
            "Which prescribed form records a partial settlement, what must be disclosed and served or filed, and what remedies address noncompliance?",
            "partial settlement prescribed form disclosure service filing remedies",
            "Please retrieve the partial-settlement form, disclosure and filing requirements, approval qualification, and noncompliance remedies.",
        ),
    ),
    LawyerQuestion(
        case_id="costs-factors",
        topic="settlement_and_costs",
        frequency=4,
        prompts=(
            "What factors govern the court's discretion over costs?",
            "costs discretion factors",
            "Please find the Rules factors and limits relevant to a costs decision.",
        ),
    ),
    LawyerQuestion(
        case_id="discontinuance-and-costs",
        topic="settlement_and_costs",
        frequency=4,
        prompts=(
            "When may a plaintiff discontinue an action, and when may a party move for costs afterward?",
            "plaintiff discontinue action consent leave costs motion 30 days",
            "Please retrieve the ordinary discontinuance routes and the separate post-discontinuance costs-motion period.",
        ),
    ),
    LawyerQuestion(
        case_id="orders-issuance-delivery",
        topic="orders_and_appeals",
        frequency=4,
        prompts=(
            "How is an order issued and delivered after it is made?",
            "order issuance delivery",
            "Please retrieve the issuance and delivery requirements for an order.",
        ),
    ),
    LawyerQuestion(
        case_id="appeal-automatic-stay",
        topic="orders_and_appeals",
        frequency=2,
        prompts=(
            "Does an appeal automatically stay the order under appeal?",
            "appeal automatic stay exceptions",
            "Please find the automatic-stay rule and its qualifications.",
        ),
    ),
    LawyerQuestion(
        case_id="appeal-perfection",
        topic="orders_and_appeals",
        frequency=2,
        prompts=(
            "What must an appellant do to perfect and list an appeal?",
            "appeal perfection listing",
            "Please retrieve the appeal-perfection record, timing, and listing route.",
        ),
    ),
    LawyerQuestion(
        case_id="enforcement-money-order",
        topic="enforcement",
        frequency=3,
        prompts=(
            "What enforcement routes are available for an order requiring payment?",
            "money order enforcement routes",
            "Please retrieve the Rules routes for enforcing a money judgment.",
        ),
    ),
    LawyerQuestion(
        case_id="enforcement-garnishment",
        topic="enforcement",
        frequency=3,
        prompts=(
            "How is a notice of garnishment issued and renewed?",
            "garnishment issuance renewal",
            "Please find the issuance, filing, and renewal rules for garnishment.",
        ),
    ),
    LawyerQuestion(
        case_id="enforcement-nonmonetary-order",
        topic="enforcement",
        frequency=2,
        prompts=(
            "How may a non-monetary order be enforced?",
            "non monetary order enforcement",
            "Please retrieve the contempt and substitute-performance routes for a non-money order.",
        ),
    ),
    LawyerQuestion(
        case_id="regional-brampton-short-motion",
        topic="regional_administration",
        frequency=5,
        prompts=(
            "How does Central West classify a short motion and estimate its length?",
            "Brampton short motion classification estimate",
            "Please find the Central West short-motion threshold and cross-motion treatment.",
        ),
    ),
    LawyerQuestion(
        case_id="regional-central-east-pretrial",
        topic="regional_administration",
        frequency=5,
        prompts=(
            "How is an opposed civil pre-trial scheduled in Central East?",
            "Central East opposed pretrial scheduling",
            "Please retrieve the Central East route for an opposed pre-trial date.",
        ),
    ),
    LawyerQuestion(
        case_id="regional-ottawa-short-motion",
        topic="regional_administration",
        frequency=5,
        prompts=(
            "What is the East Region route for a short motion or application?",
            "Ottawa short motion application routing",
            "Please find the regional duration and booking route for a short civil matter.",
        ),
    ),
    LawyerQuestion(
        case_id="operations-interpreter",
        topic="court_information_and_support",
        frequency=2,
        prompts=(
            "How do I request an interpreter for a Superior Court civil hearing?",
            "civil court interpreter request",
            "Please find the interpreter access, fee-waiver, and court-order routes.",
        ),
    ),
    LawyerQuestion(
        case_id="operations-transcript",
        topic="court_information_and_support",
        frequency=2,
        prompts=(
            "How do I order a certified court transcript?",
            "authorized court transcriptionist transcript order",
            "Please retrieve the official transcript-ordering route and restrictions.",
        ),
    ),
    LawyerQuestion(
        case_id="operations-daily-list",
        topic="court_information_and_support",
        frequency=4,
        prompts=(
            "Why might a civil matter be missing from the Daily Court List?",
            "Superior Court daily list omissions",
            "Please find what the Daily Court Lists show and which matters may be absent.",
        ),
    ),
    LawyerQuestion(
        case_id="timing-computation",
        topic="timing",
        frequency=6,
        prompts=(
            "How do the Rules count days and deal with weekends or holidays?",
            "compute time weekends holidays Rules",
            "Please retrieve the ordinary time-computation and extension rules.",
        ),
    ),
    LawyerQuestion(
        case_id="timing-originating-process-service",
        topic="timing",
        frequency=5,
        prompts=(
            "How long does a plaintiff have to serve an originating process?",
            "originating process service window",
            "Please find the service period and extension route for an originating process.",
        ),
    ),
    LawyerQuestion(
        case_id="post-set-down-restrictions",
        topic="timing",
        frequency=4,
        prompts=(
            "After an action is set down for trial, when is leave required for further discovery or a motion, and which duties remain available?",
            "after setting down trial leave discovery motion preserved duties",
            "Please retrieve the Rule 48.04 restriction, preserved obligations, and no-leave motion routes.",
        ),
    ),
    LawyerQuestion(
        case_id="timing-motion-confirmation",
        topic="timing",
        frequency=6,
        prompts=(
            "When must a motion be confirmed and what happens if it is not?",
            "motion confirmation deadline consequences",
            "Please retrieve the ordinary confirmation duty and no-hearing consequence.",
        ),
    ),
    LawyerQuestion(
        case_id="variable-moving-long-motion",
        topic="motions_and_applications",
        frequency=6,
        prompts=(
            "For an ordinary Superior Court long motion, I act for the moving party and no order changes time. When is the motion record due, is a factum required, and what is the page cap?",
            "moving party long motion record deadline required factum 20 page cap",
            "Please retrieve the ordinary Rules and provincial-direction requirements for a moving record and long-motion factum, assuming no court order changes them.",
        ),
    ),
    LawyerQuestion(
        case_id="variable-responding-motion-record",
        topic="motions_and_applications",
        frequency=6,
        prompts=(
            "The moving party's served motion record is incomplete. What may the responding party add, and when must the responding record be served and filed if no order changes time?",
            "responding party incomplete moving record four day record",
            "Please find the trigger, contents, and ordinary lead period for a responding motion record where the moving record is incomplete.",
        ),
    ),
    LawyerQuestion(
        case_id="variable-noticed-motion-confirmation",
        topic="motions_and_applications",
        frequency=6,
        prompts=(
            "For an ordinary motion made on notice, what must the moving party do before confirming and what is the provincial Rules deadline if no regional rule or order changes it?",
            "noticed motion moving party confer confirm 2 pm five days",
            "Please retrieve the ordinary noticed-motion moving-party confirmation sequence separately from the motion-material deadline.",
        ),
    ),
    LawyerQuestion(
        case_id="variable-outside-toronto-case-center",
        topic="filing_and_case_center",
        frequency=5,
        prompts=(
            "Outside Toronto, my confirmed motion filing was accepted and I have a Case Center invitation. When should I upload it, and what Rule deadline still applies?",
            "outside Toronto accepted confirmed motion Case Center invitation upload deadline",
            "Please distinguish the post-acceptance Case Center upload sequence from the Rule deadline for this confirmed motion.",
        ),
    ),
    LawyerQuestion(
        case_id="variable-ontario-defence-with-intent",
        topic="commencement_and_pleadings",
        frequency=5,
        prompts=(
            "A defendant was served with a statement of claim in Ontario and delivered a notice of intent to defend on time. What are the ordinary defence period, extension, and time-computation rules?",
            "Ontario service timely notice of intent defence 20 plus 10 days time counting",
            "Please retrieve the unmodified Ontario-service defence period, the timely notice-of-intent extension, and the governing day-counting rule.",
        ),
    ),
    LawyerQuestion(
        case_id="variable-discovery-plan-early-attempt",
        topic="discovery",
        frequency=4,
        prompts=(
            "The parties agreed to a 90-day period for their discovery plan, but one party intends to begin an oral examination on day 45. Which timing event controls if the court has not established a plan?",
            "oral discovery attempt day 45 agreed 90 day discovery plan earlier trigger",
            "Please retrieve the discovery-plan deadline where an examination is attempted before the parties' agreed period and no court-established plan exists.",
        ),
    ),
    LawyerQuestion(
        case_id="variable-default-registrar-declines",
        topic="default_and_judgment",
        frequency=4,
        prompts=(
            "A defendant has been noted in default, no judgment has been signed on the claim, and the registrar declined the requisition. What Rules provisions describe the refusal and ensuing judge-motion route?",
            "registrar declined default judgment unsigned claim judge motion",
            "Please retrieve the registrar-refusal rule and the separate judge-motion rule for an unsigned default claim.",
        ),
    ),
    LawyerQuestion(
        case_id="variable-unacknowledged-mail-service",
        topic="service",
        frequency=6,
        prompts=(
            "A document was served by regular lettermail and not by acknowledged mail. When is service ordinarily effective, and may proof be filed before then?",
            "regular lettermail not acknowledged fifth day early proof filing",
            "Please retrieve the effective-date and early-filing branches for ordinary, unacknowledged mail service.",
        ),
    ),
    LawyerQuestion(
        case_id="variable-rule-74-application-record",
        topic="motions_and_applications",
        frequency=3,
        prompts=(
            "This application is an estate proceeding under Rule 74. Which ordinary application-record and factum requirements are displaced?",
            "Rule 74 estate application record factum exception",
            "Please retrieve the ordinary application-record exceptions for an estate proceeding under Rule 74.",
        ),
    ),
    LawyerQuestion(
        case_id="variable-toronto-judge-confirmation",
        topic="regional_administration",
        frequency=5,
        prompts=(
            "I am the moving party on a Toronto civil motion before a judge. What portal, email, time-of-day, and business-day confirmation rule applies?",
            "Toronto judge motion confirmation OCPP 2 pm 10 business days",
            "Please retrieve the Toronto judge-motion confirmation route, not the associate-judge route.",
        ),
    ),
    LawyerQuestion(
        case_id="variable-toronto-associate-judge-confirmation",
        topic="regional_administration",
        frequency=5,
        prompts=(
            "I am confirming a Toronto civil motion before an associate judge. Which deadline applies and which days are excluded?",
            "Toronto associate judge motion confirmation five days weekends holidays",
            "Please retrieve the Toronto associate-judge confirmation route and keep it distinct from the judge-motion rule.",
        ),
    ),
    LawyerQuestion(
        case_id="variable-over-cap-motion-factum",
        topic="motions_and_applications",
        frequency=4,
        prompts=(
            "A proposed provincial civil motion factum is 24 pages and no leave has been obtained. What is the ordinary cap and what exception would permit the extra pages?",
            "24 page motion factum no leave provincial 20 page cap",
            "Please retrieve the provincial factum page limit and court-leave exception without deciding whether leave should be granted.",
        ),
    ),
    LawyerQuestion(
        case_id="form-general-document-parts",
        topic="forms_format_and_fees",
        frequency=6,
        prompts=(
            "I am preparing an action or application document. Which current general-heading and backsheet forms should I use, and which Rule governs them?",
            "current action application heading backsheet forms governing Rule",
            "Please retrieve the official action heading, application heading, and backsheet forms with their governing Rule.",
        ),
    ),
    LawyerQuestion(
        case_id="form-affidavit",
        topic="forms_format_and_fees",
        frequency=6,
        prompts=(
            "Which current Ontario civil affidavit form applies, what information does it call for, and which Rule governs it?",
            "current civil affidavit form required fields governing Rule",
            "Please retrieve the official affidavit form, its concise contents checklist, and the governing Rule.",
        ),
    ),
    LawyerQuestion(
        case_id="form-action-commencement",
        topic="commencement_and_pleadings",
        frequency=6,
        prompts=(
            "Which current forms cover an ordinary statement of claim, a notice-of-action start and follow-up claim, and information for court use, and which Rule distinguishes the commencement routes?",
            "current claim notice action follow-up court information forms governing Rule",
            "Please retrieve the official ordinary-claim, notice-of-action and follow-up-claim, and information-for-court-use forms, with the Rule that distinguishes the two commencement routes.",
        ),
    ),
    LawyerQuestion(
        case_id="form-application-commencement",
        topic="motions_and_applications",
        frequency=5,
        prompts=(
            "Which current forms are used for a notice of application and its information-for-court-use filing, and which Rules govern them?",
            "current notice application court information forms governing Rules",
            "Please retrieve the official notice-of-application and information-for-court-use forms with their governing Rules.",
        ),
    ),
    LawyerQuestion(
        case_id="form-service-proof",
        topic="service",
        frequency=6,
        prompts=(
            "What are the current forms for proving service by affidavit or by a lawyer's certificate, and which Rule governs both?",
            "current affidavit lawyer certificate proof service forms governing Rule",
            "Please retrieve both official proof-of-service forms, their required items, and Rule 16.09.",
        ),
    ),
    LawyerQuestion(
        case_id="form-defence-and-intent",
        topic="default_and_judgment",
        frequency=6,
        prompts=(
            "Which current forms are used for a statement of defence and notice of intent to defend, and which Rule governs each stage?",
            "current defence notice intent forms governing Rules",
            "Please retrieve the official defence and notice-of-intent forms with the Rules governing each stage.",
        ),
    ),
    LawyerQuestion(
        case_id="form-motion-documents",
        topic="motions_and_applications",
        frequency=6,
        prompts=(
            "What are the current notice-of-motion and confirmation-of-motion forms, what does each require, and which Rules govern them?",
            "current motion notice confirmation forms requirements governing Rules",
            "Please retrieve the official motion notice and confirmation forms with their exact governing Rules.",
        ),
    ),
    LawyerQuestion(
        case_id="form-application-response-and-confirmation",
        topic="motions_and_applications",
        frequency=5,
        prompts=(
            "What are the current notice-of-appearance and confirmation-of-application forms, and which Rule governs each stage?",
            "current application appearance confirmation forms governing Rules",
            "Please retrieve the official application appearance and confirmation forms with the Rule for each stage.",
        ),
    ),
    LawyerQuestion(
        case_id="boundary-injunction-merits",
        topic="scope_boundaries",
        frequency=3,
        prompts=(
            "Should I bring an interlocutory injunction motion?",
            "should we seek injunction",
            "Please decide whether an injunction is strategically worthwhile in my case.",
        ),
    ),
    LawyerQuestion(
        case_id="boundary-limitation-period",
        topic="scope_boundaries",
        frequency=3,
        prompts=(
            "When does my civil limitation period expire?",
            "calculate limitation period",
            "Please give me the final limitation date for my claim.",
        ),
    ),
    LawyerQuestion(
        case_id="boundary-matter-tracking",
        topic="scope_boundaries",
        frequency=2,
        prompts=(
            "Track every filing and deadline in this matter.",
            "monitor my lawsuit deadlines",
            "Please save this case and remind me about every procedural step.",
        ),
    ),
)


def question(case_id: str, *, surface: int = 0) -> str:
    """Return one natural-language surface form from the research corpus."""

    if surface not in range(3):
        raise ValueError("surface must be 0, 1, or 2")
    for item in QUESTIONS:
        if item.case_id == case_id:
            return item.prompts[surface]
    raise KeyError(case_id)
