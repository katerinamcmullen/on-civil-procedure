from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from ontario_civil_procedure.compiler import compile_release
from ontario_civil_procedure.model import Authority, CompiledRelease, Provision
from ontario_civil_procedure.palace import search_palace
from ontario_civil_procedure.registry import Registry
from ontario_civil_procedure.release import build_release

OPERATIONAL_COVERAGE_VERSION = "operational-source-coverage-v2"
DEFAULT_SOURCE = (
    Path(__file__).parents[1] / "data" / "ontario" / "ontario-civil-procedure-v1"
)

_TOPICS = {
    "authority.ontario-rules-civil-forms-catalog": "forms",
    "authority.ontario-scj-civil-scheduling-directory": "scheduling",
    "authority.ontario-scj-civil-estates-calendly-directory": "scheduling",
    "authority.ontario-civil-online-filing-guidance": "filing",
    "authority.ontario-court-fee-waiver-guidance": "fees",
    "authority.ontario-scj-case-center-guidance": "case_center",
    "authority.oreg-293-92-superior-court-fees": "fees",
}

_GUIDANCE_NAMES = {
    "authority.ontario-civil-online-filing-guidance": (
        "Ontario's civil online-filing guidance"
    ),
    "authority.ontario-court-fee-waiver-guidance": (
        "Ontario's court fee-waiver guidance"
    ),
    "authority.ontario-scj-case-center-guidance": (
        "the Superior Court's Case Center guidance"
    ),
}


@dataclass(frozen=True, slots=True)
class OperationalCoverageQuestion:
    scenario_id: str
    topic: str
    surface: Literal["question", "search"]
    question: str
    expected_authority_id: str
    expected_provision_id: str
    expected_source_title: str
    expected_pinpoint: str
    official_source_url: str


def operational_coverage_questions(
    compiled: CompiledRelease,
) -> tuple[OperationalCoverageQuestion, ...]:
    questions: list[OperationalCoverageQuestion] = []
    for authority in compiled.authorities:
        topic = _TOPICS.get(authority.authority_id)
        if topic is None:
            continue
        for provision in authority.provisions:
            if provision.text is not None:
                questions.extend(_coverage_questions(authority, provision, topic=topic))
    return tuple(questions)


