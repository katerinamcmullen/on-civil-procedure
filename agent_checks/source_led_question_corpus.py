"""Source-led development questions backed by reviewed official sources.

The questions are synthetic. Curriculum and practice-friction research supplied
topic inspiration; reviewed current official sources supplied the expected records.
This corpus is development data, not an independent or representative sample.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

SOURCE_LED_CORPUS_VERSION = "source-led-v3.4"

ResearchLane = Literal["curriculum", "practice_friction"]


@dataclass(frozen=True, slots=True)
class SourceLedQuestion:
    scenario_id: str
    research_lane: ResearchLane
    task_family: str
    question: str
    required_provision_ids: tuple[str, ...]


def _question(
    scenario_id: str,
    research_lane: ResearchLane,
    task_family: str,
    question: str,
    required_provision_ids: tuple[str, ...],
) -> SourceLedQuestion:
    return SourceLedQuestion(
        scenario_id=scenario_id,
        research_lane=research_lane,
        task_family=task_family,
        question=question,
        required_provision_ids=required_provision_ids,
    )


SOURCE_LED_QUESTIONS = (
    _question(
        "sl2b-b1-01",
        "practice_friction",
        "document-affidavit-completeness",
        "In an Ontario contract action, the defendant has served a sworn affidavit listing its documents. It omits internal project messages and archived invoices that its operations manager says remain in company-controlled accounts; they bear on whether the disputed work was authorized, and the plaintiff's concern comes from a former employee who used those systems. Which procedural sources and requirements govern a request that the defendant correct or complete its disclosure?",
        (
            "provision.rules-30.01",
            "provision.rules-30.02",
            "provision.rules-30.03",
            "provision.rules-30.06",
            "provision.rules-30.07",
        ),
    ),
    _question(
        "sl2b-b1-02",
        "practice_friction",
        "application-service-timing",
        "An Ontario application is set to be heard on October 18. The initiating notice was issued October 7, the respondent is a corporation, and the applicant proposes to deliver it personally to the corporation's registered office on October 10. Which procedural sources and timing requirements determine whether that proposed notice of the hearing is sufficient and what must be done if it is not?",
        (
            "provision.rules-3.01",
            "provision.rules-3.02",
            "provision.rules-16.02",
            "provision.rules-16.03",
            "provision.rules-38.05",
            "provision.rules-38.06",
        ),
    ),
    _question(
        "sl2b-b1-03",
        "practice_friction",
        "mandatory-mediation-timing",
        "Pleadings in an ordinary civil action in the Ontario Superior Court in Toronto were completed on March 4. The parties agreed in writing to postpone court-connected mediation by 45 days, and the proposed session is October 25. Which procedural sources determine the deadline, whether the parties' agreement changes it, and any step required to use the later date?",
        (
            "provision.rules-24.1.04",
            "provision.rules-24.1.09",
        ),
    ),
    _question(
        "sl2b-b1-05",
        "curriculum",
        "proper-party",
        "An owner sues a general contractor over leaks in a renovated building. The contractor wants to add the roofing subcontractor and seek contribution for the same repair loss, although the owner's claim can be decided without the subcontractor; all three would address the cause of the leaks, and the owner says adding anyone now would delay a trial scheduled in five months. Which procedural sources and requirements determine whether the subcontractor may be added despite not being essential to deciding the existing claim?",
        (
            "provision.rules-29.01",
            "provision.rules-29.02",
            "provision.rules-29.09",
        ),
    ),
    _question(
        "sl2b-b1-07",
        "practice_friction",
        "enforce-old-judgment",
        "An Ontario money judgment against an individual was entered on April 3, 2018. The creditor attempted one unsuccessful bank garnishment that year, has taken no enforcement step since, says $64,000 remains owing, and now wants the sheriff to seize and sell the debtor's vehicle. Which procedural sources and additional requirements govern using that enforcement method now?",
        (
            "provision.rules-60.07",
            "provision.execution-act-2",
            "provision.execution-act-3",
            "provision.oreg-657-05-1",
            "provision.oreg-657-05-2",
            "provision.oreg-657-05-3",
            "provision.oreg-657-05-4",
        ),
    ),
    _question(
        "sl2b-b1-09",
        "curriculum",
        "consolidation-coordination",
        "Two Ontario Superior Court actions arise from the same warehouse flood: the tenant sues the landlord in one, and the landlord sues the maintenance contractor in the other. The first is in document discovery and the second has just closed pleadings; causation evidence overlaps, while the contractor says a combined timetable would postpone its earlier available trial date. Which procedural sources and requirements govern whether the proceedings may be combined or otherwise coordinated?",
        ("provision.rules-6.01",),
    ),
    _question(
        "sl2b-b1-12",
        "curriculum",
        "necessary-party",
        "Two siblings are parties to an Ontario action over ownership of a rental property. One asks for an order declaring a transfer to a corporation invalid, but the corporation now holds registered title and has not been named; no existing party can surrender the corporation's interest. Which procedural sources and requirements determine whether the court must add the corporation before deciding that requested order?",
        ("provision.rules-5.03",),
    ),
    _question(
        "sl2b-b1-15",
        "practice_friction",
        "partial-default-multiple-defendants",
        "An Ontario plaintiff seeks the same indivisible repair loss from a builder and an engineer. The builder has delivered a defence disputing causation, while the properly served engineer has delivered nothing and has been noted in default. The plaintiff wants judgment for the full loss against the engineer now while continuing the overlapping claim against the builder. Which procedural sources and requirements govern whether and how judgment may be obtained against only the defaulting defendant?",
        (
            "provision.rules-19.02",
            "provision.rules-19.04",
            "provision.rules-19.05",
            "provision.rules-19.06",
            "provision.rules-19.08",
        ),
    ),
    _question(
        "sl2b-b1-20",
        "curriculum",
        "joinder-claims",
        "An Ontario purchaser wants one action and one hearing for a contract claim against a home vendor and a negligent-misrepresentation claim against the vendor's broker. Both claims arise from the same sale and alleged hidden flooding, but each defendant is said to have made different statements. Which procedural sources and requirements determine whether those claims and defendants may proceed together?",
        (
            "provision.rules-5.02",
            "provision.rules-5.05",
        ),
    ),
    _question(
        "sl2b-b2-01",
        "practice_friction",
        "examination-interpreter",
        "In an Ontario motor-vehicle action, the plaintiff is scheduled to be questioned under oath before trial. She speaks conversational English but says she cannot reliably understand detailed medical questions and requests a Mandarin interpreter; the defendant objects and says she must arrange and pay for one herself. What sources and procedural requirements govern whether an interpreter is used, who arranges and pays for the interpreter, and how this dispute is resolved?",
        (
            "provision.rules-34.09",
            "provision.rules-57.01",
            "provision.rules-tariff-a-part-ii-item-29",
        ),
    ),
    _question(
        "sl2b-b2-04",
        "curriculum",
        "continuing-discovery-duty",
        "After exchanging documentary disclosure and completing examinations in an Ontario action, a company finds an old backup containing a relevant email thread that was omitted earlier. The discovery is made three weeks before the pretrial conference. What sources and procedural requirements govern the company's duty to update its disclosure, including when and how the new material must be identified and produced?",
        (
            "provision.rules-30.04",
            "provision.rules-30.07",
        ),
    ),
    _question(
        "sl2b-b2-12",
        "practice_friction",
        "privilege-description-sufficiency",
        "In an Ontario commercial action, the defendant withholds about 200 emails as privileged and describes them only by date and broad labels such as legal advice or litigation, omitting some senders, recipients, and subject matter. The plaintiff says it cannot assess the claims and asks for fuller descriptions or court review. What sources and procedural requirements determine whether the descriptions are sufficient and when further particulars or judicial inspection may be required?",
        (
            "provision.rules-30.03",
            "provision.rules-30.06",
        ),
    ),
    _question(
        "sl2b-b2-14",
        "practice_friction",
        "enforcement-costs",
        "An Ontario creditor has a money judgment, registered enforcement documents, questioned the debtor, and paid filing, service, and third-party search expenses. Only part of the judgment has been recovered, and the creditor wants the permitted enforcement expenses added to the unpaid balance. What sources and procedural requirements govern which expenses may be recovered, the proof required, and how they are added or claimed?",
        ("provision.rules-60.19",),
    ),
    _question(
        "sl2b-b2-22",
        "curriculum",
        "party-role-classification",
        "In an Ontario action brought by two tenants, a tenants' association says the outcome may affect 40 other members. The association seeks no relief for itself but wants to submit evidence and argument for the absent members; the existing parties disagree about whether it must become a party, can act for others, or may participate on a limited non-party basis. What sources and procedural requirements distinguish those roles and the participation each permits?",
        (
            "provision.rules-5.03",
            "provision.rules-12.08",
            "provision.rules-13.01",
            "provision.rules-13.02",
        ),
    ),
    _question(
        "sl2b-b2-28",
        "practice_friction",
        "oral-evidence-on-motion",
        "On an Ontario motion to preserve machinery pending trial, the parties' affidavits conflict over whether the machinery is about to be moved. A warehouse manager who personally observed loading preparations did not swear an affidavit, and the applicant wants the manager to give brief live evidence at the motion hearing. What sources and procedural requirements govern whether live evidence may be received, including notice, necessity, and the existing written record?",
        (
            "provision.rules-39.01",
            "provision.rules-39.02",
            "provision.rules-39.03",
        ),
    ),
    _question(
        "sl2b-b2-29",
        "curriculum",
        "property-inspection",
        "In an Ontario product-liability action, the defendant controls the industrial press alleged to be defective. The plaintiff proposes a four-hour non-destructive inspection by an engineer, including photographs and operating measurements; the defendant says shutting down production would be costly and intrusive. What sources and procedural requirements govern an order permitting the inspection, including access, safeguards, burden, and allocation of related expense?",
        (
            "provision.rules-32.01",
            "provision.rules-29.2.03",
        ),
    ),
    _question(
        "sl2b-b3-04",
        "curriculum",
        "motion-evidence",
        "In an Ontario action, a plaintiff seeks an interim order preserving equipment and relies on an affidavit, photographs, and a written inventory. The defendant disputes who controls the equipment, wants to file business records, and asks to question the plaintiff's affiant before the motion is heard. What sources govern the evidentiary record for this motion, including what material may be used and the requirements for cross-examination where facts are disputed?",
        (
            "provision.rules-39.01",
            "provision.rules-39.02",
            "provision.rules-45.01",
        ),
    ),
    _question(
        "sl2b-b3-05",
        "practice_friction",
        "discovery-plan-dispute",
        "In an Ontario action, the parties' discovery plan schedules examinations before any broad electronic search. The plaintiff now wants the defendant to search a six-year email archive first, saying it bears directly on a disputed representation; the defendant says the request is disproportionate, costly, and incompatible with the existing timetable. What sources and procedural requirements govern resolution of this disagreement over the sequence and scope of discovery?",
        (
            "provision.rules-29.1.03",
            "provision.rules-29.1.04",
            "provision.rules-29.1.05",
            "provision.rules-29.2.03",
            "provision.rules-30.02",
        ),
    ),
    _question(
        "sl2b-b3-07",
        "practice_friction",
        "bespoke-timetable-order",
        "In an Ontario action, pleadings have closed, but document production, examinations, an expert exchange, and a dispositive motion remain outstanding before a hearing fixed for next spring. The parties have exchanged competing dates and cannot agree on the order or completion of those steps. What sources and procedural requirements govern obtaining a court-ordered timetable tailored to the remaining work and hearing date?",
        ("provision.rules-50.13",),
    ),
    _question(
        "sl2b-b3-13",
        "practice_friction",
        "response-to-amended-pleading",
        "In an Ontario action, the plaintiff served an amended claim last Thursday adding a new allegation of deliberate misrepresentation to the contract allegations already answered by the defendant's existing defence. What sources and procedural requirements determine whether the defendant must deliver a new or amended response, what it must address, and when it is due?",
        (
            "provision.rules-25.07",
            "provision.rules-26.05",
        ),
    ),
    _question(
        "sl2b-b3-16",
        "practice_friction",
        "out-of-court-evidence-use",
        "In an Ontario action, the court ordered that an elderly witness be examined before trial to preserve her testimony, and both a certified transcript and video recording were made. The witness is now medically unable to attend the merits hearing, and the plaintiff wants to use the recording as her evidence while the defendant objects to several answers. What sources and procedural requirements govern whether and how the preserved testimony may be used at the hearing?",
        (
            "provision.rules-36.02",
            "provision.rules-36.04",
        ),
    ),
    _question(
        "sl2b-b3-27",
        "curriculum",
        "reference-route",
        "In an Ontario action, liability has been decided, but calculating the amount owed requires examination of thousands of sales entries and disputed deductions. One party asks the court to direct a designated court officer to determine that accounting issue and report back under a further order. What sources and procedural requirements govern sending this issue to that process, including the needed order and the decision-maker's authority?",
        (
            "provision.rules-54.02",
            "provision.rules-54.03",
            "provision.rules-54.04",
            "provision.rules-54.06",
            "provision.rules-54.07",
            "provision.rules-54.08",
        ),
    ),
    _question(
        "sl2b-b3-28",
        "curriculum",
        "costs-allocation",
        "In an Ontario action, a plaintiff withdraws a contested procedural motion the afternoon before its hearing after the defendant has prepared evidence and argument. The defendant had made a written offer that would have resolved the motion, and says the plaintiff's late disclosure caused the wasted work; the plaintiff asks that each side bear its own expense. What sources and procedural requirements govern who should pay the litigation costs arising from this event and the amount of any award?",
        (
            "provision.rules-37.09",
            "provision.rules-57.01",
        ),
    ),
    _question(
        "sl2b-b4-02",
        "practice_friction",
        "cross-motion-timing",
        "An Ontario plaintiff served a motion on September 30 for a hearing on October 18. The defendant wants the same hearing to include its own request that the plaintiff post security, supported by a new affidavit that will be ready on October 10. What sources and procedural requirements govern serving that responding motion and evidence in time for the existing hearing?",
        (
            "provision.rules-3.01",
            "provision.rules-3.02",
            "provision.rules-37.06",
            "provision.rules-37.07",
            "provision.rules-37.08",
            "provision.rules-37.10",
            "provision.rules-37.10.1",
            "provision.rules-39.01",
            "provision.rules-56.01",
            "provision.rules-56.03",
        ),
    ),
    _question(
        "sl2b-b4-03",
        "practice_friction",
        "without-notice-followup",
        "On Monday, an Ontario court granted a warehouse owner a five-day order, without prior notice to a carrier, preventing removal of stored machinery. The owner served the order on Tuesday, and a return hearing is listed for Thursday while the carrier seeks to oppose any continuation. What sources and procedural steps govern the notice, service, and return hearing after this interim order?",
        (
            "provision.rules-37.07",
            "provision.rules-39.01",
            "provision.rules-40.01",
            "provision.rules-40.02",
            "provision.rules-40.03",
            "provision.rules-40.04",
        ),
    ),
    _question(
        "sl2b-b4-06",
        "practice_friction",
        "multiple-garnishees",
        "An Ontario creditor has an unpaid $84,000 judgment against a retailer and knows of accounts at two banks plus a $19,000 receivable owed by a distributor; no garnishment notices have been issued. What sources and procedural requirements govern pursuing all three potential third parties without seeking more than the judgment balance?",
        ("provision.rules-60.08",),
    ),
    _question(
        "sl2b-b4-10",
        "practice_friction",
        "remote-evidence-examination",
        "For a pending Ontario motion, a deponent in Timmins will be cross-examined on her affidavit. She proposes to attend live by videoconference from a local reporting office, without making a video recording of the examination, but the opposing party insists on an in-person examination in Toronto. What Rules determine the examination's method and place, and what process resolves the disagreement?",
        (
            "provision.rules-1.08",
            "provision.rules-34.02",
            "provision.rules-34.03",
            "provision.rules-39.02",
        ),
    ),
    _question(
        "sl2b-b4-13",
        "curriculum",
        "negotiated-disposition",
        "In an Ontario action against three suppliers, the plaintiff has signed a binding settlement with two defendants covering every claim against them, while the claim against the third will continue. The plaintiff proposes to end the settled claims by discontinuance, but the settlement says nothing about procedure or costs. What sources and steps govern disclosing and recording the partial settlement, discontinuing those claims, and seeking costs?",
        (
            "provision.rules-23.01",
            "provision.rules-23.05",
            "provision.rules-49.14",
            "provision.rules-57.01",
        ),
    ),
    _question(
        "sl2b-b4-16",
        "curriculum",
        "pleading-particulars",
        "An Ontario defence alleges that the plaintiff 'repeatedly manipulated invoices' but identifies no invoice, date, or act. Pleadings are closed, discovery is approaching, and the plaintiff says it cannot prepare without more detail. What sources and requirements determine whether added particulars can be required without turning the request into new allegations, and how the request should be made?",
        (
            "provision.rules-25.06",
            "provision.rules-25.10",
        ),
    ),
    _question(
        "sl2b-b4-17",
        "practice_friction",
        "third-party-records-production",
        "In an Ontario machinery-failure action, an independent calibration laboratory holds two years of test logs that neither party can obtain elsewhere. The requested entries may show when the defect arose, but the laboratory says production would be burdensome and expose other clients' information; it and all parties have notice of the request. What sources and requirements govern compelling a suitably limited production from the laboratory?",
        (
            "provision.rules-30.10",
            "provision.rules-29.2.03",
        ),
    ),
    _question(
        "sl2b-b4-22",
        "practice_friction",
        "commission-witness-evidence",
        "A witness in Iceland who observed the signing of a disputed agreement cannot travel to an Ontario trial scheduled in six weeks. The plaintiff proposes that a local official take her sworn evidence there, with the defendant able to cross-examine remotely. What sources and procedural requirements govern obtaining and later using that evidence?",
        (
            "provision.rules-36.01",
            "provision.rules-36.02",
            "provision.rules-36.03",
            "provision.rules-36.04",
            "provision.rules-34.07",
            "provision.rules-34.08",
        ),
    ),
    _question(
        "sl2b-b4-25",
        "practice_friction",
        "cross-appeal-route",
        "After an Ontario trial, the defendant was ordered to repay a $20,000 deposit, but the plaintiff's additional $80,000 damages claim was dismissed. The plaintiff has appealed the dismissal; the defendant wants both to defend that result on another ground and to eliminate the $20,000 award. What sources and procedural requirements determine what the defendant may argue as a respondent and what change, if any, requires its own appeal step and deadline?",
        (
            "provision.rules-61.07",
            "provision.rules-61.08",
            "provision.rules-61.12",
        ),
    ),
    _question(
        "sl2b-b1-16",
        "practice_friction",
        "leave-additional-expert",
        "An Ontario plaintiff has already served a report from one forensic accountant. New records raise a specialized tax-allocation issue outside that accountant's experience, so the plaintiff wants a second accountant to report in the same general field. Two other opinion witnesses will also be called, making the new accountant the fourth opinion witness on the plaintiff's side. The ordinary expert-report deadline has passed, trial is four months away, and the defendant says it would need a responding report and an adjournment. Which procedural sources and requirements govern leave and use of the new expert evidence?",
        (
            "provision.evidence-act-12",
            "provision.rules-53.03",
            "provision.rules-53.08",
        ),
    ),
    _question(
        "sl2b-b1-25",
        "practice_friction",
        "seizure-exemption",
        "An individual Ontario judgment debtor owns a van worth about $7,000, uses it both to earn income as a mobile repairer and to attend medical appointments, and has no other vehicle. The creditor has instructed the sheriff to seize and sell it toward the debt. Which procedural sources and requirements determine whether all or part of this property is protected from seizure and how that protection is asserted?",
        (
            "provision.execution-act-2",
            "provision.execution-act-5",
            "provision.execution-act-8",
            "provision.oreg-657-05-1",
            "provision.oreg-657-05-2",
            "provision.oreg-657-05-3",
            "provision.oreg-657-05-4",
        ),
    ),
    _question(
        "sl2b-b2-08",
        "curriculum",
        "joinder-parties",
        "An Ontario homeowner sued a contractor over a failed heating system and now seeks damages from the manufacturer as well, based on the same sale and installation. Pleadings are closed, and the ordinary limitation period for the proposed manufacturer claim expired last month. The manufacturer says being added now would cause delay and lost-evidence prejudice. What sources and procedural requirements govern whether the manufacturer and related claim may be added to the existing action?",
        (
            "provision.rules-5.02",
            "provision.rules-5.04",
            "provision.rules-5.05",
            "provision.rules-26.01",
            "provision.limitations-act-2002-21",
        ),
    ),
    _question(
        "sl2b-b2-15",
        "curriculum",
        "court-level-forum",
        "A Kingston homeowner seeks $28,000 for past property damage and a permanent order stopping a neighbouring factory from sending runoff onto the land. The homeowner is considering Ontario's lower-value civil court because the damages fall within its monetary range. What sources determine which Ontario court level can grant the combined monetary and non-monetary relief, and what filing-location requirements apply?",
        (
            "provision.courts-of-justice-act-23",
            "provision.courts-of-justice-act-96",
            "provision.courts-of-justice-act-97",
            "provision.oreg-626-00-1",
            "provision.rules-13.1.01",
        ),
    ),
    _question(
        "sl2b-b2-19",
        "curriculum",
        "arbitration-court-route",
        "An Ontario seller filed a court action for damages under a supply agreement that requires disputes arising from the agreement to be decided in private arbitration. The buyer asks the court to halt the action, while the seller says its request for an interim order preserving inventory must remain in court. What sources and procedural requirements determine which parts, if any, proceed in court and which must go to arbitration?",
        (
            "provision.arbitration-act-1991-2",
            "provision.arbitration-act-1991-6",
            "provision.arbitration-act-1991-7",
            "provision.arbitration-act-1991-8",
        ),
    ),
    _question(
        "sl2b-b2-25",
        "curriculum",
        "adr-private-arbitration",
        "A private arbitrator issued an award resolving an Ontario licensing dispute and requiring one party to pay $140,000. The losing party refuses to comply and starts a court action asking for the merits to be decided again, while the winner asks the court to enforce the award and stop the new action. What sources and procedural requirements define the court's role in relation to the completed arbitration and the competing relief requested?",
        (
            "provision.arbitration-act-1991-2",
            "provision.arbitration-act-1991-6",
            "provision.arbitration-act-1991-7",
            "provision.arbitration-act-1991-45",
            "provision.arbitration-act-1991-46",
            "provision.arbitration-act-1991-47",
            "provision.arbitration-act-1991-48",
            "provision.arbitration-act-1991-49",
            "provision.arbitration-act-1991-50",
        ),
    ),
    _question(
        "sl2b-b3-10",
        "practice_friction",
        "conference-attendance-authority",
        "In an Ontario Small Claims Court action, the court has given notice of a settlement conference for a corporate plaintiff, an insured corporate defendant, and their counsel. The defendant proposes to send only its lawyer, who may convey offers but cannot approve a settlement without an absent insurer representative. What sources specify who must attend this conference and what decision-making authority an attending representative must have?",
        ("provision.oreg-258-98-13.02",),
    ),
    _question(
        "sl2b-b3-12",
        "curriculum",
        "jury-mode-availability",
        "In an Ontario action arising from a damaged warehouse, the plaintiff seeks monetary compensation and a permanent order restricting the defendant's future use of adjoining land. The plaintiff requested a jury shortly after pleadings closed, and the defendant now challenges that mode of hearing because of the non-monetary relief. What sources determine whether the matter may or must be heard with a jury and the procedural requirements for the request and challenge?",
        (
            "provision.courts-of-justice-act-108",
            "provision.rules-3.02",
            "provision.rules-47.01",
            "provision.rules-47.02",
        ),
    ),
    _question(
        "sl2b-b3-15",
        "curriculum",
        "class-costs-funding",
        "In a proposed Ontario class proceeding, the proposed representative has signed an agreement under which an outside funder will pay legal expenses and cover any adverse costs in exchange for a percentage of recovery. The case has not yet been certified, and the defendant says the arrangement and the representative's potential cost exposure require court scrutiny. What sources and procedural requirements govern approval of this funding arrangement and its relationship to ordinary responsibility for litigation costs?",
        (
            "provision.class-proceedings-act-1992-31",
            "provision.class-proceedings-act-1992-33.1",
        ),
    ),
    _question(
        "sl2b-b3-17",
        "practice_friction",
        "seizure-sale-priority",
        "In an Ontario action, a creditor holds an unpaid judgment and asks to have a printing press at the debtor's Toronto workshop seized and sold. The debtor says the press is leased and essential to earning income, while a bank claims an earlier registered interest in it. What sources set out the route for seizure and sale and the requirements for resolving ownership, any exemption, and priority among competing claims?",
        (
            "provision.rules-43.01",
            "provision.rules-43.02",
            "provision.rules-43.03",
            "provision.rules-43.04",
            "provision.rules-60.07",
            "provision.rules-60.13",
            "provision.execution-act-2",
            "provision.execution-act-3",
            "provision.execution-act-8",
            "provision.oreg-657-05-1",
            "provision.oreg-657-05-2",
            "provision.oreg-657-05-3",
            "provision.oreg-657-05-4",
            "provision.personal-property-security-act-11",
            "provision.personal-property-security-act-19",
            "provision.personal-property-security-act-20",
            "provision.personal-property-security-act-30",
        ),
    ),
    _question(
        "sl2b-b3-20",
        "curriculum",
        "class-carriage",
        "In an Ontario dispute, two proposed class proceedings filed weeks apart seek recovery for the same alleged fee on behalf of substantially overlapping customers. Each has different counsel and a different proposed representative, and both claim to offer the better route for the group. What sources and procedural requirements govern how the court chooses which competing proceeding will move forward?",
        (
            "provision.class-proceedings-act-1992-13.1",
            "provision.scj-civil-pd-77",
            "provision.scj-civil-pd-78",
            "provision.scj-civil-pd-78-carriage-model-order",
        ),
    ),
    _question(
        "sl2b-b3-24",
        "practice_friction",
        "interlocutory-leave",
        "In an Ontario action, an associate judge ordered the plaintiff ten days ago to answer disputed discovery questions, disclose a confidential pricing file, and pay motion costs, while the underlying case continues toward trial. The plaintiff says the order applies the wrong legal test and that disclosure cannot later be undone. What sources determine whether permission to appeal is required and the procedural requirements, forum, and timing for seeking it?",
        (
            "provision.courts-of-justice-act-17",
            "provision.courts-of-justice-act-133",
            "provision.rules-3.02",
            "provision.rules-62.01",
        ),
    ),
    _question(
        "sl2b-b3-30",
        "practice_friction",
        "trial-exhibit-agreement",
        "In an Ontario action with trial three months away, the plaintiff proposes to use email printouts, phone photographs, and business records as exhibits. The defendant admits receiving some emails but disputes who created others and objects to the photographs and records; the parties disagree about which custodians or authors must testify. What sources and procedural requirements govern addressing authenticity and admissibility before trial, including what may be resolved by admissions and what still requires a witness?",
        (
            "provision.evidence-act-34.1",
            "provision.evidence-act-35",
            "provision.rules-51.01",
            "provision.rules-51.02",
            "provision.rules-51.03",
            "provision.rules-51.04",
        ),
    ),
    _question(
        "sl2b-b4-05",
        "curriculum",
        "small-claims-route",
        "A Hamilton repair shop wants to recover $38,000 in unpaid invoices and an order returning a diagnostic machine worth $7,000 from a customer in St. Catharines. What sources and jurisdictional requirements determine whether this Ontario claim belongs in Small Claims Court and where it may be started?",
        (
            "provision.courts-of-justice-act-23",
            "provision.oreg-626-00-1",
            "provision.oreg-258-98-6.01",
            "provision.oreg-258-98-6.02",
            "provision.oreg-258-98-7.01",
        ),
    ),
    _question(
        "sl2b-b4-11",
        "curriculum",
        "remote-hearing-mode",
        "An Ontario summary-judgment motion will rely on affidavits and examination transcripts. One self-represented participant has unreliable internet and needs live captioning; the record also contains private medical information, and the parties disagree between video and an in-person hearing. What sources and fairness requirements govern the court's choice of hearing mode?",
        (
            "provision.rules-1.08",
            "provision.scj-civil-pd-50",
            "provision.scj-civil-pd-55",
            "provision.scj-civil-pd-56-6",
            "provision.scj-civil-pd-56-7",
        ),
    ),
    _question(
        "sl2b-b4-12",
        "curriculum",
        "medical-examination",
        "An Ontario plaintiff alleges that a collision caused lasting vertigo and cognitive symptoms. The defence seeks an examination by a neurologist after the plaintiff attended an earlier functional assessment arranged by an insurer, and the plaintiff will not consent. What sources and procedural requirements govern whether the further examination can be compelled and on what terms?",
        (
            "provision.courts-of-justice-act-105",
            "provision.rules-33.01",
            "provision.rules-33.02",
            "provision.rules-33.03",
            "provision.rules-33.04",
            "provision.rules-33.05",
        ),
    ),
    _question(
        "sl2b-b4-20",
        "curriculum",
        "simplified-procedure-route",
        "An Ontario corporation filed a claim on June 10, 2026 seeking $180,000 in damages and an injunction; the defendant now proposes a $260,000 counterclaim. The case involves four experts and extensive records. What sources and procedural requirements determine whether the simplified court procedure applies and what must happen if the pleadings place the case outside it?",
        (
            "provision.rules-14.03.1",
            "provision.rules-76.01",
            "provision.rules-76.02",
            "provision.ontario-civil-form-76a.body",
        ),
    ),
    _question(
        "sl2b-b4-27",
        "curriculum",
        "discovery-transcript-use",
        "At discovery in an Ontario action, the defendant company's representative said no safety inspection occurred. At trial, another company witness is expected to say an inspection did occur, and the plaintiff wants to use the earlier answer both as evidence against the company and to challenge the witness. What sources and procedural requirements distinguish those uses of the discovery transcript?",
        (
            "provision.rules-31.11",
            "provision.evidence-act-20",
        ),
    ),
    _question(
        "sl2b-v2-b1-08",
        "practice_friction",
        "case-conference-attendance",
        "In an Ontario action, the court directs a case conference about the action's schedule and unresolved procedural issues to be held by video. The corporate defendant's lawyer plans to attend, but the company representative can join only by telephone and may discuss facts but cannot approve a settlement over $10,000; any greater authority rests with an executive who is not scheduled to participate. What Rules govern who must participate, the specified attendance method, and access to the person whose approval is required?",
        (
            "provision.rules-1.08",
            "provision.rules-50.13",
        ),
    ),
    _question(
        "sl2b-v2-b2-24",
        "practice_friction",
        "court-timetable-variation",
        "At a court-ordered case conference in an Ontario action, the court establishes a timetable requiring the plaintiff's expert report by October 1. Ten days before the deadline, a laboratory fire destroys the test samples. The plaintiff asks for 60 more days to obtain replacement data, the defendant will not agree, and the existing trial date may be affected. What Rules govern changing the court-established timetable in light of the new facts?",
        (
            "provision.rules-3.04",
            "provision.rules-50.13",
            "provision.rules-53.03",
            "provision.rules-59.06",
        ),
    ),
)
