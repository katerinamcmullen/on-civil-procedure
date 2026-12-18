# Evaluation

The question banks and runners live under `agent_checks/`. MCP and web receive
identical questions, models, reasoning budgets, and response schemas; only
retrieval access differs. These are development corpora, not independent
accuracy samples.

The Codex harness disables skill instructions in both arms: these retrieval-only
runs cannot use skills, so their instructions would add unrelated input tokens.
It also disables app connectors so an account's unrelated tool catalogue does
not enter either arm.
Assigned MCP servers must finish startup before answering; a failed startup
aborts the attempt instead of silently leaving the model without its tools.
Set `ONTARIO_BENCHMARK_MODEL_CATALOG` to a validated Codex model-catalogue JSON
file to pin the same model descriptors for answering and grading runs.

The Claude Code harness answers in print mode from an empty directory without
saved sessions, settings files, skills, auto-memory or `CLAUDE.md`. The web arm
keeps only `WebSearch` and `WebFetch`; the MCP arm keeps no built-in tools and
loads only its assigned server. It can run on the Anthropic API or Amazon
Bedrock; Claude Code on Bedrock has no `WebSearch`, so a web arm there refuses
to start. Host variables for nested sessions, credentials, effort and
non-blocking MCP startup are removed, and an attempt stops before answering if
its startup catalogue lacks an assigned tool or includes any other. Reported
tokens total every model the session used, with other models also shown apart.

When comparing source variants, keep frozen snapshots under `.private/` and
verify their full source hashes and imported package paths for each answer.
Exclude both sides of a pair if source isolation fails.

## Claude comparison: 2026-10-26

Claude Sonnet 5.5 and Opus 5.5 at High effort answered the same 290 questions
and repeat selection in Claude Code 2.1.311, with the frozen inputs, prompts,
schema, time limit and seeded order of the Astra comparison below. The MCP arm
ran on Amazon Bedrock and the web arm on the Anthropic API, collected one after
the other, so arm order was not counterbalanced. The Opus web arm stopped at a
fixed spend cap after 250 first answers in seeded order and no repeats; Opus
arm comparisons use only those 250 questions. Grading, review and adjudication
followed the Astra protocol: 574 reviews and 412 adjudications for Sonnet, 481
and 380 for Opus. One invalid review, in which the judge called a tool, was
rerun. Fifteen MCP answers called a tool name the session did not serve; each
call was rejected and the answers were kept. Receipts matched the raw Claude
Code result events for all 1,294 answers. No practitioner reviewed the answers.

First answers; intervals are MCP − web:

| Measurement | Sonnet MCP | Sonnet web | Sonnet interval | Opus MCP | Opus web | Opus interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Questions | 290 | 290 | | 250 | 250 | |
| Mean normalized rubric score | 88.0% | 82.9% | +5.1 pp (+2.8 to +7.5) | 91.1% | 85.9% | +5.2 pp (+3.0 to +7.4) |
| Fully valid answers | 150 | 80 | +24.1 pp (+17.6 to +30.3) | 144 | 86 | +23.2 pp (+16.0 to +30.0) |
| All five validity gates passed | 203 | 121 | +28.3 pp (+20.7 to +35.5) | 176 | 113 | +25.2 pp (+17.6 to +32.8) |
| Material-accuracy failures | 73 | 117 | | 60 | 95 | |
| Predefined critical errors | 2 | 4 | | 2 | 4 | |
| Input + output tokens | 17,263,072 | 72,010,807 | 76.0% lower (74.0%–78.0%) | 23,471,550 | 64,406,219 | 63.6% lower (59.7%–67.1%) |
| Uncached input tokens | 7,060,713 | 45,756,050 | 84.6% lower (83.4%–85.7%) | 6,902,828 | 37,067,382 | 81.4% lower (79.6%–83.0%) |

MCP used fewer tokens on 283 of 290 Sonnet pairs and 236 of 250 Opus pairs.
Tokens total every model a session used, including Haiku 5.5 for web page
reading. Answer time is omitted: it depends on provider and collection date.

