# Ontario Civil Procedure Palace

This context names the reviewed editorial structures used to navigate Ontario
civil procedure without presenting a generated legal answer.

## Language

**Palace**:
The bounded graph of issue rooms used for procedural discovery and navigation.
_Avoid_: Knowledge graph, workflow engine

**Issue room**:
A scoped editorial map of one procedural area, including its routing language,
relationships, coverage, and express limits.
_Avoid_: Topic, question, answer template

**Top-level room**:
The root issue room for one lifecycle or domain map. Deeper rooms may later
belong to it; a map is not a separate editorial object.
_Avoid_: Category, map object

**Cross-cutting room**:
An issue room for a recurring concept that can affect several top-level rooms
without belonging exclusively to any one of them.
_Avoid_: Utility room, global rule

**Skeleton room**:
An issue room with high-level routing content and skeleton coverage. It makes
no completeness claim and states no legal rule or outcome.
_Avoid_: Empty room, completed map

**Deep path**:
A selected chain of rooms deepened with reviewed propositions, sources,
premise checks, and applicable forms or deadline formulas.
_Avoid_: Workflow, use case

**Retrieval path**:
A bounded way for an ordinary question to surface reviewed material, either
through an issue room or as a direct source hit. Answer generation belongs to
the calling model.
_Avoid_: RAG method, answer pipeline

**Lexical hit**:
An indexed record match that identifies the fields which matched and retains
its retrieval score. It may contribute to a room hit or a direct source hit.
_Avoid_: Answer, semantic match

**Room hit**:
An issue room selected from lexical hits and returned with its directly
grounded reviewed material.
_Avoid_: Answer, generated topic

**Grounding**:
Exact reviewed material reached through authored relationships from a selected
room or record. Grounding does not infer that the material answers the question.
_Avoid_: Generation, relevance judgment

**Direct source hit**:
A verified official-source provision selected independently of room grounding
and not already represented by a returned room.
_Avoid_: Generated citation, answer source

**Coverage**:
The declared depth of an issue room: skeleton, partial, or reviewed. It is
separate from whether the room and its cited source have been verified.
_Avoid_: Verification, confidence

**Verification status**:
Whether the room and its cited source are accepted as current or still require
review. It does not describe coverage depth.
_Avoid_: Coverage, confidence

**Candidate release**:
A proposed Ontario editorial release that remains subject to review and is not
yet accepted as legal information.
_Avoid_: Draft artifact, example release

**Promotion**:
Deliberate editorial acceptance of a candidate release for high-level
navigation. Promotion does not by itself deepen coverage or verify legal
content.
_Avoid_: Publication, verification

**Rule group**:
The capital-R collection of provisions sharing the number to the left of the
decimal point, such as Rule 1 containing rules 1.01 to 1.09.
_Avoid_: Rule provision, category

**Rule provision**:
One numbered rule within a Rule group, such as rule 1.01. It is the lossless
source parent for every subdivision below that number.
_Avoid_: Rule group, subrule

**Rule address**:
The ordered citation path from a Rule provision through its subdivisions, such
as 1.01 (2) (c) (iii).
_Avoid_: Record id, source position

**Rule subdivision**:
One addressable subrule, clause, subclause, paragraph, or definition at a Rule
address. A subdivision owns its wording but not the wording of its descendants.
_Avoid_: CSS class, text chunk

**Amendment passage**:
An official dated amendment note together with its attached prospective
wording. It targets a Rule address but is not part of the current subdivision
hierarchy.
_Avoid_: Child subdivision, future consolidation
