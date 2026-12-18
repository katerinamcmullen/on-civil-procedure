from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal

from ontario_civil_procedure import CompiledRelease, compile_profile, compile_release
from ontario_civil_procedure._elaws import (
    ELAWS_RULES_IDENTITY,
    ElawsDocumentIdentity,
)
from ontario_civil_procedure.model import Authority, AuthorityKind, Provision

from .benchmark_scoring import (
    CITATION_NORMALIZER_SHA256,
    ExpectedBenchmark,
    ExpectedResult,
    ExpectedSourceReference,
)
from .evaluator_identity import evaluator_digest, retrieval_source_digest
from .mcp_web_comparison import (
    McpWebComparison,
    OfficialPageSnapshot,
    OfficialRawSnapshot,
    accepted_source_snapshot,
    comparison_reports,
)
from .operational_question_corpus import FEES_URL, OperationalQuestion
from .operational_research_benchmark import (
    OPERATIONAL_SOURCE_TITLES_BY_AUTHORITY,
    OperationalExpectedBenchmark,
    OperationalReference,
    assemble_operational_comparison_report,
    mcp_prompt,
    operational_equivalent_pinpoints,
    operational_mcp_evidence,
    operational_mcp_failures,
    response_schema,
    score_operational_research,
    web_prompt,
)
from .source_evaluation import URL_IDENTITY_MAP_SHA256
from .source_snapshots import (
    FEES_CONTENT_SHA256,
    RULES_CATALOG_SHA256,
    RULES_CONTENT_SHA256,
)

ROOT = Path(__file__).parents[1]
ONTARIO_SOURCE = ROOT / "data" / "ontario" / "ontario-civil-procedure-v1"

Audience = Literal["practitioner", "public"]
RetrievalStratum = Literal[
    "single-source",
    "multi-aspect",
    "cross-source",
    "close-neighbour",
]
QuestionPartition = Literal["development", "holdout"]
PageSnapshots = Callable[[OperationalQuestion], tuple[OfficialPageSnapshot, ...]]
RawSnapshots = Callable[[OperationalQuestion], tuple[OfficialRawSnapshot, ...]]


