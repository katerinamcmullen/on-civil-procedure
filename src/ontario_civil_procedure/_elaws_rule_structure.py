"""Adapt one exact e-Laws Rule provision into recursive legal structure."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal, Protocol, TypeAlias

from ._rule_structure import (
    AMENDMENT_NOTE_PATTERN,
    RULE_NUMBER_PATTERN,
    RuleAddressPart,
    RuleSubdivisionKind,
    rule_subdivision_key,
    rule_subdivision_pinpoint,
    subdivision_labels_overlap,
)

_NUMBER = RULE_NUMBER_PATTERN
_SECTION_PREFIX = re.compile(rf"^(?P<numbers>{_NUMBER}(?:\s*,\s*{_NUMBER})*)")
_PARENTHETICAL_MARKER = re.compile(
    r"^(?P<label>\([^)]+\)(?:(?:\s*[-,]\s*)\([^)]+\))*)(?:\s|$)"
)
_PARAGRAPH_MARKER = re.compile(
    r"^(?P<label>\d+(?:\.\d+)*\.?)(?:\s|$)"
)
_SUBPARAGRAPH_MARKER = re.compile(
    r"^(?P<label>(?:\d+\.[ivxlcdm]+|[ivxlcdm]+\.))(?:\s|$)",
    re.I,
)
_DEEP_PARAGRAPH_MARKER = re.compile(
    r"^(?P<label>(?:[A-Z]+\.|\([a-z]+\)))(?:\s|$)"
)
_DEFINITION_MARKER = re.compile(
    r'^(?:[“\"](?P<quoted>.+?)[”\"](?:,|\s|$)|'
    r'(?P<plain>.+?)\s+(?:means|includes)\b)'
)
_NUMERIC_SUBRULE_LABEL = re.compile(
    r"^\(\d+(?:\.\d+)*\)"
    r"(?:(?:\s*[-,]\s*)\(\d+(?:\.\d+)*\))*$"
)
_AMENDMENT_NOTE = re.compile(AMENDMENT_NOTE_PATTERN)
_AMENDMENT_CITATION = re.compile(r"\(See: (?P<citation>O\. Reg\. .+?)\)$")
_HEADING_CLASSES = {"headnote-e", "headnoteitalic-e", "ruleb-e"}
_INLINE_CLASSES = {
    "equation-e",
    "equationind2-e",
    "equationind3-e",
    "equationind4-e",
    "parawindt-e",
    "table-e",
}

PassageKind: TypeAlias = RuleSubdivisionKind | Literal["amendment"]


class SourceParagraph(Protocol):
    @property
    def class_name(self) -> str: ...

    @property
    def text(self) -> str: ...


class RuleStructureParseError(ValueError):
    """The provision does not have a supported, unambiguous source shape."""


@dataclass(frozen=True, slots=True)
class OfficialPassage:
    key: str
    kind: PassageKind
    label: str | None
    parent_key: str | None
    pinpoint: str
    heading: str | None
    heading_source_line: int | None
    text: str
    text_sha256: str
    source_lines: tuple[int, ...]
    effective_on: date | None = None


@dataclass(frozen=True, slots=True)
class OfficialRuleStructure:
    root_source_lines: tuple[int, ...]
    passages: tuple[OfficialPassage, ...]


@dataclass(slots=True)
class _Node:
    key: str
    kind: RuleSubdivisionKind
    source_role: str
    level: int
    label: str
    parent_key: str | None
    address: tuple[RuleAddressPart, ...]
    pinpoint: str
    heading: str | None = None
    heading_source_line: int | None = None
    text_parts: list[str] = field(default_factory=list)
    source_lines: list[int] = field(default_factory=list)


def parse_rule_structure(
    content: tuple[SourceParagraph, ...],
    number: str,
) -> OfficialRuleStructure:
    """Return exact owned text plus a derived recursive address for each node."""

    source_line = _source_lines(content)
    amendments, claimed_future = _amendments(content, number, source_line)
    if any(
        paragraph.class_name.startswith("Y") and index not in claimed_future
        for index, paragraph in enumerate(content)
    ):
        raise RuleStructureParseError(
            f"provision {number} has prospective text without an amendment note"
        )
    amendments_by_start = {
        passage.source_lines[0]: passage for passage in amendments
    }
    nodes: list[_Node] = []
    nodes_by_key: dict[str, _Node] = {}
    stack: list[_Node] = []
    root_lines: list[int] = []
    pending_heading: tuple[str, int] | None = None
    section_seen = False

    for index, paragraph in enumerate(content):
        if not paragraph.text:
            continue
        line = source_line[index]
        if line in amendments_by_start:
            continue
        if index in claimed_future or paragraph.class_name == "Pnote-e":
            continue
        if paragraph.class_name.startswith("Y"):
            raise RuleStructureParseError(
                f"provision {number} has prospective text without an amendment note"
            )
        if paragraph.class_name == "root-heading-e":
            if pending_heading is not None:
                raise RuleStructureParseError(
                    f"provision {number} has a root heading after a passage heading"
                )
            root_lines.append(line)
            continue
        if paragraph.class_name in _HEADING_CLASSES:
            if pending_heading is not None:
                raise RuleStructureParseError(
                    f"provision {number} has consecutive unassigned source headings"
                )
            pending_heading = (paragraph.text, line)
            continue
        numberless_section = paragraph.class_name == "section-numberless-e"
        if numberless_section or paragraph.class_name in {"section", "section-e"} or (
            not section_seen and _SECTION_PREFIX.match(paragraph.text) is not None
        ):
            if section_seen:
                raise RuleStructureParseError(
                    f"provision {number} repeats its numbered section"
                )
            section_seen = True
            remainder = (
                paragraph.text
                if numberless_section
                else _section_remainder(paragraph.text, number)
            )
            marker = _PARENTHETICAL_MARKER.match(remainder)
            if marker is None:
                _claim_root(root_lines, line, pending_heading)
                pending_heading = None
                stack.clear()
                continue
            label = marker.group("label")
            kind: RuleSubdivisionKind = (
                "subrule" if _NUMERIC_SUBRULE_LABEL.fullmatch(label) else "clause"
            )
            node = _start_node(
                number=number,
                kind=kind,
                source_role="section",
                level=1 if kind == "subrule" else 2,
                label=label,
                text=paragraph.text,
                source_line=line,
                parent=None,
                heading=pending_heading,
            )
            pending_heading = None
            nodes.append(node)
            nodes_by_key[node.key] = node
            stack[:] = [node]
            continue

        start = _subdivision_start(paragraph)
        if start is not None:
            kind, source_role, level, label = start
            while stack and stack[-1].level >= level:
                stack.pop()
            parent = _parent_for(number, source_role, stack)
            node = _start_node(
                number=number,
                kind=kind,
                source_role=source_role,
                level=level,
                label=label,
                text=paragraph.text,
                source_line=line,
                parent=parent,
                heading=pending_heading,
            )
            pending_heading = None
            if node.key in nodes_by_key:
                raise RuleStructureParseError(
                    f"provision {number} repeats subdivision {node.key}"
                )
            nodes.append(node)
            nodes_by_key[node.key] = node
            stack.append(node)
            continue

        if pending_heading is not None:
            raise RuleStructureParseError(
                f"provision {number} has a heading without a following subdivision"
            )
        owner = _continuation_owner(paragraph.class_name, stack)
        if owner is not None:
            owner.text_parts.append(paragraph.text)
            owner.source_lines.append(line)
        elif paragraph.class_name == "Ssection-e":
            root_lines.append(line)
        elif paragraph.class_name == "footnote-e":
            top_subrule = next(
                (candidate for candidate in stack if candidate.kind == "subrule"),
                None,
            )
            if top_subrule is None:
                root_lines.append(line)
            else:
                top_subrule.text_parts.append(paragraph.text)
                top_subrule.source_lines.append(line)
        elif paragraph.class_name in _INLINE_CLASSES and stack:
            stack[-1].text_parts.append(paragraph.text)
            stack[-1].source_lines.append(line)
        else:
            raise RuleStructureParseError(
                f"provision {number} has unsupported current source class: "
                f"{paragraph.class_name or '<missing>'}"
            )

    if not section_seen:
        raise RuleStructureParseError(f"provision {number} has no numbered section")
    if pending_heading is not None:
        raise RuleStructureParseError(
            f"provision {number} ends with an unassigned source heading"
        )
    _check_sibling_addresses(nodes, number)
    passages = [*(_official(node) for node in nodes), *amendments]
    passages.sort(
        key=lambda passage: min(
            passage.source_lines[0],
            passage.heading_source_line or passage.source_lines[0],
        )
    )
    _check_source_accounting(content, root_lines, passages, number)
    return OfficialRuleStructure(
        root_source_lines=tuple(sorted(root_lines)) if passages else (),
        passages=tuple(passages),
    )


def _source_lines(content: tuple[SourceParagraph, ...]) -> dict[int, int]:
    lines: dict[int, int] = {}
    for index, paragraph in enumerate(content):
        if paragraph.text:
            lines[index] = len(lines) + 1
    return lines


def _section_remainder(text: str, number: str) -> str:
    prefix = _SECTION_PREFIX.match(text)
    if prefix is None:
        raise RuleStructureParseError(f"number missing from section: {text[:80]}")
    if number not in re.findall(_NUMBER, prefix.group("numbers")):
        raise RuleStructureParseError(
            f"section number does not contain provision {number}"
        )
    remainder = text[prefix.end() :].lstrip()
    if remainder.startswith("."):
        remainder = remainder[1:].lstrip()
    return remainder


def _subdivision_start(
    paragraph: SourceParagraph,
) -> tuple[RuleSubdivisionKind, str, int, str] | None:
    class_name = paragraph.class_name
    if class_name in {
        "subsection-e",
        "Psubsection-e",
        "clause-e",
        "subclause-e",
        "subsubclause-e",
        "subsubsubclause-e",
        "defclause-e",
        "defsubclause-e",
    }:
        marker = _PARENTHETICAL_MARKER.match(paragraph.text)
        if marker is None:
            if class_name == "subclause-e" and (
                paragraph_marker := _PARAGRAPH_MARKER.match(paragraph.text)
            ) is not None:
                return (
                    "paragraph",
                    "subclause-paragraph",
                    3,
                    paragraph_marker.group("label"),
                )
            if class_name in {"subsection-e", "Psubsection-e"} and re.match(
                _NUMBER, paragraph.text
            ):
                return None
            if class_name in {"subsection-e", "Psubsection-e"} and re.match(
                r"^\(\d", paragraph.text
            ):
                raise RuleStructureParseError(
                    "current subrule has an unsupported numbered source shape"
                )
            raise RuleStructureParseError(
                f"source class {class_name} has no parenthetical marker"
            )
        label = marker.group("label")
        if class_name in {"subsection-e", "Psubsection-e"} and not (
            _NUMERIC_SUBRULE_LABEL.fullmatch(label)
        ):
            raise RuleStructureParseError(
                "current subrule marker has a non-numeric source shape"
            )
        if class_name not in {
            "subsection-e",
            "Psubsection-e",
            "subsubsubclause-e",
        } and (
            _NUMERIC_SUBRULE_LABEL.fullmatch(label)
        ):
            raise RuleStructureParseError(
                "current numbered subrule marker has an unsupported source class"
            )
        source_shape: dict[str, tuple[RuleSubdivisionKind, str, int]] = {
            "subsection-e": ("subrule", "subsection", 1),
            "Psubsection-e": ("subrule", "subsection", 1),
            "clause-e": ("clause", "clause", 2),
            "subclause-e": ("subclause", "subclause", 3),
            "subsubclause-e": ("subclause", "subsubclause", 4),
            "subsubsubclause-e": ("subclause", "subsubsubclause", 5),
            "defclause-e": ("clause", "defclause", 3),
            "defsubclause-e": ("subclause", "defsubclause", 4),
        }
        kind, role, level = source_shape[class_name]
        return kind, role, level, label
    if class_name == "paragraph-e":
        marker = _PARAGRAPH_MARKER.match(paragraph.text)
        if marker is None:
            raise RuleStructureParseError("paragraph has no visible marker")
        return "paragraph", "paragraph", 2, marker.group("label")
    if class_name == "subpara-e":
        marker = _SUBPARAGRAPH_MARKER.match(paragraph.text)
        if marker is None:
            raise RuleStructureParseError("subparagraph has no roman marker")
        return "paragraph", "subparagraph", 3, marker.group("label")
    if class_name == "subsubpara-e":
        marker = _DEEP_PARAGRAPH_MARKER.match(paragraph.text)
        if marker is None:
            raise RuleStructureParseError("deep paragraph has no visible marker")
        label = marker.group("label")
        return (
            "paragraph",
            "deep-paragraph",
            4,
            label,
        )
    if class_name in {"firstdef-e", "definition-e"}:
        marker = _DEFINITION_MARKER.match(paragraph.text)
        if marker is None:
            raise RuleStructureParseError("definition has no visible term")
        return (
            "definition",
            "definition",
            2,
            marker.group("quoted") or marker.group("plain"),
        )
    return None


def _parent_for(number: str, source_role: str, stack: list[_Node]) -> _Node | None:
    if source_role == "subsection":
        return None
    if source_role in {"clause", "paragraph", "definition"}:
        if not stack:
            return None
        if stack[-1].kind == "subrule":
            return stack[-1]
        expected = "subrule or rule"
    elif source_role in {"subclause", "subclause-paragraph"}:
        if stack and stack[-1].kind == "clause":
            return stack[-1]
        expected = "clause"
    elif source_role in {"subsubclause", "subsubsubclause"}:
        if stack and stack[-1].kind == "subclause":
            return stack[-1]
        expected = "subclause"
    elif source_role == "subparagraph":
        if stack and stack[-1].source_role == "paragraph":
            return stack[-1]
        expected = "paragraph"
    elif source_role == "deep-paragraph":
        if stack and stack[-1].source_role == "subparagraph":
            return stack[-1]
        expected = "subparagraph"
    elif source_role == "defclause":
        if stack and stack[-1].kind == "definition":
            return stack[-1]
        expected = "definition"
    elif source_role == "defsubclause":
        if stack and stack[-1].kind == "clause":
            return stack[-1]
        expected = "definition clause"
    else:
        raise AssertionError(f"unknown source role: {source_role}")
    if expected == "subrule or rule" and not stack:
        return None
    raise RuleStructureParseError(
        f"provision {number} has {source_role} without {expected} parent"
    )


def _start_node(
    *,
    number: str,
    kind: RuleSubdivisionKind,
    source_role: str,
    level: int,
    label: str,
    text: str,
    source_line: int,
    parent: _Node | None,
    heading: tuple[str, int] | None,
) -> _Node:
    parent_key = parent.key if parent is not None else None
    address = (
        *((parent.address if parent is not None else ())),
        RuleAddressPart(kind=kind, label=label),
    )
    return _Node(
        key=rule_subdivision_key(parent_key, kind, label),
        kind=kind,
        source_role=source_role,
        level=level,
        label=label,
        parent_key=parent_key,
        address=address,
        pinpoint=rule_subdivision_pinpoint(number, address),
        heading=heading[0] if heading is not None else None,
        heading_source_line=heading[1] if heading is not None else None,
        text_parts=[text],
        source_lines=[source_line],
    )


def _continuation_owner(class_name: str, stack: list[_Node]) -> _Node | None:
    if class_name in {"Ssection-e", "Ssubsection-e"}:
        return next(
            (candidate for candidate in reversed(stack) if candidate.kind == "subrule"),
            None,
        )
    role = {
        "Sclause-e": "clause",
        "Ssubclause-e": "subclause",
        "Sdefclause-e": "defclause",
        "Sdefsubclause-e": "defsubclause",
        "Sdefinition-e": "definition",
    }.get(class_name)
    return next(
        (candidate for candidate in reversed(stack) if candidate.source_role == role),
        None,
    ) if role is not None else None


def _check_sibling_addresses(nodes: list[_Node], number: str) -> None:
    siblings: dict[str | None, list[_Node]] = {}
    for node in nodes:
        if node.kind not in {"subrule", "clause", "subclause"}:
            continue
        prior = siblings.setdefault(node.parent_key, [])
        overlap = next(
            (
                candidate
                for candidate in prior
                if subdivision_labels_overlap(candidate.label, node.label)
            ),
            None,
        )
        if overlap is not None:
            raise RuleStructureParseError(
                f"provision {number} has overlapping sibling subdivisions: "
                f"{overlap.label} and {node.label}"
            )
        prior.append(node)


def _claim_root(
    root_lines: list[int],
    line: int,
    heading: tuple[str, int] | None,
) -> None:
    if heading is not None:
        root_lines.append(heading[1])
    root_lines.append(line)


def _official(node: _Node) -> OfficialPassage:
    text = "\n".join(node.text_parts)
    return OfficialPassage(
        key=node.key,
        kind=node.kind,
        label=node.label,
        parent_key=node.parent_key,
        pinpoint=node.pinpoint,
        heading=node.heading,
        heading_source_line=node.heading_source_line,
        text=text,
        text_sha256=hashlib.sha256(text.encode()).hexdigest(),
        source_lines=tuple(node.source_lines),
    )


def _amendments(
    content: tuple[SourceParagraph, ...],
    number: str,
    source_line: dict[int, int],
) -> tuple[list[OfficialPassage], set[int]]:
    passages: list[OfficialPassage] = []
    claimed_future: set[int] = set()
    effective_date_counts: dict[date, int] = {}
    for index, paragraph in enumerate(content):
        if paragraph.class_name != "Pnote-e":
            continue
        note = _AMENDMENT_NOTE.match(paragraph.text)
        if note is None or _AMENDMENT_CITATION.search(paragraph.text) is None:
            raise RuleStructureParseError(
                f"provision {number} has an unsupported amendment note"
            )
        try:
            effective_on = datetime.strptime(note.group("date"), "%B %d, %Y").date()
        except ValueError as error:
            raise RuleStructureParseError(
                f"provision {number} has an invalid amendment date"
            ) from error
        positions = [index]
        position = index + 1
        while position < len(content) and content[position].class_name.startswith("Y"):
            claimed_future.add(position)
            positions.append(position)
            position += 1
        target = note.group("target")
        ordinal = effective_date_counts.get(effective_on, 0) + 1
        effective_date_counts[effective_on] = ordinal
        text = "\n".join(content[item].text for item in positions)
        passages.append(
            OfficialPassage(
                key=f"amendment-{effective_on.isoformat()}-{ordinal}",
                kind="amendment",
                label=None,
                parent_key=None,
                pinpoint=(
                    f"amendment to {target} effective {effective_on.isoformat()}"
                ),
                heading=None,
                heading_source_line=None,
                text=text,
                text_sha256=hashlib.sha256(text.encode()).hexdigest(),
                source_lines=tuple(source_line[item] for item in positions),
                effective_on=effective_on,
            )
        )
    return passages, claimed_future


def _check_source_accounting(
    content: tuple[SourceParagraph, ...],
    root_lines: list[int],
    passages: list[OfficialPassage],
    number: str,
) -> None:
    claimed = [*root_lines]
    for passage in passages:
        claimed.extend(passage.source_lines)
        if passage.heading_source_line is not None:
            claimed.append(passage.heading_source_line)
    expected = list(range(1, sum(bool(item.text) for item in content) + 1))
    if sorted(claimed) != expected:
        raise RuleStructureParseError(
            f"provision {number} does not own each source line exactly once"
        )
