# Source-led question research

The [active corpus](../agent_checks/source_led_question_corpus.py) contains 52
Ontario civil-procedure development questions: 24 from a curriculum/lifecycle
lane and 28 from a practice-friction lane. Each question names its task family
and the reviewed current official records needed to research it.

The research supplied topic inspiration, not question wording or answers:

- curriculum and lifecycle coverage came from the
  [NCA Civil Procedure syllabus](https://nca.legal/wp-content/uploads/2026/04/Civil-Procedure-2024_FT.pdf)
  and [An Introduction to Civil Procedure: Readings](https://www.canlii.org/w/canlii/2021CanLIIDocs82.pdf);
- practical friction came from the
  [Civil Rules Review final report](https://www.ontariocourts.ca/scj/files/pubs/2025-11-25-final-policy-proposal-accessible.pdf),
  selected [Civil Procedure and Practice in Ontario](https://www.canlii.org/en/commentary/66972/)
  headings, public
  [Law Society CPD metadata](https://lso.ca/about-lso/great-library), and
  [uOttawa module titles](https://www.uottawa.ca/faculty-law/common-law/dispute-resolution-professionalism/teaching-materials/downloads); and
- the NCA sample exam influenced only general factual density and lookup form.
  No prose, facts, party relationships, issue bundle, or subquestion structure
  was copied or recognizably adapted.

Secondary materials were never answer oracles. The initial draft pool was
frozen before current official-source review. The active development corpus is
versioned: two carried-over scenarios were later corrected when review showed
that their facts did not activate the retained minimum sources, and expected
records are corrected when official sources show that an oracle is over- or
under-inclusive. Of 120 drafts, 74 were answerable from current official
sources; 50 are supported by the present registry, 24 remain source backlog,
and 46 were excluded rather than rewritten or replaced. The active corpus also
retains the two corrected questions from the preceding development round.

The corpus is checked-in development data. It is not a holdout, a sample of
practitioner demand, or evidence about personal-network performance.

## Ordinary civil questions

The [290-question bank](../agent_checks/ordinary_civil_questions.yaml) uses
everyday situations, including missing facts and one tribunal coverage limit.
Version 5 adds ninety-one questions covering calendar deadlines, mediation,
applications, representation, evidence and further enforcement steps. The
preceding 199 questions are unchanged. Each batch's wording was frozen before
selecting the [separate source expectations](../agent_checks/ordinary_civil_oracles.yaml).
The [research record](../agent_checks/ordinary_civil_research.yaml) records topic
sources, hashes, agent review and mechanical-check results. This is synthetic
development material. Two 30-question paired pilots have been run; the latest
uses shared Ontario context and broader grading evidence. The
[evaluation findings](evaluation.md#ordinary-civil-answer-pilot) retain the
completed source-based adjudication of all 60 retained answers, including the
oracle v6 correction to ordinary-211's filing-portal scope. The follow-up was
unblinded agent review, with no answer regeneration or production retrieval
tuning. A broader comparison still needs grader validation on separately
selected questions. Eleven frozen
questions remain in the
[source backlog](../agent_checks/ordinary_civil_source_backlog.yaml): discovery
observers, address updates and nine regional-practice situations. Regional
pinpoint records lack passage text for the judge context. All 290 active
questions resolve to records containing source text.

The existing `load_answer_holdout` and `judge_prompt` functions consume these
files with the civil profile. Judge sources are supporting context, not a
checklist of IDs every answer must retrieve. The N4 case is an MCP coverage
diagnostic; it needs a separate LTB oracle before comparative answer scoring.
The foreign-service question likewise tests Ontario's gateway; comparative
scoring needs destination and treaty evidence. The preliminary answer runner
accepts a frozen selection with `--design ordinary-civil --selection PATH`;
its default registered 48-case design stays separate. The
[`ordinary_civil_pilot.json`](../agent_checks/ordinary_civil_pilot.json) selection
contains 30 development questions chosen before candidate generation, excluding
the two diagnostics. The pilot uses one repeat with the same model and reasoning
settings for both retrieval arms.
The full legislation check and committed review-record validation passed on
September 4, 2026 after refreshing all ten authorities. The refresh corrects
CJA headings and derived records; the bank's cited text is unchanged. Rules and
operational-source checks also passed. Details are in the research record.

## Family procedure research gate

Research for the family bank was completed before question drafting. Free
sources were screened for provenance, lawful access, Ontario relevance and
currency. There is enough strong material for the first bank without buying a
textbook, but there is no single open Ontario family-procedure treatise. The
useful coverage is layered.

Current official sources are the only answer oracles. The family release now
indexes the Family Law Rules, all current official form versions, the Ministry's
[family-court guide](https://www.ontario.ca/document/guide-procedures-family-court),
online-filing and court-file-access guidance, the Ontario Court of Justice's
family, Case Center, child-protection, trial and scheduling guides, the Superior
Court's
[provincial family direction](https://www.ontariocourts.ca/scj/areas-of-law/family/family-pd/),
the [Divisional Court](https://www.ontario.ca/document/guide-procedures-divisional-court-appeals)
and [Court of Appeal](https://www.ontariocourts.ca/coa/how-to-proceed-court/civil-family/family-law-appeals/)
guides, and official specialist guidance for the Children's Lawyer, support
enforcement, arbitration, interjurisdictional support, international child
abduction and secure treatment. The
[family bank](../agent_checks/family_question_bank.yaml) uses 96 questions across
12 lanes, with every expected record resolved from a readable source pinpoint
when the bank loads.

The researched Superior Court family-case PDF, regional directions, governing
statutes and support tables remain possible later additions. The first bank does
not depend on them. Legal Aid Ontario's
[family and child-protection roster material](https://www.legalaid.on.ca/documents/material-for-review-by-roster-members/)
was used only to check topic coverage.

No comparable current public procedural guide was found for adoption, openness
orders or court-ordered name changes. Those topics can still be tested, but
only from their current legislation, Family Law Rules and official forms.

The following free sources may shape coverage and difficulty, but never supply
an expected answer:

- the January 2026 [NCA Family Law syllabus](https://nca.legal/wp-content/uploads/2026/04/Family-Law-Canada-2026_FT.pdf)
  supplies the best public law-school-level curriculum; Ontario law-school
  searches found public course descriptions, but no comparable complete and
  current course pack;
- the free, self-paced [Canadian School for Family Litigants](https://representingyourselfcanada.com/the-new-school-for-family-litigants/),
  the Canadian Judicial Council's [Family Law Handbook](https://cjc-ccm.ca/sites/default/files/documents/2021/Family%20Handbook%20-%20EN%20MASTER%20rev1%202021-06-03.pdf),
  and Ontario's [Mandatory Information Program outline](https://www.ontario.ca/document/guide-procedures-family-court/required-steps-family-court)
  supply general skills and topic coverage, while CLEO's
  [Guided Pathways](https://stepstojustice.ca/guided-pathways-home/)
  and [2026 first-steps course](https://cleoconnect.ca/resource/yourlegalrights/first-steps-in-family-court-children-support-and-property/)
  expose realistic sequencing, form bundles and self-represented-user friction;
- CanLII's 2026 [Child Support Law in Canada](https://canlii.ca/t/7nsqj)
  supplies practitioner-level issue dimensions; and
- Justice Canada's [HELP Toolkit](https://www.justice.gc.ca/eng/fl-df/help-aide/toc-tdm.html),
  the 2020 second edition of Linda Neilson's
  [domestic-violence ebook](https://canlii.ca/t/ng),
  [FLEW's multilingual Ontario materials](https://onefamilylaw.ca/) and
  selected free [Luke's Place resources](https://lukesplace.ca/resources/)
  keep family violence, safety, concurrent proceedings and vulnerable users in
  scope.

The research supports separate coverage of forum and commencement; service,
filing and court records; disclosure, experts and evidence; conferences,
motions, settlement, trial, costs and enforcement; child protection, adoption,
openness and secure treatment; parenting, divorce and name changes; family
arbitration; support calculation and cross-border support; international
child abduction; children's participation and family violence; and regional,
appellate and case-management procedure. Questions should test intersections
between those lanes, not reproduce source headings.

The NCA sample exam is excluded because it expressly forbids reproduction. Paid
or credential-restricted Law Society, Osgoode and Legal Aid training is not
needed for the first bank. Older Ontario books may reveal enduring topics but
cannot drive current procedure, and out-of-province manuals cannot establish
Ontario procedure. Blogs, student notes and casual posts are not research
inputs, and case law remains outside project scope.
