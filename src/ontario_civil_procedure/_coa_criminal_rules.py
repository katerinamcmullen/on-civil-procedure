"""Parse the current Court of Appeal Criminal Appeal Rules page."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date

from ._court_rules import OfficialCourtRules
from ._elaws_rule_structure import SourceParagraph, parse_rule_structure
from ._official_html import (
    HtmlNode,
    classes,
    direct_nodes,
    exact_text,
    first_descendant,
    nodes,
    parse_html,
)
from ._official_rules import (
    OfficialProvision,
    OfficialRuleGroup,
    OfficialRulesCatalog,
)
from ._rule_structure import rule_passage_heading_matches
from .model import ProvisionStatus

COA_CRIMINAL_APPEAL_RULES_URL = (
    "https://www.ontariocourts.ca/coa/criminal-appeal-rules/"
)
COA_CRIMINAL_APPEAL_RULES_PDF_URL = (
    "https://www.ontariocourts.ca/coa/files/rules-forms/criminal-rules-en.pdf"
)
COA_CRIMINAL_APPEAL_RULES_EFFECTIVE_ON = date(2021, 11, 1)
COA_CRIMINAL_APPEAL_RULES_LAST_AMENDMENT = "October 20, 2022"

_RULE_HEADING = re.compile(r"^(?P<number>\d+)\.\s+(?P<title>.+)$")
_SUBRULE = re.compile(r"^\(\d+(?:\.\d+)*\)(?:\s|$)")
_DEFINITION = re.compile(r'^[“"].+?[”"]\s+(?:means|includes)\b')
_LIST_STYLE = re.compile(r"(?:^|;)\s*list-style-type:\s*(?P<name>[^;]+)")
_EXPECTED_PARTS = (
    "PART I – GENERAL MATTERS",
    "PART II – MOTIONS AND APPLICATIONS",
    "PART III – SOLICITOR APPEALS",
    "PART IV – IN-PERSON APPEALS",
    "PART V – INMATE APPEALS",
    (
        "PART VI – APPEALS FROM ORDERS MADE UNDER PART XX.1 OF THE "
        "CRIMINAL CODE – MENTAL DISORDER"
    ),
)
_PART_RANGES = ((1, 20), (21, 32), (33, 47), (48, 50), (51, 62), (63, 71))
_APPENDIX_HEADING = "APPENDIX OF FORMS"
_EFFECTIVE_NOTE = "Effective: November 1, 2021"
_AMENDMENT_NOTE = "Amendments Released: March 7, 2022; October 20, 2022"


class CoaCriminalRulesParseError(ValueError):
    """The official page did not satisfy its reviewed recursive shape."""


@dataclass(frozen=True, slots=True)
class _Paragraph(SourceParagraph):
    class_name: str
    text: str


@dataclass(slots=True)
class _RuleBuilder:
    number: str
    title: str
    part: str
    order: int
    locator: str
    content: list[_Paragraph] = field(default_factory=list)
    body_started: bool = False
    active_role: str = "section"
    section_heading: str | None = None
    pending_heading: tuple[int, str] | None = None


def parse_coa_criminal_appeal_rules(
    rules_html: str,
    *,
    observed_on: date,
    rules_url: str = COA_CRIMINAL_APPEAL_RULES_URL,
) -> OfficialCourtRules:
    """Return all 71 current rules with recursively owned subdivisions."""

    root = parse_html(rules_html)
    _validate_page_identity(root)
    content = _main_content(root)
    groups: list[OfficialRuleGroup] = []
    parts: list[str] = []
    current_part: str | None = None
    current_rule: _RuleBuilder | None = None
    appendix_seen = False

    for node in direct_nodes(content):
        value = exact_text(node)
        if node.tag == "h2":
            if value == _APPENDIX_HEADING:
                _finish_rule(groups, current_rule)
                current_rule = None
                appendix_seen = True
                break
            if not value.startswith("PART "):
                continue
            _finish_rule(groups, current_rule)
            current_rule = None
            current_part = value
            parts.append(value)
            continue
        if current_part is None:
            continue
        if node.tag == "h3":
            matched = _RULE_HEADING.fullmatch(value)
            if matched is None:
                raise CoaCriminalRulesParseError(
                    f"unexpected heading inside {current_part}: {value}"
                )
            _finish_rule(groups, current_rule)
            current_rule = _RuleBuilder(
                number=matched.group("number"),
                title=matched.group("title"),
                part=current_part,
                order=len(groups) + 1,
                locator=_heading_locator(node, rules_url),
            )
            continue
        if node.tag in {"h4", "h5"}:
            _set_heading(_require_rule(current_rule, value), node.tag, value)
            continue
        if node.tag == "p" and value:
            builder = _require_rule(current_rule, value)
            _flush_heading(builder)
            _append_paragraph(builder, value)
            continue
        if node.tag == "ol":
            builder = _require_rule(current_rule, value)
            _flush_heading(builder)
            _append_list(builder, node)

    if not appendix_seen:
        raise CoaCriminalRulesParseError("rules page has no Appendix of Forms boundary")
    _validate_catalog_shape(tuple(groups), tuple(parts))
    catalog = OfficialRulesCatalog(
        consolidation_from=None,
        last_amendment=COA_CRIMINAL_APPEAL_RULES_LAST_AMENDMENT,
        currency_date=observed_on,
        groups=tuple(groups),
    )
    return OfficialCourtRules(catalog=catalog, commentary=())


def _validate_page_identity(root: HtmlNode) -> None:
    titles = tuple(
        exact_text(node)
        for node in nodes(root, tag="h1")
        if exact_text(node) == "Criminal Appeal Rules"
    )
    paragraphs = {exact_text(node) for node in nodes(root, tag="p")}
    if titles != ("Criminal Appeal Rules",):
        raise CoaCriminalRulesParseError("rules page title changed")
    if not {_EFFECTIVE_NOTE, _AMENDMENT_NOTE}.issubset(paragraphs):
        raise CoaCriminalRulesParseError("rules currency notes changed")


def _main_content(root: HtmlNode) -> HtmlNode:
    matches = tuple(
        node
        for node in nodes(root, tag="div")
        if "main-page-content" in classes(node)
    )
    if len(matches) != 1:
        raise CoaCriminalRulesParseError("rules page has no unique main content")
    return matches[0]


def _heading_locator(node: HtmlNode, rules_url: str) -> str:
    span = first_descendant(node, tag="span")
    fragment = span.attrs.get("id", "") if span is not None else ""
    if not fragment:
        raise CoaCriminalRulesParseError(
            f"rule heading has no source fragment: {exact_text(node)}"
        )
    return f"{rules_url}#{fragment}"


def _append_paragraph(builder: _RuleBuilder, value: str) -> None:
    if not builder.body_started:
        builder.content.append(_Paragraph("section-numberless-e", value))
        builder.body_started = True
        builder.active_role = "subsection" if _SUBRULE.match(value) else "section"
        return
    if _SUBRULE.match(value) is not None:
        builder.content.append(_Paragraph("subsection-e", value))
        builder.active_role = "subsection"
        return
    if _DEFINITION.match(value) is not None:
        builder.content.append(_Paragraph("firstdef-e", value))
        builder.active_role = "definition"
        return
    continuations = {
        "section": "Ssection-e",
        "subsection": "Ssubsection-e",
        "definition": "Sdefinition-e",
    }
    try:
        class_name = continuations[builder.active_role]
    except KeyError as error:
        raise CoaCriminalRulesParseError(
            f"unsupported continuation owner in rule {builder.number}"
        ) from error
    builder.content.append(_Paragraph(class_name, value))


def _set_heading(builder: _RuleBuilder, tag: str, value: str) -> None:
    if tag == "h4":
        if builder.pending_heading is not None:
            raise CoaCriminalRulesParseError(
                f"rule {builder.number} has consecutive h4 headings"
            )
        builder.section_heading = value
        builder.pending_heading = (4, value)
        return
    if builder.pending_heading is not None:
        level, heading = builder.pending_heading
        if level != 4:
            raise CoaCriminalRulesParseError(
                f"rule {builder.number} has consecutive h5 headings"
            )
        builder.content.append(_Paragraph("root-heading-e", heading))
    if builder.section_heading is None:
        raise CoaCriminalRulesParseError(
            f"rule {builder.number} has an h5 without an h4 parent"
        )
    builder.pending_heading = (5, value)


def _flush_heading(builder: _RuleBuilder) -> None:
    if builder.pending_heading is None:
        return
    _, value = builder.pending_heading
    class_name = (
        "headnote-e" if rule_passage_heading_matches(value) else "root-heading-e"
    )
    builder.content.append(_Paragraph(class_name, value))
    builder.pending_heading = None


def _append_list(builder: _RuleBuilder, node: HtmlNode) -> None:
    if not builder.body_started:
        raise CoaCriminalRulesParseError(
            f"rule {builder.number} begins with a list before source text"
        )
    _append_list_level(
        builder,
        node,
        depth=1,
        definition=builder.active_role == "definition",
    )


def _append_list_level(
    builder: _RuleBuilder,
    node: HtmlNode,
    *,
    depth: int,
    definition: bool,
) -> None:
    items = tuple(child for child in direct_nodes(node) if child.tag == "li")
    if not items:
        raise CoaCriminalRulesParseError(f"rule {builder.number} has an empty list")
    if len(items) == 1 and not _list_item_text(items[0]):
        nested = tuple(
            child for child in direct_nodes(items[0]) if child.tag == "ol"
        )
        if len(nested) != 1:
            raise CoaCriminalRulesParseError(
                f"rule {builder.number} has an ambiguous transparent list"
            )
        _append_list_level(
            builder,
            nested[0],
            depth=depth,
            definition=definition,
        )
        return

    expected_style = "lower-alpha" if depth == 1 else "lower-roman"
    if depth > 2 or _list_style(node) != expected_style:
        raise CoaCriminalRulesParseError(
            f"rule {builder.number} has an unsupported list at depth {depth}"
        )
    for ordinal, item in enumerate(items, 1):
        own_text = _list_item_text(item)
        if not own_text:
            raise CoaCriminalRulesParseError(
                f"rule {builder.number} has a list item without owned text"
            )
        label = _alpha(ordinal) if depth == 1 else _roman(ordinal)
        class_name = {
            (False, 1): "clause-e",
            (False, 2): "subclause-e",
            (True, 1): "defclause-e",
            (True, 2): "defsubclause-e",
        }[(definition, depth)]
        builder.content.append(_Paragraph(class_name, f"({label}) {own_text}"))
        nested = tuple(child for child in direct_nodes(item) if child.tag == "ol")
        if len(nested) > 1:
            raise CoaCriminalRulesParseError(
                f"rule {builder.number} has multiple nested lists in one item"
            )
        if nested:
            _append_list_level(
                builder,
                nested[0],
                depth=depth + 1,
                definition=definition,
            )


def _list_style(node: HtmlNode) -> str:
    matched = _LIST_STYLE.search(node.attrs.get("style", ""))
    return matched.group("name").strip().casefold() if matched is not None else ""


def _list_item_text(node: HtmlNode) -> str:
    parts: list[str] = []

    def collect(current: HtmlNode) -> None:
        for child in current.children:
            if isinstance(child, str):
                parts.append(child)
            elif child.tag not in {
                "noscript",
                "ol",
                "script",
                "style",
                "svg",
                "template",
                "ul",
            }:
                collect(child)

    collect(node)
    return " ".join("".join(parts).replace("\xa0", " ").split())


def _alpha(ordinal: int) -> str:
    value = ""
    while ordinal:
        ordinal, remainder = divmod(ordinal - 1, 26)
        value = chr(ord("a") + remainder) + value
    return value


def _roman(ordinal: int) -> str:
    values = (
        (1000, "m"),
        (900, "cm"),
        (500, "d"),
        (400, "cd"),
        (100, "c"),
        (90, "xc"),
        (50, "l"),
        (40, "xl"),
        (10, "x"),
        (9, "ix"),
        (5, "v"),
        (4, "iv"),
        (1, "i"),
    )
    parts: list[str] = []
    for number, token in values:
        while ordinal >= number:
            ordinal -= number
            parts.append(token)
    return "".join(parts)


def _require_rule(builder: _RuleBuilder | None, value: str) -> _RuleBuilder:
    if builder is None:
        raise CoaCriminalRulesParseError(
            f"rules content precedes a numbered rule: {value[:80]}"
        )
    return builder


def _finish_rule(
    groups: list[OfficialRuleGroup],
    builder: _RuleBuilder | None,
) -> None:
    if builder is None:
        return
    if builder.pending_heading is not None:
        raise CoaCriminalRulesParseError(
            f"rule {builder.number} ends with an unassigned heading"
        )
    if not builder.content:
        raise CoaCriminalRulesParseError(f"rule {builder.number} has no text")
    number = int(builder.number)
    expected_part = next(
        part
        for part, (start, end) in zip(_EXPECTED_PARTS, _PART_RANGES, strict=True)
        if start <= number <= end
    )
    if builder.part != expected_part:
        raise CoaCriminalRulesParseError(
            f"rule {builder.number} appears in the wrong Part"
        )
    content = tuple(builder.content)
    structure = parse_rule_structure(content, builder.number)
    value = "\n".join(item.text for item in content)
    provision = OfficialProvision(
        number=builder.number,
        title=builder.title,
        order=builder.order,
        status=ProvisionStatus.IN_FORCE,
        text=value,
        text_sha256=hashlib.sha256(value.encode()).hexdigest(),
        official_locator=builder.locator,
        root_source_lines=structure.root_source_lines,
        passages=structure.passages,
    )
    groups.append(
        OfficialRuleGroup(
            number=builder.number,
            title=builder.title,
            order=builder.order,
            status=ProvisionStatus.IN_FORCE,
            official_locator=builder.locator,
            provisions=(provision,),
        )
    )


def _validate_catalog_shape(
    groups: tuple[OfficialRuleGroup, ...],
    parts: tuple[str, ...],
) -> None:
    if parts != _EXPECTED_PARTS:
        raise CoaCriminalRulesParseError("criminal appeal rule Parts changed")
    numbers = tuple(int(group.number) for group in groups)
    if numbers != tuple(range(1, 72)):
        raise CoaCriminalRulesParseError(
            "criminal appeal rules are missing, repeated, or reordered"
        )