@dataclass(frozen=True, slots=True)
class ReviewedRetrievalQuestion:
    scenario_id: str
    topic: str
    audience: Audience
    question: str
    required_provision_ids: tuple[str, ...]
    rationale: str
    reviewed_on: str
    stratum: RetrievalStratum | None = None
    showcase: bool = False
    research_lane: str | None = None
    partition: QuestionPartition | None = None
    citation_pinpoints: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class ReviewedRetrievalSuite:
    benchmark_version: str
    corpus_version: str
    description: str
    temporary_prefix: str
    questions: tuple[ReviewedRetrievalQuestion, ...]
    evaluator_files: tuple[str, ...]
    source: Path = ONTARIO_SOURCE
    rules_identity: ElawsDocumentIdentity | None = ELAWS_RULES_IDENTITY
    rules_catalog_sha256: str | None = RULES_CATALOG_SHA256
    rules_content_sha256: str | None = RULES_CONTENT_SHA256
    source_titles: tuple[str, ...] = ()
    static_page_snapshots: tuple[OfficialPageSnapshot, ...] = ()
    official_raw_snapshots: tuple[OfficialRawSnapshot, ...] = ()
    page_snapshots: PageSnapshots | None = None
    raw_snapshots: RawSnapshots | None = None
    source_references_are_exhaustive: bool = True

    def _selected(
        self,
        case_ids: tuple[str, ...] | None = None,
    ) -> tuple[ReviewedRetrievalQuestion, ...]:
        selected_ids = (
            tuple(question.scenario_id for question in self.questions)
            if case_ids is None
            else case_ids
        )
        by_id = {question.scenario_id: question for question in self.questions}
        unknown = set(selected_ids) - by_id.keys()
        if unknown:
            raise ValueError(f"unknown reviewed question: {', '.join(sorted(unknown))}")
        return tuple(by_id[case_id] for case_id in selected_ids)

    def _runtime_question(
        self,
        question: ReviewedRetrievalQuestion,
    ) -> OperationalQuestion:
        records = _record_index(self.source)
        urls = tuple(
            dict.fromkeys(
                str(records[provision_id][1].official_source)
                for provision_id in question.required_provision_ids
            )
        )
        return OperationalQuestion(
            scenario_id=self._model_response_id(question),
            topic=question.topic,
            audience=question.audience,
            question=question.question,
            official_source_urls=urls,
        )

    def runtime_questions(
        self,
        case_ids: tuple[str, ...] | None = None,
    ) -> tuple[OperationalQuestion, ...]:
        return tuple(self._runtime_question(item) for item in self._selected(case_ids))

    def expected(
        self,
        case_ids: tuple[str, ...] | None = None,
    ) -> OperationalExpectedBenchmark:
        results: dict[str, ExpectedResult] = {}
        provision_ids: set[str] = set()
        authority_ids: set[str] = set()
        form_ids: set[str] = set()
        official_urls: list[str] = []
        for question in self._selected(case_ids):
            runtime = self._runtime_question(question)
            references = self._references(question)
            results[runtime.scenario_id] = ExpectedResult(
                source_references=tuple(
                    ExpectedSourceReference(
                        reference.source,
                        reference.pinpoint,
                        exact_pinpoint=reference.exact_pinpoint,
                        equivalent_pinpoints=operational_equivalent_pinpoints(
                            reference
                        ),
                    )
                    for reference in references
                ),
                source_references_are_exhaustive=(
                    self.source_references_are_exhaustive
                ),
            )
            for reference in references:
                if reference.form_id is not None:
                    form_ids.add(reference.form_id)
                else:
                    provision_ids.add(reference.provision_id)
                    authority_ids.add(reference.authority_id)
            for url in runtime.official_source_urls:
                if url not in official_urls:
                    official_urls.append(url)
        return OperationalExpectedBenchmark(
            common=ExpectedBenchmark(
                results=results,
                required_official_urls=tuple(official_urls),
                require_current_official_urls=True,
            ),
            required_provision_ids=frozenset(provision_ids),
            required_authority_ids=frozenset(authority_ids),
            required_form_ids=frozenset(form_ids),
            acceptable_evidence_ids=self._acceptable_evidence_ids(
                frozenset(provision_ids),
                frozenset(form_ids),
            ),
        )

    def _acceptable_evidence_ids(
        self,
        provision_ids: frozenset[str],
        form_ids: frozenset[str],
    ) -> tuple[tuple[str, frozenset[str]], ...]:
        release = _compiled_release(self.source)
        provisions = {
            provision.provision_id: provision
            for authority in release.authorities
            for provision in authority.provisions
        }
        forms = {form.form_id: form for form in release.forms}
        alternatives: dict[str, frozenset[str]] = {}
        for provision_id in provision_ids:
            provision = provisions[provision_id]
            equivalent_ids = set(_text_containing_ancestors(provision, provisions))
            if equivalent_ids:
                alternatives[provision_id] = frozenset(equivalent_ids)
        for form_id in form_ids:
            content_ids: set[str] = set()
            for reference in forms[form_id].content_refs:
                content_provision_id = reference.provision_id
                if content_provision_id is None:
                    continue
                content_ids.add(content_provision_id)
                content_ids.update(
                    _text_containing_ancestors(
                        provisions[content_provision_id],
                        provisions,
                    )
                )
            if content_ids:
                alternatives[form_id] = frozenset(content_ids)
        return tuple(sorted(alternatives.items()))

    def _references(
        self,
        question: ReviewedRetrievalQuestion,
    ) -> tuple[OperationalReference, ...]:
        records = _record_index(self.source)
        provisions = {provision_id: record[1] for provision_id, record in records.items()}
        citation_pinpoints = dict(question.citation_pinpoints)
        equivalent_pinpoints = {
            provision_id: _citation_equivalent_pinpoints(
                records[provision_id][1],
                provisions,
                authored_pinpoint=citation_pinpoints.get(provision_id),
                accept_text_ancestors=(
                    records[provision_id][0].authority_kind is not AuthorityKind.RULES
                ),
            )
            for provision_id in question.required_provision_ids
        }
        equivalent_pinpoints = _with_shared_heading_equivalents(
            question.required_provision_ids,
            records,
            equivalent_pinpoints,
        )
        return tuple(
            OperationalReference(
                provision_id=provision_id,
                authority_id=records[provision_id][0].authority_id,
                source=_source_title(records[provision_id][0]),
                pinpoint=citation_pinpoints.get(
                    provision_id,
                    records[provision_id][1].pinpoint,
                ),
                equivalent_pinpoints=equivalent_pinpoints[provision_id],
                form_id=_form_id_for_provision(
                    records[provision_id][1],
                    self.source,
                ),
            )
            for provision_id in question.required_provision_ids
        )

    def comparison(self, case_id: str) -> McpWebComparison:
        question = self._selected((case_id,))[0]
        runtime = self._runtime_question(question)
        return McpWebComparison(
            benchmark_id=f"{self.benchmark_version}-{case_id}",
            description=self.description,
            scope=(
                "The same raw question, model, reasoning effort, and structured "
                "source-reporting schema are used on both arms. Only retrieval "
                "access differs. Required source recall, MCP evidence, official "
                "links, and elapsed time are measured; answer prose is retained "
                "for review but is not scored."
                " URLs are diagnostics only and do not affect points or passes."
                + (
                    " Citation selection is scored against an exhaustive oracle."
                    if self.source_references_are_exhaustive
                    else " Additional responsive citations are not scored because "
                    "the oracle identifies only the minimum required sources."
                )
            ),
            temporary_prefix=self.temporary_prefix,
            response_schema=response_schema(
                runtime,
                source_titles=self._allowed_source_titles(),
            ),
            mcp_prompt=lambda: mcp_prompt(
                runtime,
                source_references_are_exhaustive=(
                    self.source_references_are_exhaustive
                ),
            ),
            web_prompt=lambda: web_prompt(
                runtime,
                source_references_are_exhaustive=(
                    self.source_references_are_exhaustive
                ),
            ),
            expected=lambda: self.expected((case_id,)),
            score=score_operational_research,
            mcp_failures=operational_mcp_failures,
            mcp_evidence=operational_mcp_evidence,
            reasoning="medium",
            official_page_snapshots=tuple(
                dict.fromkeys(
                    (
                        *self.static_page_snapshots,
                        *(
                            ()
                            if self.page_snapshots is None
                            else self.page_snapshots(runtime)
                        ),
                    )
                )
            ),
            official_raw_snapshots=tuple(
                dict.fromkeys(
                    (
                        *self.official_raw_snapshots,
                        *(
                            ()
                            if self.raw_snapshots is None
                            else self.raw_snapshots(runtime)
                        ),
                    )
                )
            ),
            oracle_sha256=self._question_oracle_sha256(question),
            evaluator=self.evaluator_metadata(),
            rules_content_sha256=self.rules_content_sha256,
            fees_content_sha256=(
                FEES_CONTENT_SHA256
                if FEES_URL in runtime.official_source_urls
                else None
            ),
            release_source=self.source,
            rules_identity=self.rules_identity,
            rules_catalog_sha256=self.rules_catalog_sha256,
        )

    def _allowed_source_titles(self) -> tuple[str, ...]:
        if self.source_titles:
            return self.source_titles
        return tuple(
            sorted(
                {
                    _source_title(authority)
                    for authority, _ in _record_index(self.source).values()
                }
            )
        )

    def _model_response_id(self, question: ReviewedRetrievalQuestion) -> str:
        ordinal = next(
            index
            for index, candidate in enumerate(self.questions, start=1)
            if candidate.scenario_id == question.scenario_id
        )
        return f"q{ordinal:03d}"

    def _resolved_stratum(
        self,
        question: ReviewedRetrievalQuestion,
    ) -> RetrievalStratum:
        if question.stratum is not None:
            return question.stratum
        authorities = {
            _record_index(self.source)[provision_id][0].authority_id
            for provision_id in question.required_provision_ids
        }
        if len(authorities) > 1:
            return "cross-source"
        if len(question.required_provision_ids) > 1:
            return "multi-aspect"
        return "single-source"

    def evaluator_metadata(self) -> dict[str, str]:
        return {
            "version": self.benchmark_version,
            "evaluator_sha256": evaluator_digest(
                self.benchmark_version,
                agent_files=self.evaluator_files,
            ),
            "retrieval_source_sha256": retrieval_source_digest(),
            "corpus_sha256": self._corpus_sha256(),
            "citation_normalizer_sha256": CITATION_NORMALIZER_SHA256,
            "url_identity_map_sha256": URL_IDENTITY_MAP_SHA256,
        }

    def _corpus_sha256(self) -> str:
        payload = [self._question_oracle_payload(item) for item in self.questions]
        return sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
        ).hexdigest()

    def _question_oracle_sha256(
        self,
        question: ReviewedRetrievalQuestion,
    ) -> str:
        return sha256(
            json.dumps(
                self._question_oracle_payload(question),
                ensure_ascii=False,
                sort_keys=True,
            ).encode()
        ).hexdigest()

    def _question_oracle_payload(
        self,
        question: ReviewedRetrievalQuestion,
    ) -> dict[str, Any]:
        runtime = self._runtime_question(question)
        references = self._references(question)
        return {
            "scenario_id": question.scenario_id,
            "model_response_id": runtime.scenario_id,
            "topic": question.topic,
            "audience": question.audience,
            "stratum": self._resolved_stratum(question),
            "question": question.question,
            "rationale": question.rationale,
            "reviewed_on": question.reviewed_on,
            "showcase": question.showcase,
            "research_lane": question.research_lane,
            **({} if question.partition is None else {"partition": question.partition}),
            "source_references": [
                {
                    "provision_id": reference.provision_id,
                    "authority_id": reference.authority_id,
                    "source": reference.source,
                    "pinpoint": reference.pinpoint,
                    "equivalent_pinpoints": operational_equivalent_pinpoints(reference),
                    **(
                        {}
                        if reference.form_id is None
                        else {"form_id": reference.form_id}
                    ),
                }
                for reference in references
            ],
            "source_references_are_exhaustive": (self.source_references_are_exhaustive),
            "official_source_urls": runtime.official_source_urls,
        }

    def run(self, argv: list[str] | None = None) -> int:
        case_ids = tuple(question.scenario_id for question in self.questions)
        topics = tuple(sorted({question.topic for question in self.questions}))
        strata = tuple(sorted({self._resolved_stratum(q) for q in self.questions}))
        parser = argparse.ArgumentParser(description=self.description)
        parser.add_argument("--model", default="gpt-5.6-luna")
        parser.add_argument("--reasoning", default="medium")
        parser.add_argument("--timeout", type=int, default=300)
        parser.add_argument("--workers", type=int, default=1)
        parser.add_argument("--case-id", action="append", choices=case_ids)
        parser.add_argument("--topic", action="append", choices=topics)
        parser.add_argument("--stratum", action="append", choices=strata)
        partitions = tuple(
            sorted({q.partition for q in self.questions if q.partition is not None})
        )
        if partitions:
            parser.add_argument("--partition", action="append", choices=partitions)
        parser.add_argument("--skip-web", action="store_true")
        parser.add_argument("--counterbalance-arms", action="store_true")
        parser.add_argument("--output", type=Path, required=True)
        args = parser.parse_args(argv)

        if partitions:
            selected_partitions = set(args.partition or ())
            if not selected_partitions:
                parser.error("--partition is required for a partitioned benchmark")
            if len(selected_partitions) != 1:
                parser.error("select exactly one benchmark partition")

        selected = self._selected(tuple(args.case_id) if args.case_id else None)
        if args.topic:
            selected_topics = set(args.topic)
            selected = tuple(q for q in selected if q.topic in selected_topics)
        if args.stratum:
            selected_strata = set(args.stratum)
            selected = tuple(
                q for q in selected if self._resolved_stratum(q) in selected_strata
            )
        if partitions:
            selected = tuple(q for q in selected if q.partition in selected_partitions)
        if not selected:
            parser.error("no reviewed questions selected")
        if args.output.exists():
            parser.error("--output must name a new file")

        reports = comparison_reports(
            tuple(self.comparison(question.scenario_id) for question in selected),
            model=args.model,
            reasoning=args.reasoning,
            timeout=args.timeout,
            skip_web=args.skip_web,
            workers=args.workers,
            counterbalance_arms=args.counterbalance_arms,
        )
        runtime_questions = tuple(self._runtime_question(q) for q in selected)
        metadata = {
            self._model_response_id(question): {
                "case_id": question.scenario_id,
                "stratum": self._resolved_stratum(question),
                "rationale": question.rationale,
                "reviewed_on": question.reviewed_on,
                "showcase": question.showcase,
                **(
                    {}
                    if question.partition is None
                    else {"partition": question.partition}
                ),
                **(
                    {}
                    if question.research_lane is None
                    else {"research_lane": question.research_lane}
                ),
            }
            for question in selected
        }
        report = assemble_operational_comparison_report(
            questions=runtime_questions,
            reports=reports,
            model=args.model,
            reasoning=args.reasoning,
            skip_web=args.skip_web,
            benchmark_version=self.benchmark_version,
            question_corpus=self.corpus_version,
            evaluator=self.evaluator_metadata(),
            source_snapshot=self._source_snapshot(
                runtime_questions,
                sample_case_id=selected[0].scenario_id,
            ),
            question_metadata=metadata,
        )
        report["selection"] = {
            "topics": dict(sorted(Counter(q.topic for q in selected).items())),
            "strata": dict(
                sorted(Counter(self._resolved_stratum(q) for q in selected).items())
            ),
            "showcase_questions": sum(question.showcase for question in selected),
            **(
                {}
                if not any(q.partition is not None for q in selected)
                else {
                    "partitions": dict(
                        sorted(
                            Counter(
                                q.partition for q in selected if q.partition is not None
                            ).items()
                        )
                    )
                }
            ),
            **(
                {}
                if not any(q.research_lane is not None for q in selected)
                else {
                    "research_lanes": dict(
                        sorted(
                            Counter(
                                q.research_lane
                                for q in selected
                                if q.research_lane is not None
                            ).items()
                        )
                    )
                }
            ),
        }
        report["source_reference_policy"] = (
            "exhaustive"
            if self.source_references_are_exhaustive
            else "minimum-required"
        )
        _emit_report(report, args.output)
        if not report["completed"]:
            return 2
        if report.get("comparison_mode") == "mcp_only_diagnostic":
            return 0 if report.get("diagnostic_passed") is True else 1
        return 0 if report.get("claim_passed") is True else 1

    def _source_snapshot(
        self,
        questions: tuple[OperationalQuestion, ...],
        *,
        sample_case_id: str,
    ) -> dict[str, Any]:
        snapshots = {
            snapshot.url: snapshot.content_sha256
            for snapshot in self.static_page_snapshots
        }
        if self.page_snapshots is not None:
            for question in questions:
                for snapshot in self.page_snapshots(question):
                    snapshots[snapshot.url] = snapshot.content_sha256
        accepted = accepted_source_snapshot(self.comparison(sample_case_id))
        accepted["official_pages"] = [
            {"url": url, "content_sha256": digest}
            for url, digest in sorted(snapshots.items())
        ]
        raw_snapshots = {
            snapshot
            for question in questions
            for snapshot in (
                *self.official_raw_snapshots,
                *(() if self.raw_snapshots is None else self.raw_snapshots(question)),
            )
        }
        if raw_snapshots:
            accepted["official_raw_sources"] = [
                {
                    "url": snapshot.url,
                    "content_type": snapshot.content_type,
                    "raw_sha256": snapshot.raw_sha256,
                }
                for snapshot in sorted(raw_snapshots, key=lambda item: item.url)
            ]
        if any(FEES_URL in question.official_source_urls for question in questions):
            accepted["fees_content_sha256"] = FEES_CONTENT_SHA256
            accepted["fees_match_policy"] = "legal-content-equivalent"
        return accepted


