"""Parse the current SCJ criminal-rules PDF into reviewed source records."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date
from io import BytesIO
from typing import Iterable, Iterator, Protocol, Sequence, cast

from ._court_rules import OfficialCourtCommentary, OfficialCourtRules
from ._elaws_rule_structure import SourceParagraph, parse_rule_structure
from ._official_rules import (
    OfficialProvision,
    OfficialRuleGroup,
    OfficialRulesCatalog,
)
from ._rule_structure import RULE_NUMBER_PATTERN
from .model import ProvisionStatus

SCJ_CRIMINAL_RULES_PAGE_URL = (
    "https://www.ontariocourts.ca/scj/areas-of-law/criminal/"
    "criminal-rules-forms/"
)
SCJ_CRIMINAL_RULES_PDF_URL = (
    "https://www.ontariocourts.ca/scj/wp-content/uploads/2025/05/"
    "English-Criminal-Proceeding-Rules-with-Title-Page.pdf"
)
SCJ_CRIMINAL_RULES_EFFECTIVE_ON = date(2024, 5, 27)

_EXPECTED_PAGE_COUNT = 139
_RULE_PAGES = range(3, 138)
_PROTOCOL_PAGES = range(138, 140)
_EXPECTED_GROUPS = (
    "1",
    "2",
    "3",
    "4",
    "5",
    "6",
    "7",
    "8",
    "9",
    "20",
    "21",
    "22",
    "23",
    "24",
    "25",
    "26",
    "27",
    "28",
    "29",
    "29A",
    "29B",
    "30",
    "31",
    "32",
    "33",
    "34",
    "35",
    "40",
    "41",
    "42",
    "43",
    "50",
)
_EXPECTED_PROVISION_COUNT = 195

_GROUP_HEADING = re.compile(
    rf"^Rule (?P<number>{RULE_NUMBER_PATTERN}):\s*(?P<title>.+)$",
    re.I,
)
_PART_HEADING = re.compile(r"^Part [IVXLCDM]+:", re.I)
_PROVISION_START = re.compile(
    rf"^(?P<number>{RULE_NUMBER_PATTERN})(?:\s|$)(?P<body>.*)$"
)
_MARKER = re.compile(r"^(?P<label>\([^)]+\))(?:\s|$)")
_STRUCTURAL_MARKER = re.compile(
    r"^\((?:\d+(?:\.\d+)*|[a-z]|[ivxlcdm]+)\)$",
    re.I,
)
_DEFINITION = re.compile(r"^(?P<label>.+?)\s+(?:means|includes)\b")
_PROTOCOL_PARAGRAPH = re.compile(r"^(?P<number>[1-9]|10)\.\s+")


class ScjCriminalRulesParseError(ValueError):
    """The official PDF did not satisfy its reviewed source shape."""


class _PdfCharacter(Protocol):
    fontname: str

    def get_text(self) -> str: ...


class _PdfTextLine(Protocol):
    x0: float
    y1: float

    def get_text(self) -> str: ...

    def __iter__(self) -> Iterator[object]: ...


@dataclass(frozen=True, slots=True)
class _Paragraph(SourceParagraph):
    class_name: str
    text: str


@dataclass(frozen=True, slots=True)
class _PdfLine:
    page: int
    y: float
    x: float
    text: str
    bold_prefix: str
    all_bold: bool


@dataclass(slots=True)
class _ProvisionBuilder:
    number: str
    title: str
    order: int
    content: list[_Paragraph] = field(default_factory=list)
    definition_open: bool = False
    node_open: bool = False
    subrule_open: bool = False
    node_indent: float | None = None
    last_line: _PdfLine | None = None


@dataclass(slots=True)
class _GroupBuilder:
    number: str
    title: str
    order: int
    provisions: list[OfficialProvision] = field(default_factory=list)


def parse_scj_criminal_rules_pdf(
    body: bytes,
    *,
    observed_on: date,
    rules_url: str = SCJ_CRIMINAL_RULES_PDF_URL,
) -> OfficialCourtRules:
    """Return current SCJ rules and the appended court protocol."""

    pages = _pdf_lines(body)
    _validate_document_identity(pages)
    groups, source_notes = _parse_rules(pages, rules_url)
    protocol = _parse_protocol(
        pages,
        rules_url,
        first_order=len(source_notes) + 1,
    )
    catalog = OfficialRulesCatalog(
        consolidation_from=None,
        last_amendment=None,
        currency_date=observed_on,
        groups=groups,
    )
    _validate_catalog(catalog)
    return OfficialCourtRules(
        catalog=catalog,
        commentary=(*source_notes, *protocol),
    )


def _pdf_lines(body: bytes) -> tuple[tuple[_PdfLine, ...], ...]:
    try:
        from pdfminer.high_level import extract_pages
        from pdfminer.layout import LTChar, LTContainer, LTTextLineHorizontal
    except ImportError as error:  # pragma: no cover - update environment guard
        raise RuntimeError(
            "SCJ criminal-rules extraction requires the pdfminer.six dev dependency"
        ) from error

    def text_lines(item: object) -> Iterator[_PdfTextLine]:
        if isinstance(item, LTTextLineHorizontal):
            yield cast(_PdfTextLine, item)
        elif isinstance(item, LTContainer):
            for child in cast(Iterable[object], item):
                yield from text_lines(child)

    pages: list[tuple[_PdfLine, ...]] = []
    for page_number, layout in enumerate(extract_pages(BytesIO(body)), 1):
        fragments: list[_PdfLine] = []
        for item in text_lines(layout):
            text = _normalize_text(item.get_text())
            if not text:
                continue
            characters = tuple(
                cast(_PdfCharacter, child)
                for child in item
                if isinstance(child, LTChar)
            )
            visible = tuple(
                character
                for character in characters
                if character.get_text().strip()
            )
            fragments.append(
                _PdfLine(
                    page=page_number,
                    y=float(item.y1),
                    x=float(item.x0),
                    text=text,
                    bold_prefix=_bold_prefix(characters),
                    all_bold=bool(visible)
                    and all("Bold" in character.fontname for character in visible),
                )
            )
        fragments.sort(key=lambda line: (-line.y, line.x))
        merged = _merge_same_baseline(fragments)
        pages.append(_merge_wrapped_bold(merged))
    return tuple(pages)


def _bold_prefix(characters: Iterable[_PdfCharacter]) -> str:
    values: list[str] = []
    started = False
    for character in characters:
        value = character.get_text()
        if not value.strip():
            if started:
                values.append(value)
            continue
        if "Bold" not in character.fontname:
            break
        started = True
        values.append(value)
    return _normalize_text("".join(values))


def _merge_same_baseline(lines: Sequence[_PdfLine]) -> tuple[_PdfLine, ...]:
    groups: list[list[_PdfLine]] = []
    for line in lines:
        if groups and abs(groups[-1][0].y - line.y) <= 1.0:
            groups[-1].append(line)
        else:
            groups.append([line])
    return tuple(_merge_fragments(group) for group in groups)


def _merge_fragments(fragments: Sequence[_PdfLine]) -> _PdfLine:
    ordered = sorted(fragments, key=lambda line: line.x)
    text = _normalize_text(" ".join(line.text for line in ordered))
    prefix: list[str] = []
    for line in ordered:
        if line.all_bold:
            prefix.append(line.text)
            continue
        if line.bold_prefix:
            prefix.append(line.bold_prefix)
        break
    return _PdfLine(
        page=ordered[0].page,
        y=max(line.y for line in ordered),
        x=min(line.x for line in ordered),
        text=text,
        bold_prefix=_normalize_text(" ".join(prefix)),
        all_bold=all(line.all_bold for line in ordered),
    )


def _merge_wrapped_bold(lines: Sequence[_PdfLine]) -> tuple[_PdfLine, ...]:
    merged: list[_PdfLine] = []
    for line in lines:
        if (
            merged
            and merged[-1].all_bold
            and line.all_bold
            and abs(merged[-1].x - line.x) <= 2.0
            and 0 < merged[-1].y - line.y <= 18.5
        ):
            previous = merged.pop()
            text = _join_text(previous.text, line.text)
            merged.append(
                _PdfLine(
                    page=line.page,
                    y=previous.y,
                    x=previous.x,
                    text=text,
                    bold_prefix=text,
                    all_bold=True,
                )
            )
        else:
            merged.append(line)
    return tuple(merged)


def _parse_rules(
    pages: Sequence[Sequence[_PdfLine]],
    rules_url: str,
) -> tuple[tuple[OfficialRuleGroup, ...], tuple[OfficialCourtCommentary, ...]]:
    groups: list[_GroupBuilder] = []
    current_group: _GroupBuilder | None = None
    current_provision: _ProvisionBuilder | None = None
    pending_headings: list[str] = []
    prefatory_text: list[str] = []
    provision_order = 0

    for line in _selected_lines(pages, _RULE_PAGES):
        group = _GROUP_HEADING.fullmatch(line.text)
        if group is not None and line.bold_prefix.casefold().startswith("rule "):
            _finish_provision(current_group, current_provision, rules_url)
            current_provision = None
            if pending_headings:
                raise ScjCriminalRulesParseError(
                    f"unassigned headings before Rule {group.group('number')}"
                )
            current_group = _GroupBuilder(
                number=group.group("number").upper(),
                title=group.group("title"),
                order=len(groups) + 1,
            )
            groups.append(current_group)
            continue
        if _PART_HEADING.match(line.text) is not None and line.all_bold:
            _finish_provision(current_group, current_provision, rules_url)
            current_provision = None
            current_group = None
            if pending_headings:
                raise ScjCriminalRulesParseError(
                    f"unassigned heading before {line.text}"
                )
            continue

        provision = _PROVISION_START.match(line.text)
        if (
            provision is not None
            and line.bold_prefix.upper().startswith(
                provision.group("number").upper()
            )
        ):
            _finish_provision(current_group, current_provision, rules_url)
            if current_group is None:
                raise ScjCriminalRulesParseError(
                    f"provision {provision.group('number')} precedes a Rule heading"
                )
            number = provision.group("number").upper()
            if not _belongs_to_group(number, current_group.number):
                raise ScjCriminalRulesParseError(
                    f"provision {number} appears beneath Rule {current_group.number}"
                )
            if len(pending_headings) > 2:
                raise ScjCriminalRulesParseError(
                    f"provision {number} has too many source headings"
                )
            provision_order += 1
            current_provision = _ProvisionBuilder(
                number=number,
                title=pending_headings[0] if pending_headings else f"Rule {number}",
                order=provision_order,
            )
            if len(pending_headings) == 2:
                current_provision.content.append(
                    _Paragraph("headnote-e", pending_headings[1])
                )
            pending_headings.clear()
            current_provision.content.append(_Paragraph("section-e", line.text))
            opening_marker = _MARKER.match(provision.group("body").lstrip())
            current_provision.node_open = opening_marker is not None
            current_provision.subrule_open = (
                opening_marker is not None
                and _numeric_marker(opening_marker.group("label"))
            )
            current_provision.node_indent = 72.0 if opening_marker else None
            current_provision.definition_open = False
            current_provision.last_line = line
            continue

        marker = _MARKER.match(line.text)
        if marker is not None and _is_structural_marker(line, marker.group("label")):
            current_provision = _require_provision(current_provision, line)
            _attach_heading(current_provision, pending_headings)
            class_name = _subdivision_class(current_provision, line)
            current_provision.content.append(_Paragraph(class_name, line.text))
            current_provision.node_open = True
            if line.x <= 80:
                current_provision.definition_open = False
                current_provision.subrule_open = True
            current_provision.node_indent = line.x
            current_provision.last_line = line
            continue

        definition = _DEFINITION.match(line.text)
        if (
            definition is not None
            and line.x <= 80
            and line.bold_prefix == definition.group("label")
        ):
            current_provision = _require_provision(current_provision, line)
            _attach_heading(current_provision, pending_headings)
            current_provision.content.append(_Paragraph("firstdef-e", line.text))
            current_provision.definition_open = True
            current_provision.node_open = True
            current_provision.subrule_open = False
            current_provision.node_indent = line.x
            current_provision.last_line = line
            continue

        if line.all_bold:
            pending_headings.append(line.text)
            continue

        if current_provision is None and current_group is None:
            prefatory_text.append(line.text)
            continue
        current_provision = _require_provision(current_provision, line)
        if pending_headings:
            raise ScjCriminalRulesParseError(
                f"heading before unsupported continuation in {current_provision.number}"
            )
        _append_continuation(current_provision, line)

    _finish_provision(current_group, current_provision, rules_url)
    if pending_headings:
        raise ScjCriminalRulesParseError("rules end with an unassigned source heading")
    frozen_groups = tuple(
        OfficialRuleGroup(
            number=group.number,
            title=group.title,
            order=group.order,
            status=ProvisionStatus.IN_FORCE,
            official_locator=rules_url,
            provisions=tuple(group.provisions),
        )
        for group in groups
    )
    preface = _join_lines(prefatory_text)
    expected_preface = (
        "As per rule 1.02(3) this rule replaces the now repealed “Ontario Review "
        "of Parole Ineligibility Rules (Rule 50)”, SOR/2013-249"
    )
    if preface != expected_preface:
        raise ScjCriminalRulesParseError("Rule 50 source note changed")
    note = OfficialCourtCommentary(
        pinpoint="Rule 50 source note",
        order=1,
        text=preface,
        text_sha256=hashlib.sha256(preface.encode()).hexdigest(),
        official_locator=rules_url,
    )
    return frozen_groups, (note,)


def _finish_provision(
    group: _GroupBuilder | None,
    provision: _ProvisionBuilder | None,
    rules_url: str,
) -> None:
    if provision is None:
        return
    if group is None:
        raise ScjCriminalRulesParseError(
            f"provision {provision.number} has no Rule group"
        )
    content = tuple(provision.content)
    structure = parse_rule_structure(content, provision.number)
    text = "\n".join(item.text for item in content)
    group.provisions.append(
        OfficialProvision(
            number=provision.number,
            title=provision.title,
            order=provision.order,
            status=ProvisionStatus.IN_FORCE,
            text=text,
            text_sha256=hashlib.sha256(text.encode()).hexdigest(),
            official_locator=rules_url,
            root_source_lines=structure.root_source_lines,
            passages=structure.passages,
        )
    )


def _attach_heading(
    provision: _ProvisionBuilder,
    headings: list[str],
) -> None:
    if len(headings) > 1:
        raise ScjCriminalRulesParseError(
            f"subdivision in {provision.number} has too many source headings"
        )
    if headings:
        provision.content.append(_Paragraph("headnote-e", headings.pop()))


def _append_continuation(
    provision: _ProvisionBuilder,
    line: _PdfLine,
) -> None:
    previous = provision.last_line
    deindented = (
        provision.node_indent is not None
        and line.x < provision.node_indent - 12.0
    )
    indented_page_break = (
        previous is not None
        and previous.page != line.page
        and provision.node_indent is not None
        and line.x > provision.node_indent + 12.0
    )
    new_block = previous is None or deindented or indented_page_break or (
        previous.page == line.page
        and (
            previous.y - line.y > 20.0
            or (line.x >= 170 and _MARKER.match(line.text) is not None)
        )
    )
    if new_block:
        class_name = _continuation_class(provision, line.x, deindented)
        provision.content.append(_Paragraph(class_name, line.text))
        if deindented:
            provision.node_indent = line.x
    else:
        current = provision.content[-1]
        provision.content[-1] = _Paragraph(
            current.class_name,
            _join_text(current.text, line.text),
        )
    provision.last_line = line


def _continuation_class(
    provision: _ProvisionBuilder,
    x: float,
    deindented: bool,
) -> str:
    if not deindented:
        return "equation-e" if provision.node_open else "Ssection-e"
    if x <= 80:
        if provision.definition_open:
            return "Sdefinition-e"
        if provision.subrule_open:
            return "Ssubsection-e"
        return "Ssection-e"
    if x <= 120:
        return "Sdefclause-e" if provision.definition_open else "Sclause-e"
    if x <= 160:
        return "Sdefsubclause-e" if provision.definition_open else "Ssubclause-e"
    return "equation-e"


def _subdivision_class(provision: _ProvisionBuilder, line: _PdfLine) -> str:
    if line.x <= 80:
        return "subsection-e"
    if line.x <= 120:
        return "defclause-e" if provision.definition_open else "clause-e"
    if line.x <= 160:
        return "defsubclause-e" if provision.definition_open else "subclause-e"
    raise ScjCriminalRulesParseError(
        f"unsupported subdivision indentation in {provision.number}: {line.text}"
    )


def _numeric_marker(label: str) -> bool:
    return re.fullmatch(r"\(\d+(?:\.\d+)*\)", label) is not None


def _is_structural_marker(line: _PdfLine, label: str) -> bool:
    return line.bold_prefix.startswith(label) or (
        line.x <= 160 and _STRUCTURAL_MARKER.fullmatch(label) is not None
    )


def _require_provision(
    provision: _ProvisionBuilder | None,
    line: _PdfLine,
) -> _ProvisionBuilder:
    if provision is None:
        raise ScjCriminalRulesParseError(
            f"source text outside a provision on PDF page {line.page}: {line.text}"
        )
    return provision


def _parse_protocol(
    pages: Sequence[Sequence[_PdfLine]],
    rules_url: str,
    *,
    first_order: int,
) -> tuple[OfficialCourtCommentary, ...]:
    lines = list(_selected_lines(pages, _PROTOCOL_PAGES))
    expected_headings = (
        "Schedule 1",
        "Superior Court of Justice Protocol – Allegations of Incompetence",
    )
    headings = tuple(line.text for line in lines[:2])
    if headings != expected_headings or not all(line.all_bold for line in lines[:2]):
        raise ScjCriminalRulesParseError("Schedule 1 headings changed")
    paragraphs: list[list[str]] = []
    for line in lines[2:]:
        matched = _PROTOCOL_PARAGRAPH.match(line.text)
        if matched is not None:
            expected = len(paragraphs) + 1
            if int(matched.group("number")) != expected:
                raise ScjCriminalRulesParseError(
                    "Schedule 1 protocol paragraph order changed"
                )
            paragraphs.append([line.text])
        elif paragraphs:
            paragraphs[-1].append(line.text)
        else:
            raise ScjCriminalRulesParseError("Schedule 1 has unassigned text")
    if len(paragraphs) != 10:
        raise ScjCriminalRulesParseError("Schedule 1 paragraph count changed")
    return tuple(
        OfficialCourtCommentary(
            pinpoint=f"Schedule 1, paragraph {number}",
            order=first_order + number - 1,
            text=(text := _join_lines(lines)),
            text_sha256=hashlib.sha256(text.encode()).hexdigest(),
            official_locator=rules_url,
        )
        for number, lines in enumerate(paragraphs, 1)
    )


def _selected_lines(
    pages: Sequence[Sequence[_PdfLine]],
    page_numbers: Iterable[int],
) -> Iterator[_PdfLine]:
    for page_number in page_numbers:
        yield from pages[page_number - 1]


def _validate_document_identity(pages: Sequence[Sequence[_PdfLine]]) -> None:
    if len(pages) != _EXPECTED_PAGE_COUNT:
        raise ScjCriminalRulesParseError(
            f"expected {_EXPECTED_PAGE_COUNT} PDF pages, found {len(pages)}"
        )
    title = " ".join(line.text for line in pages[0])
    if (
        "Ontario Superior Court of Justice Criminal Proceeding Rules" not in title
        or "Effective May 27, 2024" not in title
    ):
        raise ScjCriminalRulesParseError("SCJ criminal-rules title page changed")


def _validate_catalog(catalog: OfficialRulesCatalog) -> None:
    groups = tuple(group.number for group in catalog.groups)
    if groups != _EXPECTED_GROUPS:
        raise ScjCriminalRulesParseError(
            f"SCJ criminal-rule groups changed: {groups!r}"
        )
    if catalog.provision_count != _EXPECTED_PROVISION_COUNT:
        raise ScjCriminalRulesParseError(
            "SCJ criminal-rule provision count changed: "
            f"{catalog.provision_count}"
        )


def _belongs_to_group(number: str, group: str) -> bool:
    return number == group or number.startswith(f"{group}.")


def _normalize_text(value: str) -> str:
    text = " ".join(value.split())
    text = re.sub(r"\s+([,;:.!?%\)\]”’])", r"\1", text)
    text = re.sub(r"([\(\[“])\s+", r"\1", text)
    text = re.sub(r"(?<=\w)\s*-\s*(?=\w)", "-", text)
    text = re.sub(r"(_{2,})(?=[A-Za-z])", r"\1 ", text)
    return text


def _join_text(left: str, right: str) -> str:
    separator = "" if left.endswith("-") else " "
    return _normalize_text(f"{left}{separator}{right}")


def _join_lines(lines: Sequence[str]) -> str:
    value = ""
    for line in lines:
        value = line if not value else _join_text(value, line)
    return value