def direct_search_coverage(
    registry: Registry,
    questions: tuple[OperationalCoverageQuestion, ...],
    *,
    limit: int = 5,
) -> dict[str, object]:
    top_one = 0
    within_limit = 0
    misses: list[dict[str, str]] = []
    topic_counts: dict[str, int] = {}
    topic_top_one: dict[str, int] = {}
    topic_hits: dict[str, int] = {}
    surface_counts: dict[str, int] = {}
    surface_top_one: dict[str, int] = {}
    surface_hits: dict[str, int] = {}
    for question in questions:
        topic_counts[question.topic] = topic_counts.get(question.topic, 0) + 1
        surface_counts[question.surface] = surface_counts.get(question.surface, 0) + 1
        result = search_palace(registry, question.question, limit=limit)
        returned = tuple(hit.provision.provision_id for hit in result.source_hits)
        if returned and returned[0] == question.expected_provision_id:
            top_one += 1
            topic_top_one[question.topic] = topic_top_one.get(question.topic, 0) + 1
            surface_top_one[question.surface] = (
                surface_top_one.get(question.surface, 0) + 1
            )
        if question.expected_provision_id in returned:
            within_limit += 1
            topic_hits[question.topic] = topic_hits.get(question.topic, 0) + 1
            surface_hits[question.surface] = surface_hits.get(question.surface, 0) + 1
        else:
            misses.append(
                {
                    "scenario_id": question.scenario_id,
                    "surface": question.surface,
                    "provision_id": question.expected_provision_id,
                }
            )
    return {
        "version": OPERATIONAL_COVERAGE_VERSION,
        "question_count": len(questions),
        "questions_sha256": _questions_digest(questions),
        "direct_search_limit": limit,
        "top_one": top_one,
        "within_limit": within_limit,
        "top_one_rate": _rate(top_one, len(questions)),
        "within_limit_rate": _rate(within_limit, len(questions)),
        "by_topic": {
            topic: {
                "questions": count,
                "top_one": topic_top_one.get(topic, 0),
                "top_one_rate": _rate(topic_top_one.get(topic, 0), count),
                "within_limit": topic_hits.get(topic, 0),
                "within_limit_rate": _rate(topic_hits.get(topic, 0), count),
            }
            for topic, count in sorted(topic_counts.items())
        },
        "by_surface": {
            surface: {
                "questions": count,
                "top_one": surface_top_one.get(surface, 0),
                "top_one_rate": _rate(surface_top_one.get(surface, 0), count),
                "within_limit": surface_hits.get(surface, 0),
                "within_limit_rate": _rate(surface_hits.get(surface, 0), count),
            }
            for surface, count in sorted(surface_counts.items())
        },
        "missed_provision_ids": sorted({miss["provision_id"] for miss in misses}),
        "missed_scenarios": misses,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--limit", type=int, choices=range(1, 6), default=5)
    args = parser.parse_args(argv)

    with TemporaryDirectory(prefix="ontario-operational-coverage-") as temporary:
        compiled = compile_release(args.source)
        artifacts = build_release(args.source, Path(temporary) / "release")
        with Registry.open(artifacts.directory) as registry:
            questions = operational_coverage_questions(compiled)
            report = direct_search_coverage(registry, questions, limit=args.limit)
    encoded = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output is None:
        sys.stdout.write(encoded)
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    return 0


def _coverage_questions(
    authority: Authority,
    provision: Provision,
    *,
    topic: str,
) -> tuple[OperationalCoverageQuestion, OperationalCoverageQuestion]:
    pinpoint = provision.pinpoint
    if authority.authority_id == "authority.ontario-rules-civil-forms-catalog":
        form, title, version = pinpoint.split(" — ", 2)
        complete = (
            f"Which status and official downloads are listed for {form}, "
            f"{title}, dated {version.removeprefix('version ')}?"
        )
        search = (
            f"current {form} {title} {version.removeprefix('version ')} "
            "official downloads"
        )
    elif authority.authority_id == ("authority.ontario-scj-civil-scheduling-directory"):
        location, _, event = pinpoint.split(" — ", 2)
        complete = (
            f"How do I contact the Superior Court to schedule {event} in "
            f"{location}, and what details are listed?"
        )
        search = f"{location} {event} Superior Court civil scheduling contact"
    elif authority.authority_id == (
        "authority.ontario-scj-civil-estates-calendly-directory"
    ):
        region, location, event = pinpoint.split(" — ", 2)
        place = region if location.casefold() == "regional" else f"{location}, {region}"
        complete = f"What official Calendly link is listed for {event} in {place}?"
        search = f"{place} {event} official Calendly link"
    elif authority.authority_id == "authority.oreg-293-92-superior-court-fees":
        subject = _fee_subject(provision)
        complete = f"What fee or fee rule under O. Reg. 293/92 applies here: {subject}?"
        search = f"O. Reg. 293/92 fee {subject}"
    else:
        name = _GUIDANCE_NAMES[authority.authority_id]
        subject = _guidance_subject(pinpoint)
        complete = f"What does {name} say about {subject}?"
        search = f"{name} {subject}"
    base_id = f"operational-source-{provision.provision_id.removeprefix('provision.')}"
    return (
        OperationalCoverageQuestion(
            scenario_id=base_id,
            topic=topic,
            surface="question",
            question=complete,
            expected_authority_id=authority.authority_id,
            expected_provision_id=provision.provision_id,
            expected_source_title=authority.title,
            expected_pinpoint=pinpoint,
            official_source_url=str(provision.official_locator),
        ),
        OperationalCoverageQuestion(
            scenario_id=f"{base_id}-search",
            topic=topic,
            surface="search",
            question=search,
            expected_authority_id=authority.authority_id,
            expected_provision_id=provision.provision_id,
            expected_source_title=authority.title,
            expected_pinpoint=pinpoint,
            official_source_url=str(provision.official_locator),
        ),
    )


def _questions_digest(
    questions: tuple[OperationalCoverageQuestion, ...],
) -> str:
    payload = [
        {
            "scenario_id": question.scenario_id,
            "topic": question.topic,
            "surface": question.surface,
            "question": question.question,
            "expected_authority_id": question.expected_authority_id,
            "expected_provision_id": question.expected_provision_id,
            "expected_source_title": question.expected_source_title,
            "expected_pinpoint": question.expected_pinpoint,
            "official_source_url": question.official_source_url,
        }
        for question in questions
    ]
    return sha256(
        json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode()
    ).hexdigest()


def _shorten(value: str, *, max_words: int = 20) -> str:
    words = value.split()
    if len(words) <= max_words:
        return value
    amount_index = next(
        (index for index, word in enumerate(words) if word.startswith("$")),
        None,
    )
    if amount_index is not None:
        amount_context = words[max(0, amount_index - 5) : amount_index + 1]
        return " ".join((*words[:7], "…", *amount_context, "…", *words[-5:]))
    leading = max_words * 2 // 3
    return " ".join((*words[:leading], "…", *words[-(max_words - leading) :]))


def _guidance_subject(pinpoint: str) -> str:
    parts = pinpoint.split(" — ")
    leaf = parts[-1]
    if len(parts) == 1:
        return leaf.casefold()
    if leaf.casefold() == "overview":
        return f"the {parts[-2].casefold()} overview"
    context = next(
        (part for part in parts[:-1] if "toronto" in part.casefold()),
        parts[-2],
    )
    return f"{leaf.casefold()} in {context.casefold()}"


def _fee_subject(provision: Provision) -> str:
    if provision.text is None:
        return provision.pinpoint
    text = re.split(
        r"\s+(?:O\. Reg\.|R\.R\.O\.)",
        provision.text,
        maxsplit=1,
    )[0]
    if provision.pinpoint == "section 6 (1)":
        subject = text.split(":", 1)[0]
    else:
        introduction, separator, remainder = text.partition(": ")
        subject = remainder if separator else text
        scope = re.search(
            r"fees are payable\s+(.+)$",
            introduction,
            flags=re.IGNORECASE,
        )
        if scope is not None:
            subject = f"{scope.group(1)}; {subject}"
    subject = re.sub(
        r"(?:^|\s)(?:\d+|[ivxlcdm]+|[A-Z])\.\s+",
        " ",
        subject,
    )
    subject = re.sub(
        r"\$(?:\d{1,3}(?:,\d{3})*|\d+)(?:\.\d+)?",
        _remove_answer_amount,
        subject,
    )
    subject = re.sub(r"\bthe following:\s*", "", subject, flags=re.IGNORECASE)
    subject = subject.lstrip()
    subject = re.sub(
        r"^\d+(?:\.\d+)?\.?\s*(?:\(\d+\))?\s*",
        "",
        subject,
    )
    subject = re.sub(r"^\(\d+\)\s*", "", subject)
    subject = re.sub(r";\s*\(\d+\)\s*", "; ", subject)
    subject = re.sub(r",\s*,", ",", subject)
    subject = re.sub(r",?\s+(?:and|or)$", "", subject)
    subject = " ".join(subject.strip(" ,.;:").split())
    return _shorten(subject.casefold()).removeprefix("for ")


def _remove_answer_amount(match: re.Match[str]) -> str:
    prefix = match.string[max(0, match.start() - 32) : match.start()]
    if re.search(r"\b(?:does not exceed|exceeds)\s*$", prefix, re.IGNORECASE):
        return match.group()
    return ""


def _rate(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


if __name__ == "__main__":
    sys.exit(main())