def _text_containing_ancestors(
    provision: Provision,
    provisions: Mapping[str, Provision],
) -> frozenset[str]:
    text = provision.text
    if not text:
        return frozenset()
    result: set[str] = set()
    parent_id = provision.parent_provision_id
    while parent_id is not None:
        parent = provisions[parent_id]
        if parent.text and text in parent.text:
            result.add(parent_id)
        parent_id = parent.parent_provision_id
    return frozenset(result)


@lru_cache(maxsize=None)
def _compiled_release(source: Path = ONTARIO_SOURCE) -> CompiledRelease:
    if source.is_file():
        return compile_profile(source)
    return compile_release(source)


@lru_cache(maxsize=None)
def _record_index(
    source: Path = ONTARIO_SOURCE,
) -> dict[str, tuple[Authority, Provision]]:
    return {
        provision.provision_id: (authority, provision)
        for authority in _compiled_release(source).authorities
        for provision in authority.provisions
    }


@lru_cache(maxsize=None)
def _form_ids_by_version(
    source: Path = ONTARIO_SOURCE,
) -> dict[tuple[str, str, str], str]:
    return {
        (
            content_ref.authority_id,
            form.form_number.casefold(),
            form.revised_on.isoformat(),
        ): form.form_id
        for form in _compiled_release(source).forms
        for content_ref in form.content_refs
        if form.revised_on is not None
    }


