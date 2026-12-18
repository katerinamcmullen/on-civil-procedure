# Ontario Court Procedure Retrieval

An MCP server that lets an AI assistant look up Ontario and federal court
procedure: rules, forms, practice directions and the steps that connect them.
Answers come with the exact official text, a link to it, and the date it was
checked.

It runs on your own computer, only reads, and stores nothing about your
questions. It contains no AI model and no caselaw.

> **Legal information, not legal advice.** The records were checked against
> official sources in August and September 2026. Rules change, so follow the
> official link before relying on anything here.

## Does it help?

In our own test, models answered 290 everyday civil procedure questions twice:
once with this server and once with live web search.

<img src="docs/images/benchmark.png" width="700" alt="Bar charts comparing this server with live web search. Scores: Claude Sonnet 5.5 88.0% against 82.9%, Claude Opus 5.5 91.1% against 85.9%, GPT-6 Astra 89.5% against 89.4%. Tokens per question: 60K against 248K, 94K against 258K, 99K against 264K.">

| Model | Score with this server | Score with web search | Tokens used |
| --- | ---: | ---: | ---: |
| Claude Sonnet 5.5 | 88.0% | 82.9% | 76% fewer |
| Claude Opus 5.5 (250 questions) | 91.1% | 85.9% | 64% fewer |
| GPT-6 Astra | 89.5% | 89.4% (no clear difference) | 63% fewer |

A model did the grading, no practitioner reviewed the answers, and the
questions were also used during development. The
[evaluation note](docs/evaluation.md) has the method, limits and full results.

## Set it up

You need Python 3.12 or newer.

```shell
git clone https://github.com/katerinamcmullen/on-civil-procedure.git
cd on-civil-procedure
python3 -m venv .venv
.venv/bin/pip install .
mkdir -p build
.venv/bin/python -c 'from ontario_civil_procedure import build_profile; build_profile("data/profiles/ontario-civil-procedure-v1.yaml", "build/civil")'
```

The last step builds the civil registry, about 140 MB, into `build/civil`. That
folder must not exist yet. Then connect it to your assistant. For Claude Code:

```shell
claude mcp add ontario-court -- "$PWD/.venv/bin/ontario-court-mcp" "$PWD/build/civil" --readable
```

Other MCP clients can run the same command over stdio. Leave out `--readable`
if your client wants structured JSON instead of text.

Then ask something like "How long do I have to deliver a statement of defence in
Ontario?"

## What it covers

Build whichever profile you need by changing the file name in the build step.
Each server process serves one profile.

| Profile in `data/profiles/` | Covers |
| --- | --- |
| `ontario-civil-procedure-v1.yaml` | Civil, estates, Small Claims Court, construction, insolvency and regional practice |
| `ontario-family-procedure-v1.yaml` | Family Law Rules, forms and official guidance |
| `ontario-criminal-procedure-v1.yaml` | Federal criminal statutes with Ontario rules, forms and regional procedure |
| `canada-federal-courts-procedure-v1.yaml` | Federal Court and Federal Court of Appeal |
| `canada-federal-court-immigration-procedure-v1.yaml` | Citizenship, immigration and refugee matters in the Federal Courts |

No profile is a complete account of its area.
[`data/source-universe.yaml`](data/source-universe.yaml) records what was
included and left out.

## Tools

| Tool | Use it to |
| --- | --- |
| `search_palace` | Search topics and official sources in ordinary words |
| `explore_issue` | Open one topic with its forms, sources and neighbours |
| `explore_issue_journey` | Follow the procedural steps connected to a topic |
| `confirm_rule` | Get the exact text of a rule |
| `get_authority` | Read or search one statute, regulation or direction |
| `get_calculation_basis` | Get the rule and calendar behind a deadline; it doesn't calculate the date |

## Use it from Python

Build into an absent destination, then use the generated registry read-only:

```python
from pathlib import Path

from ontario_civil_procedure import Registry, build_release, search_palace

Path("build").mkdir(exist_ok=True)
artifacts = build_release(
    "examples/non_legal_release",
    "build/fictional-release",
)

with Registry.open(artifacts.directory) as registry:
    issue = registry.issue("issue.submit-score")
    neighborhood = registry.issue_neighborhood(issue.issue_id)
    hits = search_palace(registry, "How do I submit a score by email?")
```

`compile_release(...)` remains available when only the validated in-memory
release is needed.

The top-level and experimental import boundary is in the
[Python API note](docs/release/python-api.md).

## Development

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) 0.12.5,
then create the locked development environment:

```shell
uv sync --extra dev --locked
uv run --locked pytest
```

After deliberately changing a dependency constraint, update and inspect the
universal lock, refresh the reviewed package/version/licence groups in
`docs/release/dependency-licenses.md` from package Core Metadata, and check the
inventory before committing it:

```shell
uv lock --upgrade
uv sync --extra dev --locked
uv run --locked python scripts/check_dependency_licenses.py
```

The [generated-source ownership note](docs/release/generated-file-ownership.md)
identifies the source families that must be refreshed atomically.

The checked-in evaluators and question corpora live under `agent_checks/`. The
[evaluation note](docs/evaluation.md) describes scoring and the measurements
retained in each report. The newer
[source-led corpus](agent_checks/source_led_question_corpus.py) keeps 52 active
development questions with their research lanes, task families, and reviewed
official-source targets; [its research basis](docs/question-research.md) is documented
separately. The source-resolved
[family bank](agent_checks/family_question_bank.yaml) adds 96 multi-record
development questions without embedding generated provision ids in the data.

## Acknowledgements

This is part of a suite of tools I built and started testing during my summer
program with LSSEP and Statera. Thank you to the Future of Law Lab, Josh
Morrison, U of T Law and LSSEP for the opportunity, and to Josh Lokko and
Statera for his mentorship along the way.

## Licence

The project's own code, documentation and editorial structure are under
[Apache-2.0](LICENSE). You can use them commercially. They come as is, with no
warranty, and the author accepts no liability for their use, as sections 7 and
8 of the licence set out.

**The official text in `data/` is not under that licence.** Much of it,
including court practice directions, is limited to non-commercial reuse unless
the publisher agrees. [`data/README.md`](data/README.md) lists the terms.
The author gives no warranty for that text either, and accepts no liability for
errors, omissions or out-of-date material in it.

This project is not affiliated with or endorsed by any court or government.
