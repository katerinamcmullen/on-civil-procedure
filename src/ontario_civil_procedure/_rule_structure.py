"""Recursive identities and projections for generated Rule subdivisions."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Literal, Protocol, Sequence, TypeVar

RULE_NUMBER_PATTERN = r"\d+(?:[A-Za-z])?(?:\.\d+)*"
SUBRULE_LABEL_PATTERN = (
    rf"\({RULE_NUMBER_PATTERN}\)"
    rf"(?:(?:\s*[-,]\s*)\({RULE_NUMBER_PATTERN}\))*"
)
AMENDMENT_NOTE_PATTERN = (
    r"^Note: On (?P<date>[A-Z][a-z]+ \d{1,2}, \d{4}), "
    r"(?P<target>.+?) of the Regulation (?:is|are) "
)

RuleSubdivisionKind = Literal[
    "subrule",
    "clause",
    "subclause",
    "paragraph",
    "definition",
]
NamedSubdivisionKind = Literal["paragraph", "definition"]
RULE_SUBDIVISION_KINDS: tuple[RuleSubdivisionKind, ...] = (
    "subrule",
    "clause",
    "subclause",
    "paragraph",
    "definition",
)

_PARENTHETICAL_LABEL = re.compile(
    r"\([^)]+\)(?:(?:\s*[-,]\s*)\([^)]+\))*"
)
_REQUESTED_RULE_ADDRESS = re.compile(
    rf"^(?:(?:rule|r\.|subrule|clause|subclause)\s*)?"
    rf"(?P<number>{RULE_NUMBER_PATTERN})(?P<address>\s*\([^)]+\).*)$",
    re.I,
)
_CANONICAL_DEFINITION = re.compile(
    rf"^(?:(?:rule|r\.)\s*)?(?P<number>{RULE_NUMBER_PATTERN})"
    r"(?P<address>(?:\s*\([^)]+\))*)\s*,\s*definition\s+"
    r"[“\"](?P<label>.+?)[”\"]"
    r"(?P<descendants>(?:\s*\([^)]+\)"
    r"(?:(?:\s*[-,]\s*)\([^)]+\))*)*)$",
    re.I,
)
_OFFICIAL_DEFINITION = re.compile(
    r"^definition(?:\s+of)?\s+[“\"]?(?P<label>.+?)[”\"]?\s+in\s+"
    rf"(?:subrule\s+|rule\s+)?(?P<number>{RULE_NUMBER_PATTERN})"
    r"(?P<address>(?:\s*\([^)]+\))*)$",
    re.I,
)
_CANONICAL_PARAGRAPH = re.compile(
    rf"^(?:(?:rule|r\.)\s*)?(?P<number>{RULE_NUMBER_PATTERN})"
    r"(?P<address>(?:\s*\([^)]+\))*)\s*,\s*paragraph\s+"
    r"(?P<label>[A-Za-z0-9.()/]+)$",
    re.I,
)
_OFFICIAL_PARAGRAPH = re.compile(
    r"^paragraph\s+(?P<label>[A-Za-z0-9.()/]+)\s+of\s+"
    rf"(?:subrule\s+|rule\s+)?(?P<number>{RULE_NUMBER_PATTERN})"
    r"(?P<address>(?:\s*\([^)]+\))*)$",
    re.I,
)
_NAMED_REFERENCE_PATTERNS: tuple[
    tuple[re.Pattern[str], NamedSubdivisionKind],
    ...,
] = (
    (_CANONICAL_DEFINITION, "definition"),
    (_OFFICIAL_DEFINITION, "definition"),
    (_CANONICAL_PARAGRAPH, "paragraph"),
    (_OFFICIAL_PARAGRAPH, "paragraph"),
)
_LABEL_COMPONENT = re.compile(r"\(([^)]+)\)")
_LABEL_RANGE = re.compile(r"\(([^)]+)\)\s*-\s*\(([^)]+)\)")
_AMENDMENT_KEY = re.compile(
    r"^amendment-(?P<date>\d{4}-\d{2}-\d{2})-(?P<ordinal>[1-9]\d*)$"
)
_AMENDMENT_PINPOINT = re.compile(
    r"^amendment to (?P<target>.+) effective (?P<date>\d{4}-\d{2}-\d{2})$"
)
_AMENDMENT_TARGET = re.compile(
    rf"\b(?:subclause|subrule|clause|rule|paragraph) "
    rf"(?P<rule>{RULE_NUMBER_PATTERN})(?:\s|$)"
)
_AMENDMENT_TEXT = re.compile(AMENDMENT_NOTE_PATTERN)
_VISIBLE_MARKER = re.compile(
    rf"^(?:(?P<rule>{RULE_NUMBER_PATTERN})\.?\s+)?(?P<label>\([^)]+\)"
    rf"(?:(?:\s*[-,]\s*)\([^)]+\))*)(?:\s|$)"
)
_DEFINITION_MARKER = re.compile(
    r'^(?:[“\"](?P<quoted>.+?)[”\"](?:,|\s|$)|'
    r'(?P<plain>.+?)\s+(?:means|includes)\b)'
)
_PARAGRAPH_MARKER = re.compile(
    r"^(?P<label>(?:\d+\.[ivxlcdm]+|\d+(?:\.\d+)*\.?|[ivxlcdm]+\.|"
    r"[A-Z]+\.|\([a-z]+\)))"
    r"(?:\s|$)",
    re.I,
)
_LEGAL_CITATION = re.compile(r"\b(?:O\. Reg\.|R\.R\.O\.|R\.S\.O\.|S\.O\.)")


def canonical_rule_number(number: str) -> str:
    """Return the source spelling used for a valid Rules identifier."""

    return number.upper()


@dataclass(frozen=True, slots=True)
class RuleAddressPart:
    kind: RuleSubdivisionKind
    label: str


@dataclass(frozen=True, slots=True)
class NamedRuleReference:
    number: str
    kind: NamedSubdivisionKind
    label: str
    parent_labels: tuple[str, ...]
    descendant_labels: tuple[str, ...] = ()


def rule_subdivision_key(
    parent_key: str | None,
    kind: RuleSubdivisionKind,
    label: str,
) -> str:
    segment = f"{kind}-{_key_label(label)}"
    return f"{parent_key}.{segment}" if parent_key is not None else segment


def rule_subdivision_pinpoint(
    number: str,
    address: tuple[RuleAddressPart, ...],
) -> str:
    pinpoint = f"rule {number}"
    paragraph_labels: list[str] = []
    for part in address:
        if part.kind == "definition":
            pinpoint += f", definition “{part.label}”"
        elif part.kind == "paragraph":
            paragraph_labels.append(part.label.removesuffix("."))
        else:
            pinpoint += f" {part.label}"
    if paragraph_labels:
        pinpoint += ", paragraph " + "/".join(paragraph_labels)
    return pinpoint


def rule_reference_parts(query: str) -> tuple[str, tuple[str, ...]] | None:
    matched = _REQUESTED_RULE_ADDRESS.fullmatch(" ".join(query.strip().split()))
    if matched is None:
        return None
    address = matched.group("address").strip()
    labels: list[str] = []
    position = 0
    while position < len(address):
        label = _PARENTHETICAL_LABEL.match(address, position)
        if label is None:
            return None
        labels.append(label.group())
        position = label.end()
        while position < len(address) and address[position].isspace():
            position += 1
    return canonical_rule_number(matched.group("number")), tuple(labels)


def rule_pinpoint_parts(pinpoint: str) -> tuple[str, tuple[str, ...]] | None:
    return rule_reference_parts(pinpoint)


def named_rule_reference(query: str) -> NamedRuleReference | None:
    normalized = " ".join(query.strip().split())
    for pattern, kind in _NAMED_REFERENCE_PATTERNS:
        matched = pattern.fullmatch(normalized)
        if matched is None:
            continue
        address = matched.group("address").strip()
        parent_labels = _address_labels(address) if address else ()
        descendants = matched.groupdict().get("descendants", "").strip()
        descendant_labels = _address_labels(descendants) if descendants else ()
        if parent_labels is None or descendant_labels is None:
            return None
        return NamedRuleReference(
            number=canonical_rule_number(matched.group("number")),
            kind=kind,
            label=matched.group("label").strip().removesuffix("."),
            parent_labels=parent_labels,
            descendant_labels=descendant_labels,
        )
    return None


def named_reference_matches(
    requested: NamedRuleReference,
    pinpoint: str,
) -> bool:
    candidate = named_rule_reference(pinpoint)
    return (
        candidate is not None
        and candidate.number == requested.number
        and candidate.kind == requested.kind
        and candidate.label.casefold() == requested.label.casefold()
        and (
            not requested.parent_labels
            or address_covers(candidate.parent_labels, requested.parent_labels)
        )
        and address_covers(
            candidate.descendant_labels,
            requested.descendant_labels,
        )
    )


def address_covers(
    source_labels: tuple[str, ...],
    requested_labels: tuple[str, ...],
) -> bool:
    return len(source_labels) == len(requested_labels) and all(
        label_covers(source, requested)
        for source, requested in zip(source_labels, requested_labels, strict=True)
    )


def label_covers(source_label: str, requested_label: str) -> bool:
    if _normalized_subdivision_label(source_label) == _normalized_subdivision_label(
        requested_label
    ):
        return True
    requested = _LABEL_COMPONENT.fullmatch(requested_label.strip())
    if requested is None:
        return False
    requested_value = requested.group(1).casefold()
    if requested_value in (
        value.casefold() for value in _LABEL_COMPONENT.findall(source_label)
    ):
        return True
    return any(
        _range_covers(start, end, requested_value)
        for start, end in _LABEL_RANGE.findall(source_label)
    )


def subdivision_labels_overlap(left: str, right: str) -> bool:
    """Return whether two sibling parenthetical labels address the same point."""

    left_components = tuple(f"({value})" for value in _LABEL_COMPONENT.findall(left))
    right_components = tuple(
        f"({value})" for value in _LABEL_COMPONENT.findall(right)
    )
    return any(label_covers(left, value) for value in right_components) or any(
        label_covers(right, value) for value in left_components
    )


def rule_passage_id(parent_id: str, key: str) -> str:
    return f"{parent_id}.{key}"


def is_rule_passage_id(record_id: str, parent_id: str | None) -> bool:
    key = _rule_passage_segment(record_id, parent_id)
    return key is not None and key.startswith(
        (*[f"{kind}-" for kind in RULE_SUBDIVISION_KINDS], "amendment-")
    )


def is_rule_subrule_id(record_id: str, parent_id: str | None) -> bool:
    key = _rule_passage_segment(record_id, parent_id)
    return key is not None and key.startswith("subrule-")


def is_rule_amendment_id(record_id: str, parent_id: str | None) -> bool:
    key = _rule_passage_segment(record_id, parent_id)
    return key is not None and key.startswith("amendment-")


def subdivision_text_matches(
    number: str,
    kind: RuleSubdivisionKind,
    label: str,
    text: str,
) -> bool:
    first_line = text.splitlines()[0]
    if kind == "definition":
        matched = _DEFINITION_MARKER.match(first_line)
    elif kind == "paragraph":
        matched = _PARAGRAPH_MARKER.match(first_line)
    else:
        matched = _VISIBLE_MARKER.match(first_line)
    visible_label = (
        matched.groupdict().get("label")
        if matched is not None
        else None
    )
    if matched is not None and kind == "definition":
        visible_label = matched.group("quoted") or matched.group("plain")
    if matched is None or visible_label != label:
        return False
    visible_rule = matched.groupdict().get("rule")
    return visible_rule is None or visible_rule == number


def rule_passage_heading_matches(heading: str) -> bool:
    return (
        0 < len(heading) <= 160
        and "\n" not in heading
        and "\r" not in heading
        and not heading.startswith("Note: On ")
        and _VISIBLE_MARKER.match(heading) is None
        and _PARAGRAPH_MARKER.match(heading) is None
        and _LEGAL_CITATION.search(heading) is None
    )


def amendment_identity_parts(
    key: str,
    pinpoint: str,
) -> tuple[str, str, int, str] | None:
    amendment_key = _AMENDMENT_KEY.fullmatch(key)
    amendment_pinpoint = _AMENDMENT_PINPOINT.fullmatch(pinpoint)
    if amendment_key is None or amendment_pinpoint is None:
        return None
    target_rules = set(_AMENDMENT_TARGET.findall(amendment_pinpoint.group("target")))
    if (
        len(target_rules) != 1
        or amendment_key.group("date") != amendment_pinpoint.group("date")
    ):
        return None
    return (
        target_rules.pop(),
        amendment_key.group("date"),
        int(amendment_key.group("ordinal")),
        amendment_pinpoint.group("target"),
    )


def amendment_text_matches(text: str, target: str, effective_on: str) -> bool:
    visible = _AMENDMENT_TEXT.match(text.splitlines()[0])
    if visible is None:
        return False
    if _normalized_target(visible.group("target")) != _normalized_target(target):
        return False
    try:
        parsed_date = datetime.strptime(visible.group("date"), "%B %d, %Y").date()
    except ValueError:
        return False
    return parsed_date.isoformat() == effective_on


def subtree_text(
    parent_text: str,
    root_key: str,
    nodes: Sequence[_SubtreeNodeT],
    heading_source_lines: Callable[[_SubtreeNodeT], Sequence[int]],
) -> str:
    """Project one recursive node and its descendants from the parent text."""

    lines = parent_text.splitlines()
    prefix = f"{root_key}."
    source_lines = {
        source_line
        for node in nodes
        if node.key == root_key or node.key.startswith(prefix)
        for source_line in (
            *(
                heading_source_lines(node) if node.key != root_key else ()
            ),
            *node.source_lines,
        )
    }
    return "\n".join(lines[position - 1] for position in sorted(source_lines))


class _SubtreeNode(Protocol):
    @property
    def key(self) -> str: ...

    @property
    def source_lines(self) -> Sequence[int]: ...


_SubtreeNodeT = TypeVar("_SubtreeNodeT", bound=_SubtreeNode)


def _short_label_digest(label: str) -> str:
    return hashlib.sha256(label.encode()).hexdigest()[:10]


def _rule_passage_segment(record_id: str, parent_id: str | None) -> str | None:
    if parent_id is None:
        return None
    prefix = f"{parent_id}."
    return record_id.removeprefix(prefix) if record_id.startswith(prefix) else None


def _key_label(label: str) -> str:
    punctuation = {"-": "to", ",": "and", "/": "and"}
    normalized = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode()
    tokens = re.findall(r"[A-Za-z0-9]+|[-,/]", normalized)
    slug = "-".join(punctuation.get(token, token.casefold()) for token in tokens)
    slug = re.sub(r"-+", "-", slug).strip("-")
    if len(slug) > 48:
        slug = f"{slug[:37].rstrip('-')}-{_short_label_digest(label)}"
    if not slug:
        slug = _short_label_digest(label)
    return slug


def _range_covers(start: str, end: str, requested: str) -> bool:
    if all(re.fullmatch(r"\d+(?:\.\d+)*", item) for item in (start, end, requested)):
        values = tuple(
            tuple(int(part) for part in item.split("."))
            for item in (start, end, requested)
        )
        return len({len(value) for value in values}) == 1 and values[0] <= values[2] <= values[1]
    if not all(re.fullmatch(r"[a-z]+", item, re.I) for item in (start, end, requested)):
        return False
    roman = all(
        re.fullmatch(r"[ivxlcdm]+", item, re.I)
        for item in (start, end, requested)
    ) and (
        start.casefold() == "i"
        or any(len(item) > 1 for item in (start, end, requested))
    )
    ordered: tuple[int, ...]
    if roman:
        ordered = tuple(_roman_value(item) for item in (start, end, requested))
    else:
        ordered = tuple(_letter_value(item) for item in (start, end, requested))
    return ordered[0] <= ordered[2] <= ordered[1]


def _letter_value(label: str) -> int:
    value = 0
    for character in label.casefold():
        value = value * 26 + ord(character) - ord("a") + 1
    return value


def _roman_value(value: str) -> int:
    numbers = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}
    total = 0
    previous = 0
    for character in reversed(value.casefold()):
        current = numbers[character]
        total += -current if current < previous else current
        previous = max(previous, current)
    return total


def _normalized_target(target: str) -> str:
    return " ".join(target.split())


def _normalized_subdivision_label(label: str) -> str:
    normalized = " ".join(label.split()).casefold()
    return re.sub(r"\s*([,-])\s*", r"\1", normalized)


def _address_labels(address: str) -> tuple[str, ...] | None:
    if not address:
        return ()
    parsed = rule_reference_parts(f"1{address}")
    return parsed[1] if parsed is not None else None