def _parent_pinpoint_equivalents(provision: Provision) -> tuple[str, ...]:
    if provision.parent_provision_id is not None:
        return ()
    chunk = re.fullmatch(r"(?P<base>.+) — part \d+", provision.pinpoint)
    if chunk is not None:
        return (chunk.group("base"),)
    match = re.fullmatch(
        r"(?P<base>Part [A-Z](?:\.\d+)?, paragraph \d+(?: \([^)]+\))?), .+",
        provision.pinpoint,
    )
    return () if match is None else (match.group("base"),)


def _citation_equivalent_pinpoints(
    provision: Provision,
    provisions: Mapping[str, Provision],
    *,
    authored_pinpoint: str | None,
    accept_text_ancestors: bool,
) -> tuple[str, ...]:
    values = [
        *(
            (provision.pinpoint,)
            if authored_pinpoint is not None
            and authored_pinpoint != provision.pinpoint
            else ()
        ),
        *_parent_pinpoint_equivalents(provision),
        *(
            (form_title,)
            if (form_title := _unique_form_title(provision, provisions)) is not None
            else ()
        ),
        *(
            (
                provisions[ancestor_id].pinpoint
                for ancestor_id in sorted(
                    _text_containing_ancestors(provision, provisions)
                )
            )
            if accept_text_ancestors
            else ()
        ),
    ]
    return tuple(
        dict.fromkeys(
            value
            for value in values
            if authored_pinpoint is None or value != authored_pinpoint
        )
    )