Model families differ more in grading than these arm comparisons. On all 290
MCP first answers, material-accuracy failures were 73 for Sonnet and 67 for
Opus against 7 for Astra, and the Claude reviews disagreed with first grades
far more often. Grader prompts included local evidence paths naming the model
family, though never the arm, so cross-model differences may reflect grading
as well as answers. Compare arms within a model, not models with each other.

## Astra comparison: 2026-09-23

GPT-6 Astra at High effort answered all 290 ordinary-civil development questions
in Codex CLI 0.156.0, once with native live web search and once with only the
frozen civil release over readable MCP
([model](https://developers.openai.com/api/docs/models/gpt-6-astra)). Each answer
started in a fresh session without local question banks, keys, history, skills
or unrelated tools, and the model chose its own searches and MCP calls. Both arms
had the same instructions, 12,000-character answer schema and 600-second limit.
Question order was seeded and arm order counterbalanced. Setup trials were
excluded, as was an early 43-answer batch in which the CLI sometimes started
without the MCP tools; the required-startup check above prevented that for every
collected answer. Failed attempts and timeouts were kept as outcomes.

The [58-question repeat selection](../agent_checks/ordinary_civil_repeat_selection.json)
added one more answer per arm, for 696 answers. It was chosen before collection
from the bank's existing challenge kinds by a deterministic hash ranking, with at
least one question per stratum. First answers give the primary comparison;
repeats measure reliability and are not treated as independent questions.

GPT-6 Sol at extra-high graded every answer without model or arm labels, using
the same reviewed question-specific evidence for both arms; valid authorities
outside the MCP corpus could earn full credit. Judge-only supplemental evidence
covered the LTB question `ordinary-12` and the destination/treaty question
`ordinary-44`. Fresh-context model reviews covered 373 answers, including every
serious or disputed finding and a balanced sample of the rest, and all 163
decision disagreements were adjudicated against the sources. No practitioner
reviewed the answers. Answers, assessments and event logs remain private.

First answers to all 290 questions:

| Measurement | Readable MCP | Web | MCP − web (95% interval) |
| --- | ---: | ---: | ---: |
| Mean normalized rubric score | 89.5% | 89.4% | +0.09 pp (−1.12 to +1.29) |
| Fully valid answers | 174 | 169 | +1.72 pp (−2.76 to +6.21) |
| All five validity gates passed | 269 | 275 | −2.07 pp (−5.52 to +1.38) |
| Material-accuracy failures | 7 | 7 | |
| Predefined critical errors | 0 | 0 | |
| Input + output tokens | 28,610,734 | 76,521,291 | 62.6% lower (59.8%–65.2%) |
| Uncached input tokens | 6,548,138 | 13,881,704 | 52.8% lower (50.2%–55.3%) |
| Mean answer time | 49.1 s | 76.4 s | |

MCP used fewer tokens on 278 of the 290 question pairs. This is a large
reported token reduction without a clear rubric-score difference. Intervals are
paired bootstraps over questions. Latency is exploratory: eleven answers had
UTC/host-timer gaps consistent with host suspension. Token counters are not
measured charges. The judge shares Astra's provider, and answer wording can
reveal retrieval access despite withheld labels.

Google AI Mode, ChatGPT Free and Claude Free are to answer the same bank and
repeat selection later, adding 1,044 answers. Use the actual free products and
record visible settings, dates, limits and fallbacks. Score their visible answers
and citations; hidden tool use and unavailable tokens remain unknown, never zero.
These are product comparisons, not controlled retrieval pairs. The bank remains
reused development material, not an independent holdout.

## Luna comparison: 2026-09-11

This comparison used 16 new agent-authored questions, with one answer per
arm from `gpt-5.6-luna` at medium reasoning. Runs were sequential with alternating
arm order. `gpt-5.6-sol` at high reasoning graded the answers against the same
pooled reviewed sources, without arm labels. The questions were reserved from
candidate development, although their underlying legal Rules were not all
previously unseen.

The primary comparison covers the 14 questions within the civil corpus:

| Measurement | Readable MCP | Web |
| --- | ---: | ---: |
| Input tokens | 882,606 | 1,859,002 |
| Uncached input tokens | 304,046 | 508,602 |
| Mean answer time | 30.0 s | 45.3 s |
| Answer points | 53/56 | 50/56 |
| Fully valid answers | 10/14 | 6/14 |
| Material-accuracy failures | 1 | 3 |
| Material accuracy unassessable | 0 | 3 |

MCP used 52.5% less input, 40.2% less uncached input, and 33.8% less answer time.
Across all 16 questions, including two outside the corpus, input was 35.5% lower
and answer time 27.0% lower. The boundary cases were separated before generation;
they remain part of these overall totals.

This is a small, model-graded sample. Unassessable web claims often rely on case
law outside the reviewed corpus and are not counted as wrong answers. These
results do not establish general legal accuracy.

No additional experimental retrieval variant met the combined token-and-quality
gate. Precomputed room embeddings improved offline source coverage, but their
eight-question answer screen increased input 29.6% and reduced fully valid
answers from 4 to 3. The existing exact lookup and optional readable output were
retained.

Private question banks and their grading keys remain under `.private/`, including
the final pair at `optimization-2026-09-11/fresh-confirmation-{questions,oracles}.json`.
These are now used evaluation material, not untouched holdouts. Raw reports,
experimental programs, archives, and generated registries are not retained;
historical artifact references in the question metadata may no longer resolve.

## Scoring

`citations-only-v1` awards one point per required source and pinpoint.
Operational questions also earn one point for complete citation selection with
no unaccepted extras. Source-led questions use minimum-source oracles and have
no selection bonus. URLs are unscored diagnostics; official-source preflight
checks remain. MCP evidence completeness measures full results returned to the
host. Codex can truncate output before the model sees it, so this is not proof
of model-visible evidence. Answer prose is scored only by the separate
answer-evaluation runners.

The 2026-09-11 comparison of exact-source lookup plus readable delivery against
the earlier MCP snapshot used 24 reserved development questions. Reported input
tokens fell 21.7% and uncached input fell 25.1%; answer points rose from 75 to 77
out of 96, and fully valid answers from 9 to 12. The accuracy evidence is mixed:
material-accuracy failures rose from 2 to 6, and each version had one critical
error. Quality uncertainty intervals include regression; this is not a claim of
better answer accuracy or a fresh comparison with web retrieval. Readable
delivery is opt-in.

A subsequent exact citation-list/range candidate passed an 8-question screen but
failed its 16-question confirmation against readable MCP: input rose 1.5% and
uncached input rose 9.5%; fully valid answers stayed at 8/16. Points rose from
55 to 57/64. Both versions had 15 material-accuracy passes; the baseline had one
failure and the candidate one unassessable judgment. Token uncertainty intervals
include improvement and regression.
The candidate was not promoted. These questions were unused in retained
evaluation history but came from the same development bank.

Structured-payload evidence diagnostics require the default MCP mode. The
readable trials use answer grading against frozen source context and separate
checks that the readable output preserves the retrieved sources.

## Measurements

Each paired retrieval suite writes one JSON report at its `--output` path. It
contains each answer, citation scores, evidence diagnostics, total elapsed time,
reported input/cached-input/output/reasoning tokens, and tool measurements:

- Call and failure counts, with incomplete calls identified separately.
- Per-call start, finish, and elapsed time observed by the client.
- Per-call response bytes when the client exposes the returned payload.
- Per-tool totals and the number of calls with available timing/size data.

Client intervals include transport and do not isolate model inference or server
execution. Overlapping call durations are summed work, not answer wall time.
Unavailable measurements remain null. Cached input is included in input tokens;
reasoning output is included in output tokens.

Raw tool payloads and event logs are not duplicated into the report. The paired
runner removes its temporary execution files after assembling the report. Prior
benchmark reports and generated review bundles have been deleted.
