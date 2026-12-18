# Ontario Civil Procedure agent instructions

Keep documentation and interfaces small. Let executable behavior establish the
supported scope.

The primary product goal is for a language model using the MCP tools to find
reviewed Ontario civil-procedure material and exact official sources better than
the same model searching the web. Beating literal search within a known document
is secondary. Questions go to the model; MCP remains read-only retrieval and
navigation, not a question-answering or research-orchestration layer. Do not
require callers to know Palace issue ids before they can search, and do not give
benchmarked models expected issue ids or prescribed tool-call sequences.
Comparisons must give the MCP and web arms the same user question with
comparable model and reasoning budgets; only their retrieval access should
differ. Do not improve benchmark results by copying benchmark wording into
aliases, cues, graph edges, tool instructions, or other question-specific
retrieval fixtures.

This repository is standalone. Do not import from, copy from, or create runtime
dependencies on private, archived, or sibling repositories. Those materials may
be used only as architecture or research leads when the implementation plan
expressly permits it.

Until reviewed Ontario records are deliberately promoted, committed examples
must be obviously synthetic and must not be presented as legal information.

Do not add matter state, user histories, journals, approvals, provider actions,
or other stateful-litigation behavior. The MCP adapter must remain a later thin
adapter over direct Python behavior.

Do not write tests or contracts merely to restate implementation structure.
Checks should exercise observable compilation, navigation, grounding, refusal,
or calculation behavior through a public interface.