def _unique_form_title(
    provision: Provision,
    provisions: Mapping[str, Provision],
) -> str | None:
    matched = re.fullmatch(
        r"Form \S+ — (?P<title>.+) — version \d{4}-\d{2}-\d{2}",
        provision.pinpoint,
    )
    if matched is None:
        return None
    title = matched.group("title")
    peers = sum(
        candidate.authority_id == provision.authority_id
        and re.fullmatch(
            rf"Form \S+ — {re.escape(title)} — version \d{{4}}-\d{{2}}-\d{{2}}",
            candidate.pinpoint,
        )
        is not None
        for candidate in provisions.values()
    )
    return title if peers == 1 else None


def _with_shared_heading_equivalents(
    provision_ids: tuple[str, ...],
    records: Mapping[str, tuple[Authority, Provision]],
    equivalents: Mapping[str, tuple[str, ...]],
) -> dict[str, tuple[str, ...]]:
    result = {provision_id: list(values) for provision_id, values in equivalents.items()}
    by_authority: dict[str, list[str]] = {}
    for provision_id in provision_ids:
        authority = records[provision_id][0]
        if authority.authority_kind is not AuthorityKind.RULES:
            by_authority.setdefault(authority.authority_id, []).append(provision_id)
    for authority_ids in by_authority.values():
        for index, left_id in enumerate(authority_ids):
            left = _longest_heading_path(records[left_id][1], result[left_id])
            if left is None:
                continue
            for right_id in authority_ids[index + 1 :]:
                right = _longest_heading_path(records[right_id][1], result[right_id])
                if right is None:
                    continue
                shared = _shared_heading_prefix(left, right)
                if shared is not None:
                    result[left_id].append(shared)
                    result[right_id].append(shared)
    return {
        provision_id: tuple(dict.fromkeys(values))
        for provision_id, values in result.items()
    }


