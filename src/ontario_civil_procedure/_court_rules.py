"""Parse court-published rules without coupling them to one page format."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date

from ._elaws_rule_structure import (
    RuleStructureParseError,
    SourceParagraph,
    parse_rule_structure,
)
from ._official_html import (
    HtmlNode,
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
from .model import ProvisionStatus

OCJ_CRIMINAL_RULES_URL = (
    "https://www.ontariocourts.ca/ocj/criminal-court/criminal-rules/"
)

_GROUP_HEADING = re.compile(
    r"^RULE\s+(?P<number>\d+(?:\.\d+)*)\s*[—–-]\s*(?P<title>.+)$",
    re.I,
)
_NUMBERED_PROVISION = re.compile(
    r"^(?P<number>\d+(?:\.\d+)*)\.?\s+(?P<body>.+)$"
)
_PARENTHETICAL_MARKER = re.compile(r"^(?P<label>\([^)]+\))(?:\s|$)")
_NUMERIC_MARKER = re.compile(r"^\(\d+(?:\.\d+)*\)$")
_ROMAN_MARKER = re.compile(r"^\([ivxlcdm]+\)$", re.I)
_ENGLISH_DEFINITION = re.compile(r"^[“\"].+?[”\"]$")
_FRENCH_DEFINITION = re.compile(r"^«.+»$")
_DEFINITION_BODY = re.compile(r"^[“\"].+?[”\"]\s+(?:includes|means)\b")
_COMMENTARY = "commentary"
_TRANSITION_HEADING = "repeal and coming into force"


class CourtRulesParseError(ValueError):
    """The court page did not satisfy its published legal structure."""


@dataclass(frozen=True, slots=True)
class OfficialCourtCommentary:
    pinpoint: str
    order: int
    text: str
    text_sha256: str
    official_locator: str


@dataclass(frozen=True, slots=True)
class OfficialCourtRules:
    catalog: OfficialRulesCatalog
    commentary: tuple[OfficialCourtCommentary, ...]


@dataclass(frozen=True, slots=True)
class _Block:
    text: str
    class_names: frozenset[str]
    emphasized: bool
    heading: bool


@dataclass(frozen=True, slots=True)
class _Paragraph:
    class_name: str
    text: str


@dataclass(slots=True)
class _ProvisionBuilder:
    number: str
    title: str
    order: int
    status: ProvisionStatus
    content: list[_Paragraph] = field(default_factory=list)
    active_role: str = "section"
    active_subrule: str | None = None


@dataclass(slots=True)
class _GroupBuilder:
    number: str
    title: str
    transition: bool
    blocks: list[_Block] = field(default_factory=list)


def parse_ocj_criminal_rules(
    rules_html: str,
    *,
    observed_on: date,
    rules_url: str = OCJ_CRIMINAL_RULES_URL,
) -> OfficialCourtRules:
    """Return rules and commentary from the current OCJ Criminal Rules page."""

    groups = _ocj_groups(rules_html)
    parsed_groups: list[OfficialRuleGroup] = []
    commentary: list[OfficialCourtCommentary] = []
    provision_order = 0
    for group in groups:
        provisions, group_commentary = _parse_group(
            group,
            first_provision_order=provision_order + 1,
            first_commentary_order=len(commentary) + 1,
            rules_url=rules_url,
        )
        provision_order += len(provisions)
        commentary.extend(group_commentary)
        if group.transition:
            parsed_groups.extend(
                OfficialRuleGroup(
                    number=provision.number,
                    title=provision.title.upper(),
                    order=len(parsed_groups) + 1,
                    status=provision.status,
                    official_locator=rules_url,
                    provisions=(provision,),
                )
                for provision in provisions
            )
        else:
            parsed_groups.append(
                OfficialRuleGroup(
                    number=group.number,
                    title=group.title,
                    order=len(parsed_groups) + 1,
                    status=ProvisionStatus.IN_FORCE,
                    official_locator=rules_url,
                    provisions=provisions,
                )
            )

    catalog = OfficialRulesCatalog(
        consolidation_from=None,
        last_amendment=_last_amendment(tuple(parsed_groups)),
        currency_date=observed_on,
        groups=tuple(parsed_groups),
    )
    _validate_ocj_catalog(catalog)
    return OfficialCourtRules(catalog=catalog, commentary=tuple(commentary))


def _ocj_groups(rules_html: str) -> tuple[_GroupBuilder, ...]:
    root = parse_html(rules_html)
    main = first_descendant(root, node_id="theme-main")
    if main is None:
        raise CourtRulesParseError("OCJ Criminal Rules page has no main content")
    groups: list[_GroupBuilder] = []
    current: _GroupBuilder | None = None
    for node in nodes(main):
        if node.tag not in {"h3", "h4", "h5", "p"}:
            continue
        block = _block(node)
        if not block.text:
            continue
        matched = _GROUP_HEADING.fullmatch(block.text)
        if node.tag in {"h3", "h4"} and matched is not None:
            current = _GroupBuilder(
                number=matched.group("number"),
                title=matched.group("title"),
                transition=False,
            )
            groups.append(current)
            continue
        if (
            node.tag == "h5"
            and block.text.casefold() == _TRANSITION_HEADING
        ):
            current = _GroupBuilder(
                number="6",
                title=block.text.upper(),
                transition=True,
            )
            groups.append(current)
            continue
        if current is not None and node.tag == "p":
            current.blocks.append(block)

    if tuple(group.number for group in groups if not group.transition) != (
        "1",
        "2",
        "3",
        "4",
        "5",
    ):
        raise CourtRulesParseError(
            "OCJ Criminal Rules page has missing, repeated, or reordered Rule headings"
        )
    if len(groups) != 6 or not groups[-1].transition:
        raise CourtRulesParseError(
            "OCJ Criminal Rules page has no unique repeal and commencement section"
        )
    return tuple(groups)


def _block(node: HtmlNode) -> _Block:
    value = exact_text(node)
    strong = first_descendant(node, tag="strong")
    direct_span = next(
        (
            child
            for child in node.children
            if isinstance(child, HtmlNode) and child.tag == "span"
        ),
        None,
    )
    return _Block(
        text=value,
        class_names=frozenset(node.attrs.get("class", "").split()),
        emphasized=strong is not None and exact_text(strong) == value,
        heading=(
            "ocj-h4" in node.attrs.get("class", "").split()
            or (
                direct_span is not None
                and (span_strong := first_descendant(direct_span, tag="strong"))
                is not None
                and exact_text(span_strong) == value
            )
        ),
    )


def _parse_group(
    group: _GroupBuilder,
    *,
    first_provision_order: int,
    first_commentary_order: int,
    rules_url: str,
) -> tuple[tuple[OfficialProvision, ...], tuple[OfficialCourtCommentary, ...]]:
    provisions: list[OfficialProvision] = []
    commentaries: list[OfficialCourtCommentary] = []
    current: _ProvisionBuilder | None = None
    pending_headings: list[str] = []
    commentary_parts: list[str] | None = None
    commentary_number: str | None = None
    commentary_pinpoint: str | None = None
    position = 0

    def finish_commentary() -> None:
        nonlocal commentary_parts, commentary_number, commentary_pinpoint
        if commentary_parts is None:
            return
        if (
            commentary_number is None
            or commentary_pinpoint is None
            or not commentary_parts
        ):
            raise CourtRulesParseError(
                f"Rule {group.number} has empty or unassigned commentary"
            )
        value = "\n".join(commentary_parts)
        commentaries.append(
            OfficialCourtCommentary(
                pinpoint=commentary_pinpoint,
                order=first_commentary_order + len(commentaries),
                text=value,
                text_sha256=hashlib.sha256(value.encode()).hexdigest(),
                official_locator=rules_url,
            )
        )
        commentary_parts = None
        commentary_number = None
        commentary_pinpoint = None

    def finish_provision() -> None:
        nonlocal current
        if current is None:
            return
        provisions.append(_official_provision(current, rules_url=rules_url))
        current = None

    while position < len(group.blocks):
        block = group.blocks[position]
        numbered = _NUMBERED_PROVISION.match(block.text)
        if commentary_parts is not None:
            if numbered is not None or (
                block.heading and block.text.casefold() != _COMMENTARY
            ):
                finish_commentary()
                continue
            commentary_parts.append(block.text)
            position += 1
            continue

        if block.emphasized and block.text.casefold() == _COMMENTARY:
            if current is None:
                raise CourtRulesParseError(
                    f"Rule {group.number} has commentary before a provision"
                )
            if pending_headings:
                raise CourtRulesParseError(
                    f"Rule {current.number} has an unassigned heading before commentary"
                )
            commentary_parts = []
            commentary_number = current.number
            commentary_pinpoint = "Commentary on " + _active_pinpoint(current)
            position += 1
            continue

        if block.emphasized:
            pending_headings.append(block.text)
            position += 1
            continue

        if numbered is not None:
            finish_provision()
            number = numbered.group("number")
            title, opening_headings = _provision_heading(
                number,
                numbered.group("body"),
                pending_headings,
            )
            pending_headings.clear()
            status = (
                ProvisionStatus.REVOKED
                if "[repealed]" in block.text.casefold()
                else ProvisionStatus.IN_FORCE
            )
            current = _ProvisionBuilder(
                number=number,
                title=title,
                order=first_provision_order + len(provisions),
                status=status,
            )
            current.content.extend(
                _Paragraph(class_name="headnote-e", text=heading)
                for heading in opening_headings
            )
            current.content.append(_Paragraph(class_name="section-e", text=block.text))
            opening_label = _opening_parenthetical(block.text, number)
            current.active_role = "subsection" if opening_label else "section"
            current.active_subrule = opening_label
            position += 1
            continue

        marker = _PARENTHETICAL_MARKER.match(block.text)
        if marker is not None:
            if current is None:
                raise CourtRulesParseError(
                    f"Rule {group.number} has a subdivision before a provision"
                )
            if len(pending_headings) > 1:
                raise CourtRulesParseError(
                    f"Rule {current.number} has consecutive subdivision headings"
                )
            current.content.extend(
                _Paragraph(class_name="headnote-e", text=heading)
                for heading in pending_headings
            )
            pending_headings.clear()
            class_name, active_role = _subdivision_class(block, marker.group("label"))
            current.content.append(_Paragraph(class_name=class_name, text=block.text))
            current.active_role = active_role
            if active_role == "subsection":
                current.active_subrule = marker.group("label")
            position += 1
            continue

        definition = _definition(group.blocks, position)
        if definition is not None:
            if current is None:
                raise CourtRulesParseError(
                    f"Rule {group.number} has a definition before a provision"
                )
            if pending_headings:
                raise CourtRulesParseError(
                    f"Rule {current.number} has a heading before a definition"
                )
            values, consumed = definition
            current.content.append(
                _Paragraph(class_name="firstdef-e", text=values[0])
            )
            current.content.extend(
                _Paragraph(class_name="Sdefinition-e", text=value)
                for value in values[1:]
            )
            current.active_role = "definition"
            position += consumed
            continue

        if current is None:
            raise CourtRulesParseError(
                f"Rule {group.number} has unsupported text before a provision: "
                f"{block.text[:80]}"
            )
        if pending_headings:
            raise CourtRulesParseError(
                f"Rule {current.number} has a heading without a subdivision"
            )
        current.content.append(
            _Paragraph(
                class_name=_continuation_class(current.active_role),
                text=block.text,
            )
        )
        position += 1

    finish_commentary()
    if pending_headings:
        raise CourtRulesParseError(
            f"Rule {group.number} ends with an unassigned heading"
        )
    finish_provision()
    if not provisions:
        raise CourtRulesParseError(f"Rule {group.number} has no provisions")
    return tuple(provisions), tuple(commentaries)


def _provision_heading(
    number: str,
    body: str,
    pending: list[str],
) -> tuple[str, tuple[str, ...]]:
    if pending:
        return pending[0], tuple(pending[1:])
    if body.casefold().startswith("[repealed]"):
        return "Repealed", ()
    raise CourtRulesParseError(f"Rule {number} has no source heading")


def _opening_parenthetical(text: str, number: str) -> str | None:
    matched = _NUMBERED_PROVISION.match(text)
    if matched is None or matched.group("number") != number:
        return None
    marker = _PARENTHETICAL_MARKER.match(matched.group("body"))
    return marker.group("label") if marker is not None else None


def _subdivision_class(block: _Block, label: str) -> tuple[str, str]:
    if _NUMERIC_MARKER.fullmatch(label):
        return "subsection-e", "subsection"
    if "ps-3" in block.class_names:
        if _ROMAN_MARKER.fullmatch(label) is None:
            raise CourtRulesParseError(
                f"indented OCJ subdivision has a non-roman marker: {label}"
            )
        return "subclause-e", "subclause"
    return "clause-e", "clause"


def _definition(
    blocks: list[_Block],
    position: int,
) -> tuple[tuple[str, str, str], int] | None:
    if position + 2 >= len(blocks):
        return None
    english, french, body = blocks[position : position + 3]
    if (
        english.emphasized
        or french.emphasized
        or body.emphasized
        or _ENGLISH_DEFINITION.fullmatch(english.text) is None
        or _FRENCH_DEFINITION.fullmatch(french.text) is None
        or _DEFINITION_BODY.match(body.text) is None
    ):
        return None
    return (english.text, french.text, body.text), 3


def _continuation_class(active_role: str) -> str:
    classes = {
        "section": "Ssection-e",
        "subsection": "Ssubsection-e",
        "clause": "Sclause-e",
        "subclause": "Ssubclause-e",
        "definition": "Sdefinition-e",
    }
    try:
        return classes[active_role]
    except KeyError as error:
        raise CourtRulesParseError(
            f"unsupported OCJ continuation owner: {active_role}"
        ) from error


def _active_pinpoint(builder: _ProvisionBuilder) -> str:
    suffix = f" {builder.active_subrule}" if builder.active_subrule else ""
    return f"rule {builder.number}{suffix}"


def _last_amendment(groups: tuple[OfficialRuleGroup, ...]) -> str:
    headings = tuple(
        passage.heading
        for group in groups
        if group.number == "7"
        for provision in group.provisions
        for passage in provision.passages
        if passage.heading is not None
        and passage.heading.casefold().startswith("amendments in force ")
    )
    if not headings:
        raise CourtRulesParseError("OCJ Criminal Rules have no amendment heading")
    return headings[-1]


def _official_provision(
    builder: _ProvisionBuilder,
    *,
    rules_url: str,
) -> OfficialProvision:
    content: tuple[SourceParagraph, ...] = tuple(builder.content)
    text = "\n".join(paragraph.text for paragraph in content)
    try:
        structure = parse_rule_structure(content, builder.number)
    except RuleStructureParseError as error:
        raise CourtRulesParseError(str(error)) from error
    return OfficialProvision(
        number=builder.number,
        title=builder.title,
        order=builder.order,
        status=builder.status,
        text=text,
        text_sha256=hashlib.sha256(text.encode()).hexdigest(),
        official_locator=rules_url,
        root_source_lines=structure.root_source_lines,
        passages=structure.passages,
    )


def _validate_ocj_catalog(catalog: OfficialRulesCatalog) -> None:
    expected = {
        "1": ("1.1", "1.2", "1.3", "1.4"),
        "2": ("2.1", "2.2", "2.3", "2.4", "2.5", "2.6", "2.7"),
        "3": ("3.1", "3.2", "3.3", "3.4"),
        "4": ("4.1", "4.2", "4.3", "4.4", "4.5"),
        "5": ("5.1", "5.2", "5.3"),
        "6": ("6",),
        "7": ("7",),
    }
    observed = {
        group.number: tuple(provision.number for provision in group.provisions)
        for group in catalog.groups
    }
    if observed != expected:
        raise CourtRulesParseError(
            "OCJ Criminal Rules provisions are missing, repeated, or reordered"
        )
    revoked = tuple(
        provision.number
        for group in catalog.groups
        for provision in group.provisions
        if provision.status is ProvisionStatus.REVOKED
    )
    if revoked != ("3.2",):
        raise CourtRulesParseError("OCJ Criminal Rules repeal status changed")