def _longest_heading_path(
    provision: Provision,
    equivalents: list[str],
) -> str | None:
    paths = tuple(
        value
        for value in (provision.pinpoint, *equivalents)
        if " — " in value
    )
    return max(paths, key=lambda value: len(value.split(" — ")), default=None)


def _shared_heading_prefix(left: str, right: str) -> str | None:
    common = []
    for left_part, right_part in zip(
        left.split(" — "), right.split(" — "), strict=False
    ):
        if left_part != right_part:
            break
        common.append(left_part)
    return " — ".join(common) if len(common) >= 2 else None


def _form_id_for_provision(
    provision: Provision,
    source: Path = ONTARIO_SOURCE,
) -> str | None:
    matched = re.fullmatch(
        r"Form (?P<number>\S+) — .+ — version (?P<version>\d{4}-\d{2}-\d{2})",
        provision.pinpoint,
    )
    if matched is None:
        return None
    return _form_ids_by_version(source).get(
        (
            provision.authority_id,
            matched.group("number").casefold(),
            matched.group("version"),
        )
    )


def _source_title(authority: Authority) -> str:
    return OPERATIONAL_SOURCE_TITLES_BY_AUTHORITY.get(
        authority.authority_id,
        authority.title,
    )


def _emit_report(report: dict[str, Any], output: Path) -> None:
    encoded = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        stream.write(encoded)
